# mashup-preview: Examples, M document patterns, Preview-Driven Authoring Loop

> **Read `references/authoring/mashup-preview.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Examples](#examples)
- [1. Basic call — 200 OK path](#1-basic-call--200-ok-path)
- [2. Polling a 202 LRO response](#2-polling-a-202-lro-response)
- [3. Detecting `PQ Arrow Metadata` errors on a 200 response](#3-detecting-pq-arrow-metadata-errors-on-a-200-response)
- [M document patterns](#m-document-patterns)
- [Probe a connection](#probe-a-connection)
- [Count rows of an existing query](#count-rows-of-an-existing-query)
- [First page of a remote source (capped)](#first-page-of-a-remote-source-capped)
- [Multi-source (privacy firewall)](#multi-source-privacy-firewall)
- [Preview-Driven Authoring Loop](#preview-driven-authoring-loop)
- [Minimal ordered steps](#minimal-ordered-steps)
- [ASCII chart preview (optional)](#ascii-chart-preview-optional)
- [Related references](#related-references)

## Examples

### 1. Basic call — 200 OK path

**bash / curl**

```bash
TOKEN=$(az account get-access-token --resource https://api.fabric.microsoft.com --query accessToken -o tsv)
WS=<workspace-guid>
DF=<dataflow-guid>

jq -n --arg q "Probe" --arg m 'section Section1;

shared Probe = Table.RowCount(#"My Query");' \
  '{QueryName: $q, customMashupDocument: $m}' > req.json

curl -sS -X POST \
  "https://api.fabric.microsoft.com/v1/workspaces/$WS/dataflows/$DF/executeQuery" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/vnd.apache.arrow.stream" \
  --data @req.json \
  --output result.arrow
```

**PowerShell**

```powershell
$token = (az account get-access-token --resource https://api.fabric.microsoft.com --query accessToken -o tsv)
$body = @{
    QueryName            = "Probe"
    customMashupDocument = "section Section1;`n`nshared Probe = Table.RowCount(#""My Query"");"
} | ConvertTo-Json
Invoke-WebRequest -Method POST `
  -Uri "https://api.fabric.microsoft.com/v1/workspaces/$WS/dataflows/$DF/executeQuery" `
  -Headers @{ Authorization = "Bearer $token"; Accept = "application/vnd.apache.arrow.stream" } `
  -ContentType "application/json" `
  -Body $body -OutFile result.arrow
```

**Python (`httpx` + `pyarrow`)**

```python
import httpx, io
import pyarrow.ipc as ipc

resp = httpx.post(
    f"https://api.fabric.microsoft.com/v1/workspaces/{ws}/dataflows/{df}/executeQuery",
    headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.apache.arrow.stream",
    },
    json={
        "QueryName": "Probe",
        "customMashupDocument": 'section Section1;\n\nshared Probe = Table.RowCount(#"My Query");',
    },
    timeout=120,
)
resp.raise_for_status()

buf = io.BytesIO(resp.content)
try:
    reader = ipc.open_stream(buf)
except Exception:
    buf.seek(0)
    reader = ipc.open_file(buf)
table = reader.read_all()
```

### 2. Polling a 202 LRO response

**bash / curl**

```bash
STATUS=$(curl -sS -D headers.txt -o result.arrow -w '%{http_code}' \
  -X POST "https://api.fabric.microsoft.com/v1/workspaces/$WS/dataflows/$DF/executeQuery" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/vnd.apache.arrow.stream" \
  --data @req.json)

if [ "$STATUS" = "202" ]; then
  LOC=$(grep -i '^location:' headers.txt | awk '{print $2}' | tr -d '\r')
  RETRY=$(grep -i '^retry-after:' headers.txt | awk '{print $2}' | tr -d '\r')
  while :; do
    sleep "${RETRY:-2}"
    STATUS=$(curl -sS -D headers.txt -o result.arrow -w '%{http_code}' \
      "$LOC" -H "Authorization: Bearer $TOKEN" -H "Accept: application/vnd.apache.arrow.stream")
    [ "$STATUS" = "200" ] && break
    [ "$STATUS" = "202" ] || { echo "Polling failed with HTTP $STATUS"; exit 1; }
    RETRY=$(grep -i '^retry-after:' headers.txt | awk '{print $2}' | tr -d '\r')
  done
fi
```

**PowerShell**

```powershell
$resp = Invoke-WebRequest -Method POST `
  -Uri "https://api.fabric.microsoft.com/v1/workspaces/$WS/dataflows/$DF/executeQuery" `
  -Headers @{ Authorization = "Bearer $token"; Accept = "application/vnd.apache.arrow.stream" } `
  -ContentType "application/json" -Body $body -OutFile result.arrow -PassThru

if ($resp.StatusCode -eq 202) {
    $location = $resp.Headers['Location']
    $retry    = [int]($resp.Headers['Retry-After'] | Select-Object -First 1)
    while ($true) {
        Start-Sleep -Seconds ([Math]::Max($retry, 2))
        $poll = Invoke-WebRequest -Method GET -Uri $location `
            -Headers @{ Authorization = "Bearer $token"; Accept = "application/vnd.apache.arrow.stream" } `
            -OutFile result.arrow -PassThru
        if ($poll.StatusCode -eq 200) { break }
        if ($poll.StatusCode -ne 202) { throw "Polling failed with HTTP $($poll.StatusCode)" }
        $retry = [int]($poll.Headers['Retry-After'] | Select-Object -First 1)
    }
}
```

**Python**

```python
import time, httpx

url = f"https://api.fabric.microsoft.com/v1/workspaces/{ws}/dataflows/{df}/executeQuery"
hdr = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.apache.arrow.stream"}

resp = httpx.post(url, headers=hdr, json=body, timeout=120)
while resp.status_code == 202:
    time.sleep(int(resp.headers.get("Retry-After", "2")))
    resp = httpx.get(resp.headers["Location"], headers=hdr, timeout=120)
resp.raise_for_status()
arrow_bytes = resp.content
```

### 3. Detecting `PQ Arrow Metadata` errors on a 200 response

See § Error handling — A (`mashup-preview.md` § error-handling) for the three detector snippets (bash, PowerShell, and Python). The Python `pyarrow` schema-metadata inspector is the **canonical** path — the bash `grep` detector is fast but fragile on schemas containing a column literally named `Error`, and the PowerShell regex detector loads the entire file into memory.

---

## M document patterns

<a id="hard-avoid-unbounded-production-volume-preview"></a>

### Probe a connection

```m
section Section1;
shared Probe = Lakehouse.Contents(null);
```

### Count rows of an existing query

```m
section Section1;
shared RowCount = Table.RowCount(#"My Query");
```

### First page of a remote source (capped)

```m
section Section1;
shared Sample =
    let
        S = Sql.Database("server", "db"),
        T = S{[Schema="dbo", Item="Orders"]}[Data],
        F = Table.FirstN(T, 100)
    in
        F;
```

> `executeQuery` returns the **full** evaluated dataset, not a sample. For high-volume sources, cap with `Table.FirstN`, predicate-push with `Value.NativeQuery(... "SELECT TOP N ...")`, or filter by a date predicate. Strip the cap before persisting the production mashup via `updateDefinition`.

### Multi-source (privacy firewall)

```m
[AllowCombine = true]
section Section1;
shared Joined =
    let
        A = Sql.Database("srv-a", "db-a"){[Schema="dbo", Item="Customers"]}[Data],
        B = Sql.Database("srv-b", "db-b"){[Schema="dbo", Item="Orders"]}[Data],
        J = Table.NestedJoin(A, "Id", B, "CustomerId", "B", JoinKind.LeftOuter)
    in
        J;
```

---

## Preview-Driven Authoring Loop

<a id="preview-driven-authoring-loop"></a>

When the change touches Power Query M (new query, edited mashup, new source, changed parameters), preview the candidate `customMashupDocument` against the dataflow's bound connections **before** persisting. Catches syntax, schema, and credential errors at authoring time.

> **Intent split.** This workflow is for the *pre-save* intent. To execute a **saved** query (`QueryName` only) or run an **ad-hoc read-only** `customMashupDocument` with no intent to persist, use `dataflows-cli consumption mode` (`../consumption.md#query-evaluation`).

### Minimal ordered steps

1. **Locate or create the dataflow shell** — `POST /v1/workspaces/{ws}/dataflows` with `{"displayName":"…"}` (SKILL.md Workflow A step 4).
2. **Ensure connections are bound** — for new credentialed sources, do a minimal `updateDefinition` with `queryMetadata.json connections[]` first (the "bootstrap save"). A `connections[]` array declared only in the initial create payload is **not** yet visible to `executeQuery`. See mashup-preview.md § Bootstrap branch (`mashup-preview.md#bootstrap-branch--new-dataflow--new-credentialed-source`).
3. **Compose the candidate `customMashupDocument`** as a complete `section Section1; ...` document. The request's `QueryName` (top-level, PascalCase) must match a `shared` member in the document. See mashup-preview.md § customMashupDocument format (`mashup-preview.md#custommashupdocument-format`).
4. **Preview** — `POST /v1/workspaces/{ws}/dataflows/{df}/executeQuery` with body `{"QueryName": "<name>", "customMashupDocument": "<section>"}`. Pass `--output-file results.arrow` — `az rest` writes the raw Apache Arrow IPC stream to disk. Arrow → CSV/pandas: dataflows-cli consumption mode § Query Evaluation (`../consumption.md#query-evaluation`).
5. **Validate the preview (two-tier — both required before persisting):**
   - **a. Embedded-error check.** HTTP 200 is **not** proof of success; engine errors are embedded inside the stream as `{"Error":"..."}`. Quick scan: `grep -q '"Error":"' results.arrow`. Canonical pyarrow detector inspects schema metadata — see mashup-preview.md § Error handling — A (`mashup-preview.md#detecting-failures-inside-the-arrow-body`).
   - **b. Render `head(10)` as a markdown table to the user.** The embedded-error check only catches engine-level failures (column not found, cast errors, SEM0100, etc.). It does **not** catch *silent-success* bugs: filter dropped all rows, wrong column referenced, wrong join key, off-by-one filter, wrong cast producing epoch dates. The 10-row visual lets the human verify shape, row count, and value sanity in seconds. Snippet + suppression rules: dataflows-cli consumption mode § Example 5b (`../consumption/examples.md#example-5b-render-query-results-as-a-markdown-table`).
   - **c. Probe for per-cell errors.** An errored cell serializes as an Arrow **null** — indistinguishable from a genuine null in the head(10) view. To disambiguate, wrap the cell in `try` and read the `[HasError]` field: `try <step>{N}[Col]` returns `[HasError = true, Error = [...]]` for an errored cell vs `[HasError = false, Value = ...]` otherwise; filter with `Table.SelectRows(<step>, each not (try [Col])[HasError])`. Detail: m-language.md § Per-cell errors (`m-language.md#per-cell-errors-in-column-transformations`).
6. **Persist via `updateDefinition`** — strip any preview-only `Table.FirstN` / `TOP N` / test-mode parameters from the saved mashup. Verify `queryMetadata.json connections[]` survived the full-replacement write before triggering refresh.

Skip the preview only for metadata-only edits (display name, schedule, `loadEnabled` toggle) or when the agent records an explicit skip reason (bootstrap, prohibitive cost, side-effecting source).

### ASCII chart preview (optional)

After the two-tier validation passes, optionally render the preview data as ASCII charts for visual validation:

- **Line chart** (time-series data): `references/authoring/charts/line_chart.py`
- **Horizontal bar chart** (categorical data): `references/authoring/charts/bar_chart.py`

Ask the user if they want chart visualizations before proceeding. If accepted, call `executeQuery` for each entity, parse the Arrow IPC stream, render the appropriate chart type, and ask the user to confirm before the final `updateDefinition`. Both chart scripts are pure Python 3 (no dependencies). For parameters and display guidelines, see chart-visualization.md (`../consumption/chart-visualization.md`).

---

## Related references

- connection-management.md (`connection-management.md`) — create and bind connections (Preconditions step 2)
- common/DATAFLOWS-AUTHORING-CORE.md § Power Query M Code Structure (`../../../../common/DATAFLOWS-AUTHORING-CORE.md#power-query-m-code-structure`) — section documents, multi-query patterns, parameter declarations
- dataflows-cli authoring mode SKILL.md (`../authoring.md`) — authoring workflow rules (when to preview, bootstrap-binding, hard-avoid for unbounded preview)
- dataflows-cli consumption mode SKILL.md § Query Evaluation (`../consumption.md#query-evaluation`) — Arrow → pandas, CSV conversion, custom-M variant
- authoring-script-templates.md (`authoring-script-templates.md`) — end-to-end smoke test, executable PowerShell variant
