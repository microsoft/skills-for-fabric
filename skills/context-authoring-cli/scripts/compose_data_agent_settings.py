"""Compose a Data Agent staging-settings payload from approved review items, and optionally save it and verify it
after the save.

Merges approved template changes into one fresh read of staging settings:
- preserves every unrelated `experimental` sibling, every unrelated blueprint record, and legacy
  `experimental.templates` as read;
- an approved create adds {"source": "<query_blueprint JSON string>"}; an approved update keeps the record `id`,
  replaces `source`, and drops the record's old service fields so the service restamps them; an approved delete
  filters the record out;
- checks each item's stored version against the fresh read: drift inside an approved item stops the compose;
  changes made since the review elsewhere are merged and reported;
- checks tool-name uniqueness across current and legacy templates and the 64-blueprint limit.

approved.json:
  { "blueprints": { "upsert": [ { "base": "new" | "<hash>", "blueprint": { ...query_blueprint... } } ],
                    "delete": [ { "id": "<blueprint id>", "base": "<hash>" } ] } }
Agent instructions are not authored in this version: the payload never carries `aiInstructions`.
Hashes are review_units.py draft and stored versions (16 hex characters of SHA-256 over canonical JSON).
--review-settings (the settings read, or inspect_context.py snapshot, the review was built on) reports changes
outside the approved review items.

Without --save it reads --settings and writes the payload (UTF-8, no BOM) and its hash. With --save it reads staging
settings itself, composes, PATCHes the exact bytes once with the read's ETag as If-Match (412 stops), reads back,
verifies every approved change, its service receipts (toolName, sourceHash, parameterRouteHash) and state `valid`
(re-reading while `validating`), and that untouched records, legacy templates, `experimental` siblings and
agent instructions are unchanged, and writes a receipt only after a clean post-save verification. A matching target
and approved-plan receipt makes a rerun a no-op only after fresh state verifies against the original write; templates
and `experimental` keys added since that write are reported as warnings.
--verify-after <settings read> runs the same post-save verification offline.
Never send --save before approval: PATCH staging/settings always saves.
Fabric and Power BI HTTPS portal prefixes select the matching API host; app and www select production.
An explicit --api-host must match the portal link. Invalid origins stop without a production fallback.
Prints one compact JSON object. Exit 0 clean, 3 warnings, 1 stopped.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import sys
import tempfile
import time
import traceback
import unicodedata
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fabric_rest  # noqa: E402
from review_units import (PSError, canonical, check_aliases, get_hash, ps_eq, ps_get, ps_has, ps_list, ps_parse,  # noqa: E402
                          ps_str, ps_truthy, read_text, remove_host_owned, to_json, culture_key, utf8)

EXAMPLE = ('python3 "<skill-dir>/scripts/compose_data_agent_settings.py" --settings settings.json '
           '--approved approved.json --output-path payload.json')

SERVICE_FIELDS = {k.lower() for k in (
    'sourceHash', 'parameterRouteHash', 'compiler', 'compilerVersion', 'grammar', 'grammarVersion', 'ast',
    'validation', 'validationStatus', 'diagnostics', 'createdAt', 'updatedAt', 'createdDateTime',
    'lastUpdatedDateTime', 'toolName', 'receipts', 'state', 'validationError')}

# The service validates each saved template asynchronously: `validating`, then `valid`, `invalid` or `needsValidation`.
VALIDATION_POLLS = 36
VALIDATION_POLL_SECONDS = 5.0


# ---------------------------------------------------------------------------------------------------------------
# The payload is a System.Text.Json node tree: numbers keep their source text, strings are re-escaped with
# JavaScriptEncoder.UnsafeRelaxedJsonEscaping, and output is compact. These helpers reproduce those bytes.
# ---------------------------------------------------------------------------------------------------------------

class RawNumber:
    def __init__(self, text: str) -> None:
        self.text = text


def node_parse(text: str) -> Any:
    def constant(name: str) -> Any:
        raise ValueError(f"'{name}' is an invalid JSON literal.")
    try:
        return json.loads(text, parse_int=RawNumber, parse_float=RawNumber, parse_constant=constant)
    except ValueError as exc:
        raise PSError(f'Exception calling "Parse" with "1" argument(s): "{exc}"') from None


def _node_truthy(node: Any) -> bool:
    # PowerShell truthiness of a JsonNode: any value node is an object (true); a JsonArray is a list.
    if node is None:
        return False
    if isinstance(node, list):
        return len(node) > 1 or (len(node) == 1 and _node_truthy(node[0]))
    return True


def _node_get(node: Any, name: str) -> Any:
    if node is None:
        raise PSError('Cannot index into a null array.')
    if not isinstance(node, dict):
        raise PSError("The node must be of type 'JsonObject'.")
    return node.get(name)


def _as_array(node: Any) -> List[Any]:
    if not isinstance(node, list):
        raise PSError("The node must be of type 'JsonArray'.")
    return node


def _as_string(node: Any) -> str:
    if not isinstance(node, str):
        raise PSError(f"An element of type '{type(node).__name__}' cannot be converted to a 'System.String'.")
    return node


def _relaxed_escape(code: int) -> bool:
    if code > 0xFFFF or 0xD800 <= code <= 0xDFFF or code == 0xFEFF:
        return True
    category = unicodedata.category(chr(code))
    return category in ('Cc', 'Cn', 'Co', 'Zl', 'Zp') or (category == 'Zs' and code != 0x20)


def _stj_quote(text: str) -> str:
    out = ['"']
    for c in text:
        code = ord(c)
        if c == '"':
            out.append('\\"')
        elif c == '\\':
            out.append('\\\\')
        elif c in '\n\r\t\f\b':
            out.append({'\n': '\\n', '\r': '\\r', '\t': '\\t', '\f': '\\f', '\b': '\\b'}[c])
        elif code < 0x80 and code >= 0x20 and code != 0x7F:
            out.append(c)
        elif 0xD800 <= code <= 0xDFFF:
            out.append('\\uFFFD')  # a lone surrogate is written as the replacement character
        elif _relaxed_escape(code):
            if code > 0xFFFF:
                code -= 0x10000
                out.append(f'\\u{0xD800 + (code >> 10):04X}\\u{0xDC00 + (code & 0x3FF):04X}')
            else:
                out.append(f'\\u{code:04X}')
        else:
            out.append(c)
    out.append('"')
    return ''.join(out)


def node_json(node: Any) -> str:
    if node is None:
        return 'null'
    if isinstance(node, bool):
        return 'true' if node else 'false'
    if isinstance(node, RawNumber):
        return node.text
    if isinstance(node, str):
        return _stj_quote(node)
    if isinstance(node, dict):
        return '{' + ','.join(_stj_quote(k) + ':' + node_json(v) for k, v in node.items()) + '}'
    if isinstance(node, list):
        return '[' + ','.join(node_json(v) for v in node) + ']'
    raise TypeError(f'Unsupported node {type(node).__name__}')


def _clone(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _clone(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_clone(v) for v in node]
    return node


# ---------------------------------------------------------------------------------------------------------------

class CIMap:
    """A PowerShell hashtable: case-insensitive keys, first spelling kept."""

    def __init__(self) -> None:
        self._data: Dict[str, Any] = {}

    def __setitem__(self, key: str, value: Any) -> None:
        low = key.lower()
        self._data[low] = (self._data[low][0] if low in self._data else key, value)

    def __getitem__(self, key: str) -> Any:
        return self._data[key.lower()][1]

    def get(self, key: str, default: Any = None) -> Any:
        item = self._data.get(key.lower())
        return default if item is None else item[1]

    def __contains__(self, key: str) -> bool:
        return key.lower() in self._data

    def keys(self) -> List[str]:
        return [k for k, _ in self._data.values()]


def blueprint_hash(blueprint: Any) -> str:
    return get_hash(canonical(remove_host_owned(blueprint)))


def record_blueprint(record: Any) -> Any:
    source = _node_get(record, 'source')
    if not isinstance(source, str):
        return None
    try:
        return ps_parse(source)
    except PSError:
        return None


class Composed:
    def __init__(self, payload: Dict[str, Any], summary: Dict[str, int], added: List[Any], replaced: List[Any],
                 removed: List[str]) -> None:
        self.payload, self.summary, self.added, self.replaced, self.removed = payload, summary, added, replaced, removed


def merge_settings(settings_text: str, plan: Any, warnings: List[str]) -> Composed:
    root = node_parse(settings_text)
    payload: Dict[str, Any] = {}
    summary = {'created': 0, 'updated': 0, 'deleted': 0, 'preserved': 0}
    if ps_has(plan, 'aiInstructions'):
        raise PSError('Agent instructions are not authored in this version; remove aiInstructions from the approved file.')
    bp = ps_get(plan, 'blueprints') if ps_has(plan, 'blueprints') else None
    upserts = ps_list(ps_get(bp, 'upsert')) if ps_truthy(bp) and ps_has(bp, 'upsert') else []
    deletes = ps_list(ps_get(bp, 'delete')) if ps_truthy(bp) and ps_has(bp, 'delete') else []
    added: List[Any] = []
    replace: Dict[int, Any] = {}
    if upserts or deletes:
        exp = _node_get(root, 'experimental')
        if exp is None:
            raise PSError('Staging settings have no experimental object: draft only, no save.')
        exp = _clone(exp)
        records = _node_get(exp, 'blueprints')
        current = list(_as_array(records)) if _node_truthy(records) else []
        templates = _node_get(exp, 'templates')
        legacy = list(_as_array(templates)) if _node_truthy(templates) else []
        by_id = CIMap()
        unreadable = 0
        for i, record in enumerate(current):
            b = record_blueprint(record)
            if ps_truthy(b) and ps_has(b, 'id'):
                by_id[ps_str(ps_get(b, 'id'))] = i
            else:
                unreadable += 1
        remove = set()
        for u in upserts:
            check_aliases(ps_get(u, 'blueprint'))
            id_ = ps_str(ps_get(ps_get(u, 'blueprint'), 'id'))
            base = ps_get(u, 'base')
            if id_ in by_id:
                if ps_eq(base, 'new'):
                    raise PSError(f"Drift: template '{id_}' now exists; its create approval is void.")
                if not ps_eq(blueprint_hash(record_blueprint(current[by_id[id_]])), base):
                    raise PSError(f"Drift: template '{id_}' changed since review; its approval is void.")
                replace[by_id[id_]] = ps_get(u, 'blueprint')
            else:
                if not ps_eq(base, 'new'):
                    raise PSError(f"Drift: template '{id_}' is gone; its update approval is void.")
                added.append(ps_get(u, 'blueprint'))
        for d in deletes:
            id_ = ps_str(ps_get(d, 'id'))
            if id_ not in by_id:
                if unreadable:
                    # An unparseable stored source hides its blueprint ID, so absence cannot be confirmed.
                    raise PSError(f"Template '{id_}' was not found, but {unreadable} stored record(s) have no "
                                  "readable blueprint ID; the helper cannot confirm or perform this deletion.")
                warnings.append(f"Template '{id_}' is already absent.")
                continue
            if not ps_eq(blueprint_hash(record_blueprint(current[by_id[id_]])), ps_get(d, 'base')):
                raise PSError(f"Drift: template '{id_}' changed since review; its delete approval is void.")
            remove.add(by_id[id_])
        new_list: List[Any] = []
        for i, record in enumerate(current):
            if i in remove:
                summary['deleted'] += 1
                continue
            if i in replace:
                if not isinstance(record, dict):
                    raise PSError("The node must be of type 'JsonObject'.")
                rec = {k: _clone(v) for k, v in record.items()
                       if k.lower() != 'source' and k.lower() not in SERVICE_FIELDS}
                rec['source'] = to_json(replace[i])
                new_list.append(rec)
                summary['updated'] += 1
            else:
                new_list.append(_clone(record))
                summary['preserved'] += 1
        for b in added:
            new_list.append({'source': to_json(b)})
            summary['created'] += 1
        if len(new_list) > 64:
            raise PSError(f'The result has {len(new_list)} blueprints; the limit is 64.')
        names = CIMap()
        for rec in new_list:
            b = record_blueprint(rec)
            if ps_truthy(b) and ps_has(b, 'tool_name'):
                name = ps_str(ps_get(b, 'tool_name'))
            elif _node_truthy(_node_get(rec, 'toolName')):
                name = _as_string(_node_get(rec, 'toolName'))
            else:
                name = None
            if name:
                if name in names:
                    raise PSError(f"Duplicate tool name '{name}'.")
                names[name] = True
        for t in legacy:
            if _node_truthy(_node_get(t, 'toolName')):
                name = _as_string(_node_get(t, 'toolName'))
            elif _node_truthy(_node_get(t, 'tool_name')):
                name = _as_string(_node_get(t, 'tool_name'))
            else:
                name = None
            if name and name in names:
                raise PSError(f"Tool name '{name}' is already used by a legacy template.")
        exp['blueprints'] = new_list
        payload['experimental'] = exp
    if not payload:
        raise PSError('Nothing approved to compose.')
    return Composed(payload, summary, added, list(replace.values()), [ps_str(ps_get(d, 'id')) for d in deletes])


def blueprint_map(doc: Any) -> CIMap:
    found = CIMap()
    exp = ps_get(doc, 'experimental') if ps_has(doc, 'experimental') else None
    if ps_truthy(exp) and ps_has(exp, 'blueprints'):
        for record in ps_list(ps_get(exp, 'blueprints')):
            source = ps_get(record, 'source') if ps_has(record, 'source') else None
            if not isinstance(source, str):
                continue
            try:
                b = ps_parse(source)
            except PSError:
                continue
            if isinstance(b, dict) and ps_has(b, 'id'):
                found[ps_str(ps_get(b, 'id'))] = (b, record)
    return found


def _prop(obj: Any, name: str) -> Any:
    return ps_get(obj, name) if ps_has(obj, name) else None


def test_read_back(before_text: str, text: str, composed: Composed) -> List[str]:
    before, doc = ps_parse(before_text), ps_parse(text)
    problems: List[str] = []
    was, stored = blueprint_map(before), blueprint_map(doc)
    touched = CIMap()
    for b in composed.added + composed.replaced:
        id_ = ps_str(ps_get(b, 'id'))
        touched[id_] = True
        if id_ not in stored:
            problems.append(f'missing {id_}')
            continue
        if blueprint_hash(stored[id_][0]) != blueprint_hash(b):
            problems.append(f'differs {id_}')
        rec = stored[id_][1]
        for f in ('toolName', 'sourceHash', 'parameterRouteHash'):
            if not ps_truthy(_prop(rec, f)):
                problems.append(f'no {f} receipt on {id_}')
        state = _prop(rec, 'state')
        if not (isinstance(state, str) and state.lower() == 'valid'):
            detail = _prop(rec, 'validationError')
            problem = f"state {state if isinstance(state, str) else 'missing'} on {id_}"
            if ps_truthy(detail):
                problem += f": {detail if isinstance(detail, str) else to_json(detail)}"
            problems.append(problem)
        if id_ in was and ps_has(was[id_][1], 'id') and not (
                ps_has(rec, 'id') and ps_eq(ps_get(rec, 'id'), ps_get(was[id_][1], 'id'))):
            problems.append(f'record id changed on {id_}')
    for id_ in composed.removed:
        touched[id_] = True
        if id_ in stored:
            problems.append(f'still present {id_}')
    for id_ in was.keys():
        if id_ in touched:
            continue
        if id_ not in stored:
            problems.append(f'lost untouched {id_}')
            continue
        if blueprint_hash(stored[id_][0]) != blueprint_hash(was[id_][0]):
            problems.append(f'untouched {id_} changed')
        old, rec = was[id_][1], stored[id_][1]
        for f in ('id', 'toolName', 'sourceHash', 'parameterRouteHash'):
            if ps_truthy(_prop(old, f)) and not (ps_has(rec, f) and ps_eq(ps_get(rec, f), ps_get(old, f))):
                problems.append(f'record {f} changed on untouched {id_}')
    before_exp, after_exp = _prop(before, 'experimental'), _prop(doc, 'experimental')
    if ps_truthy(before_exp) and isinstance(before_exp, dict):
        for name, value in before_exp.items():
            if name.lower() == 'blueprints':
                continue
            if canonical(value) != canonical(_prop(after_exp, name)):
                problems.append(f'experimental.{name} changed')
    if not ps_eq(ps_str(_prop(before, 'aiInstructions')), ps_str(_prop(doc, 'aiInstructions'))):
        problems.append('aiInstructions changed')
    return problems


def readback_value(problems: List[str]) -> Any:
    # PowerShell unrolls a one-problem array to a string.
    if not problems:
        return 'verified'
    return problems[0] if len(problems) == 1 else problems


def data_agent_base(url: Optional[str], api_host: Optional[str]) -> str:
    match = re.search(r'/groups/([0-9a-fA-F-]{36})/aiskills/([0-9a-fA-F-]{36})', url or '', re.I)
    if not url or not match:
        raise PSError('Pass --data-agent-url with --save.')
    try:
        host = fabric_rest.resolve_api_host(url, api_host)
    except ValueError as exc:
        message = str(exc)
        if not message.startswith(('Use a', '--api-host')):
            message = 'Use a Fabric or Power BI HTTPS portal URL without credentials or a nonstandard port.'
        raise PSError(message) from None
    return f'https://{host}/v1/workspaces/{match.group(1)}/dataAgents/{match.group(2)}'


def fabric_get(url: str) -> fabric_rest.Response:
    """GET a JSON body exactly as sent; the text is the response body, not az's re-rendering."""
    with tempfile.TemporaryDirectory(prefix='context-authoring-') as work:
        path = os.path.join(work, 'body.json')
        response = fabric_rest.request('GET', url, output_file=path)
        if os.path.exists(path):
            with open(path, 'rb') as handle:
                response.text = handle.read().decode('utf-8-sig', errors='replace')
        return response


def write_bytes(path: str, data: bytes) -> None:
    with open(path, 'wb') as handle:
        handle.write(data)


def emit(result: Dict[str, Any], code: int) -> int:
    sys.stdout.write(to_json(result) + '\n')
    sys.stdout.flush()
    return code


def run(args: argparse.Namespace) -> int:
    warnings: List[str] = []
    result: Dict[str, Any] = {'status': 'ok'}
    code = 0
    try:
        plan = ps_parse(read_text(args.approved))
        approved_hash = get_hash(canonical(plan), 64)
        target = os.path.abspath(args.output_path)
        folder = os.path.dirname(target)
        receipt = os.path.join(folder, 'settings-receipt.json')
        snapshot_path = os.path.join(folder, 'settings-before.json')
        base = etag = None
        if args.save:
            base = data_agent_base(args.data_agent_url, args.api_host)
            try:
                read = fabric_get(f'{base}/staging/settings')
            except fabric_rest.RestError as exc:
                if exc.status is None:
                    raise
                raise PSError(f'GET staging/settings returned HTTP {exc.status}.') from None
            if read.status != 200:
                raise PSError(f'GET staging/settings returned HTTP {read.status}.')
            settings_text, etag = read.text, read.etag
            if os.path.exists(receipt):
                done = ps_parse(read_text(receipt))
                for field in ('target', 'approved_sha256', 'payload_sha256'):
                    if not ps_truthy(_prop(done, field)):
                        raise PSError('Legacy or incomplete save receipt is not target/plan bound; review current '
                                      'state and use a separate working folder for a newly approved save.')
                if not ps_eq(ps_get(done, 'target'), base):
                    raise PSError('The save receipt belongs to a different target; use a separate working folder.')
                if ps_eq(ps_get(done, 'approved_sha256'), approved_hash):
                    return replay(done, snapshot_path, settings_text, plan, target)
        else:
            if not args.settings:
                raise PSError('Pass --settings (a fresh staging settings read), or --save.')
            settings_text = read_text(args.settings)
            probe = node_parse(settings_text)
            if isinstance(probe, dict) and _node_truthy(probe.get('target')) and _node_truthy(probe.get('settings')):
                settings_text = node_json(probe['settings'])
        composed = merge_settings(settings_text, plan, warnings)
        if args.review_settings:
            # Changes made since the review outside the approved review items are merged (kept as read now) and reported.
            approved_ids = CIMap()
            for b in composed.added + composed.replaced:
                approved_ids[ps_str(ps_get(b, 'id'))] = True
            for id_ in composed.removed:
                approved_ids[id_] = True
            then, now = version_map(read_text(args.review_settings)), version_map(settings_text)
            keys: List[str] = []
            seen = set()
            for k in sorted(then.keys() + now.keys(), key=culture_key):
                if k.lower() not in seen:
                    seen.add(k.lower())
                    keys.append(k)
            rebased = [k for k in keys if k not in approved_ids and not ps_eq(then.get(k), now.get(k))]
            if rebased:
                result['rebased'] = rebased
                warnings.append('Changed outside the approved review items since your review, kept as read now: '
                                f"{', '.join(rebased)}.")
        data = node_json(composed.payload).encode('utf-8')
        os.makedirs(folder, exist_ok=True)
        write_bytes(target, data)
        payload_hash = get_hash(data.decode('utf-8'), 64)
        result.update(payload=target, payload_sha256=payload_hash, bytes=len(data), changes=composed.summary)

        if args.verify_after:
            # Offline check of a settings read taken after the write.
            problems = test_read_back(settings_text, read_text(args.verify_after), composed)
            result['readback'] = readback_value(problems)
            if problems:
                warnings.append('Post-save verification differs from the approved changes.')
        if args.save:
            write_bytes(snapshot_path, utf8(settings_text))
            headers = {'Content-Type': 'application/json; charset=utf-8'}
            if etag:
                headers['If-Match'] = etag
            write = None
            try:
                write = fabric_rest.request('PATCH', f'{base}/staging/settings', body=data, headers=headers)
            except fabric_rest.RestError as exc:
                if exc.status is None:
                    raise
                result['status'] = 'stopped'
                result['http'] = exc.status
                if exc.status == 412:
                    result['error'] = ('Staging settings changed between the read and the write (412). Re-read, '
                                       'recompose, and get fresh approval if an approved review item changed.')
                else:
                    detail = exc.body if isinstance(exc.body, str) else (
                        json.dumps(exc.body, ensure_ascii=False) if exc.body is not None else str(exc))
                    result['error'] = detail[:1500]
                code = 1
            if write is not None:
                result['saved'] = 'yes'
                verify_save(result, warnings, base, write.status, composed, settings_text, folder, receipt,
                            approved_hash, payload_hash)
        if warnings and code == 0:
            result['status'] = 'warnings'
            result['warnings'] = warnings
            code = 3
    except Exception as exc:  # the helper reports every failure as one JSON object
        result['status'] = 'stopped'
        result['error'] = str(exc)
        if os.environ.get('CONTEXT_AUTHORING_DEBUG'):
            result['at'] = traceback.format_exc()
        code = 1
    return emit(result, code)


def pending_validation(text: str, composed: Composed) -> bool:
    stored = blueprint_map(ps_parse(text))
    for b in composed.added + composed.replaced:
        id_ = ps_str(ps_get(b, 'id'))
        state = _prop(stored[id_][1], 'state') if id_ in stored else None
        if isinstance(state, str) and state.lower() == 'validating':
            return True
    return False


def read_after(base: str) -> Any:
    try:
        after = fabric_get(f'{base}/staging/settings')
        return after, after.status
    except fabric_rest.RestError as exc:
        if exc.status is None:
            raise
        return None, exc.status


def verify_save(result: Dict[str, Any], warnings: List[str], base: str, http: int, composed: Composed,
                settings_text: str, folder: str, receipt: str, approved_hash: str, payload_hash: str) -> None:
    try:
        after, after_status = read_after(base)
        polls = 0
        while (after is not None and after_status == 200 and polls < VALIDATION_POLLS
               and pending_validation(after.text, composed)):
            polls += 1
            time.sleep(VALIDATION_POLL_SECONDS)
            after, after_status = read_after(base)
        if after is None or after_status != 200:
            # The write succeeded; an error body is not evidence that anything is missing.
            result['saved'] = 'yes'
            result['readback'] = 'unverified'
            result['readback_http'] = after_status
            warnings.append(f'Saved, but the post-save read returned HTTP {after_status}, so verification is '
                            'incomplete. Re-read staging settings before publishing; do not restore from '
                            'settings-before.json on this basis.')
            return
        problems = test_read_back(settings_text, after.text, composed)
        write_bytes(os.path.join(folder, 'settings-after.json'), utf8(after.text))
        result['saved'] = 'yes'
        result['readback'] = readback_value(problems)
        if problems:
            # No success receipt: a rerun must not treat this payload as done.
            warnings.append('Post-save verification differs from the approved changes; do not publish. The '
                            'pre-write snapshot is settings-before.json.')
            if any(p.startswith('state ') for p in problems):
                warnings.append('A saved template is not in state valid: fix it from its validationError, or '
                                're-read until validation finishes, before publishing.')
        else:
            now = _dt.datetime.now(_dt.timezone.utc)
            stamp = now.strftime('%Y-%m-%dT%H:%M:%S') + f'.{now.microsecond:06d}0+00:00'
            doc = {'target': base, 'approved_sha256': approved_hash, 'payload_sha256': payload_hash,
                   'at': stamp, 'http': http, 'readback': 'verified'}
            write_bytes(receipt, (to_json(doc, indent=2) + '\n').encode('utf-8'))
    except Exception as exc:
        # The write already succeeded; a verification failure must not report the save as stopped.
        result['readback'] = 'unverified'
        result['readback_error'] = str(exc)
        warnings.append(f'Saved, but post-save verification could not complete ({exc}). Re-read staging settings '
                        'before publishing; do not restore from settings-before.json on this basis.')


def version_map(text: str) -> CIMap:
    found = CIMap()
    d = ps_parse(text)
    if ps_has(d, 'target') and ps_has(d, 'settings'):
        d = ps_get(d, 'settings')
    blueprints = blueprint_map(d)
    for id_ in blueprints.keys():
        found[id_] = blueprint_hash(blueprints[id_][0])
    found['@aiInstructions'] = get_hash(canonical(ps_str(_prop(d, 'aiInstructions'))))
    return found


def replay(done: Any, snapshot_path: str, settings_text: str, plan: Any, target: str) -> int:
    original_text = read_text(snapshot_path)
    original = merge_settings(original_text, plan, [])
    original_json = node_json(original.payload)
    if not ps_eq(get_hash(original_json, 64), ps_get(done, 'payload_sha256')):
        raise PSError('The save receipt does not match the original payload; review current state before retrying.')
    problems = test_read_back(original_text, settings_text, original)
    if problems:
        raise PSError(f"The save receipt no longer matches current state: {'; '.join(problems)}. Review the changes "
                      'before retrying; use a new operation folder for a newly approved save.')
    written, fresh = ps_parse(original_json), ps_parse(settings_text)
    known = blueprint_map(written)
    since = [id_ for id_ in blueprint_map(fresh).keys() if id_ not in known]
    fresh_exp = _prop(fresh, 'experimental')
    if ps_truthy(fresh_exp) and isinstance(fresh_exp, dict):
        written_exp = ps_get(written, 'experimental')
        since += [f'experimental.{name}' for name in fresh_exp if not ps_has(written_exp, name)]
    write_bytes(target, original_json.encode('utf-8'))
    out: Dict[str, Any] = {'status': 'ok', 'saved': 'already (receipt)', 'readback': 'verified', 'payload': target,
                           'payload_sha256': ps_get(done, 'payload_sha256')}
    if since:
        out['status'] = 'warnings'
        out['added_since_save'] = sorted(since, key=culture_key)
        out['warnings'] = ['Added outside the approved review items since your save, not in the saved payload: '
                           f"{', '.join(out['added_since_save'])}."]
    return emit(out, 3 if since else 0)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog='compose_data_agent_settings.py', description=__doc__,
        epilog=f'Example:\n  {EXAMPLE}', formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    parser.add_argument('--settings', help='A fresh staging settings read (or inspect snapshot).')
    parser.add_argument('--review-settings', help='The settings read the review was built on.')
    parser.add_argument('--verify-after', help='A settings read taken after the write, verified offline.')
    parser.add_argument('--approved', required=True, help='approved.json with the approved plan.')
    parser.add_argument('--output-path', required=True, help='Where to write the payload JSON.')
    parser.add_argument('--save', action='store_true', help='Read, PATCH staging settings once, and verify.')
    parser.add_argument('--data-agent-url', help='Data Agent portal URL (required with --save).')
    parser.add_argument('--api-host', help='Fabric REST API host; must match the portal URL.')
    return run(parser.parse_args(argv))


if __name__ == '__main__':
    sys.exit(main())
