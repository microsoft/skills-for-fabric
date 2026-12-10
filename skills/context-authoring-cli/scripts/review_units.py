"""Hash review items and write the review file, rewriting only the items that changed.

Offline. Reads candidates from --candidates (a folder, or files): templates.json (query_blueprint array),
topics.json ({id,title,summary,keywords,body} array), one file per item (<id>.template.json, <id>.topic.json), and
deletes.json ([{type, id}], type template or topic, read from the snapshot). Each candidate is one review item.
--evidence names a folder of Markdown files, one per item (<type>_<id>.md: validation outcomes, result samples,
claim evidence), appended to that item's section. Evidence changes refresh only the affected item without changing
its authored or stored version.

An item's draft version is the SHA-256 hash of its canonical JSON (keys sorted, compact). Its stored version is the
hash of the stored item in --snapshot, or "new". --snapshot takes inspect_context.py's snapshot.json, or for
local Data Agent input the same envelope: {"target": "data-agent", "settings": <staging settings object>,
"datasources": [...]}; raw settings alone are not a snapshot. The review version covers every item's
draft, stored version, and supplied evidence; a deletion's draft version binds its stored version. Writes
<output-path>/units.json and <output-path>/review.md (one section per item, complete content); on a rerun only items
whose draft, stored version, or evidence changed are rewritten and marked, and the revision is logged at the top.

Prints one compact JSON object of counts and paths. Topic reviews also return topic_versions with each id, action,
hash (draft version), and base (stored version). Exit 0 clean, 3 warnings, 1 stopped.

Versions are byte-compatible with the earlier PowerShell helper: canonical JSON follows its ConvertFrom-Json
value model (culture-ordered keys, .NET number formatting), except that strings stay raw: ISO-looking text is
never coerced to a date, so an unchanged re-save keeps it byte for byte.
"""

from __future__ import annotations

import argparse
import decimal
import hashlib
import json
import math
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

EXAMPLE = ('python3 "<skill-dir>/scripts/review_units.py" --candidates ./candidates '
           '--snapshot ./context-work/semantic-model-<id>/snapshot.json --output-path ./review')

HOST_OWNED = {k.lower() for k in ('origin', 'compiled', 'created_at', 'updated_at', 'eTag', 'isValid',
                                  'sizeBytes', 'errors', 'fileId', 'rawContent')}
TOPIC_FIELDS = ('id', 'title', 'summary', 'keywords', 'body')


# ---------------------------------------------------------------------------------------------------------------
# PowerShell value model. Versions are hashes over PowerShell's ConvertFrom-Json values, so these helpers reproduce
# that model: key order follows en-US culture collation, numbers use .NET formatting, and property names are
# case-insensitive. Unlike ConvertFrom-Json, date-like strings stay strings, so their exact text is preserved.
# ---------------------------------------------------------------------------------------------------------------

class PSError(Exception):
    pass


def _ps_values(value: Any) -> Any:
    if isinstance(value, list):
        return [_ps_values(v) for v in value]
    if isinstance(value, dict):
        return {k: _ps_values(v) for k, v in value.items()}
    return value


def ps_parse(text: str) -> Any:
    """Parse JSON into the values ConvertFrom-Json yields; strings stay raw, never coerced to dates."""
    try:
        return _ps_values(json.loads(text))
    except ValueError as exc:
        raise PSError(f'Conversion from JSON failed with error: {exc}') from None


def read_text(path: str) -> str:
    """Get-Content -Raw -Encoding UTF8: BOM dropped, line endings kept."""
    try:
        with open(path, 'r', encoding='utf-8-sig', newline='') as handle:
            return handle.read()
    except FileNotFoundError:
        raise PSError(f"Cannot find path '{os.path.abspath(path)}' because it does not exist.") from None


def ps_has(obj: Any, name: str) -> bool:
    return isinstance(obj, dict) and any(k.lower() == name.lower() for k in obj)


def ps_get(obj: Any, name: str) -> Any:
    """Property access under Set-StrictMode -Version Latest: names are case-insensitive, missing ones throw."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        if name in obj:
            return obj[name]
        for key, value in obj.items():
            if key.lower() == name.lower():
                return value
    raise PSError(f"The property '{name}' cannot be found on this object. Verify that the property exists.")


def ps_list(value: Any) -> List[Any]:
    """@(value)."""
    return list(value) if isinstance(value, list) else [value]


def dotnet_double(value: float) -> str:
    """double.ToString('R', InvariantCulture) on .NET Core 3.0+."""
    if value == 0:
        return '-0' if math.copysign(1.0, value) < 0 else '0'
    if math.isnan(value):
        return 'NaN'
    if math.isinf(value):
        return 'Infinity' if value > 0 else '-Infinity'
    sign, digit_tuple, exponent = decimal.Decimal(repr(value)).normalize().as_tuple()
    digits = ''.join(map(str, digit_tuple))
    scale = len(digits) + exponent
    prefix = '-' if sign else ''
    if scale > 17 or scale < -3:
        mantissa = digits[0] + ('.' + digits[1:] if len(digits) > 1 else '')
        power = scale - 1
        return f"{prefix}{mantissa}E{'+' if power >= 0 else '-'}{abs(power):02d}"
    if scale <= 0:
        return f"{prefix}0.{'0' * -scale}{digits}"
    if scale >= len(digits):
        return prefix + digits + '0' * (scale - len(digits))
    return f"{prefix}{digits[:scale]}.{digits[scale:]}"


def ps_str(value: Any) -> str:
    """[string]$value and "$value" (invariant culture; arrays joined by spaces)."""
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'True' if value else 'False'
    if isinstance(value, float):
        return dotnet_double(value)
    if isinstance(value, list):
        return ' '.join(ps_str(v) for v in value)
    if isinstance(value, dict):
        return '@{' + '; '.join(f'{k}={ps_str(v)}' for k, v in value.items()) + '}'
    return str(value)


def ps_truthy(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, (bool, int, float, str)):
        return bool(value)
    if isinstance(value, list):
        return len(value) > 1 or (len(value) == 1 and ps_truthy(value[0]))
    return True


def ps_eq(left: Any, right: Any) -> bool:
    """-eq for scalars: strings compare case-insensitively."""
    if isinstance(left, str) and right is not None and not isinstance(right, str):
        right = ps_str(right)
    if isinstance(left, str) and isinstance(right, str):
        return left.lower() == right.lower()
    return left == right


# en-US culture collation (ICU root order for ASCII), as Sort-Object uses it.
_PRIMARY: Dict[str, int] = {c: i for i, c in enumerate('\t\n\x0b\x0c\r _-,;:!?.\'"()[]{}@*/\\&#%`^+<=>|~$0123456789')}
_PRIMARY.update({c: 100 + i for i, c in enumerate('abcdefghijklmnopqrstuvwxyz')})


def culture_key(text: str, case_sensitive: bool = False) -> Tuple[Any, ...]:
    """Sort key: primary weights first, then (case-sensitive only) lowercase before uppercase.

    Other control characters are ignorable; non-ASCII characters fall back to code point order.
    """
    primary, tertiary = [], []
    for c in text:
        code = ord(c)
        if (code < 0x20 and c not in _PRIMARY) or code == 0x7F:
            continue
        upper = 'A' <= c <= 'Z'
        primary.append(_PRIMARY.get(c.lower() if upper else c, 1000 + code))
        tertiary.append(1 if upper else 0)
    return (tuple(primary), tuple(tertiary)) if case_sensitive else (tuple(primary),)


def _net_quote(text: str) -> str:
    """Newtonsoft string escaping, as ConvertTo-Json writes strings."""
    out = ['"']
    for c in text:
        if c == '"':
            out.append('\\"')
        elif c == '\\':
            out.append('\\\\')
        elif c in '\n\r\t\f\b':
            out.append({'\n': '\\n', '\r': '\\r', '\t': '\\t', '\f': '\\f', '\b': '\\b'}[c])
        elif ord(c) < 0x20 or c in '\u0085\u2028\u2029':
            out.append(f'\\u{ord(c):04x}')
        else:
            out.append(c)
    out.append('"')
    return ''.join(out)


def to_json(value: Any, indent: Optional[int] = None, _level: int = 0) -> str:
    """ConvertTo-Json (Newtonsoft) serialization; compact when indent is None. Line endings are LF."""
    if value is None:
        return 'null'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        text = dotnet_double(value)
        return text if any(c in text for c in '.EeNI') else text + '.0'
    if isinstance(value, str):
        return _net_quote(value)
    if isinstance(value, dict):
        items = [(_net_quote(str(k)), v) for k, v in value.items()]
        if not items:
            return '{}'
        if indent is None:
            return '{' + ','.join(f'{k}:{to_json(v)}' for k, v in items) + '}'
        pad, inner = ' ' * (indent * _level), ' ' * (indent * (_level + 1))
        return '{\n' + ',\n'.join(f'{inner}{k}: {to_json(v, indent, _level + 1)}' for k, v in items) + f'\n{pad}}}'
    if isinstance(value, (list, tuple)):
        if not value:
            return '[]'
        if indent is None:
            return '[' + ','.join(to_json(v) for v in value) + ']'
        pad, inner = ' ' * (indent * _level), ' ' * (indent * (_level + 1))
        return '[\n' + ',\n'.join(inner + to_json(v, indent, _level + 1) for v in value) + f'\n{pad}]'
    return _net_quote(str(value))


def canonical(value: Any) -> str:
    """Canonical JSON: keys in case-sensitive culture order, compact, .NET scalar formatting."""
    if value is None:
        return 'null'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, str):
        return _net_quote(value)
    if isinstance(value, dict):
        keys = sorted((str(k) for k in value), key=lambda k: culture_key(k, True))
        return '{' + ','.join(_net_quote(k) + ':' + canonical(value[k]) for k in keys) + '}'
    if isinstance(value, (list, tuple)):
        return '[' + ','.join(canonical(v) for v in value) + ']'
    if isinstance(value, float):
        return dotnet_double(value)
    return str(value)


def utf8(text: str) -> bytes:
    """Encoding.UTF8.GetBytes: lone surrogates become U+FFFD."""
    return text.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'replace').encode('utf-8')


def get_hash(text: str, length: int = 16) -> str:
    return hashlib.sha256(utf8(text)).hexdigest()[:length]


def remove_host_owned(item: Any) -> Any:
    if not isinstance(item, dict):
        return item
    return {k: v for k, v in item.items() if k.lower() not in HOST_OWNED}


def alias_problems(blueprint: Any) -> List[str]:
    """JSON paths of enum `aliases` that are present but not a list of non-empty strings."""
    problems: List[str] = []

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                here = f'{path}.{k}' if path else k
                if k == 'allowed_values' and isinstance(v, list):
                    for i, entry in enumerate(v):
                        if isinstance(entry, dict) and 'aliases' in entry:
                            aliases = entry['aliases']
                            if not isinstance(aliases, list):
                                problems.append(f'{here}[{i}].aliases')
                            else:
                                problems.extend(f'{here}[{i}].aliases[{j}]' for j, a in enumerate(aliases)
                                                if not isinstance(a, str) or not a.strip())
                walk(v, here)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f'{path}[{i}]')

    walk(blueprint, '')
    return problems


def check_aliases(blueprint: Any) -> None:
    bad = alias_problems(blueprint)
    if bad:
        raise PSError(f"Template '{ps_str(ps_get(blueprint, 'id'))}': enum aliases must be omitted or a list of "
                      f"non-empty strings: {', '.join(bad)}")


def write_text(path: str, text: str) -> None:
    with open(path, 'w', encoding='utf-8', newline='') as handle:
        handle.write(text)


# ---------------------------------------------------------------------------------------------------------------
# Review
# ---------------------------------------------------------------------------------------------------------------

class Unit:
    def __init__(self, key: str, type_: str, id_: str, content: Any, delete: bool = False) -> None:
        self.key, self.type, self.id, self.content, self.delete = key, type_, id_, content, delete


def _topic(item: Any) -> Dict[str, Any]:
    return {f: ps_get(item, f) for f in TOPIC_FIELDS if ps_has(item, f)}


def _read_array(path: str) -> List[Any]:
    doc = ps_parse(read_text(path))
    if isinstance(doc, list) and len(doc) == 1:
        doc = doc[0]  # ConvertFrom-Json unrolls a one-element array
    if doc is None or doc == []:
        return []
    if isinstance(doc, list):
        return doc
    if ps_has(doc, 'value'):
        return ps_list(ps_get(doc, 'value'))
    return [doc]


def stored_bases(path: Optional[str], warnings: List[str], stored: Dict[str, Any]) -> Dict[str, str]:
    bases: Dict[str, str] = {}
    if not path:
        return bases
    if not os.path.exists(path):
        warnings.append(f'Snapshot not found: {path}; every item is treated as new.')
        return bases
    snap = ps_parse(read_text(path))
    target = ps_get(snap, 'target')
    if ps_eq(target, 'semantic-model'):
        for t in ps_list(ps_get(snap, 'topics')):
            if not ps_has(t, 'id'):
                continue
            topic = _topic(t)
            key = f"topic:{ps_str(ps_get(t, 'id'))}".lower()
            bases[key] = get_hash(canonical(topic))
            stored[key] = topic
    elif ps_eq(target, 'data-agent'):
        settings = ps_get(snap, 'settings')
        exp = ps_get(settings, 'experimental') if ps_has(settings, 'experimental') else None
        records = ps_list(ps_get(exp, 'blueprints')) if ps_truthy(exp) and ps_has(exp, 'blueprints') else []
        for record in records:
            source = ps_get(record, 'source') if ps_has(record, 'source') else None
            if not isinstance(source, str):
                continue
            try:
                bp = ps_parse(source)
            except PSError:
                continue
            if ps_has(bp, 'id'):
                key = f"template:{ps_str(ps_get(bp, 'id'))}".lower()
                bases[key] = get_hash(canonical(remove_host_owned(bp)))
                stored[key] = remove_host_owned(bp)
    return bases


def collect_units(paths: List[str], warnings: List[str], stored: Dict[str, Any]) -> List[Unit]:
    files: List[str] = []
    for p in paths:
        if os.path.isdir(p):
            names = sorted((n for n in os.listdir(p) if n.lower().endswith('.json')
                            and os.path.isfile(os.path.join(p, n))), key=lambda n: (n.lower(), n))
            files.extend(os.path.join(p, n) for n in names)
        elif os.path.exists(p):
            files.append(p)
        else:
            raise PSError(f'Candidates not found: {p}')
    units: List[Unit] = []
    for f in files:
        name = os.path.basename(f)
        # One item per file, or a file whose name doesn't say its type: recognize the content's shape.
        if re.search(r'\.template\.json$', name, re.I):
            name = 'templates.json'
        elif re.search(r'\.topic\.json$', name, re.I):
            name = 'topics.json'
        elif not re.match(r'^(templates|topics|deletes)\.json$', name, re.I):
            items = _read_array(f)
            if items and all(ps_has(i, 'kind') and ps_eq(ps_get(i, 'kind'), 'query_blueprint') for i in items):
                name = 'templates.json'
            elif items and all(ps_has(i, 'id') and ps_has(i, 'body') for i in items):
                name = 'topics.json'
            else:
                warnings.append(f'Skipped {os.path.basename(f)}: not a template, topic, or deletes file.')
                continue
        kind = name.lower()
        if kind == 'templates.json':
            for bp in _read_array(f):
                bp = remove_host_owned(bp)
                check_aliases(bp)
                id_ = ps_str(ps_get(bp, 'id'))
                units.append(Unit(f'template:{id_}', 'template', id_, bp))
        elif kind == 'topics.json':
            for t in _read_array(f):
                topic = _topic(t)
                id_ = ps_str(ps_get(t, 'id'))
                units.append(Unit(f'topic:{id_}', 'topic', id_, topic))
        else:
            for d in _read_array(f):
                type_, id_ = ps_str(ps_get(d, 'type')), ps_str(ps_get(d, 'id'))
                key = f'{type_}:{id_}'
                if key.lower() not in stored:
                    raise PSError(f"Delete of {key}, which the snapshot doesn't hold.")
                units.append(Unit(key, type_, id_, stored[key.lower()], delete=True))
    if not units:
        raise PSError('No review items found. Pass templates.json (query_blueprint array), topics.json '
                      '({id,title,summary,keywords,body} array), one file per item named <id>.template.json or '
                      '<id>.topic.json, or deletes.json.')
    seen: Dict[str, List[str]] = {}
    for u in units:
        seen.setdefault(u.key.lower(), []).append(u.key)
    dupes = [keys[0] for keys in seen.values() if len(keys) > 1]
    if dupes:
        raise PSError(f"Duplicate review item IDs: {', '.join(dupes)}")
    return units


def section(unit: Unit, hash_: str, base: str, changed: bool, action: str, evidence: str,
            moved: str = '') -> str:
    lines = [f"## {unit.type}: {unit.id}{' (changed in this revision)' if changed else ''}", '',
             f'Action: {action}. Draft version `{hash_}`; stored version `{base}`.', '']
    if moved:
        now = 'deleted' if moved.lower() == 'new' else f'`{moved}`'
        lines += [f'**Warning:** changed by someone else since your last review: the stored version is now '
                  f'{now}, not `{base}`.' if moved.lower() != base.lower() else
                  '**Warning:** changed by someone else since your last review.', '']
    c = unit.content
    if unit.type.lower() == 'template':
        if ps_has(c, 'description'):
            lines += [f"**Description:** {ps_str(ps_get(c, 'description'))}", '']
        queries = ps_list(ps_get(c, 'queries')) if ps_has(c, 'queries') else []
        for q in queries:
            source_id = ps_get(q, 'data_source') if ps_has(q, 'data_source') else None
            src = None
            if ps_truthy(source_id):
                src = next((s for s in ps_list(ps_get(c, 'data_sources')) if ps_eq(ps_get(s, 'id'), source_id)), None)
            elif len(ps_list(ps_get(c, 'data_sources'))) == 1:
                src = ps_list(ps_get(c, 'data_sources'))[0]
            lang = ps_str(ps_get(src, 'dialect')) if src is not None and ps_has(src, 'dialect') else ''
            if lang.lower() == 'tsql':
                lang = 'sql'
            lines += [f"Query `{ps_str(ps_get(q, 'id'))}` ({ps_str(ps_get(q, 'role'))}):", '',
                      '```' + lang, ps_str(ps_get(q, 'body')), '```', '']
        lines += ['```json', to_json(c, indent=2), '```']
    elif unit.type.lower() == 'topic':
        for f in ('title', 'summary'):
            if ps_has(c, f):
                lines.append(f'**{f}**: {ps_str(ps_get(c, f))}')
        if ps_has(c, 'keywords'):
            lines.append(f"**keywords**: {', '.join(ps_str(k) for k in ps_list(ps_get(c, 'keywords')))}")
        lines += ['', '```markdown', ps_str(ps_get(c, 'body')), '```']
    if evidence:
        lines += ['**Evidence**', '', evidence]
    lines.append('')
    return '\n'.join(lines) + '\n'


def file_stem(key: str) -> str:
    # .NET regex replaces each UTF-16 code unit, so a supplementary character becomes two underscores.
    return ''.join(c if re.match(r'[A-Za-z0-9_.-]', c) else ('__' if ord(c) > 0xFFFF else '_') for c in key)


def review(candidates: List[str], snapshot: Optional[str], output_path: str, evidence_dir: Optional[str],
           warnings: List[str]) -> Dict[str, Any]:
    stored: Dict[str, Any] = {}
    bases = stored_bases(snapshot, warnings, stored)
    units = collect_units(candidates, warnings, stored)
    out = os.path.abspath(output_path)
    sections = os.path.join(out, 'units')
    os.makedirs(sections, exist_ok=True)
    index_path = os.path.join(out, 'units.json')
    previous: Dict[str, Tuple[str, str]] = {}
    # Authored-from versions: key -> (draft hash, base) in the previous revision.
    authored: Dict[str, Tuple[str, str]] = {}
    revision = 1
    if os.path.exists(index_path):
        old = ps_parse(read_text(index_path))
        revision = int(ps_get(old, 'revision') or 0) + 1
        for u in ps_list(ps_get(old, 'units')):
            basis = f"{ps_str(ps_get(u, 'hash'))}/{ps_str(ps_get(u, 'base'))}"
            if ps_has(u, 'evidence_hash') and ps_truthy(ps_get(u, 'evidence_hash')):
                basis += f"/{ps_str(ps_get(u, 'evidence_hash'))}"
            key = ps_str(ps_get(u, 'key'))
            previous[key.lower()] = (key, basis)
            authored[key.lower()] = (ps_str(ps_get(u, 'hash')), ps_str(ps_get(u, 'base')))
    index: List[Dict[str, Any]] = []
    counts = {'units': 0, 'new': 0, 'update': 0, 'delete': 0, 'same_as_stored': 0, 'changed': 0, 'unchanged': 0,
              'removed': 0}
    for u in units:
        base = bases.get(u.key.lower(), 'new')
        stored_now = base
        hash_ = get_hash(f'delete:{base}') if u.delete else get_hash(canonical(u.content))
        # A created or edited draft unchanged since the last revision keeps the stored version it was authored
        # from, so a stored change made meanwhile stays drift at composition rather than being rebased silently.
        # A deletion's version binds its stored version, so a stored change makes it a new draft, as before.
        prior_draft = authored.get(u.key.lower())
        if (not u.delete and prior_draft and prior_draft[1] and prior_draft[0].lower() == hash_.lower()
                and prior_draft[1].lower() != base.lower()):
            base = prior_draft[1]
        if u.delete:
            action = 'delete'
        elif base == 'new':
            action = 'create'
        elif base.lower() == hash_.lower():
            action = 'unchanged-from-stored'
        else:
            action = 'update'
        evidence_text = evidence_hash = ''
        if evidence_dir:
            ev = os.path.join(evidence_dir, file_stem(u.key) + '.md')
            if os.path.exists(ev):
                evidence_text = read_text(ev)
                evidence_hash = get_hash(evidence_text)
        basis = f'{hash_}/{base}' + (f'/{evidence_hash}' if evidence_hash else '')
        prior = previous.get(u.key.lower())
        changed = not (prior is not None and prior[1].lower() == basis.lower())
        # The stored version moved since the previous revision, whether or not the draft changed too.
        prior_base = prior_draft[1] if prior_draft else ''
        moved = stored_now if prior_base and prior_base.lower() != stored_now.lower() else ''
        changed = changed or bool(moved)
        path = os.path.join(sections, file_stem(u.key) + '.md')
        if changed or not os.path.exists(path):
            write_text(path, section(u, hash_, base, revision > 1, action, evidence_text, moved))
        counts['units'] += 1
        counts[{'create': 'new', 'update': 'update', 'delete': 'delete'}.get(action, 'same_as_stored')] += 1
        counts['changed' if changed else 'unchanged'] += 1
        index.append({'key': u.key, 'type': u.type, 'id': u.id, 'hash': hash_, 'base': base,
                      'evidence_hash': evidence_hash, 'action': action, 'section': path})
    current = {i['key'].lower() for i in index}
    removed = [key for low, (key, _) in previous.items() if low not in current]
    counts['removed'] = len(removed)
    bases_list = [f"{i['key']}={i['hash']}/{i['base']}" + (f"/{i['evidence_hash']}" if i['evidence_hash'] else '')
                  for i in index]
    review_hash = get_hash('\n'.join(sorted(bases_list, key=culture_key)))
    since = 'first revision' if revision == 1 else \
        f"{counts['changed']}; removed: {', '.join(removed) if removed else 'none'}"
    log = (f'# Review, revision {revision}\n\nReview version `{review_hash}`. {counts["units"]} review items: '
           f'{counts["new"]} new, {counts["update"]} updates, {counts["delete"]} deletions. '
           f'Changed since the last revision: {since}.\n\n')
    body = ''.join(read_text(i['section']) for i in index)
    review_path = os.path.join(out, 'review.md')
    write_text(review_path, log + body)
    write_text(index_path, to_json({'revision': revision, 'review_hash': review_hash, 'units': index}, indent=2) + '\n')
    result: Dict[str, Any] = {'revision': revision, 'review_hash': review_hash, 'counts': counts,
                              'review': review_path, 'units': index_path}
    topic_versions = [{'id': i['id'], 'action': i['action'], 'hash': i['hash'], 'base': i['base']}
                      for i in index if i['type'].lower() == 'topic']
    if topic_versions:
        result['topic_versions'] = topic_versions
    return result


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog='review_units.py', description=__doc__.split('\n\nVersions are')[0],
        epilog=f'Example:\n  {EXAMPLE}', formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    parser.add_argument('--candidates', required=True, nargs='+', action='extend', metavar='PATH',
                        help='Candidate folder or files (repeatable).')
    parser.add_argument('--snapshot', help='inspect_context.py snapshot.json for stored versions.')
    parser.add_argument('--output-path', required=True, help='Review folder for units.json, review.md, units/.')
    parser.add_argument('--evidence', help='Folder of <type>_<id>.md evidence files.')
    args = parser.parse_args(argv)

    warnings: List[str] = []
    result: Dict[str, Any] = {'status': 'ok'}
    code = 0
    try:
        result.update(review(args.candidates, args.snapshot, args.output_path, args.evidence, warnings))
        if warnings:
            result['status'] = 'warnings'
            result['warnings'] = warnings
            code = 3
    except Exception as exc:  # the helper reports every failure as one JSON object
        result = {'status': 'stopped', 'error': str(exc)}
        code = 1
    sys.stdout.write(to_json(result) + '\n')
    sys.stdout.flush()
    return code


if __name__ == '__main__':
    sys.exit(main())
