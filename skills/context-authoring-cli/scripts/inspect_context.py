#!/usr/bin/env python3
"""Read the AI context a semantic model or Data Agent already holds into a resumable work folder.

Read-only. For a semantic model it reads authored topics in full (every page) with usage,
invalid files, and ETags. For a Data Agent it reads staging settings, data sources, example-query
counts and, with --elements, each SQL data source's selected tables and columns with their
descriptions.

The snapshot goes to <work-folder>/<target>-<id>/snapshot.json and is reused while younger than
--max-age-minutes. Prints one compact JSON object: counts, survey flags, and paths. Exit 0 clean,
3 warnings, 1 stopped. Never starts a sign-in: every call goes through `az rest` with the current
Azure CLI login. Every Fabric call carries the telemetry header. Fabric and Power BI HTTPS portal
prefixes select the matching API host; app and www select production. An explicit --api-host must
match a supplied portal link. Invalid origins stop without a production fallback.

Examples:
  python3 inspect_context.py --model-url "https://app.powerbi.com/groups/<ws>/datasets/<id>"
  python3 inspect_context.py --data-agent-url "https://app.fabric.microsoft.com/groups/<ws>/aiskills/<id>" --elements
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fabric_rest  # noqa: E402

GUID = fabric_rest.GUID
LEAF_KINDS = ("Table", "View", "ExternalTable", "MaterializedView", "Column", "Measure")
_TIMESTAMP_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?)(?:\.(\d+))?(Z|[+-]\d{2}:?\d{2})?$", re.I)


def _int_range(low: int, high: int):
    def parse(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"invalid int value: {text!r}")
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return value
    return parse


def parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="inspect_context.py", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model-url")
    parser.add_argument("--workspace-id")
    parser.add_argument("--semantic-model-id")
    parser.add_argument("--data-agent-url")
    parser.add_argument("--data-agent-id")
    parser.add_argument("--api-host")
    parser.add_argument("--work-folder", default="context-work")
    parser.add_argument("--elements", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--max-age-minutes", type=_int_range(0, 1440), default=15)
    parser.add_argument("--max-elements", type=_int_range(1, 5000), default=2000)
    return parser.parse_args(argv)


def parse_timestamp(text: Any) -> datetime:
    """Parse an ISO 8601 timestamp independent of locale; a missing offset means local time."""
    match = _TIMESTAMP_RE.match(str(text).strip()) if text is not None else None
    if not match:
        raise ValueError(f"The snapshot timestamp '{text}' is not a valid ISO 8601 time.")
    base, fraction, zone = match.groups()
    value = datetime.fromisoformat(base.replace(" ", "T"))
    if fraction:
        value += timedelta(microseconds=int((fraction + "000000")[:6]))
    if not zone:
        return value.astimezone()
    if zone.upper() == "Z":
        return value.replace(tzinfo=timezone.utc)
    sign = 1 if zone[0] == "+" else -1
    digits = zone[1:].replace(":", "")
    offset = timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
    return value.replace(tzinfo=timezone(sign * offset))


def all_pages(url: str) -> Dict[str, Any]:
    items: List[Any] = []
    usage = None
    for page in fabric_rest.paged(url):
        if "value" in page:
            value = page["value"]
            items.extend(value if isinstance(value, list) else [value])
        if page.get("usage") is not None:
            usage = page["usage"]
    return {"items": items, "usage": usage}


def overlap_count(keys: List[Any]) -> int:
    seen = set()
    dupes = 0
    for key in keys:
        if not key:
            continue
        if key in seen:
            dupes += 1
        else:
            seen.add(key)
    return dupes


def _same(a: Any, b: Any) -> bool:
    return str(a or "").lower() == str(b or "").lower()


def context_base(host: str, workspace: str, model: str) -> str:
    return f"https://{host}/v1/fabricaihub/__private/context/workspaces/{workspace}/items/{model}"


def read_snapshot(path: str, args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    if args.refresh or not os.path.isfile(path):
        return None
    snap = fabric_rest.read_json(path)
    if not _same(snap.get("workspace_id"), args.workspace_id) or not _same(snap.get("api_host"), args.api_host):
        return None
    if snap.get("target") == "semantic-model" and not _same(
            snap.get("context_base"), context_base(args.api_host, args.workspace_id, args.semantic_model_id)):
        return None
    age = (datetime.now(timezone.utc) - parse_timestamp(snap.get("fetched_at"))).total_seconds() / 60
    if age > args.max_age_minutes:
        return None
    # A snapshot read without elements can't serve a request for them.
    if args.elements and not snap.get("elements_read"):
        return None
    return snap


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def semantic_model_snapshot(ws: str, model: str, host: str) -> Dict[str, Any]:
    base = context_base(host, ws, model)
    topics = all_pages(f"{base}/topics?detail=full")
    return {
        "target": "semantic-model", "workspace_id": ws, "item_id": model, "api_host": host,
        "context_base": base, "fetched_at": now_iso(),
        "topics": topics["items"], "topics_usage": topics["usage"],
    }


def element_tree(ds_base: str, max_elements: int, warnings: List[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    queue = deque([{"id": None, "path": ""}])
    while queue and len(out) < max_elements:
        node = queue.popleft()
        url = f"{ds_base}/elements"
        if node["id"]:
            url += "?rootId=" + urllib.parse.quote(str(node["id"]), safe="")
        for e in all_pages(url)["items"]:
            name = "" if e.get("displayName") is None else str(e["displayName"])
            path = f"{node['path']}/{name}" if node["path"] else name
            kind = "" if e.get("type") is None else str(e["type"])
            selected = bool(e.get("isSelected"))
            leaf_kind = kind in LEAF_KINDS
            if leaf_kind and selected:
                out.append({
                    "id": e.get("id"), "path": path, "type": kind, "state": e.get("state"),
                    "dataType": e.get("dataType"), "description": e.get("description"),
                })
            if e.get("hasSubElements") and (not leaf_kind or (selected and kind != "Column")):
                queue.append({"id": e.get("id"), "path": path})
    if len(out) >= max_elements:
        warnings.append(f"Element tree truncated at {max_elements} elements.")
    return out


def data_agent_snapshot(ws: str, agent: str, host: str, args: argparse.Namespace,
                        warnings: List[str]) -> Dict[str, Any]:
    base = f"https://{host}/v1/workspaces/{ws}/dataAgents/{agent}"
    settings = fabric_rest.get(f"{base}/staging/settings")
    sources = all_pages(f"{base}/staging/datasources")["items"]
    datasources = []
    for source in sources:
        entry: Dict[str, Any] = {"datasource": source, "fewshots": None, "elements": None}
        source_id = source.get("id") if isinstance(source, dict) else None
        ds_base = f"{base}/staging/datasources/{source_id}"
        try:
            entry["fewshots"] = all_pages(f"{ds_base}/fewshots")["items"]
        except Exception as exc:  # noqa: BLE001 - recorded as a warning, as the snapshot stays usable
            warnings.append(f"Example queries unreadable for data source {source_id}: {exc}")
        kind = source.get("fabricItemType") if "fabricItemType" in source else source.get("type")
        kind = "" if kind is None else str(kind)
        if args.elements and re.search(r"Warehouse|Lakehouse|SQL|Mirrored", kind, re.I):
            try:
                entry["elements"] = element_tree(ds_base, args.max_elements, warnings)
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Elements unreadable for data source {source_id}: {exc}")
        datasources.append(entry)
    return {
        "target": "data-agent", "workspace_id": ws, "item_id": agent, "api_host": host,
        "fetched_at": now_iso(), "settings_etag": settings.etag or "", "elements_read": bool(args.elements),
        "settings": settings.body, "datasources": datasources,
    }


def summarize(snap: Dict[str, Any]) -> Dict[str, Any]:
    if snap.get("target") == "semantic-model":
        topics = [t for t in (snap.get("topics") or []) if t is not None]
        invalid = sum(1 for t in topics if isinstance(t, dict) and "isValid" in t and not t["isValid"])
        ids = [str(t["id"]) for t in topics if isinstance(t, dict) and "id" in t]
        return {
            "counts": {"topics": len(topics)},
            "flags": {"invalid": invalid, "overlap": overlap_count(ids),
                      "capacity": {"topics_usage": snap.get("topics_usage")}},
        }
    settings = snap.get("settings") if isinstance(snap.get("settings"), dict) else {}
    exp = settings.get("experimental")
    exp = exp if isinstance(exp, dict) else None
    blueprints = list((exp or {}).get("blueprints") or [])
    legacy = list((exp or {}).get("templates") or [])
    tools = [b["toolName"] for b in blueprints + legacy if isinstance(b, dict) and "toolName" in b]
    sources = snap.get("datasources") or []
    elements = [e for s in sources for e in (s.get("elements") or [])]
    instructions = settings.get("aiInstructions")
    return {
        "counts": {
            "blueprints": len(blueprints), "legacy_templates": len(legacy), "datasources": len(sources),
            "example_queries": sum(len(s.get("fewshots") or []) for s in sources),
            "elements": len(elements),
            "agent_instruction_chars": len("" if instructions is None else str(instructions)),
        },
        "flags": {
            "experimental_missing": exp is None,
            "blank_descriptions": sum(1 for e in elements if not e.get("description")),
            "stale_elements": sum(1 for e in elements if e.get("state") and e.get("state") != "Available"),
            "overlap": overlap_count(tools),
            "capacity": f"{len(blueprints)}/64",
        },
    }


def inspect(args: argparse.Namespace, result: Dict[str, Any]) -> int:
    warnings: List[str] = []
    link = args.data_agent_url or args.model_url
    args.api_host = fabric_rest.resolve_api_host(link, args.api_host)

    if args.data_agent_url or args.data_agent_id:
        match = re.search(rf"/groups/({GUID})/aiskills/({GUID})", args.data_agent_url or "", re.I)
        if match:
            args.workspace_id, args.data_agent_id = match.groups()
        if not args.workspace_id or not args.data_agent_id:
            raise ValueError("Pass --data-agent-url, or --workspace-id with --data-agent-id.")
        target, item_id = "data-agent", args.data_agent_id
    else:
        model_url = args.model_url or ""
        model = re.search(rf"/groups/({GUID})/(?:datasets|semanticmodels)/({GUID})", model_url, re.I)
        report = re.search(rf"/groups/({GUID})/reports/({GUID})", model_url, re.I)
        if model:
            args.workspace_id, args.semantic_model_id = model.groups()
        elif report:
            report_ws, report_id = report.groups()
            url = (f"https://{fabric_rest.powerbi_host(args.api_host)}/v1.0/myorg/groups/"
                   f"{report_ws}/reports/{report_id}")
            body = fabric_rest.get(url, resource=fabric_rest.POWERBI_RESOURCE, fabric=False).body or {}
            args.semantic_model_id = "" if body.get("datasetId") is None else str(body["datasetId"])
            if body.get("datasetWorkspaceId"):
                args.workspace_id = str(body["datasetWorkspaceId"])
            result["report_id"] = report_id
        if not args.semantic_model_id:
            raise ValueError("Pass --model-url (a model or report link), or --semantic-model-id.")
        if not fabric_rest.GUID_RE.match(args.workspace_id or "") or not fabric_rest.GUID_RE.match(args.semantic_model_id):
            raise ValueError("Resolve the model-owning workspace and model GUIDs; pass --workspace-id with "
                             "--semantic-model-id, or a model link. A report workspace is not a model-workspace fallback.")
        target, item_id = "semantic-model", args.semantic_model_id

    snap_path = os.path.abspath(os.path.join(args.work_folder, f"{target}-{item_id}", "snapshot.json"))
    snap = read_snapshot(snap_path, args)
    reused = snap is not None
    if snap is None:
        if target == "data-agent":
            snap = data_agent_snapshot(args.workspace_id, item_id, args.api_host, args, warnings)
        else:
            snap = semantic_model_snapshot(args.workspace_id, item_id, args.api_host)
        fabric_rest.write_json(snap_path, snap)
    summary = summarize(snap)
    result.update({
        "target": target, "workspace_id": snap.get("workspace_id"), "item_id": snap.get("item_id"),
        "api_host": snap.get("api_host"), "reused": reused, "fetched_at": snap.get("fetched_at"),
        "counts": summary["counts"], "flags": summary["flags"], "snapshot": snap_path,
    })
    if warnings:
        result["status"] = "warnings"
        result["warnings"] = warnings
        return 3
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    result: Dict[str, Any] = {"status": "ok"}
    try:
        code = inspect(args, result)
    except Exception as exc:  # noqa: BLE001 - every failure is reported in the JSON contract
        result["status"] = "stopped"
        result["error"] = str(exc)
        code = 1
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass
    sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    return code


if __name__ == "__main__":
    sys.exit(main())
