# pipeline-diagnosis: Step P2 — Query Activity Runs

> **Read `references/operations/pipeline-diagnosis.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Step P2 — Query Activity Runs](#step-p2--query-activity-runs)

## Step P2 — Query Activity Runs

Use the public `queryActivityRuns` API to get all activities within the pipeline run. This returns activity details including Spark session IDs, notebook item IDs, parameters, error details, and tracebacks — everything needed for diagnosis.

**API endpoint** ([docs](https://learn.microsoft.com/en-us/fabric/data-factory/pipeline-rest-api)):

```
POST $FABRIC_API_URL/workspaces/$workspaceId/datapipelines/pipelineruns/$jobInstanceId/queryactivityruns
```

**Shell escaping**: In PowerShell, inline JSON bodies for `az rest` **must** use escaped double quotes inside double-quoted strings (`"{`\"key`\":`\"value`\"}"`) or use a `--body @file.json` approach. Single-quoted strings with inner double quotes (`'{"key":"value"}'`) work correctly in PowerShell but may fail if the shell double-processes escapes.

**PowerShell `&` in URLs**: The `&` character in URL query parameters (e.g., `?type=driver&fileName=stderr`) is interpreted as PowerShell's call operator, breaking the URL. For Spark Monitoring endpoints that require multiple query params, write the URL to a variable first or use `--url-parameters`:

```powershell
# BROKEN: PowerShell treats & as call operator
az rest --url "https://...?type=driver&fileName=stderr"

# WORKAROUND: Use a JSON body file or single-param endpoints when possible
# The Spark Monitoring jobs, advice, stagesSummary, and resourceUsage endpoints
# require NO query params — prefer these over log download endpoints.
```

```bash
# Bash — use heredoc or file
cat > /tmp/query-body.json << 'EOF'
{
  "filters": [],
  "orderBy": [{"orderBy": "ActivityRunStart", "order": "DESC"}],
  "lastUpdatedAfter": "<pipeline startTimeUtc minus 1 hour>",
  "lastUpdatedBefore": "<pipeline endTimeUtc plus 1 hour, or now if InProgress>"
}
EOF
az rest --method post --resource "$FABRIC_RESOURCE_SCOPE" \
  --url "$FABRIC_API_URL/workspaces/$workspaceId/datapipelines/pipelineruns/$jobInstanceId/queryactivityruns" \
  --body @/tmp/query-body.json --output json
```

```powershell
# PowerShell — escape inner double quotes with backslash
az rest --method post --resource $FABRIC_RESOURCE_SCOPE `
  --url "$FABRIC_API_URL/workspaces/$workspaceId/datapipelines/pipelineruns/$jobInstanceId/queryactivityruns" `
  --body '{\"filters\":[],\"orderBy\":[{\"orderBy\":\"ActivityRunStart\",\"order\":\"DESC\"}],\"lastUpdatedAfter\":\"<startTimeUtc minus 1h>\",\"lastUpdatedBefore\":\"<endTimeUtc plus 1h>\"}' `
  --output json
```

**Response schema** — paginated `{ continuationToken, value: [...] }`:

| Field | Description |
|---|---|
| `value[].activityName` | Activity name (e.g., "Check Load") |
| `value[].activityType` | `TridentNotebook`, `SparkJob`, `Copy`, `ExecutePipeline`, etc. |
| `value[].status` | `Succeeded`, `Failed`, `Inactive`, `Cancelled` |
| `value[].iterationHash` | Unique per ForEach iteration — different hashes = loop iterations |
| `value[].retryAttempt` | Retry count (`null` if no retries) |
| `value[].input.notebookId` | Notebook item ID — **use directly** for Spark Monitoring API calls |
| `value[].input.workspaceId` | Workspace ID for the notebook (may differ for cross-workspace) |
| `value[].input.parameters` | Pipeline parameters passed to the notebook |
| `value[].output.result.sessionId` | **Livy session ID** — use directly with Spark Monitoring APIs |
| `value[].output.result.runStatus` | `Succeeded` / `Failed` |
| `value[].output.result.error` | `{ ename, evalue, traceback[] }` — full Python traceback |
| `value[].output.result.highConcurrencyModeStatus` | `null` or HC status |
| `value[].output.result.metadata.runStartTime` | Actual Spark execution start |
| `value[].output.result.metadata.runEndTime` | Actual Spark execution end |
| `value[].output.SparkMonitoringURL` | Relative URL to Fabric Spark Monitor UI |
| `value[].output.executionDuration` | Runtime in seconds |
| `value[].error` | `{ errorCode, message, failureType, target }` — pipeline-level error |
| `continuationToken` | If present, pass as query param to get next page |

> **Key insight**: The `queryActivityRuns` response provides both `input.notebookId` and `output.result.sessionId` directly — no need to decode the pipeline definition to build an activity→item map. The `input.notebookId` is the item ID needed for all Spark Monitoring API calls.

**Error API priority for pipeline runs** — richest to leanest:

| Priority | Source | Error fields | Notes |
|----------|--------|-------------|-------|
| 1 | **`queryActivityRuns`** `output.result.error` | `ename`, `evalue`, `traceback[]` (cell + line number) | Most detailed — always try first |
| 2 | **`queryActivityRuns`** `error` | `errorCode`, `message`, `failureType` (UserError/SystemError) | Pipeline-level error (e.g., timeout, dependency) |
| 3 | **Spark Advisor** (`/advice`) | `TaskError.name`, `description`, fix recommendation | Spark-infrastructure failures (OOM, skew) |
| 4 | **Driver stderr** (`/logs?type=driver&fileName=stderr`) | Raw Java/Python stack traces | When traceback is absent or points to Spark internals |
| 5 | **Job Instance** (`/jobs/instances/{id}`) | `failureReason` (high-level string) | Quick triage only — often too vague |

> **Use `queryActivityRuns` first** — it has the longest data retention and returns structured error data. Spark Monitoring APIs (Advisor, logs) have shorter TTL and may return 404 for older runs.
