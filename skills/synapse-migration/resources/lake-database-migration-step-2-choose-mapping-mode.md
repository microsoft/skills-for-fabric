# lake-database-migration: Step 2: Choose Mapping Mode, Step 4: Create Schemas (Mode A and Mode C Schema Assignments), Step 4b: Discover or Create 

> **Read `resources/lake-database-migration.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Step 2: Choose Mapping Mode](#step-2-choose-mapping-mode)
- [Mode A: Schemas (Default)](#mode-a-schemas-default)
- [Mode B: Separate Lakehouses](#mode-b-separate-lakehouses)
- [Mode C: Hybrid (Per-Database Assignment)](#mode-c-hybrid-per-database-assignment)
- [Schema Collision Handling (Mode A and Mode C Schema Assignments)](#schema-collision-handling-mode-a-and-mode-c-schema-assignments)
- [Step 4: Create Schemas (Mode A and Mode C Schema Assignments)](#step-4-create-schemas-mode-a-and-mode-c-schema-assignments)
- [Step 4b: Discover or Create ADLS Connection](#step-4b-discover-or-create-adls-connection)
- [Connection Discovery Strategy](#connection-discovery-strategy)
- [Probe-Test Logic](#probe-test-logic)
- [Creating a New Connection](#creating-a-new-connection)
- [Common Connection Errors](#common-connection-errors)

## Step 2: Choose Mapping Mode

Ask the user which mapping mode to use. The choice can be made at the **workspace level** (all databases follow the same pattern) or **per database** (hybrid mode).

### Mode A: Schemas (Default)

All Lake Databases → schemas within **one** target Lakehouse.

| Synapse | Fabric |
|---|---|
| Database `sales` | Schema `sales` in target Lakehouse |
| Database `marketing` | Schema `marketing` in target Lakehouse |
| Database `default` | Schema `dbo` (Lakehouse default) |

**Advantages**: Fewer items to manage; cross-schema queries via 2-part names; single SQL endpoint; aligns with Spark Migration Assistant behavior.

**Disadvantages**: Less isolation; shared OneLake path; harder to assign per-database permissions.

> **HMS databases** (created via Spark SQL `CREATE DATABASE`) are ideal candidates for Mode A because they only have a `default`/`dbo` schema — no collision risk, simple 1:1 mapping of database name → Fabric schema name.

### Mode B: Separate Lakehouses

Each Lake Database → its own Fabric Lakehouse.

| Synapse | Fabric |
|---|---|
| Database `sales` | Lakehouse `sales` |
| Database `marketing` | Lakehouse `marketing` |

**Advantages**: Strong isolation; independent security (OneLake RBAC per Lakehouse); independent SQL endpoints.

**Disadvantages**: More items to manage; cross-database queries require 3-part names; more shortcuts to create.

### Mode C: Hybrid (Per-Database Assignment)

Let the user assign each database individually — some go into a shared Lakehouse as schemas, others get their own dedicated Lakehouse. This is the most flexible option for workspaces with mixed ownership or security requirements.

**Example**:

| Synapse Database | Target Lakehouse | Maps As | Reason |
|---|---|---|---|
| `sales` | `Sales_Lakehouse` (dedicated) | Entire Lakehouse | Team-owned, needs own security boundary |
| `marketing` | `Marketing_Lakehouse` (dedicated) | Entire Lakehouse | Separate team, separate SQL endpoint |
| `staging_raw` | `ETL_Lakehouse` (shared) | Schema `staging_raw` | Shared ETL pipeline, same team |
| `staging_curated` | `ETL_Lakehouse` (shared) | Schema `staging_curated` | Shared ETL pipeline, same team |
| `default` | `ETL_Lakehouse` (shared) | Schema `dbo` | HMS default database, ETL workloads |

**When to use Hybrid**:
- Different databases are owned by different teams and need independent access control
- Some databases are tightly related (ETL stages, same domain) and benefit from consolidation
- Some databases need dedicated SQL endpoints for separate downstream consumers (Power BI, APIs)
- Mix of HMS databases (simple, no schemas) and Lake Database designer databases (may have inner schemas)

**User input format** — ask the user to provide an assignment map:

```json
{
  "databaseAssignments": [
    { "database": "sales",           "lakehouse": "Sales_Lakehouse",     "mode": "dedicated" },
    { "database": "marketing",       "lakehouse": "Marketing_Lakehouse", "mode": "dedicated" },
    { "database": "staging_raw",     "lakehouse": "ETL_Lakehouse",       "mode": "schema" },
    { "database": "staging_curated", "lakehouse": "ETL_Lakehouse",       "mode": "schema" },
    { "database": "default",         "lakehouse": "ETL_Lakehouse",       "mode": "schema" }
  ]
}
```

- `"mode": "dedicated"` — create a dedicated Lakehouse for this database; tables go under `dbo` schema (or inner schemas if they exist)
- `"mode": "schema"` — map this database as a schema within the shared Lakehouse; the schema name defaults to the database name

> **Schema collision handling** (for databases assigned as `"schema"` to the same Lakehouse): Apply the same composite naming rules as Mode A — see below.

### Schema Collision Handling (Mode A and Mode C Schema Assignments)

When Synapse databases contain inner schemas beyond `default`/`dbo`, a two-level namespace (`Database.Schema.Table`) must be flattened to one level (`Schema.Table`).

**Naming rules**:

| Synapse Source | Databases Have Inner Schemas? | Fabric Schema Name |
|---|---|---|
| `Database1.dbo.Table1` | No custom schemas in any database | `Database1` |
| `Database1.SchemaA.Table1` | Custom schemas exist | `Database1_SchemaA` |
| `Database1.dbo.Table4` | Custom schemas exist | `Database1` (drop `dbo`, use database name only) |
| `Database2.SchemaA.Table5` | Custom schemas in multiple databases | `Database2_SchemaA` (no collision) |

**Auto-detection logic**:

```
1. List all databases → for each, list schemas
2. If ALL databases have only default/dbo schema:
   → Simple mode: database name = Fabric schema name
3. If ANY database has custom schemas:
   → Composite mode: {database}_{schema} (except dbo → {database})
4. If ONLY ONE database is being migrated with custom schemas:
   → Pass-through mode: inner schema names map 1:1 to Fabric schemas
5. User can always override to Mode B or Mode C
```

> **Note**: In Mode C, collision detection only applies to databases assigned to the **same shared Lakehouse**. Databases with `"mode": "dedicated"` are independent — their inner schemas map directly to Fabric schemas with no collision risk.

**Emit a mapping report** before creating anything so the user can review name translations:

```
Mapping Report:
  Mode C (Hybrid) — 2 Lakehouses + 1 shared Lakehouse

  ETL_Lakehouse (shared):
    Synapse staging_raw.dbo.RawOrders         → ETL_Lakehouse.staging_raw.RawOrders
    Synapse staging_curated.dbo.CleanOrders   → ETL_Lakehouse.staging_curated.CleanOrders
    Synapse default.dbo.TempData              → ETL_Lakehouse.dbo.TempData

  Sales_Lakehouse (dedicated):
    Synapse sales.dbo.FactSales               → Sales_Lakehouse.dbo.FactSales
    Synapse sales.dbo.DimCustomer             → Sales_Lakehouse.dbo.DimCustomer

  Marketing_Lakehouse (dedicated):
    Synapse marketing.dbo.Campaigns           → Marketing_Lakehouse.dbo.Campaigns
```

---

## Step 4: Create Schemas (Mode A and Mode C Schema Assignments)

For each Synapse database (and its inner schemas), create the corresponding Fabric schema.

Schemas cannot be created via REST API — they require Spark SQL or the SQL endpoint:

```sql
CREATE SCHEMA IF NOT EXISTS Database1;
CREATE SCHEMA IF NOT EXISTS Database1_staging;
CREATE SCHEMA IF NOT EXISTS Database2;
CREATE SCHEMA IF NOT EXISTS Database2_staging;
```

Execute via:
- **SQL endpoint**: Connect to the Lakehouse SQL endpoint and run T-SQL
- **Fabric notebook**: Run in a notebook cell attached to the Lakehouse
- **Fabric REST API**: Execute via Livy session (`POST /v1/workspaces/{workspaceId}/lakehouses/{lakehouseId}/livySessions`)

---

## Step 4b: Discover or Create ADLS Connection

Shortcuts require a `connectionId` — a Fabric Connection object that holds credentials for accessing the ADLS Gen2 storage. The connection's credential (not the caller's Fabric token) is what Fabric uses to read data from storage.

### Connection Discovery Strategy

1. **List all connections**: `GET /v1/connections` (Fabric API)
2. **Filter by storage account**: Match connections where `connectionDetails.type == "AzureDataLakeStorage"` and `connectionDetails.path` contains the target storage hostname
3. **Filter by container**: Parse the container from the connection path. Skip connections locked to a different container than the one containing Synapse data
4. **Score and rank** candidates:

| Criteria | Score | Reason |
|---|---|---|
| Root path (no container lock) | +10 | Can access any container |
| Matches target container | +5 | Covers the Synapse data |
| OAuth2 credential | +2 | More likely to have current RBAC |
| WorkspaceIdentity credential | +0 | May lack RBAC, be disabled, or be blocked by policy |

5. **Probe-test** each candidate (highest score first): Create a temporary shortcut (`_probe_{tableName}`), check the response, then delete the probe. Use the first connection that succeeds.

### Probe-Test Logic

```python
# Create a probe shortcut with the candidate connection
probe_payload = {
    "name": "_probe_{tableName}",
    "path": "Tables",
    "target": {"type": "AdlsGen2", "adlsGen2": {
        "location": location, "subpath": subpath, "connectionId": candidate_id
    }}
}
resp = POST /v1/workspaces/{wsId}/items/{lhId}/shortcuts (probe_payload)

if resp.status_code in (200, 201, 409):
    # Connection works — delete probe, use this connection
    DELETE /v1/workspaces/{wsId}/items/{lhId}/shortcuts/Tables/_probe_{tableName}
    selected_connection_id = candidate_id
elif resp.status_code in (400, 403):
    # Credential issue — try next candidate
    continue
```

### Creating a New Connection

If no existing connection passes the probe, attempt programmatic creation in this order:

#### Attempt 1: Key-based connection (via ARM `listKeys`)

Use the ARM token to retrieve the storage account key, then create the connection:

```python
# Step 1: Get storage account key via ARM
arm_url = (
    f"https://management.azure.com/subscriptions/{subscription_id}"
    f"/resourceGroups/{resource_group}"
    f"/providers/Microsoft.Storage/storageAccounts/{storage_account_name}"
    f"/listKeys?api-version=2023-05-01"
)
key_resp = requests.post(arm_url, headers=arm_headers)

if key_resp.status_code == 200:
    storage_key = key_resp.json()["keys"][0]["value"]

    # Step 2: Create connection with Key credential
    create_conn = {
        "connectivityType": "ShareableCloud",
        "displayName": f"{storage_account_name}_{container}_migration",
        "connectionDetails": {
            "type": "AzureDataLakeStorage",
            "creationMethod": "AzureDataLakeStorage",
            "parameters": [
                {"dataType": "Text", "name": "server", "value": f"https://{storage_account_name}.dfs.core.windows.net"},
                {"dataType": "Text", "name": "path", "value": f"/{container}"}
            ]
        },
        "privacyLevel": "Organizational",
        "credentialDetails": {
            "singleSignOnType": "None",
            "connectionEncryption": "NotEncrypted",
            "skipTestConnection": False,
            "credentials": {
                "credentialType": "Key",
                "key": storage_key
            }
        }
    }
    conn_resp = requests.post("https://api.fabric.microsoft.com/v1/connections",
                              headers=fab_headers, json=create_conn)
    if conn_resp.status_code == 201:
        selected_connection_id = conn_resp.json()["id"]
```

> **Requires**: The caller must have `Microsoft.Storage/storageAccounts/listKeys/action` on the storage account (typically the `Storage Account Key Operator Service Role` or `Contributor` role).

#### Attempt 2: WorkspaceIdentity connection

If the Key approach fails (403 on `listKeys`), fall back to WorkspaceIdentity:

```python
create_conn = {
    "connectivityType": "ShareableCloud",
    "displayName": f"{storage_account_name}_{container}_migration",
    "connectionDetails": {
        "type": "AzureDataLakeStorage",
        "creationMethod": "AzureDataLakeStorage",
        "parameters": [
            {"dataType": "Text", "name": "server", "value": f"https://{storage_account_name}.dfs.core.windows.net"},
            {"dataType": "Text", "name": "path", "value": f"/{container}"}
        ]
    },
    "privacyLevel": "Organizational",
    "credentialDetails": {
        "singleSignOnType": "None",
        "connectionEncryption": "NotEncrypted",
        "skipTestConnection": False,
        "credentials": {"credentialType": "WorkspaceIdentity"}
    }
}
```

> **Requires**: The workspace's managed identity must have `Storage Blob Data Reader` RBAC on the storage account.

#### Why OAuth2 cannot be created via API

OAuth2 connections require interactive browser consent (authorization code grant flow). The Fabric Connections API explicitly rejects `credentialType: "OAuth2"` with `"CredentialType input is not supported for this API"`.

#### Fallback: Manual Portal creation

If both programmatic approaches fail, display the following manual-setup guidance:

```
No ADLS connection could be created automatically.
Please create one manually:

1. Open Fabric Portal → Settings → Manage connections and gateways
   https://app.fabric.microsoft.com/connections
   (MSIT: https://msit.powerbi.com/connections)
2. Click '+ New' → Cloud → Azure Data Lake Storage Gen2
3. Server: https://{storageAccount}.dfs.core.windows.net
   Path: /{container}
   Authentication: OAuth2 (sign in with credentials that have Storage Blob Data Reader)
4. Re-run the migration script — it will discover and probe-test the new connection.

Documentation: https://learn.microsoft.com/fabric/data-engineering/lakehouse-shortcuts#create-a-shortcut
```

### Common Connection Errors

| Error | Cause | Fix |
|---|---|---|
| 400 `"Stored Credential Operation - PowerBIEntityNotFound"` | Connection's OAuth token expired or was revoked | Re-authenticate the connection in Fabric Portal, or create a new one |
| 400 `"Stored Credential"` (any variant) | Connection credential is invalid, expired, or was rotated | Re-authenticate the connection or create a new one with fresh credentials |
| 403 on shortcut creation | Connection's identity lacks `Storage Blob Data Reader` on the storage account | Grant RBAC to the connection's identity |
| 429 `Retry-After: {N}` | Fabric API rate limit — too many shortcut calls in quick succession | Wait `Retry-After` seconds, then retry the same request |
| Connection reset / `ConnectionError` | Network-level timeout during shortcut creation (large batch) | Retry with exponential backoff; check network connectivity |
| 400 `"Required property 'connectionId' not found"` | Missing `connectionId` in the shortcut payload | Always include `connectionId` in the `adlsGen2` target |

---
