#!/usr/bin/env python3
"""Finds semantic-model facts a question can't see in the schema, with the queries that confirm them, as evidence for
distillation.

Read-only. Reads the model's metadata (INFO.VIEW.TABLES, COLUMNS, MEASURES and RELATIONSHIPS) and runs one-row DAX
checks through the Power BI executeQueries REST API with the current Azure CLI sign-in (every request goes through
az rest). No LLM, no templates, nothing is saved or changed.

- Filter override: a measure whose CALCULATE filter on a dimension column replaces the question's filter on that column.
  A filter that only applies when the question doesn't filter (ISFILTERED, SELECTEDVALUE, HASONEVALUE, ISINSCOPE...)
  is reported as a default, not an override. An equivalent column to filter instead is named, with how many rows match,
  when one holds the same values (same type and distinct count, at least 20 values, at least 95% of rows strictly equal).
  Each override is confirmed by grouping one of its measures by the column.
- Latest and current dates: TODAY(), the latest value of the date columns measures read, date-valued measures, measures
  that read the clock or return blank with nothing filtered, and for those the query that finds the last date with a
  value under the question's own filters.
- Relationship coverage: active many-to-one relationships whose dimension misses at least 5% of the fact's rows (those
  rows show under a blank member, or drop out when the relationship assumes referential integrity).

Cost guards. Check queries run most valuable first (overrides, dates, the last date with a value, measures blank with
nothing filtered, then coverage) and stop at --max-queries queries or --time-budget-seconds of query time; metadata
queries don't count. No query reads a DirectQuery or Dual table, or evaluates a measure that reads one, unless
--include-direct-query: those queries run on the source. Coverage checks at most 12 relationships, most-used first. An
override column with more than 10,000 values is confirmed on a sample of 100 of them, the equal-value check runs only on
an Import table with at most 1,000,000 values, and the last date with a value is searched in the latest 400 dates.
Whatever did not run is listed under "Checks not run".

Prints one finding per fact: what it is, suggested wording, the expression it comes from, and each confirming query
with its result. Findings are evidence for the agent that runs the distillation, never drafts to save as they are:
see references/sources/model-analysis.md for how to triage them. Prints the review; with --output-path it writes
findings.json and review.md to that folder and prints only counts and paths. A check that finds nothing reports nothing.
Tokens are never printed. The query API needs Build permission on the model and the tenant setting that allows it;
measure expressions also need Write permission, and without it the review lists the checks that did not run. Runs on
Python 3.9+ with the standard library only.
"""

from __future__ import annotations

import argparse
import email.utils
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fabric_rest  # noqa: E402

EXAMPLES = """examples:
  python3 "<skill-dir>/scripts/find_common_issues.py" --model-url "https://app.powerbi.com/groups/<ws>/datasets/<id>"
  python3 "<skill-dir>/scripts/find_common_issues.py" --workspace-id <ws> --semantic-model-id <id> --output-path common-issues
"""

SYSTEM_TABLE = re.compile(r"^(LocalDateTable_|DateTableTemplate_)", re.I)
TBL = r"(?:'(?:[^']|'')+'|[A-Za-z_][A-Za-z0-9_\.]*)"
COL_REF = re.compile(rf"^(?P<t>{TBL})\s*\[(?P<c>[^\]]+)\]")
COL_ANY = re.compile(rf"(?P<t>{TBL})\s*\[(?P<c>[^\]]+)\]")
LIT = r'"(?:[^"]|"")*"|-?\d+(?:\.\d+)?|TRUE\s*\(\s*\)|FALSE\s*\(\s*\)|\bTRUE\b|\bFALSE\b|BLANK\s*\(\s*\)|\{[^}]*\}'
GUARD = r"\b(SELECTEDVALUE|ISFILTERED|ISCROSSFILTERED|HASONEVALUE|HASONEFILTER|ISINSCOPE)\s*\("
REL_PATTERN = re.compile(r"^(?P<ft>'(?:[^']|'')+'|[^\[]+)\[(?P<fc>[^\]]+)\]\s*(?P<arrow>\S+)\s*"
                         r"(?P<tt>'(?:[^']|'')+'|[^\[]+)\[(?P<tc>[^\]]+)\]$")
STRING = re.compile(r'"(?:[^"]|"")*"')
FILTER_ARG = re.compile(rf"^(?P<neg>NOT\s*\(\s*)?(?P<col>{TBL}\s*\[[^\]]+\])\s*"
                        r"(?P<op>==|<>|>=|<=|=|>|<|\bIN\b|\bNOT\s+IN\b)\s*(?P<rhs>.+)$", re.I | re.S)
NOT_BLANK_ARG = re.compile(rf"^(?P<neg>NOT\s*\(\s*)(?P<op>ISBLANK)\s*\(\s*(?P<col>{TBL}\s*\[[^\]]+\])\s*\)\s*\)\s*(?P<rhs>)$",
                           re.I | re.S)
REMOTE_MODES = ("directquery", "dual")
READ_MODEL = "read the model"
METADATA_TIMEOUT = 120
COVERAGE_CAP = 12
OVERRIDE_CAP = 8
SAMPLE_ABOVE = 10000
EQUALITY_MAX = 1000000
RECIPE_DATES = 400


class CheckError(Exception):
    """A failure that stops the check."""


TIMED_OUT = re.compile(r" timed out after [\d.e+-]+ seconds\.$")


# ---- Value helpers -------------------------------------------------------------------------------------

def ps_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return str(value)


def to_float(value: Any) -> float:
    if value is None or isinstance(value, bool):
        return float(bool(value))
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def to_long(value: Any) -> int:
    return int(round(to_float(value)))


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def n0(value: Any) -> str:
    return f"{to_long(value):,}"


def field(row: Optional[Dict[str, Any]], name: str) -> Any:
    if not row:
        return None
    if name in row:
        return row[name]
    lower = name.lower()
    for key, value in row.items():
        if key.lower() == lower:
            return value
    return None


def number(row: Optional[Dict[str, Any]], name: str) -> float:
    value = field(row, name)
    if value is None or value == "":
        return 0.0
    return float(value)


def truthy(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return len(value) > 0
    if is_number(value):
        return value != 0
    return True


def first10(value: Any) -> str:
    return ps_str(value)[:10]


def limit_text(text: Any, length: int) -> str:
    flat = re.sub(r"\s+", " ", ps_str(text)).strip()
    return flat if len(flat) <= length else flat[:length - 3] + "..."


def join_names(items: List[str], limit: int = 6) -> str:
    shown = ", ".join(items[:limit])
    if len(items) > limit:
        shown += f" and {len(items) - limit} more"
    return shown


def format_skips(skips: Dict[str, List[str]]) -> str:
    return "; ".join(f"{check} ({len(subjects)}: {join_names(subjects, 3)})" for check, subjects in skips.items())


def remove_dax_comments(dax: str) -> str:
    pattern = r'"(?:[^"]|"")*"|\'(?:[^\']|\'\')*\'|//[^\r\n]*|--[^\r\n]*|/\*[\s\S]*?\*/'
    return re.sub(pattern, lambda m: m.group(0) if m.group(0)[0] in "\"'" else " ", dax)


def table_name(raw: str) -> str:
    name = raw.strip()
    if len(name) >= 2 and name.startswith("'") and name.endswith("'"):
        name = name[1:-1].replace("''", "'")
    return name


# DAX identifiers: a quote in a table name and a closing bracket in a column or measure name are doubled.
def fmt_table(table: str) -> str:
    return "'" + table.replace("'", "''") + "'"


def fmt_column(table: str, column: str) -> str:
    return fmt_table(table) + "[" + column.replace("]", "]]") + "]"


def fmt_measure(measure: str) -> str:
    return "[" + measure.replace("]", "]]") + "]"


def column_table(column: Optional[str]) -> str:
    """The table of a column reference such as 'Sales'[Date]."""
    match = COL_REF.match(column or "")
    return table_name(match.group("t")) if match else ""


def quoted_name(name: str) -> str:
    name = name.strip()
    return name if name.startswith("'") else "'" + name.replace("'", "''") + "'"


def is_date(data_type: str) -> bool:
    return "date" in data_type.lower()


def col_key(table: str, column: str) -> str:
    return f"{table.lower()}\0{column.lower()}"


def call_spans(code: str) -> List[Dict[str, Any]]:
    """(name, start, end, argument spans) for every function call, skipping strings and quoted names."""
    spans: List[Dict[str, Any]] = []
    stack: List[Dict[str, Any]] = []
    n, i = len(code), 0
    while i < n:
        ch = code[i]
        if ch == '"':
            j = code.find('"', i + 1)
            while j != -1 and j + 1 < n and code[j + 1] == '"':
                j = code.find('"', j + 2)
            i = n if j == -1 else j + 1
            continue
        if ch == "'":
            j = code.find("'", i + 1)
            i = n if j == -1 else j + 1
            continue
        if ch == "(":
            # The identifier right before "(", whitespace allowed: the leftmost [A-Za-z_] of the trailing name run.
            k = i
            while k > 0 and code[k - 1].isspace():
                k -= 1
            end = k
            while k > 0 and (code[k - 1].isascii() and (code[k - 1].isalnum() or code[k - 1] in "_.")):
                k -= 1
            run = code[k:end]
            first = next((p for p, c in enumerate(run) if c.isascii() and (c.isalpha() or c == "_")), None)
            name = run[first:].upper() if first is not None else ""
            stack.append({"Name": name, "Start": i, "Spans": [], "A0": i + 1})
        elif ch == "," and stack:
            top = stack[-1]
            top["Spans"].append((top["A0"], i))
            top["A0"] = i + 1
        elif ch == ")" and stack:
            top = stack.pop()
            top["Spans"].append((top["A0"], i))
            spans.append({"Name": top["Name"], "Start": top["Start"], "End": i, "Spans": top["Spans"]})
        i += 1
    return spans


def conditional_calcs(code: str) -> set:
    """Start offsets of CALCULATE calls inside an IF/SWITCH whose condition tests a selection or filter state."""
    guard_vars = [m.group(1) for m in re.finditer(rf"\bVAR\s+([A-Za-z_]\w*)\s*=\s*(?:NOT\s*\(\s*)?{GUARD}", code, re.I)]
    spans = call_spans(code)
    out = set()
    for s in spans:
        if s["Name"] not in ("CALCULATE", "CALCULATETABLE"):
            continue
        for s2 in spans:
            if s2["Name"] in ("IF", "SWITCH") and s2["Start"] < s["Start"] and s["End"] < s2["End"] and s2["Spans"]:
                a = s2["Spans"][0]
                cond = code[a[0]:a[1]]
                if s2["Name"] == "SWITCH" and re.match(r"^\s*TRUE\s*\(\s*\)\s*$", cond, re.I) and len(s2["Spans"]) > 1:
                    cond = " ".join(code[x[0]:x[1]] for x in s2["Spans"][1::2])
                hit = bool(re.search(GUARD, cond, re.I))
                if not hit:
                    hit = any(re.search(rf"\b{re.escape(v)}\b", cond, re.I) for v in guard_vars)
                if hit:
                    out.add(s["Start"])
                    break
    return out


def calc_args(code: str) -> List[Dict[str, Any]]:
    """The filter arguments of every CALCULATE/CALCULATETABLE call, with the offset of its "("."""
    out: List[Dict[str, Any]] = []
    n = len(code)
    for m in re.finditer(r"\bCALCULATE(?:TABLE)?\s*\(", code, re.I):
        open_at = m.end() - 1
        i = start = m.end()
        depth = 1
        args: List[str] = []
        while i < n and depth:
            ch = code[i]
            if ch == '"':
                j = code.find('"', i + 1)
                while j != -1 and j + 1 < n and code[j + 1] == '"':
                    j = code.find('"', j + 2)
                i = n if j == -1 else j
            elif ch == "'":
                j = code.find("'", i + 1)
                i = n if j == -1 else j
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    args.append(code[start:i])
                    break
            elif ch == "," and depth == 1:
                args.append(code[start:i])
                start = i + 1
            i += 1
        for arg in args[1:]:
            arg = arg.strip()
            out.append({"Arg": arg, "Keep": bool(re.match(r"^KEEPFILTERS\s*\(", arg, re.I)), "OpenAt": open_at})
    return out


def grouped_query(column: str, measure: str, date_column: str = "", sample: bool = False) -> str:
    """One row: groups, distinct values and the largest value; with date_column, on the latest date the measure has a
    value (among the latest 400 dates); with sample, over the first 100 values of the column only."""
    m = fmt_measure(measure)
    stats = ('"groups", COUNTROWS(g), "distinct values", COUNTROWS(DISTINCT(SELECTCOLUMNS(g, "v", [value]))), '
             '"largest", MAXX(g, [value])')
    variables = filters = ""
    if sample:
        variables = f"VAR s = TOPN(100, VALUES({column}), {column}, ASC) "
        filters = f", TREATAS(s, {column})"
    if date_column:
        d = date_column
        return (f"EVALUATE VAR d = MAXX(FILTER(TOPN({RECIPE_DATES}, VALUES({d}), {d}, DESC), NOT ISBLANK({m})), {d}) "
                f"{variables}VAR g = SUMMARIZECOLUMNS({column}{filters}, TREATAS({{d}}, {d}), \"value\", {m}) "
                f"RETURN ROW(\"date\", d, {stats})")
    return f"EVALUATE {variables}VAR g = SUMMARIZECOLUMNS({column}{filters}, \"value\", {m}) RETURN ROW({stats})"


def group_count(rows: Optional[List[Dict[str, Any]]]) -> int:
    if not rows:
        return 0
    groups = field(rows[0], "groups")
    return 0 if groups is None else to_long(groups)


def compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def retry_after_seconds(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return (when - datetime.now(timezone.utc)).total_seconds()


# ---- The check -----------------------------------------------------------------------------------------

class CommonIssues:
    def __init__(self, args: argparse.Namespace, workspace_id: str, model_id: str, base_url: str) -> None:
        self.args = args
        self.workspace_id, self.model_id = workspace_id, model_id
        self.url = f"{base_url}/v1.0/myorg/groups/{workspace_id}/datasets/{model_id}/executeQueries"
        self.log: List[Dict[str, Any]] = []
        self.findings: List[Dict[str, Any]] = []
        self.gaps: List[str] = []
        self.cap_gaps: List[str] = []
        self.skips: Dict[str, Dict[str, List[str]]] = {"remote": {}, "budget": {}}
        self.check_queries = 0
        self.check_seconds = 0.0
        self.throttled = 0
        self.by_check: Dict[str, int] = {}
        self.last: Optional[Dict[str, Any]] = None
        self.last_ran = False
        self.last_reason = ""
        self.storage: Dict[str, str] = {}
        self.storage_known = False
        self.table_names: Dict[str, str] = {}
        self.reads: Dict[str, Dict[str, Any]] = {}
        self.remote_measures: set = set()
        self.prof: Dict[str, Dict[str, Any]] = {}

    # ---- Queries -------------------------------------------------------------------------------------
    def dax(self, check: str, query: str, timeout: int) -> Optional[List[Dict[str, Any]]]:
        """Rows as dicts, or None when the query fails or times out; every call is logged with its duration."""
        body = {"queries": [{"query": query}], "serializerSettings": {"includeNulls": True}}
        is_check = check != READ_MODEL
        if is_check:
            self.check_queries += 1
            self.by_check[check] = self.by_check.get(check, 0) + 1
        started = time.monotonic()
        attempt = 1
        while True:
            status: Optional[int] = None
            payload: Any = None
            text = message = failure_kind = ""
            headers: Dict[str, str] = {}
            try:
                response = fabric_rest.request("POST", self.url, resource=fabric_rest.POWERBI_RESOURCE, body=body,
                                               fabric=True, retries=0, timeout=timeout)
                status, payload, text = response.status, response.body, response.text
                headers = response.headers
            except fabric_rest.RestError as error:
                if error.status is None:
                    # fabric_rest kills az when an attempt times out; the service can keep running the query.
                    timed_out = bool(TIMED_OUT.search(str(error)))
                    failure_kind = f"no answer within {timeout} s" if timed_out else "network error"
                    message = str(error)
                else:
                    status, payload, headers = error.status, error.body, error.headers
                    text = compact(error.body) if error.body is not None else str(error)
            if failure_kind:
                # A dropped connection is retried, and a metadata read that timed out once (a cold model can take
                # long to load); a check query that timed out is not, because it can keep running on the service.
                timed_out = failure_kind != "network error"
                if attempt < 3 and (not timed_out or (not is_check and attempt < 2)):
                    time.sleep(2 * attempt)
                    attempt += 1
                    continue
                elapsed = time.monotonic() - started
                self.log.append({"Check": check, "Query": query, "Rows": None, "Status": failure_kind,
                                 "Error": limit_text(message, 300), "Seconds": elapsed})
                if is_check:
                    self.check_seconds += elapsed
                return None
            if status in (429, 503) and attempt < 4:
                # Throttled (the query API allows 120 queries a minute per user): wait as the service asks, at most a
                # minute. The wait counts toward the time budget.
                self.throttled += 1
                wait = 15 * attempt
                seconds = retry_after_seconds(headers.get("retry-after"))
                if seconds is not None:
                    wait = int(min(60, max(1, math.ceil(seconds))))
                time.sleep(wait)
                attempt += 1
                continue
            if status in (401, 403):
                raise CheckError(f"HTTP {status} from executeQueries: the query API needs Build permission on the "
                                 "model and the tenant setting that allows it.")
            rows: Optional[List[Dict[str, Any]]] = None
            failure = limit_text(text, 300) if status != 200 else ""
            if status == 200:
                results = payload.get("results") if isinstance(payload, dict) else None
                result = results[0] if isinstance(results, list) and results else None
                if not isinstance(result, dict):
                    failure = limit_text(text, 300)
                elif result.get("error") is not None:
                    failure = limit_text(compact(result["error"]), 300)
                else:
                    rows = []
                    tables = result.get("tables") or []
                    table = tables[0] if tables else None
                    for row in (table or {}).get("rows") or []:
                        if not isinstance(row, dict):
                            continue
                        item = {}
                        for key, value in row.items():
                            if "[" in key:
                                key = key[key.rfind("[") + 1:].rstrip("]")
                            item[key] = value
                        rows.append(item)
            elapsed = time.monotonic() - started
            self.log.append({"Check": check, "Query": query, "Rows": rows, "Status": status, "Error": failure,
                             "Seconds": elapsed})
            if is_check:
                self.check_seconds += elapsed
            return rows

    def is_remote(self, table: str) -> bool:
        # DirectQuery and Dual tables answer from their source; with unknown storage modes, every table counts as remote.
        if not self.storage_known:
            return True
        return self.storage.get(table.lower()) in REMOTE_MODES

    def skip_reason(self, tables: List[str], measures: List[str]) -> str:
        if not self.args.include_direct_query:
            why = "DirectQuery or Dual table" if self.storage_known else "storage mode unknown"
            if any(t and self.is_remote(t) for t in tables):
                return why
            if any(m and m in self.remote_measures for m in measures):
                return "the measure reads a DirectQuery or Dual table" if self.storage_known else why
        if self.check_queries >= self.args.max_queries or self.check_seconds >= self.args.time_budget_seconds:
            return "query budget reached"
        return ""

    def add_skip(self, reason: str, check: str, subject: str) -> None:
        skips = self.skips["budget" if reason == "query budget reached" else "remote"].setdefault(check, [])
        if subject not in skips:
            skips.append(subject)

    def check(self, check: str, subject: str, query: str, tables: Optional[List[str]] = None,
              measures: Optional[List[str]] = None) -> Optional[List[Dict[str, Any]]]:
        """One check query, unless it would read a DirectQuery or Dual table or the budget is spent. self.last holds
        its evidence either way (the query and its result, or why it did not run) and self.last_ran whether it ran."""
        reason = self.skip_reason(tables or [], measures or [])
        self.last_reason = reason
        if reason:
            self.add_skip(reason, check, subject)
            self.last = {"query": query, "result": f"not run ({reason})"}
            self.last_ran = False
            return None
        rows = self.dax(check, query, self.args.query_timeout_seconds)
        entry = self.log[-1]
        self.last = {"query": entry["Query"], "result": self.format_result(entry)}
        self.last_ran = True
        return rows

    @staticmethod
    def format_result(entry: Dict[str, Any]) -> str:
        if entry["Rows"] is None:
            status = entry["Status"]
            return f"failed (HTTP {status})" if isinstance(status, int) else f"failed ({status})"
        if entry["Check"] == READ_MODEL:
            return f"{len(entry['Rows'])} rows"
        return compact(entry["Rows"])

    # ---- Expressions ---------------------------------------------------------------------------------
    def table_reads(self, code: str) -> set:
        """Tables an expression names: quoted, or a bare name that matches a table, outside strings and [brackets]."""
        plain = re.sub(r"\[(?:[^\]]|\]\])*\]", "[]", STRING.sub('""', code))
        found = set()
        for m in re.finditer(r"'((?:[^']|'')+)'|\b([A-Za-z_][A-Za-z0-9_]*)\b(?!\s*\()", plain):
            name = m.group(1).replace("''", "'") if m.group(1) is not None else m.group(2)
            if name.lower() in self.table_names:
                found.add(self.table_names[name.lower()])
        return found

    def measure_reads(self, name: str) -> Dict[str, Any]:
        """Tables a measure reads, through the measures it builds on; Unknown when one of them has a blank expression."""
        if name in self.reads:
            return self.reads[name]
        tables: set = set()
        unknown = False
        seen: set = set()
        todo = [name]
        while todo:
            x = todo.pop()
            if x not in self.prof or x in seen:
                continue
            seen.add(x)
            if not self.prof[x]["Code"].strip():
                unknown = True
            tables |= self.prof[x]["Tables"]
            todo.extend(self.prof[x]["Uses"])
        self.reads[name] = {"Tables": tables, "Unknown": unknown}
        return self.reads[name]

    def expression_evidence(self, measure: str) -> Dict[str, str]:
        return {"expression": f"[{measure}]", "text": limit_text(self.prof[measure]["Code"], 300)}

    def add_finding(self, check: str, subject: str, text: str, evidence: List[Any], confirmed: Optional[bool]) -> None:
        self.findings.append({"check": check, "subject": subject, "text": text, "confirmed": confirmed,
                              "queryCheck": "", "evidence": [e for e in evidence if e is not None]})

    # ---- Run -----------------------------------------------------------------------------------------
    def run(self) -> Dict[str, Any]:
        clock = time.monotonic()
        include_dq = self.args.include_direct_query
        prof = self.prof

        columns = self.dax(READ_MODEL, 'EVALUATE SELECTCOLUMNS(INFO.VIEW.COLUMNS(), "Table", [Table], "Name", [Name], "DataType", [DataType], "IsHidden", [IsHidden], "Type", [Type])', METADATA_TIMEOUT)
        measures = self.dax(READ_MODEL, 'EVALUATE SELECTCOLUMNS(INFO.VIEW.MEASURES(), "Table", [Table], "Name", [Name], "Expression", [Expression], "DataType", [DataType], "IsHidden", [IsHidden], "Description", [Description])', METADATA_TIMEOUT)
        rel_rows = self.dax(READ_MODEL, 'EVALUATE SELECTCOLUMNS(INFO.VIEW.RELATIONSHIPS(), "FromTable", [FromTable], "FromColumn", [FromColumn], "ToTable", [ToTable], "ToColumn", [ToColumn], "IsActive", [IsActive], "Relationship", [Relationship], "FromCard", [FromCardinality], "ToCard", [ToCardinality], "AssumeRI", [RelyOnReferentialIntegrity])', METADATA_TIMEOUT)
        if columns is None or measures is None or rel_rows is None:
            bad = next(e for e in self.log if e["Rows"] is None)
            detail = f": {bad['Error']}" if bad["Error"] else ""
            # executeQueries is documented as not supporting INFO functions, though it answers INFO.VIEW today; it is
            # kept because executeDaxQueries returns Apache Arrow, which this script cannot decode.
            raise CheckError(f"Could not read the model metadata with INFO.VIEW through executeQueries (status {bad['Status']}{detail}). That API is documented as not supporting INFO functions, so the service may have stopped answering them. No check ran; continue distillation from the schema and report the common issues check as a gap.")
        # Storage modes decide what may be scanned; without them no table is scanned.
        table_rows = self.dax(READ_MODEL, 'EVALUATE SELECTCOLUMNS(INFO.VIEW.TABLES(), "Name", [Name], "StorageMode", [StorageMode])', METADATA_TIMEOUT)
        if table_rows is not None:
            self.storage_known = True
            for tr in table_rows:
                name = ps_str(field(tr, "Name"))
                if not name:
                    continue
                self.table_names[name.lower()] = name
                self.storage[name.lower()] = ps_str(field(tr, "StorageMode")).lower()

        cols: Dict[str, Dict[str, Any]] = {}
        for c in columns:
            table = ps_str(field(c, "Table"))
            self.table_names.setdefault(table.lower(), table)
            if ps_str(field(c, "Type")).lower() == "rownumber" or SYSTEM_TABLE.search(table):
                continue
            name = ps_str(field(c, "Name"))
            cols[col_key(table, name)] = {"Table": table, "Name": name, "DataType": ps_str(field(c, "DataType")),
                                          "Hidden": truthy(field(c, "IsHidden"))}
        rels = [r for r in rel_rows if not SYSTEM_TABLE.search(ps_str(field(r, "FromTable")))
                and not SYSTEM_TABLE.search(ps_str(field(r, "ToTable")))]
        one_side = {ps_str(field(r, "ToTable")) for r in rels
                    if ps_str(field(r, "ToCard")).lower() == "one" and truthy(field(r, "IsActive"))}
        mnames = {ps_str(field(x, "Name")).lower(): ps_str(field(x, "Name")) for x in measures}

        # Relationships: the one-side columns, and the many-to-one candidates for the coverage check.
        one_side_columns: set = set()
        rel_cands: List[Dict[str, Any]] = []
        for r in rel_rows:
            # Table and column names come from the structured columns; the Relationship text is only a fallback.
            from_table, from_column = ps_str(field(r, "FromTable")), ps_str(field(r, "FromColumn"))
            to_table, to_column = ps_str(field(r, "ToTable")), ps_str(field(r, "ToColumn"))
            if from_table and from_column and to_table and to_column:
                ft, tt = fmt_table(from_table), fmt_table(to_table)
                fk, tk = fmt_column(from_table, from_column), fmt_column(to_table, to_column)
            else:
                rm = REL_PATTERN.match(ps_str(field(r, "Relationship")).strip())
                if not rm:
                    continue
                ft, tt = quoted_name(rm.group("ft")), quoted_name(rm.group("tt"))
                from_column, to_column = rm.group("fc"), rm.group("tc")
                fk, tk = f"{ft}[{from_column}]", f"{tt}[{to_column}]"
            active = truthy(field(r, "IsActive"))
            if active:
                one_side_columns.add(tk)
            if (not active or ps_str(field(r, "FromCard")).lower() != "many"
                    or ps_str(field(r, "ToCard")).lower() != "one"):
                continue
            if SYSTEM_TABLE.search(tt.strip("'")) or SYSTEM_TABLE.search(ft.strip("'")):
                continue
            rel_cands.append({"Ft": ft, "Tt": tt, "Fk": fk, "Tk": tk, "From": table_name(ft), "To": table_name(tt),
                              "FromColumn": from_column, "ToColumn": to_column, "Index": len(rel_cands),
                              "AssumeRI": ps_str(field(r, "AssumeRI")).lower() == "true"})

        # ---- Profile every measure ----------------------------------------------------------------------
        for x in measures:
            name = ps_str(field(x, "Name"))
            code = remove_dax_comments(ps_str(field(x, "Expression")))
            nostr = STRING.sub('""', code)
            uses: List[str] = []
            for r in re.finditer(rf"(?P<t>{TBL})?\s*\[(?P<c>[^\]]+)\]", code):
                t = table_name(r.group("t")) if r.group("t") is not None else ""
                lc = r.group("c").lower()
                if (not (t and f"{t.lower()}\0{lc}" in cols) and lc in mnames and mnames[lc] != name
                        and mnames[lc] not in uses):
                    uses.append(mnames[lc])
            replaced: List[Dict[str, Any]] = []
            cond_calcs = conditional_calcs(code)
            for ca in calc_args(code):
                if ca["Keep"]:
                    continue
                fm = FILTER_ARG.match(ca["Arg"]) or NOT_BLANK_ARG.match(ca["Arg"])
                if not fm:
                    continue
                cm = COL_REF.match(fm.group("col"))
                t, c = table_name(cm.group("t")), cm.group("c")
                if col_key(t, c) not in cols:
                    continue
                rhs = fm.group("rhs").strip()
                if fm.group("op").upper() == "ISBLANK":
                    pred: Optional[str] = "is not blank"
                else:
                    val = limit_text(rhs, 40) if re.match(rf"^(?:{LIT})\Z", rhs, re.I) else None
                    opx = re.sub(r"\s+", " ", fm.group("op")).upper()
                    pred = ("NOT " if fm.group("neg") is not None else "") + f"{opx} {val}" if val else None
                guarded = bool(re.search(
                    rf"\b(ISFILTERED|ISCROSSFILTERED|HASONEVALUE|HASONEFILTER|ISINSCOPE|SELECTEDVALUE)\s*\(\s*'?{re.escape(t)}'?\s*[\[\),]",
                    code, re.I)) or ca["OpenAt"] in cond_calcs
                replaced.append({"T": t, "C": c, "Pred": pred, "Guard": guarded})
            prof[name] = {"Hidden": truthy(field(x, "IsHidden")), "Type": ps_str(field(x, "DataType")), "Uses": uses,
                          "Code": code, "Replaced": replaced, "Tables": self.table_reads(code),
                          "Today": bool(re.search(r"\b(TODAY|NOW|UTCNOW|UTCTODAY)\s*\(", nostr, re.I)),
                          "Const": bool(re.match(rf"^\s*({LIT})\s*\Z", code, re.I))}
        if prof and not any(p["Code"].strip() for p in prof.values()):
            self.gaps.append("Measure expressions came back blank: INFO.VIEW.MEASURES returns them only to users with Write permission on the model. These checks read them and did not run: filter overrides, clock-based measures, measures blank with nothing filtered, the latest dates of the date columns measures read, the latest-date query and day offsets.")
        used_by: Dict[str, int] = {}
        for p in prof.values():
            for u in p["Uses"]:
                used_by[u] = used_by.get(u, 0) + 1
        vis = [n for n, p in prof.items() if not p["Hidden"]]

        # ---- Storage: DirectQuery and Dual tables, and the measures that read them --------------------------
        remote_tables = sorted(self.table_names.get(k, k) for k, mode in self.storage.items() if mode in REMOTE_MODES)
        # How many visible measures read each table, through the measures they build on.
        readers: Dict[str, int] = {}
        for n in prof:
            reads = self.measure_reads(n)
            if (not self.storage_known or (reads["Unknown"] and remote_tables)
                    or any(self.is_remote(t) for t in reads["Tables"])):
                self.remote_measures.add(n)
            if not prof[n]["Hidden"]:
                for t in reads["Tables"]:
                    readers[t.lower()] = readers.get(t.lower(), 0) + 1

        # ---- Date candidates, from the expressions ------------------------------------------------------
        date_measures = [n for n, p in prof.items() if is_date(p["Type"]) and (not p["Hidden"] or used_by.get(n, 0))][:20]
        max_cols: set = set()
        for p in prof.values():
            for mm in re.finditer(rf"\bMAX\s*\(\s*(?P<t>{TBL})\s*\[(?P<c>[^\]]+)\]", p["Code"], re.I):
                t, c = table_name(mm.group("t")), mm.group("c")
                key = col_key(t, c)
                if key in cols and is_date(cols[key]["DataType"]):
                    max_cols.add(f"{t}\0{c}")
        max_col_list = sorted(max_cols)[:12]
        max_col_names = [fmt_column(*key.split("\0", 1)) for key in max_col_list]
        date_column = next((c for c in max_col_names if c in one_side_columns), None) or next(iter(max_col_names), None)
        clock_names = sorted(n for n in vis if prof[n]["Today"]
                             or any(u in prof and prof[u]["Today"] for u in prof[n]["Uses"]))

        def date_column_for(measure: str) -> Optional[str]:
            # A date column the measure, or a measure it builds on, reads (a dimension's first); else the model-wide choice.
            seen: set = set()
            todo = [measure]
            read: List[str] = []
            while todo:
                x = todo.pop()
                if x not in prof or x in seen:
                    continue
                seen.add(x)
                for r in COL_ANY.finditer(prof[x]["Code"]):
                    key = col_key(table_name(r.group("t")), r.group("c"))
                    if key in cols and is_date(cols[key]["DataType"]):
                        col = fmt_column(cols[key]["Table"], cols[key]["Name"])
                        if col not in read:
                            read.append(col)
                todo.extend(prof[x]["Uses"])
            return next((c for c in read if c in one_side_columns), None) or next(iter(read), None) or date_column

        # ---- Check 1: filter override (findings from the expressions; queries most-used column first) -----
        by_col: Dict[str, Dict[str, Any]] = {}
        for n, p in prof.items():
            for r in p["Replaced"]:
                entry = by_col.setdefault(col_key(r["T"], r["C"]), {"T": r["T"], "C": r["C"], "Set": [], "Guard": []})
                entry["Guard" if r["Guard"] else "Set"].append((n, r["Pred"]))

        def dependents(names: List[str]) -> List[str]:
            name_set = set(names)
            found = set()
            for start in vis:
                stack = [start]
                seen: set = set()
                while stack:
                    x = stack.pop()
                    if x in seen or x not in prof:
                        continue
                    seen.add(x)
                    if x in name_set and x != start:
                        found.add(start)
                        break
                    stack.extend(prof[x]["Uses"])
            return sorted(found - name_set)

        rank_keys = []
        for key, e in by_col.items():
            dt = is_date(cols[key]["DataType"])
            rank = 0 if e["T"] in one_side and not dt else 1 if dt else 2
            rank_keys.append((f"{rank}\0{e['T']}\0{e['C']}", key))
        pending: List[Dict[str, Any]] = []
        for sort_key, key in sorted(rank_keys):
            if not sort_key.startswith("0\0"):
                continue
            info = by_col[key]
            t, c = info["T"], info["C"]
            fc = fmt_column(t, c)
            if info["Set"]:
                setters = sorted({s[0] for s in info["Set"]})
                hows = {f"[{s[0]}] keeps {fc} {s[1]}" if s[1] else f"[{s[0]}] sets {fc} to a computed value"
                        for s in info["Set"]}
                how = "; ".join(sorted(hows))[:420]
                deps = dependents(setters)
                base = (f"- {fc}: {how}. Inside them a question's filter on {fc} is replaced, so filtering or grouping "
                        f"them by [{c}] repeats one total.")
                built = ""
                if deps:
                    built = (" Built on them: " + ", ".join(f"[{d}]" for d in deps[:8])
                             + (f" and {len(deps) - 8} more" if len(deps) > 8 else "") + ".")
                # Confirmed below, on one measure, preferring a fixed value.
                literal = sorted(s[0] for s in info["Set"] if s[1])
                first = literal[0] if literal else setters[0]
                self.add_finding("filter override", fc, base + built, [self.expression_evidence(first)], None)
                affected = sum(1 for s in setters if not prof[s]["Hidden"]) + len(deps)
                pending.append({"Finding": self.findings[-1], "T": t, "C": c, "Column": fc, "Measure": first,
                                "Setters": len(setters), "Base": base, "Built": built, "Affected": affected,
                                "Hidden": int(cols[col_key(t, c)]["Hidden"]), "Order": len(pending)})
            for g in info["Guard"]:
                line = (f"- [{g[0]}] applies {fc} {g[1] if g[1] else '(a computed value)'} only in one branch "
                        f"(a selection, or the question not filtering '{t}'): a default, not an override.")
                self.add_finding("filter default", f"[{g[0]}] on {fc}", line, [self.expression_evidence(g[0])], None)
        by_value = sorted(pending, key=lambda p: (-p["Affected"], p["Hidden"], p["Order"]))
        skipped_overrides: List[str] = []
        for i, item in enumerate(by_value):
            t, c = item["T"], item["C"]
            finding = item["Finding"]
            if i >= OVERRIDE_CAP:
                finding["queryCheck"] = f"only the {OVERRIDE_CAP} override columns most measures use are queried"
                skipped_overrides.append(item["Column"])
                continue
            evidence = list(finding["evidence"])
            # An equivalent column: the same type and distinct count, then the same value in at least 95% of rows.
            cands = [e["Name"] for e in cols.values()
                     if e["Table"].lower() == t.lower() and not e["Hidden"] and e["Name"] != c][:12]
            # Positional result names (c0 = the filtered column), so no column name has to survive as a DAX string.
            expr = ", ".join([f'"c0", DISTINCTCOUNT({fmt_column(t, c)})']
                             + [f'"c{k + 1}", DISTINCTCOUNT({fmt_column(t, x)})' for k, x in enumerate(cands)])
            rows = self.check("filter override: equivalent columns", item["Column"], f"EVALUATE ROW({expr})", [t])
            evidence.append(self.last)
            distinct = None
            verified: List[Dict[str, str]] = []
            if rows:
                row = rows[0]
                c0 = distinct = field(row, "c0")
                dtype = cols[col_key(t, c)]["DataType"]
                same = []
                if truthy(c0) and is_number(c0) and c0 >= 20:
                    same = [x for k, x in enumerate(cands)
                            if field(row, f"c{k + 1}") == c0 and cols[col_key(t, x)]["DataType"] == dtype][:3]
                # Comparing two columns row by row is a formula-engine scan: only on an Import table of bounded size.
                if same and not (to_float(c0) <= EQUALITY_MAX and self.storage.get(t.lower()) == "import"):
                    why = f"more than {EQUALITY_MAX:,} values" if to_float(c0) > EQUALITY_MAX else "not an Import table"
                    self.cap_gaps.append(f"The equal-value check for an equivalent column of {item['Column']} did not run ({why}), so none is suggested.")
                    same = []
                for x in same:
                    eq = self.check("filter override: equal values", item["Column"],
                                    f'EVALUATE ROW("eq", COUNTROWS(FILTER({fmt_table(t)}, {fmt_column(t, c)} == {fmt_column(t, x)})), "n", COUNTROWS({fmt_table(t)}))',
                                    [t])
                    evidence.append(self.last)
                    if eq and truthy(field(eq[0], "n")):
                        eqn = field(eq[0], "eq") or 0
                        row_count = field(eq[0], "n")
                        if to_float(eqn) >= 0.95 * to_float(row_count):
                            verified.append({"Name": x, "Text": f"{fmt_column(t, x)} (the same value in {n0(eqn)} of {n0(row_count)} rows)"})
            finding["text"] = (item["Base"] + (f" Filter {' or '.join(v['Text'] for v in verified[:2])} instead." if verified else "")
                               + item["Built"])
            alt = fmt_column(t, verified[0]["Name"]) if verified else ""
            # Confirm: grouped by its column, an override shows one value in every group. A column with many values is
            # grouped on a sample; a measure blank with nothing filtered is grouped again on the latest date it has a value.
            sample = distinct is not None and to_float(distinct) > SAMPLE_ABOVE
            scope = ""
            grouped = self.check("filter override: grouped by the column", item["Column"],
                                 grouped_query(item["Column"], item["Measure"], "", sample), [t], [item["Measure"]])
            evidence.append(self.last)
            ran, reason = self.last_ran, self.last_reason
            if ran and group_count(grouped) < 2 and date_column:
                scope = date_column_for(item["Measure"]) or ""
                grouped = self.check("filter override: grouped by the column on its latest date", item["Column"],
                                     grouped_query(item["Column"], item["Measure"], scope, sample),
                                     [t, column_table(scope)], [item["Measure"]])
                evidence.append(self.last)
                if not self.last_ran:
                    ran, reason = False, self.last_reason
            if ran and group_count(grouped) >= 2:
                values = field(grouped[0], "distinct values")
                finding["confirmed"] = values == 1
                over = f" on a sample of 100 of its {n0(distinct)} values (sampled)" if sample else ""
                finding["queryCheck"] = (
                    f"for [{item['Measure']}]: grouped by {item['Column']}{over}"
                    f"{' on the latest date with a value' if scope else ''}, it shows {n0(values)} value"
                    f"{'s' if values != 1 else ''} across {group_count(grouped):,} groups"
                    f"{'; the other measures listed come from their expressions' if item['Setters'] > 1 else ''}")
            elif not ran:
                finding["queryCheck"] = reason
            if alt:
                self.check("filter override: grouped by the equivalent column", item["Column"],
                           grouped_query(alt, item["Measure"], scope, sample),
                           [t, column_table(scope) if scope else ""], [item["Measure"]])
                evidence.append(self.last)
            finding["evidence"] = evidence
        if skipped_overrides:
            self.cap_gaps.append(f"Only the {OVERRIDE_CAP} override columns most measures use were queried; not checked: {join_names(skipped_overrides, 6)}.")

        # ---- Check 2: latest and current dates ----------------------------------------------------------
        date_values: Dict[str, str] = {}
        date_evidence: Dict[str, Any] = {}
        latest_evidence: List[Any] = []
        blank_evidence: List[Any] = []
        date_specs: List[Dict[str, Any]] = []
        for n in date_measures:
            rows = self.check("dates: date-valued measure", f"[{n}]", f'EVALUATE ROW("v", {fmt_measure(n)})', [], [n])
            if not self.last_ran:
                continue
            date_evidence[n] = self.last
            v = field(rows[0], "v") if rows else None
            date_values[n] = first10(v) if truthy(v) else "blank"
        today_rows = self.check("dates: TODAY()", "TODAY()", 'EVALUATE ROW("t", TODAY())')
        today_evidence = self.last
        today = first10(field(today_rows[0], "t")) if today_rows else "?"
        latest: Dict[str, str] = {}
        for key in max_col_list:
            t, c = key.split("\0", 1)
            rows = self.check("dates: latest value of a date column", fmt_column(t, c),
                              f'EVALUATE ROW("v", MAX({fmt_column(t, c)}))', [t])
            if not self.last_ran:
                continue
            latest_evidence.append(self.last)
            v = field(rows[0], "v") if rows else None
            latest[fmt_column(t, c)] = "not read (query failed)" if rows is None else first10(v) if truthy(v) else "blank"

        # ---- The latest date with a value: clock-based measures now, measures blank unfiltered after the check ---
        # It depends on the question's filters, so the finding gives the query that finds it, not a fixed date.
        recipe_names: List[str] = []
        recipe_evidence: Dict[str, Any] = {}
        recipe_column: Dict[str, Optional[str]] = {}

        def recipe(measure: str) -> None:
            col = date_column_for(measure)
            recipe_column[measure] = col
            self.check("dates: latest date with a value", f"[{measure}]",
                       f'EVALUATE ROW("latest with a value", MAXX(FILTER(TOPN({RECIPE_DATES}, VALUES({col}), {col}, DESC), NOT ISBLANK({fmt_measure(measure)})), {col}))',
                       [column_table(col)], [measure])
            recipe_evidence[measure] = self.last

        for n in clock_names[:4]:
            recipe_names.append(n)
            if date_column:
                recipe(n)

        # ---- Measures blank with nothing filtered: the clock first, then the most used ------------------
        blank: List[str] = []
        hubs = []
        for n, p in prof.items():
            if (not p["Hidden"] and not p["Const"] and not is_date(p["Type"]) and p["Type"].lower() not in ("text", "string")
                    and (used_by.get(n, 0) >= 2 or p["Today"])):
                hubs.append((-int(p["Today"]), -used_by.get(n, 0), len(hubs), n))
        for *_, n in sorted(hubs)[:40]:
            rows = self.check("dates: blank when nothing is filtered", f"[{n}]", f'EVALUATE ROW("v", {fmt_measure(n)})', [], [n])
            if self.last_ran and rows is not None and (not rows or field(rows[0], "v") is None):
                blank.append(n)
                blank_evidence.append(self.last)
        for n in blank[:12]:
            if len(recipe_names) >= 4:
                break
            if n in recipe_names:
                continue
            recipe_names.append(n)
            if date_column:
                recipe(n)

        date_lines = ["- TODAY() is " + today + ". Latest data in date columns the measures read: "
                      + "; ".join(f"{k} = {v}" for k, v in latest.items()) + "."]
        date_specs.append({"Check": "latest dates", "Subject": "date columns", "Evidence": [today_evidence] + latest_evidence})
        for n, value in date_values.items():
            date_lines.append(f"- [{n}] returns {value}: {limit_text(prof[n]['Code'], 160)}")
            date_specs.append({"Check": "date-valued measure", "Subject": f"[{n}]",
                               "Evidence": [date_evidence[n], self.expression_evidence(n)]})
        if clock_names:
            names = ", ".join(f"[{n}]" for n in clock_names[:12])
            date_lines.append(f"- Relative to TODAY() (the clock, not the latest data): {names}. On data older than today they can return blank or partial results; give an explicit date instead.")
            reader = ([n for n in clock_names if prof[n]["Today"]] + clock_names)[0]
            date_specs.append({"Check": "clock-based measures", "Subject": names, "Evidence": [self.expression_evidence(reader)]})
        if blank:
            names = ", ".join(f"[{n}]" for n in blank[:12])
            date_lines.append(f"- Return blank when nothing is filtered, although data exists: {names}. Filter a date on or before the latest data date (or the selection the measure needs).")
            date_specs.append({"Check": "blank with nothing filtered", "Subject": names, "Evidence": blank_evidence[:12]})
        offsets: Dict[str, List[str]] = {}
        for n in sorted(vis):
            plain = STRING.sub('""', prof[n]["Code"])
            # Only measures with date logic: the clock, a date function, or a date column.
            reads_date = prof[n]["Today"] or bool(re.search(
                r"\b(DATEADD|DATESBETWEEN|DATESINPERIOD|DATESYTD|DATESMTD|DATESQTD|EDATE|EOMONTH|DATEDIFF|PARALLELPERIOD|SAMEPERIODLASTYEAR|DATE)\s*\(",
                plain, re.I))
            if not reads_date:
                reads_date = any(col_key(table_name(r.group("t")), r.group("c")) in cols
                                 and is_date(cols[col_key(table_name(r.group("t")), r.group("c"))]["DataType"])
                                 for r in COL_ANY.finditer(plain))
            if not reads_date:
                continue
            for om in re.finditer(r"(?<![A-Za-z_\.])-\s*(\d{1,4})\b(?!\s*,\s*(?i:DAY|MONTH|QUARTER|YEAR))", plain):
                o = om.group(1)
                if 1 < int(o) <= 1000 and (date_measures or max_col_list):
                    offsets.setdefault(o, []).append(n)
        if offsets:
            ordered = sorted(offsets, key=lambda o: (int(o), list(offsets).index(o)))
            date_lines.append("- Day offsets in date logic: " + "; ".join(
                f"-{o} in " + ", ".join(f"[{x}]" for x in offsets[o][:4]) for o in ordered) + ".")
            date_specs.append({"Check": "day offsets", "Subject": "date logic",
                               "Evidence": [self.expression_evidence(offsets[o][0]) for o in ordered[:3]]})
        fiscal: set = set()
        fiscal_by = None
        for n, p in prof.items():
            for fm in re.finditer(r'\b(?:TOTALYTD|DATESYTD)\s*\([^"]*?"(\d{1,2}[-/]\d{1,2})"', p["Code"], re.I):
                fiscal.add(fm.group(1))
                fiscal_by = fiscal_by or n
        if fiscal:
            date_lines.append(f"- Year-to-date measures end the fiscal year on {', '.join(sorted(fiscal))}.")
            date_specs.append({"Check": "fiscal year end", "Subject": "year-to-date measures",
                               "Evidence": [self.expression_evidence(fiscal_by)]})

        # ---- Check 3: relationship coverage, last; at most 12 relationships, most-used first -------------
        # Dimensions with columns people group by, then facts that visible measures read (the most read first), then
        # non-date keys.
        for rc in rel_cands:
            dim_visible = any(e["Table"].lower() == rc["To"].lower() and not e["Hidden"]
                              and e["Name"].lower() != rc["ToColumn"].lower() for e in cols.values())
            from_key = col_key(rc["From"], rc["FromColumn"])
            rc["DateKey"] = int(from_key in cols and is_date(cols[from_key]["DataType"]))
            rc["DimHidden"] = int(not dim_visible)
            rc["Readers"] = readers.get(rc["From"].lower(), 0)
        eligible: List[Dict[str, Any]] = []
        for rc in sorted(rel_cands, key=lambda r: (r["DimHidden"], int(r["Readers"] == 0), r["DateKey"], -r["Readers"], r["Index"])):
            why = self.skip_reason([rc["From"], rc["To"]], [])
            if why and why != "query budget reached":
                self.add_skip(why, "coverage: unmatched keys and rows", f"{rc['Fk']} -> {rc['Tt']}")
                continue
            eligible.append(rc)
        found: List[Dict[str, Any]] = []
        for rc in eligible[:COVERAGE_CAP]:
            # The fact rows under the dimension's blank member are the ones with no match: storage-engine counts only.
            fk, tk, ft, tt = rc["Fk"], rc["Tk"], rc["Ft"], rc["Tt"]
            rows = self.check("coverage: unmatched keys and rows", f"{fk} -> {tt}",
                              f'EVALUATE ROW("keys", DISTINCTCOUNT({fk}), "unmatched_keys", CALCULATE(DISTINCTCOUNT({fk}), ISBLANK({tk})), '
                              f'"rows", COUNTROWS({ft}), "unmatched_rows", CALCULATE(COUNTROWS({ft}), ISBLANK({tk})), "blank_key_rows", CALCULATE(COUNTROWS({ft}), ISBLANK({fk})), '
                              f'"dim_blank_keys", CALCULATE(COUNTROWS({tt}), ISBLANK({tk})))', [rc["From"], rc["To"]])
            if not self.last_ran or not rows:
                continue
            row = rows[0]
            total, bad, unmatched = number(row, "rows"), number(row, "unmatched_rows"), number(row, "unmatched_keys")
            blank_rows = number(row, "blank_key_rows")
            if number(row, "dim_blank_keys") > 0:
                # A dimension row with a blank key matches the fact's blank keys; only the other rows have no match.
                bad = max(0.0, bad - blank_rows)
                if blank_rows > 0:
                    unmatched = max(0.0, unmatched - 1)
                blank_rows = 0.0
            if total > 0 and bad / total >= 0.05:
                found.append({"Fact": fk, "Dim": tt, "Keys": number(row, "keys"), "Unmatched": unmatched,
                              "Share": bad / total, "Index": len(found), "Evidence": self.last,
                              "AssumeRI": rc["AssumeRI"], "BlankRows": blank_rows})
        if len(eligible) > COVERAGE_CAP:
            rest = [f"{r['Fk']} -> {r['Tt']}" for r in eligible[COVERAGE_CAP:]]
            self.cap_gaps.append(f"Relationship coverage checked {COVERAGE_CAP} of {len(eligible)} relationships: dimensions with visible columns first, then facts that visible measures read (the most read first), then non-date keys. Not checked: {join_names(rest, 4)}.")

        # ---- Findings ---------------------------------------------------------------------------------------------
        use_recipe = bool(recipe_names) and bool(date_column)
        for i, line in enumerate(date_lines):
            spec = date_specs[i]
            if i == 0:
                if not (latest or use_recipe):
                    continue
                text = (f"- TODAY() is {today}. The latest date in a column is not the latest date a measure has a value; that date can differ by product, account or any other filter."
                        if use_recipe else line)
                self.add_finding(spec["Check"], spec["Subject"], text, spec["Evidence"], None)
                continue
            self.add_finding(spec["Check"], spec["Subject"], line, spec["Evidence"], None)
        if use_recipe:
            for n in recipe_names:
                col = recipe_column[n]
                self.add_finding("latest-date recipe", f"[{n}]",
                                 f"- Latest snapshot of [{n}]: first evaluate MAXX(FILTER(VALUES({col}), NOT ISBLANK({fmt_measure(n)})), {col}) with the question's own filters, then filter {col} to that date.",
                                 [recipe_evidence[n]], None)
        for f in sorted(found, key=lambda f: (-f["Share"], f["Index"]))[:8]:
            pct, rest_pct = round(f["Share"] * 100), round((1 - f["Share"]) * 100)
            text = (f"- {n0(f['Unmatched'])} of {n0(f['Keys'])} values of {f['Fact']} ({pct}% of its rows) have no row in {f['Dim']}"
                    + (f" (a blank key on {n0(f['BlankRows'])} of those rows)" if f["BlankRows"] > 0 else "") + ". "
                    + (f"The relationship assumes referential integrity, so grouped or filtered by {f['Dim']} columns those rows are dropped. To count, rank, group or filter these rows, "
                       if f["AssumeRI"] else
                       f"Grouped or filtered by {f['Dim']} columns, those rows fall under a blank member: it is real data, not missing data. To rank, group or filter these rows, ")
                    + f"use {f['Fact']} directly; {f['Dim']} attributes describe only the matched {rest_pct}%.")
            self.add_finding("relationship coverage", f"{f['Fact']} -> {f['Dim']}", text, [f["Evidence"]], True)

        # ---- Checks not run -----------------------------------------------------------------------------------------
        if self.skips["remote"]:
            why = (f"DirectQuery or Dual storage: {len(remote_tables)} of {len(self.storage)} tables ({join_names(remote_tables, 4)}). Their queries run on the source, so these checks skipped them"
                   if self.storage_known else "Storage modes could not be read from INFO.VIEW.TABLES, so these checks scanned no table")
            self.gaps.append(f"{why} (rerun with --include-direct-query to include them): {format_skips(self.skips['remote'])}.")
        if self.throttled:
            self.gaps.append(f"The service throttled {self.throttled} request(s) (HTTP 429 or 503) and the check waited before retrying; the waits count toward the time budget. The query API allows 120 queries a minute per user, so run the check for one model at a time.")
        if self.skips["budget"]:
            self.gaps.append(f"Query budget reached after {self.check_queries} check queries and {self.check_seconds:.0f} s of query time (--max-queries {self.args.max_queries}, --time-budget-seconds {self.args.time_budget_seconds}). Not run: {format_skips(self.skips['budget'])}.")
        self.gaps.extend(self.cap_gaps)

        metadata = [e for e in self.log if e["Check"] == READ_MODEL]
        slowest = max(self.log, key=lambda e: e["Seconds"]) if self.log else None
        cost = {
            "metadataQueries": len(metadata), "metadataSeconds": round(sum(e["Seconds"] for e in metadata), 1),
            "checkQueries": self.check_queries, "checkSeconds": round(self.check_seconds, 1),
            "slowestQuerySeconds": round(slowest["Seconds"], 1) if slowest else 0,
            "slowestQuery": slowest["Check"] if slowest else "",
            "elapsedSeconds": round(time.monotonic() - clock, 1),
            "maxQueries": self.args.max_queries, "timeBudgetSeconds": self.args.time_budget_seconds,
            "queryTimeoutSeconds": self.args.query_timeout_seconds, "includeDirectQuery": bool(include_dq),
            "directQueryOrDualTables": len(remote_tables), "throttledRetries": self.throttled,
            "checkQueriesByCheck": self.by_check,
        }
        return {"today": today, "cost": cost, "metadata": len(metadata)}

    # ---- Output ---------------------------------------------------------------------------------------------
    def sorted_findings(self) -> List[Dict[str, Any]]:
        # Most answer-changing first: confirmed overrides, dates, coverage; then unconfirmed overrides and defaults.
        def rank(item: Any) -> int:
            i, f = item
            if f["check"] == "filter override":
                r = 0 if f["confirmed"] is True else 3 if f["confirmed"] is None else 4
            else:
                r = {"relationship coverage": 2, "filter default": 5}.get(f["check"], 1)
            return r * 10000 + i
        return [f for _, f in sorted(enumerate(self.findings), key=rank)]

    def review(self, findings: List[Dict[str, Any]], metadata: int) -> str:
        lines = [f"# Model findings: {self.workspace_id} / {self.model_id}", "",
                 f"{len(self.findings)} finding(s) from {len(self.log)} read-only queries ({metadata} for metadata, then {self.check_queries} checks in {self.check_seconds:.0f} s within a budget of {self.args.max_queries} queries and {self.args.time_budget_seconds} s), most answer-changing first. Findings are evidence, not drafts: check each against its evidence, keep only what changes an answer the context should serve, and write it into topic guidance yourself, as references/sources/model-analysis.md describes.",
                 ""]
        if self.gaps:
            lines += ["## Checks not run", ""] + [f"- {g}" for g in self.gaps] + [""]
        if findings:
            lines += ["| # | Check | Subject | Query check |", "|---|---|---|---|"]
            for number_, f in enumerate(findings, 1):
                state = ("confirmed" if f["confirmed"] is True else "not confirmed" if f["confirmed"] is False
                         else "not checked" if f["check"] == "filter override" else "")
                subject = limit_text(f["subject"], 90).replace("|", "\\|")
                lines.append(f"| {number_} | {f['check']} | {subject} | {state} |")
            lines.append("")
        for number_, f in enumerate(findings, 1):
            if f["confirmed"] is True:
                state = f" (confirmed by query {f['queryCheck']})"
            elif f["confirmed"] is False:
                state = f" (not confirmed by query {f['queryCheck']})"
            elif f["check"] == "filter override":
                state = f" (not checked: {f['queryCheck'] or 'the grouped query returned no groups'})"
            else:
                state = ""
            lines += [f"## {number_}. {f['check']}: {f['subject']}{state}", "",
                      f"Suggested wording: {f['text'].lstrip('- ')}", ""]
            for e in f["evidence"]:
                if "expression" in e:
                    lines += [f"Expression of {e['expression']}: `{e['text']}`", ""]
                else:
                    lines += ["```dax", e["query"], "```", f"Result: {e['result']}", ""]
        if not self.findings:
            lines.append("No finding: none of the checks found anything to report for this model.")
        return "\n".join(lines) + "\n"


# ---- Command line --------------------------------------------------------------------------------------

class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        # Invalid arguments exit 1, like every other failure of this helper.
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="find_common_issues.py", description=__doc__, epilog=EXAMPLES,
                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model-url", help="Semantic model link containing /groups/{workspaceId}/datasets/{semanticModelId}.")
    parser.add_argument("--workspace-id", help="Workspace GUID (with --semantic-model-id, instead of --model-url).")
    parser.add_argument("--semantic-model-id", help="Semantic model GUID.")
    parser.add_argument("--api-host", default="api.powerbi.com",
                        help="Public-cloud Power BI REST API host (*.powerbi.com). Defaults to api.powerbi.com.")
    parser.add_argument("--output-path", help="Folder for findings.json and review.md.")
    parser.add_argument("--max-queries", type=int, default=60,
                        help="Most check queries to run (0-1000, default 60); metadata queries don't count.")
    parser.add_argument("--time-budget-seconds", type=int, default=120,
                        help="Most seconds of check-query time (1-3600, default 120); no check query starts after it.")
    parser.add_argument("--query-timeout-seconds", type=int, default=30,
                        help="Client-side timeout of one check query (1-600, default 30; metadata queries get 120 s). "
                             "A query the client stops waiting for can keep running on the service.")
    parser.add_argument("--include-direct-query", action="store_true",
                        help="Also scan DirectQuery and Dual tables; their queries run on the source.")
    return parser


def resolve_target(args: argparse.Namespace) -> tuple:
    workspace_id, model_id = args.workspace_id or "", args.semantic_model_id or ""
    if args.model_url and args.model_url.strip():
        match = re.search(rf"/groups/({fabric_rest.GUID})/(?:datasets|semanticmodels|modeling)/({fabric_rest.GUID})",
                          args.model_url, re.I)
        if not match:
            raise CheckError("--model-url must contain /groups/{workspaceId}/datasets/{semanticModelId}.")
        workspace_id, model_id = match.group(1), match.group(2)
    if not fabric_rest.GUID_RE.match(workspace_id) or not fabric_rest.GUID_RE.match(model_id):
        raise CheckError("Provide --model-url, or --workspace-id and --semantic-model-id as GUIDs.")
    return workspace_id, model_id


def resolve_base_url(api_host: str) -> str:
    host = re.sub(r"/.*$", "", re.sub(r"^https?://", "", (api_host or "").strip().lower()), flags=re.S)
    if not re.match(r"^[a-z0-9-]+\.powerbi\.com$", host):
        raise CheckError("--api-host must be a public-cloud Power BI REST API host ending in .powerbi.com, such as api.powerbi.com: the token is for the public Power BI API.")
    return f"https://{host}"


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    for flag, value, low, high in (("--max-queries", args.max_queries, 0, 1000),
                                   ("--time-budget-seconds", args.time_budget_seconds, 1, 3600),
                                   ("--query-timeout-seconds", args.query_timeout_seconds, 1, 600)):
        if not low <= value <= high:
            print(f"{flag} must be between {low} and {high}.", file=sys.stderr)
            return 1
    try:
        workspace_id, model_id = resolve_target(args)
        base_url = resolve_base_url(args.api_host)
        try:
            fabric_rest.az_command()
        except fabric_rest.RestError:
            raise CheckError("Azure CLI (az) is required. Install it and sign in with az login.") from None
        issues = CommonIssues(args, workspace_id, model_id, base_url)
        outcome = issues.run()
    except CheckError as error:
        print(str(error), file=sys.stderr)
        return 1

    findings = issues.sorted_findings()
    review = issues.review(findings, outcome["metadata"])
    result = {"workspaceId": workspace_id, "semanticModelId": model_id, "today": outcome["today"],
              "queries": len(issues.log), "cost": outcome["cost"], "gaps": issues.gaps, "findings": findings}
    if args.output_path:
        folder = os.path.abspath(args.output_path)
        os.makedirs(folder, exist_ok=True)
        findings_file, review_file = os.path.join(folder, "findings.json"), os.path.join(folder, "review.md")
        fabric_rest.write_json(findings_file, result)
        with open(review_file, "w", encoding="utf-8", newline="") as handle:
            handle.write(review)
        # Details go to the folder; stdout gets counts and paths.
        print(compact({"findings": len(findings), "gaps": len(issues.gaps), "queries": len(issues.log),
                       "review": review_file, "findings_file": findings_file}))
    else:
        print(review)
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
