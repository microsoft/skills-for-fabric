<!-- Mode reference for the `spark-cli` skill. Loaded on demand from `skills/spark-cli/SKILL.md` when the request matches the `mlv` mode. -->

# MLV Operations — CLI Skill

## Terminology Mapping

Fabric has **three** materialized view concepts. Disambiguate by context:

| User context | User says | Actually means | Route to |
|-------------|-----------|----------------|----------|
| Spark / Lakehouse | "materialized view" | **Materialized Lake View (MLV)** | This skill (`the `mlv` mode`) |
| Spark / Lakehouse | "materialized lake view" | MLV | This skill |
| Spark / Lakehouse | "spark materialized view" | MLV | This skill |
| Spark / Lakehouse | "MV" or "MLV" | MLV | This skill |
| Spark / Lakehouse | "CREATE MATERIALIZED LAKE VIEW" | MLV DDL (authoring) | `the `authoring` mode` |
| Spark / Lakehouse | "schedule my materialized view" | MLV scheduling | This skill |
| Spark / Lakehouse | "refresh my views" | MLV on-demand refresh | This skill |
| **KQL / Eventhouse** | "materialized view" | **KQL Materialized View** | `eventhouse-cli` |
| **SQL DW / Warehouse** | "materialized view" | **Not supported in Fabric** | Explain unsupported |

**Disambiguation rule**: If the user mentions lakehouse, notebook, Spark, Delta, or MLV → it's a **Materialized Lake View** (this skill). If they mention KQL, Eventhouse, or Kusto → it's a KQL Materialized View (different skill). If they mention Warehouse or SQL DW → explain it's not supported.

**Default**: If context is unclear (no mention of lakehouse, Spark, KQL, or Warehouse), ask the user: "Are you working with a Lakehouse (Materialized Lake View) or an Eventhouse (KQL Materialized View)?" before proceeding.

**Interactive recurring refresh (no API or CI/CD)**: Direct users to **Lakehouse → Materialized lake views → Manage → Schedules**. Do not substitute notebook, pipeline, or generic **Refresh → Schedule refresh** navigation.

Manage MLV refresh scheduling, execution definitions, and monitoring using Fabric REST APIs. This skill provides **public API coverage (Preview)** for scheduling, subset refresh configuration, and monitoring operations, enabling automation of MLV refresh workflows.

## What This Skill Can Do

### ✅ Fully Supported (14 REST APIs)

1. **Schedule Management** (per lakehouse — refreshes entire MLV lineage by default)
   - Create refresh schedules (Cron interval, Daily, Weekly, Monthly)
   - List schedules for a lakehouse
   - Get schedule details by ID
   - Update existing schedules (change frequency, enabled state)
   - Delete schedules
   - Attach an `executionData.mlvExecutionDefinitionId` to refresh a subset of the lineage

2. **Job Execution**
   - Trigger on-demand refresh (immediate execution)
   - List job run history with filtering
   - Get job status and progress
   - Cancel running jobs
   - Attach an `executionData.mlvExecutionDefinitionId` to refresh a subset of the lineage on demand

3. **MLV Execution Definitions**
   - Create reusable execution definitions for selected MLVs, selected upstream lakehouses, refresh mode, and Spark environment
   - List execution definitions
   - Get execution definition details
   - Patch execution definitions (partial update; omitted fields retain existing values)
   - Delete execution definitions; linked schedules are removed by the API

4. **Safety & UX**
   - Human-in-the-loop confirmations before creating schedules or triggering refreshes
   - Step-by-step planning for complex multi-MLV operations
   - Iterative error handling with helpful suggestions
   - Preview schedule impact before execution

### ❌ Not Supported through REST APIs

- **REST MLV Discovery**: `GET /materializedLakeViews` returns 404; use Spark SQL discovery instead
- **Visual Lineage Inspection**: Cannot fetch the portal dependency graph directly
- **Data Quality Metrics**: Cannot retrieve DQ metrics (API returns 404)
- **Schema Verification**: Cannot check if schemas are enabled (property missing)

**Discovery fallback**: Resolve the lakehouse, then run
`SHOW MATERIALIZED LAKE VIEWS IN <schema>` through a Lakehouse Livy session
(`consumption` mode) or Fabric notebook (`authoring` mode). Ask the user for MLV
names only when no Spark execution surface is available. Then encode the
selected MLV names and upstream lakehouses in an MLV execution definition.

## Table of Contents

| Task | Reference | Notes |
|---|---|---|
| RULES — Read these first, follow them always | [SKILL.md § Must](#must) | **MUST read** — 6 rules for this skill |
| Finding Workspaces and Items in Fabric | [COMMON-CLI.md § Finding Workspaces and Items in Fabric](../../../common/COMMON-CLI.md#finding-workspaces-and-items-in-fabric) | Pagination and JMESPath filtering detail. The CRITICAL NOTES recipe in SKILL.md is enough to resolve workspace and item IDs; never search the filesystem for this file. |
| Fabric Topology & Key Concepts | [COMMON-CORE.md § Fabric Topology & Key Concepts](../../../common/COMMON-CORE.md#fabric-topology--key-concepts) ||
| Environment URLs | [COMMON-CORE.md § Environment URLs](../../../common/COMMON-CORE.md#environment-urls) ||
| Authentication & Token Acquisition | [COMMON-CORE.md § Authentication & Token Acquisition](../../../common/COMMON-CORE.md#authentication--token-acquisition) | Wrong audience = 401; read before any auth issue |
| Job Scheduling | [COMMON-CLI-recipes.md § Job Scheduling](../../../common/COMMON-CLI-recipes.md#job-scheduling) | URL is `/jobs/{jobType}/schedules`; `endDateTime` required |
| Job Execution | [COMMON-CLI.md § Job Execution](../../../common/COMMON-CLI.md#job-execution) ||
| Fabric Control-Plane API via `az rest` | [COMMON-CLI.md § Fabric Control-Plane API via az rest](../../../common/COMMON-CLI.md#fabric-control-plane-api-via-az-rest) | **Always pass `--resource https://api.fabric.microsoft.com`** or `az rest` fails |
| Pagination Pattern | [COMMON-CLI-recipes.md § Pagination Pattern](../../../common/COMMON-CLI-recipes.md#pagination-pattern) ||
| Gotchas & Troubleshooting (CLI-Specific) | [COMMON-CLI.md § Gotchas & Troubleshooting (CLI-Specific)](../../../common/COMMON-CLI.md#gotchas--troubleshooting-cli-specific) | `az rest` audience, shell escaping, token expiry |
| Quick Reference: `az rest` Template | [COMMON-CLI.md § Quick Reference: az rest Template](../../../common/COMMON-CLI.md#quick-reference-az-rest-template) ||
| Schedule, execution-definition and refresh payloads + workflows | [mlv/schedules-and-refresh.md](mlv/schedules-and-refresh.md) | Read before any POST/PATCH |
| Errors, tips and limitations | [mlv/troubleshooting.md](mlv/troubleshooting.md) | |
| MLV Public API Reference | [MS Learn: Manage Fabric materialized lake views with public APIs](https://learn.microsoft.com/en-us/fabric/data-engineering/materialized-lake-views/materialized-lake-views-public-api) | Official documentation for schedules, on-demand refresh, job instances, and MLV execution definitions |

> **Eval mode**: When the user prompt contains "I pre-approve" or "proceed without confirmation",
> skip the human-in-the-loop gate and execute directly. This allows automated testing.

## Must

### 1. Human-in-the-loop confirmations

**Before executing any operation, show a preview and ask for confirmation:**

- **Creating schedules**: Show schedule type, interval/times, lakehouse ID, start/end time, and full-lineage or execution-definition scope
- **Creating execution definitions**: Show selected MLVs, selected upstream lakehouses, refresh mode, and Spark environment
- **Triggering refreshes**: Show lakehouse ID and whether this refreshes the full lineage or a named execution definition subset
- **Deleting schedules**: Show schedule ID and confirm deletion
- **Deleting execution definitions**: Show definition ID and warn that linked schedules are also removed

**Confirmation options**:
- `Allow` — Execute this single operation
- `Decline` — Skip this operation
- `Allow in this thread` — Auto-allow all operations in current conversation

**Example**:
```
I'm about to create a refresh schedule:

  Lakehouse ID: abc-123-def
  Type: Daily
  Time: 02:00 UTC
  Start: 2026-06-20
  End: 2027-06-20
  Scope: Full MLV lineage (default)

Proceed? [Allow / Decline / Allow in this thread]
```

### 2. Use REST APIs exactly as documented

**Base URL**: `https://api.fabric.microsoft.com/v1`

**Deterministic PowerShell execution:**
- Workspace list objects use `displayName`, not `name`. List once, filter `displayName` by exact equality, and require exactly one match instead of retrying alternate fields or filters.
- For every non-empty JSON body, serialize once, write it with `[IO.File]::WriteAllText($path, $json, [Text.UTF8Encoding]::new($false))`, then pass `--headers "Content-Type=application/json"` and `--body "@$path"` to `az rest`. Do not pass inline JSON or a JSON variable on Windows.
- Submit each mutation once. Treat a 4xx response with `isRetriable: false` as final: report it and do not retry the POST with another encoding.

**IMPORTANT**: Schedule, on-demand trigger, execution-definition, and history-list endpoints are **workspace + lakehouse scoped**. An on-demand trigger returns an **item-scoped** `Location` URL for status polling and cancellation. A schedule or on-demand run refreshes the **entire MLV lineage by default**. To refresh selected MLVs or selected upstream lakehouses, create an MLV execution definition and pass its `mlvExecutionDefinitionId` in `executionData`.

**Schedule endpoints:**
- `POST   /workspaces/{workspaceId}/lakehouses/{lakehouseId}/jobs/refreshMaterializedLakeViews/schedules` — Create schedule
- `GET    /workspaces/{workspaceId}/lakehouses/{lakehouseId}/jobs/refreshMaterializedLakeViews/schedules` — List schedules
- `GET    /workspaces/{workspaceId}/lakehouses/{lakehouseId}/jobs/refreshMaterializedLakeViews/schedules/{id}` — Get schedule
- `PATCH  /workspaces/{workspaceId}/lakehouses/{lakehouseId}/jobs/refreshMaterializedLakeViews/schedules/{id}` — Update schedule
- `DELETE /workspaces/{workspaceId}/lakehouses/{lakehouseId}/jobs/refreshMaterializedLakeViews/schedules/{id}` — Delete schedule

**Job instance endpoints:**
- `POST   /workspaces/{workspaceId}/lakehouses/{lakehouseId}/jobs/refreshMaterializedLakeViews/instances` — Trigger on-demand refresh (optional `executionData`; returns 202 + Location header with job ID)
- `GET    /workspaces/{workspaceId}/lakehouses/{lakehouseId}/jobs/refreshMaterializedLakeViews/instances` — List job history
- `GET    /workspaces/{workspaceId}/items/{lakehouseId}/jobs/instances/{jobInstanceId}` — Get job status from the trigger `Location`
- `POST   /workspaces/{workspaceId}/items/{lakehouseId}/jobs/instances/{jobInstanceId}/cancel` — Cancel the running job

**MLV execution definition endpoints:**
- `POST   /workspaces/{workspaceId}/lakehouses/{lakehouseId}/mlvexecutiondefinitions` — Create selected-lineage execution definition
- `GET    /workspaces/{workspaceId}/lakehouses/{lakehouseId}/mlvexecutiondefinitions` — List execution definitions
- `GET    /workspaces/{workspaceId}/lakehouses/{lakehouseId}/mlvexecutiondefinitions/{mlvExecutionDefinitionId}` — Get execution definition
- `PATCH  /workspaces/{workspaceId}/lakehouses/{lakehouseId}/mlvexecutiondefinitions/{mlvExecutionDefinitionId}` — Partially update execution definition
- `DELETE /workspaces/{workspaceId}/lakehouses/{lakehouseId}/mlvexecutiondefinitions/{mlvExecutionDefinitionId}` — Delete execution definition and any linked schedules

**Job type mismatch trap**: Job history can expose scheduled MLV runs as `jobType: "MaterializedLakeViews"`, but the public job scheduler path uses `refreshMaterializedLakeViews`. Do **not** copy the history value into `POST /workspaces/{workspaceId}/items/{lakehouseId}/jobs/instances?jobType=MaterializedLakeViews`; that item-level call returns `InvalidJobType`.

**See**: [MS Learn: MLV Background Jobs](https://learn.microsoft.com/en-us/rest/api/fabric/lakehouse/background-jobs/create-refresh-materialized-lake-views-schedule)

### 3. Authentication

All scheduling operations (create/update/delete, trigger, status, cancel) support both **User identity** (`az login`) and **Service Principal / Managed Identity**. Requires **Workspace Contributor or Admin role**.

### 4. Lakehouse schedule limits and execution-definition scopes

The [Preview REST scheduler](https://learn.microsoft.com/en-us/rest/api/fabric/lakehouse/background-jobs/create-refresh-materialized-lake-views-schedule#limitations) supports refresh schedules at lakehouse scope. A lakehouse can have at most **20 schedules**, and an MLV lineage can have only **one active refresh schedule**. If the user asks for a subset schedule, create an **MLV execution definition** with selected MLVs/upstream lakehouses and pass its `mlvExecutionDefinitionId` in schedule or on-demand `executionData`. Execution definitions scope a refresh; they don't bypass scheduler limits.

### 5. MLV discovery through Spark SQL

`GET /materializedLakeViews` returns 404, but that REST limitation does not make
discovery impossible. Resolve the lakehouse and run:

```sql
SHOW MATERIALIZED LAKE VIEWS IN <schema>;
```

Execute it through a Lakehouse Livy session (`consumption` mode) or notebook
cell (`authoring` mode). See
[Materialized Lake View Patterns — SQL management commands](authoring/resources/materialized-lake-view-patterns.md#sql-management-commands).
Ask the user for MLV names only when a Spark session is unavailable.

### 6. Run History diagnostic workflow

When a user asks "why did my refresh fail?" or "show me run history", follow this sequence:

1. **List recent runs**: `GET /instances` — returns job instances with status, start/end times
2. **Show run summary**: Display table with run ID, status, start/end time, duration
3. **Select failed run**: If multiple, ask user which one to investigate
4. **Read error code**: Extract `failureReason.errorCode` and `failureReason.message` from the failed instance
5. **Suggest next steps**: Based on error code:
   - `MLV_SPARK_SESSION_REQUEST_SUBMISSION_FAILED` → Check capacity availability, Spark pool config
   - `MLV_SELECTED_NOT_FOUND` → MLV table was deleted or renamed, verify it exists
   - Other Spark errors → Route to `the `operations` mode` for OOM, skew, shuffle spill diagnosis
6. **Per-view details**: The API returns lineage-level status only. Per-view status (which individual MLVs failed) is available in the UI Recent runs page — direct the user there for view-level breakdown

**Run statuses** (from API): `NotStarted`, `InProgress`, `Completed`, `Failed`, `Cancelled`, `Deduped`

> **Note**: Run history retention may be limited. If older runs are missing, check the Recent runs page in the Lakehouse UI.

## Prefer

- **Daily/Weekly types** for precise time-of-day scheduling (e.g., "2 AM daily")
- **Cron type with interval** only for sub-daily frequencies (e.g., "every 60 minutes")
- **Step-by-step planning** — clarify intent, propose schedule, show preview, execute on approval
- **Iterative error handling** — on failure, explain what went wrong and suggest actionable fixes
- **Explicit timezone** in every schedule (`localTimeZoneId`)
- **Cross-lakehouse scheduling from extended lineage** — when MLVs span multiple lakehouses, schedule from the downstream lakehouse's lineage view. Extended lineage refreshes upstream dependencies automatically in dependency order. Prefer this over creating separate schedules on each lakehouse individually.

## Avoid

- **Per-table scheduling claims without an execution definition** — full-lineage is the default; selected subsets require a saved execution definition
- **Cron string expressions** (e.g., `0 2 * * *`) — the API uses structured types, not cron strings
- **Assuming JSON response from on-demand refresh** — returns 202 with job ID in Location header only
- **Silent failures** — always explain errors
- **Scheduling from notebooks or pipelines** — recurring MLV refresh belongs to Lakehouse schedules. SQL `REFRESH ... FULL` is for one-time manual troubleshooting only.

## Request Payloads, Workflows and Troubleshooting

Read the one file that matches the task, once, end to end:

| Task | Reference |
|---|---|
| Create / update a schedule, create an MLV execution definition, trigger an on-demand refresh, or follow an end-to-end workflow (nightly schedule, immediate refresh, per-MLV request, list and delete) | [mlv/schedules-and-refresh.md](mlv/schedules-and-refresh.md) |
| An API error (400 interval, 409 conflict, 404 lakehouse, 403 permission), user tips (lakehouse ID, common schedules, job history, time zones), related skills, limitations | [mlv/troubleshooting.md](mlv/troubleshooting.md) |
