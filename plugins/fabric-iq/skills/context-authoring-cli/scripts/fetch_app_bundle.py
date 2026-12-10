"""Downloads the deployed code of a Fabric app for distillation.

Uses only the public Fabric REST API with the current Azure CLI sign-in:

1. Get Item Definition exports the app's deployed front end, and function
   code when present, as archive parts. It needs Contributor or higher, and
   the item type must support definition export where the app lives.
2. When the export saves nothing, Get Git Connection reports (never clones)
   the repository that holds the workspace's source.

A /groups/me/ link names no workspace, so the app's workspace comes from
Catalog Search, then from the caller's My workspace. Response fields, part
names, and archive layouts are treated as optional: anything missing becomes
a warning or a reported gap. Only text files an extractor can read are written
(.js, .ts, .dax, .json, .yaml, and similar), to a new folder. Dependencies,
source maps, .env files, local settings, and *.config.json files are skipped.
App code is never executed, and tokens are never printed or written.
Fabric and Power BI HTTPS portal prefixes select the matching API host; app
selects production. An explicit --api-host must match a supplied portal link.
Invalid origins stop without a production fallback.

Prints one JSON summary. Exit code 0 means files were saved; 1 means nothing
was saved or the input was invalid, and the summary says why. The folder is
removed when nothing was saved; otherwise delete it when the analysis is done.
Every request, including retries and operation polls, carries the
x-ms-fabric-skill: context-authoring-cli attribution header.

Example:
  python3 fetch_app_bundle.py --app-url "https://app.fabric.microsoft.com/groups/<ws>/appbackends/<id>" --extract
"""

from __future__ import annotations

import argparse
import base64
import binascii
import email.utils
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.parse
import uuid
import zipfile
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fabric_rest  # noqa: E402

GUID = r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}"
GUID_RE = re.compile(rf"^{GUID}$")
DEFAULT_API_HOST = "api.fabric.microsoft.com"
MAX_ENTRY_BYTES = 8000000
MAX_TOTAL_BYTES = 40000000
MAX_FILES = 500
MAX_PAGES = 10
TEXT_SUFFIXES = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".dax", ".json", ".yaml", ".yml"}
SKIP_SEGMENTS = {"node_modules", ".git", ".github", ".vscode", ".agents", ".playwright", "coverage", "__tests__"}
SKIP_NAME_RE = re.compile(r"(?i)^\.env|\.map$|^(local\.settings|.*\.config|package-lock)\.json$|^(yarn\.lock|pnpm-lock\.yaml)$")
SERVICE_LINE_RE = re.compile(r"^(\s*)([\w-]+)\s*:\s*([^#]*?)\s*(?:#.*)?$")

VERBOSE = False
TIMEOUT_SECONDS = 180


def _verbose(message: str) -> None:
    if VERBOSE:
        sys.stderr.write(f"VERBOSE: {message}\n")
        sys.stderr.flush()


def _ieq(a: Optional[str], b: str) -> bool:
    return a is not None and a.lower() == b.lower()


def extension(name: str) -> str:
    """The extension as .NET Path.GetExtension reports it ('.env' for '.env', '' for 'a.')."""
    dot = name.rfind(".")
    if dot < 0 or dot == len(name) - 1 or "/" in name[dot:] or "\\" in name[dot:]:
        return ""
    return name[dot:]


def from_json_or_none(text: Optional[str]) -> Any:
    if text is None or not text.strip():
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def get_field(obj: Any, path: List[str]) -> Any:
    """Reads a nested property without assuming it exists; None for any missing step."""
    current = obj
    for name in path:
        if not isinstance(current, dict):
            return None
        current = current.get(name)
    return current


def get_text(obj: Any, path: List[str]) -> Optional[str]:
    value = get_field(obj, path)
    return value if isinstance(value, str) and value.strip() else None


def get_json_list(obj: Any, path: List[str]) -> List[Any]:
    value = get_field(obj, path)
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def resolve_app_target(app_url: Optional[str], workspace_id: Optional[str], item_id: Optional[str],
                       api_host: Optional[str]) -> Dict[str, str]:
    target = {"WorkspaceId": workspace_id, "ItemId": item_id, "ApiHost": api_host}
    if app_url is not None and app_url.strip():
        link = app_url.strip()
        parts = urllib.parse.urlsplit(link)
        if not parts.scheme or not parts.netloc:
            raise ValueError("--app-url must be the app's full link from the Fabric portal.")
        try:
            link_api_host = fabric_rest.api_host_from_link(link)
        except ValueError as error:
            raise ValueError(str(error)) from None
        if api_host is not None and api_host.strip() and api_host.strip().lower() != link_api_host:
            raise ValueError("--api-host must match the environment selected by the portal URL.")
        target["ApiHost"] = link_api_host
        match = re.search(rf"/groups/(me|{GUID})/appbackends/({GUID})(?:/|$)", parts.path, re.IGNORECASE)
        if not match:
            raise ValueError("--app-url must contain /groups/{workspaceId or me}/appbackends/{itemId}. A hosted app "
                             "address does not identify the item; use the app's link from the Fabric portal.")
        # A /groups/me/ link names no workspace, so an explicit --workspace-id wins over it.
        if match.group(1).lower() != "me" or workspace_id is None or not workspace_id.strip():
            target["WorkspaceId"] = match.group(1)
        target["ItemId"] = match.group(2)
    if target["ApiHost"] is None or not target["ApiHost"].strip():
        target["ApiHost"] = DEFAULT_API_HOST
    target["ApiHost"] = target["ApiHost"].strip().lower()
    if not re.fullmatch(r"[a-z0-9-]+\.fabric\.microsoft\.com", target["ApiHost"]):
        raise ValueError(f"--api-host must be a Fabric REST API host, such as {DEFAULT_API_HOST}.")
    if not target["ItemId"] or not re.fullmatch(GUID, target["ItemId"]):
        raise ValueError("Provide --app-url, or --item-id and --workspace-id as GUIDs.")
    workspace = target["WorkspaceId"]
    if workspace is None or not workspace.strip() or (workspace.lower() != "me" and not re.fullmatch(GUID, workspace)):
        raise ValueError("--workspace-id must be a GUID or me.")
    target["ItemId"] = target["ItemId"].lower()
    target["WorkspaceId"] = workspace.lower()
    return target


def safe_entry_path(name: Optional[str]) -> Optional[str]:
    """A normalized relative path that stays inside the output folder and holds readable text, else None."""
    if name is None or not name.strip():
        return None
    normalized = name.replace("\\", "/")
    if (normalized.endswith("/") or normalized.startswith("/") or ":" in normalized or "\0" in normalized
            or len(normalized) > 400):
        return None
    segments = normalized.split("/")
    skip = {s.lower() for s in SKIP_SEGMENTS}
    for segment in segments:
        if segment in ("", ".", "..") or segment.lower() in skip:
            return None
    leaf = segments[-1]
    if extension(leaf).lower() not in TEXT_SUFFIXES or SKIP_NAME_RE.search(leaf):
        return None
    return normalized


def is_zip(data: Optional[bytes]) -> bool:
    return data is not None and data[:4] == b"PK\x03\x04"


def get_app_services(yaml: str) -> Optional[Dict[str, bool]]:
    """Enabled flag of each service in a YAML manifest, or None when none is stated."""
    services: Dict[str, bool] = {}
    services_indent = -1
    service_indent = -1
    current = None
    for line in re.split(r"\r\n|\n|\r", yaml):
        m = SERVICE_LINE_RE.match(line)
        if not m:
            continue
        indent = len(m.group(1))
        key = m.group(2)
        value = m.group(3).strip().strip("\"'")
        if services_indent < 0:
            if key == "services" and value == "":
                services_indent = indent
            continue
        if indent <= services_indent:
            break
        if service_indent < 0 or indent <= service_indent:
            service_indent = indent
            current = key
            continue
        if key == "enabled" and re.match(r"(?i)^(true|false)$", value):
            existing = next((k for k in services if k.lower() == current.lower()), current)
            services[existing] = value.lower() == "true"
    return services or None


@dataclass
class HttpResult:
    status: int
    error: Optional[str] = None
    text: str = ""
    location: Optional[str] = None
    retry_after: Optional[int] = None
    operation_id: Optional[str] = None


def _retry_after(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    value = value.strip()
    if re.fullmatch(r"\d+", value):
        return int(value)
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return int(math.ceil(when.timestamp() - time.time()))


class Fetcher:
    def __init__(self, target: Dict[str, str]) -> None:
        self.target = target
        self.bundle_root = ""
        self.summary: Dict[str, Any] = new_summary()

    def warn(self, message: str) -> None:
        warnings = self.summary["warnings"]
        if len(warnings) < 50 and message not in warnings:
            warnings.append(message)

    def http(self, url: str, method: str = "GET", body: Optional[str] = None) -> HttpResult:
        """Every request goes to the one validated Fabric API host, through fabric_rest."""
        parts = urllib.parse.urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme.lower() != "https" or host != self.target["ApiHost"]:
            raise RuntimeError(f"Refusing a request to {parts.scheme}://{host}; "
                               f"only https://{self.target['ApiHost']} is used.")
        headers = {"Accept": "application/json"}
        if body:
            headers["Content-Type"] = "application/json"
        attempt = 1
        while True:
            started = time.monotonic()
            try:
                response = fabric_rest.request(method, url, body=body or None, headers=headers, retries=0)
                status, text, response_headers = response.status, response.text, response.headers
            except fabric_rest.RestError as error:
                if error.status is None:
                    return HttpResult(status=0, error=str(error))
                status, response_headers = error.status, error.headers
                text = "" if error.body is None else (
                    error.body if isinstance(error.body, str) else json.dumps(error.body))
            retry_after = _retry_after(response_headers.get("retry-after"))
            location = response_headers.get("location")
            if location:
                location = urllib.parse.urljoin(url, location)
            _verbose("{0} {1}{2} -> {3}, {4:,} bytes, {5:.1f}s".format(
                method, host, parts.path, status, len(text.encode("utf-8")), time.monotonic() - started))
            if status in (429, 503) and attempt < 4:
                time.sleep(min(max(retry_after or 0, 2), 30))
                attempt += 1
                continue
            return HttpResult(status=status, text=text, location=location, retry_after=retry_after,
                              operation_id=response_headers.get("x-ms-operation-id"))

    @staticmethod
    def error_code(response: HttpResult) -> str:
        if response.status == 0:
            return f"request failed: {response.error}"
        body = from_json_or_none(response.text)
        for path in (["errorCode"], ["error", "errorCode"], ["error", "code"], ["code"], ["error"], ["message"]):
            value = get_text(body, path)
            if value is not None:
                return f"HTTP {response.status} {value[:200]}"
        return f"HTTP {response.status}"

    @staticmethod
    def error_name(response: HttpResult) -> Optional[str]:
        body = from_json_or_none(response.text)
        for path in (["errorCode"], ["error", "errorCode"], ["error", "code"], ["code"]):
            value = get_text(body, path)
            if value is not None:
                return value
        return None

    def api(self) -> str:
        return f"https://{self.target['ApiHost']}/v1"

    def resolve_personal_workspace(self) -> str:
        """A /groups/me/ link has no workspace GUID. Look the app up in the catalog the caller can
        see, then fall back to the caller's own My workspace."""
        api = self.api()
        item_id = self.target["ItemId"]
        body = json.dumps({"filter": "Type eq 'AppBackend'", "pageSize": 1000}, separators=(",", ":"))
        for _ in range(MAX_PAGES):
            response = self.http(f"{api}/catalog/search", "POST", body)
            if response.status != 200:
                self.warn(f"Catalog search: {self.error_code(response)}")
                break
            result = from_json_or_none(response.text)
            for entry in get_json_list(result, ["value"]):
                if _ieq(get_text(entry, ["id"]), item_id):
                    workspace = get_text(entry, ["hierarchy", "workspace", "id"])
                    if workspace and GUID_RE.match(workspace):
                        return workspace.lower()
                    self.warn("Catalog search found the app without a workspace ID.")
            token = get_text(result, ["continuationToken"])
            if token is None:
                break
            body = json.dumps({"continuationToken": token}, separators=(",", ":"))

        uri: Optional[str] = f"{api}/workspaces"
        for _ in range(MAX_PAGES):
            if not uri:
                break
            response = self.http(uri)
            if response.status != 200:
                self.warn(f"List workspaces: {self.error_code(response)}")
                break
            result = from_json_or_none(response.text)
            for workspace in get_json_list(result, ["value"]):
                ws_id = get_text(workspace, ["id"])
                if not _ieq(get_text(workspace, ["type"]), "Personal") or not ws_id or not GUID_RE.match(ws_id):
                    continue
                if self.http(f"{api}/workspaces/{ws_id}/items/{item_id}").status == 200:
                    return ws_id.lower()
            uri = get_text(result, ["continuationUri"])
            if uri is not None and (urllib.parse.urlsplit(uri).hostname or "").lower() != self.target["ApiHost"]:
                uri = None
        raise RuntimeError("The app is not visible to this sign-in (My workspace link). "
                           "Ask the owner to share it, or pass --workspace-id.")

    def save_text_file(self, relative: str, data: bytes) -> None:
        summary = self.summary
        if summary["files_written"] >= MAX_FILES or summary["bytes_written"] + len(data) > MAX_TOTAL_BYTES:
            summary["truncated"] = True
            return
        try:
            full = os.path.abspath(os.path.join(self.bundle_root, relative.replace("/", os.sep)))
            if not os.path.normcase(full).startswith(os.path.normcase(self.bundle_root + os.sep)):
                return
            if os.path.exists(full):
                self.warn(f"Duplicate path skipped: {relative}")
                return
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as handle:
                handle.write(data)
        except OSError as error:
            self.warn(f"Could not save {relative}: {error}")
            return
        summary["files_written"] += 1
        summary["bytes_written"] += len(data)
        if len(summary["files"]) < 100:
            summary["files"].append(relative)
        if summary["services"] is None and re.search(r"(?i)\.ya?ml$", relative):
            summary["services"] = get_app_services(data.decode("utf-8", errors="replace"))

    def save_archive(self, prefix: str, data: bytes) -> None:
        started = time.monotonic()
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except (zipfile.BadZipFile, OSError, ValueError) as error:
            self.warn(f"Unreadable archive {prefix}: {error}")
            return
        try:
            with archive:
                for info in archive.infolist():
                    name = safe_entry_path(info.orig_filename)
                    if name is None:
                        continue
                    if info.file_size > MAX_ENTRY_BYTES:
                        self.summary["truncated"] = True
                        continue
                    try:
                        content = archive.read(info)
                    except Exception as error:  # corrupt entries become warnings
                        self.warn(f"Unreadable archive entry {prefix}/{name}: {error}")
                        continue
                    self.save_text_file(f"{prefix}/{name}", content)
        finally:
            _verbose("Archive {0}: {1:,} bytes read in {2:.1f}s".format(prefix, len(data), time.monotonic() - started))

    def wait_operation(self, accepted: HttpResult) -> Any:
        """Polls a Fabric long-running operation. Returns the final response, or a result dict on failure."""
        operation = accepted.location
        if operation is not None and (urllib.parse.urlsplit(operation).hostname or "").lower() != self.target["ApiHost"]:
            # Some clouds return the operation on a regional redirect host; poll the same operation on the API
            # host instead, so the token never leaves it. Without an operation ID, http() refuses the URL.
            match = re.search(r"/operations/([0-9a-fA-F-]{36})(?:/|$)", urllib.parse.urlsplit(operation).path)
            operation_id = accepted.operation_id or (match.group(1) if match else None)
            if operation_id and GUID_RE.match(operation_id):
                operation = f"{self.api()}/operations/{operation_id}"
        if operation is None and accepted.operation_id and GUID_RE.match(accepted.operation_id):
            operation = f"{self.api()}/operations/{accepted.operation_id}"
        if operation is None:
            return {"Result": "failed", "Detail": "The export was accepted without an operation to poll."}
        deadline = time.monotonic() + TIMEOUT_SECONDS
        wait = accepted.retry_after
        while True:
            if time.monotonic() > deadline:
                return {"Result": "timeout", "Detail": f"The export did not finish within {TIMEOUT_SECONDS} seconds."}
            time.sleep(min(max(wait or 0, 1), 5))
            state = self.http(operation)
            if state.status == 202:
                wait = state.retry_after
                continue
            if state.status != 200:
                return {"Result": "failed", "Detail": f"Export status: {self.error_code(state)}"}
            body = from_json_or_none(state.text)
            status = get_text(body, ["status"])
            if get_field(body, ["definition"]) is not None:
                return state
            if _ieq(status, "Succeeded"):
                if state.location is not None and (urllib.parse.urlsplit(state.location).hostname or "").lower() == self.target["ApiHost"]:
                    result = state.location
                else:
                    p = urllib.parse.urlsplit(operation)
                    result = urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, "", "")).rstrip("/") + "/result"
                return self.http(result)
            if status is not None and status.lower() in ("failed", "canceled", "cancelled"):
                code = (get_text(body, ["error", "errorCode"]) or get_text(body, ["error", "message"]) or status)
                return {"Result": "failed", "Detail": f"Export {status.lower()}: {code}"}
            wait = state.retry_after

    def from_definition(self) -> Dict[str, str]:
        t = self.target
        uri = f"{self.api()}/workspaces/{t['WorkspaceId']}/items/{t['ItemId']}/getDefinition"
        response = self.http(uri, "POST", "{}")
        if response.status == 202:
            response = self.wait_operation(response)
            if isinstance(response, dict):
                return response
        if response.status in (401, 403):
            return {"Result": "denied", "Detail": f"{self.error_code(response)}. Exporting a definition needs read "
                                                  "and write access (Contributor or higher)."}
        if response.status == 400 and _ieq(self.error_name(response), "OperationNotSupportedForItem"):
            return {"Result": "unsupported", "Detail": "Definition export is not supported for this item yet."}
        if response.status != 200:
            return {"Result": "failed", "Detail": self.error_code(response)}

        body = from_json_or_none(response.text)
        parts = get_json_list(body, ["definition", "parts"]) or get_json_list(body, ["parts"])
        if not parts:
            return {"Result": "failed", "Detail": "The definition response had no parts."}
        _verbose("Definition parts: " + ", ".join(get_text(p, ["path"]) or "" for p in parts))
        for part in parts:
            path = get_text(part, ["path"])
            payload = get_text(part, ["payload"])
            payload_type = get_text(part, ["payloadType"])
            if path is None or payload is None:
                self.warn("Skipped a definition part without a path or payload.")
                continue
            path = path.replace("\\", "/").lstrip("/")
            if payload_type is not None and not _ieq(payload_type, "InlineBase64"):
                self.warn(f"Skipped part {path} with payload type {payload_type}.")
                continue
            try:
                data = base64.b64decode(re.sub(r"\s", "", payload), validate=True)
            except (binascii.Error, ValueError):
                self.warn(f"Skipped part {path} with an invalid payload.")
                continue
            if is_zip(data):
                prefix = re.sub(r"(?i)\.zip$", "", path)
                if safe_entry_path(f"{prefix}/x.js") is None:
                    self.warn(f"Skipped archive part {path}.")
                    continue
                self.save_archive(prefix, data)
            elif safe_entry_path(path) is not None:
                self.save_text_file(path, data)
        if self.summary["files_written"] == 0:
            return {"Result": "failed", "Detail": f"The definition's {len(parts)} parts held no readable text files."}
        return {"Result": "ok", "Detail": f"{len(parts)} definition parts"}

    def git_source(self) -> Dict[str, str]:
        """Reports, without cloning, where a Git-connected workspace keeps the app's source."""
        response = self.http(f"{self.api()}/workspaces/{self.target['WorkspaceId']}/git/connection")
        if response.status in (401, 403):
            return {"Result": "denied",
                    "Detail": f"{self.error_code(response)}. Reading the Git connection needs a workspace role."}
        if response.status != 200:
            return {"Result": "failed", "Detail": f"Git connection: {self.error_code(response)}"}
        body = from_json_or_none(response.text)
        provider = get_field(body, ["gitProviderDetails"])
        if provider is None or _ieq(get_text(body, ["gitConnectionState"]), "NotConnected"):
            return {"Result": "not-connected", "Detail": "The workspace is not connected to Git."}
        details = {}
        if isinstance(provider, dict):
            details = {k: v for k, v in provider.items() if isinstance(v, str) and v}
        self.summary["git"] = details
        return {"Result": "connected",
                "Detail": "The workspace is connected to Git; read the app folder from that repository and branch."}


def next_step(attempts: List[Dict[str, Any]], git: Any) -> str:
    """What to do when nothing was saved, based on why each route failed."""
    definition = [a["result"] for a in attempts if a.get("route") == "definition"]
    if git is not None:
        return ('Read the app folder from the Git repository in "git" (branch and directory as listed), '
                "then run extract_app_queries.py on it.")
    if "timeout" in definition:
        return ("The export timed out. Rerun the fetcher once with --timeout-seconds 600; if it times out again, "
                "ask the app owner for the project source (folder or repository).")
    if "denied" in definition:
        return "Ask the app owner for Contributor access or for the project source (folder or repository), then rerun."
    return "Ask the app owner for the project source (folder or repository), then run extract_app_queries.py on it."


def new_summary() -> Dict[str, Any]:
    return {
        "status": "error", "source": None,
        "app": {"displayName": None, "workspaceId": None, "itemId": None, "apiHost": None},
        "bundle_folder": None, "services": None, "git": None, "attempts": [],
        "files_written": 0, "bytes_written": 0, "truncated": False, "files": [], "warnings": [],
        "next_step": None, "error": None,
    }


def run(app_url: Optional[str] = None, workspace_id: Optional[str] = None, item_id: Optional[str] = None,
        api_host: Optional[str] = None, output_directory: Optional[str] = None, extract: bool = False) -> Dict[str, Any]:
    fetcher: Optional[Fetcher] = None
    summary = new_summary()
    owned_root = None
    try:
        target = resolve_app_target(app_url, workspace_id, item_id, api_host)
        fetcher = Fetcher(target)
        summary = fetcher.summary
        summary["app"].update(workspaceId=target["WorkspaceId"], itemId=target["ItemId"], apiHost=target["ApiHost"])

        if output_directory is None or not output_directory.strip():
            root = os.path.join(tempfile.gettempdir(), f"fabric-app-{target['ItemId'][:8]}-{uuid.uuid4().hex[:8]}")
        else:
            root = output_directory
        root = os.path.normpath(os.path.abspath(root))
        if os.path.isdir(root) and os.listdir(root):
            raise RuntimeError(f"--output-directory must be new or empty: {root}")
        os.makedirs(root, exist_ok=True)
        owned_root = root
        fetcher.bundle_root = root
        summary["bundle_folder"] = root

        fabric_rest.az_command()  # fails early when the Azure CLI is missing
        if target["WorkspaceId"] == "me":
            target["WorkspaceId"] = fetcher.resolve_personal_workspace()
            summary["app"]["workspaceId"] = target["WorkspaceId"]
        item = fetcher.http(f"{fetcher.api()}/workspaces/{target['WorkspaceId']}/items/{target['ItemId']}")
        if item.status != 200:
            raise RuntimeError(f"The app item could not be read ({fetcher.error_code(item)}). "
                               "Check the link and that the app is shared with you.")
        item_info = from_json_or_none(item.text)
        item_type = get_text(item_info, ["type"])
        if item_type is not None and not _ieq(item_type, "AppBackend"):
            raise RuntimeError(f"Item {target['ItemId']} is a {item_type}, not a Fabric app (AppBackend).")
        if item_type is None:
            fetcher.warn("The item response did not state its type.")
        summary["app"]["displayName"] = get_text(item_info, ["displayName"])

        for route in ("definition", "git"):
            # The Git route only locates source, so it runs only when the export saved nothing.
            if summary["source"] is not None:
                break
            started = time.monotonic()
            try:
                attempt = fetcher.from_definition() if route == "definition" else fetcher.git_source()
            except Exception as error:
                attempt = {"Result": "failed", "Detail": str(error)}
            summary["attempts"].append({"route": route, "result": attempt["Result"], "detail": attempt["Detail"],
                                        "seconds": round(time.monotonic() - started, 1)})
            if attempt["Result"] == "ok":
                summary["source"] = route
        if summary["source"] is not None:
            summary["status"] = "ok"
            if extract:
                try:
                    import extract_app_queries
                    summary["extraction"] = extract_app_queries.run([root])
                except Exception as error:
                    fetcher.warn(f"Extraction failed: {error}. Run extract_app_queries.py on bundle_folder.")
        else:
            summary["status"] = "unavailable"
            summary["next_step"] = next_step(summary["attempts"], summary["git"])
    except Exception as error:
        summary["status"] = "error"
        summary["error"] = str(error)
    finally:
        # Leave nothing behind when nothing was saved; only a folder this run claimed is removed.
        if (owned_root is not None and summary["files_written"] == 0 and os.path.isdir(owned_root)
                and not any(files for _, _, files in os.walk(owned_root))):
            shutil.rmtree(owned_root, ignore_errors=True)
            summary["bundle_folder"] = None
    return summary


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


def write_stdout(text: str) -> None:
    data = (text + "\n").encode("utf-8")
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is not None:
        sys.stdout.flush()
        buffer.write(data)
        buffer.flush()
    else:
        sys.stdout.write(text + "\n")


def main(argv: Optional[List[str]] = None) -> int:
    global VERBOSE, TIMEOUT_SECONDS
    parser = _Parser(prog="fetch_app_bundle.py", description=__doc__,
                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--app-url", help="The app's link from the Fabric portal (/groups/{ws or me}/appbackends/{id}).")
    parser.add_argument("--workspace-id", help="Workspace GUID (or me); wins over a /groups/me/ link.")
    parser.add_argument("--item-id", help="App (AppBackend) item GUID.")
    parser.add_argument("--api-host", help="Defaults to the portal link's target, or the public endpoint for IDs.")
    parser.add_argument("--output-directory", help="New or empty folder for the bundle (default: a new temp folder).")
    parser.add_argument("--timeout-seconds", type=_range(30, 900, "--timeout-seconds"), default=180,
                        help="How long to wait for the definition export (30-900, default 180).")
    parser.add_argument("--extract", action="store_true", help="Run extract_app_queries.py on the saved bundle.")
    parser.add_argument("--verbose", action="store_true",
                        help="Write one 'VERBOSE: METHOD host/path -> status' line per request to stderr.")
    args = parser.parse_args(argv)
    VERBOSE = args.verbose
    TIMEOUT_SECONDS = args.timeout_seconds
    summary = run(args.app_url, args.workspace_id, args.item_id, args.api_host, args.output_directory, args.extract)
    write_stdout(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
