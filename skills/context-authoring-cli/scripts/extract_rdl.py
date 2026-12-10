#!/usr/bin/env python3
"""Summarizes a paginated report definition (.rdl): data sources, datasets, parameters, and layout.

Reads one .rdl file, or a saved getDefinition response whose definition.parts
hold the .rdl as InlineBase64 (after an HTTP 202, the operation's /result
body). Elements are read by name within the report's own namespace, so every
RDL schema version (2003, 2005, 2008, 2010, 2016) reads the same way. A
document type declaration is refused before any of its content is parsed, and
external entities are never resolved. Expressions and embedded code are
reported as text and never evaluated. Makes no network calls. Prints one JSON
document:

- schema: the report namespace and its version.
- dataSources: provider, connection string with credentials redacted (omitted when
  a credential can't be isolated), server,
  catalog, and for a Power BI semantic model its ID and host.
- dataSets: data source, role and users (data regions, parameter values or
  defaults, aggregate-scope expressions), command text (capped by
  --max-query-chars), query parameters with the report parameters they read and
  whether the query uses them, fields (data field or calculated value, and
  type), filters, and DAX cues: RDL macros with their query parameter, type,
  and the column they filter; the generated body row cap; other TOPN counts;
  and DEFINE MEASURE names.
- parameters: data type, multiValue, nullable, allowBlank, hidden, prompt,
  default (none, values, expression, or a dataset field), valid values (any,
  a list, or a dataset with value and label fields), and where the parameter
  is read: query parameters with the columns their macros filter, filters,
  and a count of other expressions.
- dataRegions: tables, matrices, lists, charts, gauges, maps, and custom items
  with their dataset (null when a nested region uses its parent's), parent,
  filters, sorts, groups, textbox rows with the row groups each repeats in,
  headers, chart and gauge values, formats, visibility, and no-rows message.
- textboxes: text outside data regions, such as titles and notes.
- report: description, language, variables that expressions read, embedded
  code function names, and unknown top-level elements. Also subreports and
  drillthroughs.
- warnings: anything skipped, cut, or not understood.

Values are the definition's own text; confirm any topic's evidence in the .rdl.
Python 3.9+, standard library only.

Example:
  python3 extract_rdl.py ./report.rdl --output-path ./rdl.json
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

MAX_INPUT_BYTES = 64 * 1024 * 1024
MAX_TEXT_CHARS = 1000
MAX_CELL_CHARS = 300
MAX_LIST_ITEMS = 200
MAX_ROWS = 60
MAX_ENTRIES = 100

XSI_NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"
REGION_NAMES = ("Tablix", "Table", "Matrix", "List", "Chart", "GaugePanel", "Map", "CustomReportItem")
ROW_NAMES = ("TablixRow", "TableRow", "MatrixRow")
# Keyed in lower case: these lookups ignore case.
AXIS_NAMES = {k.lower(): v for k, v in {
    "TablixRowHierarchy": "rows", "TablixColumnHierarchy": "columns", "TablixCorner": "corner",
    "Corner": "corner", "TableGroups": "rows", "Details": "rows", "RowGroupings": "rows",
    "ColumnGroupings": "columns", "ChartCategoryHierarchy": "categories", "ChartSeriesHierarchy": "series",
    "CategoryGroupings": "categories", "SeriesGroupings": "series", "DataRowHierarchy": "rows",
    "DataColumnHierarchy": "columns",
}.items()}
CATEGORY_NAMES = {k.lower(): v for k, v in {
    "QueryParameter": "query", "CommandText": "command", "Filter": "filter", "Style": "style",
    "ReportParameter": "parameter", "Variable": "variable",
}.items()}
KNOWN_TOP_LEVEL = {
    "Description", "Author", "AutoRefresh", "InitialPageName", "DataSources", "DataSets", "ReportParameters",
    "ReportParametersLayout", "Code", "CodeModules", "Classes", "EmbeddedImages", "Language", "CustomProperties",
    "Variables", "DeferVariableEvaluation", "ConsumeContainerWhitespace", "DataTransform", "DataSchema",
    "DataElementName", "DataElementStyle", "ReportSections", "Body", "Width", "Page", "PageHeader", "PageFooter",
    "PageHeight", "PageWidth", "InteractiveHeight", "InteractiveWidth", "LeftMargin", "RightMargin", "TopMargin",
    "BottomMargin", "Custom", "DocumentMapLabel",
}
COLUMN_PATTERN = r"(?:'(?:[^']|'')+'|[A-Za-z_][\w.]*)?\s*\[(?:[^\]]|\]\])+\]"
SECRET_KEYS = ("password|pwd|user ?id|uid|user ?name|user|account ?key|shared ?access ?key|shared ?access ?signature"
               "|sas ?token|client ?secret|secret|access ?token|token|api ?key")


def redact_connection_string(text: str) -> str:
    """Redact every credential value, honoring {brace} and quoted values with doubled closers."""
    out: List[str] = []
    i, n = 0, len(text)
    while i < n:
        eq, semi = text.find("=", i), text.find(";", i)
        if eq < 0 or 0 <= semi < eq:
            end = n if semi < 0 else semi + 1
            out.append(text[i:end])
            i = end
            continue
        key, k = text[i:eq], eq + 1
        while k < n and text[k] in " \t":
            k += 1
        if k < n and text[k] in "{\"'":
            close, m = "}" if text[k] == "{" else text[k], k + 1
            while m < n:
                if text[m] == close:
                    if text[m + 1:m + 2] == close:
                        m += 2
                        continue
                    m += 1
                    break
                m += 1
            k = m
        end = text.find(";", k)
        end = n if end < 0 else end
        if re.fullmatch(r"\s*(?:" + SECRET_KEYS + r")\s*", key, re.I):
            value = text[eq + 1:end]
            out.append(key + "=" + value[:len(value) - len(value.lstrip())] + "<redacted>")
        else:
            out.append(text[i:end])
        if end < n:
            out.append(";")
        i = end + 1
    return "".join(out)
BOMS = ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe\x00\x00", "utf-32-le"), (b"\x00\x00\xfe\xff", "utf-32-be"),
        (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"))


class RdlError(Exception):
    pass


class _RefuseDoctype(Exception):
    pass


class _Builder(ET.TreeBuilder):
    # Called when <!DOCTYPE starts, before any entity in it is declared or used.
    def doctype(self, name: Any, pubid: Any, system: Any) -> None:
        raise _RefuseDoctype()


def split_tag(tag: Any) -> tuple:
    if isinstance(tag, str) and tag.startswith("{"):
        ns, _, local = tag[1:].partition("}")
        return ns, local
    return "", tag


def local_name(node: Optional[ET.Element]) -> str:
    return "" if node is None else split_tag(node.tag)[1]


def inner_text(node: ET.Element) -> str:
    # Like XmlDocument.InnerText without preserved whitespace: whitespace-only text nodes are dropped.
    return "".join(t for t in node.itertext() if t.strip(" \t\r\n"))


def is_leaf(node: ET.Element) -> bool:
    return len(node) == 0


def is_nil(node: ET.Element) -> bool:
    return (node.get(XSI_NIL) or "").lower() == "true"


def unique(values: List[Any]) -> List[Any]:
    seen: List[Any] = []
    for value in values:
        if value not in seen:
            seen.append(value)
    return seen


def decode_text(data: bytes) -> str:
    for bom, encoding in BOMS:
        if data.startswith(bom):
            return data[len(bom):].decode(encoding, errors="replace")
    return data.decode("utf-8", errors="replace")


def json_prop(obj: Any, name: str) -> Any:
    # ConvertFrom-Json property access ignored case; keep that.
    if not isinstance(obj, dict):
        return None
    if name in obj:
        return obj[name]
    for key in obj:
        if isinstance(key, str) and key.lower() == name.lower():
            return obj[key]
    return None


def call_arguments(text: str, open_index: int) -> List[str]:
    """Split the arguments of the call whose opening parenthesis is at open_index, skipping
    nested calls, quoted names, strings, and bracketed columns."""
    found: List[str] = []
    depth = 0
    start = open_index + 1
    quote: Optional[str] = None
    for i in range(open_index + 1, len(text)):
        ch = text[i]
        if quote is not None:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "[":
            quote = "]"
        elif ch in ("(", "{"):
            depth += 1
        elif ch in (")", "}"):
            if depth == 0:
                found.append(text[start:i].strip())
                return found
            depth -= 1
        elif ch == "," and depth == 0:
            found.append(text[start:i].strip())
            start = i + 1
    return found


def dax_cues(text: Optional[str]) -> Dict[str, Any]:
    cues: Dict[str, Any] = {}
    if not text:
        return cues
    found: List[tuple] = []
    covered = set()
    pattern = (r"TREATAS\s*\(\s*\{\s*(RdlCustomDaxParameter\s*\(\s*(@?\w+)\s*,\s*(\w+)\s*\))\s*\}\s*,\s*("
               + COLUMN_PATTERN + ")")
    for m in re.finditer(pattern, text, re.I):
        covered.add(m.start(1))
        found.append((m.start(), {"macro": "RdlCustomDaxParameter", "queryParameter": m.group(2),
                                  "type": m.group(3), "column": m.group(4).strip()}))
    for m in re.finditer(r"RdlCustomDaxParameter\s*\(\s*(@?\w+)\s*,\s*(\w+)\s*\)", text, re.I):
        if m.start() in covered:
            continue
        found.append((m.start(), {"macro": "RdlCustomDaxParameter", "queryParameter": m.group(1),
                                  "type": m.group(2), "column": None}))
    for m in re.finditer(r"RSCustomDaxFilter\s*\(\s*(@?\w+)\s*,\s*(\w+)\s*,\s*([^,]+?)\s*,\s*(\w+)\s*\)", text, re.I):
        found.append((m.start(), {"macro": "RSCustomDaxFilter", "queryParameter": m.group(1), "type": m.group(4),
                                  "column": m.group(3).strip(), "condition": m.group(2)}))
    if found:
        cues["macros"] = [macro for _, macro in sorted(found, key=lambda item: item[0])]
    # The generated cap: VAR __DS0BodyLimited = TOPN(<rows>, __DS0Core, <order by>, <0 = DESC | 1 = ASC>, ...).
    cap = re.search(r"__\w*BodyLimited\s*=\s*TOPN\s*\(", text, re.I)
    cap_index = -1
    if cap:
        args = call_arguments(text, cap.end() - 1)
        if args and re.fullmatch(r"\d+", args[0]):
            cap_index = cap.end() - 1
            order_by = []
            for i in range(2, len(args), 2):
                ascending = i + 1 < len(args) and re.fullmatch(r"1|TRUE|ASC", args[i + 1], re.I)
                order_by.append(f"{args[i]} {'ASC' if ascending else 'DESC'}")
            cues["bodyCap"] = {"rows": int(args[0]), "orderBy": order_by}
    top_n = [int(m.group(2)) for m in re.finditer(r"\bTOPN\s*(\()\s*(\d+)", text, re.I) if m.start(1) != cap_index]
    if top_n:
        cues["topN"] = unique(top_n)
    measures = [m.group(1).strip() for m in re.finditer(r"\bMEASURE\s+(" + COLUMN_PATTERN + ")", text, re.I | re.M)]
    if measures:
        cues["measures"] = unique(measures)[:50]
    return cues


def parameter_references(text: Optional[str]) -> List[str]:
    if not text:
        return []
    return unique([m.group(1) for m in re.finditer(r"Parameters!(\w+)", text)])


def ci_equal(a: Any, b: Any) -> bool:
    return isinstance(a, str) and isinstance(b, str) and a.lower() == b.lower()


class Region:
    def __init__(self, number: int, element: ET.Element, parent: Optional["Region"]) -> None:
        self.id = number
        self.element = element
        self.parent = parent
        self.groups: List[ET.Element] = []
        self.rows: List[ET.Element] = []
        self.textboxes: List[ET.Element] = []
        self.visibility: List[ET.Element] = []
        self.values: List[ET.Element] = []
        self.labels: List[ET.Element] = []
        self.captions: List[ET.Element] = []
        self.data_set_names: List[ET.Element] = []


class Reader:
    def __init__(self, max_query_chars: int) -> None:
        self.max_query_chars = max_query_chars
        self.warnings: List[str] = []
        self.ns = ""
        self.parents: Dict[ET.Element, ET.Element] = {}
        self.region_of: Dict[ET.Element, Optional[Region]] = {}
        self.category_of: Dict[ET.Element, str] = {}

    # --- general helpers ------------------------------------------------------------------------

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)

    def limit(self, text: Optional[str], maximum: int = MAX_TEXT_CHARS) -> Optional[str]:
        if text is None:
            return None
        value = text.replace("\r\n", "\n").strip()
        if len(value) <= maximum:
            return value
        self.warn(f"Text longer than {maximum} characters was cut and ends with '...'; read it in the definition.")
        return value[:maximum] + "..."

    def capped(self, items: List[Any], item: Any, maximum: int, what: str) -> None:
        if len(items) < maximum:
            items.append(item)
        else:
            self.warn(f"Kept the first {maximum} {what}.")

    # --- input ----------------------------------------------------------------------------------

    def read_definition(self, file: str) -> tuple:
        full = os.path.abspath(file)
        if not os.path.isfile(full):
            raise RdlError(f"File not found: {file}")
        length = os.path.getsize(full)
        if length > MAX_INPUT_BYTES:
            raise RdlError(f"{file} is {length} bytes, more than the {MAX_INPUT_BYTES}-byte limit.")
        with open(full, "rb") as handle:
            data = handle.read()
        source: Dict[str, Any] = {"file": os.path.basename(full), "kind": "rdl"}
        text = decode_text(data)
        if not text.lstrip().startswith("{"):
            return source, data
        try:
            document = json.loads(text)
        except ValueError as error:
            raise RdlError(f"{file} looks like JSON but does not parse: {error}")
        parts = json_prop(json_prop(document, "definition"), "parts")
        if parts is None:
            parts = json_prop(document, "parts")
        if parts is None:
            raise RdlError(f"{file} is JSON without definition.parts. Pass the .rdl file or the getDefinition result; "
                           "after HTTP 202, poll the operation and save its /result body.")
        parts = parts if isinstance(parts, list) else [parts]
        rdl_parts = [p for p in parts if p is not None and re.search(r"\.rdl$", str(json_prop(p, "path") or ""), re.I)]
        if not rdl_parts:
            names = ", ".join(str(json_prop(p, "path") or "") for p in parts if isinstance(p, dict))
            raise RdlError(f"No .rdl part in definition.parts (parts: {names}).")
        part = rdl_parts[0]
        part_path = str(json_prop(part, "path") or "")
        if len(rdl_parts) > 1:
            self.warn(f"The definition has {len(rdl_parts)} .rdl parts; read {part_path}.")
        payload_type = json_prop(part, "payloadType")
        if payload_type and str(payload_type).lower() != "inlinebase64":
            raise RdlError(f"The .rdl part has payloadType '{payload_type}'; only InlineBase64 is supported.")
        try:
            decoded = base64.b64decode(re.sub(r"\s", "", str(json_prop(part, "payload") or "")), validate=True)
        except (binascii.Error, ValueError):
            raise RdlError(f"The payload of {part_path} is not valid base64.")
        source["kind"] = "getDefinition"
        source["part"] = part_path
        return source, decoded

    @staticmethod
    def read_xml(data: bytes) -> ET.Element:
        parser = ET.XMLParser(target=_Builder())
        try:
            parser.feed(data)
            return parser.close()
        except _RefuseDoctype:
            raise RdlError("The definition declares a document type (<!DOCTYPE>), which RDL never uses; "
                           "refused without parsing it.")
        except ET.ParseError as error:
            raise RdlError(f"The definition is not well-formed XML: {error}")

    # --- XML helpers ----------------------------------------------------------------------------

    def is_rdl(self, node: Optional[ET.Element], name: str = "") -> bool:
        if node is None:
            return False
        ns, local = split_tag(node.tag)
        return ns == self.ns and (not name or local == name)

    def children(self, node: Optional[ET.Element], name: str = "") -> List[ET.Element]:
        return [] if node is None else [c for c in node if self.is_rdl(c, name)]

    def child(self, node: Optional[ET.Element], name: str = "") -> Optional[ET.Element]:
        if node is None:
            return None
        return next((c for c in node if self.is_rdl(c, name)), None)

    def text(self, node: Optional[ET.Element], name: str) -> Optional[str]:
        found = self.child(node, name)
        if found is None or is_nil(found):
            return None
        return inner_text(found)

    @staticmethod
    def designer_text(node: Optional[ET.Element], name: str) -> Optional[str]:
        if node is None:
            return None
        for item in node:
            ns, local = split_tag(item.tag)
            if local == name and re.search("reportdesigner", ns, re.I):
                return inner_text(item)
        return None

    def flag(self, node: ET.Element, name: str) -> Any:
        text = self.text(node, name)
        if text is None:
            return False
        text = text.strip()
        if text.lower() == "true":
            return True
        if text.lower() == "false":
            return False
        return text

    def parent(self, node: Optional[ET.Element]) -> Optional[ET.Element]:
        return None if node is None else self.parents.get(node)

    def filters(self, node: Optional[ET.Element]) -> List[Dict[str, Any]]:
        out = []
        for item in self.children(self.child(node, "Filters"), "Filter"):
            values = [self.limit(inner_text(v)) for v in self.children(self.child(item, "FilterValues"), "FilterValue")]
            out.append({"expression": self.limit(self.text(item, "FilterExpression")),
                        "operator": self.text(item, "Operator"), "values": values})
        return out

    def sorts(self, node: Optional[ET.Element]) -> List[Dict[str, Any]]:
        # 2008 and later: SortExpressions/SortExpression; 2003 and 2005: Sorting/SortBy.
        out = []
        for item in self.children(self.child(node, "SortExpressions"), "SortExpression"):
            out.append({"expression": self.limit(self.text(item, "Value")),
                        "direction": self.text(item, "Direction") or "Ascending"})
        for item in self.children(self.child(node, "Sorting"), "SortBy"):
            out.append({"expression": self.limit(self.text(item, "SortExpression")),
                        "direction": self.text(item, "Direction") or "Ascending"})
        return out

    def textbox_text(self, textbox: ET.Element) -> Optional[str]:
        # 2008 and later: Paragraphs/Paragraph/TextRuns/TextRun/Value; 2003 and 2005: Value.
        paragraphs = self.child(textbox, "Paragraphs")
        if paragraphs is None:
            return self.text(textbox, "Value")
        lines = []
        for paragraph in self.children(paragraphs, "Paragraph"):
            runs = [v for v in (self.text(r, "Value") for r in self.children(self.child(paragraph, "TextRuns"), "TextRun")) if v]
            if runs:
                lines.append(" ".join(runs))
        return "\n".join(lines) if lines else None

    def textbox_format(self, textbox: ET.Element) -> Optional[str]:
        tag = f"{{{self.ns}}}Format" if self.ns else "Format"
        for item in textbox.iter(tag):
            if item is not textbox and inner_text(item).strip():
                return inner_text(item).strip()
        return None

    def region_id(self, node: Optional[ET.Element]) -> int:
        context = self.region_of.get(node) if node is not None else None
        return 0 if context is None else context.id

    def report_item(self, container: Optional[ET.Element]) -> Optional[ET.Element]:
        if container is None:
            return None
        return next((c for c in container if self.is_rdl(c) and local_name(c) not in ("ColSpan", "RowSpan")), None)

    def item_text(self, item: Optional[ET.Element]) -> Optional[str]:
        if item is None:
            return None
        kind = local_name(item)
        if kind == "Textbox":
            return self.limit(self.textbox_text(item), MAX_CELL_CHARS)
        if kind in REGION_NAMES:
            return f"[{kind} {item.get('Name', '')}]"
        if kind == "Rectangle":
            owner = self.region_id(item)
            texts = []
            for element in item.iter():
                if element is item or not self.is_rdl(element) or self.region_id(self.parent(element)) != owner:
                    continue
                name = local_name(element)
                if name == "Textbox":
                    text = self.textbox_text(element)
                    if text:
                        texts.append(text)
                elif name in REGION_NAMES:
                    texts.append(f"[{name} {element.get('Name', '')}]")
            return self.limit(" | ".join(texts), MAX_CELL_CHARS) if texts else None
        return f"[{kind}]"

    def axis(self, node: Optional[ET.Element]) -> Optional[str]:
        while node is not None:
            ns, local = split_tag(node.tag)
            if ns == self.ns:
                if local.lower() in AXIS_NAMES:
                    return AXIS_NAMES[local.lower()]
                if local in REGION_NAMES:
                    return None
            node = self.parent(node)
        return None

    # --- connection cues ------------------------------------------------------------------------

    def connection_info(self, connect_string: Optional[str]) -> Dict[str, Any]:
        info: Dict[str, Any] = {}
        if not connect_string or not connect_string.strip():
            return info
        text = connect_string.strip()
        if text.startswith("="):
            info["isExpression"] = True
        redacted = redact_connection_string(text)
        # A credential the parser could not isolate (for example inside an expression) is never emitted.
        if re.search(r"(?:^|[;\"'{&])\s*(?:" + SECRET_KEYS + r")\s*=(?!\s*<redacted>)", redacted, re.I):
            info["connectStringOmitted"] = "credential"
        else:
            info["connectString"] = self.limit(redacted)
        server = re.search(r'(?:^|;)\s*(?:data source|server|address|addr|network address)\s*=\s*("[^"]*"|[^;]*)', text, re.I)
        if server:
            info["server"] = server.group(1).strip().strip('"')
        catalog = re.search(r'(?:^|;)\s*(?:initial catalog|database)\s*=\s*("[^"]*"|[^;]*)', text, re.I)
        if catalog:
            info["catalog"] = catalog.group(1).strip().strip('"')
        model = re.search(r"sobe_wowvirtualserver-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", text, re.I)
        if model:
            info["modelId"] = model.group(1).lower()
        endpoint = re.search(r'\b(?:pbiazure|powerbi)://([^/;"\s]+)', text, re.I)
        if endpoint:
            info["host"] = endpoint.group(1)
        workspace = re.search(r'\bpowerbi://[^/;"\s]+/v1\.0/[^/;"]+/([^;"]+)', text, re.I)
        if workspace:
            info["workspace"] = urllib.parse.unquote(workspace.group(1).strip())
        return info

    # --- main pass ------------------------------------------------------------------------------

    def run(self, path: str) -> Dict[str, Any]:
        source, data = self.read_definition(path)
        root = self.read_xml(data)
        if local_name(root) != "Report":
            raise RdlError(f"Not a report definition: the root element is <{local_name(root)}>.")
        self.ns = split_tag(root.tag)[0]
        version_match = re.search(r"/reporting/(\d{4}/\d{2})/reportdefinition$", self.ns, re.I)
        version = version_match.group(1) if version_match else None
        if not version_match:
            self.warn(f"Unrecognized report namespace '{self.ns}'; elements were read by name in it.")
        for node in root.iter():
            for item in node:
                self.parents[item] = node

        # One pass over every element, in document order.
        regions: List[Region] = []
        top_textboxes: List[ET.Element] = []
        subreport_elements: List[tuple] = []
        drillthrough_elements: List[tuple] = []
        expressions: List[Dict[str, Any]] = []
        for element in root.iter():
            parent = self.parents.get(element)
            owner = self.region_of.get(parent) if parent is not None else None
            category = self.category_of.get(parent, "other") if parent is not None else "other"
            ns, local = split_tag(element.tag)
            if ns != self.ns:
                category = "foreign"
            elif category != "foreign" and local.lower() in CATEGORY_NAMES:
                category = CATEGORY_NAMES[local.lower()]
            context = owner
            if category != "foreign" and local in REGION_NAMES:
                context = Region(len(regions) + 1, element, owner)
                regions.append(context)
            self.region_of[element] = context
            self.category_of[element] = category
            if category == "foreign":
                continue
            if owner is not None:
                if local in ("Group", "Grouping"):
                    owner.groups.append(element)
                elif local == "Textbox":
                    owner.textboxes.append(element)
                elif local == "Visibility":
                    owner.visibility.append(element)
                elif local in ("ChartDataPointValues", "DataValue", "GaugeInputValue"):
                    owner.values.append(element)
                elif local == "Caption":
                    owner.captions.append(element)
                elif local == "DataSetName":
                    owner.data_set_names.append(element)
                elif local == "Label":
                    if local_name(owner.element) == "Chart":
                        owner.labels.append(element)
                elif local in ROW_NAMES:
                    owner.rows.append(element)
            elif local == "Textbox":
                top_textboxes.append(element)
            if local == "Subreport":
                subreport_elements.append((element, owner))
            if local == "Drillthrough":
                drillthrough_elements.append((element, owner))
            if is_leaf(element):
                value = inner_text(element)
                if value.lstrip().startswith("="):
                    expressions.append({"element": element, "text": value, "category": category})

        report = self.read_report(root, expressions)
        data_sources = self.read_data_sources(root)
        data_sets, query_parameter_map = self.read_data_sets(root)
        parameters = self.read_parameters(root, data_sets, query_parameter_map, expressions)
        data_regions = [self.read_region(region) for region in regions]
        self.link_data_sets(data_sets, data_regions, parameters, expressions)

        textboxes: List[Dict[str, Any]] = []
        for textbox in top_textboxes:
            text = self.textbox_text(textbox)
            if not text or not text.strip():
                continue
            location = "body"
            node = self.parent(textbox)
            while node is not None:
                if local_name(node) == "PageHeader":
                    location = "pageHeader"
                    break
                if local_name(node) == "PageFooter":
                    location = "pageFooter"
                    break
                node = self.parent(node)
            self.capped(textboxes, {"location": location, "text": self.limit(text, 500)}, MAX_ENTRIES,
                        "textboxes outside data regions")

        subreports = []
        for element, owner in subreport_elements:
            item = {"name": element.get("Name", ""), "report": self.text(element, "ReportName"),
                    "parameters": self.linked_parameters(element)}
            if owner is not None:
                item["region"] = owner.element.get("Name", "")
            subreports.append(item)
        drillthroughs = []
        for element, _ in drillthrough_elements:
            origin = self.parent(element)
            while origin is not None and not origin.get("Name"):
                origin = self.parent(origin)
            link: Dict[str, Any] = {"report": self.text(element, "ReportName"), "parameters": self.linked_parameters(element)}
            if origin is not None:
                link["from"] = f"{local_name(origin)} {origin.get('Name', '')}"
            drillthroughs.append(link)

        out: Dict[str, Any] = {
            "source": source,
            "schema": {"namespace": self.ns, "version": version},
            "report": report,
            "dataSources": data_sources,
            "dataSets": data_sets,
            "parameters": parameters,
            "dataRegions": data_regions,
            "textboxes": textboxes,
        }
        if subreports:
            out["subreports"] = subreports
        if drillthroughs:
            out["drillthroughs"] = drillthroughs
        out["warnings"] = self.warnings
        return out

    def linked_parameters(self, holder: ET.Element) -> List[Dict[str, Any]]:
        return [{"name": p.get("Name", ""), "value": self.limit(self.text(p, "Value"), MAX_CELL_CHARS)}
                for p in self.children(self.child(holder, "Parameters"), "Parameter")]

    # --- report ---------------------------------------------------------------------------------

    def read_report(self, root: ET.Element, expressions: List[Dict[str, Any]]) -> Dict[str, Any]:
        report: Dict[str, Any] = {}
        description = self.limit(self.text(root, "Description"), 500)
        if description:
            report["description"] = description
        language = self.text(root, "Language")
        if language:
            report["language"] = language
        logic_text = "\n".join(e["text"] for e in expressions if e["category"] != "style")
        variables = []
        other_variables = 0
        for variable in self.children(self.child(root, "Variables"), "Variable"):
            name = variable.get("Name", "")
            if re.search("Variables!" + re.escape(name) + r"\b", logic_text, re.I):
                variables.append({"name": name, "value": self.limit(self.text(variable, "Value"), MAX_CELL_CHARS)})
            else:
                other_variables += 1
        if variables:
            report["variables"] = variables
        if other_variables:
            report["otherVariables"] = other_variables
        code = self.text(root, "Code")
        if code:
            pattern = (r"^\s*(?:(?:public|private|friend|shared|protected|overloads|overrides)\s+)*"
                       r"(?:function|sub)\s+(\w+)")
            functions = unique([m.group(1) for m in re.finditer(pattern, code, re.I | re.M)])
            report["embeddedCode"] = {"chars": len(code), "functions": functions}
            self.warn("The report has embedded code; it is listed by function name only and never run. "
                      "Expressions that call Code.<name> need the owner to explain them.")
        modules = [inner_text(m).strip() for m in self.children(self.child(root, "CodeModules"), "CodeModule")]
        if modules:
            report["codeModules"] = modules
        classes = [c for c in (self.text(k, "ClassName") for k in self.children(self.child(root, "Classes"), "Class"))
                   if c is not None]
        if classes:
            report["classes"] = classes
        images = len(self.children(self.child(root, "EmbeddedImages"), "EmbeddedImage"))
        if images:
            report["embeddedImages"] = images
        unknown = [local_name(c) for c in self.children(root) if local_name(c) not in KNOWN_TOP_LEVEL]
        if unknown:
            report["unknownElements"] = unknown
            self.warn(f"Unknown top-level elements: {', '.join(unknown)}; read them in the definition.")
        return report

    def read_data_sources(self, root: ET.Element) -> List[Dict[str, Any]]:
        out = []
        for source in self.children(self.child(root, "DataSources"), "DataSource"):
            entry: Dict[str, Any] = {"name": source.get("Name", "")}
            properties = self.child(source, "ConnectionProperties")
            provider = self.text(properties, "DataProvider")
            if provider:
                entry["provider"] = provider
            entry.update(self.connection_info(self.text(properties, "ConnectString")))
            shared = self.text(source, "DataSourceReference")
            if shared:
                entry["sharedReference"] = shared
                self.warn(f"Data source {entry['name']} references shared data source '{shared}'; "
                          "its connection is not in this definition.")
            out.append(entry)
        return out

    # --- datasets -------------------------------------------------------------------------------

    def read_data_sets(self, root: ET.Element) -> tuple:
        data_sets = []
        query_parameter_map = []
        for data_set in self.children(self.child(root, "DataSets"), "DataSet"):
            name = data_set.get("Name", "")
            entry: Dict[str, Any] = {"name": name}
            query = self.child(data_set, "Query")
            shared = self.child(data_set, "SharedDataSet")
            holder = query
            command: Optional[str] = None
            if query is not None:
                entry["dataSource"] = self.text(query, "DataSourceName")
                command_type = self.text(query, "CommandType")
                if command_type:
                    entry["commandType"] = command_type
                command = self.text(query, "CommandText")
            elif shared is not None:
                entry["sharedDataSet"] = self.text(shared, "SharedDataSetReference")
                holder = shared
                self.warn(f"Dataset {name} uses shared dataset '{entry['sharedDataSet'] or ''}'; "
                          "its query is not in this definition.")
            entry["role"] = "unused"
            entry["usedBy"] = []
            if command is not None:
                command = command.replace("\r\n", "\n").strip()
                entry["commandChars"] = len(command)
                if len(command) > self.max_query_chars:
                    entry["commandText"] = command[:self.max_query_chars]
                    entry["truncated"] = True
                    self.warn(f"The query of dataset {name} has {len(command)} characters; the first "
                              f"{self.max_query_chars} are shown. Rerun with a larger --max-query-chars to read it all.")
                else:
                    entry["commandText"] = command

            dax = dax_cues(command)
            query_parameters = []
            for query_parameter in self.children(self.child(holder, "QueryParameters"), "QueryParameter"):
                parameter_name = query_parameter.get("Name", "")
                value = self.text(query_parameter, "Value")
                bare = parameter_name.lstrip("@")
                macros = [m for m in dax.get("macros", []) if m["queryParameter"].lstrip("@").lower() == bare.lower()]
                if macros:
                    use = "macro"
                elif command and re.search("@" + re.escape(bare) + r"\b", command, re.I):
                    use = "direct"
                elif not command:
                    use = "unknown"
                else:
                    use = "unused"
                references = parameter_references(value)
                query_parameters.append({"name": parameter_name, "value": self.limit(value),
                                         "reportParameters": references, "inQuery": use})
                for reference in references:
                    filters = []
                    for macro in macros:
                        item = {"macro": macro["macro"], "type": macro["type"], "column": macro["column"]}
                        if "condition" in macro:
                            item["condition"] = macro["condition"]
                        filters.append(item)
                    query_parameter_map.append({"parameter": reference, "dataSet": name,
                                                "queryParameter": parameter_name, "use": use, "filters": filters})
            if query_parameters:
                entry["queryParameters"] = query_parameters
            if dax:
                entry["dax"] = dax

            fields: List[Dict[str, Any]] = []
            for field in self.children(self.child(data_set, "Fields"), "Field"):
                item = {"name": field.get("Name", "")}
                data_field = self.text(field, "DataField")
                calculated = self.text(field, "Value")
                if data_field is not None:
                    item["dataField"] = data_field
                if calculated is not None:
                    item["value"] = self.limit(calculated)
                field_type = self.designer_text(field, "TypeName")
                if field_type:
                    item["type"] = field_type
                self.capped(fields, item, 500, "fields of a dataset")
            entry["fields"] = fields
            filters = self.filters(data_set)
            if filters:
                entry["filters"] = filters
            data_sets.append(entry)
        return data_sets, query_parameter_map

    # --- parameters -----------------------------------------------------------------------------

    def read_parameters(self, root: ET.Element, data_sets: List[Dict[str, Any]],
                        query_parameter_map: List[Dict[str, Any]],
                        expressions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        parameters = []
        for parameter in self.children(self.child(root, "ReportParameters"), "ReportParameter"):
            name = parameter.get("Name", "")
            entry: Dict[str, Any] = {
                "name": name,
                "dataType": self.text(parameter, "DataType") or "String",
                "multiValue": self.flag(parameter, "MultiValue"),
                "nullable": self.flag(parameter, "Nullable"),
                "allowBlank": self.flag(parameter, "AllowBlank"),
                "hidden": self.flag(parameter, "Hidden"),
                "prompt": self.text(parameter, "Prompt"),
            }
            used_in_query = self.text(parameter, "UsedInQuery")
            if used_in_query:
                entry["usedInQuery"] = used_in_query

            default = self.child(parameter, "DefaultValue")
            default_entry: Dict[str, Any] = {"kind": "none"}
            if default is not None:
                reference = self.child(default, "DataSetReference")
                if reference is not None:
                    default_entry = {"kind": "dataSet", "dataSet": self.text(reference, "DataSetName"),
                                     "valueField": self.text(reference, "ValueField")}
                else:
                    values = [None if is_nil(v) else self.limit(inner_text(v))
                              for v in self.children(self.child(default, "Values"), "Value")]
                    kind = "expression" if any(v is not None and v.startswith("=") for v in values) else "values"
                    default_entry = {"kind": kind, "values": values}
            entry["default"] = default_entry

            valid = self.child(parameter, "ValidValues")
            valid_entry: Dict[str, Any] = {"kind": "any"}
            if valid is not None:
                reference = self.child(valid, "DataSetReference")
                if reference is not None:
                    valid_entry = {"kind": "dataSet", "dataSet": self.text(reference, "DataSetName"),
                                   "valueField": self.text(reference, "ValueField"),
                                   "labelField": self.text(reference, "LabelField")}
                    # A cap on the values query limits which values the picker offers.
                    for values_set in data_sets:
                        if ci_equal(values_set["name"], valid_entry["dataSet"]) and "bodyCap" in values_set.get("dax", {}):
                            valid_entry["rowCap"] = values_set["dax"]["bodyCap"]
                else:
                    listed: List[Dict[str, Any]] = []
                    for value in self.children(self.child(valid, "ParameterValues"), "ParameterValue"):
                        self.capped(listed, {"value": self.limit(self.text(value, "Value"), MAX_CELL_CHARS),
                                             "label": self.limit(self.text(value, "Label"), MAX_CELL_CHARS)},
                                    MAX_LIST_ITEMS, "valid values of a parameter")
                    valid_entry = {"kind": "list", "values": listed}
            entry["validValues"] = valid_entry

            pattern = "Parameters!" + re.escape(name) + r"\b"
            queries = []
            for link in query_parameter_map:
                if not ci_equal(link["parameter"], name):
                    continue
                usage: Dict[str, Any] = {"dataSet": link["dataSet"], "queryParameter": link["queryParameter"],
                                         "inQuery": link["use"]}
                if link["filters"]:
                    usage["filters"] = link["filters"]
                queries.append(usage)
            filter_scopes: List[str] = []
            other = 0
            for expression in expressions:
                if expression["category"] == "query" or not re.search(pattern, expression["text"], re.I):
                    continue
                if expression["category"] == "filter":
                    node = expression["element"]
                    while node is not None and local_name(node) != "Filters":
                        node = self.parent(node)
                    if node is not None:
                        owner = self.parent(node)
                        scope = f"{local_name(owner)} {'' if owner is None else owner.get('Name', '')}".strip()
                        if scope not in filter_scopes:
                            filter_scopes.append(scope)
                else:
                    other += 1
            entry["usedBy"] = {"queries": queries, "filters": filter_scopes, "otherExpressions": other}
            parameters.append(entry)
        return parameters

    # --- data regions ---------------------------------------------------------------------------

    def add_leaves(self, holder: Optional[ET.Element], path: List[Any], header_path: List[Any],
                   leaves: List[Dict[str, Any]]) -> None:
        # Leaf members map one-to-one to rows (or columns); each carries its groups and the
        # header cells the members above it show beside it.
        for member in self.children(self.child(holder, "TablixMembers"), "TablixMember"):
            group = self.child(member, "Group")
            member_path = path + [group.get("Name", "")] if group is not None else list(path)
            header = self.child(member, "TablixHeader")
            member_headers = list(header_path)
            if header is not None:
                member_headers.append(self.item_text(self.report_item(self.child(header, "CellContents"))))
            if self.child(member, "TablixMembers") is not None:
                self.add_leaves(member, member_path, member_headers, leaves)
            else:
                leaves.append({"member": member, "groups": member_path, "headers": member_headers})

    def row_scope(self, row: ET.Element, region: ET.Element) -> Optional[str]:
        # 2003 and 2005 tables place rows in Header, Details, Footer, or a TableGroup's Header or Footer.
        section: Optional[str] = None
        node = self.parent(row)
        while node is not None and node is not region:
            ns, name = split_tag(node.tag)
            if ns == self.ns:
                if not section and name in ("Header", "Footer", "Details"):
                    section = name.lower()
                if name == "TableGroup":
                    grouping = self.child(node, "Grouping")
                    if grouping is not None:
                        return f"group {grouping.get('Name', '')} {section or ''}"
            node = self.parent(node)
        return section

    def row_cells(self, row: ET.Element) -> List[Optional[str]]:
        cells: List[Optional[str]] = []
        kind = local_name(row)
        if kind == "TablixRow":
            for cell in self.children(self.child(row, "TablixCells"), "TablixCell"):
                cells.append(self.item_text(self.report_item(self.child(cell, "CellContents"))))
        elif kind == "TableRow":
            for cell in self.children(self.child(row, "TableCells"), "TableCell"):
                cells.append(self.item_text(self.report_item(self.child(cell, "ReportItems"))))
                span = self.text(cell, "ColSpan")
                if span and re.fullmatch(r"\d+", span):
                    cells.extend([None] * (int(span) - 1))
        elif kind == "MatrixRow":
            for cell in self.children(self.child(row, "MatrixCells"), "MatrixCell"):
                cells.append(self.item_text(self.report_item(self.child(cell, "ReportItems"))))
        return cells

    def read_region(self, region: Region) -> Dict[str, Any]:
        element = region.element
        region_type = local_name(element)
        name = element.get("Name", "")
        entry: Dict[str, Any] = {"name": name, "type": region_type}
        if region.parent is not None:
            entry["parent"] = region.parent.element.get("Name", "")
        data_set_name = self.text(element, "DataSetName")
        if not data_set_name:
            data_set_name = self.text(self.child(element, "CustomData"), "DataSetName")
        if not data_set_name and region.data_set_names:
            data_set_name = ", ".join(unique([inner_text(e) for e in region.data_set_names]))
        entry["dataSet"] = data_set_name
        filters = self.filters(element)
        if filters:
            entry["filters"] = filters
        sorts = self.sorts(element)
        if sorts:
            entry["sorts"] = sorts

        groups: List[Dict[str, Any]] = []
        for group in region.groups:
            holder = self.parent(group)
            group_expressions = [self.limit(inner_text(e))
                                 for e in self.children(self.child(group, "GroupExpressions"), "GroupExpression")]
            item: Dict[str, Any] = {"name": group.get("Name", ""), "axis": self.axis(holder)}
            if not item["axis"] and region_type in ("Table", "List"):
                item["axis"] = "rows"
            item["expressions"] = group_expressions
            if not group_expressions:
                item["details"] = True
            recursive_parent = self.text(group, "Parent")
            if recursive_parent:
                item["parent"] = recursive_parent
            group_filters = self.filters(group)
            if group_filters:
                item["filters"] = group_filters
            if holder is not element:
                group_sorts = self.sorts(holder)
                if group_sorts:
                    item["sorts"] = group_sorts
            self.capped(groups, item, MAX_ENTRIES, "groups of a data region")
        entry["groups"] = groups

        leaf_labels: Dict[ET.Element, str] = {}
        rows: List[Dict[str, Any]] = []
        leaves: List[Dict[str, Any]] = []
        row_headers_in_rows = False
        if region_type == "Tablix":
            self.add_leaves(self.child(element, "TablixRowHierarchy"), [], [], leaves)
            column_leaves: List[Dict[str, Any]] = []
            self.add_leaves(self.child(element, "TablixColumnHierarchy"), [], [], column_leaves)
            for i, leaf in enumerate(leaves):
                leaf_labels[leaf["member"]] = f"row {i + 1}"
            for i, leaf in enumerate(column_leaves):
                leaf_labels[leaf["member"]] = f"column {i + 1}"
            if len(region.rows) == len(leaves):
                row_headers_in_rows = True
            else:
                self.warn(f"Tablix {name} has {len(region.rows)} rows but {len(leaves)} row members; "
                          "row groups are not shown for it.")
        for i, row in enumerate(region.rows):
            item = {}
            cells = self.row_cells(row)
            if region_type == "Tablix":
                item["groups"] = []
                if row_headers_in_rows:
                    item["groups"] = list(leaves[i]["groups"])
                    cells = list(leaves[i]["headers"]) + cells
            else:
                scope = self.row_scope(row, element)
                if scope:
                    item["section"] = scope
            item["cells"] = cells
            self.capped(rows, item, MAX_ROWS, "rows of a data region")
        if rows:
            entry["rows"] = rows

        headers: List[Dict[str, Any]] = []
        formats: List[Dict[str, Any]] = []
        visibility: List[Dict[str, Any]] = []
        for textbox in region.textboxes:
            text = self.textbox_text(textbox)
            text_format = self.textbox_format(textbox)
            if text_format and text and text.lstrip().startswith("="):
                formatted = self.limit(text, MAX_CELL_CHARS)
                if not any(ci_equal(f["value"], formatted) and ci_equal(f["format"], text_format) for f in formats):
                    self.capped(formats, {"value": formatted, "format": text_format}, MAX_ENTRIES,
                                "formats of a data region")
            duplicates = self.text(textbox, "HideDuplicates")
            if duplicates:
                self.capped(visibility, {"target": f"Textbox {textbox.get('Name', '')}", "hideDuplicates": duplicates},
                            MAX_ENTRIES, "visibility entries of a data region")
            if not text:
                continue
            node = self.parent(textbox)
            in_row = False
            group_name: Optional[str] = None
            while node is not None and node is not element:
                node_name = local_name(node)
                if node_name in ROW_NAMES:
                    in_row = True
                    break
                if not group_name and node_name in ("TablixMember", "DynamicRows", "DynamicColumns", "TableGroup"):
                    member_group = self.child(node, "Group")
                    if member_group is None:
                        member_group = self.child(node, "Grouping")
                    if member_group is not None:
                        group_name = member_group.get("Name", "")
                node = self.parent(node)
            if in_row:
                continue
            header: Dict[str, Any] = {"axis": self.axis(self.parent(textbox))}
            if row_headers_in_rows and header["axis"] == "rows":
                continue
            if not header["axis"]:
                header["axis"] = "body"
            if group_name:
                header["group"] = group_name
            header["text"] = self.limit(text, MAX_CELL_CHARS)
            self.capped(headers, header, MAX_ENTRIES, "headers of a data region")
        if headers:
            entry["headers"] = headers

        values: List[str] = []
        for value_element in region.values:
            texts: List[Optional[str]] = []
            kind = local_name(value_element)
            if kind == "ChartDataPointValues":
                series = self.parent(value_element)
                while series is not None and local_name(series) != "ChartSeries":
                    series = self.parent(series)
                prefix = "" if series is None else series.get("Name", "") + "."
                texts = [f"{prefix}{local_name(c)}: {self.limit(inner_text(c), MAX_CELL_CHARS)}"
                         for c in self.children(value_element)]
            elif kind == "GaugeInputValue":
                texts = [self.limit(self.text(value_element, "Value"), MAX_CELL_CHARS)]
            elif kind == "DataValue":
                value_text = self.text(value_element, "Value")
                if value_text is None and is_leaf(value_element):
                    value_text = inner_text(value_element)
                label = self.text(value_element, "Name")
                if label:
                    value_text = f"{label}: {value_text or ''}"
                texts = [self.limit(value_text, MAX_CELL_CHARS)]
            for text in texts:
                if text and text not in values:
                    values.append(text)
        if values:
            entry["values"] = values[:40]
        labels = unique([t for t in (self.limit(inner_text(e), MAX_CELL_CHARS) for e in region.labels) if t])[:30]
        if labels:
            entry["labels"] = labels
        captions = unique([t for t in (self.limit(inner_text(e), MAX_CELL_CHARS) for e in region.captions) if t])[:30]
        if captions:
            entry["captions"] = captions
        if formats:
            entry["formats"] = formats

        for visible in region.visibility:
            hidden = self.text(visible, "Hidden")
            toggle = self.text(visible, "ToggleItem")
            if (not hidden or not hidden.strip() or hidden.strip().lower() == "false") and not toggle:
                continue
            target = self.parent(visible)
            target_kind = local_name(target)
            label = f"{target_kind} {'' if target is None else target.get('Name', '')}".strip()
            if target_kind == "TablixMember":
                member_group = self.child(target, "Group")
                if member_group is not None:
                    label = f"{self.axis(target) or ''} group {member_group.get('Name', '')}"
                elif target in leaf_labels:
                    label = leaf_labels[target]
                    column = re.fullmatch(r"column (\d+)", label)
                    if column and rows:
                        index = int(column.group(1)) - 1
                        if row_headers_in_rows and leaves:
                            index += len(leaves[0]["headers"])
                        cells = rows[0]["cells"]
                        if index < len(cells) and cells[index]:
                            label = f"{label} ({cells[index]})"
                else:
                    label = f"static {self.axis(target) or ''} member"
            elif target_kind == "Textbox":
                text = self.textbox_text(target)
                if text:
                    label = f"{label} ({self.limit(text, 80)})"
            item = {"target": label, "hidden": self.limit(hidden, MAX_CELL_CHARS)}
            if toggle:
                item["toggleItem"] = toggle
            self.capped(visibility, item, MAX_ENTRIES, "visibility entries of a data region")
        if visibility:
            entry["visibility"] = visibility

        no_rows = self.text(element, "NoRowsMessage") or self.text(element, "NoRows")
        if no_rows:
            entry["noRowsMessage"] = self.limit(no_rows, MAX_CELL_CHARS)
        return entry

    # --- dataset users --------------------------------------------------------------------------

    def link_data_sets(self, data_sets: List[Dict[str, Any]], data_regions: List[Dict[str, Any]],
                       parameters: List[Dict[str, Any]], expressions: List[Dict[str, Any]]) -> None:
        def reads(region: Dict[str, Any], name: str) -> bool:
            return bool(region["dataSet"]) and any(ci_equal(part, name) for part in region["dataSet"].split(", "))

        for entry in data_sets:
            name = entry["name"]
            users = [f"{r['type']} {r['name']}" for r in data_regions if reads(r, name)]
            region_use = bool(users)
            for parameter in parameters:
                valid, default = parameter["validValues"], parameter["default"]
                if valid["kind"] == "dataSet" and ci_equal(valid["dataSet"], name):
                    users.append(f"parameter {parameter['name']} valid values")
                if default["kind"] == "dataSet" and ci_equal(default["dataSet"], name):
                    users.append(f"parameter {parameter['name']} default")
            parameter_use = bool(users) and not region_use
            scope_pattern = r',\s*"' + re.escape(name) + r'"\s*\)'
            scoped = sum(1 for e in expressions if e["category"] != "style" and re.search(scope_pattern, e["text"], re.I))
            if scoped:
                users.append(f"{scoped} expressions (aggregate scope)")
            if region_use:
                entry["role"] = "dataRegions"
            elif parameter_use:
                entry["role"] = "parameterValues"
            elif scoped:
                entry["role"] = "expressions"
            entry["usedBy"] = users
        for region in data_regions:
            if region["dataSet"] and "parent" not in region:
                for part in region["dataSet"].split(", "):
                    if not any(ci_equal(d["name"], part) for d in data_sets):
                        self.warn(f"{region['type']} {region['name']} reads dataset '{part}', "
                                  "which this definition does not define.")


def query_chars(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid integer: {value!r}")
    if not 500 <= number <= 200000:
        raise argparse.ArgumentTypeError("must be between 500 and 200000")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="extract_rdl.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", help="A .rdl file, or a saved getDefinition response that holds one.")
    parser.add_argument("--max-query-chars", type=query_chars, default=20000,
                        help="Characters of each dataset query to keep (500-200000; default 20000).")
    parser.add_argument("--output-path", help="Write the JSON here and print a short summary instead.")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        out = Reader(args.max_query_chars).run(args.path)
        text = json.dumps(out, ensure_ascii=False, indent=2)
        if not args.output_path or not args.output_path.strip():
            sys.stdout.write(text + "\n")
            return 0
        target = os.path.abspath(args.output_path)
        encoded = text.encode("utf-8")
        with open(target, "wb") as handle:
            handle.write(encoded + b"\n")
    except (RdlError, OSError) as error:
        sys.stderr.write(f"{error}\n")
        return 1
    # Details go to the file; stdout gets counts and the path.
    summary: Dict[str, Any] = {"output": target, "bytes": len(encoded)}
    for key, value in out.items():
        if isinstance(value, list):
            summary[key] = len(value)
    sys.stdout.write(json.dumps(summary, ensure_ascii=False, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
