# lake-database-migration: Step 5: Create OneLake Shortcuts, Object Type Reference

> **Read `resources/lake-database-migration.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Step 5: Create OneLake Shortcuts](#step-5-create-onelake-shortcuts)
- [Shortcut Target Decision](#shortcut-target-decision)
- [Create Shortcut API](#create-shortcut-api)
- [Shortcut Target Path by Table Type](#shortcut-target-path-by-table-type)
- [Authentication for Shortcuts](#authentication-for-shortcuts)
- [Shortcut Granularity Strategy](#shortcut-granularity-strategy)
- [Shortcut Creation Error Cascade](#shortcut-creation-error-cascade)
- [Object Type Reference](#object-type-reference)
- [Full Inventory of Synapse Lake Database Object Types](#full-inventory-of-synapse-lake-database-object-types)
- [Decision Tree](#decision-tree)

## Step 5: Create OneLake Shortcuts

### Shortcut Target Decision

| Table Format | Table Type | Shortcut Location | Result |
|---|---|---|---|
| **Delta** | Managed | `Tables/{schema}/{tableName}` | Auto-registers in Lakehouse catalog |
| **Delta** | External | `Tables/{schema}/{tableName}` | Auto-registers in Lakehouse catalog |
| **Parquet** | Managed or External | `Files/{schema}/{tableName}` | Accessible via Spark; not auto-registered |
| **CSV** | Managed or External | `Files/{schema}/{tableName}` | Accessible via Spark; not auto-registered |
| **JSON** | Managed or External | `Files/{schema}/{tableName}` | Accessible via Spark; not auto-registered |
| **ORC** | Managed or External | `Files/{schema}/{tableName}` | Accessible via Spark; not auto-registered |
| **Avro** | Managed or External | `Files/{schema}/{tableName}` | Accessible via Spark; not auto-registered |

### Create Shortcut API

**Endpoint**: `POST /v1/workspaces/{workspaceId}/items/{lakehouseId}/shortcuts`

> **Note**: The endpoint uses `/items/{lakehouseId}/shortcuts`, NOT `/lakehouses/{lakehouseId}/shortcuts` (which returns 404).

```json
{
  "name": "{tableName}",
  "path": "Tables/{schemaName}",
  "target": {
    "type": "AdlsGen2",
    "adlsGen2": {
      "location": "https://{storageAccount}.dfs.core.windows.net",
      "subpath": "/{container}/{path/to/table}",
      "connectionId": "{connectionId}"
    }
  }
}
```

> **`connectionId` is required**. Without it, the API returns 400 `"Required property 'connectionId' not found"`. See Step 4b above for how to discover or create the connection.

### Shortcut Target Path by Table Type

**Managed tables**: The data path is under the Synapse workspace warehouse directory:
```
abfss://{container}@{storage}.dfs.core.windows.net/synapse/workspaces/{workspace}/warehouse/{database}/{tableName}
```
Split this into:
- `location`: `https://{storage}.dfs.core.windows.net`
- `subpath`: `/{container}/synapse/workspaces/{workspace}/warehouse/{database}/{tableName}`

**External tables**: Use the `storageDescriptor.source.location` path directly:
```
abfss://{container}@{storage}.dfs.core.windows.net/{custom/path/to/table}
```
Split into:
- `location`: `https://{storage}.dfs.core.windows.net`
- `subpath`: `/{container}/{custom/path/to/table}`

### Authentication for Shortcuts

Shortcut creation involves two separate authorization checks:

1. **Fabric API authorization** (your token): Must have Contributor/Admin role on the Fabric workspace to call the Shortcuts API
2. **Storage data access** (connection's credential): The connection's identity must have **Storage Blob Data Reader** (or higher) on the target ADLS Gen2 storage account/container

> The connection credential — not the API caller's token — is what Fabric uses to read data from storage at runtime. See Step 4b for connection discovery.

### Shortcut Granularity Strategy

Choose between per-table shortcuts or per-database shortcuts based on the table format:

| Scenario | Strategy | Shortcuts Created | Catalog Registration |
|---|---|---|---|
| **All Delta tables** | Per-table under `Tables/{schema}/` | One per table | Automatic |
| **All non-Delta tables** | Per-database under `Files/{schema}/` | One per database (with tables) | Requires `CREATE TABLE USING {format}` |
| **Mixed formats** | Per-table for Delta → `Tables/`; per-database for non-Delta → `Files/` | Hybrid | Automatic for Delta; manual for non-Delta |

**Per-database shortcut** (non-Delta): Instead of creating 111 individual shortcuts, create one shortcut per database pointing to the warehouse directory. All tables appear as subfolders.

```json
{
  "name": "{databaseName}",
  "path": "Files/{schemaName}",
  "target": {
    "type": "AdlsGen2",
    "adlsGen2": {
      "location": "https://{storageAccount}.dfs.core.windows.net",
      "subpath": "/{container}/synapse/workspaces/{workspace}/warehouse/{database}",
      "connectionId": "{connectionId}"
    }
  }
}
```

This creates `Files/{schema}/{databaseName}/` containing all table subfolders. Access via:
```python
df = spark.read.parquet("Files/{schema}/{databaseName}/{tableName}")
```

> **When to use per-database shortcuts**: When all tables in the database are non-Delta (parquet, CSV, etc.) and the tables share a common warehouse directory path. This reduces the number of shortcuts from N (tables) to M (databases with tables).

### Shortcut Creation Error Cascade

When creating shortcuts in bulk (many tables across many databases), certain errors indicate that **all remaining shortcuts will also fail**. Abort early to avoid wasting API calls:

| Error | Action | Rationale |
|---|---|---|
| **403** (permission denied) | **Abort all remaining shortcuts** | The connection lacks `Storage Blob Data Reader` on the storage account — every subsequent shortcut to the same account will also fail |
| **400 "Stored Credential"** | **Abort all remaining shortcuts** | The connection's credential is invalid — no shortcut using this connection will succeed |
| **ConnectionError / reset** | **Abort all remaining shortcuts** | Network-level failure — likely a transient outage affecting all requests |
| **429** (rate limit) | **Wait `Retry-After` seconds, then retry** | Transient — the same request will succeed after the cooldown period |
| **409** (conflict) | **Continue** — treat as success | Shortcut already exists (idempotent re-run) |
| **404** (not found) | **Continue** — skip this table | The source path doesn't exist; other tables may still be valid |

**Implementation pattern**:

```python
abort_shortcuts = False
for db_name, tables in db_inventory.items():
    if abort_shortcuts:
        # Record remaining as skipped
        break
    for table in tables:
        resp = create_shortcut(table, connection_id)
        if resp.status_code in (200, 201, 409):
            # Success or already exists — continue
            pass
        elif resp.status_code == 403:
            print(f"403 — connection lacks storage access. Aborting remaining shortcuts.")
            abort_shortcuts = True
            break
        elif resp.status_code == 400 and "Stored Credential" in resp.text:
            print(f"400 — connection credential invalid. Aborting remaining shortcuts.")
            abort_shortcuts = True
            break
        elif resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", 30))
            time.sleep(retry_after)
            resp = create_shortcut(table, connection_id)  # retry once
        # else: log and continue
```

> **Why abort on 403/400?** These are not transient — they indicate a systemic permission or credential issue that affects every shortcut using the same connection. Continuing wastes API quota and produces N identical error messages. Fix the root cause, then re-run.

---

## Object Type Reference

### Full Inventory of Synapse Lake Database Object Types

| Object Type | API Artifact Type | Fabric Support | Migration Action |
|---|---|---|---|
| **Delta table (managed)** | `TABLE` (formatType: delta, tableType: MANAGED) | Lakehouse Tables (shortcut) | Shortcut → auto-registers |
| **Delta table (external)** | `TABLE` (formatType: delta) | Lakehouse Tables (shortcut) | Shortcut → auto-registers |
| **Parquet table (managed)** | `TABLE` (formatType: parquet, tableType: MANAGED) | Lakehouse Files (shortcut) | Shortcut under Files/; Option A (Delta conversion) or Option B (retain + `CREATE TABLE` + `MSCK REPAIR TABLE`) |
| **Parquet table (external)** | `TABLE` (formatType: parquet) | Lakehouse Files (shortcut) | Shortcut under Files/; Option A or Option B |
| **CSV table** | `TABLE` (formatType: csv/textfile) | Lakehouse Files (shortcut) | Shortcut under Files/; Option A (recommended) or Option B |
| **JSON table** | `TABLE` (formatType: json) | Lakehouse Files (shortcut) | Shortcut under Files/; Option A (recommended) or Option B |
| **ORC table** | `TABLE` (formatType: orc) | Lakehouse Files (shortcut) | Shortcut under Files/; Option A or Option B |
| **Avro table** | `TABLE` (formatType: avro) | Lakehouse Files (shortcut) | Shortcut under Files/; Option A or Option B |
| **View** | `VIEW` | Not directly migratable | Extract SQL; recreate as Spark SQL `CREATE VIEW` or SQL endpoint view |
| **Schema** | `SCHEMA` | Lakehouse Schema | `CREATE SCHEMA IF NOT EXISTS {name}` |
| **Function (UDF)** | `FUNCTION` | Not migratable via API | Recreate manually via `spark.udf.register()` or `CREATE FUNCTION` |
| **Partition Info** | `PARTITIONINFO` | Preserved via shortcut | Delta: automatic. Non-Delta: directory structure preserved |
| **Relationship** | `RELATIONSHIP` | No Fabric equivalent | Document for reference only |

### Decision Tree

```
For each table in Synapse Lake Database:
├── Is format Delta?
│   ├── YES → Create shortcut under Tables/{schema}/ → auto-registers in catalog ✅
│   └── NO (Parquet/CSV/JSON/ORC/Avro)
│       ├── Option A: Convert to Delta → Shortcut under Files/ → Spark read → write as Delta to Tables/
│       └── Option B: Retain format → Shortcut under Files/ → CREATE TABLE USING {format} → MSCK REPAIR TABLE (if partitioned)
│
├── Is table Managed?
│   ├── YES → Shortcut target = Synapse warehouse directory path
│   │         (ensure Fabric identity has Storage Blob Data Reader on Synapse primary storage)
│   └── NO (External) → Shortcut target = original ADLS Gen2 path
│
└── Is it a View/Function/Relationship?
    ├── View → Extract SQL, recreate in Fabric
    ├── Function → Recreate via spark.udf.register()
    └── Relationship → Document only (no Fabric equivalent)
```

---
