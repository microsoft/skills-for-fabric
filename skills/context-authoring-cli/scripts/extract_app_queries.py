"""Summarizes the semantic-model usage and business cues declared by a Fabric app.

Reads a project folder or downloaded bundle files as plain text. It never
executes app code and makes no network calls. Prints one JSON document:

- models: objects that hold both workspaceId and itemId (any key order),
  semanticModels entries in fabric.yaml profiles, or fabric-semanticmodel
  connectors (YAML `connectors[].config`), with the keys each object
  holds, and `uses`: how often the code names the alias in quotes or as
  `connectors.<alias>`. An app's own configuration has the same shape, so
  verify every item.
- queries: DAX literals (DEFINE or EVALUATE, in any case, after optional
  comments) with placeholders, the variable they are assigned to, the
  connection when it can be inferred, and the text that follows them. A query
  longer than --max-query-chars is cut, with a warning that names it.
- filter_fragments, replacements: client-side DAX predicates and the code that
  fills placeholders.
- constants: the value of each `${name}` placeholder that the file assigns
  exactly once to a string, template, or array literal, such as a shared
  business filter or date bound, and of the constants those values use.
- initial_state: the starting value of each React `useState` near the app's
  queries, resolved through a constant or an object field when the file
  assigns it once; objects that set two or more of the keys the query
  builders read (default filters); and lists or DAX references a builder
  falls back to when nothing is selected.
- targets: numeric targets, goals, baselines, thresholds, budgets, and quotas
  the code defines near the app's queries, each with the nearest preceding
  name or label.
- cards: each query whose result a card shows (one row, period rows that
  carry window-level values, or groups over a window of periods): its values
  with their expressions and weights, its window, and each placeholder's
  selection, the value the app opens with (default filter objects and
  switches on them), the builder's fallback, and, for a value built by a
  helper call, that helper's source (`builder`); targets set in the same
  object; and `default_query`, the query with those values filled in, with
  `unresolved` placeholders left for parameters. A selection computed before
  it reaches the query carries `transform`, and disagreeing defaults carry
  `opens_with_candidates`; neither is filled in. A query repeated at several
  locations gets one card per location.
- columns: each result column's display labels and formats; one column shown
  under several labels is vocabulary to map.
- ui_text: user-facing text (titles, subtitles, descriptions, metric details,
  hints, notes, labels, JSX text) as business-context cues. In large bundle
  files only text near the app's queries and model bindings is kept, which
  leaves out library strings. Capped.
- url_hosts: https hosts named in the code, most frequent first. An app that
  reads an external API instead of a semantic model shows up here.
- warnings and truncated: files or patterns that were skipped or cut short.

Files named directly and files found in folders follow the same rules: only
code, query, and config text files are read, and environment, settings, lock,
source-map, and test files are skipped. A directly named file that breaks these
rules, or that sits under node_modules, .git, .agents, .github, .vscode, or
.playwright, is skipped with a warning. Folders also skip test and coverage
directories.

Every field is best-effort and may be empty; minified or unusual code can hide
evidence, so confirm findings in the files. Likely keys, tokens, signed-URL
values, and connection-string keys are redacted, but personal data and secrets
must still be kept out of any context authored from the output. Standard
library only; Python 3.9 or later.

Example:
  python3 extract_app_queries.py ./my-app
"""

from __future__ import annotations

import argparse
import bisect
import json
import os
import re
import stat
import sys
from typing import Any, Dict, Iterable, List, Optional, Tuple

MAX_FILES = 500
MAX_FILE_BYTES = 8000000
MAX_TOTAL_BYTES = 40000000
MAX_QUERIES = 200
MAX_CONSTANTS = 100
MAX_CONSTANT_CHARS = 1500
MAX_INITIAL_STATE = 60
MAX_UI_TEXT = 150
MAX_UI_CHARS = 6000
# A card's default_query is used as written, so it is kept whole up to this size.
MAX_CARD_QUERY_CHARS = 20000
# Bundle files mix app code with library code; app text sits near the app's queries and bindings.
UI_BUNDLE_BYTES = 200000
UI_WINDOW = 20000
MAX_TARGETS = 80
MAX_CARDS = 60
SKIP_DIRS = {"node_modules", ".git", ".agents", ".github", ".vscode", ".playwright",
             "coverage", "test", "tests", "__tests__", "e2e"}
# A directly named file is also skipped when it sits under one of these folders.
DEPENDENCY_DIRS = {"node_modules", ".git", ".agents", ".github", ".vscode", ".playwright"}
TEXT_SUFFIXES = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".dax", ".json", ".yaml", ".yml"}
CODE_SUFFIXES = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"}
JS_WORDS = {"null", "true", "false", "undefined", "void", "typeof", "new", "this", "return", "in", "of", "instanceof"}
SEP = "\x1f"

C = re.compile
ID = r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}|me"
Q = "[\"'`]"
# Whitespace and comments that may precede a DAX query in a template literal or a quoted string.
TEMPLATE_LEAD = r"(?:\s|//[^\n]*\n|--[^\n]*\n|/\*(?:(?!\*/)[\s\S]){0,400}\*/)*"
QUOTED_LEAD = r"(?:\s|\\[nrt]|/\*(?:(?!\*/)[^\n]){0,400}\*/)*"
# Atomic groups (?>NAME) from the original are written NAME(?![\w$]), which matches the same text.
IDENT = r"[A-Za-z_$][\w$]*"
SKIP_NAMES_RX = C(r"(?i)\.(spec|test)\.|\.map$|^\.env|^(package-lock\.json|yarn\.lock|pnpm-lock\.yaml)$|^(local\.settings|.*\.config)\.json$")
ITEM_ID_RX = C(Q + "?itemId" + Q + r"?\s*:\s*" + Q + "(" + ID + ")" + Q)
WORKSPACE_ID_RX = C(Q + "?workspaceId" + Q + r"?\s*:\s*" + Q + "(" + ID + ")" + Q)
ALIAS_KEY_RX = C("(?:" + Q + "([^\"'`\\n]{1,80})" + Q + r"|([\w$-]+))\s*:\s*$")
ALIAS_FIELD_RX = C(r"(?<![\w$])" + Q + "?(?:alias|connection|name)" + Q + r"?\s*:\s*" + Q + r"([\w .-]{1,80})" + Q)
OBJECT_KEY_RX = C(r"(?:^|[{,])\s*" + Q + r"?([A-Za-z_$][\w$]*)" + Q + r"?\s*:")
TEMPLATE_DAX_RX = C(r"`(?:\$\{[^{}`\n]{1,40}\})?" + TEMPLATE_LEAD + r"(?i:DEFINE|EVALUATE)\b")
QUOTED_DAX_RX = C(r"([\"'])(" + QUOTED_LEAD + r"(?i:DEFINE|EVALUATE)\b(?:\\.|(?!\1)[^\\\n])*)\1")
DAX_BODY_RX = C("^" + TEMPLATE_LEAD + r"(?i:DEFINE|EVALUATE)\b[\s\S]*?[('\[]")
PLACEHOLDER_RX = C(r"\{\{\s*[\w.]+\s*\}\}|__[A-Z][A-Z0-9_]*__|\$\{[^{}\n]{1,60}\}|\$\{")
NAMED_PLACEHOLDER_RX = C(r"\{\{\s*[\w.]+\s*\}\}|__[A-Z][A-Z0-9_]*__")
REPLACE_CALL_RX = C(r"\.replace(?:All)?\(\s*(/(?:\\.|[^/\\\n])+/[a-z]*|\"[^\"\n]*\"|'[^'\n]*'|`[^`$\n]*`)\s*,"
                    r"\s*((?:[^;\n()]|\((?:[^()\n]|\([^()\n]*\))*\)){1,120}?)\)")
CONSTANT_REF_RX = C(r"\$\{([A-Za-z_$][\w$]*)\}")
# Names inside a ${...} placeholder (not members, calls, or quoted text) and an enclosing function's defaults.
PLACEHOLDER_ID_RX = C(r"(?<![\w$.'\"`])([A-Za-z_$][\w$]+)(?![\w$])(?!\s*\()")
FUNCTION_DEFAULTS_RX = C(r"\(([^()]{0,160})\)\s*(?:=>\s*|\{\s*return\s*)$")
DEFAULT_PARAM_RX = C(r"[\w$]+\s*=\s*([A-Za-z_$][\w$]*)\s*(?:,|$)")
FUNCTION_PARAM_RX = C(r"([\w$]+)\s*=\s*([A-Za-z_$][\w$]*)")
# A name assigned a string or template that holds a DAX column reference: a shared filter or measure fragment.
DAX_CONSTANT_RX = C(r"(?<![\w$.])([A-Za-z_$][\w$]*)\s*=\s*(?=`[^`]{0,400}?(?:'[^'\n]{1,80}'|\$\{[\w$]+\})\["
                    r"|\"[^\"\n]{0,400}?'[^'\n]{1,80}'\[)")
USE_STATE_RX = C(r"\buseState(?:\)\s*)?\(\s*")
# Keys the query builders read from a filters object (e?.grain, t.week), and objects that set two or more of them.
SELECTOR_KEY_RX = C(r"[\w$\]]\??\.(" + IDENT + r")(?![\w$])(?!\s*\()")
# A builder's fallback when nothing is selected: x ?? NAME, x || NAME, cond ? x : [...NAME].
FALLBACK_RX = C(r"(?:\?\?|\|\||\?\s*[\w$.]+\s*:)\s*(?:\[\s*\.\.\.\s*)?(" + IDENT + r")(?![\w$])(?!\s*[.(\[])")
DAX_REF_TEXT_RX = C(r"[\w'\}]\[[^\]\n]{1,80}\]")
STATE_REF_RX = C(r"([A-Za-z_$][\w$]*)(?:\.([A-Za-z_$][\w$]*))?\s*\)")
STATE_NUMBER_RX = C(r"(-?\d+(?:\.\d+)?(?:e\d+)?)\s*\)")
# STATE_NUMBER_RX matched against text + ')', without copying the text.
CONSTANT_NUMBER_RX = C(r"(-?\d+(?:\.\d+)?(?:e\d+)?)\s*(?:\)|\Z)")
TRIVIAL_STATE_RX = C(r"^(?:\"\"|''|``|\[\s*\]|\{\s*\}|-?[01])$")
# A literal whose values are code, not constants: spreads, calls, or identifiers once strings are removed.
STRING_LITERAL_RX = C(r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`")
CODE_IN_LITERAL_RX = C(r"\.\.\.|\(|[:\[,]\s*(?!true\b|false\b|null\b)" + IDENT + r"(?![\w$])(?!\s*:)")
TARGET_FIELD_RX = C(r"(?i)(?<![\w$])[\"']?((?![\w$]*(?:width|height|scroll|offset|size|delay|timeout))"
                    r"[\w$]*(?:target|goal|baseline|threshold|budget|quota|sla|slo)[\w$]*)[\"']?\s*:\s*"
                    r"(-?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)(?![\w.$])")
TARGET_CONTEXT_RX = C(r"(?i)(?<![\w$])[\"']?[\w$]*(?:keyResult|kpi|metric|measure|title|label|name|okrId)[\"']?\s*:\s*"
                      r"[\"'`]([^\"'`\n]{2,80})[\"'`]")
FRAGMENT_START_RX = C(r"`\s*(?:&&|\|\||\bAND\b|\bOR\b|,)?\s*(?:TREATAS|KEEPFILTERS|FILTER|SEARCH|NOT|TRIM|CALCULATE"
                      r"|'[^'`\n]{1,80}'\[|[A-Za-z_][\w ]{0,60}\[)")
COLUMN_REF_RX = C(r"'[^'\n]{1,80}'\[[^\]\n]{1,80}\]|\b[A-Za-z_]\w*\[[^\]\n]{1,80}\]")
QUOTED_COLUMN_RX = C(r"'[^'\n]{1,80}'\[[^\]\n]{1,80}\]")
INTERPOLATION_RX = C(r"\$\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}")
# Card queries: result keywords, selections a builder reads, its fallbacks and quoting, windows, and weights.
DAX_KEYWORD_RX = C(r"(?i)(?:(RETURN|EVALUATE)\b|ORDER\s+BY\b)")
SELECTOR_ACCESS_RX = C(r"(?<![\w$])[A-Za-z_$][\w$]*\??\.(" + IDENT + r")(?![\w$])(?!\s*\()")
TRANSFORM_AFTER_RX = C(r"^\s*(?:[-*/%]|\+(?!\s*[`\"'])|[!=]==?|[<>]|\.(?!(?:map|join|toString|trim)\b)[A-Za-z_$])")
INLINE_FALLBACK_RX = C(r"(?:\?\?|\|\|)\s*(`[^`$\\\n]*`|\"[^\"\\\n]*\"|'[^'\\\n]*'|-?\d+(?:\.\d+)?)"
                       r"|\.length\s*(?:(?:>|!==?)\s*0\s*)?\?[^?:]{0,300}:\s*(`[^`$\\\n]*`|\"[^\"\\\n]*\"|'[^'\\\n]*')")
LIST_FALLBACK_RX = C(r"(?:\?\?|\|\||:)\s*\[\s*\.\.\.\s*([A-Za-z_$][\w$]*)\s*\]|(?:\?\?|\|\|)\s*([A-Za-z_$][\w$]*)(?![\w$.(\[])")
CALLED_FUNCTION_RX = C(r"(?<![\w$.])([A-Za-z_$][\w$]*)\s*\(")
QUOTING_RX = C(r"`\"\$\{|'\"'\s*\+|\"\\\"\"\s*\+")
CHAIN_NEXT_RX = C(r"\s*\.\s*replace(?:All)?\s*\(")
SWITCH_RX = C(r"\bswitch\s*\(\s*[\w$]+\??\.([A-Za-z_$][\w$]*)\s*\)\s*\{")
LITERAL = r"(`[^`$\\\n]*`|\"[^\"\\\n]*\"|'[^'\\\n]*'|-?\d+(?:\.\d+)?)"
CASE_RX = C(r"\b(?:case\s+" + LITERAL + r"|default)\s*:")
GUARD_RX = C(r"\bif\s*\(\s*[\w$]+\??\.([A-Za-z_$][\w$]*)\s*(===?|!==?)\s*" + LITERAL + r"\s*\)\s*$")
RETURN_LITERAL_RX = C(r"\s*(?:\{\s*)?return\s*" + LITERAL)
FIELD_NUMBER_RX = C(r"(-?\d+(?:\.\d+)?(?:e[+-]?\d+)?)(?![\w.$])")
CARD_CALL_RX = C(r"(?i)^\s*(ROW|SUMMARIZECOLUMNS|ADDCOLUMNS|CALCULATETABLE|SELECTCOLUMNS|GROUPBY|SUMMARIZE)\s*\(")
GROUP_CALL_RX = C(r"(?i)^\s*(GROUPBY|SUMMARIZE|SUMMARIZECOLUMNS)\s*\(")
GROUP_COLUMN_RX = C(r"^\s*(?:'[^'\n]+'|[A-Za-z_]\w*)?\[[^\]\n]+\]\s*$")
TOPN_RX = C(r"(?i)\bTOPN\s*\(")
PERIOD_LIKE_RX = C(r"(?i)period|date|week|month|day|year|quarter")
OPEN_PERIOD_RX = C(r"(?i)<\s*\w*(?:open|current)\w*\b")
TODAY_RX = C(r"(?i)\b(?:TODAY|UTCNOW|NOW)\s*\(")
VAR_DEF_RX = C(r"(?i)\bVAR\s+([A-Za-z_]\w*)\s*=")
WEIGHT_RX = C(r"(?i)\bSUMX\s*\(\s*[^,()]+,\s*([^()]*?)\s*\*\s*([^()]*?)\s*\)")
COLUMN_ARG_RX = C(r"^\s*(?:'[^'\n]+'|[A-Za-z_]\w*)\[[^\]\n]+\]\s*$")
DAX_NAME_RX = C(r"(?<![\w.'\"\[])([A-Za-z_]\w*)(?!\s*\()")
JS_NOISE_RX = C(r"=>|\bfunction\b|\breturn\b|\bconst\b|\blet\b|\bvar\b|\{name:|;")
DAX_START_RX = C("^" + TEMPLATE_LEAD + r"(?i:DEFINE|EVALUATE)\b")
COLUMN_OBJECT_RX = C(Q + "([^\"'`\\n]{0,80}\\[[^\\]\\n]{1,100}\\])" + Q + r"\s*:\s*\{([^{}]{0,600})\}")
COLUMN_FIELD_RX = {f: C(r"(?<![\w$])" + Q + "?" + f + Q + r"?\s*:\s*" + Q + "([^\"'`\\n]{0,120})" + Q)
                   for f in ("displayName", "format")}
LABEL_RX = C(r"([\w$]+)\s*[:=]\s*$")
CONNECTION_BEFORE_RX = C(r"connection\s*:\s*" + Q + r"([\w-]+)" + Q + r"\s*,\s*query\s*:\s*$")
# Connector-based apps: client.connectors.<name>.executeQuery({ query: `...` }).
CONNECTOR_CALL_RX = C(r"connectors\s*(?:\.\s*([\w$]+)|\[\s*" + Q + r"([\w$-]+)" + Q + r"\s*\])\s*\.\s*executeQuery\s*\(\s*\{\s*query\s*:\s*$")
ALIAS_CONSTANT_RX = C(r"[\w$]+\s*=\s*" + Q + r"([\w-]+)" + Q)
SECRET_RULES = [
    (C(r"pk-[A-Za-z0-9_-]{10,}|\bsk-[A-Za-z0-9_-]{12,}|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{5,}"), "[redacted]"),
    (C(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{12,}"), "Bearer [redacted]"),
    (C(r"(?i)([?&](?:sig|signature|token|code|key|secret|password)=)[^&\s\"'`]+"), r"\g<1>[redacted]"),
    (C(r"(?i)((?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|account[_-]?key|client[_-]?secret"
       r"|connection[_-]?string|authorization|publishable[_-]?key)" + Q + r"?\s*[:=]\s*)(" + Q + ")[^\"'`\\n]{4,}?\\2"),
     r"\g<1>\g<2>[redacted]\g<2>"),
    # Unquoted forms: environment-style KEY=value assignments and keys inside connection strings.
    (C(r"(?<![\w.$-])((?:export\s+)?[A-Z0-9_]*(?:PASSWORD|PASSWD|PWD|SECRET|TOKEN|API_?KEY|ACCESS_?KEY|ACCOUNT_?KEY"
       r"|CLIENT_?SECRET|CONNECTION_?STRING|PUBLISHABLE_?KEY)[A-Z0-9_]*\s*=\s*)(?![\s\"'`])[^\s\"'`;,)]{4,}"),
     r"\g<1>[redacted]"),
    (C(r"(?i)\b((?:AccountKey|SharedAccessKey|Password|Pwd)=)(?![\s\"'`;])[^;\"'`\s]+"), r"\g<1>[redacted]"),
]
UI_KEY_RX = C(r"(?i)(?<![\w$])" + Q + r"?([\w$.-]*?(?:subtitle|title|heading|header|caption|description|tooltip|helptext"
              r"|helpertext|hint|note|summary|units?|details?|footnote|subtext|label|placeholder|emptytext|emptymessage"
              r"|nodatatext|nodatamessage))" + Q + r"?\s*[:=]\s*(" + Q + r")((?:(?!\2)[^\\\n]|\\.){2,160})\2")
UI_CHILDREN_RX = C(r"\bchildren\s*:\s*(" + Q + r")((?:(?!\1)[^\\\n]|\\.){2,160})\1")
JSX_TEXT_RX = C(r">\s*([^<>{}\n]*[A-Za-z][^<>{}\n]*?)\s*<")
UI_REJECT_RX = C(r"(?i)=>|\bfunction\b|[{};]|&&|\|\||==|\$\{|^\s*(?:https?:|www\.|/|\.|#)|\.(?:js|css|png|svg|json|html)\b"
                 r"|^\d+(?:\.\d+)?(?:px|em|rem|%|vh|vw)$|rgba?\(|sans-serif|monospace|-apple-system")
UI_CHROME_RX = C(r"(?i)^(?:loading|searching|connecting|retry|try again|select all|clear|close|dismiss|copy|cancel|ok"
                 r"|search|send|stop|sign (?:in|out)|something went wrong|unable to load|no data"
                 r"|(?:first|last|next|previous|current) page|(?:top|left|right|bottom) legend$"
                 r"|can't open this app|opening apps connected to semantic models)\b")
UI_STRONG_KEY_RX = C(r"(?i)(?:title|heading|header|caption|description|tooltip|help|hint|note|summary|units?|details?"
                     r"|footnote|subtext)$")
# Names that survive minification and mark the app's own components (query hooks and their metadata).
APP_MARKER_RX = C(r"\b(?:columnMetadata|semanticModels?|useSemanticModelQuery|executeQuery)\b")
URL_HOST_RX = C(r"(?<![\w/])https://([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})(?![A-Za-z0-9.-])")
UNESCAPE_RX = C(r"\\([\"'`\\])")
WHITESPACE_RX = C(r"\s+")
QUOTED_TABLE_RX = C(r"'([^'\n]{1,80})'\[")
BARE_TABLE_RX = C(r"(?<!['\w])([A-Za-z_]\w*)\[")
YAML_LINE_RX = C(r"^(\s*)([\w-]+)\s*:\s*[\"']?([^\"'#\n]*)[\"']?\s*(?:#.*)?$")
TEMPLATE_STOPS_RX = C(r"[\\`$]")
EXPRESSION_STOPS_RX = C(r"[`{}]")


class IDict(dict):
    """A dict with case-insensitive string keys that keeps the first spelling, like a PowerShell hashtable."""

    def __init__(self) -> None:
        super().__init__()
        self._keys: Dict[str, str] = {}

    def __setitem__(self, key: str, value: Any) -> None:
        super().__setitem__(self._keys.setdefault(key.lower(), key), value)

    def __getitem__(self, key: str) -> Any:
        return super().__getitem__(self._keys[key.lower()])

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and key.lower() in self._keys

    def get(self, key: str, default: Any = None) -> Any:
        return self[key] if key in self else default


def ieq(a: Optional[str], b: Optional[str]) -> bool:
    return a is not None and b is not None and a.lower() == b.lower()


def extension(name: str) -> str:
    """The extension as .NET Path.GetExtension reports it ('.env' for '.env', '' for 'a.')."""
    dot = name.rfind(".")
    return "" if dot < 0 or dot == len(name) - 1 else name[dot:]


def scrubbed(text: str) -> str:
    for rx, replacement in SECRET_RULES:
        text = rx.sub(replacement, text)
    return text


def unescaped(text: str) -> str:
    t = (text.replace("\\r\\n", "\n").replace("\\r\n", "\n").replace("\\n", "\n").replace("\\r", "\n")
         .replace("\\t", "    "))
    t = UNESCAPE_RX.sub(r"\1", t)
    return t.replace("\r\n", "\n").replace("\r", "\n")


def collapse(text: str) -> str:
    return WHITESPACE_RX.sub(" ", text)


def ui_value(value: str, key: str) -> Optional[str]:
    """User-facing text worth keeping, or None for code, styling, URLs, and generic UI chrome."""
    if re.match(r"(?i)aria", key):
        return None
    v = unescaped(value).strip()
    if len(v) < 2 or not re.search(r"[A-Za-z]", v) or UI_REJECT_RX.search(v) or UI_CHROME_RX.search(v):
        return None
    if re.search(r"^[A-Z0-9_]{7,}$", v):
        return None
    # One-word values count only as labels or titles; elsewhere they are mostly buttons and states.
    if not re.search(r"\s", v):
        if not re.match(r"[A-Z]", v) or not re.search(r"(?i)(?:label|title|heading|header|caption|units?)$", key):
            return None
    return v


def template_end(s: str, i: int) -> int:
    """Index just past the template literal whose opening backtick is at i."""
    n = len(s)
    i += 1
    while i < n:
        m = TEMPLATE_STOPS_RX.search(s, i)
        if not m:
            return n
        j = m.start()
        c = s[j]
        if c == "\\":
            i = j + 2
            continue
        if c == "`":
            return j + 1
        if j + 1 < n and s[j + 1] == "{":
            i = j + 2
            depth = 1
            while i < n and depth > 0:
                k = EXPRESSION_STOPS_RX.search(s, i)
                if not k:
                    return n
                ch = s[k.start()]
                if ch == "`":
                    i = template_end(s, k.start())
                    continue
                depth += 1 if ch == "{" else -1
                i = k.start() + 1
        else:
            i = j + 1
    return n


def literal_end(s: str, i: int) -> int:
    """Index just past the string, template, array, or object literal that starts at i, or -1."""
    c = s[i]
    if c == "`":
        return template_end(s, i)
    if c in "\"'":
        j = i + 1
        while j < len(s):
            ch = s[j]
            if ch == "\\":
                j += 2
                continue
            if ch == c:
                return j + 1
            if ch == "\n":
                return -1
            j += 1
        return -1
    if c not in "[{":
        return -1
    depth = 0
    j = i
    while j < len(s) and j - i < 8000:
        ch = s[j]
        if ch in "`\"'":
            j = literal_end(s, j)
            if j < 0:
                return -1
            continue
        if ch in "[{(":
            depth += 1
        elif ch in "]})":
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return -1


def get_slice(s: str, start: int, end: int) -> str:
    start = max(0, min(start, len(s)))
    end = max(start, min(end, len(s)))
    return s[start:end]


def masked_dax(dax: str) -> str:
    """Same-length copy with ${...} placeholders blanked, so their quotes and parentheses don't count."""
    return INTERPOLATION_RX.sub(lambda m: "x" * len(m.group(0)), dax)


def dax_skip(dax: str, i: int) -> int:
    """Last index of the string, quoted name, [reference], or comment that starts at i; -1 when none does."""
    c = dax[i]
    nxt = dax[i + 1] if i + 1 < len(dax) else "\0"
    last = len(dax) - 1
    if c in "\"'":
        j = dax.find(c, i + 1)
        return last if j < 0 else j
    if c == "[":
        j = dax.find("]", i + 1)
        return last if j < 0 else j
    if (c == "-" and nxt == "-") or (c == "/" and nxt == "/"):
        j = dax.find("\n", i)
        return last if j < 0 else j
    if c == "/" and nxt == "*":
        j = dax.find("*/", i + 2)
        return last if j < 0 else j + 1
    return -1


def dax_args(dax: str, open_at: int) -> List[Tuple[int, int]]:
    """(start, end) of each top-level argument of the DAX call whose '(' is at open_at."""
    parts: List[Tuple[int, int]] = []
    depth = 0
    begin = open_at + 1
    i = open_at
    while i < len(dax):
        skip = dax_skip(dax, i)
        if skip >= 0:
            i = skip + 1
            continue
        c = dax[i]
        if c in "({":
            depth += 1
        elif c in ")}":
            depth -= 1
            if depth == 0:
                parts.append((begin, i))
                return parts
        elif c == "," and depth == 1:
            parts.append((begin, i))
            begin = i + 1
        i += 1
    return parts


def dax_result(dax: str) -> Tuple[int, int]:
    """(start, end) of the result expression: after the last top-level RETURN or EVALUATE, before ORDER BY."""
    depth = 0
    start = -1
    end = len(dax)
    i = 0
    while i < len(dax):
        skip = dax_skip(dax, i)
        if skip >= 0:
            i = skip + 1
            continue
        c = dax[i]
        if c in "({":
            depth += 1
        elif c in ")}":
            depth -= 1
        elif depth == 0 and c.isalpha() and (i == 0 or not (dax[i - 1].isalnum() or dax[i - 1] == "_")):
            m = DAX_KEYWORD_RX.match(dax, i)
            if m:
                if m.group(1):
                    start = i + len(m.group(0))
                    end = len(dax)
                elif start >= 0 and end == len(dax):
                    end = i
                i += len(m.group(0)) - 1
        i += 1
    return start, end


def js_end(s: str, i: int, stops: str) -> int:
    """Index of the first top-level character in stops at or after i, skipping literals and brackets."""
    depth = 0
    limit = min(len(s), i + 4000)
    while i < limit:
        c = s[i]
        if depth == 0 and c in stops:
            return i
        if c in "`\"'":
            j = literal_end(s, i)
            if j < 0:
                return -1
            i = j
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                return i
            depth -= 1
        i += 1
    return -1


def literal_value(literal: str) -> str:
    """A string, template, or number literal's value without its quotes."""
    if len(literal) >= 2 and literal[0] in "`\"'":
        return literal[1:-1]
    return literal


def format_number(value: float) -> Any:
    return int(value) if value.is_integer() and abs(value) < 1e15 else value


def transform_before(text: str) -> bool:
    """Whether text ends with an operator that changes the selection after it (`+` next to a string only quotes it)."""
    t = re.sub(r"\s+$", "", text)
    if not t:
        return False
    c = t[-1]
    prev = t[-2] if len(t) >= 2 else ""
    if c in "-*/%":
        return True
    if c == "+":
        rest = t[:-1].rstrip(" \t")
        return not (rest and rest[-1] in "`\"'")
    if c == "=" and prev in ("!", "="):
        return True
    if c in "<>":
        return prev != "="
    if c == "=" and prev in ("<", ">"):
        return (t[-3] if len(t) >= 3 else "") != "="
    return False


def read_text(path: str) -> str:
    """Decode a file the way .NET ReadAllText does: honour a byte-order mark, else UTF-8 with replacement."""
    with open(path, "rb") as handle:
        data = handle.read()
    for bom, codec in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe\x00\x00", "utf-32-le"), (b"\x00\x00\xfe\xff", "utf-32-be"),
                       (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if data.startswith(bom):
            return data[len(bom):].decode(codec, errors="replace")
    return data.decode("utf-8", errors="replace")


def skip_reason(name: str) -> Optional[str]:
    # The same file rules apply to files found in folders and files named directly.
    if SKIP_NAMES_RX.search(name):
        return "environment, settings, lock, source-map, and test files are never read"
    if extension(name).lower() not in TEXT_SUFFIXES:
        return "not a code, query, or config text file"
    return None


def get_js_models(s: str, source: str) -> List[Dict[str, Any]]:
    """Flat object literals holding both itemId and workspaceId, in any order and with any other keys.
    The key before the object (or an alias/name field) labels the connection. Callers must verify each
    item, because an app's own configuration object has the same shape."""
    found = []
    for m in ITEM_ID_RX.finditer(s):
        at = m.start()
        open_at = s.rfind("{", 0, at + 1)
        close = s.find("}", at)
        if open_at < 0 or close < 0 or at - open_at > 600 or close - at > 600:
            continue
        body = s[open_at + 1:close]
        if "{" in body:
            continue
        workspace = WORKSPACE_ID_RX.search(body)
        if not workspace:
            continue
        prefix_start = max(0, open_at - 120)
        key = ALIAS_KEY_RX.search(s, prefix_start, open_at)
        field = ALIAS_FIELD_RX.search(body)
        if key:
            alias = (key.group(1) or "") + (key.group(2) or "")
        else:
            alias = field.group(1) if field else None
        keys: List[str] = []
        for k in OBJECT_KEY_RX.finditer(body):
            if len(keys) < 12 and k.group(1) not in keys:
                keys.append(k.group(1))
        found.append({"alias": alias, "profile": None, "workspaceId": workspace.group(1), "itemId": m.group(1),
                      "keys": keys, "sources": [source]})
    return found


def get_yaml_models(text: str, source: str) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    stack: List[Tuple[int, str]] = []
    models = IDict()
    active = None
    for line in re.split(r"\r\n|\n|\r", text):
        m = YAML_LINE_RX.match(line)
        if not m:
            continue
        indent = len(m.group(1))
        key = m.group(2)
        value = m.group(3).strip()
        stack = [frame for frame in stack if frame[0] < indent]
        keys = [frame[1] for frame in stack]
        if key == "activeProfile":
            active = value
        models_at = keys.index("semanticModels") if "semanticModels" in keys else -1
        if key in ("workspaceId", "itemId") and len(stack) >= 2 and models_at >= 0:
            profile = keys[models_at - 1] if models_at > 0 else None
            alias = keys[-1]
            model_key = (profile or "") + SEP + alias
            if model_key not in models:
                models[model_key] = {"alias": alias, "profile": profile}
            models[model_key][key] = value
        elif not value:
            stack.append((indent, key))
    result = []
    for model in models.values():
        model["sources"] = [source]
        result.append(model)
    return result, active


def get_yaml_connectors(text: str, source: str) -> List[Dict[str, Any]]:
    """fabric-semanticmodel entries of a top-level `connectors:` list, whose config holds workspaceId and itemId."""
    items: List[Dict[str, Any]] = []
    in_connectors = False
    item_indent = -1
    config_indent = -1
    for line in re.split(r"\r\n|\n|\r", text):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent == 0:
            in_connectors = line.split("#")[0].strip() == "connectors:"
            continue
        if not in_connectors:
            continue
        stripped = line.lstrip()
        if stripped.startswith("- ") and (item_indent < 0 or indent <= item_indent):
            item_indent = indent
            config_indent = -1
            items.append({})
            stripped = stripped[2:]
            indent += 2
        if not items:
            continue
        m = YAML_LINE_RX.match(" " * indent + stripped)
        if not m:
            continue
        key, value = m.group(2), m.group(3).strip()
        if config_indent >= 0 and indent <= config_indent:
            config_indent = -1
        if key == "config" and not value:
            config_indent = indent
        elif config_indent >= 0 and key in ("workspaceId", "itemId"):
            items[-1][key] = value
        elif config_indent < 0 and indent == item_indent + 2 and key in ("name", "type"):
            items[-1][key] = value
    return [{"alias": item.get("name") or None, "profile": None, "workspaceId": item.get("workspaceId"),
             "itemId": item.get("itemId"), "connector_type": item["type"], "sources": [source]}
            for item in items
            if "semanticmodel" in (item.get("type") or "").lower() and item.get("itemId")]


def _is_reparse_point(entry: os.DirEntry) -> bool:
    if entry.is_symlink():
        return True
    attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


class Extractor:
    def __init__(self, max_query_chars: int = 20000) -> None:
        self.max_query_chars = max_query_chars
        self.out: Dict[str, Any] = {
            "files_scanned": 0, "bytes_scanned": 0, "truncated": False, "active_profile": None,
            "models": [], "queries": [], "filter_fragments": [], "replacements": [], "constants": [],
            "initial_state": [], "targets": [], "cards": [], "columns": [], "ui_text": None, "url_hosts": None,
            "warnings": [],
        }
        self.host_counts: Dict[str, int] = {}
        self.seen_queries: Dict[str, Dict[str, Any]] = {}
        self.seen_models: set = set()
        self.columns_by_key = IDict()
        self.seen_replacements: set = set()
        self.seen_fragments: set = set()
        self.seen_constants: set = set()
        self.cache: Dict[Any, Any] = {}
        self.seen_states: set = set()
        self.seen_targets: set = set()
        self.code_files: List[str] = []
        self.seen_ui: set = set()
        self.ui_candidates: List[Dict[str, Any]] = []
        self.card_entries: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
        self.repeats: List[Dict[str, Any]] = []

    def warn(self, message: str) -> None:
        if len(self.out["warnings"]) < 50:
            self.out["warnings"].append(message)

    # --- JavaScript literal helpers -------------------------------------------------------------

    def find_constant(self, s: str, name: str) -> Optional[Tuple[int, str]]:
        """The literal a name is assigned to, when the file assigns that name exactly once; else None."""
        key = ("const", name)
        if key in self.cache:
            return self.cache[key]
        self.cache[key] = None
        assignments = list(re.finditer(r"(?<![\w$.])" + re.escape(name) + r"\s*=(?![=>])\s*", s))
        if len(assignments) != 1:
            return None
        start = assignments[0].end()
        if start >= len(s):
            return None
        number = CONSTANT_NUMBER_RX.match(s, start)
        if number:
            found = (assignments[0].start(), number.group(1))
        else:
            if s[start] not in "`\"'[{":
                return None
            end = literal_end(s, start)
            if end < 0:
                return None
            found = (assignments[0].start(), s[start:end])
        self.cache[key] = found
        return found

    @staticmethod
    def object_field(obj: str, field: str) -> Optional[str]:
        """The literal assigned to a top-level-looking key of an object literal, or None."""
        m = re.search(r"[{,]\s*[\"']?" + re.escape(field) + r"[\"']?\s*:\s*", obj)
        if not m:
            return None
        start = m.end()
        number = FIELD_NUMBER_RX.match(obj, start)
        if number:
            return number.group(1)
        if start >= len(obj) or obj[start] not in "`\"'[{":
            return None
        end = literal_end(obj, start)
        if end < 0:
            return None
        return obj[start:end]

    def initial_value(self, s: str, i: int) -> Optional[Tuple[str, str]]:
        """(argument, value) for a useState argument that is a literal or resolves to one; else None."""
        if i >= len(s):
            return None
        if s[i] in "`\"'[{":
            end = literal_end(s, i)
            if end < 0:
                return None
            return s[i:end], s[i:end]
        number = STATE_NUMBER_RX.match(s, i)
        if number:
            return number.group(1), number.group(1)
        ref = STATE_REF_RX.match(s, i)
        if not ref:
            return None
        found = self.find_constant(s, ref.group(1))
        if found is None:
            return None
        value: Optional[str] = found[1]
        argument = ref.group(1)
        if ref.group(2) is not None:
            argument += "." + ref.group(2)
            if value[0] != "{":
                return None
            value = self.object_field(value, ref.group(2))
            if value is None:
                return None
        return argument, value

    def function_body(self, s: str, name: str, near: int) -> Optional[str]:
        """Source of the function declared as name, preferring the last declaration before near; None if none."""
        key = ("fn", name)
        if key not in self.cache:
            found = [(m.start(), len(m.group(0)), True)
                     for m in re.finditer(r"(?<![\w$.])function\s+" + re.escape(name) + r"\s*\(", s)]
            if not found:
                found = [(m.start(), len(m.group(0)), False) for m in re.finditer(
                    r"(?<![\w$.])" + re.escape(name) + r"\s*=\s*(?:\([^()]{0,120}\)|[A-Za-z_$][\w$]*)\s*=>\s*", s)]
            self.cache[key] = found
        choice = None
        for f in self.cache[key]:
            if choice is None or f[0] < near:
                choice = f
            if f[0] >= near:
                break
        if choice is None:
            return None
        at = choice[0] + choice[1]
        if choice[2]:
            close = js_end(s, at, ")")
            brace = s.find("{", close) if close >= 0 else -1
            if brace < 0 or brace - close >= 40:
                return None
            end = literal_end(s, brace)
            if end <= 0:
                return None
            return s[brace:brace + min(end - brace, 1500)]
        end = js_end(s, at, ";,")
        if end <= at:
            return None
        return s[at:at + min(end - at, 1500)]

    @staticmethod
    def default_values(default_objects: List[Dict[str, Any]], key: str) -> List[str]:
        """The distinct values default filter objects set for key. Objects that seed a useState or
        useReducer feed the query, so when any of them sets the key, the others are ignored."""
        state: List[str] = []
        every: List[str] = []
        for obj in default_objects:
            field = Extractor.object_field(obj["Text"], key)
            if field is None:
                continue
            value = literal_value(field)
            if obj["State"] and value not in state:
                state.append(value)
            if value not in every:
                every.append(value)
        return state if state else every

    @staticmethod
    def opens_with(default_objects: List[Dict[str, Any]], key: str) -> Optional[str]:
        values = Extractor.default_values(default_objects, key)
        return values[0] if len(values) == 1 else None

    def find_fallback(self, s: str, code: str, ternary: bool) -> Optional[str]:
        """The literal or constant list code falls back to (x ?? `a`, x || 4, [...NAME]), ignoring text inside
        strings; with ternary also `list.length ? ... : ''`, which only the placeholder's own code may use."""
        masked = STRING_LITERAL_RX.sub(lambda m: m.group(0)[0] + "x" * (len(m.group(0)) - 2) + m.group(0)[-1], code)
        for m in INLINE_FALLBACK_RX.finditer(masked):
            if m.group(1) is None and not ternary:
                continue
            g = 1 if m.group(1) is not None else 2
            return literal_value(code[m.start(g):m.end(g)])
        for m in LIST_FALLBACK_RX.finditer(masked):
            name = m.group(1) if m.group(1) is not None else m.group(2)
            found = self.find_constant(s, name)
            if found is not None and found[1].startswith("["):
                return collapse(unescaped(found[1]))
        return None

    def switch_result(self, code: str, default_objects: List[Dict[str, Any]], depth: int) -> Optional[Tuple[str, str]]:
        """(value, key) a switch on a selection returns for the values the app opens with; None when unknown."""
        pos = 0
        while pos < len(code):
            m = SWITCH_RX.search(code, pos)
            if not m:
                return None
            key = m.group(1)
            open_at = m.end() - 1
            close = literal_end(code, open_at)
            if close < 0:
                return None
            block = code[open_at + 1:close - 1]
            # A switch guarded by `if (selection === value)` runs only when the app opens with that value.
            guard = GUARD_RX.search(get_slice(code, m.start() - 200, m.start()))
            if guard:
                holds = ieq(self.opens_with(default_objects, guard.group(1)), literal_value(guard.group(3)))
                if guard.group(2).startswith("!"):
                    holds = not holds
                if not holds:
                    pos = close
                    continue
            selected = self.opens_with(default_objects, key)
            cases = []
            for c in CASE_RX.finditer(block):
                before = block[:c.start()]
                if before.count("{") != before.count("}"):
                    continue
                cases.append(c)
            pick = next((n for n, c in enumerate(cases) if c.group(1) is not None and selected is not None
                         and ieq(literal_value(c.group(1)), selected)), -1)
            if pick < 0:
                pick = next((n for n, c in enumerate(cases) if c.group(1) is None), -1)
            if pick >= 0:
                # Empty case bodies fall through to the next case.
                body = ""
                for n in range(pick, len(cases)):
                    body_end = cases[n + 1].start() if n + 1 < len(cases) else len(block)
                    body = block[cases[n].end():body_end]
                    if body.strip():
                        break
                r = RETURN_LITERAL_RX.match(body)
                if r:
                    return literal_value(r.group(1)), key
                if depth < 2 and SWITCH_RX.search(body):
                    return self.switch_result(body, default_objects, depth + 1)
                return None
            pos = close
        return None

    def resolve_placeholder(self, s: str, value: str, chain_start: int,
                            default_objects: List[Dict[str, Any]]) -> Dict[str, Any]:
        """What the code puts in a placeholder: the selection it reads, the value the app opens with,
        the builder's fallback, and whether the value is quoted as a DAX string."""
        info: Dict[str, Any] = {"selector": None, "opens_with": None, "fallback": None, "quoted": False,
                                "built_by": None, "builder": None}
        expressions = [value]
        if re.match(r"^[A-Za-z_$][\w$]*$", value):
            before = get_slice(s, chain_start - 1200, chain_start)
            assignments = list(re.finditer(r"(?<![\w$.])" + re.escape(value) + r"\s*=(?![=>])\s*", before))
            if assignments:
                last = assignments[-1]
                at = chain_start - len(before) + last.end()
                end = js_end(s, at, ";,")
                if end > at:
                    built_by = s[at:end]
                    expressions.append(built_by)
                    info["built_by"] = scrubbed(get_slice(built_by, 0, 200))
                    # The helper's own source shows the DAX it builds, so a list filter can be written for its fallback.
                    for m in CALLED_FUNCTION_RX.finditer(built_by):
                        if m.group(1) in JS_WORDS:
                            continue
                        helper = self.function_body(s, m.group(1), chain_start)
                        if helper is not None:
                            info["builder"] = scrubbed(get_slice(helper, 0, 600))
                            break
        # The selection is read in the placeholder's own code; helper functions only transform it.
        direct = len(expressions)
        seen_functions: set = set()
        k = 0
        while k < len(expressions) and k < 8:
            expression = expressions[k]
            if k < direct and info["selector"] is None:
                for m in SELECTOR_ACCESS_RX.finditer(expression):
                    if m.group(1).lower() == "length":
                        continue
                    info["selector"] = m.group(1)
                    # Arithmetic, comparison, or another method on the selection changes its value, so the
                    # value the app opens with is not what the query receives.
                    if transform_before(expression[:m.start()]) or TRANSFORM_AFTER_RX.search(expression[m.end():]):
                        info["transform"] = scrubbed(get_slice(expression, 0, 160))
                    break
            if info["fallback"] is None:
                info["fallback"] = self.find_fallback(s, expression, k < direct)
            if QUOTING_RX.search(expression):
                info["quoted"] = True
            if k >= direct and info["selector"] is None:
                switch = self.switch_result(expression, default_objects, 0)
                if switch is not None:
                    info["opens_with"], info["selector"] = switch
            for m in CALLED_FUNCTION_RX.finditer(expression):
                name = m.group(1)
                if name in JS_WORDS or name in seen_functions:
                    continue
                seen_functions.add(name)
                body = self.function_body(s, name, chain_start)
                if body is not None:
                    expressions.append(body)
            k += 1
        if info.get("transform") is not None:
            info["opens_with"] = None
        elif info["selector"] is not None and info["opens_with"] is None:
            values = self.default_values(default_objects, info["selector"])
            if len(values) == 1:
                info["opens_with"] = values[0]
            elif len(values) > 1:
                info["opens_with_candidates"] = list(values)
        return info

    def expand_constants(self, s: str, text: str, parameters: IDict, depth: int) -> str:
        """Replaces ${name} placeholders with the literal the file assigns to that name, recursively."""
        def replace(m: "re.Match[str]") -> str:
            name = m.group(1)
            if name in parameters:
                name = parameters[name]
            found = self.find_constant(s, name)
            if found is None or depth >= 3:
                return m.group(0)
            literal = found[1]
            if literal[0] not in "`\"'":
                return m.group(0)
            return self.expand_constants(s, unescaped(literal_value(literal)), IDict(), depth + 1)
        return CONSTANT_REF_RX.sub(replace, text)

    # --- Cards ----------------------------------------------------------------------------------

    def get_card(self, s: str, entry: Dict[str, Any], start: int, text: str,
                 default_objects: List[Dict[str, Any]], file_targets: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """A card: a query whose result is one row, adds window-level values to each period row, or
        aggregates each group over a selected window of periods. None for any other query."""
        masked = masked_dax(text)
        result = dax_result(masked)
        if result[0] < 0:
            return None
        offset = result[0]
        call = CARD_CALL_RX.search(masked[offset:result[1]])
        if call and call.group(1).upper() == "CALCULATETABLE":
            inner = dax_args(masked, offset + call.end() - 1)
            if len(inner) < 1:
                return None
            offset = inner[0][0]
            call = CARD_CALL_RX.search(masked[offset:inner[0][1]])
            if call and call.group(1).upper() == "CALCULATETABLE":
                return None
        if not call:
            return None
        parts = dax_args(masked, offset + call.end() - 1)

        def part(k: int, source: str = text) -> str:
            return source[parts[k][0]:parts[k][1]]

        result_keyword = result[0]
        variables = IDict()
        for m in VAR_DEF_RX.finditer(masked):
            begin = m.end()
            to = result_keyword
            for n in VAR_DEF_RX.finditer(masked, begin):
                if masked[begin:n.start()].strip():
                    to = min(to, n.start())
                    break
            if to <= begin:
                continue
            definition = collapse(text[begin:begin + min(to - begin, 600)]).strip()
            variables[m.group(1)] = re.sub(r"(?i)\s*\bRETURN\s*$", "", definition)
        window = None
        for m in TOPN_RX.finditer(masked):
            topn = dax_args(masked, m.end() - 1)
            if len(topn) < 4:
                continue
            order = collapse(text[topn[2][0]:topn[2][1]]).strip()
            direction = text[topn[3][0]:topn[3][1]].strip()
            if not PERIOD_LIKE_RX.search(order) or not re.search(r"(?i)^DESC$", direction):
                continue
            window = {
                "size": scrubbed(collapse(text[topn[0][0]:topn[0][1]]).strip()),
                "size_default": None,
                "order_by": scrubbed(order),
                "excludes_open_period": bool(TODAY_RX.search(masked) and OPEN_PERIOD_RX.search(masked)),
            }
            break

        shape = None
        first = 0
        window_only = False
        function = call.group(1).upper()
        if function == "ROW":
            shape = "single_row"
        elif function == "SUMMARIZECOLUMNS":
            first = next((k for k in range(len(parts)) if part(k, masked).lstrip().startswith('"')), len(parts))
            groups = [part(k).strip() for k in range(first) if COLUMN_ARG_RX.search(part(k))]
            if not groups:
                shape = "single_row"
            elif window is not None and not any(PERIOD_LIKE_RX.search(g) for g in groups):
                shape = "per_group_over_window"
        elif function == "ADDCOLUMNS":
            first = 1
            window_only = True
        elif function in ("SELECTCOLUMNS", "GROUPBY", "SUMMARIZE"):
            # Groups over the window: the grouping (here or in the table variable it reads) has no period column.
            first = 1
            if window is not None and len(parts) >= 1:
                grouping = None
                if function == "SELECTCOLUMNS":
                    source = collapse(part(0)).strip()
                    definition = variables[source] if source in variables else source
                    g = GROUP_CALL_RX.search(definition)
                    if g:
                        inner = dax_args(definition, g.end() - 1)
                        skip = 0 if g.group(1).upper() == "SUMMARIZECOLUMNS" else 1
                        grouping = []
                        for k in range(skip, len(inner)):
                            arg = definition[inner[k][0]:inner[k][1]]
                            if arg.lstrip().startswith('"'):
                                break
                            if GROUP_COLUMN_RX.search(arg):
                                grouping.append(arg.strip())
                else:
                    grouping = []
                    for k in range(1, len(parts)):
                        arg = part(k)
                        if arg.lstrip().startswith('"'):
                            first = k
                            break
                        if GROUP_COLUMN_RX.search(arg):
                            grouping.append(arg.strip())
                if grouping and not any(PERIOD_LIKE_RX.search(g) for g in grouping):
                    shape = "per_group_over_window"
        if shape is None and not window_only:
            return None

        values: List[Dict[str, Any]] = []
        k = first
        while k + 1 < len(parts) and len(values) < 30:
            name_text = part(k).strip()
            if not name_text.startswith('"'):
                break
            name = name_text.strip('"')
            expression = collapse(part(k + 1)).strip()
            k += 2
            is_var = expression in variables
            if window_only and not is_var:
                continue
            definition = variables[expression] if is_var else expression
            value: Dict[str, Any] = {"name": name, "label": None, "expression": scrubbed(get_slice(definition, 0, 240))}
            column = self.columns_by_key.get("[" + name + "]")
            if column is not None and column["labels"]:
                value["label"] = column["labels"][0]
            weight = WEIGHT_RX.search(definition)
            if not weight:
                for ref in DAX_NAME_RX.finditer(definition):
                    if ref.group(1) in variables:
                        weight = WEIGHT_RX.search(variables[ref.group(1)])
                        if weight:
                            break
            if weight:
                value["weighted_by"] = weight.group(2).strip()
            values.append(value)
        if window_only:
            shape = "window_columns"
        if not values:
            return None

        # Placeholders: the replace chain on the variable that holds this query; otherwise the first
        # replace call in the file that names the placeholder (a shared helper that fills any query).
        chain = IDict()
        if entry["assigned_to"]:
            m = re.search(r"(?<![\w$.])" + re.escape(entry["assigned_to"]) + r"(?:\s*\))?\s*\.\s*replace(?:All)?\s*\(", s)
            chain_start = m.start() if m else 0
            open_at = m.end() - 1 if m else -1
            while open_at >= 0 and len(chain) < 30:
                comma = js_end(s, open_at + 1, ",")
                if comma < 0 or s[comma] != ",":
                    break
                close = js_end(s, comma + 1, ")")
                if close < 0:
                    break
                pattern = s[open_at + 1:comma].strip()
                for p in NAMED_PLACEHOLDER_RX.finditer(pattern):
                    if p.group(0) not in chain:
                        chain[p.group(0)] = (s[comma + 1:close].strip(), chain_start)
                nxt = CHAIN_NEXT_RX.match(s, close + 1)
                open_at = nxt.end() - 1 if nxt else -1
        for placeholder in entry["placeholders"]:
            if not NAMED_PLACEHOLDER_RX.search(placeholder) or placeholder in chain:
                continue
            m = re.search(r"\.replace(?:All)?\s*(\()\s*(?=[`\"'/][^`\"'\n]{0,40}?" + re.escape(placeholder) + ")", s)
            if not m:
                continue
            open_at = m.start(1)
            comma = js_end(s, open_at + 1, ",")
            if comma < 0 or s[comma] != ",":
                continue
            close = js_end(s, comma + 1, ")")
            if close > comma:
                chain[placeholder] = (s[comma + 1:close].strip(), m.start())
        parameters: List[Dict[str, Any]] = []
        rendered_defaults = IDict()
        rendered = text
        for placeholder in entry["placeholders"]:
            if not NAMED_PLACEHOLDER_RX.search(placeholder) or placeholder not in chain:
                continue
            code, at = chain[placeholder]
            info = self.resolve_placeholder(s, code, at, default_objects)
            parameter: Dict[str, Any] = {"placeholder": placeholder, "code": scrubbed(get_slice(code, 0, 160))}
            parameter.update(info)
            parameters.append(parameter)
            if info.get("transform") is not None or info.get("opens_with_candidates") is not None:
                default = None
            elif info["opens_with"] is not None:
                default = str(info["opens_with"])
            else:
                default = info["fallback"]
            if default is not None and not default.startswith("["):
                # An empty fallback for a fragment built from the selections means no filter, so it is not quoted.
                if info["quoted"] and not (info["built_by"] is not None and len(default) == 0):
                    default = '"' + default.replace('"', '""') + '"'
                rendered = rendered.replace(placeholder, default)
                rendered_defaults[placeholder] = default
        function_parameters = IDict()
        defaults = FUNCTION_DEFAULTS_RX.search(get_slice(s, start - 200, start))
        if defaults:
            for d in FUNCTION_PARAM_RX.finditer(defaults.group(1)):
                function_parameters[d.group(1)] = d.group(2)
        rendered = self.expand_constants(s, rendered, function_parameters, 0)
        if window is not None:
            if window["size"] in rendered_defaults:
                window["size_default"] = rendered_defaults[window["size"]]
            for ref in DAX_NAME_RX.finditer(window["size"]):
                if ref.group(1) not in variables:
                    continue
                size_var = re.search(r"(?i)\bVAR\s+" + re.escape(ref.group(1)) +
                                     r"\s*=\s*([^\s][^\n]{0,40}?)\s*(?:\n|VAR\b)", rendered + "\n")
                if size_var:
                    window["size_default"] = size_var.group(1).strip()
                    break

        # Targets, goals, and baselines set in the same object literal as the query (a card's own configuration).
        targets: List[Dict[str, Any]] = []
        depth = 0
        i = start - 1
        while i >= max(0, start - 3000):
            c = s[i]
            if c == "}":
                depth += 1
            elif c == "{":
                if depth > 0:
                    depth -= 1
                    i -= 1
                    continue
                before = get_slice(s, i - 3, i).rstrip()
                object_end = literal_end(s, i) if before and before[-1] in ":,([=" else -1
                if 0 < object_end and object_end - i <= 6000:
                    for t in file_targets:
                        if i < t["Index"] < object_end and len(targets) < 6:
                            targets.append({"key": t["Key"], "value": t["Value"], "context": t["Context"]})
                break
            i -= 1

        unresolved = set()
        for m in PLACEHOLDER_RX.finditer(rendered):
            # A placeholder-like token inside a DAX string or comment is a value or a note, not a hole in the query.
            at, end = m.start(), m.end()
            if at > 0 and rendered[at - 1] == '"' and end < len(rendered) and rendered[end] == '"':
                continue
            line_start = rendered.rfind("\n", 0, max(0, at - 1) + 1) + 1
            line_prefix = rendered[line_start:at]
            if "--" in line_prefix or "//" in line_prefix:
                continue
            unresolved.add(m.group(0))
        return {
            "query": entry["id"], "location": entry["locations"][0], "connection": None, "shape": shape,
            "values": values, "window": window, "parameters": parameters, "targets": targets,
            "default_query": scrubbed(get_slice(rendered, 0, MAX_CARD_QUERY_CHARS)),
            "unresolved": sorted(unresolved),
        }

    # --- Files ----------------------------------------------------------------------------------

    def scan_files(self, roots: Iterable[str]) -> List[Tuple[str, str]]:
        files: List[Tuple[str, str]] = []
        for root in roots:
            full = os.path.abspath(root)
            if os.path.isfile(full):
                name = os.path.basename(full)
                reason = skip_reason(name)
                if reason is None:
                    for folder in re.split(r"[\\/]", os.path.dirname(full)):
                        if folder.lower() in DEPENDENCY_DIRS:
                            reason = f"files under {folder} are never read"
                            break
                if reason is not None:
                    self.warn(f"Skipped {name}: {reason}.")
                    continue
                files.append((full, name))
                continue
            if not os.path.isdir(full):
                raise FileNotFoundError(f"Path not found: {root}")
            base = full.rstrip("\\/") or full
            found: List[Tuple[str, str]] = []
            pending = [base]
            while pending:
                folder = pending.pop()
                try:
                    with os.scandir(folder) as entries:
                        children = list(entries)
                except PermissionError:
                    continue
                for child in sorted((c for c in children if c.is_dir(follow_symlinks=False)), key=lambda c: c.name):
                    if child.name.lower() in SKIP_DIRS or _is_reparse_point(child):
                        continue
                    pending.append(child.path)
                for child in children:
                    if child.is_dir(follow_symlinks=False) or skip_reason(child.name) is not None:
                        continue
                    if not child.is_file():
                        continue
                    relative = os.path.relpath(child.path, base).replace("\\", "/")
                    found.append((child.path, relative))
            # Order by path segments, case-insensitively, so a folder's files stay together.
            found.sort(key=lambda item: item[1].lower().replace("/", "\x01"))
            files.extend(found)
        return files

    @staticmethod
    def near_marker(markers: List[int], position: int) -> bool:
        """markers is sorted; True when a marker lies within UI_WINDOW characters of position."""
        if not markers:
            return False
        i = bisect.bisect_left(markers, position)
        if i < len(markers) and markers[i] == position:
            return True
        return ((i < len(markers) and markers[i] - position <= UI_WINDOW)
                or (i > 0 and position - markers[i - 1] <= UI_WINDOW))

    def scan(self, full: str, label: str) -> None:
        out = self.out
        try:
            size = os.path.getsize(full)
            if size > MAX_FILE_BYTES:
                out["truncated"] = True
                self.warn(f"Skipped {label} ({size} bytes) over the per-file limit.")
                return
            s = read_text(full).replace("\r\n", "\n").replace("\r", "\n")
        except OSError as error:
            self.warn(f"Could not read {label}: {error}")
            return
        out["files_scanned"] += 1
        out["bytes_scanned"] += len(s)
        suffix = extension(os.path.basename(full)).lower()
        self.cache.clear()
        is_code = suffix in CODE_SUFFIXES
        if is_code:
            self.code_files.append(full)
        try:
            self.scan_text(s, label, suffix, is_code)
        except Exception as error:  # a failure in one file must not stop the others
            out["truncated"] = True
            self.warn(f"Stopped scanning {label}: {error}")

    def scan_text(self, s: str, label: str, suffix: str, is_code: bool) -> None:
        out = self.out
        newlines = [m.start() for m in re.finditer("\n", s)]

        def location(position: int) -> str:
            return f"{label}:{bisect.bisect_left(newlines, position) + 1}"

        file_queries: List[Tuple[Dict[str, Any], int, str]] = []
        file_defaults: List[Dict[str, Any]] = []
        file_targets: List[Dict[str, Any]] = []
        if suffix in (".yaml", ".yml"):
            models, active = get_yaml_models(s, label)
            models += get_yaml_connectors(s, label)
            if not out["active_profile"]:
                out["active_profile"] = active
        else:
            models = get_js_models(s, label)
        for model in models:
            item_id = model.get("itemId")
            key = SEP.join([model["alias"] or "", model["profile"] or "", item_id or ""])
            if item_id and key not in self.seen_models:
                self.seen_models.add(key)
                out["models"].append(model)

        literals = [(0, s)] if suffix == ".dax" else self.dax_literals(s)
        file_refs: List[str] = []
        selector_keys: Dict[str, None] = {}
        for start, raw in literals:
            text = unescaped(raw).strip()
            if not DAX_BODY_RX.search(text):
                continue
            for m in INTERPOLATION_RX.finditer(text):
                file_refs.extend(i.group(1) for i in PLACEHOLDER_ID_RX.finditer(m.group(0)) if i.group(1) not in JS_WORDS)
                for k in SELECTOR_KEY_RX.finditer(m.group(0)):
                    selector_keys[k.group(1)] = None
            defaults = FUNCTION_DEFAULTS_RX.search(get_slice(s, start - 200, start))
            if defaults:
                file_refs.extend(d.group(1) for d in DEFAULT_PARAM_RX.finditer(defaults.group(1)))
            where = location(start)
            before = get_slice(s, start - 160, start)
            label_match = LABEL_RX.search(before)
            connection_match = CONNECTION_BEFORE_RX.search(before)
            after_start = start + len(raw) + 2
            assigned_to = label_match.group(1) if label_match else None
            connection = connection_match.group(1) if connection_match else None
            if connection is None:
                call = CONNECTOR_CALL_RX.search(before)
                connection = (call.group(1) or call.group(2)) if call else None
            after = scrubbed(collapse(get_slice(s, after_start, after_start + 238)))
            if text in self.seen_queries:
                # The same query text in another place can feed another card, bound to another model.
                first = self.seen_queries[text]
                first["locations"].append(where)
                occurrence = dict(first)
                occurrence.update(locations=[where], assigned_to=assigned_to, connection=connection, after=after)
                self.repeats.append(occurrence)
                file_queries.append((occurrence, start, text))
                continue
            if len(out["queries"]) >= MAX_QUERIES:
                out["truncated"] = True
                break
            entry = {
                "id": f"q{len(out['queries']) + 1}",
                "locations": [where],
                "assigned_to": assigned_to,
                "connection": connection,
                "placeholders": sorted({m.group(0) for m in PLACEHOLDER_RX.finditer(text)}),
                "text": scrubbed(get_slice(text, 0, self.max_query_chars)),
                "after": after,
            }
            if len(text) > self.max_query_chars:
                out["truncated"] = True
                self.warn(f"Query {entry['id']} has {len(text)} characters; the first {self.max_query_chars} are shown. "
                          "Rerun with a larger --max-query-chars to read it all.")
            self.seen_queries[text] = entry
            out["queries"].append(entry)
            file_queries.append((entry, start, text))

        # Names a query's placeholders use, and DAX fragments the file assigns once: resolve each
        # literal, then the constants that literal uses.
        if is_code:
            for m in DAX_CONSTANT_RX.finditer(s):
                value_start = m.end()
                end = literal_end(s, value_start)
                if end < 0 or not DAX_START_RX.search(s[value_start + 1:value_start + 1 + min(200, end - value_start - 1)]):
                    file_refs.append(m.group(1))
        pending = [(name, 0) for name in file_refs]
        while pending and len(out["constants"]) < MAX_CONSTANTS:
            name, depth = pending.pop(0)
            if label + SEP + name in self.seen_constants:
                continue
            self.seen_constants.add(label + SEP + name)
            found = self.find_constant(s, name)
            if found is None:
                continue
            literal = found[1]
            body = literal[1:-1] if literal[0] in "`\"'" else literal
            value = collapse(unescaped(body)).strip()
            out["constants"].append({"name": name, "value": scrubbed(get_slice(value, 0, MAX_CONSTANT_CHARS)),
                                     "location": location(found[0])})
            if depth < 3:
                for m in INTERPOLATION_RX.finditer(body):
                    pending.extend((i.group(1), depth + 1) for i in PLACEHOLDER_ID_RX.finditer(m.group(0))
                                   if i.group(1) not in JS_WORDS)

        for m in REPLACE_CALL_RX.finditer(s):
            pattern = unescaped(m.group(1)).replace("\\", "")
            if not NAMED_PLACEHOLDER_RX.search(pattern):
                continue
            for k in SELECTOR_KEY_RX.finditer(m.group(2)):
                selector_keys[k.group(1)] = None
            if m.group(0) not in self.seen_replacements:
                self.seen_replacements.add(m.group(0))
                out["replacements"].append({"location": label, "pattern": m.group(1), "value": scrubbed(m.group(2))})

        if suffix != ".dax":
            for m in FRAGMENT_START_RX.finditer(s):
                end = template_end(s, m.start())
                text = unescaped(get_slice(s, m.start() + 1, end - 1)).strip()
                bare = INTERPOLATION_RX.sub(lambda _: "${}", text)
                if (len(out["filter_fragments"]) >= MAX_QUERIES or text in self.seen_fragments or len(text) > 600
                        or DAX_START_RX.search(text) or JS_NOISE_RX.search(bare) or not COLUMN_REF_RX.search(bare)):
                    continue
                self.seen_fragments.add(text)
                out["filter_fragments"].append({
                    "location": location(m.start()),
                    "condition": scrubbed(collapse(get_slice(s, m.start() - 80, m.start()))),
                    "text": scrubbed(text),
                })

        if suffix not in (".yaml", ".yml"):
            for m in URL_HOST_RX.finditer(s):
                host = m.group(1).lower()
                self.host_counts[host] = self.host_counts.get(host, 0) + 1

        markers = [start for start, _ in literals]
        markers.extend(m.start() for m in ITEM_ID_RX.finditer(s))
        markers.extend(m.start() for m in APP_MARKER_RX.finditer(s))

        for m in COLUMN_OBJECT_RX.finditer(s):
            fields = {}
            for field, rx in COLUMN_FIELD_RX.items():
                value = rx.search(m.group(2))
                fields[field] = value.group(1) if value else None
            if fields["displayName"] is None and fields["format"] is None:
                continue
            markers.append(m.start())
            column_key = m.group(1)
            if column_key not in self.columns_by_key:
                column = {"key": column_key, "labels": [], "formats": []}
                self.columns_by_key[column_key] = column
                out["columns"].append(column)
            column = self.columns_by_key[column_key]
            if fields["displayName"] is not None and fields["displayName"] not in column["labels"]:
                column["labels"].append(fields["displayName"])
            if fields["format"] is not None and fields["format"] not in column["formats"]:
                column["formats"].append(fields["format"])

        # Business-context cues: user-facing text. Large files are bundles that also hold library
        # code, so keep only text near this file's queries, bindings, and column metadata.
        is_bundle = len(s) >= UI_BUNDLE_BYTES
        markers.sort()
        if suffix not in (".dax", ".yaml", ".yml") and not (is_bundle and not markers):
            candidates = [(m.start(), m.group(1), m.group(3)) for m in UI_KEY_RX.finditer(s)]
            candidates += [(m.start(), "children", m.group(2)) for m in UI_CHILDREN_RX.finditer(s)]
            if suffix in (".tsx", ".jsx"):
                candidates += [(m.start(1), "jsx", m.group(1)) for m in JSX_TEXT_RX.finditer(s)]
            for index, key, raw in sorted(candidates, key=lambda c: c[0]):
                if is_bundle and not self.near_marker(markers, index):
                    continue
                text = ui_value(raw, key)
                if text is None:
                    continue
                text = scrubbed(text)
                if text in self.seen_ui:
                    continue
                self.seen_ui.add(text)
                score = 3 if UI_STRONG_KEY_RX.search(key) else 2 if re.search(r"(?i)label$", key) else 1
                self.ui_candidates.append({"Score": score, "Order": len(self.ui_candidates), "Text": text, "Key": key,
                                           "Location": location(index)})

        # The selection or mode each view opens with, from useState arguments near the app's queries.
        if is_code and not (is_bundle and not markers):
            for m in USE_STATE_RX.finditer(s):
                if len(out["initial_state"]) >= MAX_INITIAL_STATE:
                    break
                if is_bundle and not self.near_marker(markers, m.start()):
                    continue
                state = self.initial_value(s, m.end())
                if state is None:
                    continue
                value = collapse(unescaped(state[1])).strip()
                if (TRIVIAL_STATE_RX.search(value)
                        or (value[:1] in ("[", "{") and CODE_IN_LITERAL_RX.search(STRING_LITERAL_RX.sub('""', value)))
                        or state[0] + SEP + value in self.seen_states):
                    continue
                self.seen_states.add(state[0] + SEP + value)
                out["initial_state"].append({"state": state[0], "value": scrubbed(get_slice(value, 0, 300)),
                                             "location": location(m.start())})
            # Default filter objects: literals that set two or more of the keys the query builders read
            # (a filters object's defaults, such as what a Clear button restores).
            if len(selector_keys) >= 2:
                alternation = "|".join(re.escape(k) for k in selector_keys)
                defaults_rx = re.compile(r"(?<![\w$.])([A-Za-z_$][\w$]*)\s*=\s*(?=\{[^{}]{0,400}?(?<![\w$])(?:"
                                         + alternation + r")\s*:)")
                key_rx = re.compile(r"(?<![\w$.])(" + alternation + r")\s*:")
                for m in defaults_rx.finditer(s):
                    if len(out["initial_state"]) >= MAX_INITIAL_STATE:
                        break
                    open_at = m.end()
                    end = literal_end(s, open_at)
                    if end < 0:
                        continue
                    value = collapse(unescaped(s[open_at:end])).strip()
                    keys = list(dict.fromkeys(k.group(1) for k in key_rx.finditer(value)))
                    if len(keys) < 2 or CODE_IN_LITERAL_RX.search(STRING_LITERAL_RX.sub('""', value)):
                        continue
                    name = m.group(1)
                    seeds_state = bool(re.search(r"\buse(?:State(?:\)\s*)?\(\s*|Reducer(?:\)\s*)?\([^,()]{1,80},\s*)"
                                                 + re.escape(name) + r"(?![\w$])", s))
                    file_defaults.append({"Name": name, "Text": s[open_at:end], "State": seeds_state})
                    if name + SEP + value in self.seen_states:
                        continue
                    self.seen_states.add(name + SEP + value)
                    out["initial_state"].append({"state": f"{name} (defaults for {', '.join(keys)})",
                                                 "value": scrubbed(get_slice(value, 0, 300)),
                                                 "location": location(m.start())})
            # Fallbacks a builder uses when nothing is selected, when they name a constant list or string.
            for m in FALLBACK_RX.finditer(s):
                if len(out["initial_state"]) >= MAX_INITIAL_STATE:
                    break
                name = m.group(1)
                if name in JS_WORDS or (is_bundle and not self.near_marker(markers, m.start())):
                    continue
                found = self.find_constant(s, name)
                if found is None or found[1][0] not in "`\"'[":
                    continue
                value = collapse(unescaped(found[1])).strip()
                text = value.strip("`\"'")
                if ((value[:1] != "[" and (not DAX_REF_TEXT_RX.search(text) or DAX_START_RX.search(text)))
                        or TRIVIAL_STATE_RX.search(value) or CODE_IN_LITERAL_RX.search(STRING_LITERAL_RX.sub('""', value))
                        or name + SEP + value in self.seen_states):
                    continue
                self.seen_states.add(name + SEP + value)
                out["initial_state"].append({"state": f"{name} (fallback when nothing is selected)",
                                             "value": scrubbed(get_slice(value, 0, 300)),
                                             "location": location(m.start())})
            # Targets, baselines, and thresholds the code defines, labeled by the nearest preceding name.
            # Far from the app's queries, only labeled ones are kept, which leaves out most library values.
            for m in TARGET_FIELD_RX.finditer(s):
                if len(out["targets"]) >= MAX_TARGETS:
                    break
                number = format_number(float(m.group(2)))
                if number == 0:
                    continue
                names = list(TARGET_CONTEXT_RX.finditer(get_slice(s, m.start() - 600, m.start())))
                context = names[-1].group(1) if names else None
                if is_bundle and context is None and not self.near_marker(markers, m.start()):
                    continue
                file_targets.append({"Index": m.start(), "Key": m.group(1), "Value": number, "Context": context})
                seen = f"{m.group(1)}{SEP}{number}{SEP}{context or ''}"
                if seen in self.seen_targets:
                    continue
                self.seen_targets.add(seen)
                out["targets"].append({"key": m.group(1), "value": number, "context": context,
                                       "location": location(m.start())})

        # Cards: each query whose result a card shows, with its window, weights, defaults, and targets.
        for entry, start, text in file_queries:
            if len(out["cards"]) >= MAX_CARDS:
                out["truncated"] = True
                break
            card = self.get_card(s, entry, start, text, file_defaults, file_targets)
            if card is not None:
                out["cards"].append(card)
                self.card_entries.append((card, entry))

    @staticmethod
    def dax_literals(s: str) -> List[Tuple[int, str]]:
        found = [(m.start(), get_slice(s, m.start() + 1, template_end(s, m.start()) - 1))
                 for m in TEMPLATE_DAX_RX.finditer(s)]
        found += [(m.start(), m.group(2)) for m in QUOTED_DAX_RX.finditer(s)]
        return found

    # --- Run ------------------------------------------------------------------------------------

    def run(self, paths: Iterable[str]) -> Dict[str, Any]:
        out = self.out
        for full, label in self.scan_files(paths):
            if out["files_scanned"] >= MAX_FILES or out["bytes_scanned"] >= MAX_TOTAL_BYTES:
                out["truncated"] = True
                break
            self.scan(full, label)

        aliases: List[str] = []
        for model in out["models"]:
            if model["alias"] and model["alias"] not in aliases:
                aliases.append(model["alias"])
        # How often the code names each alias in quotes; the app's main model is usually named most.
        uses: Dict[str, int] = {}
        if aliases:
            names = "|".join(re.escape(a) for a in aliases)
            alias_rx = re.compile(r"([\"'`])(" + names + r")\1|\bconnectors\s*\.\s*(" + names + r")\b")
            for path in self.code_files:
                try:
                    for m in alias_rx.finditer(read_text(path)):
                        name = m.group(2) or m.group(3)
                        uses[name] = uses.get(name, 0) + 1
                except OSError as error:
                    self.warn(f"Could not count model aliases in {os.path.basename(path)}: {error}")
        for model in out["models"]:
            model["uses"] = uses.get(model["alias"], 0) if model["alias"] else 0
        for entry in out["queries"] + self.repeats:
            if entry["connection"] is not None:
                continue
            nearby = [m.group(1) for m in ALIAS_CONSTANT_RX.finditer(entry["after"]) if m.group(1) in aliases]
            entry["connection"] = nearby[0] if nearby else aliases[0] if len(aliases) == 1 else None
        for card, entry in self.card_entries:
            card["connection"] = entry["connection"]
        tables = set()
        for entry in out["queries"]:
            tables.update(m.group(1) for m in QUOTED_TABLE_RX.finditer(entry["text"]))
            tables.update(m.group(1) for m in BARE_TABLE_RX.finditer(entry["text"]))
        table_patterns = [re.compile(r"(?<!['\w])" + re.escape(t) + r"\[") for t in tables]
        out["filter_fragments"] = [f for f in out["filter_fragments"]
                                   if QUOTED_COLUMN_RX.search(f["text"]) or any(rx.search(f["text"]) for rx in table_patterns)]
        # Keep the strongest cues within the caps (titles and descriptions before labels before plain
        # text), then restore file order so related text stays together.
        selected = []
        ui_chars = 0
        for candidate in sorted(self.ui_candidates, key=lambda c: (-c["Score"], c["Order"])):
            if len(selected) >= MAX_UI_TEXT or ui_chars + len(candidate["Text"]) > MAX_UI_CHARS:
                continue
            selected.append(candidate)
            ui_chars += len(candidate["Text"])
        if len(selected) < len(self.ui_candidates):
            self.warn(f"ui_text kept {len(selected)} of {len(self.ui_candidates)} strings; "
                      "titles and descriptions were kept first.")
        out["ui_text"] = [{"text": c["Text"], "key": c["Key"], "location": c["Location"]}
                          for c in sorted(selected, key=lambda c: c["Order"])]
        # Hosts named in the code, most frequent first: a data app that calls an external API instead of a
        # semantic model shows up here even when no DAX is found.
        hosts = sorted(self.host_counts.items(), key=lambda item: (-item[1], item[0]))[:25]
        out["url_hosts"] = [{"host": h, "count": n} for h, n in hosts]
        return out


def run(paths: Iterable[str], max_query_chars: int = 20000) -> Dict[str, Any]:
    """Extract from files and folders and return the result object (what --as-object prints)."""
    return Extractor(max_query_chars).run(list(paths))


def _range(low: int, high: int, flag: str):
    def parse(value: str) -> int:
        try:
            number = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{flag} must be an integer.") from None
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"{flag} must be between {low} and {high}.")
        return number
    return parse


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # invalid input exits 1, as the rest of the contract does
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def _write_stdout(text: str) -> None:
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is not None:
        sys.stdout.flush()
        buffer.write((text + "\n").encode("utf-8"))
        buffer.flush()
    else:
        sys.stdout.write(text + "\n")


def main(argv: Optional[List[str]] = None) -> int:
    parser = _Parser(prog="extract_app_queries.py", description=__doc__,
                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", nargs="+", help="App project folders or bundle files to read.")
    parser.add_argument("--max-query-chars", type=_range(200, 200000, "--max-query-chars"), default=20000,
                        help="Longest query text kept whole (200-200000, default 20000).")
    parser.add_argument("--output-path", help="Write the JSON here; stdout then gets only counts and the path.")
    parser.add_argument("--as-object", action="store_true",
                        help="Print the full result on stdout even when --output-path is set "
                             "(fetch_app_bundle.py --extract calls run() directly).")
    args = parser.parse_intermixed_args(argv)
    try:
        out = run(args.path, args.max_query_chars)
    except FileNotFoundError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.as_object or not args.output_path:
        _write_stdout(text)
        return 0
    target = os.path.abspath(args.output_path)
    with open(target, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text + "\n")
    # Details go to the file; stdout gets counts and the path.
    summary: Dict[str, Any] = {"output": target, "bytes": len(text.encode("utf-8"))}
    summary.update((key, len(value)) for key, value in out.items() if isinstance(value, list))
    _write_stdout(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
