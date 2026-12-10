# Output Destinations

Guide for programmatically creating a Dataflow Gen2 with an **output destination** that writes query results to external storage via `az rest` against the Fabric REST API.

## Supported Destinations

| Destination | Connection Kind | M Function | Output Kind |
|---|---|---|---|
| Lakehouse Table | `Lakehouse` | `Lakehouse.Contents(...)` | Table |
| Lakehouse Files | `Lakehouse` | `Lakehouse.Contents(...)` | File |
| Warehouse | `Warehouse` | `Fabric.Warehouse(...)` | Table |
| Azure Data Explorer | `AzureDataExplorer` | `AzureDataExplorer.Contents(...)` | Table |
| Azure SQL | `Sql` | `Sql.Database(...)` | Table |

> **Relative references (`workspaceId = "."`, `warehouseName`) do NOT work for API-created dataflows.** These are MCP-tool/UI-only features. Always use GUID-based navigation (`workspaceId`, `warehouseId`, `lakehouseId`) when building definitions via REST API.

## Table of Contents

| Section | Notes |
|---|---|
| [Concept: Output Destination Anatomy](#concept-output-destination-anatomy) | Two-query pattern, annotation structure |
| [Required M Components](#required-m-components) | `DataDestinations` annotation + hidden destination query |
| [queryMetadata.json Requirements](#querymetadatajson-requirements) | `loadEnabled` rules for source vs destination queries |
| [Output Destination Steps](#output-destination-steps-added-to-standard-authoring-workflow) | OD-specific steps layered on authoring workflow |
| [Destination Type: Lakehouse Table](#destination-type-lakehouse) | Lakehouse table M pattern and connection binding |
| [Destination Type: Lakehouse Files](#destination-type-lakehouse-files) | CSV/Parquet file output to Lakehouse Files |
| [Destination Type: Warehouse](#destination-type-warehouse) | Fabric Warehouse M pattern and connection binding |
| [Destination Type: Azure Data Explorer](#destination-type-azure-data-explorer) | ADX/Kusto M pattern and connection binding |
| [Destination Type: Azure SQL](#destination-type-azure-sql) | SQL Server M pattern |
| [Why ApplyChangesIfNeeded Is Required](#why-applychangesifneeded-is-required) | Draft state reconciliation |
| [Key Details](#key-details) | Naming conventions, flags, target table behavior |
| [Complete Example: Blank Table to Lakehouse](#complete-example-blank-table-to-lakehouse) | Full PowerShell recipe |
| [Complete Example: Blank Table to Warehouse](#complete-example-blank-table-to-warehouse) | Full PowerShell recipe |
| [Complete Example: Blank Table to ADX](#complete-example-blank-table-to-adx) | Full PowerShell recipe |
| [Connection Creation Limitations](#connection-creation-limitations) | OAuth2 connections require portal |
| [Troubleshooting](#troubleshooting) | Common OD-specific errors |

---

## Concept: Output Destination Anatomy

An output destination in Dataflow Gen2 consists of **two queries** working together:

1. **Source query** — produces the data (e.g., `BlankTable`, `SalesData`). Carries a `[DataDestinations]` annotation pointing to the destination query.
2. **Hidden destination query** — navigates to the target storage location (Lakehouse, ADX, SQL, etc.). Named with the `_DataDestination` suffix convention.

The Fabric refresh engine reads the annotation, evaluates the source query, and writes the result to the location specified by the destination query.

---

## Required M Components

See [output-destinations-required-m-components.md](output-destinations-required-m-components.md): 1. DataDestinations Annotation; 2. Hidden Destination Query; 3. Complete Section Document.

## queryMetadata.json Requirements

The `queriesMetadata` section must satisfy these rules for output destinations:

| Query | `loadEnabled` | `isHidden` | `queryName` |
|---|---|---|---|
| Source query (e.g., `BlankTable`) | `true` (or omit — it is the default) | omit | Required |
| Destination query (e.g., `BlankTable_DataDestination`) | **`false`** (mandatory) | `true` | Required |

**Critical:** The destination query **must** have `"loadEnabled": false`. Without it, refresh fails with:
> `ModelBuilderOutputDestinationInvalidOutputDestinationConfiguration: Destination query should have loadEnabled set to false.`

Example `queryMetadata.json`:

```json
{
  "formatVersion": "202502",
  "computeEngineSettings": {},
  "name": "<dataflow-display-name>",
  "allowNativeQueries": false,
  "queriesMetadata": {
    "BlankTable": {
      "queryName": "BlankTable",
      "queryId": "<guid>",
      "loadEnabled": true
    },
    "BlankTable_DataDestination": {
      "queryName": "BlankTable_DataDestination",
      "queryId": "<guid>",
      "isHidden": true,
      "loadEnabled": false
    }
  },
  "connections": [
    {
      "connectionId": "{\"ClusterId\": \"<cluster-guid>\", \"DatasourceId\": \"<connection-guid>\"}",
      "kind": "Lakehouse",
      "path": "Lakehouse"
    }
  ]
}
```

> **Note:** The server may strip `loadEnabled: true` from the source query on round-trip (it is the default). Its absence on read-back is not a bug. However, `loadEnabled: false` on the destination query **is preserved and required**.

> **Multi-connection dataflows:** If your source query also uses a credentialed connector (e.g., reading from a SQL database and writing to a Lakehouse), the `connections[]` array must include **both** the source connection and the destination connection. Missing either causes credential resolution failures at refresh time.

---

## Output Destination Steps (added to standard authoring workflow)

See [output-destinations-required-m-components.md](output-destinations-required-m-components.md).

## Destination Type: Lakehouse

### Discovering Lakehouse IDs

Use the Fabric Items API to list lakehouses in a workspace:

```bash
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/lakehouses" \
  --query "value[].{name:displayName, id:id}" -o table
```

### Lakehouse Destination Query Pattern

```m
shared MyQuery_DataDestination = let
    Pattern = Lakehouse.Contents([HierarchicalNavigation = null, CreateNavigationProperties = false, EnableFolding = false]),
    Navigation_1 = Pattern{[workspaceId = "<workspace-id>"]}[Data],
    Navigation_2 = Navigation_1{[lakehouseId = "<lakehouse-id>"]}[Data],
    TableNavigation = Navigation_2{[Id = "MyQuery", ItemKind = "Table"]}?[Data]?
in
    TableNavigation;
```

### Lakehouse Connection Binding

| Field | Value |
|---|---|
| `kind` | `"Lakehouse"` |
| `path` | `"Lakehouse"` |
| Connection type | `Lakehouse` (supports Anonymous-like auto-binding) |
| API-creatable? | Typically pre-exists; reuse via `GET /v1/connections` filter |

---

## Destination Type: Lakehouse Files

Write query results as a CSV or Parquet file to the Lakehouse Files section.

### Key Differences from Lakehouse Table

| Aspect | Table | File |
|---|---|---|
| TypeSettings | `[Kind = "Table"]` | `[Kind = "File"]` |
| Navigation suffix | `?[Data]?` | `?[Content]?` |
| Target navigation | `{[Id = "Name", ItemKind = "Table"]}` | Navigate to Files folder, then `{[Name = "file.csv"]}` |
| IsNewTarget | `true` (always for API) | `true` (always) |

### Lakehouse Files Destination Query Pattern

```m
shared MyQuery_DataDestination = let
    Pattern = Lakehouse.Contents([HierarchicalNavigation = null, CreateNavigationProperties = false, EnableFolding = false]),
    Navigation_1 = Pattern{[workspaceId = "<workspace-id>"]}[Data],
    Navigation_2 = Navigation_1{[lakehouseId = "<lakehouse-id>"]}[Data],
    FilesFolder = Navigation_2{[Id = "Files", ItemKind = "Folder"]}[Data],
    File = FilesFolder{[Name = "MyQuery.csv"]}?[Content]?
in
    File;
```

### DataDestinations Annotation for Files

```m
[DataDestinations = {[
  Definition = [Kind = "Reference", QueryName = "MyQuery_DataDestination", IsNewTarget = true],
  Settings = [Kind = "Automatic", TypeSettings = [Kind = "File"]]
]}]
shared MyQuery = ...
```

> **File format.** The file extension in the navigation step (e.g., `Files{[Name = "MyQuery.csv"]}`) determines the output format. Use `.csv` for CSV and `.parquet` for Parquet.

### Lakehouse Files Connection Binding

Same as Lakehouse Table — use the same Lakehouse connection:

| Field | Value |
|---|---|
| `kind` | `"Lakehouse"` |
| `path` | `"Lakehouse"` |

---

## Destination Type: Warehouse

Write query results to a Fabric Warehouse table.

### Discovering Warehouse IDs

```bash
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/warehouses" \
  --query "value[].{name:displayName, id:id}" -o table
```

### Warehouse Destination Query Pattern

```m
shared MyQuery_DataDestination = let
    Source = Fabric.Warehouse([HierarchicalNavigation = false, CreateNavigationProperties = false]),
    Workspace = Source{[workspaceId = "<workspace-id>"]}[Data],
    Warehouse = Workspace{[warehouseId = "<warehouse-id>"]}[Data],
    Table = Warehouse{[Schema = "dbo", Item = "MyQuery"]}?[Data]?
in
    Table;
```

| Element | Requirement |
|---|---|
| `HierarchicalNavigation = false` | Required — flat navigation with `Schema`/`Item` keys |
| `CreateNavigationProperties = false` | Required option |
| `warehouseId` | GUID of the target warehouse (**not** `warehouseName` — name-based keys fail for API-created dataflows) |
| `Schema` | SQL schema (typically `"dbo"`) |
| `Item` | Target table name — matches source query name |
| `?[Data]?` | Null-safe navigation for new tables |

### Warehouse Connection Binding

| Field | Value |
|---|---|
| `kind` | `"Warehouse"` |
| `path` | `"Warehouse"` |
| Connection type | `Warehouse` (typically OAuth2, pre-created) |
| API-creatable? | Typically pre-exists; reuse via `GET /v1/connections` filter |

### Finding Warehouse Connections

```bash
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/connections" \
  --query "value[?connectionDetails.type=='Warehouse'].{id:id, name:displayName, path:connectionDetails.path}" -o table
```

---

## Destination Type: Azure Data Explorer

See [output-destinations-required-m-components.md](output-destinations-required-m-components.md): ADX Destination Query Pattern; ADX Connection Binding; Finding ADX Connections.

## Destination Type: Azure SQL

### Azure SQL Destination Query Pattern

```m
shared MyQuery_DataDestination = let
    Source = Sql.Database("<server>.database.windows.net", "<database>", [HierarchicalNavigation = false, CreateNavigationProperties = false]),
    Table = Source{[Schema = "dbo", Item = "MyQuery"]}?[Data]?
in
    Table;
```

| Element | Requirement |
|---|---|
| Server | Fully qualified server name (e.g., `myserver.database.windows.net`) |
| Database | Database name |
| `HierarchicalNavigation = false` | Required — uses flat `Schema`/`Item` navigation |
| `Schema` | SQL schema (typically `"dbo"`) |
| `Item` | Target table name |
| `?[Data]?` | Null-safe navigation for new tables |

### Azure SQL Connection Binding

| Field | Value |
|---|---|
| `kind` | `"Sql"` |
| `path` | `"<server>;<database>"` (semicolon-separated, matching connection's registered path) |
| Connection type | `SQL` (supports Basic, OAuth2, ServicePrincipal) |
| API-creatable? | Basic/ServicePrincipal: Yes. OAuth2: No (portal) |

### Finding SQL Connections

```bash
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/connections" \
  --query "value[?connectionDetails.type=='SQL'].{id:id, name:displayName, path:connectionDetails.path, cred:credentialDetails.credentialType}" -o table
```

---

## Why ApplyChangesIfNeeded Is Required

API-created dataflows start in an **unpublished draft state**. The platform reconciles the draft on refresh **only** when using `ApplyChangesIfNeeded`:

| Refresh Option | Behavior on API-created dataflow |
|---|---|
| `SkipApplyChanges` (default) | Instant failure — stale metadata, draft never published |
| `ApplyChangesIfNeeded` | Re-parses M annotations, publishes draft, reconciles metadata, then executes |

After the first successful refresh, subsequent refreshes can use either option.

```json
{"executionData": {"executeOption": "ApplyChangesIfNeeded"}}
```

---

## Key Details

| Element | Requirement |
|---|---|
| `_DataDestination` suffix | Required naming convention for hidden query |
| `EnableFolding = false` | Required in Lakehouse destination query `Lakehouse.Contents()` call |
| `isHidden = true` | Set in queryMetadata for destination queries |
| `loadEnabled = false` | **Mandatory** on destination query in queryMetadata |
| Target table name | Uses source query name (table created on first refresh) |
| `IsNewTarget = true` | **Always for API-created dataflows** — even for existing tables |
| `Settings.Kind = "Automatic"` | Required for new tables (avoids column mapping errors) |
| Connection binding | Required in `queryMetadata.json connections[]` with composite `ClusterId`/`DatasourceId` ID |
| Explicit column types | **Required** — source query must produce typed columns (use `Table.TransformColumnTypes`). Untyped (`Any`) columns cause `unsupported by the destination` errors |

### IsNewTarget = true — Always for API-Created Dataflows

For dataflows created via REST API, **always** use `IsNewTarget = true` with `?[Data]?` null-safe operators — even when targeting an existing table. `IsNewTarget = false` with direct `[Data]` navigation fails on first refresh because the engine cannot resolve the table reference before the annotations are published.

**Behavior when targeting an existing table with `IsNewTarget = true`:**
- The table is dropped and recreated with the new schema on each refresh (replace semantics)
- This is equivalent to `UpdateMethod = [Kind = "Replace"]`

### Writing to an Existing Table (UI-published dataflows only)

The `IsNewTarget = false` pattern with `Settings.Kind = "Manual"` is **only** for dataflows already published through the Fabric UI. Do **not** use this for API-created dataflows.

```m
[DataDestinations = {[
  Definition = [Kind = "Reference", QueryName = "MyQuery_DataDestination", IsNewTarget = false],
  Settings = [
    Kind = "Manual",
    AllowCreation = false,
    DynamicSchema = false,
    UpdateMethod = [Kind = "Replace"],
    TypeSettings = [Kind = "Table"]
  ]
]}]
```

| Setting | `Kind = "Automatic"` | `Kind = "Manual"` |
|---|---|---|
| Mapping | Managed by engine | Explicit `ColumnSettings` required |
| Schema changes | Allowed (table dropped/recreated) | Must match exactly |
| Use case | New tables, flexible schema | Existing tables, preserve relationships |

**Update methods** (for `Manual` mode):
- `[Kind = "Replace"]` — data dropped and replaced each refresh
- `[Kind = "Append"]` — output appended to existing data

> **After first successful refresh**, an API-created dataflow is considered "published". Subsequent definition updates can switch to `IsNewTarget = false` with `Manual` settings if precise control is needed. However, `IsNewTarget = true` with `Automatic` continues to work for all refreshes.

---

## Complete Example: Blank Table to Lakehouse

See [output-destinations-required-m-components.md](output-destinations-required-m-components.md).

## Complete Example: Blank Table to Warehouse

See [output-destinations-required-m-components.md](output-destinations-required-m-components.md).

## Complete Example: Blank Table to ADX

See [output-destinations-complete-example-blank-table-to-adx.md](output-destinations-complete-example-blank-table-to-adx.md).

## Connection Creation Limitations

Not all connection types can be created programmatically via `POST /v1/connections`:

| Credential Type | API Creatable? | Notes |
|---|---|---|
| `Anonymous` | ✅ Yes | No user interaction (Web connector) |
| `Key` / `Basic` | ✅ Yes | Credentials passed in body |
| `ServicePrincipal` | ✅ Yes | App ID + secret in body |
| `WorkspaceIdentity` | ✅ Yes | Workspace managed identity |
| **`OAuth2`** | ❌ No | Requires interactive browser consent |

**Implications by destination type:**

| Destination | Connection Type | Supported Credentials | API Path |
|---|---|---|---|
| Lakehouse | `Lakehouse` | OAuth2 | Pre-create in portal, then reuse ID |
| Azure Data Explorer | `AzureDataExplorer` | OAuth2, ServicePrincipal, WorkspaceIdentity | OAuth2: portal. SP/WI: API-creatable |
| Azure SQL | `Sql` | Basic, ServicePrincipal, OAuth2 | Basic/SP: API-creatable. OAuth2: portal |

**Recommended pattern for automation:**
1. Pre-create OAuth2 connections once in the Fabric portal (one-time manual step)
2. List connections via `GET /v1/connections` and filter by type/path
3. Reuse the connection ID in all API-created dataflows

---

## Troubleshooting

See [output-destinations-complete-example-blank-table-to-adx.md](output-destinations-complete-example-blank-table-to-adx.md).
