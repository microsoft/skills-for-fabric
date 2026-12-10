# Synapse Lake Database → Fabric Lakehouse Migration

Migrate Synapse Lake Databases and Hive Metastore metadata to Fabric Lakehouses via REST APIs.

> **Hive Metastore Coverage**: Synapse's built-in Hive Metastore (HMS) and Lake Databases share the **same underlying catalog**. Databases, tables, views, and partitions created via Lake Database designer, Spark SQL (`CREATE DATABASE`, `CREATE TABLE`), or notebook code (`df.write.saveAsTable(...)`) are all stored in the built-in HMS and are all visible through the Lake Database REST API used in this guide. This means **HMS migration for managed/built-in metastores is fully covered here** — no separate HMS export/import notebooks are needed.
>
> **External Hive Metastore** (Azure SQL DB / MySQL-backed): If your Synapse workspace uses an external HMS, see [external-hms-migration.md](external-hms-migration.md) for the complete migration guide using JDBC queries. Fabric does not support connecting to an external HMS — all metadata must be migrated into the Fabric Lakehouse catalog. External HMS support in Synapse is deprecated after Spark 3.4.

> **Prerequisite**: Authenticate to both Synapse and Fabric APIs before starting (see [COMMON-CLI.md § Authentication Recipes](../../../common/COMMON-CLI.md#authentication-recipes)).
> - Synapse data-plane audience: `https://dev.azuresynapse.net`
> - Fabric audience: `https://api.fabric.microsoft.com`

---

## Phase 1 Overview

Lake Databases must be migrated **before** Notebooks and Spark Job Definitions so that Fabric Lakehouses exist for notebook lakehouse binding (Phase 2, Step 4).

```
Phase 1: Lake Database Migration
├── Step 1: Inventory — list databases & tables from Synapse
├── Step 2: Choose mapping mode — schemas vs. separate Lakehouses
├── Step 3: Create Fabric Lakehouse(es)
├── Step 4: Create schemas (if using schema mapping mode)
├── Step 4b: Discover or create ADLS connection (probe-test candidates)
├── Step 5: Create OneLake shortcuts (Delta → Tables/, non-Delta → Files/)
├── Step 6: (Optional) Convert non-Delta tables to Delta
├── Step 7: Validate — verify catalog registration and data accessibility
└── Step 8: (Optional) Validate before proceeding to Phase 2
```

---

## Step 1: Inventory Synapse Lake Databases

### List All Databases

**Endpoint**: `GET {endpoint}/databases?api-version=2021-04-01`

```
GET https://{workspaceName}.dev.azuresynapse.net/databases?api-version=2021-04-01
```

Response contains `items[]` — each item has:
- `name` — database name
- `type` — always `"DATABASE"`
- `properties.source.location` — ADLS Gen2 base path (e.g., `abfss://container@storage.dfs.core.windows.net/dbname`)
- `properties.source.provider` — typically `"ADLS"`
- `properties.origin.type` — `"SPARK"` (Spark-native) or `"SQLOD"` (Serverless SQL-originated)

> **Filter**: Only migrate databases where `origin.type == "SPARK"` or `source.provider == "ADLS"`. Skip `SQLOD`-origin databases — these are Serverless SQL Pool views, not Spark Lake Databases.

### Get Database Details

**Endpoint**: `GET {endpoint}/databases/{databaseName}?api-version=2021-04-01`

Returns `DatabaseEntity` with `properties.source.location` (the warehouse directory path for managed tables).

### List Schemas in a Database

**Endpoint**: `GET {endpoint}/databases/{databaseName}/schemas?api-version=2021-04-01`

Returns `items[]` of schema objects. If only `default`/`dbo` exists, the database has no custom schemas.

### List Tables in a Database

**Endpoint**: `GET {endpoint}/databases/{databaseName}/tables?api-version=2021-04-01`

Each table item contains:
- `name` — table name
- `properties.tableType` — `"MANAGED"` or absent (external)
- `properties.namespace.databaseName` — parent database
- `properties.namespace.schemaName` — parent schema (may be `null` for default)
- `properties.storageDescriptor.columns[]` — column definitions with `name` and `originDataTypeName.typeName`
- `properties.storageDescriptor.format.formatType` — `"delta"`, `"parquet"`, `"csv"`, `"orc"`, `"avro"`, `"textfile"`, etc.
- `properties.storageDescriptor.source.location` — data file path in ADLS Gen2
- `properties.partitioning` — partition columns (if Hive-style partitioned)

### List Views

**Endpoint**: `GET {endpoint}/databases/{databaseName}/VIEWs?api-version=2021-04-01`

Returns view definitions. Extract the SQL for manual recreation in Fabric.

---

## Step 2: Choose Mapping Mode

See [lake-database-migration-step-2-choose-mapping-mode.md](lake-database-migration-step-2-choose-mapping-mode.md): Mode A: Schemas (Default); Mode B: Separate Lakehouses; Mode C: Hybrid (Per-Database Assignment).

## Step 3: Create Fabric Lakehouse(es)

### Create Lakehouse

**Endpoint**: `POST /v1/workspaces/{workspaceId}/items`

```json
{
  "displayName": "{lakehouseName}",
  "type": "Lakehouse",
  "description": "Migrated from Synapse Lake Database",
  "creationPayload": {
    "enableSchemas": true
  }
}
```

- **Mode A**: Create one Lakehouse with `enableSchemas: true`
- **Mode B**: Create one Lakehouse per database (still use `enableSchemas: true` if database had inner schemas)

> Returns HTTP 202 (LRO). Poll `Location` header until `status == "Succeeded"`. Response includes `id` (lakehouse ID needed for shortcuts and notebook binding).

**Handling name collisions (409)**:

If a Lakehouse with the same name already exists (HTTP 409), reuse it instead of failing:

```python
resp = requests.post(f"{FABRIC_BASE}/workspaces/{ws_id}/items", headers=fab_headers, json=payload)
if resp.status_code == 409:
    # Lakehouse already exists — look it up by name and reuse
    items = requests.get(f"{FABRIC_BASE}/workspaces/{ws_id}/items?type=Lakehouse", headers=fab_headers).json()
    existing = next((i for i in items.get("value", []) if i["displayName"] == lakehouse_name), None)
    if existing:
        lakehouse_id = existing["id"]
        print(f"  Reusing existing Lakehouse: {lakehouse_name} (id={lakehouse_id})")
```

### Capture Lakehouse Details

After creation, record these for later phases:
- `lakehouseId` — needed for OneLake shortcuts (Step 5) and notebook binding (Phase 2)
- `workspaceId` — needed for notebook `metadata.dependencies.lakehouse`
- `displayName` — needed for notebook lakehouse binding

---

## Step 4: Create Schemas (Mode A and Mode C Schema Assignments)

See [lake-database-migration-step-2-choose-mapping-mode.md](lake-database-migration-step-2-choose-mapping-mode.md).

## Step 4b: Discover or Create ADLS Connection

See [lake-database-migration-step-2-choose-mapping-mode.md](lake-database-migration-step-2-choose-mapping-mode.md): Connection Discovery Strategy; Probe-Test Logic; Creating a New Connection.

## Step 5: Create OneLake Shortcuts

See [lake-database-migration-step-5-create-onelake-shortcuts.md](lake-database-migration-step-5-create-onelake-shortcuts.md): Shortcut Target Decision; Create Shortcut API; Shortcut Target Path by Table Type.

## Step 6: Handle Non-Delta Tables

For non-Delta tables (Parquet, CSV, JSON, ORC, Avro), the shortcut is created under `Files/` (Step 5) and data is accessible via Spark. However, these tables are **not auto-registered** in the Lakehouse catalog. Choose one of the two options below.

### Option A: Convert to Delta (Recommended)

Converts the data to Delta format for full catalog registration, SQL endpoint access, and Power BI Direct Lake support.

```python
# Read from the shortcut path
df = spark.read.format("{originalFormat}").load("Files/{schemaName}/{tableName}")

# Write as Delta to the Tables section
df.write.format("delta").mode("overwrite").saveAsTable("{schemaName}.{tableName}")
```

For **partitioned tables**, preserve partition columns:

```python
df = spark.read.format("parquet").load("Files/{schemaName}/{tableName}")
df.write.format("delta") \
    .partitionBy("{partitionCol}") \
    .mode("overwrite") \
    .saveAsTable("{schemaName}.{tableName}")
```

> **Note**: This creates a physical copy of the data in Delta format. The original shortcut under `Files/` remains as a reference.

**Advantages**: Full Lakehouse catalog registration, SQL endpoint queries, Power BI Direct Lake, V-Order optimization, ACID transactions, time travel.

### Option B: Retain Original Format

Keep tables in their legacy format (Parquet, ORC, etc.) under `Files/`. This avoids data duplication and preserves the original file layout.

**Register in the catalog** — create an external table definition so Spark SQL and the SQL endpoint can query the data without converting it:

```sql
-- Register a non-Delta table pointing to the shortcut path
CREATE TABLE IF NOT EXISTS {schemaName}.{tableName}
USING {format}
LOCATION 'Files/{schemaName}/{tableName}';
```

For example:

```sql
-- Parquet table
CREATE TABLE IF NOT EXISTS sales.historical_orders
USING PARQUET
LOCATION 'Files/sales/historical_orders';

-- ORC table
CREATE TABLE IF NOT EXISTS analytics.legacy_events
USING ORC
LOCATION 'Files/analytics/legacy_events';
```

**For Hive-style partitioned tables** (`year=2024/month=01/` directory structure), you must also recover partition metadata after creating the table:

```sql
-- Register the partitioned table
CREATE TABLE IF NOT EXISTS {schemaName}.{tableName}
USING PARQUET
PARTITIONED BY ({partitionCols})
LOCATION 'Files/{schemaName}/{tableName}';

-- Recover partitions from directory structure
MSCK REPAIR TABLE {schemaName}.{tableName};
```

For example:

```sql
CREATE TABLE IF NOT EXISTS sales.transactions
USING PARQUET
PARTITIONED BY (year INT, month INT)
LOCATION 'Files/sales/transactions';

MSCK REPAIR TABLE sales.transactions;
```

> **Why `MSCK REPAIR TABLE`?** Non-Delta tables rely on HMS partition metadata for partition pruning. Unlike Delta (where `_delta_log` is self-describing), Hive-style partitioned tables need the catalog to know which partitions exist. Without this step, queries read all files instead of pruning to the relevant partitions — causing full scans and poor performance.

**After initial registration**, if new partitions are added to the source data (e.g., Synapse continues writing `year=2025/month=05/`), re-run `MSCK REPAIR TABLE` to pick up the new partitions.

**Limitations of retaining original format**:

| Capability | Delta (Option A) | Original Format (Option B) |
|---|---|---|
| Lakehouse Explorer UI (Tables section) | Yes | Yes (after `CREATE TABLE`) |
| SQL endpoint queries | Yes | Yes (after `CREATE TABLE`) |
| Power BI Direct Lake | Yes | **No** — requires Delta |
| V-Order optimization | Yes | **No** |
| ACID transactions / time travel | Yes | **No** |
| Partition pruning | Automatic | Requires `MSCK REPAIR TABLE` |
| Data duplication | Yes (new copy) | **No** (zero-copy via shortcut) |

### Decision Guide

```
Non-Delta table in Synapse:
├── Consumed by Power BI Direct Lake?
│   └── YES → Option A (convert to Delta)
├── Need ACID / time travel / merge operations?
│   └── YES → Option A (convert to Delta)
├── Large table, want to avoid data duplication?
│   └── YES → Option B (retain original format)
├── Read-only / archival data?
│   └── YES → Option B (retain original format)
└── Default recommendation
    └── Option A (convert to Delta) — Fabric is Delta-first
```

---

## Step 7: Validate

After migration, verify:

1. **Lakehouse catalog**: Check that Delta tables appear in the Lakehouse Explorer UI under Tables
2. **SQL endpoint**: Query migrated tables via the SQL endpoint to confirm schema and data
3. **Row counts**: Compare row counts between Synapse and Fabric for each table
4. **Shortcut health**: Verify shortcuts are accessible (`notebookutils.fs.ls("Tables/{schema}/")`)

---

## Object Type Reference

See [lake-database-migration-step-5-create-onelake-shortcuts.md](lake-database-migration-step-5-create-onelake-shortcuts.md): Full Inventory of Synapse Lake Database Object Types; Decision Tree.

## Step 8: (Optional) Validate Before Proceeding to Phase 2

Run these checks before migrating Notebooks. Notebooks rely on Lakehouses being healthy — missing shortcuts or unregistered tables cause immediate runtime failures.

| Check | How | Pass Criteria |
|---|---|---|
| Shortcut health | `notebookutils.fs.ls("Tables/{schema}/")` and `Files/{schema}/` | All shortcuts resolve; no `PathNotFound` errors |
| Row counts | Compare `SELECT COUNT(*)` on Synapse vs. Fabric for each table | Counts match (or are within acceptable tolerance for streaming tables) |
| Schema comparison | Compare column names, types, and order between Synapse and Fabric | Exact match |
| Non-Delta registration | `SHOW TABLES IN {schema}` | All Option B tables appear in catalog |
| Partition coverage | `SHOW PARTITIONS {schema}.{table}` for Option B partitioned tables | Partition count matches Synapse |

> **Do not proceed to Phase 2** until all shortcuts are healthy and row counts match. A notebook that reads from a missing or broken shortcut will fail silently or produce wrong results.

See [validation-testing.md → V2: Data Validation](validation-testing.md#v2-data-validation) for detailed scripts.
