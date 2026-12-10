#!/usr/bin/env python3
"""Summarizes a Power BI report definition as compact JSON for distillation.

Reads either layout Power BI saves a report in: PBIR (definition/report.json,
definition/pages/*/page.json and visuals/*/visual.json) or the legacy single
report.json (sections[] holding visualContainers[] whose config is a JSON
string). The input is one of:

- --report-url, or --workspace-id and --report-id: exports the published report
  with the Fabric REST API Get Report Definition call, a read-only POST that is
  polled when it runs long, through `az rest` and the current Azure CLI
  sign-in. The export needs Read and Write on the report. Every request,
  including operation polls, carries the x-ms-fabric-skill:
  context-authoring-cli header.
- PATH (or --path): a saved export response (definition.parts), a legacy
  report.json, a PBIR definition folder, or a PBIP report folder (*.Report).

Prints one JSON document, one page per line (or writes it to --output-path and
prints a short summary):

- layout, report filters, report measures with their expressions, bookmarks
  (page and saved filters), and the page the report opens on.
- pages, in report order: title, type (drillthrough or tooltip; omitted for a
  normal page), hidden, filters, drillthrough fields, how end users reach a
  hidden page (navigation buttons, drillthrough, bookmarks), textbox text, and
  data visuals.
- visuals: type, title, fields by role as DAX-style references, with implicit
  aggregations such as SUM('Sales'[Amount]), hierarchy levels marked (active)
  when they are the displayed grain, and custom labels; sort; visual filters;
  and for slicers the mode and saved selection. Identical data visuals on a
  page are listed once with a count.
- stats: counts, expression kinds the script doesn't know, and parse errors.

Filters render as DAX-like conditions: 'T'[C] IN {"a", "b"}, comparisons,
TOP n ... BY ..., and relative dates with NOW(). A slicer without a saved
selection shows all values. The definition is read as data; the report is
never rendered and links are never followed. Tokens are never printed.
Python 3.9+, standard library only.

Examples:
  python3 extract_report_definition.py --report-url "https://app.powerbi.com/groups/<ws>/reports/<id>" --output-path report-summary.json
  python3 extract_report_definition.py ./Sales.Report
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import math
import os
import re
import sys
import time
import traceback
import urllib.parse
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fabric_rest  # noqa: E402

GUID_PATTERN = r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}"
DEFAULT_API_HOST = "api.fabric.microsoft.com"
MAX_FILE_BYTES = 64 * 1024 * 1024

# Enumerations from the published semanticQuery and filterConfiguration schemas.
AGGREGATE_NAMES = {0: "SUM", 1: "AVERAGE", 2: "DISTINCTCOUNT", 3: "MIN", 4: "MAX", 5: "COUNT", 6: "MEDIAN",
                   7: "STDEV.P", 8: "VAR.P"}
COMPARISON_OPERATORS = {0: "=", 1: ">", 2: ">=", 3: "<", 4: "<="}
ARITHMETIC_OPERATORS = {0: "+", 1: "-", 2: "*", 3: "/"}
TIME_UNITS = {0: "DAY", 1: "WEEK", 2: "MONTH", 3: "YEAR", 4: "DECADE", 5: "SECOND", 6: "MINUTE", 7: "HOUR"}
HOW_CREATED_NAMES = ("Auto", "User", "Drill", "Include", "Exclude", "Drillthrough")
OPAQUE_KINDS = {k.lower() for k in ("TransformTableRef", "TransformOutputRoleRef", "RoleRef", "SummaryValueRef",
                                    "AllRolesRef", "FillRule", "ThemeDataColor", "ResourcePackageItem", "VisualTopN",
                                    "DefaultValue", "AnyValue")}
# Visuals that show no data from the model.
DECORATION_TYPES = {k.lower() for k in ("shape", "basicShape", "image", "actionButton", "pageNavigator",
                                        "bookmarkNavigator", "textbox")}
META_KEYS = {"name", "nativereferencename", "annotations"}
BOMS = ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe\x00\x00", "utf-32-le"), (b"\x00\x00\xfe\xff", "utf-32-be"),
        (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"))


class ReportError(Exception):
    pass


# --- value helpers (the definition is JSON; property names are matched without case) ----------

def p(obj: Any, *steps: Any) -> Any:
    """Read a nested property or list index without assuming it exists; None for a missing step."""
    current = obj
    for step in steps:
        if current is None:
            return None
        if isinstance(step, int):
            if isinstance(current, str):
                return None
            sequence = current if isinstance(current, list) else [current]
            if step < 0 or step >= len(sequence):
                return None
            current = sequence[step]
            continue
        if not isinstance(current, dict):
            return None
        if step in current:
            current = current[step]
            continue
        lowered = str(step).lower()
        key = next((k for k in current if isinstance(k, str) and k.lower() == lowered), None)
        if key is None:
            return None
        current = current[key]
    if current is None or current == []:
        return None
    return current


def items(value: Any) -> List[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def text_of(value: Any) -> str:
    """A value as PowerShell would interpolate it: None as '', booleans as True/False, whole floats bare."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, list):
        return " ".join(text_of(v) for v in value)
    return str(value)


def as_int(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(round(value))
    try:
        return int(round(float(str(value).strip())))
    except ValueError:
        raise ValueError(f'Cannot convert value "{value}" to type "System.Int32".')


def is_true(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value == 1
    return isinstance(value, str) and value.strip().lower() == "true"


def ieq(a: Any, b: Any) -> bool:
    return isinstance(a, str) and isinstance(b, str) and a.lower() == b.lower()


def parse_json_text(value: Any) -> Any:
    text = value if isinstance(value, str) else text_of(value)
    if not text.strip():
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def to_json(value: Any) -> str:
    # Compact, and ' < > & stay readable: DAX names are full of quotes.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def format_table_name(name: Any) -> str:
    return "'" + text_of(name).replace("'", "''") + "'"


def format_column_name(name: Any) -> str:
    return "[" + text_of(name).replace("]", "]]") + "]"


def convert_from_literal(value: Optional[str]) -> Optional[str]:
    """Plain value of a literal, for titles and modes: 'Sales' -> Sales, 10L -> 10."""
    if value is None:
        return None
    match = re.match(r"^'(.*)'$", value, re.I)
    if match:
        return match.group(1).replace("''", "'")
    match = re.match(r"^datetime'(.*)'$", value, re.I)
    if match:
        return match.group(1)
    match = re.match(r"^(-?[0-9.]+(?:[eE][+-]?[0-9]+)?)[LDM]$", value, re.I)
    if match:
        return match.group(1)
    return value


def format_literal(value: Optional[str]) -> str:
    """A literal as DAX: strings in double quotes, datetimes as dt"...", numbers bare, null as BLANK()."""
    value = "" if value is None else value
    if value.lower() == "null":
        return "BLANK()"
    if value in ("true", "false"):
        return value.upper() + "()"
    match = re.match(r"^'(.*)'$", value, re.I)
    if match:
        return '"' + match.group(1).replace("''", "'").replace('"', '""') + '"'
    match = re.match(r"^datetime'(\d{4}-\d{2}-\d{2})T00:00:00(?:\.0+)?'$", value, re.I)
    if match:
        return 'dt"' + match.group(1) + '"'
    match = re.match(r"^datetime'(.*)'$", value, re.I)
    if match:
        return 'dt"' + match.group(1) + '"'
    match = re.match(r"^(-?[0-9.]+(?:[eE][+-]?[0-9]+)?)[LDM]$", value, re.I)
    if match:
        return match.group(1)
    return value


def expr_kind(expr: Any) -> Optional[tuple]:
    # An expression container holds exactly one expression kind beside optional metadata.
    if not isinstance(expr, dict):
        return None
    for key, value in expr.items():
        if str(key).lower() not in META_KEYS:
            return str(key), value
    return None


def new_alias_map(sources: Any, parent: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    # Maps each query source name to its table; subquery sources keep their query for TOP N rendering.
    aliases = dict(parent or {})
    for source in items(sources):
        if source is None:
            continue
        name = text_of(p(source, "Name"))
        entity = p(source, "Entity")
        subquery = p(source, "Expression", "Subquery", "Query")
        if entity is not None:
            aliases[name] = text_of(entity)
        elif subquery is not None:
            aliases["#subquery:" + name] = subquery
            aliases[name] = name
    return aliases


def how_created(filter_: Any) -> str:
    value = p(filter_, "howCreated")
    if value is None:
        return "Auto"
    if isinstance(value, str) and not re.fullmatch(r"\d+", value):
        return value
    index = as_int(value)
    if 0 <= index < len(HOW_CREATED_NAMES):
        return HOW_CREATED_NAMES[index]
    return text_of(value)


def decode_text(data: bytes) -> str:
    for bom, encoding in BOMS:
        if data.startswith(bom):
            return data[len(bom):].decode(encoding, errors="replace")
    return data.decode("utf-8", errors="replace")


def read_text_file(full_path: str) -> str:
    if os.path.getsize(full_path) > MAX_FILE_BYTES:
        raise ReportError(f"{full_path} is larger than {MAX_FILE_BYTES} bytes.")
    with open(full_path, "rb") as handle:
        return decode_text(handle.read()).lstrip("\ufeff")


def sort_key(text: str) -> str:
    return text.lower()


class Summarizer:
    def __init__(self, max_text_length: int = 300) -> None:
        self.max_text_length = max_text_length
        self.unknown_kinds: Dict[str, int] = {}
        self.errors: List[str] = []
        self.warnings: List[str] = []

    def warn(self, message: str) -> None:
        if len(self.warnings) < 30 and message not in self.warnings:
            self.warnings.append(message)

    def error(self, message: str) -> None:
        if len(self.errors) < 30:
            self.errors.append(message)

    def limit(self, text: Optional[str], length: Optional[int] = None) -> str:
        if not text:
            return ""
        length = self.max_text_length if length is None else length
        clean = re.sub(r"\s+", " ", text).strip()
        return clean if len(clean) <= length else clean[:length] + "\u2026"

    # --- expressions ----------------------------------------------------------------------------

    def format_source(self, container: Any, aliases: Optional[Dict[str, Any]]) -> str:
        reference = p(container, "SourceRef")
        if reference is None:
            return self.format_expr(container, aliases)
        entity = p(reference, "Entity")
        if entity is None:
            source = text_of(p(reference, "Source"))
            entity = aliases[source] if aliases is not None and source in aliases else source
        return format_table_name(text_of(entity))

    def format_hierarchy(self, body: Any, aliases: Optional[Dict[str, Any]]) -> str:
        # Auto date/time hierarchies hang off a column (PropertyVariationSource); user hierarchies off a table.
        inner = p(body, "Expression")
        variation = p(inner, "PropertyVariationSource")
        if variation is not None:
            return self.format_source(p(variation, "Expression"), aliases) + format_column_name(p(variation, "Property"))
        return self.format_source(inner, aliases) + format_column_name(p(body, "Hierarchy"))

    def format_top_n(self, left: str, query: Any, aliases: Optional[Dict[str, Any]]) -> str:
        scope = new_alias_map(p(query, "From"), aliases)
        order = []
        for clause in items(p(query, "OrderBy")):
            direction = text_of(p(clause, "Direction"))
            suffix = " ASC" if direction.lower() in ("1", "ascending") else " DESC"
            order.append(self.format_expr(p(clause, "Expression"), scope) + suffix)
        text = f"TOP {text_of(p(query, 'Top'))} {left}"
        if order:
            text += " BY " + ", ".join(order)
        where = self.format_conditions(p(query, "Where"), scope)
        if where:
            text += f" WHERE {where}"
        return text

    def format_conditions(self, where: Any, aliases: Optional[Dict[str, Any]]) -> Optional[str]:
        parts = []
        for clause in items(where):
            condition = p(clause, "Condition")
            if condition is not None:
                text = self.format_expr(condition, aliases)
                if text:
                    parts.append(text)
        return " && ".join(parts) if parts else None

    def format_subquery_value(self, query: Any, aliases: Optional[Dict[str, Any]]) -> str:
        # A one-column subquery, as a textbox's dynamic value uses, stands for the column or measure it selects.
        select = items(p(query, "Select"))
        if len(select) != 1:
            return "subquery"
        return self.format_expr(select[0], new_alias_map(p(query, "From"), aliases))

    def format_expr(self, expr: Any, aliases: Optional[Dict[str, Any]]) -> str:
        kind = expr_kind(expr)
        if kind is None:
            return "?"
        name, body = kind
        key = name.lower()
        fx = self.format_expr

        def sub(*steps: str) -> str:
            return fx(p(body, *steps), aliases)

        if key == "sourceref":
            return self.format_source(expr, aliases)
        if key == "column":
            query = p(body, "Expression", "Subquery", "Query")
            if query is not None:
                return self.format_subquery_value(query, aliases)
            return self.format_source(p(body, "Expression"), aliases) + format_column_name(p(body, "Property"))
        if key == "measure":
            return format_column_name(p(body, "Property"))
        if key == "groupref":
            # A group column: the model column the report's grouping created, over the columns it groups.
            grouped = [fx(c, aliases) for c in items(p(body, "GroupedColumns"))]
            text = self.format_source(p(body, "Expression"), aliases) + format_column_name(p(body, "Property"))
            if grouped:
                text += f" (groups of {', '.join(grouped)})"
            return text
        if key == "aggregation":
            function = p(body, "Function")
            label = AGGREGATE_NAMES.get(as_int(function)) if function is not None else None
            return f"{label or 'AGGREGATE' + text_of(function)}({sub('Expression')})"
        if key == "min":
            return f"MIN({sub('Expression')})"
        if key == "max":
            return f"MAX({sub('Expression')})"
        if key == "percentile":
            label = "PERCENTILE.EXC" if is_true(p(body, "Exclusive")) else "PERCENTILE.INC"
            return f"{label}({sub('Expression')}, {text_of(p(body, 'K'))})"
        if key == "hierarchy":
            return self.format_hierarchy(body, aliases)
        if key == "hierarchylevel":
            hierarchy = p(body, "Expression", "Hierarchy")
            base = self.format_hierarchy(hierarchy, aliases) if hierarchy is not None else sub("Expression")
            return base + "." + format_column_name(p(body, "Level"))
        if key == "propertyvariationsource":
            return self.format_source(p(body, "Expression"), aliases) + format_column_name(p(body, "Property"))
        if key == "literal":
            return format_literal(text_of(p(body, "Value")))
        if key == "and":
            return f"({sub('Left')} && {sub('Right')})"
        if key == "or":
            return f"({sub('Left')} || {sub('Right')})"
        if key == "not":
            return f"NOT ({sub('Expression')})"
        if key == "comparison":
            operator = COMPARISON_OPERATORS.get(as_int(p(body, "ComparisonKind")), "")
            return f"{sub('Left')} {operator} {sub('Right')}"
        if key == "between":
            value = sub("Expression")
            return f"({value} >= {sub('LowerBound')} && {value} <= {sub('UpperBound')})"
        if key == "in":
            left = [fx(item, aliases) for item in items(p(body, "Expressions"))]
            left_text = left[0] if len(left) == 1 else "(" + ", ".join(left) + ")"
            table = p(body, "Table")
            if table is not None:
                source = text_of(p(table, "SourceRef", "Source"))
                if aliases is not None and "#subquery:" + source in aliases:
                    return self.format_top_n(left_text, aliases["#subquery:" + source], aliases)
                return f"{left_text} IN {fx(table, aliases)}"
            tuples = []
            for row in items(p(body, "Values")):
                values = [fx(v, aliases) for v in items(row)]
                tuples.append(values[0] if len(values) == 1 else "(" + ", ".join(values) + ")")
            return f"{left_text} IN {{" + ", ".join(tuples) + "}"
        if key == "contains":
            return f"CONTAINSSTRING({sub('Left')}, {sub('Right')})"
        if key == "startswith":
            return f"STARTSWITH({sub('Left')}, {sub('Right')})"
        if key == "exists":
            return f"EXISTS({sub('Expression')})"
        if key == "now":
            return "NOW()"
        if key == "dateadd":
            unit = TIME_UNITS.get(as_int(p(body, "TimeUnit")), "")
            return f"DATEADD({sub('Expression')}, {text_of(p(body, 'Amount'))}, {unit})"
        if key == "datespan":
            return f"DATESPAN({sub('Expression')}, {TIME_UNITS.get(as_int(p(body, 'TimeUnit')), '')})"
        if key == "arithmetic":
            operator = ARITHMETIC_OPERATORS.get(as_int(p(body, "Operator")), "")
            return f"({sub('Left')} {operator} {sub('Right')})"
        if key == "floor":
            return f"FLOOR({sub('Expression')}, {text_of(p(body, 'Size'))})"
        if key == "discretize":
            return f"DISCRETIZE({sub('Expression')}, {text_of(p(body, 'Count'))})"
        if key == "scopedeval":
            return f"SCOPEDEVAL({sub('Expression')})"
        if key == "filteredeval":
            filters = self.format_conditions(p(body, "Filters"), aliases)
            return f"CALCULATE({sub('Expression')}{', ' + filters if filters else ''})"
        if key == "sparklinedata":
            return f"SPARKLINE({sub('Measure')})"
        if key == "nativevisualcalculation":
            return (f"{format_column_name(p(body, 'Name'))} = visual calculation: "
                    f"{self.limit(text_of(p(body, 'Expression')), 160)}")
        if key == "nativemeasure":
            return f"native measure: {self.limit(text_of(p(body, 'Expression')), 160)}"
        if key == "nativecolumn":
            return f"native column: {self.limit(text_of(p(body, 'Expression')), 160)}"
        if key == "selectref":
            return format_column_name(p(body, "ExpressionName"))
        if key == "subquery":
            return self.format_subquery_value(p(body, "Query"), aliases)
        if key == "conditional":
            cases = [f"{fx(p(c, 'Condition'), aliases)}, {fx(p(c, 'Value'), aliases)}" for c in items(p(body, "Cases"))]
            default = p(body, "DefaultValue")
            if default is not None:
                cases.append(fx(default, aliases))
            return f"SWITCH(TRUE(), {', '.join(cases)})"
        if key not in OPAQUE_KINDS:
            known = next((k for k in self.unknown_kinds if k.lower() == key), name)
            self.unknown_kinds[known] = self.unknown_kinds.get(known, 0) + 1
        return f"<{name}>"

    # --- filters, formatting objects, visuals ---------------------------------------------------

    def filter_field(self, filter_: Any) -> Optional[str]:
        # PBIR names the filtered field `field`; the legacy layout names it `expression`.
        field = p(filter_, "field")
        if field is None:
            field = p(filter_, "expression")
        return None if field is None else self.format_expr(field, None)

    def format_filter_container(self, filter_: Any) -> Optional[str]:
        # A filter-pane entry as a condition; a field with no condition filters nothing and is left out.
        definition = p(filter_, "filter")
        if definition is None:
            return None
        text = self.format_conditions(p(definition, "Where"), new_alias_map(p(definition, "From"), None))
        if not text or not text.strip():
            return None
        notes = []
        if how_created(filter_).lower() == "drillthrough":
            notes.append("drillthrough, last value drilled")
        if is_true(p(filter_, "isHiddenInViewMode")):
            notes.append("hidden")
        if notes:
            text += " [" + "; ".join(notes) + "]"
        return text

    def filters(self, entries: Any) -> List[str]:
        return [t for t in (self.format_filter_container(f) for f in items(entries)) if t]

    def object_value(self, objects: Any, name: str, prop: str) -> Optional[str]:
        # A formatting property: a literal's plain value, or "=expression" when it is bound to data.
        for entry in items(p(objects, name)):
            value = p(entry, "properties", prop)
            if value is None:
                continue
            literal = p(value, "expr", "Literal", "Value")
            if literal is not None:
                return convert_from_literal(text_of(literal))
            expression = p(value, "expr")
            if expression is not None:
                return "=" + self.format_expr(expression, None)
        return None

    def text_run_text(self, run: Any, objects: Any) -> str:
        value = p(run, "value")
        if value is None:
            return ""
        if not isinstance(value, (dict, list)):
            return text_of(value)
        # A dynamic value points at a property of another formatting object, matched by selector id.
        name = text_of(p(value, "propertyIdentifier", "objectName"))
        prop = text_of(p(value, "propertyIdentifier", "propertyName"))
        selector = text_of(p(value, "selector", "id"))
        if name and prop:
            for entry in items(p(objects, name)):
                if text_of(p(entry, "selector", "id")).lower() != selector.lower():
                    continue
                expression = p(entry, "properties", prop, "expr")
                if expression is not None:
                    return "{" + self.format_expr(expression, None) + "}"
        return "{dynamic value}"

    def textbox_text(self, objects: Any) -> Optional[str]:
        paragraphs = []
        for general in items(p(objects, "general")):
            for paragraph in items(p(general, "properties", "paragraphs")):
                paragraphs.append("".join(self.text_run_text(r, objects) for r in items(p(paragraph, "textRuns"))).strip())
        text = " | ".join(t for t in paragraphs if t)
        return self.limit(text) if text.strip() else None

    def saved_selection(self, objects: Any) -> Optional[str]:
        # A slicer's saved selection lives in objects.general[0].properties.filter (wrapping the filter definition).
        for general in items(p(objects, "general")):
            filter_ = p(general, "properties", "filter")
            if filter_ is None:
                continue
            definition = p(filter_, "filter")
            if definition is None:
                definition = filter_
            text = self.format_conditions(p(definition, "Where"), new_alias_map(p(definition, "From"), None))
            if text:
                return text
        return None

    def visual_summary(self, visual_type: Any, fields: List[str], sort: List[str], filters: List[str],
                       objects: Any, container_objects: Any, hidden: Any) -> Dict[str, Any]:
        visual_type = text_of(visual_type)
        summary: Dict[str, Any] = {"type": visual_type}
        title = self.object_value(container_objects, "title", "text")
        if title:
            summary["title"] = self.limit(title, 160)
        if fields:
            summary["fields"] = list(fields)
        if sort:
            summary["sort"] = list(sort)
        if filters:
            summary["filters"] = list(filters)
        selection = self.saved_selection(objects)
        if re.search("slicer", visual_type, re.I):
            mode = self.object_value(objects, "data", "mode")
            if mode:
                summary["mode"] = mode
            if selection:
                if ieq(self.object_value(objects, "general", "isInvertedSelectionMode"), "true"):
                    selection = f"all except {selection}"
                summary["selection"] = selection
            else:
                summary["selection"] = "none (all values)"
                start = self.object_value(objects, "data", "startDate")
                end = self.object_value(objects, "data", "endDate")
                if start or end:
                    summary["note"] = (f"start/end dates ({start or ''} to {end or ''}) without a saved filter "
                                       "are leftovers that filter nothing")
        elif selection:
            summary["selection"] = selection
        if visual_type.lower() == "textbox":
            text = self.textbox_text(objects)
            if text:
                summary["text"] = text
        link: Dict[str, str] = {}
        for name in ("type", "navigationSection", "drillthroughSection", "bookmark"):
            value = self.object_value(container_objects, "visualLink", name)
            if value:
                link[name] = value
        if "type" in link and not ieq(self.object_value(container_objects, "visualLink", "show"), "false"):
            summary["link"] = link
        if is_true(hidden):
            summary["hidden"] = True
        return summary

    @staticmethod
    def format_field(role: str, expression: str, label: Any, active: Any, hidden: Any) -> str:
        text = f"{role}: {expression}"
        if text_of(label).strip():
            text += f" (label: {text_of(label)})"
        if is_true(active):
            text += " (active)"
        if is_true(hidden):
            text += " (hidden)"
        return text

    def read_legacy_visual(self, container: Any) -> Optional[Dict[str, Any]]:
        config = parse_json_text(p(container, "config"))
        if config is None:
            self.error("A visual container config is not JSON.")
            return None
        visual = p(config, "singleVisual")
        if visual is None:
            return None
        query = p(visual, "prototypeQuery")
        aliases = new_alias_map(p(query, "From"), None)
        selects = {}
        for item in items(p(query, "Select")):
            name = p(item, "Name")
            if name is not None:
                selects[text_of(name)] = item
        fields = []
        projections = p(visual, "projections")
        if isinstance(projections, dict):
            for role, entries in projections.items():
                for projection in items(entries):
                    reference = text_of(p(projection, "queryRef"))
                    expression = self.format_expr(selects[reference], aliases) if reference in selects else reference
                    label = p(visual, "columnProperties", reference, "displayName")
                    fields.append(self.format_field(role, expression, label, p(projection, "active"), None))
        sort = []
        if not is_true(p(visual, "hasDefaultSort")):
            for clause in items(p(query, "OrderBy")):
                suffix = " ASC" if text_of(p(clause, "Direction")) == "1" else " DESC"
                sort.append(self.format_expr(p(clause, "Expression"), aliases) + suffix)
        filters = self.filters(parse_json_text(p(container, "filters")))
        return self.visual_summary(p(visual, "visualType"), fields, sort, filters, p(visual, "objects"),
                                   p(visual, "vcObjects"), p(config, "isHidden"))

    def read_pbir_visual(self, document: Any) -> Optional[Dict[str, Any]]:
        visual = p(document, "visual")
        if visual is None:
            return None
        fields = []
        state = p(visual, "query", "queryState")
        if isinstance(state, dict):
            for role, value in state.items():
                for projection in items(p(value, "projections")):
                    expression = self.format_expr(p(projection, "field"), None)
                    fields.append(self.format_field(role, expression, p(projection, "displayName"),
                                                    p(projection, "active"), p(projection, "hidden")))
                for parameter in items(p(value, "fieldParameters")):
                    fields.append(f"{role}: field parameter {self.format_expr(p(parameter, 'parameterExpr'), None)}")
        sort = []
        if not is_true(p(visual, "query", "sortDefinition", "isDefaultSort")):
            for clause in items(p(visual, "query", "sortDefinition", "sort")):
                ascending = text_of(p(clause, "direction")).lower() in ("1", "ascending")
                sort.append(self.format_expr(p(clause, "field"), None) + (" ASC" if ascending else " DESC"))
        filters = self.filters(p(document, "filterConfig", "filters"))
        return self.visual_summary(p(visual, "visualType"), fields, sort, filters, p(visual, "objects"),
                                   p(visual, "visualContainerObjects"), p(document, "isHidden"))

    # --- pages and bookmarks --------------------------------------------------------------------

    @staticmethod
    def new_page(name: str, title: str, page_type: str, hidden: bool) -> Dict[str, Any]:
        return {"name": name, "title": title, "type": page_type, "hidden": hidden, "filters": [],
                "drillthrough": [], "reachedBy": [], "text": [], "visuals": [], "seen": {}, "links": [],
                "containers": 0, "decorations": 0}

    @staticmethod
    def add_visual(page: Dict[str, Any], summary: Optional[Dict[str, Any]]) -> None:
        page["containers"] += 1
        if summary is None:
            return
        if "link" in summary:
            page["links"].append(summary.pop("link"))
        if summary["type"].lower() in DECORATION_TYPES:
            page["decorations"] += 1
            if "text" in summary and summary["text"] not in page["text"]:
                page["text"].append(summary["text"])
            return
        key = to_json({k: v for k, v in summary.items() if k not in ("title", "hidden")}).lower()
        if key in page["seen"]:
            first = page["seen"][key]
            first["count"] = first.get("count", 1) + 1
            if "title" not in first and "title" in summary:
                first["title"] = summary["title"]
            return
        page["seen"][key] = summary
        page["visuals"].append(summary)

    def add_drillthrough_fields(self, page: Dict[str, Any], filters: Any) -> None:
        for filter_ in items(filters):
            if how_created(filter_).lower() != "drillthrough":
                continue
            field = self.filter_field(filter_)
            if field and field not in page["drillthrough"]:
                page["drillthrough"].append(field)

    def bookmarks(self, entries: Any, titles: Dict[str, str]) -> List[Dict[str, Any]]:
        # Flattens bookmark groups; each bookmark keeps its page and the filters and slicer selections it saves.
        result: List[Dict[str, Any]] = []
        pending = [item for item in items(entries) if item is not None]
        index = 0
        while index < len(pending) and len(result) < 100:
            bookmark = pending[index]
            index += 1
            pending.extend(child for child in items(p(bookmark, "children")) if child is not None)
            state = p(bookmark, "explorationState")
            if state is None:
                continue
            section = text_of(p(state, "activeSection"))
            saved: List[str] = []
            for entries_ in (p(state, "filters", "byExpr"), p(state, "sections", section, "filters", "byExpr")):
                for filter_ in items(entries_):
                    text = self.format_filter_container(filter_)
                    if text and text not in saved:
                        saved.append(text)
            containers = p(state, "sections", section, "visualContainers")
            if isinstance(containers, dict):
                for container in containers.values():
                    selection = self.saved_selection(p(container, "singleVisual", "objects", "merge"))
                    if selection and f"slicer: {selection}" not in saved:
                        saved.append(f"slicer: {selection}")
            entry: Dict[str, Any] = {"name": text_of(p(bookmark, "displayName")), "id": text_of(p(bookmark, "name")),
                                     "section": section}
            if section not in titles:
                self.warn("Some bookmarks open pages that are no longer in the report; they are left out.")
                continue
            entry["page"] = titles[section]
            if saved:
                entry["saved"] = saved[:8]
            result.append(entry)
        return result

    @staticmethod
    def complete_pages(pages: List[Dict[str, Any]], bookmarks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        # Records how end users reach each hidden page, then drops the working fields.
        by_name = {page["name"]: page for page in pages}
        bookmark_by_id = {bookmark["id"]: bookmark for bookmark in bookmarks}
        for page in pages:
            for link in page["links"]:
                target = how = None
                kind = text_of(link.get("type")).lower()
                if kind == "pagenavigation":
                    target, how = link.get("navigationSection"), f"navigation button on {page['title']}"
                elif kind == "drillthrough":
                    target, how = link.get("drillthroughSection"), f"drillthrough button on {page['title']}"
                elif kind == "bookmark":
                    bookmark = bookmark_by_id.get(link.get("bookmark")) if "bookmark" in link else None
                    if bookmark is not None:
                        target, how = bookmark["section"], f"bookmark button '{bookmark['name']}' on {page['title']}"
                if (target and target in by_name and not ieq(target, page["name"])
                        and how not in by_name[target]["reachedBy"]):
                    by_name[target]["reachedBy"].append(how)
        by_bookmark: Dict[str, List[str]] = {}
        for bookmark in bookmarks:
            if bookmark["section"] in by_name:
                by_bookmark.setdefault(bookmark["section"], []).append(f"'{bookmark['name']}'")
        for section, names in by_bookmark.items():
            text = "bookmarks " + ", ".join(names[:5])
            if len(names) > 5:
                text += f" (+{len(names) - 5} more)"
            by_name[section]["reachedBy"].append(text)
        output = []
        for page in pages:
            if page["drillthrough"]:
                if page["type"] == "page":
                    page["type"] = "drillthrough"
                page["reachedBy"].insert(0, "drillthrough on " + ", ".join(page["drillthrough"]))
            entry: Dict[str, Any] = {"name": page["name"], "title": page["title"]}
            if page["type"] != "page":
                entry["type"] = page["type"]
            if page["hidden"]:
                entry["hidden"] = True
            if page["filters"]:
                entry["filters"] = list(page["filters"])
            if page["drillthrough"]:
                entry["drillthrough"] = list(page["drillthrough"])
            if page["hidden"] and page["reachedBy"]:
                entry["reachedBy"] = list(page["reachedBy"])
            if page["text"]:
                entry["text"] = page["text"][:12]
            entry["visuals"] = list(page["visuals"])
            output.append(entry)
        return output

    def report_measures(self, entities: List[Any]) -> List[Dict[str, Any]]:
        return [{"table": text_of(p(entity, "name")), "name": text_of(p(measure, "name")),
                 "expression": self.limit(text_of(p(measure, "expression")), self.max_text_length * 2)}
                for entity in entities for measure in items(p(entity, "measures"))]

    # --- the two layouts ------------------------------------------------------------------------

    def read_legacy_report(self, report: Any) -> Dict[str, Any]:
        config = parse_json_text(p(report, "config"))
        sections = sorted(items(p(report, "sections")),
                          key=lambda s: 0 if p(s, "ordinal") is None else as_int(p(s, "ordinal")))
        titles = {text_of(p(s, "name")): text_of(p(s, "displayName")) for s in sections}
        pages = []
        for section in sections:
            name = text_of(p(section, "name"))
            try:
                section_config = parse_json_text(p(section, "config"))
                page_type = {"1": "tooltip", "2": "drillthrough"}.get(text_of(p(section_config, "type")), "page")
                hidden = text_of(p(section_config, "visibility")) == "1"
                page = self.new_page(name, text_of(p(section, "displayName")), page_type, hidden)
                filters = parse_json_text(p(section, "filters"))
                page["filters"] = self.filters(filters)
                self.add_drillthrough_fields(page, filters)
                for container in items(p(section, "visualContainers")):
                    try:
                        self.add_visual(page, self.read_legacy_visual(container))
                    except Exception as error:  # one bad visual must not lose the page
                        self.error(f"Page '{page['title']}': a visual failed to parse: {error}")
                pages.append(page)
            except Exception as error:
                self.error(f"Page '{name}' failed to parse: {error}")
        bookmarks = self.bookmarks(p(config, "bookmarks"), titles)
        active_index = p(config, "activeSectionIndex")
        active = None
        if active_index is not None and as_int(active_index) < len(sections):
            active = text_of(p(sections[as_int(active_index)], "displayName"))
        entities = [e for extension in items(p(config, "modelExtensions")) for e in items(p(extension, "entities"))]
        return {"layout": "PBIR-Legacy", "opensOn": active, "filters": self.filters(parse_json_text(p(report, "filters"))),
                "measures": self.report_measures(entities), "bookmarks": bookmarks, "pages": pages}

    def read_pbir_report(self, files: Dict[str, str]) -> Dict[str, Any]:
        pages_meta = parse_json_text(files.get("pages/pages.json"))
        page_docs: Dict[str, Any] = {}
        for key in files:
            match = re.match(r"^pages/([^/]+)/page\.json$", key, re.I)
            if match:
                page_docs[match.group(1)] = parse_json_text(files[key])
        order: List[str] = []
        for name in items(p(pages_meta, "pageOrder")):
            if text_of(name) in page_docs:
                order.append(text_of(name))
        rest = [k for k in page_docs if k not in order]
        order.extend(sorted(rest, key=lambda k: sort_key(text_of(p(page_docs[k], "displayName")))))
        titles = {}
        for folder in order:
            document = page_docs[folder]
            titles[text_of(p(document, "name")) or folder] = text_of(p(document, "displayName"))
        pages = []
        for folder in order:
            try:
                document = page_docs[folder]
                if document is None:
                    self.error(f"Page folder '{folder}' has no readable page.json.")
                    continue
                page_id = text_of(p(document, "name")) or folder
                page_type = {"tooltip": "tooltip", "drillthrough": "drillthrough"}.get(
                    text_of(p(document, "type")).lower(), "page")
                binding = text_of(p(document, "pageBinding", "type")).lower()
                if page_type == "page" and binding in ("drillthrough", "tooltip"):
                    page_type = binding
                page = self.new_page(page_id, text_of(p(document, "displayName")), page_type,
                                     ieq(text_of(p(document, "visibility")), "HiddenInViewMode"))
                filters = p(document, "filterConfig", "filters")
                page["filters"] = self.filters(filters)
                self.add_drillthrough_fields(page, filters)
                for parameter in items(p(document, "pageBinding", "parameters")):
                    field = p(parameter, "fieldExpr")
                    if field is not None:
                        text = self.format_expr(field, None)
                        if text not in page["drillthrough"]:
                            page["drillthrough"].append(text)
                prefix = f"pages/{folder}/visuals/"
                for key in sorted((k for k in files if k.startswith(prefix) and k.endswith("/visual.json")), key=sort_key):
                    try:
                        self.add_visual(page, self.read_pbir_visual(parse_json_text(files[key])))
                    except Exception as error:  # one bad visual must not lose the page
                        self.error(f"Page '{page['title']}': visual {key} failed to parse: {error}")
                pages.append(page)
            except Exception as error:
                self.error(f"Page folder '{folder}' failed to parse: {error}")
        bookmark_keys = sorted((k for k in files if re.match(r"^bookmarks/.+\.bookmark\.json$", k, re.I)), key=sort_key)
        bookmark_docs = [d for d in (parse_json_text(files[k]) for k in bookmark_keys) if d is not None]
        bookmarks = self.bookmarks(bookmark_docs, titles)
        report_doc = parse_json_text(files.get("report.json"))
        active_name = text_of(p(pages_meta, "activePageName"))
        return {"layout": "PBIR", "opensOn": titles.get(active_name) if active_name else None,
                "filters": self.filters(p(report_doc, "filterConfig", "filters")),
                "measures": self.report_measures(items(p(parse_json_text(files.get("reportExtensions.json")), "entities"))),
                "bookmarks": bookmarks, "pages": pages}

    # --- input ----------------------------------------------------------------------------------

    def add_part_files(self, document: Any, files: Dict[str, str]) -> None:
        parts = items(p(document, "definition", "parts")) or items(p(document, "parts"))
        for part in parts:
            path, payload, payload_type = (text_of(p(part, k)) for k in ("path", "payload", "payloadType"))
            if not path or not payload:
                continue
            path = path.replace("\\", "/").lstrip("/")
            if not re.search(r"\.(json|pbir)$", path, re.I):
                continue
            if payload_type and payload_type.lower() != "inlinebase64":
                self.warn(f"Skipped part {path} with payload type {payload_type}.")
                continue
            try:
                data = base64.b64decode(re.sub(r"\s", "", payload), validate=True)
            except (binascii.Error, ValueError):
                self.warn(f"Skipped part {path} with an invalid payload.")
                continue
            files[path] = data.decode("utf-8", errors="replace").lstrip("\ufeff")

    def summarize(self, files: Dict[str, str], source: str) -> Dict[str, Any]:
        pbir = {k[len("definition/"):]: v for k, v in files.items() if k.startswith("definition/")}
        if "report.json" in pbir or any(k.lower().startswith("pages/") for k in pbir):
            report = self.read_pbir_report(pbir)
        elif "report.json" in files:
            document = parse_json_text(files["report.json"])
            if document is None:
                raise ReportError("report.json is not JSON.")
            report = self.read_legacy_report(document)
        else:
            raise ReportError("The input has no report.json or definition/ folder.")

        pages = report["pages"]
        stats: Dict[str, Any] = {
            "pages": len(pages),
            "visible": sum(1 for pg in pages if not pg["hidden"]),
            "drillthrough": sum(1 for pg in pages if pg["type"] == "drillthrough" or pg["drillthrough"]),
            "tooltip": sum(1 for pg in pages if pg["type"] == "tooltip"),
            "containers": sum(pg["containers"] for pg in pages),
            "dataVisuals": sum(len(pg["visuals"]) for pg in pages),
            "slicers": sum(1 for pg in pages for v in pg["visuals"] if re.search("slicer", v["type"], re.I)),
        }
        result: Dict[str, Any] = {"source": source, "layout": report["layout"]}
        if report["opensOn"]:
            result["opensOn"] = report["opensOn"]
        if report["filters"]:
            result["reportFilters"] = report["filters"]
        if report["measures"]:
            result["reportMeasures"] = report["measures"]
        bookmarks = report["bookmarks"]
        completed = self.complete_pages(pages, bookmarks)
        if bookmarks:
            # Bookmarks that open the same page with the same saved state are listed once.
            groups: Dict[str, Dict[str, Any]] = {}
            for bookmark in bookmarks:
                saved = bookmark.get("saved", [])
                group = groups.setdefault(bookmark["page"] + "|" + "|".join(saved),
                                          {"names": [], "page": bookmark["page"], "saved": saved})
                group["names"].append(bookmark["name"])
            result["bookmarks"] = []
            for group in groups.values():
                names = group["names"]
                entry: Dict[str, Any] = {"names": "; ".join(names[:6]) + (f" (+{len(names) - 6} more)" if len(names) > 6 else ""),
                                         "page": group["page"]}
                if group["saved"]:
                    entry["saved"] = group["saved"]
                result["bookmarks"].append(entry)
        if self.unknown_kinds:
            stats["unknownExpressionKinds"] = self.unknown_kinds
        if self.errors:
            stats["errors"] = self.errors
        if self.warnings:
            stats["warnings"] = self.warnings
        result["stats"] = stats
        result["pages"] = completed
        return result


# --- export through the Fabric REST API ---------------------------------------------------------

class Reply:
    def __init__(self, status: int, body: Any, text: str, headers: Dict[str, str], url: str) -> None:
        self.status = status
        self.body = body
        self.text = text
        self.headers = headers
        location = headers.get("location")
        self.location = urllib.parse.urljoin(url, location) if location else None
        self.retry_after = retry_seconds(headers.get("retry-after"))


def retry_seconds(value: Optional[str]) -> Optional[int]:
    try:
        return int(math.ceil(float(value))) if value is not None else None
    except ValueError:
        return None


class Exporter:
    def __init__(self, api_host: str, timeout_seconds: int, summarizer: Summarizer) -> None:
        self.api_host = api_host
        self.timeout_seconds = timeout_seconds
        self.summarizer = summarizer

    def send(self, method: str, url: str, body: Optional[bytes] = None) -> Reply:
        # Every request goes to the one validated Fabric API host.
        parts = urllib.parse.urlsplit(url)
        if (parts.scheme != "https" or (parts.hostname or "") != self.api_host or parts.username
                or parts.port not in (None, 443)):
            raise ReportError(f"Refusing a request to {parts.scheme}://{parts.hostname or ''}.")
        for attempt in range(1, 5):
            try:
                response = fabric_rest.request(method, url, body=body, retries=0)
                reply = Reply(response.status, response.body, response.text, response.headers, url)
            except fabric_rest.RestError as error:
                if error.status is None:
                    raise ReportError(str(error))
                text = json.dumps(error.body) if error.body is not None else str(error)
                reply = Reply(error.status, error.body, text, error.headers, url)
            if reply.status in (429, 503) and attempt < 4:
                time.sleep(min(max(reply.retry_after or 0, 2), 30))
                continue
            return reply
        raise ReportError(f"{method} {url} kept failing.")  # pragma: no cover

    def error_text(self, reply: Reply) -> str:
        body = reply.body if isinstance(reply.body, dict) else parse_json_text(reply.text)
        for path in (("errorCode",), ("error", "code"), ("error", "message"), ("message",)):
            value = p(body, *path)
            if isinstance(value, str):
                return f"HTTP {reply.status} {self.summarizer.limit(value, 200)}"
        return f"HTTP {reply.status}"

    def export(self, workspace_id: str, report_id: str) -> Any:
        # Get Report Definition: a read-only export. 202 means a long-running operation to poll, then GET its result.
        url = f"https://{self.api_host}/v1/workspaces/{workspace_id}/reports/{report_id}/getDefinition"
        reply = self.send("POST", url, b"{}")
        if reply.status == 202:
            # The service can return the operation on a regional redirect host. Poll the same operation on the
            # API host instead, preferring x-ms-operation-id, so the token never leaves the validated host.
            operation = reply.location
            operation_id = reply.headers.get("x-ms-operation-id")
            if not (operation_id and re.fullmatch(GUID_PATTERN, operation_id)) and operation:
                match = re.search(rf"/operations/({GUID_PATTERN})(?:/|$)", urllib.parse.urlsplit(operation).path, re.I)
                operation_id = match.group(1) if match else None
            if operation_id and re.fullmatch(GUID_PATTERN, operation_id):
                operation = f"https://{self.api_host}/v1/operations/{operation_id}"
            if operation is None:
                raise ReportError("The export was accepted without an operation to poll.")
            deadline = time.monotonic() + self.timeout_seconds
            wait = reply.retry_after
            while True:
                if time.monotonic() > deadline:
                    raise ReportError(f"The export did not finish within {self.timeout_seconds} seconds.")
                time.sleep(min(max(wait or 0, 1), 5))
                state = self.send("GET", operation)
                if state.status == 202:
                    wait = state.retry_after
                    continue
                if state.status != 200:
                    raise ReportError(f"Export status: {self.error_text(state)}")
                if p(state.body, "definition") is not None:
                    reply = state
                    break
                status = text_of(p(state.body, "status"))
                if status.lower() == "succeeded":
                    parts = urllib.parse.urlsplit(operation)
                    result = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/") + "/result", "", ""))
                    if state.location and (urllib.parse.urlsplit(state.location).hostname or "") == self.api_host:
                        result = state.location
                    reply = self.send("GET", result)
                    break
                if status.lower() in ("failed", "canceled", "cancelled"):
                    raise ReportError(f"Export {status.lower()}: {self.error_text(state)}")
                wait = state.retry_after
        if reply.status in (401, 403):
            raise ReportError(f"{self.error_text(reply)}. Exporting a report definition needs Read and Write on the "
                              "report, and an encrypted sensitivity label blocks it.")
        if reply.status != 200:
            raise ReportError(f"The export failed: {self.error_text(reply)}")
        return reply.body if isinstance(reply.body, (dict, list)) else parse_json_text(reply.text)


def resolve_target(report_url: Optional[str], workspace_id: Optional[str], report_id: Optional[str],
                   api_host: Optional[str]) -> Dict[str, str]:
    target = {"workspace_id": workspace_id or "", "report_id": report_id or "", "api_host": api_host or ""}
    if report_url and report_url.strip():
        parts = urllib.parse.urlsplit(report_url.strip())
        if not parts.scheme or not (parts.netloc or parts.path):
            raise ReportError("--report-url must be the report's full link.")
        if re.search(r"/rdlreports/", parts.path, re.I):
            raise ReportError("This is a paginated report link; this script reads Power BI reports only.")
        match = re.search(rf"/groups/(me|{GUID_PATTERN})/reports/({GUID_PATTERN})(?:/|$)", parts.path, re.I)
        if not match:
            raise ReportError("--report-url must contain /groups/{workspaceId}/reports/{reportId}.")
        if match.group(1).lower() != "me":
            target["workspace_id"] = match.group(1)
        target["report_id"] = match.group(2)
    if report_url and report_url.strip():
        # The link selects its environment; an explicit --api-host must agree, never a silent production fallback.
        try:
            link_host = fabric_rest.api_host_from_link(report_url.strip())
        except ValueError as error:
            raise ReportError(str(error)) from None
        if target["api_host"].strip() and target["api_host"].strip().lower() != link_host:
            raise ReportError("--api-host must match the environment selected by --report-url.")
        target["api_host"] = link_host
    if not target["api_host"].strip():
        target["api_host"] = DEFAULT_API_HOST
    target["api_host"] = target["api_host"].strip().lower()
    if not re.fullmatch(r"[a-z0-9-]+\.fabric\.microsoft\.com", target["api_host"]):
        raise ReportError(f"--api-host must be a Fabric REST API host, such as {DEFAULT_API_HOST}.")
    if not re.fullmatch(GUID_PATTERN, target["report_id"]):
        raise ReportError("Provide --report-url, or --workspace-id and --report-id as GUIDs.")
    if not re.fullmatch(GUID_PATTERN, target["workspace_id"]):
        raise ReportError("A /groups/me/ link names no workspace: pass --workspace-id with the workspace GUID.")
    return target


def input_files(args: argparse.Namespace, summarizer: Summarizer) -> tuple:
    """Return a map of definition files keyed like an export: 'report.json' (legacy) or 'definition/...' (PBIR)."""
    files: Dict[str, str] = {}
    if args.path and args.path.strip():
        full = os.path.abspath(args.path)
        if os.path.isdir(full):
            root = None
            if os.path.exists(os.path.join(full, "definition", "report.json")):
                root = os.path.join(full, "definition")
            elif os.path.exists(os.path.join(full, "report.json")) and os.path.exists(os.path.join(full, "pages")):
                root = full
            elif os.path.exists(os.path.join(full, "report.json")):
                files["report.json"] = read_text_file(os.path.join(full, "report.json"))
            else:
                raise ReportError(f"No report definition found in {full} (expected definition/report.json or report.json).")
            if root is not None:
                found = []
                for folder, dirs, names in os.walk(root):
                    dirs.sort()
                    found.extend(os.path.join(folder, n) for n in sorted(names) if n.lower().endswith(".json"))
                for file in found[:20000]:
                    relative = os.path.relpath(file, root).replace("\\", "/")
                    files[f"definition/{relative}"] = read_text_file(file)
            return files, full
        if not os.path.isfile(full):
            raise ReportError(f"Path not found: {full}")
        text = read_text_file(full)
        document = parse_json_text(text)
        if document is None:
            raise ReportError(f"{full} is not JSON.")
        if p(document, "sections") is not None:
            files["report.json"] = text
        else:
            summarizer.add_part_files(document, files)
        if not files:
            raise ReportError(f"{full} is neither a definition export nor a legacy report.json.")
        return files, full
    target = resolve_target(args.report_url, args.workspace_id, args.report_id, args.api_host)
    exporter = Exporter(target["api_host"], args.timeout_seconds, summarizer)
    summarizer.add_part_files(exporter.export(target["workspace_id"], target["report_id"]), files)
    if not files:
        raise ReportError("The export returned no definition files.")
    return files, f"report {target['report_id']} in workspace {target['workspace_id']}"


def to_page_lines(result: Dict[str, Any]) -> str:
    # Valid JSON with one page per line, so a reader can search or view one page at a time.
    pages = result.pop("pages")
    head = to_json(result)
    opening = head[:-1] + ',"pages":['
    if not pages:
        return opening + "]}"
    return opening + "\n" + ",\n".join(to_json(page) for page in pages) + "\n]}"


def ranged(low: int, high: int):
    def check(value: str) -> int:
        try:
            number = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError(f"invalid integer: {value!r}")
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return number
    return check


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="extract_report_definition.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", nargs="?", help="A saved export, legacy report.json, PBIR definition folder, or *.Report folder.")
    parser.add_argument("--path", dest="path_option", metavar="PATH", help="Same as the positional PATH.")
    parser.add_argument("--report-url", help="The report's Power BI or Fabric link (/groups/{ws}/reports/{id}).")
    parser.add_argument("--workspace-id", help="Workspace GUID (with --report-id, or for a /groups/me/ link).")
    parser.add_argument("--report-id", help="Report GUID.")
    parser.add_argument("--api-host", help=f"Fabric REST API host. Defaults to {DEFAULT_API_HOST}.")
    parser.add_argument("--output-path", help="Write the JSON here and print a short summary instead.")
    parser.add_argument("--timeout-seconds", type=ranged(30, 900), default=180,
                        help="How long to poll a long-running export (30-900; default 180).")
    parser.add_argument("--max-text-length", type=ranged(40, 4000), default=300,
                        help="Characters kept of each text value (40-4000; default 300).")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.path and args.path_option:
        parser.error("pass PATH once, either positionally or with --path")
    args.path = args.path or args.path_option
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        summarizer = Summarizer(args.max_text_length)
        files, source = input_files(args, summarizer)
        result = summarizer.summarize(files, source)
        stats = result["stats"]
        text = to_page_lines(result)
        if args.output_path and args.output_path.strip():
            target = os.path.abspath(args.output_path)
            encoded = text.encode("utf-8")
            with open(target, "wb") as handle:
                handle.write(encoded)
            summary = {"output": target, "bytes": len(encoded), "layout": result["layout"]}
            summary.update(stats)
            text = to_json(summary)
        sys.stdout.write(text + "\n")
        return 0
    except Exception as error:
        frames = traceback.extract_tb(error.__traceback__)
        line = frames[-1].lineno if frames else None
        sys.stdout.write(to_json({"status": "error", "error": str(error), "line": line}) + "\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
