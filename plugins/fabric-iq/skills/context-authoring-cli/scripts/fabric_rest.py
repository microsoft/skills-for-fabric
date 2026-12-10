"""Shared Fabric and Power BI REST access for the context-authoring-cli helpers.

Every call goes through ``az rest``. That is the one HTTP path that works both on a
developer machine (real Azure CLI) and in hosted Linux sandboxes, where ``az`` is a shim
that supports only ``az rest`` and ``az account get-access-token`` and an egress proxy
injects the real tokens. Helpers must not open their own HTTP connections.

``az rest --verbose`` writes the response status and headers to stderr in the same
``INFO:`` format in both environments; that is how status codes, ETags, and
long-running-operation headers are read. Standard library only (Python 3.9+).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Tuple

SKILL_NAME = "context-authoring-cli"
SKILL_HEADER = "x-ms-fabric-skill"
FABRIC_RESOURCE = "https://api.fabric.microsoft.com"
POWERBI_RESOURCE = "https://analysis.windows.net/powerbi/api"
GUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
GUID_RE = re.compile(rf"^{GUID}$")

_STATUS_RE = re.compile(r"^INFO:\s*Response status:\s*(\d{3})\s*$")
_HEADER_RE = re.compile(r"^INFO:\s+'([^']+)':\s*'(.*)'\s*$")


class RestError(Exception):
    """A REST call that failed, with the HTTP status when one was received."""

    def __init__(self, message: str, status: Optional[int] = None, body: Any = None,
                 headers: Optional[Dict[str, str]] = None) -> None:
        super().__init__(message)
        self.status = status
        self.body = body
        self.headers = headers or {}


@dataclass
class Response:
    status: int
    headers: Dict[str, str] = field(default_factory=dict)
    text: str = ""
    body: Any = None

    def header(self, name: str) -> Optional[str]:
        return self.headers.get(name.lower())

    @property
    def etag(self) -> Optional[str]:
        return self.header("etag")


def az_command() -> List[str]:
    """Return the argv prefix that runs the Azure CLI without a shell.

    On Windows ``az`` is ``az.cmd``; running it through ``cmd.exe`` would reinterpret
    ``&`` in URLs and quotes in ETags, so call the bundled interpreter directly.
    """
    # Tests substitute a fake CLI: a JSON argv list, or a single executable path.
    override = os.environ.get("CONTEXT_AUTHORING_AZ")
    if override:
        if override.lstrip().startswith("["):
            return [str(part) for part in json.loads(override)]
        return [override]
    path = shutil.which("az")
    if not path:
        raise RestError("Azure CLI ('az') was not found on PATH. Install it or sign in where it is available.")
    if os.name == "nt" and path.lower().endswith(".cmd"):
        bundled = os.path.normpath(os.path.join(os.path.dirname(path), "..", "python.exe"))
        if os.path.isfile(bundled):
            return [bundled, "-IBm", "azure.cli"]
    return [path]


def parse_verbose(stderr: str) -> Tuple[Optional[int], Dict[str, str]]:
    """Read the last response status and its headers from ``az rest --verbose`` stderr."""
    status: Optional[int] = None
    headers: Dict[str, str] = {}
    in_headers = False
    for raw in stderr.splitlines():
        line = raw.rstrip("\r")
        match = _STATUS_RE.match(line)
        if match:
            status = int(match.group(1))
            headers = {}
            in_headers = False
            continue
        if line.strip() == "INFO: Response headers:":
            in_headers = True
            continue
        if in_headers:
            match = _HEADER_RE.match(line)
            if match:
                headers[match.group(1).lower()] = match.group(2)
                continue
            in_headers = False
    return status, headers


def _error_text(stderr: str) -> str:
    lines = [l.strip() for l in stderr.splitlines() if l.strip().startswith("ERROR:")]
    return " ".join(l[len("ERROR:"):].strip() for l in lines) or stderr.strip()[-500:]


def _error_body(message: str) -> Any:
    # az rest reports failures as "<Reason>(<body>)".
    start = message.find("(")
    if start < 0 or not message.endswith(")"):
        return None
    try:
        return json.loads(message[start + 1:-1])
    except ValueError:
        return None


def _parse_body(text: str) -> Any:
    if not text.strip():
        return None
    try:
        return json.loads(text)
    except ValueError:
        return text


def request(method: str, url: str, *, resource: str = FABRIC_RESOURCE, body: Any = None,
            headers: Optional[Dict[str, str]] = None, fabric: bool = True,
            output_file: Optional[str] = None, retries: int = 3,
            retry_wait: float = 30.0, timeout: Optional[float] = None) -> Response:
    """Send one request through ``az rest`` and return its status, headers, and body.

    ``body`` may be bytes (sent exactly), str, or a JSON-serializable object.
    ``fabric`` adds the skill attribution header required on every Fabric call.
    ``timeout`` bounds each attempt in seconds; an expired attempt kills ``az`` and raises.
    Raises :class:`RestError` on HTTP >= 400 or when ``az`` fails before a response.
    """
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise RestError(f"Refusing a non-HTTPS request: {url}")
    send_headers: Dict[str, str] = {}
    if fabric:
        send_headers[SKILL_HEADER] = SKILL_NAME
    send_headers.update(headers or {})

    with tempfile.TemporaryDirectory(prefix="context-authoring-") as work:
        argv = az_command() + ["rest", "--method", method.upper(), "--url", url,
                               "--resource", resource, "--verbose"]
        if send_headers:
            argv += ["--headers"] + [f"{k}={v}" for k, v in send_headers.items()]
        if body is not None:
            if isinstance(body, bytes):
                payload = body
            elif isinstance(body, str):
                payload = body.encode("utf-8")
            else:
                payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            body_path = os.path.join(work, "body.json")
            with open(body_path, "wb") as handle:
                handle.write(payload)
            argv += ["--body", f"@{body_path}"]
        if output_file:
            argv += ["--output-file", output_file]

        for attempt in range(retries + 1):
            try:
                proc = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True,
                                      text=True, encoding="utf-8", errors="replace", timeout=timeout)
            except subprocess.TimeoutExpired:
                raise RestError(f"{method.upper()} {url} timed out after {timeout:g} seconds.") from None
            status, response_headers = parse_verbose(proc.stderr)
            if proc.returncode == 0:
                text = "" if output_file else proc.stdout
                return Response(status=status or 200, headers=response_headers, text=text,
                                body=_parse_body(text))
            message = _error_text(proc.stderr)
            if status == 429 and attempt < retries:
                wait = retry_wait
                try:
                    wait = max(1.0, float(response_headers.get("retry-after", retry_wait)))
                except ValueError:
                    pass
                time.sleep(wait)
                continue
            detail = f" with HTTP {status}" if status else ""
            raise RestError(f"{method.upper()} {url} failed{detail}: {message}", status=status,
                            body=_error_body(message), headers=response_headers)
    raise RestError(f"{method.upper()} {url} failed after retries")  # pragma: no cover


def get(url: str, **kwargs: Any) -> Response:
    return request("GET", url, **kwargs)


def paged(url: str, **kwargs: Any) -> Iterator[Dict[str, Any]]:
    """Yield each page of a Fabric collection, following continuation links.

    A ``continuationUri`` must stay on the same scheme, host, and path as ``url``.
    """
    origin = urllib.parse.urlsplit(url)
    next_url: Optional[str] = url
    while next_url:
        page = get(next_url, **kwargs).body
        if not isinstance(page, dict):
            raise RestError(f"GET {next_url} did not return a JSON object.")
        yield page
        next_url = None
        if page.get("continuationUri"):
            candidate = urllib.parse.urlsplit(str(page["continuationUri"]))
            if (candidate.scheme != origin.scheme or candidate.netloc.lower() != origin.netloc.lower()
                    or candidate.username or candidate.path != origin.path):
                raise RestError("A continuation link pointed outside the resolved target collection; stopped.")
            next_url = urllib.parse.urlunsplit(candidate)
        elif page.get("continuationToken"):
            sep = "&" if "?" in url else "?"
            next_url = f"{url}{sep}continuationToken={urllib.parse.quote(str(page['continuationToken']), safe='')}"


def api_host_from_link(link: Optional[str]) -> Optional[str]:
    """Map a Fabric or Power BI portal URL to its Fabric REST API host.

    ``app`` and ``www`` select production; another environment prefix selects
    ``<prefix>api.fabric.microsoft.com``. Invalid origins raise without a production fallback.
    """
    if not link:
        return None
    parts = urllib.parse.urlsplit(link)
    host = (parts.hostname or "").lower()
    bad = (parts.scheme != "https" or parts.username or parts.password
           or (parts.port not in (None, 443)) or re.search(r"\s|\\", link))
    match = re.match(r"^([a-z](?:[a-z0-9-]{0,61}[a-z0-9])?)\.(?:powerbi\.com|fabric\.microsoft\.com)$", host)
    if bad or not match:
        raise ValueError("Use a Fabric or Power BI HTTPS portal URL without credentials or a nonstandard port.")
    prefix = match.group(1)
    if prefix in ("prod", "production", "api"):
        raise ValueError("Use a portal URL, not an API or environment alias.")
    if prefix in ("app", "www"):
        return "api.fabric.microsoft.com"
    return f"{prefix}api.fabric.microsoft.com"


def powerbi_host(fabric_host: str) -> str:
    """Return the Power BI REST host that pairs with a Fabric REST host."""
    return re.sub(r"fabric\.microsoft\.com$", "powerbi.com", fabric_host)


def resolve_api_host(link: Optional[str], explicit: Optional[str]) -> str:
    """Combine a portal link and an explicit ``--api-host`` into one validated Fabric host."""
    from_link = api_host_from_link(link)
    if explicit and from_link and explicit.strip().lower() != from_link:
        raise ValueError("--api-host must match the environment selected by the portal URL.")
    resolved = (explicit or from_link or "api.fabric.microsoft.com").strip().lower()
    if not re.match(r"^[a-z0-9-]+\.fabric\.microsoft\.com$", resolved):
        raise ValueError("--api-host must be a bare Fabric REST API host.")
    return resolved


def emit(result: Dict[str, Any], exit_code: int) -> None:
    """Print one compact JSON object and exit; the helpers' stdout contract."""
    sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    sys.exit(exit_code)


def write_json(path: str, value: Any) -> None:
    """Write UTF-8 JSON without a BOM, creating parent folders."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)
