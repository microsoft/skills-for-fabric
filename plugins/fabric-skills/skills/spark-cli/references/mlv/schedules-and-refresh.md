<!-- Mode reference for the `spark-cli` skill: MLV schedule, execution-definition and refresh payloads and workflows. Linked from `skills/spark-cli/references/mlv.md`. -->

# MLV — Schedules, Execution Definitions and Refresh

> **Read `references/mlv.md` first** — it holds the Must/Avoid rules this file assumes.
> **UI-only recurring refresh (no API or CI/CD):** answer with the exact path **Lakehouse → Materialized lake views → Manage → Schedules**. It is neither a notebook schedule nor a pipeline schedule, and not the generic **Refresh → Schedule refresh** menu. The payloads below are only for API automation.

## Contents

- [Schedule Payload Structure](#schedule-payload-structure)
- [MLV Execution Definitions](#mlv-execution-definitions)
- [Trigger On-Demand Refresh (POST /instances)](#trigger-on-demand-refresh-post-instances)
- [Example Workflows](#example-workflows)

## Schedule Payload Structure

### Create Schedule (POST /schedules)

**Endpoint**: `POST /workspaces/{workspaceId}/lakehouses/{lakehouseId}/jobs/refreshMaterializedLakeViews/schedules`

```json
{
  "enabled": true,
  "configuration": {
    "type": "Cron",
    "interval": 60,
    "startDateTime": "2026-06-20T00:00:00",
    "endDateTime": "2027-06-20T23:59:59",
    "localTimeZoneId": "UTC"
  }
}
```

**Subset lineage schedule**: include `executionData` when the user wants to refresh only the MLVs/upstream lakehouses captured in an execution definition:
```json
{
  "enabled": true,
  "configuration": {
    "type": "Cron",
    "interval": 60,
    "startDateTime": "2026-06-20T00:00:00",
    "endDateTime": "2027-06-20T23:59:59",
    "localTimeZoneId": "UTC"
  },
  "executionData": {
    "mlvExecutionDefinitionId": "<mlvExecutionDefinitionId>"
  }
}
```

**Key fields:**
- `enabled`: `true` to enable schedule on creation
- `type`: One of `"Cron"`, `"Daily"`, `"Weekly"`, `"Monthly"`
- `interval`: (Cron only) Refresh interval in minutes (e.g., `60` = hourly, `120` = every 2 hours)
- `times`: (Daily/Weekly/Monthly) Array of times in `"HH:MM"` format, e.g., `["02:00"]`
- `weekdays`: (Weekly only) e.g., `["Monday", "Wednesday", "Friday"]` — PascalCase day names
- `recurrence`: (Monthly only) Recurrence interval, e.g., `1` (every month)
- `occurrence`: (Monthly only) e.g., `{"occurrenceType": "DayOfMonth", "dayOfMonth": 1}`
- `localTimeZoneId`: Windows time zone names — `"UTC"`, `"Central Standard Time"`, `"India Standard Time"`, etc.
- `startDateTime`: When schedule becomes active (ISO 8601 local time; `localTimeZoneId` supplies the time zone)
- `endDateTime`: **REQUIRED** — When schedule expires
- `executionData.mlvExecutionDefinitionId`: Optional; refreshes only the selected lineage captured in that execution definition

**Daily example** (preferred for "2 AM every day"):
```json
{ "enabled": true, "configuration": { "type": "Daily", "times": ["02:00"], "startDateTime": "2026-06-20T00:00:00", "endDateTime": "2027-06-20T23:59:59", "localTimeZoneId": "UTC" } }
```

**Weekly example** (weekdays at 6 AM):
```json
{ "enabled": true, "configuration": { "type": "Weekly", "times": ["06:00"], "weekdays": ["Monday", "Friday"], "startDateTime": "2026-06-20T00:00:00", "endDateTime": "2027-06-20T23:59:59", "localTimeZoneId": "UTC" } }
```

**Monthly example** (1st of each month at midnight):
```json
{ "enabled": true, "configuration": { "type": "Monthly", "recurrence": 1, "occurrence": {"occurrenceType": "DayOfMonth", "dayOfMonth": 1}, "times": ["00:00"], "startDateTime": "2026-06-20T00:00:00", "endDateTime": "2027-06-20T23:59:59", "localTimeZoneId": "UTC" } }
```

> **WARNING**: Do NOT use `"days": [1, 15]` for Monthly — this returns `400 InvalidConfiguration`. Use `recurrence` + `occurrence` as shown above.

### Update Schedule (PATCH /schedules/{id})

**Endpoint**: `PATCH /workspaces/{workspaceId}/lakehouses/{lakehouseId}/jobs/refreshMaterializedLakeViews/schedules/{id}`

```json
{
  "enabled": true,
  "configuration": {
    "type": "Cron",
    "interval": 120,
    "startDateTime": "2026-06-20T00:00:00",
    "endDateTime": "2027-06-20T23:59:59",
    "localTimeZoneId": "UTC"
  }
}
```

**Note**: The update API requires both `enabled` and a **complete** `configuration` (full replacement, not partial patch). Always send all fields.

## MLV Execution Definitions

Use execution definitions when the user wants to refresh **specific MLVs**, include **selected upstream lakehouses**, pin a **Spark environment**, or choose a **refresh mode** independently from the default full-lineage refresh.

### Create MLV Execution Definition

**Endpoint**: `POST /workspaces/{workspaceId}/lakehouses/{lakehouseId}/mlvexecutiondefinitions`

```json
{
  "displayName": "Gold Chain - Sales",
  "description": "Nightly refresh for selected gold-layer MLVs",
  "settings": {
    "environment": {
      "referenceType": "ById",
      "itemId": "<environmentId>",
      "workspaceId": "<environmentWorkspaceId>"
    },
    "refreshMode": "Optimal"
  },
  "currentLakehouseExecutionContext": {
    "mode": "Selected",
    "selectedMlvs": [
      "dbo.gold_sales_summary",
      "dbo.gold_sales_daily"
    ]
  },
  "extendedLineageExecutionContext": {
    "mode": "All"
  }
}
```

**Execution context modes:**
- `currentLakehouseExecutionContext.mode`: `"All"` or `"Selected"`; when `"Selected"`, provide `selectedMlvs` as fully qualified MLV names.
- `extendedLineageExecutionContext.mode`: `"All"` or `"Selected"`; when `"Selected"`, provide `selectedLakehouses` objects with `referenceType`, `itemId`, and `workspaceId`.
- `settings.refreshMode`: `"Optimal"` or `"Full"`.
- `settings.environment`: Optional Spark environment reference by ID.

**Update semantics**: `PATCH /mlvexecutiondefinitions/{id}` is a partial update. Only provided fields change; omitted fields retain their existing values. This differs from schedule PATCH, which requires `enabled` and a complete `configuration`.

**Delete semantics**: `DELETE /mlvexecutiondefinitions/{id}` also removes schedules linked to that execution definition. Warn before deleting.

## Trigger On-Demand Refresh (POST /instances)

**Endpoint**: `POST /workspaces/{workspaceId}/lakehouses/{lakehouseId}/jobs/refreshMaterializedLakeViews/instances`

**Request body**: None for full-lineage refresh. Refreshes the entire MLV lineage in dependency order.

**Subset refresh body**:
```json
{
  "executionData": {
    "mlvExecutionDefinitionId": "<mlvExecutionDefinitionId>"
  }
}
```

**Do not use job history as the trigger contract**: recent runs may list `jobType: "MaterializedLakeViews"`, but that value is only a history/status label. For on-demand refresh, always call this lakehouse-scoped endpoint. Reusing the history label with the generic item job API (`POST /workspaces/{workspaceId}/items/{lakehouseId}/jobs/instances?jobType=MaterializedLakeViews`) is a known `InvalidJobType` dead end.

The trigger response returns an item-scoped `Location` URL (`/items/{lakehouseId}/jobs/instances/{jobInstanceId}`). Use it as-is for polling and cancellation. The lakehouse-scoped GET (`/lakehouses/{lakehouseId}/jobs/instances/{jobInstanceId}`) is documented as an alternative and returns the same instance, but the service does not return that shape in the `Location` header today.

**Response**: `202 Accepted` — job instance ID is in the `Location` response header:
```
Location: https://api.fabric.microsoft.com/v1/workspaces/{wsId}/items/{lakehouseId}/jobs/instances/{jobInstanceId}
Retry-After: 60
```

**Poll for status** using the URL from the `Location` header (or its lakehouse-scoped equivalent):
```
GET /workspaces/{workspaceId}/items/{lakehouseId}/jobs/instances/{jobInstanceId}
```

**Job instance status values:**

| Status | Meaning |
|--------|---------|
| `NotStarted` | Job is queued but hasn't begun |
| `InProgress` | Job is actively running |
| `Completed` | Job finished successfully |
| `Failed` | Job failed (check `failureReason`) |
| `Cancelled` | Job was cancelled by user |
| `Deduped` | Skipped because another refresh was already in progress |

**Note**: Job instances returned by public `GET /lakehouses/{id}/jobs/refreshMaterializedLakeViews/instances` use `jobType: "RefreshMaterializedLakeViews"` per MS Learn. Some item-level history surfaces have returned `jobType: "MaterializedLakeViews"` in live testing; filter on either value when diagnosing legacy history, but never use `MaterializedLakeViews` as an on-demand trigger `jobType`.

**Status display limitation**: job instance status reflects Monitor hub status and can differ from the MLV run-history UI. For example, an MLV run-history **Skipped** status can appear as **Cancelled/Canceled** in Monitor hub APIs.

**Schedule settings** (additional options via UI or API):
- **Optimal Refresh** (default: On) — Fabric picks incremental or full refresh per MLV automatically
- **Extended lineage** — refreshes chains across multiple lakehouses in dependency order from a single schedule

## Example Workflows

### Workflow 1: Schedule Nightly Refresh

**User prompt**: "Schedule `sales_monthly` MLV in `CustomerVoice` lakehouse to refresh at 2 AM daily"

**Agent steps**:
1. Find workspace ID for "CustomerVoice" via `GET /workspaces` + JMESPath
2. Find lakehouse ID via `GET /workspaces/{id}/lakehouses` + JMESPath
3. Clarify scope: "Do you want the default full-lineage schedule, or should I create an MLV execution definition for only `sales_monthly`?"
4. If the user chooses subset scope, create an execution definition with `currentLakehouseExecutionContext.mode = "Selected"` and `selectedMlvs = ["dbo.sales_monthly"]` (or the user's actual fully qualified MLV name), then include its `mlvExecutionDefinitionId` in schedule `executionData`.
5. Show preview:
   ```
   Creating schedule:
     Lakehouse: CustomerVoice (ID: xyz-456-ghi)
     Scope: Full lineage OR execution definition <id>
     Type: Daily, Time: 02:00 UTC
     Start: Now
     End: 1 year from now
   
   Proceed? [Allow / Decline]
   ```
6. On "Allow": POST schedule payload, return schedule ID
7. Report: "Schedule created (ID: sched-789). Scope: full lineage OR execution definition <id>."

### Workflow 2: Trigger Immediate Refresh

**User prompt**: "Refresh `inventory_daily` MLV now in lakehouse `xyz-456-ghi`"

**Agent steps**:
1. Confirm lakehouse ID is valid (GET /lakehouses/{id})
2. Clarify scope and show preview:
   ```
   Triggering on-demand refresh:
     Lakehouse ID: xyz-456-ghi
     Scope: Full lineage OR execution definition <id>
   
   Do you want the default full-lineage refresh, or only `inventory_daily` through an execution definition? Proceed? [Allow / Decline]
   ```
3. If the user chooses a subset, create or reuse an execution definition for `inventory_daily` and send its ID in `executionData`; otherwise POST `/instances` with no body. Capture the job ID from the Location header.
4. Poll using the item-scoped URL returned in the `Location` header, or its documented lakehouse-scoped equivalent `GET /workspaces/{workspaceId}/lakehouses/{lakehouseId}/jobs/instances/{jobId}`, and show progress.
5. Report: "✅ Refresh completed in 2m 34s" or "❌ Refresh failed: [error message]"

### Workflow 3: User Asks for Per-MLV Scheduling (Explain Limitation)

**User prompt**: "Schedule `bronze_sales`, `silver_sales`, `gold_sales` to refresh at 2 AM, 3 AM, 4 AM respectively"

**Agent steps**:
1. Explain limitation:
   ```
   These views are a dependency chain, so schedule them as one lineage refresh
   rather than at separate times. Lakehouse scheduling refreshes dependencies in
   the required order.

   Options:
     1. Single Daily schedule at 2 AM (refreshes all 3 in order)
     2. If the MLVs are independent, create separate execution definitions and
        schedules within the lakehouse's 20-schedule limit
     3. If they're in separate lakehouses, create one schedule per lakehouse
   
   Which would you prefer?
   ```
2. If user picks option 1: Create one Daily schedule with `"times": ["02:00"]`
3. If user picks option 2: Confirm the MLVs are independent, then create the execution definitions and schedules
4. If user picks option 3: Confirm lakehouse IDs for each, then create schedules

### Workflow 4: List and Delete Schedules

**User prompt**: "Show my schedule and delete it if it's outdated"

**Agent steps**:
1. Ask user for workspace and lakehouse (cannot list schedules globally)
2. `GET /workspaces/{wsId}/lakehouses/{lhId}/jobs/refreshMaterializedLakeViews/schedules`
3. Parse response (usually 1 schedule per lineage), show details:
   ```
   Active schedule on lakehouse 'CustomerVoice':
     - ID: sched-111 (created 2025-10-15, type: Daily, time: 02:00)
   
   Delete this schedule? [Allow / Decline]
   ```
4. On "Allow": DELETE /schedules/{id}, confirm
5. Report: "✅ Schedule deleted"
