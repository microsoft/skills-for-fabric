# Run queries and troubleshoot errors

## Contents

- [Find the model and check for the latest changes](#find-the-model-and-check-for-the-latest-changes)
- [Read-only DAX through a documented API](#read-only-dax-through-a-documented-api)
- [Check calculations against source data](#check-calculations-against-source-data)
- [Troubleshooting](#troubleshooting)
- [Support and validation limits](#support-and-validation-limits)


Use this reference to query a generated model, validate calculations or diagnose a failure. Queries do not authorize changes.

## Find the model and check for the latest changes

1. With a `ById` reference, use `semanticModel.workspaceId` and `itemId` or `id` from the completed publish response. If both model IDs exist, require valid, equal GUIDs. GET the item and check its ID, workspace and SemanticModel type. A `ByVariable` or other reference does not identify the model; go to step 2.
2. Without a model ID from that response, follow **Find the model and check publishing** (`state.md`) to check generated metadata or a verified feature-provided model/DQV link. Stop if you cannot verify which model belongs to the view.
3. For republish, compare with the previous model ID and all pages of workspace items. A matching name or newly listed item does not identify this view's model.
4. To inspect definitions, use **SystemContext > Semantic Views > {viewName} > Open in model view**. Check aliases, columns, relationship keys, cardinality, filter direction and measure formulas. Do not edit the model.
5. If needed, read SystemContext through the supported explorer or OneLake APIs. Record file hashes and timestamps. Generated files may be newer than the live model after an update failure. Check metadata-exposure warnings before sharing TMDL.
6. To confirm the latest edit was published, check the completed publish response, unchanged approved file hashes, verified model ID and DAX results that distinguish the change. Use version or timestamp fields only if a supported API returns them. Unchanged totals or an old working model are not enough.

## Read-only DAX through a documented API

Use the Power BI REST API Execute Queries operation with the permissions below. Send it to the Power BI REST API host that the shared execution guidance or the host selects; do not hardcode a host.

```http
POST /v1.0/myorg/groups/{workspaceId}/datasets/{modelId}/executeQueries
Authorization: Bearer {Power BI token}
Content-Type: application/json
```

Use audience `https://analysis.windows.net/powerbi/api`. See [Execute Queries in group](https://learn.microsoft.com/en-us/rest/api/power-bi/datasets/execute-queries-in-group) for permissions, the tenant setting, service-principal restrictions and limits. Do not change settings or permissions automatically, or switch identities to work around an access error.

Example request; replace the measure with one discovered in the target model:

```json
{
  "queries": [{"query": "EVALUATE ROW(\"Result\", [Requested Metric])"}],
  "serializerSettings": {"includeNulls": true}
}
```

Read rows from `results[].tables[].rows[]`, with properties such as `[Result]` or `Alias[Column]`. Check HTTP status **and** errors at the top level, result and table. Query errors can return 400; result-limit errors can return 200 with partial data. Reject partial data or unexpected response structure. Keep request IDs. Do not replace null, missing or blank values with zero.

Send one query returning one table per call. Use small aggregate queries, not extracts. Do not use XMLA on the generated model.

### Build and check the request

1. Check that workspace and model GUIDs are nonempty. Review the DAX: it must be nonempty, read-only and return one table.
2. Follow the shared execution guidance from the entry page (`../../SKILL.md`) for the Power BI audience. Do not publish, change permissions or log Authorization.
3. Build the JSON body with a serializer. Parse the serialized body before sending: require the exact case-sensitive setting `serializerSettings.includeNulls`, with Boolean `true`. Reject misspellings or unknown settings rather than relying on the server to reject them.
4. Parse the actual response. Require HTTP 200, no top-level/result/table errors, one result, one table and a rows array. Retain actual error bodies and request headers privately for diagnosis.
5. For an ordinary query, return the rows and explain any limits. For validation, compare those actual rows in code with separately calculated expected results. Check fields, groups, counts, nulls and allowed numeric differences. Do not paste earlier results into a test or count printed rows as a passed comparison.

Expected successful response (one result, one table, a rows array; no `error` at any level):

```json
{"results": [{"tables": [{"rows": [{"[Result]": 1234.5}]}]}]}
```

## Check calculations against source data

Use these checks to validate correctness, not for every ordinary query. Calculate expected values separately with authorized SQL or a Delta reader using the current transaction-log snapshot. Summing all physical Parquet files is not reliable for Delta tables. If source access is blocked, report that limitation; do not invent credentials, table types or expected values.

| What to check | How to check it |
|---|---|
| Columns and what each row represents | Inspect the table schema. Calculate COUNT(*) and COUNT(DISTINCT business key). Check duplicates, types, units and rounding. Storage paths alone do not establish these facts. |
| Unique dimension keys | Group by each "one" side key with HAVING COUNT(*) > 1. Count null keys separately. Use an anti-join to find non-null fact keys without a dimension match. Declaring a YAML key does not enforce uniqueness. |
| Unfiltered measures | `EVALUATE ROW("Result", [Requested Metric])`; compare to independently calculated SUM/distinct count or the actual business definition. |
| Filtering through relationships | `EVALUATE SUMMARIZECOLUMNS('Dimension'[Attribute], "Result", [Requested Metric])`; compare every group, including blanks, and the row count with a source join/grouping. Repeated grand totals can indicate a problem but do not establish its cause. |
| Explicit filters and interactions | Use `CALCULATETABLE(ROW("Result", [Requested Metric]), TREATAS({"Chosen Value"}, 'Dimension'[Attribute]))`; derive values/types from the data. Test each relevant dimension and combined filters where meaningful. |
| Blank/unmatched behaviour | Compare null and unmatched fact contributions and the model's blank member with the intended rule. If the sample has none, mark these paths untested; do not insert rows without approval. |
| Distinct counts | Compare distinct business keys, fact rows and filtered results. If every row has a unique key, the sample cannot test transactions spanning multiple rows. |
| Definitions/dependencies | Read source and inspect the live model. Run changed measures and their dependents. Matching numbers alone do not prove an exact expression or relationship direction. |
| Latest change and unchanged metrics | Run a query that distinguishes the edit from the previous definition. Then rerun checks of metrics that should remain unchanged on the same model ID. |

Report parsing YAML, checking source data, inspecting the model, compiling, updating the model and running DAX separately. Passing one does not prove the others passed.

If API querying is unavailable, offer **SystemContext > Semantic Views > {viewName} > Validate in DQV** in the user's authorized managed browser. Do not use a compliance-blocked shared browser. For API-only work, report the blocker instead.

## Troubleshooting

For generic authentication, permission and throttling errors, use the shared API guidance linked from the entry page (`../../SKILL.md`) and [Fabric throttling](https://learn.microsoft.com/en-us/rest/api/fabric/articles/throttling). Do not switch identities or broaden permissions to clear a 401 or 403. Restricted access can appear as 404, so do not create replacements based on one. Never apply read retry rules to a publish whose outcome is unknown.

| Symptom | What to check next |
|---|---|
| Managed-browser/compliance failure | Stop embedded-browser attempts; use the authorised managed browser only if acceptable. No exported cookies, alternate identity or protection bypass. An approved API publish is separate: follow **List and publish APIs** (`publication.md`) and send it once. |
| Feature missing or requirements unclear | Ask the authorized owner to confirm release, capacity and region support. A previously working capacity does not establish the minimum SKU. Report anything unresolved. |
| Invalid lakehouse/schema or table-list unsupported | Confirm the lakehouse and default schema. Inspect tables with supported SQL/Delta tools; OneLake files alone do not prove queryable tables. Do not disable schemas or recreate data. |
| Missing columns, bad keys, YAML/compile errors | Read table schemas and every contributing definition. Check aliases, case, duplicate keys, cycles and metric references. Make only approved YAML changes. |
| 200 DAX response with error/partial rows | Check embedded errors and size limits. Narrow the query and check its result shape. HTTP 200 alone is not a pass. |
| Model update error, stale TMDL or unchanged results | Compare source files, generated output, publish response and exact model ID. Inspect live definitions and query results. Do not directly edit the generated model. |
| Name conflict, 409/412, overlapping publishes or unknown outcome | Stop writes and retries. Read current files and operation status, and coordinate with other editors. Check whether the previous operation completed before an approved retry. |

### Feature error codes

Errors contain `errorCode`, `message`, `requestId` and `moreDetails`; the shared schema is not included here. Keep returned fields and any retry guidance. Do not infer an error code from HTTP status or warnings.

| Code / HTTP | Decision |
|---|---|
| `ItemNotFound` / 404 | Check exact workspace/lakehouse and visibility, not just existence. |
| `InvalidItemType` / 400 | The target must be a Lakehouse. Do not publish another item as a fallback. |
| `InsufficientPrivileges` / 403 (list example) | Check Read; publishing also needs Read/Write and documented delegated scopes. Not every 403 has this code. |
| `SemanticViewNotFoundOrEmpty` / 400 | Read the exact saved folder and all contributing YAML. Missing content is not successful publication. |
| `UnsupportedSemanticViewContent` / 400 | Correct the specific fatal source problem after approval; distinguish skipped non-fatal constructs in warnings. |
| `SemanticModelNameConflict` / 409 | Stop and check all workspace item types for matching names. Keep the existing item. Ask the user for a new name or correct which model was identified. |
| 429 | Honor Retry-After. Before retrying, check the original operation and confirm the saved files still match the approved version. |
| 503 / 504 / connection failure | The error may be transient or publishing may still be running. Keep source files, responses and model ID. Never automatically repeat a write whose outcome is unknown. |
| 500 | Preserve the diagnostic and escalate the defect; no immediate automatic retry. |

## Support and validation limits

- For the preview restriction on third-party publish tokens, follow **List and publish APIs** (`publication.md`). After the service rejects a client or identity, do not try others to bypass it.
- Swagger references shared definitions not included here. Parsing JSON does not validate the full schema.
- The API defines no publication version, source-hash field or per-view status endpoint. Keep the publish response, approved file hashes and DAX results together.
- Handle the returned HTTP status rather than assuming synchronous completion or a fixed gateway timeout. Limit polling and check the original operation before retrying a publish.
