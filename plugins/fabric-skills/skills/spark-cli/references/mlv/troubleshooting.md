<!-- Mode reference for the `spark-cli` skill: MLV errors, tips and limitations. Linked from `skills/spark-cli/references/mlv.md`. -->

# MLV — Errors, Tips and Limitations

## Contents

- [Common Errors & Fixes](#common-errors--fixes)
- [Tips for Users](#tips-for-users)
- [Related Skills](#related-skills)
- [Limitations & Future Roadmap](#limitations--future-roadmap)
- [Conclusion](#conclusion)

## Common Errors & Fixes

### Error: `400 Bad Request` — Invalid Interval

**Message**: `"The interval '0' is invalid. Interval must be between 1 and 5270400 (10 years in minutes)."`

**Fix**:
```
Interval must be a valid number of minutes between 1 and 5,270,400 (10 years).

Common intervals:
  60 = hourly
  1440 = daily (24 hours)
  10080 = weekly (7 days)

Would you like me to adjust the interval to a valid value?
```

### Error: `409 Conflict` — Schedule Already Exists

**Message**: `"A schedule already exists for this lakehouse"`

**Fix**:
```
A schedule is already active for this lakehouse. Options:
  1. Update existing schedule (change interval/time)
  2. Delete and recreate (replaces schedule)
  3. Leave as-is (no change)

Which would you prefer?
```

### Error: `404 Not Found` — Lakehouse ID Invalid

**Message**: `"Lakehouse 'wrong-id-123' not found in workspace 'abc-456'"`

**Fix**:
```
The lakehouse ID you provided doesn't exist. Let me list available lakehouses:

[Call GET /workspaces/{id}/lakehouses, show table]

Which lakehouse should I use?
```

### Error: `403 Forbidden` — Permission Denied

**Message**: `"User does not have permission to create schedules in this workspace"`

**Fix**:
```
You need Workspace Contributor or Admin role to create schedules.

Current permissions: Viewer (read-only)
Required: Contributor or Admin

Contact your workspace admin to request elevated permissions.
```

## Tips for Users

### 1. Find Your Lakehouse ID

**Option A: Via REST API**
```bash
az rest --resource https://api.fabric.microsoft.com \
  --url "https://api.fabric.microsoft.com/v1/workspaces/{workspaceId}/lakehouses" \
  --method GET
```

Extract `id` from the response for your lakehouse.

**Option B: Via Fabric UI**
1. Open lakehouse in Fabric portal
2. Click Settings (gear icon)
3. Copy "Lakehouse ID" from properties

### 2. Common Schedule Configurations

| Need | Type | Key field |
|------|------|-----------|
| Every hour | Cron | `"interval": 60` |
| Daily at 2 AM | Daily | `"times": ["02:00"]` |
| Weekdays at 6 AM | Weekly | `"times": ["06:00"], "weekdays": ["Monday","Friday"]` |
| 1st of each month | Monthly | `"recurrence": 1, "occurrence": {"occurrenceType": "DayOfMonth", "dayOfMonth": 1}` |

### 3. Monitor Job History

List recent refresh jobs (authenticate per COMMON-CLI.md § Quick Reference: az rest Template (shared `common/` doc)):
```bash
# See COMMON-CLI.md for authentication setup
az rest --resource https://api.fabric.microsoft.com \
  --url "https://api.fabric.microsoft.com/v1/workspaces/{workspaceId}/lakehouses/{lakehouseId}/jobs/refreshMaterializedLakeViews/instances" \
  --method GET
```

> **Note**: The list instances API does not support OData query parameters (`$top`, `$orderby`, `$filter`). Sort and filter results client-side after retrieval. Use `continuationToken` for pagination.

### 4. Time Zone Considerations

**Default**: Schedules use UTC unless specified.

**Best practice**: Always specify timezone explicitly to avoid confusion:
```json
{
  "configuration": {
    "localTimeZoneId": "Central Standard Time"
  }
}
```

Valid time zones: Windows time zone names (e.g., `"Central Standard Time"`, `"Pacific Standard Time"`, `"India Standard Time"`). Use the [Windows Default Time Zones](https://learn.microsoft.com/en-us/windows-hardware/manufacture/desktop/default-time-zones) registry.

## Related Skills

- **the `authoring` mode**: Create MLVs in Fabric Notebooks (authoring side)

## Limitations & Future Roadmap

### Current Limitations (as of 2026-06-18)

| Feature | Status | Workaround |
|---------|--------|------------|
| List MLVs through REST | ❌ API returns 404 | Run `SHOW MATERIALIZED LAKE VIEWS IN <schema>` through Livy or a notebook; ask for names only if Spark execution is unavailable |
| Refresh selected MLVs / subset lineage | ✅ Use MLV execution definitions | Create `/mlvexecutiondefinitions`, then pass `executionData.mlvExecutionDefinitionId` |
| Get visual lineage graph | ❌ No public graph API | Use Fabric Lakehouse UI |
| Check data quality metrics | ❌ API returns 404 | Use Fabric Lakehouse UI |
| Verify schema support | ❌ Property missing | Assume schemas enabled if MLVs work |

### What Works Today (public MLV API coverage (Preview))

- ✅ Create/list/update/delete schedules (5 APIs)
- ✅ Trigger/monitor/cancel refresh jobs (4 APIs)
- ✅ Create/list/get/update/delete MLV execution definitions (5 APIs)
- ✅ Full-lineage or selected-lineage refresh via `executionData.mlvExecutionDefinitionId`
- ✅ Full automation of refresh workflows
- ✅ Human-in-the-loop safety confirmations
- ✅ Iterative error handling

### Planned (When REST APIs Ship)

- **REST MLV Discovery**: Auto-list MLVs without a Spark session
- **Visual Lineage Tracing**: Show dependency graphs
- **Data Quality**: Fetch DQ metrics programmatically
- **Schema Verification**: Check `enableSchemas` property

**Agent design is forward-compatible**: When APIs become available, add discovery capabilities without changing scheduling logic.

## Conclusion

This skill provides **validated automation** for MLV refresh scheduling, execution definitions, and monitoring using public REST APIs. While MLV discovery and visual lineage inspection still require UI workarounds today, scheduling, selected-lineage execution definitions, and job execution work as documented.

**Design philosophy** (inspired by Databricks Data Engineering Agent):
- Human-in-the-loop confirmations for safety
- Step-by-step planning for complex tasks
- Iterative error handling with helpful suggestions
- Transparent about limitations (no speculative workarounds)

**Next steps**: Use this skill to automate MLV refresh workflows. When discovery APIs ship, we'll extend the skill to eliminate manual lakehouse ID + table name input.
