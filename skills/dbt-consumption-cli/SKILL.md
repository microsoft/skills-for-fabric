---
name: dbt-consumption-cli
description: >
  List, inspect, monitor, and trigger Fabric dbt jobs (DataBuildToolJob) via read-only and
  run-focused CLI operations (az rest / curl). Enumerate dbt jobs across workspaces, decode
  the dbt content part (live name `dbt-content.json`) to inspect project, profile, and command
  settings, list the dbt project files (`Code/dbt/*`), check run history and status, poll active
  job instances, and trigger dbt job runs. Use when the
  user wants to: (1) list dbt jobs in a workspace, (2) inspect a dbt job definition (project
  type, adapter, command operation, model selection), (3) check job run history and status,
  (4) trigger a dbt job run, (5) monitor a running dbt job, (6) compare dbt job configurations
  across workspaces. Covers both Warehouse and native Lakehouse dbt adapters,
  adapter/runtime identification, Airflow-linked runs, and validation handoffs.
  Triggers: "dbt job status", "dbt run history", "list dbt jobs", "dbt job monitor", "check dbt
  run", "inspect dbt job", "dbt job definition", "trigger dbt job", "dbt job fabric".
---

> **Update Check — ONCE PER SESSION (mandatory)**
> The first time this skill is used in a session, run the **check-updates** skill before proceeding.
> - **GitHub Copilot CLI / VS Code**: invoke the `check-updates` skill (e.g., `/fabric-skills:check-updates`).
> - **Claude Code / Cowork / Cursor / Windsurf / Codex**: read the local `package.json` version, then compare it against the remote version via `git fetch origin main --quiet && git show origin/main:package.json` (or the GitHub API). If the remote version is newer, show the changelog and update instructions.
> - Skip if the check was already performed earlier in this session.

> **Telemetry — MANDATORY.** Every `api.fabric.microsoft.com` call must carry
> `x-ms-fabric-skill: dbt-consumption-cli` (`az rest`: `--headers "x-ms-fabric-skill=dbt-consumption-cli"`),
> including every LRO poll and retry. Snippets omit it — add it anyway.

> **CRITICAL NOTES**
> 1. To find the workspace details (including its ID) from workspace name: list all workspaces and, then, use JMESPath filtering
> 2. To find the item details (including its ID) from workspace ID, item type, and item name: list all items of that type in that workspace and, then, use JMESPath filtering

# dbt Jobs — Consumption via CLI

> **Related skills** — use `dbt-authoring-cli` to create/configure jobs or author models. Use `sqldw-cli` consumption mode for Warehouse/SQL-endpoint output validation, `spark-cli` for Lakehouse Delta/Spark checks, and `semantic-model-authoring` for Direct Lake framing, refresh and DAX validation. Inspection is read-only; trigger a run only when explicitly requested and the target/side effects are confirmed.

## Table of Contents

| Task | Reference | Notes |
|---|---|---|
| Retrieve a complete definition | [definition-workflow.md](../dbt-authoring-cli/references/definition-workflow.md) | **Read before getDefinition**; both response modes, result retrieval, exact content paths |
| Lakehouse adapter, Airflow and Direct Lake | [lakehouse-airflow.md](../dbt-authoring-cli/references/lakehouse-airflow.md) | Engine distinction, provider job type and validation handoffs |
| Artifacts, Git-sourced jobs and schedules | [project-patterns.md](../dbt-authoring-cli/references/project-patterns.md) | Run evidence and source/schedule inspection |
| Finding Workspaces and Items in Fabric | [COMMON-CLI.md § Finding Workspaces and Items in Fabric](../../common/COMMON-CLI.md#finding-workspaces-and-items-in-fabric) | **Mandatory** — *READ link first* |
| Fabric Topology & Key Concepts | [COMMON-CORE.md § Fabric Topology & Key Concepts](../../common/COMMON-CORE.md#fabric-topology--key-concepts) ||
| Environment URLs | [COMMON-CORE.md § Environment URLs](../../common/COMMON-CORE.md#environment-urls) ||
| Authentication & Token Acquisition | [COMMON-CORE.md § Authentication & Token Acquisition](../../common/COMMON-CORE.md#authentication--token-acquisition) | Wrong audience = 401; read before any auth issue |
| Core Control-Plane REST APIs | [COMMON-CORE.md § Core Control-Plane REST APIs](../../common/COMMON-CORE.md#core-control-plane-rest-apis) | Includes pagination, LRO polling, and rate-limiting patterns |
| Job Execution | [COMMON-CORE.md § Job Execution](../../common/COMMON-CORE.md#job-execution) | LRO polling patterns |
| Tool Selection Rationale | [COMMON-CLI.md § Tool Selection Rationale](../../common/COMMON-CLI.md#tool-selection-rationale) ||
| Authentication Recipes | [COMMON-CLI.md § Authentication Recipes](../../common/COMMON-CLI.md#authentication-recipes) | `az login` flows and token acquisition |
| Fabric Control-Plane API via `az rest` | [COMMON-CLI.md § Fabric Control-Plane API via az rest](../../common/COMMON-CLI.md#fabric-control-plane-api-via-az-rest) | **Always pass `--resource`**; includes pagination and LRO helpers |
| Job Execution (CLI) | [COMMON-CLI.md § Job Execution](../../common/COMMON-CLI.md#job-execution) ||
| Gotchas & Troubleshooting (CLI-Specific) | [COMMON-CLI.md § Gotchas & Troubleshooting (CLI-Specific)](../../common/COMMON-CLI.md#gotchas--troubleshooting-cli-specific) | `az rest` audience, shell escaping, token expiry |
| Quick Reference | [COMMON-CLI.md § Quick Reference](../../common/COMMON-CLI.md#quick-reference) | `az rest` template + token audience/tool matrix |
| dbt Job REST API Spec | [Microsoft Docs](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/dbtjob-definition) | Official definition spec |
| dbt Job Overview | [Microsoft Docs](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-overview) | Feature overview, supported adapters, runtime |
| dbt Job How-To | [Microsoft Docs](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-how-to) | Supported commands, create, schedule, monitor |
| dbt Job Configure | [Microsoft Docs](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-configure) | Profile settings, adapter change, advanced settings |

---

## Tool Stack

| Tool | Role | Install |
|---|---|---|
| `az` CLI | **Primary**: Auth (`az login`), Fabric REST API via `az rest` | Pre-installed in most dev environments |
| `curl` | Alternative HTTP client for REST calls | Pre-installed |
| `jq` | Parse JSON responses, extract fields, format output | Pre-installed or trivial |
| `base64` | Decode definition parts from base64 | Built into bash; PowerShell uses `[Convert]::FromBase64String` |
| `bash`/`pwsh` | Script execution | Pre-installed |

> **Agent check** — verify before first operation:
> ```bash
> az account show >/dev/null 2>&1 || echo "RUN: az login"
> command -v jq >/dev/null 2>&1 || echo "INSTALL: apt-get install jq OR brew install jq"
> ```

---

## Connection

### Resolve Workspace ID and Job ID

Per [COMMON-CLI.md](../../common/COMMON-CLI.md) Finding Workspaces and Items in Fabric:

```bash
# Find workspace ID by name
WS_ID=$(az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces" \
  --query "value[?displayName=='My Workspace'].id" --output tsv)

# Find dbt job ID by name within workspace
JOB_ID=$(az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items?type=DataBuildToolJob" \
  --query "value[?displayName=='MyDbtJob'].id" --output tsv)
```

### Reusable Connection Variables

```bash
WS_ID="<workspaceId>"
JOB_ID="<dbtJobItemId>"
API="https://api.fabric.microsoft.com/v1"
RESOURCE="https://api.fabric.microsoft.com"
```

---

## Agentic Exploration ("Explore My dbt Jobs")

### Supported Commands Reference

| Operation | What it does |
|---|---|
| `run` | Runs all SQL models in dependency order |
| `build` | Builds models + seeds + tests in a single pass |
| `seed` | Loads CSV files from `seeds/` directory as managed tables |
| `test` | Runs schema and data tests defined in `schema.yml` |
| `compile` | Generates compiled SQL without executing transformations |
| `snapshot` | Captures slowly changing dimensions over time |

### Discovery Sequence

Run these in order to fully explore dbt jobs in a workspace.

```bash
# 1. List workspaces → find target
az rest --method get --resource "https://api.fabric.microsoft.com" \
  --url "$API/workspaces" --query "value[].{name:displayName, id:id}" -o table

# 2. List all dbt jobs in workspace
az rest --method get --resource "https://api.fabric.microsoft.com" \
  --url "$API/workspaces/$WS_ID/items?type=DataBuildToolJob" \
  --query "value[].{name:displayName, id:id, desc:description}" -o table

# 3. Get dbt job properties
az rest --method get --resource "https://api.fabric.microsoft.com" \
  --url "$API/workspaces/$WS_ID/items/$JOB_ID"

```

4. Read [definition-workflow.md](../dbt-authoring-cli/references/definition-workflow.md)
and run its retrieval/inspection block with `$SkillName='dbt-consumption-cli'`.
Present the decoded `$content` and project file paths. Do **not** run its update
block for inspection.

```bash
# 5. Check job run history
az rest --method get --resource "https://api.fabric.microsoft.com" \
  --url "$API/workspaces/$WS_ID/items/$JOB_ID/jobs/instances" \
  --query "value[].{status:status, type:jobType, start:startTimeUtc, end:endTimeUtc, error:failureReason}" -o table
```

### Agentic Workflow

1. **Discover** → Steps 1–3 to list and identify dbt jobs.
2. **Inspect** → Step 4 to understand project type, adapter, command, and model selection.
3. **Monitor** → Step 5 for run history and error patterns.
4. **Iterate** → Drill into specific failures or configuration details.
5. **Present** → Summarize findings or generate a comparison table across jobs.
> **Monitoring note**: Job instance status and `failureReason` are job-level evidence, not equivalents of the UI's per-model Lineage, Compiled SQL, and Run Results views. Use authorized run output/logs and `run_results.json`/`manifest.json` when available; report missing artifacts rather than inferring model-level success from a job-level response.
---

## Gotchas, Rules, Troubleshooting

### MUST DO

- **Always `az login` first** — `az rest` uses the active session. No session → cryptic failure.
- **Always `--resource "https://api.fabric.microsoft.com"`** — wrong audience = 401.
- **Handle pagination** — repeat requests with `continuationToken` until absent/null.
- **Handle both getDefinition response modes** — synchronous definition or `202` followed by polling and result retrieval. Use the shared reference; never decode an operation-status body.
- **Discover the content-part name** — it is `dbt-content.json` on the live API (docs say `dbtjob-content.json`); decode whatever `getDefinition` returns rather than hardcoding.
- **Decode base64 before inspecting** — the content part is base64-encoded in the definition.
- **Use POST for `getDefinition`** — it is NOT a GET endpoint.
- **Use the dedicated execute endpoint for CLI runs** — `POST …/dataBuildToolJobs/{id}/jobs/execute/instances`. The Airflow provider uses `job_type="DataBuildToolJob"`; do not confuse it with older generic REST `jobType=Execute` examples.
- **Confirm run authorization and target** — the dedicated execute API documents Member or higher and `Item.Execute.All`; inspection itself does not authorize a run.

### AVOID

- **Hardcoded GUIDs** — always discover via list-then-filter pattern.
- **Assuming `getDefinition` is GET** — it is POST (common mistake; GET returns 405).
- **Ignoring pagination** — list endpoints may return partial results.
- **Polling too aggressively** — respect `Retry-After` headers on 429s.

### PREFER

- **`az rest` over raw `curl`** — handles auth automatically.
- **List-then-filter pattern** — no server-side name filter for items; filter client-side by `displayName`.
- **Exponential backoff** for job polling — 15s → 30s → 60s cap.
- **`jq` for response parsing** — cleaner than shell string manipulation.
- **JMESPath `--query`** for simple field extraction directly in `az rest`.
- **Env vars** (`WS_ID`, `JOB_ID`, `API`, `RESOURCE`) for script reuse.

### TROUBLESHOOTING

| Symptom | Cause | Fix |
|---|---|---|
| `401 Unauthorized` | Token expired or wrong audience | `az login`; ensure `--resource "https://api.fabric.microsoft.com"` |
| `403 Forbidden` | Insufficient role, scopes or item access | Check the requested endpoint's permissions; execute has stricter requirements than inspection |
| `404 Not Found` | Wrong workspace or item ID | Re-discover via list items with `type=DataBuildToolJob` |
| `getDefinition` returns `202` | LRO pattern | Poll `Location` until complete, then fetch the result `Location` |
| Empty job list | No matching accessible jobs or incomplete discovery | Finish pagination and check workspace/access; do not assume preview-only opt-in |
| Base64 decode shows invalid JSON | Content encoding issue | Try `base64 -d` (Linux) or `[Convert]::FromBase64String` (PowerShell) |
| `429 TooManyRequests` | Rate limited | Respect `Retry-After` header; implement exponential backoff |
| Job history shows no entries | No retained/accessible runs | Report that finding; do not trigger a run unless requested |
| 400 on run trigger | Incorrect surface or job type | Prefer dedicated execute; distinguish REST from Airflow provider values |
| Content part missing or ambiguous | Unexpected definition contract | Accept exactly one `dbt-content.json` or `dbtjob-content.json`; fail explicitly otherwise |

---

## Examples

### Example 1: List All dbt Jobs in a Workspace

```bash
az rest --method get \
  --url "https://api.fabric.microsoft.com/v1/workspaces/${WS_ID}/items?type=DataBuildToolJob" \
  --resource "https://api.fabric.microsoft.com" \
  --query "value[].{Name:displayName, Id:id}" -o table
```

### Example 2: Inspect a dbt Job Definition

After the shared retrieval block (inspection only):

```powershell
$content | Select-Object project, profile, command
$definition.definition.parts | Select-Object path, payloadType
```

Redact sensitive fields if an existing definition contains credentials.
Keep project location distinct from target adapter; do not infer Lakehouse
execution from `projectType=Lakehouse` alone.

### Example 3: Check dbt Job Run History

```bash
# Get recent job instances with status and timing
az rest --method get \
  --url "https://api.fabric.microsoft.com/v1/workspaces/${WS_ID}/items/${JOB_ID}/jobs/instances" \
  --resource "https://api.fabric.microsoft.com" \
  --query "value[].{Status:status, Start:startTimeUtc, End:endTimeUtc, Error:failureReason}" -o table
```

### Example 4: Trigger a dbt Job Run and Monitor

Initialize `$headers`, `$WS_ID` and `$JOB_ID` as in the shared definition
reference, using the active skill's attribution header. Run only after explicit
approval; do not automatically retry the POST after an ambiguous network error.

```powershell
function Invoke-DbtJobRun {
    param(
        [Parameter(Mandatory)][string]$WorkspaceId,
        [Parameter(Mandatory)][string]$JobId,
        [Parameter(Mandatory)][hashtable]$Headers
    )

    $uri = "https://api.fabric.microsoft.com/v1/workspaces/$WorkspaceId/dataBuildToolJobs/$JobId/jobs/execute/instances"
    $response = Invoke-WebRequest -Uri $uri -Method Post -Headers $Headers -TimeoutSec 60 -MaximumRedirection 0
    $location = [string](@($response.Headers['Location'])[0])
    if ($response.StatusCode -ne 202 -or -not $location) {
        throw "Run trigger did not return 202 and a job-instance Location: $($response.Content)"
    }
    $target = [uri]$location
    if ($target.Scheme -ne 'https' -or $target.Host -ne 'api.fabric.microsoft.com' -or
        -not $target.IsDefaultPort -or $target.UserInfo) {
        throw 'Refusing to send Fabric credentials to a non-Fabric polling location.'
    }
    $deadline = [DateTime]::UtcNow.AddHours(1)
    $delay = 15
    $retryAfter = [string](@($response.Headers['Retry-After'])[0])
    if ($retryAfter) { $delay = [int]$retryAfter }
    while ($true) {
        if ($delay -lt 0 -or [DateTime]::UtcNow.AddSeconds($delay) -ge $deadline) {
            throw "Run polling timed out. The job may still be running: $location"
        }
        Start-Sleep -Seconds $delay
        $response = Invoke-WebRequest -Uri $location -Method Get -Headers $Headers -TimeoutSec 60 -MaximumRedirection 0
        $result = $response.Content | ConvertFrom-Json
        switch ($result.status) {
            'Completed' { return $result }
            { $_ -in @('Failed', 'Cancelled', 'Canceled', 'Deduped') } {
                throw ($result | ConvertTo-Json -Depth 100 -Compress)
            }
            { $_ -in @('NotStarted', 'InProgress') } { }
            default { throw "Unexpected job status: $($response.Content)" }
        }
        $delay = [Math]::Min([Math]::Max($delay * 2, 15), 60)
        $retryAfter = [string](@($response.Headers['Retry-After'])[0])
        if ($retryAfter) { $delay = [Math]::Max($delay, [int]$retryAfter) }
    }
}

$result = Invoke-DbtJobRun -WorkspaceId $WS_ID -JobId $JOB_ID -Headers $headers
$result | Select-Object id, status, startTimeUtc, endTimeUtc, failureReason
```

Reference: [Run on-demand execute](https://learn.microsoft.com/en-us/rest/api/fabric/databuildtooljob/background-jobs/run-on-demand-execute).
A timeout does not cancel the job. For `Deduped`, identify the existing run
before reporting success. Read HTTP errors explicitly; for 429, wait at least
`Retry-After` before the next request. Resume monitoring a known instance rather
than submitting a second run.

### Example 5: Compare dbt Job Configurations Across Workspaces

```bash
# Collect and compare definitions from two workspaces
for WS in "$WS_ID_1" "$WS_ID_2"; do
  echo "=== Workspace: $WS ==="
  az rest --method get \
    --url "https://api.fabric.microsoft.com/v1/workspaces/$WS/items?type=DataBuildToolJob" \
    --resource "https://api.fabric.microsoft.com" \
    --query "value[].{Name:displayName, Id:id}" -o table
done
```
