# Semantic model service APIs

Catalog of Fabric and Power BI semantic model service APIs: what they do, when to use them, and their request, permission and verification constraints. Tool selection and authentication prerequisites are in SKILL.md;

## Contents

- [API endpoints and audiences](#api-endpoints-and-audiences)
- [Power BI API catalog](#power-bi-api-catalog)
  - [Connection binding](#connection-binding)
  - [Create semantic model](#create-semantic-model)  
  - [Update semantic model definition](#update-semantic-model-definition)
- [Gotchas](#gotchas)

## API endpoints and audiences

| Audience | Base URL | Token audience |
| --- | --- | --- |
| Fabric | `https://api.fabric.microsoft.com/v1` | `https://api.fabric.microsoft.com` |
| Power BI | `https://api.powerbi.com/v1.0/myorg` | `https://analysis.windows.net/powerbi/api` |

Below, `{workspaceId}` is also Power BI's `groupId`, and `{semanticModelId}` is the same service item ID as `datasetId`. Do not substitute a TOM database name, local connection name, report ID or gateway ID.

## Power BI API catalog

This catalog combines Fabric and Power BI APIs for semantic model operations. Each path is relative to the base URL for its **Audience** in the table above; use that audience's token. Load the linked operation documentation for the request schema, identity support, permissions and current limitations before generating a call. Support can differ between the two API audiences.

| Operation | Audience | Method and path | Use and constraints |
| --- | --- | --- | --- |
| [List Item Connections](https://learn.microsoft.com/rest/api/fabric/core/items/list-item-connections) | Fabric | `GET /workspaces/{workspaceId}/items/{semanticModelId}/connections` | Discover the model's source references and current bindings, including `Automatic` references without an `id`. |
| [List Connections](https://learn.microsoft.com/rest/api/fabric/core/connections/list-connections) | Fabric | `GET /connections` | Discover connections accessible to the caller, across workspaces. Match by source details, not display name. |
| [Bind Semantic Model Connection](https://learn.microsoft.com/rest/api/fabric/semanticmodel/items/bind-semantic-model-connection) | Fabric | `POST /workspaces/{workspaceId}/semanticModels/{semanticModelId}/bindConnection` | Bind or unbind **one** source reference. See [Connection binding](#connection-binding). Prefer this Fabric API for cloud and gateway bindings. The older Power BI [Bind To Gateway](https://learn.microsoft.com/rest/api/power-bi/datasets/bind-to-gateway-in-group) supports only on-premises gateways; it is not a fallback for cloud binding or a way around permission errors. |
| [Create Connection](https://learn.microsoft.com/rest/api/fabric/core/connections/create-connection) | Fabric | `POST /connections` | Separate, explicitly authorized operation when reuse is impossible. Requires connector-specific settings and credentials; binding alone does not create or repair credentials. |
| [Create Semantic Model](https://learn.microsoft.com/rest/api/fabric/semanticmodel/items/create-semantic-model) | Fabric | `POST /workspaces/{workspaceId}/semanticModels` | Create from a TMDL/TMSL definition, from OneLake tables, or empty. See the creation modes below. May return 202. |
| [Get Semantic Model Definition](https://learn.microsoft.com/rest/api/fabric/semanticmodel/items/get-semantic-model-definition) | Fabric | `POST /workspaces/{workspaceId}/semanticModels/{semanticModelId}/getDefinition?format=TMDL` | Retrieve persisted metadata for export, inspection or a definition update. POST, not GET; may return 202. |
| [Update Semantic Model Definition](https://learn.microsoft.com/rest/api/fabric/semanticmodel/items/update-semantic-model-definition) | Fabric | `POST /workspaces/{workspaceId}/semanticModels/{semanticModelId}/updateDefinition` | Replace a definition, not an object-level patch; may return 202. |
| [Update Item](https://learn.microsoft.com/rest/api/fabric/core/items/update-item) | Fabric | `PATCH /workspaces/{workspaceId}/items/{semanticModelId}` | Change the service `displayName` or `description`, not the TOM model name. |
| [Get Dataset](https://learn.microsoft.com/rest/api/power-bi/datasets/get-dataset-in-group) | Power BI | `GET /groups/{workspaceId}/datasets/{semanticModelId}` | Operational properties such as `configuredBy`, `isRefreshable`, gateway requirements and scale-out settings. Read-only callers receive a limited subset; missing fields do not mean false. |
| [Refresh Dataset](https://learn.microsoft.com/rest/api/power-bi/datasets/refresh-dataset-in-group) | Power BI | `POST /groups/{workspaceId}/datasets/{semanticModelId}/refreshes` | Start a refresh and capture its request ID/Location. Use a body supported by the capacity and identity; do not mix `notifyOption` with enhanced-refresh options. |
| [Get Refresh History](https://learn.microsoft.com/rest/api/power-bi/datasets/get-refresh-history-in-group) | Power BI | `GET /groups/{workspaceId}/datasets/{semanticModelId}/refreshes?$top=5` | Status, start/end timestamps and service errors. Match the requested refresh, not just an unrelated latest entry. |
| [Get Refresh Execution Details](https://learn.microsoft.com/rest/api/power-bi/datasets/get-refresh-execution-details-in-group) | Power BI | `GET /groups/{workspaceId}/datasets/{semanticModelId}/refreshes/{refreshId}` | Poll a supported refresh by ID and inspect execution details; use history where execution details are unavailable. |
| [Cancel Refresh](https://learn.microsoft.com/rest/api/power-bi/datasets/cancel-refresh-in-group) | Power BI | `DELETE /groups/{workspaceId}/datasets/{semanticModelId}/refreshes/{refreshId}` | Cancel a supported enhanced refresh only when asked. |
| [Get Refresh Schedule](https://learn.microsoft.com/rest/api/power-bi/datasets/get-refresh-schedule-in-group) / [Update Refresh Schedule](https://learn.microsoft.com/rest/api/power-bi/datasets/update-refresh-schedule-in-group) | Power BI | `GET` / `PATCH /groups/{workspaceId}/datasets/{semanticModelId}/refreshSchedule` | Inspect or explicitly change an Import refresh schedule. |
| [Get DirectQuery Refresh Schedule](https://learn.microsoft.com/rest/api/power-bi/datasets/get-direct-query-refresh-schedule-in-group) | Power BI | `GET /groups/{workspaceId}/datasets/{semanticModelId}/directQueryRefreshSchedule` | DirectQuery/live-connection scheduling, not Import refresh settings. |
| [Get Datasources](https://learn.microsoft.com/rest/api/power-bi/datasets/get-datasources-in-group) | Power BI | `GET /groups/{workspaceId}/datasets/{semanticModelId}/datasources` | Source metadata such as `datasourceType`, server/database, `datasourceId` and `gatewayId`. These are **not** the Fabric `type`/`path` binding payload; use List Item Connections for that. |
| [Get Parameters](https://learn.microsoft.com/rest/api/power-bi/datasets/get-parameters-in-group) / [Update Parameters](https://learn.microsoft.com/rest/api/power-bi/datasets/update-parameters-in-group) | Power BI | `GET /groups/{workspaceId}/datasets/{semanticModelId}/parameters`; `POST /groups/{workspaceId}/datasets/{semanticModelId}/Default.UpdateParameters` | Inspect or change existing Power Query parameters. Updates use `updateDetails` with case-sensitive `name` and a string `newValue` valid for the parameter's type. The REST update is unsupported for XMLA-created/modified models; prefer modeling tools in that case. Refresh as documented to apply changes, then rediscover source references before binding. |
| [Get Dataset Users](https://learn.microsoft.com/rest/api/power-bi/datasets/get-dataset-users-in-group) | Power BI | `GET /groups/{workspaceId}/datasets/{semanticModelId}/users` | Service access principals and permissions, not model RLS roles. |
| [Add Dataset User](https://learn.microsoft.com/rest/api/power-bi/datasets/post-dataset-user-in-group) / [Update Dataset User](https://learn.microsoft.com/rest/api/power-bi/datasets/put-dataset-user-in-group) | Power BI | `POST` / `PUT /groups/{workspaceId}/datasets/{semanticModelId}/users` | Explicitly authorized service permission changes using the documented principal and access-right fields. |
| [Execute DAX Queries](https://learn.microsoft.com/rest/api/power-bi/datasets/execute-dax-queries-in-group) | Power BI | `POST /groups/{workspaceId}/datasets/{semanticModelId}/executeDaxQueries` | **Preferred REST API for DAX queries**, including INFO functions and multiple `EVALUATE` statements, when the model is supported and the caller can decode Apache Arrow responses. Uses a single `query` string, not a `queries` array. Read the Arrow and permission cautions below. |
| [Execute Queries](https://learn.microsoft.com/rest/api/power-bi/datasets/execute-queries-in-group) | Power BI | `POST /groups/{workspaceId}/datasets/{semanticModelId}/executeQueries` | JSON-response alternative when `executeDaxQueries` or Arrow decoding is unavailable and this endpoint supports the requested query and identity. Read the restrictions below. |

### Connection binding

The caller must own the semantic model. Each request's `connectionBinding` contains the exact `connectionDetails.type` and `connectionDetails.path` from List Item Connections, plus the fields for the intended mode:

Trailing-slash tolerance applies only to matching, never to request details. Report rejected binds without changing sources or silently trying another connection.

| Mode | Binding fields |
| --- | --- |
| Explicit cloud or gateway connection | Use the selected eligible connection's `id` and `connectivityType`. |
| Automatic / SSO | Set `connectivityType: Automatic` and omit `id`. Use only for supported implicit-connection scenarios; do not silently replace a fixed identity with SSO. |
| Unbind | Set `connectivityType: None` and omit `id`. This disconnects the source reference without deleting the connection. |

Submit one request per approved source reference. A missing `id` alone does not prove a source is unbound: `Automatic` connections can also lack an ID. Follow the "Bind existing Fabric connections" section of `manage-model.md` for matching, approval and verification.

### Create semantic model

The [Create Semantic Model API](https://learn.microsoft.com/rest/api/fabric/semanticmodel/items/create-semantic-model) requires `displayName`, but **does not require a definition**. Choose one of three modes:

| Mode | Request fields in addition to `displayName` | Result and use |
| --- | --- | --- |
| Supplied definition | `definition` with TMDL or TMSL parts | Full control over the initial model structure. Use for deploying a prepared model; encode each part as `InlineBase64`. Follow Definition safety below. |
| OneLake sources | `creationPayload.oneLakeTables`, an array of table URLs | Creates a Direct Lake model and infers table names and columns from the sources. Inspect the generated objects before adding the remaining relationships, measures and other requested metadata. |
| Empty model | Omit both `definition` and `creationPayload` | Creates an empty model for intentional subsequent authoring, or as the requested empty deliverable. Do not send an empty `definition` object as a substitute for omission. |

`definition` and `creationPayload` are mutually exclusive. Do not combine them. An empty starting model does not satisfy a request for a complete, populated model or for a single complete deployment.

**OneLake sources.** Supply at most 100 table URLs using resolved workspace/data-item IDs and actual table paths. Both formats are supported and may be mixed across workspaces and data items:

- Default `dbo` schema: `https://onelake.dfs.fabric.microsoft.com/{workspaceId}/{dataItemId}/Tables/{tableName}`
- Explicit custom schema: `https://onelake.dfs.fabric.microsoft.com/{workspaceId}/{dataItemId}/Tables/{schemaName}/{tableName}`


Example request bodies for the two creation modes without TMDL/TMSL definition:

```json
{
  "displayName": "Sales Model",
  "creationPayload": {
    "oneLakeTables": [
      "https://onelake.dfs.fabric.microsoft.com/<workspaceId>/<dataItemId>/Tables/Sales"
    ]
  }
}
```

```json
{
  "displayName": "Empty Model"
}
```

 ### Update semantic model definition

 - When file mode starts from a published Fabric model rather than a local source project, retrieve its complete definition with `getDefinition`, retain a backup, and edit only the requested parts following `tmdl.md`. Submit all required definition parts to `updateDefinition`, including unchanged parts; it replaces the definition rather than patching individual objects. Preserve unrelated and opaque metadata, including Prep data for AI configuration; stop if preservation cannot be guaranteed.
 - Encode each submitted part as `InlineBase64`. Omit `.platform` from ordinary definition updates; include it with `updateMetadata=true` only when intentionally updating supported item metadata, following the linked API documentation.
 - Wait for the update to complete, polling the LRO if returned, then read back the definition and verify the requested change and preserved metadata. Refresh only if required by the change, and run applicable DAX checks through supported query APIs; report blocked checks as not run.

## Gotchas

- Model properties, source metadata, service permissions, refresh history and schema are separate surfaces. For per-table storage mode or tables/columns/measures/relationships, inspect the modeling tools or persisted definition; `targetStorageMode` is not a per-table Import/DirectQuery/Direct Lake classifier.
- Both DAX query APIs require the **Dataset Execute Queries REST API** tenant setting, dataset Read + Build permissions, and delegated scope `Dataset.Read.All` or `Dataset.ReadWrite.All`. A fallback is not a way around permission errors.
- **`executeDaxQueries` returns Apache Arrow, not JSON.** Preserve the binary response (`application/vnd.apache.arrow.stream`) and decode **all concatenated Arrow IPC streams** with an Arrow client supporting LZ4_FRAME compression. Check every stream's schema metadata for `IsError=true` and surface `FaultCode`, `FaultString` and error-rowset details. Permission and query errors can arrive with HTTP 200; neither that status nor a preceding data rowset proves success. Do not silently discard decoding failures.
- **`executeDaxQueries` identity rules:** service principals require the service-principal API tenant setting. `effectiveUsername` requires workspace admin rights; users may specify `roles` only for roles they belong to or as workspace admins, and service principals may specify `roles` only as workspace admins. Check the linked API's RLS restrictions before impersonation; do not assume the older endpoint's identity rules apply unchanged.
- **`executeQueries` limits:** one DAX query and one result table per call, with limits of 100,000 rows, 1,000,000 values and 15 MB, plus 120 requests per minute per user. Inspect response errors even on HTTP 200.
- **`executeQueries` restrictions:** cannot use it with Service Principals authentication against models with RLS or SSO-enabled models; adding `impersonatedUserName` does not bypass this restriction.
- An accepted refresh is not a completed refresh. Correlate by request ID, wait for a terminal result, and expose errors. Binding/read-back, data refresh/framing and numerical correctness are separate checks.
