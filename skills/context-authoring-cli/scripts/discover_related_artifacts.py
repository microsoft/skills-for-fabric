#!/usr/bin/env python3
"""Find, rank, and recommend the reports built on a semantic model, and the Fabric apps that may
use it, as sources for distillation.

Read-only. Uses public Fabric REST APIs through `az rest` with the current Azure CLI sign-in and
prints one compact JSON document, so large responses never reach the caller.

Discovery (default):
1. Get Downstream Relations (beta) returns, in one call, the items built on the model in every
   workspace the caller can read. Reports and paginated reports are candidates. Dashboards, org
   apps (published Power BI apps), composite models, Activator items, and other types are
   evidence only. Related items the caller cannot read appear only as IDs in relations: they are
   counted, never named.
2. Candidates are ranked. Direct bindings come before reports on a composite model. Names that
   mark a copy, backup, test, draft, or old version, items hidden in their workspace, and lower
   numbered versions drop out while better candidates remain; same-named copies collapse into
   one. Being in an org app, pinned to dashboards, used by other items, published with the model,
   in the model's workspace, or copied to other workspaces raises the rank; a workspace named for
   development or testing lowers it.
3. When the relations route itself fails (not the model), Power BI Get Reports In Group lists the
   reports in the model's workspace whose datasetId is the model. Other workspaces and paginated
   reports are then not covered.
4. Catalog Search lists the Fabric apps (AppBackend items) the caller can see, without exporting
   anything. An app in the relations graph is proven. The candidates for --check-apps are, first,
   apps in the model's workspace or in workspaces holding items built on the model
   (by_workspace), then apps elsewhere whose name or description shares two or more distinctive
   words with the model or its reports, labeled "name match only" (by_name_only). Shared words
   order each group but never prove a binding.

--check-apps exports each listed app once with fetch_app_bundle.py (needs Contributor or higher,
and is often blocked) and reports whether the app's code binds the model. Downloaded files are
deleted.

Every request, including retries, carries the x-ms-fabric-skill: context-authoring-cli header.
Exit code 0 means the JSON holds results; 1 means invalid input or no route worked, and `error`
says why.

Examples:
  python3 discover_related_artifacts.py --model-url "https://app.powerbi.com/groups/<ws>/datasets/<model>"
  python3 discover_related_artifacts.py --item-id <model> --check-apps "<ws>/<app>,<ws>/<app>"
"""

from __future__ import annotations

import argparse
import email.utils
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fabric_rest  # noqa: E402

GUID = r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}"
GUID_RE = re.compile(rf"^{GUID}$")
DEFAULT_API_HOST = "api.fabric.microsoft.com"
RECOMMENDED_COUNT = 3
MAX_RETRIES = 3
MAX_RETRY_SECONDS = 120
MAX_CATALOG_PAGES = 5
# Observed relation item types mapped to the documented ItemType names.
TYPE_ALIASES = {"Model": "SemanticModel", "Dataset": "SemanticModel", "RdlReport": "PaginatedReport",
                "PowerBIReport": "Report", "ReflexProject": "Reflex"}
SOURCE_TYPES = ("Report", "PaginatedReport")
# [\W\d_] is "not a letter"; the boundaries keep "Contest" or "Latest" from matching "test".
NOISE_RE = re.compile(
    r"(?:^|[\W\d_])(copy|backup|bak|tests?|testing|old|deprecated|obsolete|archived?|retired|drafts?|scratch|"
    r"sandbox|samples?|examples?|temp|tmp|poc|wip|untitled|do not use)(?:[\W\d_]|$)", re.I)
DEV_WORKSPACE_RE = re.compile(
    r"(?:^|[\W\d_])(dev|development|tests?|testing|uat|qa|sandbox|scratch|playground|staging)(?:[\W\d_]|$)", re.I)
VERSION_RE = re.compile(r"^(.*?)[\s_.-]*(?:v(?:er(?:sion)?)?\s?\.?\s?(\d+(?:\.\d+)?)|(\d+\.\d+))$", re.I)
CALL_LINE_RE = re.compile(r"^(?:VERBOSE: )?(GET|POST|PUT|PATCH|DELETE) \S+ -> ")
ANSI_RE = re.compile(r"\x1B\[[0-?]*[ -/]*[@-~]")
# Words too common in item names to suggest that an app and a model belong together.
GENERIC_WORDS = {
    "analysis", "analytics", "and", "app", "apps", "azure", "by", "copy", "dashboard", "dashboards", "data", "dataset",
    "datasets", "dev", "fabric", "for", "from", "microsoft", "model", "models", "new", "old", "overview", "pbi", "power",
    "powerbi", "prod", "report", "reports", "semantic", "test", "the", "view", "views", "with"}


class State:
    def __init__(self) -> None:
        self.calls = 0
        self.fabric_host = DEFAULT_API_HOST
        self.powerbi_host = "api.powerbi.com"
        self.warnings: List[str] = []


STATE = State()


class ApiResponse:
    def __init__(self, status: int, text: str = "", retry_after: Optional[int] = None,
                 error: Optional[str] = None) -> None:
        self.status = status
        self.text = text
        self.retry_after = retry_after
        self.error = error


# ---------------------------------------------------------------- small helpers

def field(obj: Any, path: Sequence[str]) -> Any:
    """Read a nested property without assuming it exists; None for any missing step."""
    current = obj
    for name in path:
        if not isinstance(current, dict):
            return None
        current = current.get(name)
    return current


def text(obj: Any, path: Sequence[str]) -> str:
    value = field(obj, path)
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    return str(value)


def as_list(obj: Any, path: Sequence[str]) -> List[Any]:
    value = field(obj, path)
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def json_or_none(raw: Optional[str]) -> Any:
    if raw is None or not str(raw).strip():
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def add_warning(message: str) -> None:
    if len(STATE.warnings) < 20 and message not in STATE.warnings:
        STATE.warnings.append(message)


def normalized_name(name: Optional[str]) -> str:
    if not name or not name.strip():
        return ""
    return re.sub(r"[\W_]+", " ", name.lower()).strip()


def name_words(value: Optional[str]) -> List[str]:
    """Distinctive words of a name: "SalesPipeline_FY27 report" -> fy27, pipeline, sales."""
    if not value or not value.strip():
        return []
    spaced = "".join(" " + ch if i and value[i - 1].islower() and ch.isupper() else ch
                     for i, ch in enumerate(value)).lower()
    words = {w for w in re.split(r"[\W_]+", spaced)
             if len(w) >= 3 and not w.isdigit() and w not in GENERIC_WORDS}
    return sorted(words)


def item_type(value: Optional[str]) -> str:
    if not value or not value.strip():
        return "Unknown"
    return TYPE_ALIASES.get(value, value)


def version_info(name: Optional[str]):
    """Treat "Sales v2" and "Sales 2.0" as versions of "Sales"; a name without a version counts as 1.0."""
    match = VERSION_RE.match((name or "").strip())
    if match and match.group(1).strip():
        number = match.group(2) or match.group(3)
        if "." not in number:
            number += ".0"
        return normalized_name(match.group(1)), tuple(int(part) for part in number.split("."))
    return normalized_name(name), (1, 0)


def plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


# ---------------------------------------------------------------- targets

def set_api_target(value: Optional[str], link: Optional[str] = None) -> None:
    host = DEFAULT_API_HOST if not value or not value.strip() else value.strip().lower()
    if link and link.strip():
        # A portal link selects its environment; never fall back to production for it.
        link_host = fabric_rest.api_host_from_link(link.strip())
        if value and value.strip() and host != link_host:
            raise ValueError("--api-host must match the environment selected by --model-url.")
        host = link_host
    if not re.match(r"^[a-z0-9-]+\.fabric\.microsoft\.com$", host):
        raise ValueError(f"--api-host must be a Fabric REST API host, such as {DEFAULT_API_HOST}.")
    STATE.fabric_host = host
    # Map the Fabric API host to the matching Power BI API host.
    STATE.powerbi_host = re.sub(r"\.fabric\.microsoft\.com$", ".powerbi.com", host)


def resolve_model_target(url: Optional[str] = None, workspace: Optional[str] = None, item: Optional[str] = None,
                         require_workspace: bool = True) -> Dict[str, Optional[str]]:
    ws, item_id = workspace, item
    if url and url.strip():
        match = re.search(rf"/groups/(me|{GUID})/(?:datasets|semanticmodels)/({GUID})(?:[/?#]|$)", url, re.I)
        if not match:
            raise ValueError("--model-url must contain /groups/{workspaceId}/datasets/{modelId} or "
                             "/semanticmodels/{modelId}. A report link needs no discovery: distill that report.")
        if match.group(1).lower() != "me":
            ws = match.group(1)
        elif not ws or not ws.strip():
            raise ValueError("A My workspace (/groups/me/) link has no workspace ID; pass --workspace-id with "
                             "that workspace's ID.")
        item_id = match.group(2)
    if not GUID_RE.match(item_id or ""):
        raise ValueError("Provide --model-url, or --item-id with the semantic model ID as a GUID.")
    if require_workspace and not GUID_RE.match(ws or ""):
        raise ValueError("Provide --workspace-id with the model's workspace ID as a GUID, or --model-url.")
    return {"WorkspaceId": ws.lower() if GUID_RE.match(ws or "") else None, "ItemId": item_id.lower()}


def to_app_ref(value: Any) -> Optional[Dict[str, str]]:
    """Accept "<workspaceId>/<appId>" or an app link with /groups/<workspaceId>/appbackends/<appId>."""
    raw = ("" if value is None else str(value)).strip()
    match = re.match(rf"^({GUID})/({GUID})$", raw) or re.search(
        rf"/groups/({GUID})/appbackends/({GUID})(?:[/?#]|$)", raw, re.I)
    if not match:
        return None
    ws, app = match.group(1).lower(), match.group(2).lower()
    return {"WorkspaceId": ws, "ItemId": app, "Ref": f"{ws}/{app}"}


# ---------------------------------------------------------------- HTTP

def wait_retry(seconds: int) -> None:
    time.sleep(seconds)


def _retry_after(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    value = value.strip()
    if re.match(r"^\d+(\.\d+)?$", value):
        return int(math.ceil(float(value)))
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return int(math.ceil((when - datetime.now(timezone.utc)).total_seconds()))


def _send(method: str, url: str, body: Optional[str]) -> ApiResponse:
    host = urllib.parse.urlsplit(url).hostname
    resource = fabric_rest.POWERBI_RESOURCE if host == STATE.powerbi_host else fabric_rest.FABRIC_RESOURCE
    try:
        response = fabric_rest.request(
            method, url, resource=resource, body=None if body is None else body.encode("utf-8"),
            headers={"Accept": "application/json"}, retries=0)
        return ApiResponse(response.status, response.text)
    except fabric_rest.RestError as exc:
        if not exc.status:
            return ApiResponse(0, error=str(exc))
        payload = exc.body if exc.body is None or isinstance(exc.body, str) else json.dumps(exc.body)
        return ApiResponse(exc.status, payload or "", _retry_after(exc.headers.get("retry-after")))


def invoke_api(url: str, method: str = "GET", body: Optional[str] = None) -> ApiResponse:
    """Send to the validated Fabric or Power BI host only; 429 and 503 are retried after the Retry-After wait."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in (STATE.fabric_host, STATE.powerbi_host):
        raise RuntimeError(f"Refusing a request to {parts.scheme}://{parts.hostname}; only {STATE.fabric_host} "
                           f"and {STATE.powerbi_host} are used.")
    attempt = 0
    while True:
        STATE.calls += 1
        response = _send(method, url, body)
        if response.status in (429, 503) and attempt < MAX_RETRIES:
            wait = 10 if response.retry_after is None or response.retry_after < 1 else min(
                response.retry_after, MAX_RETRY_SECONDS)
            wait_retry(wait)
            attempt += 1
            continue
        return response


def error_name(response: ApiResponse) -> Optional[str]:
    body = json_or_none(response.text)
    for path in (("errorCode",), ("error", "code"), ("code",)):
        value = field(body, path)
        if isinstance(value, str) and value:
            return value
    return None


def error_code(response: ApiResponse) -> str:
    if response.status == 0:
        return f"request failed: {response.error}"
    name = error_name(response)
    return f"HTTP {response.status} {name}" if name else f"HTTP {response.status}"


def assert_model_readable(response: ApiResponse) -> None:
    # A missing or unreadable model is an answer, not a reason to try another route.
    if response.status in (401, 403):
        raise RuntimeError(f"The model can't be read with this sign-in ({error_code(response)}). "
                           "Discovery needs read permission on the model.")
    if response.status == 404 and error_name(response) in ("ItemNotFound", "WorkspaceNotFound"):
        raise RuntimeError(f"The model was not found ({error_code(response)}). Check the workspace and model IDs.")


# ---------------------------------------------------------------- ranking

def new_candidate(item: Dict[str, Any], graph: Dict[str, Any]) -> Dict[str, Any]:
    """Score one report or paginated report from its place in the relations graph."""
    outgoing = graph["by_source"].get(item["Id"], [])
    incoming = graph["by_target"].get(item["Id"], [])
    distance = graph["distance"]

    tier, binding = 0, "direct"
    if not any(edge["To"] == graph["model"] for edge in outgoing):
        tier, binding = 1, "related"
        if item["Id"] in distance:
            step = distance[item["Id"]] - 1
            nxt = next((e for e in outgoing if distance.get(e["To"]) == step), None)
            if nxt is not None and nxt["To"] in graph["items"]:
                via = graph["items"][nxt["To"]]
                binding = (f"via composite model '{via['Name']}'" if via["Type"] == "SemanticModel"
                           else f"via {via['Type']} '{via['Name']}'")
            elif nxt is not None:
                binding = "via an item you cannot see"
        else:
            tier = 2

    org_apps: List[str] = []
    dashboards = set()
    others: Dict[str, str] = {}
    for edge in incoming:
        if edge["From"] not in graph["items"] or edge["Type"] in ("CascadeDelete", "HiddenInWorkspace"):
            continue
        consumer = graph["items"][edge["From"]]
        if consumer["Type"] == "OrgApp":
            if consumer["Name"] not in org_apps:
                org_apps.append(consumer["Name"])
        elif consumer["Type"] == "Dashboard":
            dashboards.add(consumer["Id"])
        elif consumer["Type"] != "OrgAppAudience":
            others[consumer["Id"]] = consumer["Type"]

    evidence: List[str] = []
    score = 0
    if org_apps:
        score += 3
        evidence.append("in org app " + ", ".join(f"'{name}'" for name in org_apps))
    if dashboards:
        score += 1
        evidence.append(f"pinned to {plural(len(dashboards), 'dashboard')}")
    if others:
        score += 1
        evidence.append(f"used by {plural(len(others), 'other item')} ({', '.join(sorted(set(others.values())))})")
    in_model_ws = item["WorkspaceId"] == graph["model_workspace"]
    if in_model_ws and graph["model_name"] and normalized_name(item["Name"]) == normalized_name(graph["model_name"]):
        score += 3
        evidence.append("published with the model")
    elif in_model_ws:
        score += 1
        evidence.append("in the model's workspace")
    workspace = graph["workspace_names"].get(item["WorkspaceId"])
    dev_ws = bool(workspace and DEV_WORKSPACE_RE.search(workspace))
    if dev_ws:
        score -= 1
        evidence.append("in a development or test workspace")

    base, version = version_info(item["Name"])
    return {
        "Id": item["Id"], "Type": item["Type"], "Name": item["Name"], "WorkspaceId": item["WorkspaceId"],
        "Workspace": workspace, "Binding": binding, "Tier": tier, "Score": score, "Evidence": evidence,
        "Hidden": any(e["Type"] == "HiddenInWorkspace" for e in outgoing),
        "InOrgApp": bool(org_apps), "InModelWorkspace": in_model_ws, "DevWorkspace": dev_ws,
        "Norm": normalized_name(item["Name"]), "VersionBase": base, "Version": version,
        "Category": None, "Reason": None,
    }


def _group(values: Iterable[Dict[str, Any]], key) -> List[List[Dict[str, Any]]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for value in values:
        groups.setdefault(key(value), []).append(value)
    return list(groups.values())


def merge_same_named(candidates: List[Dict[str, Any]], dropped: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Collapse same-named candidates of one type into the best-ranked copy; the others go to dropped."""
    kept = []
    for group in _group(candidates, lambda c: f"{c['Type']}|{c['Norm']}"):
        ordered = sorted(group, key=lambda c: (c["Tier"], -c["Score"], not c["InModelWorkspace"],
                                               c["DevWorkspace"], c["Id"]))
        best = ordered[0]
        if len(ordered) > 1:
            copies = ordered[1:]
            workspaces = len({c["WorkspaceId"] for c in ordered})
            label = "1 same-named copy" if len(copies) == 1 else f"{len(copies)} same-named copies"
            if workspaces > 1:
                best["Score"] += 1
                label += f" across {workspaces} workspaces"
            best["Evidence"].append(label)
            for copy in copies:
                copy["Category"] = "same_named_copies"
                copy["Reason"] = "same-named copy"
                dropped.append(copy)
        kept.append(best)
    return kept


def candidate_output(c: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": c["Id"], "type": c["Type"], "name": c["Name"], "workspace": c["Workspace"],
            "workspaceId": c["WorkspaceId"], "binding": c["Binding"], "evidence": list(c["Evidence"]),
            "score": c["Score"]}


def get_source_ranking(response: Any, model_id: str, model_workspace_id: Optional[str],
                       limit: int = 10) -> Dict[str, Any]:
    """Rank the reports and paginated reports in a downstream relations response for one model."""
    model = model_id.lower()
    graph: Dict[str, Any] = {
        "model": model, "model_workspace": (model_workspace_id or "").lower(), "model_name": None,
        "items": {}, "by_target": {}, "by_source": {}, "distance": {model: 0}, "workspace_names": {},
    }
    for workspace in as_list(response, ("workspaces",)):
        ws_id = text(workspace, ("id",))
        if ws_id:
            graph["workspace_names"][ws_id.lower()] = text(workspace, ("displayName",))
    for entry in as_list(response, ("items",)):
        entry_id = text(entry, ("id",))
        if not GUID_RE.match(entry_id):
            continue
        graph["items"][entry_id.lower()] = {
            "Id": entry_id.lower(), "Type": item_type(text(entry, ("type",))), "Name": text(entry, ("displayName",)),
            "WorkspaceId": text(entry, ("workspaceId",)).lower(),
        }
    unseen = set()
    for relation in as_list(response, ("relations",)):
        source = text(relation, ("itemId",)).lower()
        target = text(relation, ("dependentOnItemId",)).lower()
        if not GUID_RE.match(source) or not GUID_RE.match(target):
            continue
        edge = {"From": source, "To": target, "Type": text(relation, ("relationType",))}
        graph["by_source"].setdefault(source, []).append(edge)
        graph["by_target"].setdefault(target, []).append(edge)
        # Items the caller cannot read appear only as relation endpoints.
        for end in (source, target):
            if end != model and end not in graph["items"]:
                unseen.add(end)
    queue = deque([model])
    while queue:
        current = queue.popleft()
        for edge in graph["by_target"].get(current, []):
            if edge["From"] not in graph["distance"]:
                graph["distance"][edge["From"]] = graph["distance"][current] + 1
                queue.append(edge["From"])
    root = graph["items"].get(model)
    if root is not None:
        graph["model_name"] = root["Name"]

    candidates: List[Dict[str, Any]] = []
    evidence_counts: Dict[str, int] = {}
    apps: List[Dict[str, Any]] = []
    related: List[str] = []
    for item in list(graph["items"].values()):
        if item["Id"] == model:
            continue
        if item["WorkspaceId"] and item["WorkspaceId"] != graph["model_workspace"] and item["WorkspaceId"] not in related:
            related.append(item["WorkspaceId"])
        if item["Type"] in SOURCE_TYPES:
            candidates.append(new_candidate(item, graph))
        elif item["Type"] == "AppBackend":
            apps.append({"ref": f"{item['WorkspaceId']}/{item['Id']}", "name": item["Name"],
                         "workspace": graph["workspace_names"].get(item["WorkspaceId"])})
        else:
            evidence_counts[item["Type"]] = evidence_counts.get(item["Type"], 0) + 1

    keep: List[Dict[str, Any]] = []
    drop: List[Dict[str, Any]] = []
    for candidate in candidates:
        if candidate["Hidden"]:
            candidate["Category"], candidate["Reason"] = "hidden", "hidden in its workspace"
            drop.append(candidate)
        elif NOISE_RE.search(candidate["Name"]):
            candidate["Category"] = "copy_or_test_names"
            candidate["Reason"] = "name marks a copy, test, draft, or old version"
            drop.append(candidate)
        else:
            keep.append(candidate)
    # A lower numbered version drops out unless an org app still publishes it.
    for group in _group(keep, lambda c: f"{c['Type']}|{c['VersionBase']}"):
        latest = max(group, key=lambda c: c["Version"])
        for candidate in group:
            if candidate["Version"] < latest["Version"] and not candidate["InOrgApp"]:
                candidate["Category"] = "older_versions"
                candidate["Reason"] = f"older version of '{latest['Name']}'"
                drop.append(candidate)
    keep = [c for c in keep if c["Category"] is None]
    final = merge_same_named(keep, drop)
    if not final and drop:
        # Nothing better exists, so offer the dropped candidates with the reason as evidence.
        pool = list(drop)
        drop.clear()
        for candidate in pool:
            candidate["Evidence"].append(candidate["Reason"])
            candidate["Category"] = None
        final = merge_same_named(pool, drop)
    ranked = sorted(final, key=lambda c: (c["Tier"], -c["Score"], c["Name"].lower(), c["Id"]))
    shown = ranked[:limit]

    excluded: Dict[str, Any] = {"copy_or_test_names": 0, "older_versions": 0, "hidden": 0, "same_named_copies": 0}
    for candidate in drop:
        excluded[candidate["Category"]] += 1
    excluded["examples"] = [f"{c['Name']} ({c['Reason']})" for c in sorted(
        (c for c in drop if c["Category"] != "same_named_copies"), key=lambda c: c["Name"].lower())[:5]]
    words = set()
    for name in [graph["model_name"]] + [c["Name"] for c in candidates]:
        words.update(name_words(name))

    return {
        "model_name": graph["model_name"],
        "model_type": root["Type"] if root is not None else None,
        "recommended": [candidate_output(c) for c in shown[:RECOMMENDED_COUNT]],
        "others": [candidate_output(c) for c in shown[RECOMMENDED_COUNT:]],
        "more": len(ranked) - len(shown),
        "excluded": excluded,
        "evidence_only": {k: evidence_counts[k] for k in sorted(evidence_counts)},
        "not_visible": len(unseen),
        "apps_in_lineage": apps,
        "related_workspaces": related,
        "name_words": sorted(words),
    }


def from_workspace_reports(response: Any, model_id: str, model_workspace_id: str, model_name: Optional[str],
                           model_type: Optional[str]) -> Dict[str, Any]:
    """Shape Power BI Get Reports In Group output like a relations response: the reports bound to the model."""
    model, workspace = model_id.lower(), model_workspace_id.lower()
    items = [{"id": model, "type": model_type or "SemanticModel", "displayName": model_name, "workspaceId": workspace}]
    relations = []
    for report in as_list(response, ("value",)):
        report_id = text(report, ("id",))
        if not GUID_RE.match(report_id) or text(report, ("datasetId",)).lower() != model:
            continue
        kind = "PaginatedReport" if text(report, ("reportType",)) == "PaginatedReport" else "Report"
        items.append({"id": report_id.lower(), "type": kind, "displayName": text(report, ("name",)),
                      "workspaceId": workspace})
        relations.append({"itemId": report_id.lower(), "dependentOnItemId": model, "relationType": "Datasource"})
    return {"items": items, "relations": relations, "workspaces": []}


def get_app_candidates(entries: Iterable[Any], model_workspace_id: Optional[str], related_workspaces: Iterable[str],
                       lineage: List[Dict[str, Any]], model_words: Iterable[str], limit: int = 10) -> Dict[str, Any]:
    """Split the visible Fabric apps into lineage-proven apps, check candidates, and the rest.

    Workspace candidates come first: apps in the model's workspace, then in workspaces holding items built
    on it. Name-only matches come last: apps elsewhere whose name or description shares two or more
    distinctive words with the model or its reports. Shared words order each group; they never prove a binding.
    """
    model = (model_workspace_id or "").lower()
    lineage = [app for app in lineage if app is not None]
    proven = {str(app.get("ref", "")).split("/")[-1] for app in lineage}
    related = {ws.lower() for ws in related_workspaces if ws}
    words_of_model = {w for w in model_words if w}
    apps = []
    counts = {1: 0, 2: 0, 3: 0}
    elsewhere = visible = 0
    for entry in entries:
        app_id = text(entry, ("id",)).lower()
        ws = text(entry, ("hierarchy", "workspace", "id")).lower()
        if not GUID_RE.match(app_id):
            continue
        visible += 1
        if app_id in proven:
            continue
        name = text(entry, ("displayName",))
        shared = [w for w in name_words(f"{name} {text(entry, ('description',))}") if w in words_of_model]
        tier = 1 if ws and ws == model else 2 if ws in related else 3 if len(shared) >= 2 else 0
        if tier == 0:
            elsewhere += 1
            continue
        counts[tier] += 1
        apps.append({"Ref": f"{ws}/{app_id}", "Name": name, "Tier": tier, "Shared": shared,
                     "Workspace": text(entry, ("hierarchy", "workspace", "displayName"))})
    ordered = sorted(apps, key=lambda a: (a["Tier"], -len(a["Shared"]), a["Name"].lower(), a["Ref"]))
    shown = ordered[:limit]
    candidates = []
    for app in shown:
        reason = {1: "in the model's workspace",
                  2: f"in workspace '{app['Workspace']}', which holds items built on the model"}.get(
                      app["Tier"], "name match only")
        if app["Shared"]:
            reason += "; shared words: " + ", ".join(f"'{w}'" for w in app["Shared"])
        candidates.append({"ref": app["Ref"], "name": app["Name"], "workspace": app["Workspace"], "reason": reason})
    return {
        "status": "ok", "visible": visible, "in_lineage": lineage,
        "by_workspace": counts[1] + counts[2], "by_name_only": counts[3], "elsewhere": elsewhere,
        "candidates": candidates, "more_candidates": len(ordered) - len(shown),
    }


# ---------------------------------------------------------------- discovery

def get_fabric_apps(ranking: Dict[str, Any], target: Dict[str, Optional[str]], max_app_checks: int) -> Dict[str, Any]:
    """One Catalog Search call per 1,000 apps; nothing is exported here."""
    lineage = list(ranking["apps_in_lineage"])
    entries = []
    body: Dict[str, Any] = {"filter": "Type eq 'AppBackend'", "pageSize": 1000}
    for page in range(1, MAX_CATALOG_PAGES + 1):
        response = invoke_api(f"https://{STATE.fabric_host}/v1/catalog/search", "POST",
                              json.dumps(body, separators=(",", ":")))
        if response.status != 200:
            return {"status": "unavailable", "reason": f"Catalog search: {error_code(response)}", "in_lineage": lineage}
        result = json_or_none(response.text)
        for entry in as_list(result, ("value",)):
            kind = text(entry, ("type",))
            if not kind or kind == "AppBackend":
                entries.append(entry)
        token = text(result, ("continuationToken",))
        if not token:
            break
        if page == MAX_CATALOG_PAGES:
            add_warning(f"Catalog search stopped after {MAX_CATALOG_PAGES} pages; app counts are partial.")
        body = {"continuationToken": token}
    return get_app_candidates(entries, target["WorkspaceId"], ranking["related_workspaces"], lineage,
                              ranking["name_words"], max_app_checks)


def workspace_reports_graph(target: Dict[str, Optional[str]]) -> Dict[str, Any]:
    """Fallback when the relations route fails: the reports in the model's workspace that bind it."""
    item = invoke_api(f"https://{STATE.fabric_host}/v1/workspaces/{target['WorkspaceId']}/items/{target['ItemId']}")
    assert_model_readable(item)
    info = json_or_none(item.text) if item.status == 200 else None
    reports = invoke_api(f"https://{STATE.powerbi_host}/v1.0/myorg/groups/{target['WorkspaceId']}/reports")
    if reports.status != 200:
        raise RuntimeError("Neither discovery route worked: downstream relations were unavailable, and listing the "
                           f"workspace's reports returned {error_code(reports)}.")
    model_type = text(info, ("type",))
    return from_workspace_reports(json_or_none(reports.text), target["ItemId"], target["WorkspaceId"],
                                  text(info, ("displayName",)), item_type(model_type) if model_type else None)


def invoke_discovery(target: Dict[str, Optional[str]], max_candidates: int = 10,
                     max_app_checks: int = 10) -> Dict[str, Any]:
    started = time.monotonic()
    summary: Dict[str, Any] = {
        "status": "error", "route": None, "scope": None,
        "model": {"id": target["ItemId"], "workspaceId": target["WorkspaceId"], "name": None, "type": None,
                  "apiHost": STATE.fabric_host},
        "recommended": [], "others": [], "more": 0, "excluded": None, "evidence_only": None, "not_visible": 0,
        "fabric_apps": None, "calls": 0, "seconds": 0, "sign_in_seconds": 0, "warnings": STATE.warnings,
        "error": None,
    }
    try:
        url = (f"https://{STATE.fabric_host}/v1/workspaces/{target['WorkspaceId']}/items/{target['ItemId']}"
               "/relations/downstream?beta=true")
        response = invoke_api(url)
        graph = None
        if response.status == 200:
            graph = json_or_none(response.text)
            if graph is None:
                add_warning("The relations response was not JSON.")
            elif field(graph, ("items",)) is None:
                add_warning("The relations response had no items list; the preview API may have changed.")
        else:
            assert_model_readable(response)
            add_warning(f"Downstream relations unavailable ({error_code(response)}).")
        if graph is not None:
            summary.update(status="ok", route="relations", scope="every workspace you can read")
        else:
            graph = workspace_reports_graph(target)
            summary.update(status="fallback", route="workspace-reports",
                           scope="the model's workspace only; other workspaces and paginated reports were not searched")
        ranking = get_source_ranking(graph, target["ItemId"], target["WorkspaceId"], max_candidates)
        for key in ("recommended", "others", "more", "excluded", "evidence_only", "not_visible"):
            summary[key] = ranking[key]
        summary["model"]["name"] = ranking["model_name"]
        summary["model"]["type"] = ranking["model_type"]
        if ranking["model_type"] and ranking["model_type"] != "SemanticModel":
            add_warning(f"The item is a {ranking['model_type']}, not a semantic model; "
                        "the list shows what is built on it.")
        summary["fabric_apps"] = get_fabric_apps(ranking, target, max_app_checks)
    except Exception as exc:  # noqa: BLE001 - reported in the JSON contract
        summary["status"] = "error"
        summary["error"] = str(exc)
    summary["calls"] = STATE.calls
    summary["seconds"] = round(time.monotonic() - started, 1)
    return summary


# ---------------------------------------------------------------- app checks

def run_fetcher(workspace_id: str, app_id: str, output_directory: str, timeout_seconds: int) -> List[str]:
    """Run fetch_app_bundle.py in its own process; return its stdout lines, then its stderr lines."""
    fetcher = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fetch_app_bundle.py")
    argv = [sys.executable, fetcher, "--workspace-id", workspace_id, "--item-id", app_id,
            "--api-host", STATE.fabric_host, "--output-directory", output_directory,
            "--timeout-seconds", str(timeout_seconds), "--extract"]
    probe = subprocess.run([sys.executable, fetcher, "--help"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    if "--verbose" in probe.stdout:
        argv.append("--verbose")
    proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, timeout=timeout_seconds + 300)
    return proc.stdout.splitlines() + proc.stderr.splitlines()


def folder_mentions(folder: str, value: str) -> bool:
    needle = value.lower()
    for root, _, files in os.walk(folder):
        for name in files:
            with open(os.path.join(root, name), "r", encoding="utf-8", errors="ignore") as handle:
                if needle in handle.read().lower():
                    return True
    return False


def from_app_check(fetch: Any, model_id: str, ref: str, text_match: bool) -> Dict[str, Any]:
    """Reduce one fetch_app_bundle.py summary to whether the app's code binds the model."""
    model = model_id.lower()
    result: Dict[str, Any] = {"ref": ref, "name": None, "result": "error",
                              "detail": "The export step returned no summary."}
    if fetch is None:
        return result
    name = text(fetch, ("app", "displayName"))
    if name:
        result["name"] = name
    status = text(fetch, ("status",))
    if status == "ok":
        if field(fetch, ("extraction",)) is None:
            result["result"] = "inconclusive"
            result["detail"] = "the app's code was exported but could not be analyzed"
            if text_match:
                result["detail"] += "; the model ID appears in it"
            return result
        models = as_list(fetch, ("extraction", "models"))
        hits = [m for m in models if text(m, ("itemId",)).lower() == model]
        if hits:
            details = []
            for hit in hits:
                detail = f"alias '{text(hit, ('alias',))}'"
                if text(hit, ("profile",)):
                    detail += f" in profile '{text(hit, ('profile',))}'"
                if text(hit, ("uses",)):
                    detail += f", named {text(hit, ('uses',))} times in code"
                details.append(detail)
            result["result"], result["detail"] = "uses-model", "; ".join(details)
        elif text_match:
            result["result"] = "inconclusive"
            result["detail"] = "the model ID appears in the app's code, but no semantic-model binding was found"
        elif models:
            others = len({text(m, ("itemId",)).lower() for m in models})
            result["result"] = "other-models"
            result["detail"] = f"binds {others} other semantic model{'' if others == 1 else 's'}"
        else:
            result["result"] = "no-model-binding"
            result["detail"] = "no semantic-model binding in the exported code"
    elif status == "unavailable":
        result["result"] = "blocked"
        attempt = next((a for a in as_list(fetch, ("attempts",)) if text(a, ("route",)) == "definition"), None)
        result["detail"] = {
            "denied": "export denied: it needs Contributor or higher on the app",
            "unsupported": "definition export is not supported for this app",
            "timeout": "the export timed out",
        }.get(text(attempt, ("result",)), "the export failed")
        if field(fetch, ("git",)) is not None:
            result["detail"] += "; its workspace is connected to Git, so the owner can share the source"
    else:
        match = re.search(r"HTTP \d{3}( [A-Za-z]+)?", text(fetch, ("error",)))
        result["detail"] = f"the app could not be read ({match.group(0)})" if match else "the app could not be read"
    return result


def invoke_app_check(app: Dict[str, str], model_id: str, timeout_seconds: int) -> Dict[str, Any]:
    started = time.monotonic()
    folder = os.path.join(tempfile.gettempdir(), "fabric-app-check-" + uuid.uuid4().hex[:12])
    calls = 0
    try:
        lines = [ANSI_RE.sub("", str(line)) for line in run_fetcher(
            app["WorkspaceId"], app["ItemId"], folder, timeout_seconds)]
        calls = sum(1 for line in lines if CALL_LINE_RE.match(line))
        # The summary is the only other output and may span several lines.
        output = "\n".join(line for line in lines if not re.match(r"^(VERBOSE|WARNING|DEBUG): ", line))
        start = output.find("{")
        fetch = None
        if start >= 0:
            try:
                fetch = json.JSONDecoder().raw_decode(output[start:])[0]
            except ValueError:
                fetch = None
        text_match = text(fetch, ("status",)) == "ok" and os.path.isdir(folder) and folder_mentions(folder, model_id)
        result = from_app_check(fetch, model_id, app["Ref"], text_match)
    except Exception as exc:  # noqa: BLE001 - one failed app must not stop the others
        result = {"ref": app["Ref"], "name": None, "result": "error", "detail": str(exc)}
    finally:
        if os.path.isdir(folder):
            shutil.rmtree(folder, ignore_errors=True)
    result["calls"] = calls
    result["seconds"] = round(time.monotonic() - started, 1)
    return result


def invoke_app_checks(target: Dict[str, Optional[str]], refs: Iterable[str], max_app_checks: int = 10,
                      timeout_seconds: int = 90) -> Dict[str, Any]:
    started = time.monotonic()
    summary: Dict[str, Any] = {
        "status": "error", "model": {"id": target["ItemId"], "apiHost": STATE.fabric_host}, "checked": [],
        "uses_model": 0, "inconclusive": 0, "blocked": 0, "not_using": 0, "errors": 0, "skipped": 0,
        "calls": 0, "seconds": 0, "warnings": STATE.warnings, "error": None,
    }
    counters = {"uses-model": "uses_model", "inconclusive": "inconclusive", "blocked": "blocked", "error": "errors"}
    try:
        apps: List[Dict[str, str]] = []
        seen = set()
        for value in (v for ref in refs for v in re.split(r"[,\s]+", str(ref)) if v):
            app = to_app_ref(value)
            if app is None:
                add_warning(f"Skipped '{value}': use <workspaceId>/<appId> from the discovery output or an app "
                            "link with its workspace ID.")
            elif app["Ref"] not in seen:
                seen.add(app["Ref"])
                apps.append(app)
        if not apps:
            raise ValueError("No app to check. Pass --check-apps with <workspaceId>/<appId> refs from the "
                             "discovery output.")
        summary["skipped"] = max(0, len(apps) - max_app_checks)
        for app in apps[:max_app_checks]:
            check = invoke_app_check(app, target["ItemId"], timeout_seconds)
            summary["checked"].append(check)
            summary["calls"] += int(check["calls"])
            summary[counters.get(check["result"], "not_using")] += 1
        summary["status"] = "ok"
    except Exception as exc:  # noqa: BLE001
        summary["status"] = "error"
        summary["error"] = str(exc)
    summary["seconds"] = round(time.monotonic() - started, 1)
    return summary


# ---------------------------------------------------------------- entry point

def _int_range(low: int, high: int):
    def parse(value: str) -> int:
        try:
            number = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError(f"invalid int value: {value!r}")
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return number
    return parse


def parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="discover_related_artifacts.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model-url")
    parser.add_argument("--workspace-id")
    parser.add_argument("--item-id")
    parser.add_argument("--api-host", help="Fabric REST API host. Defaults to the public endpoint.")
    parser.add_argument("--max-candidates", type=_int_range(3, 50), default=10)
    parser.add_argument("--check-apps", action="append", metavar="REFS",
                        help="Fabric apps to check, as comma-separated \"<workspaceId>/<appId>\" refs from the "
                             "discovery output or app links; may be repeated.")
    parser.add_argument("--max-app-checks", type=_int_range(1, 25), default=10)
    parser.add_argument("--app-timeout-seconds", type=_int_range(30, 600), default=90)
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    STATE.__init__()
    try:
        set_api_target(args.api_host, args.model_url)
        checking = bool(args.check_apps)
        target = resolve_model_target(args.model_url, args.workspace_id, args.item_id, not checking)
        if checking:
            summary = invoke_app_checks(target, args.check_apps, args.max_app_checks, args.app_timeout_seconds)
        else:
            summary = invoke_discovery(target, args.max_candidates, args.max_app_checks)
    except Exception as exc:  # noqa: BLE001
        summary = {"status": "error", "error": str(exc), "warnings": STATE.warnings}
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass
    sys.stdout.write(json.dumps(summary, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    return 1 if summary["status"] == "error" else 0


if __name__ == "__main__":
    sys.exit(main())
