# executeQuery — Fabric Dataflow Mashup Preview API

## What this is

Fabric Dataflow Gen2 exposes a mashup engine endpoint that evaluates a Power Query M document against a **specific dataflow's bound connections** and returns the result as an Apache Arrow IPC byte stream. There is no persistence and no refresh; this is the read-side mashup engine, suitable both for ad-hoc query execution against a saved dataflow and for previewing candidate M before persisting it via `updateDefinition`.

This file is the **canonical API reference** for `executeQuery`. End-to-end recipes (bash + PowerShell smoke tests) live in [authoring-script-templates.md](authoring-script-templates.md); Arrow → CSV / pandas conversion lives in [dataflows-cli consumption mode § Query Evaluation](../consumption.md#query-evaluation).

---

## Vocabulary -- name the things you send

When you explain or use this API, surface the **exact** literal names below; do not paraphrase, abbreviate, or invent variants. The smoke tests and reviewers grep for these literals.

| Literal | What it is | Where it appears |
|---|---|---|
| `executeQuery` (singular) | The preview endpoint path segment. **Not** `executeQueries`, **not** `ExecuteQuery`. | URL path: `.../dataflows/{dataflowId}/executeQuery` |
| `QueryName` | Top-level request-body field naming the `shared` member to evaluate. Microsoft Learn documents this field as `queryName`; it is case-insensitive on the wire, and the repo's live-verified examples use PascalCase `QueryName`. | JSON request body |
| `customMashupDocument` | Top-level request-body field carrying the **complete** `section Section1; ...` M document being previewed. **Not** `mashupDocument`, **not** `MashupDocument`, **not** `query`, **not** base64-encoded -- it is a plain UTF-8 string. | JSON request body |
| `mashup.pq` | The saved part path inside the dataflow definition. The M body you pass as `customMashupDocument` during preview is the same body you base64-encode into the `mashup.pq` part when you persist via `updateDefinition`. | Definition `parts[].path` |
| `queryMetadata.json` | The saved part holding `connections[]`, `queriesMetadata`, and `formatVersion`. | Definition `parts[].path` |

**Preview-vs-save loop in one sentence**: build candidate M -> POST it as `customMashupDocument` to `executeQuery` -> inspect Arrow + render `head(10)` -> on success, base64-encode the same M into the `mashup.pq` part and POST to `updateDefinition`.

---

## Endpoint

```
POST https://api.fabric.microsoft.com/v1/workspaces/{workspaceId}/dataflows/{dataflowId}/executeQuery
```

| Header | Value |
|---|---|
| `Authorization` | `Bearer <fabric-aad-token>` |
| `Content-Type` | `application/json` |
| `Accept` | `application/vnd.apache.arrow.stream` (server may also accept `application/octet-stream`) |

**Timeout budget**: 30 s+ for synchronous responses (server-side evaluation can be slow on cold cache). Long-running evaluations return `202 Accepted` with a polling URL — see [Status codes](#status-codes).

---

## Auth

- AAD/Entra access token. Audience: **Power BI** (`https://analysis.windows.net/powerbi/api`, **no** trailing slash) for `ClusterId` lookups against `api.powerbi.com/v2.0/...`; **Fabric** (`https://api.fabric.microsoft.com/`) for `executeQuery` against `api.fabric.microsoft.com/v1/...`.
- The Fabric audience is **also accepted** for `api.powerbi.com` v2 calls in current tenants — convenient when a script already holds a Fabric token — but the Power BI audience is the safe default and the only form documented to always work. If a v2 call fails with `AADSTS500011`, the token audience is wrong (or carries a trailing slash).
- Token expiry is typically 1 h. Refresh before the request if less than 5 minutes remain.
- **Required permissions**: caller must have read access to the workspace **and** the dataflow's bound connections must be accessible to the caller's identity (cloud connections) or via a configured gateway (on-prem sources).

---

## Preconditions

<a id="bootstrap-branch--new-dataflow--new-credentialed-source"></a>

1. **Dataflow exists** in the target workspace.
2. **Connections bound** — every data source referenced by the M document must have a connection bound to the dataflow via its `queryMetadata.json connections[]` array. Binding is persisted through `updateDefinition`, **not** through this endpoint; `executeQuery` cannot accept ad-hoc credentials. See [connection-management.md](connection-management.md) for the create + bind workflow.
3. **Cloud connection JSON form** — each bound cloud connection is stored as a JSON string of the form `{"ClusterId":"<guid>","DatasourceId":"<guid>"}`. `ClusterId` is obtained from Power BI v2: `GET https://api.powerbi.com/v2.0/myorg/me/gatewayClusterDatasources` (list + filter; per-id v1.0 lookups are unreliable for cloud connections — see [authoring-cli-quickref.md § ClusterId resolution](authoring-cli-quickref.md)).
4. **Multi-source / privacy firewall** — for queries that combine multiple sources, declare the section attribute `[AllowCombine = true]` at the top of the `customMashupDocument`; otherwise the privacy firewall blocks evaluation. See [M document patterns § Multi-source](#m-document-patterns).

---

## Request body

<a id="custommashupdocument-format"></a>

| Field | Type | Required | Notes |
|---|---|---|---|
| `QueryName` | string | Yes | Must name a `shared` member declared in the dataflow's persisted `mashup.pq` (when `customMashupDocument` is omitted) or in the supplied `customMashupDocument`. The wire field is case-insensitive — `queryName` is also accepted. The repo standard is **PascalCase `QueryName`**; live-verified examples use that form. |
| `customMashupDocument` | string | Optional | When omitted, the endpoint executes the persisted query identified by `QueryName`. When provided, it must be a **complete `section Section1; …` document** — see below. |

> **Anti-pattern — `{"queries":[…]}` array body shape.** Wrapping the call in an array (`{"queries":[{"queryName":"X"}]}` or `{"queries":[{"QueryName":"X"}]}`) always returns `400 DataflowExecuteQueryError: Invalid query name`, regardless of inner casing — the endpoint accepts exactly one query per call and does **not** read fields nested inside a `queries` array. Live-verified 2026-05-19.

### The auto-wrap rule (client-side)

The endpoint does **not** auto-wrap raw expressions into a section document — clients must do so. Replicate this rule when assembling the body:

```text
if customMashupDocument starts with "section " (case-insensitive):
    send as-is
else:
    send: "section Section1;\n\nshared {QueryName} = {trimmed expression};"
```

### customMashupDocument requirements

- Begins with `section Section1;` (or another section name — `Section1` is conventional).
- Every `shared` member is terminated with `;`.
- The `QueryName` request field names a `shared` member declared in the document. Mismatch returns `DataflowExecuteQueryError`.
- Non-identifier names use quoted identifiers: `shared #"Sales Query" = ...;` with `"QueryName": "Sales Query"`.
- All dependencies (parameters, helper functions, other queries) must be declared in the same document. The persisted `mashup.pq` is **not** merged in at evaluation time; the supplied document is evaluated standalone.

---

## Response

- **200 OK** — response body is a raw Apache Arrow IPC byte stream. `Content-Type: application/vnd.apache.arrow.stream`. There is no JSON envelope; do not pipe through `jq`. Capture with `--output-file` (`az rest`) or `--output`/`-OutFile` (`curl` / `Invoke-WebRequest`). The first four bytes are the IPC continuation marker `FF FF FF FF`.
- **202 Accepted** — evaluation has been accepted but is running asynchronously. Headers carry `Location` (polling URL), `x-ms-operation-id` (correlation), and `Retry-After` (seconds). Poll the `Location` until it returns a terminal `200`.
- **`PQ Arrow Metadata` column** — every response carries a trailing column named `PQ Arrow Metadata`. On success it is empty (or carries non-error metadata only); on a 200-path execution error it carries the error JSON literal. See [Error handling — A](#error-handling).

### Decoding the Arrow stream

Try `pyarrow.ipc.open_stream` first. Some Fabric responses use the Arrow **file** format rather than the stream format — fall back to `pyarrow.ipc.open_file` if the stream reader rejects the header.

```python
import io, pyarrow as pa, pyarrow.ipc as ipc

buf = io.BytesIO(response_bytes)
try:
    reader = ipc.open_stream(buf)
except pa.lib.ArrowInvalid:
    buf.seek(0)
    reader = ipc.open_file(buf)
table = reader.read_all()
```

Each Arrow column maps to a column of the evaluated M query; types are Arrow primitives (`int32`, `int64`, `string`, `timestamp`, `decimal`, …). An empty table is a valid result — it means the M evaluated to a 0-row table, not an error.

> **Showing results to the user.** Decoding into a `pyarrow.Table` is only half the validation. After the embedded-error check passes, render `head(10)` as a markdown table in chat so the human can spot silent-success bugs (filter dropped all rows, wrong column, off-by-one, wrong cast). Canonical snippet + suppression rules: [dataflows-cli consumption mode § Example 5b — Render Query Results as a Markdown Table](../consumption/examples.md#example-5b-render-query-results-as-a-markdown-table).

---

## Status codes

| Code | Meaning | Action |
|---|---|---|
| **200 OK** | Synchronous result; body is the Arrow IPC stream | Parse; **also inspect the `PQ Arrow Metadata` column for embedded errors** ([§ Error handling — A](#error-handling)) |
| **202 Accepted** | Asynchronous evaluation in progress | Poll the `Location` URL until terminal; honor `Retry-After` between polls; use `x-ms-operation-id` for correlation |
| **400 Bad Request** | `DataflowExecuteQueryError` — invalid/empty `QueryName`, the **`{"queries":[…]}` array body shape** (always returns `"Invalid query name"`), invalid `customMashupDocument`, or `QueryName` not found in the persisted mashup (or in the supplied document; surfaced as `QueryNotFound` inside `message`) | Fix the request body; do **not** auto-retry |
| **401 Unauthorized** | Token expired or wrong audience | Refresh the token; retry **once** |
| **403 Forbidden** | Caller lacks access to the workspace, dataflow, or one of the bound connections | Fix permissions; do **not** auto-retry |
| **404 Not Found** | Workspace or dataflow ID does not exist | Fix the IDs; do **not** auto-retry |
| **429 Too Many Requests** | Throttled by the service rate limit | Wait `Retry-After` seconds; retry |
| **500 / 503** | Transient server-side failure | Exponential backoff `1s, 2s, 4s`; max 3 retries |

Non-200 responses carry a standard Fabric `ErrorResponse` JSON envelope; the most common `errorCode` is `DataflowExecuteQueryError`.

---

## Error handling

`executeQuery` exposes **two distinct error surfaces**. Naive callers that check only the HTTP status will silently treat in-stream failures as success.

<a id="detecting-failures-inside-the-arrow-body"></a>

### A. 200 OK with embedded `PQ Arrow Metadata` error

The trailing `PQ Arrow Metadata` column is present on every response. On a 200-path execution or streaming error it carries a JSON literal of the form `{"Error":"<engine message>"}`. On success the column is empty (or carries non-error metadata only). Naive callers that check only the HTTP status will silently treat in-stream failures as success.

Verified shape:

```text
{"Error":"Request is invalid and cannot be processed: Semantic error: SEM0100: 'where' operator: Failed to resolve column or scalar expression named 'TIMESTAMP_TYPO'"}
```

Detector — bash (fast scan, fragile on schemas containing a column literally named `Error`):

```bash
if grep -q '"Error":"' result.arrow; then
  python3 - <<'PY' result.arrow
import re, sys
raw = open(sys.argv[1], "rb").read().decode("utf-8", errors="replace")
m = re.search(r'\{"Error":"[^"]+"\}', raw)
print("PREVIEW FAILED:", m.group(0) if m else "(error marker present, JSON not parsed)")
PY
  exit 1
fi
```

Detector — PowerShell:

```powershell
$raw = [Text.Encoding]::UTF8.GetString([IO.File]::ReadAllBytes("result.arrow"))
$err = [Regex]::Match($raw, '\{"Error":"[^"]+"\}').Value
if ($err) {
    Write-Error "Preview failed: $err"
    exit 1
}
```

Detector — Python with `pyarrow` (**canonical** — inspects schema metadata instead of scanning bytes):

```python
import json, pyarrow as pa, pyarrow.ipc as ipc

with open("result.arrow", "rb") as f:
    try:
        reader = ipc.open_stream(f)
    except pa.lib.ArrowInvalid:
        f.seek(0)
        reader = ipc.open_file(f)
    md = reader.schema.metadata or {}

for v in md.values():
    s = v.decode("utf-8", errors="replace")
    if '"Error"' in s:
        try:
            msg = json.loads(s)["Error"]
        except (ValueError, KeyError):
            msg = s[:200]
        raise SystemExit(f"Preview failed: {msg}")
```

### B. Non-200 with `ErrorResponse` JSON envelope

`400 / 401 / 403 / 404 / 429 / 5xx` responses carry a JSON `ErrorResponse` body with this shape:

```json
{
  "requestId": "<guid>",
  "errorCode": "DataflowExecuteQueryError",
  "message": "ErrorCode: PqoEvaluateStreamBadRequest, ErrorDetails: InternalErrorCode: <code>, Message: {...}",
  "isRetriable": false
}
```

The top-level `errorCode` is the broad classifier; nested inside `message` is a more specific `InternalErrorCode` that pinpoints the cause. Honor `isRetriable` directly when present — it is the service's own retry directive.

Observed `InternalErrorCode` values for `DataflowExecuteQueryError`:

| `InternalErrorCode` | Wire-level cause |
|---|---|
| `RewriteDocumentFailed` / `QueryNotFound` | `QueryName` field does not name a `shared` member in `customMashupDocument` (or in the persisted `mashup.pq` when `customMashupDocument` is omitted) |
| `ReinterpretRequestFailed` | `customMashupDocument` failed to parse — missing `section` header, missing `;` terminator, or other M syntax error |
| `EvaluationError` (`Message: Evaluation result error code: TimedOut`) | Underlying source evaluation exceeded the server-side `executeQuery` budget (~90s observed for Kusto-backed queries). **Recovery**: re-issue the request with `customMashupDocument` set to the full persisted `mashup.pq` **plus** an appended probe that caps the target query — `shared __PreviewCap = Table.FirstN(<TargetQuery>, 10);` — and `QueryName: "__PreviewCap"`. The cap pushes down for most connectors and avoids materialising the unbounded source. Use this whenever a heavy persisted query needs human-visible sampling (Example 5b in dataflows-cli consumption mode) but is too expensive to evaluate end-to-end. |

### Retry policy

- **Auto-retry**: `401` (after refreshing the token, max 1 retry), `429` (honor `Retry-After`), `500/503` (exponential backoff `1s, 2s, 4s`, max 3 retries).
- **Do NOT auto-retry**: `400`, `403`, `404` — these are deterministic client errors. The service signals this directly via `"isRetriable": false` in the ErrorResponse body; clients can honor that flag instead of hard-coding status-code logic.
- **202 LRO**: poll `Location` until terminal; honor `Retry-After` between polls if returned.

---

## Sequencing constraints

1. Bind connections to the dataflow via `updateDefinition` **before** calling `executeQuery`. The endpoint cannot accept ad-hoc credentials.
2. **`customMashupDocument` is the only draft / preview mode.** When supplied, the endpoint evaluates the candidate document on demand against the dataflow's bound connection context.
3. Without `customMashupDocument`, `executeQuery` runs the latest **persisted** `shared <QueryName>` member. There is no implicit draft state for saved-but-not-committed changes.
4. `executeQuery` is **read-only**. To materialize results to a destination, trigger a refresh job afterward — see [dataflows-cli authoring mode SKILL.md § Refresh](../authoring.md).

---

## Examples

See [mashup-preview-examples.md](mashup-preview-examples.md): 1. Basic call — 200 OK path; 2. Polling a 202 LRO response; 3. Detecting `PQ Arrow Metadata` errors on a 200 response.

## M document patterns

See [mashup-preview-examples.md](mashup-preview-examples.md): Probe a connection; Count rows of an existing query; First page of a remote source (capped).

## Common error codes

| Surface | Code / message | Likely cause | Fix |
|---|---|---|---|
| `ErrorResponse` 400 | `DataflowExecuteQueryError` + `InternalErrorCode: RewriteDocumentFailed` / `Code: QueryNotFound` | `QueryName` field does not match a `shared` member in `customMashupDocument` (or in the persisted `mashup.pq` if `customMashupDocument` is omitted) | Match exactly; use quoted identifiers (`shared #"Sales Query" = ...;` ↔ `"QueryName": "Sales Query"`) |
| `ErrorResponse` 400 | `DataflowExecuteQueryError` + `InternalErrorCode: ReinterpretRequestFailed` (often with nested `SyntaxError[(row,col)-...]`) | Missing `section Section1;` header, missing `;` terminator, or a referenced helper / parameter is not included in the document | Validate locally; ensure the document is self-contained — declare all parameters and helper functions in the same section |
| `ErrorResponse` 403 | Access denied | Caller lacks Contributor on the dataflow, or a bound connection is not shared with the caller | Confirm role assignment; verify connection sharing |
| 200 + embedded `{"Error":"Credentials are required to connect to the <source> source"}` | Connection not bound to the dataflow at evaluation time, or the bound `connectionId` is invalid | Bind the connection via `updateDefinition` first ([Preconditions § 2](#preconditions)); verify `connectionId` resolves via `GET /v1/connections` |
| 200 + embedded `{"Error":"Timeout..."}` | Unbounded evaluation against a high-volume source | Cap with `Table.FirstN`, push a `TOP N` predicate via `Value.NativeQuery`, or add a date filter |

---

## Preview-Driven Authoring Loop

See [mashup-preview-examples.md](mashup-preview-examples.md): Minimal ordered steps; ASCII chart preview (optional).

## Related references

See [mashup-preview-examples.md](mashup-preview-examples.md).
