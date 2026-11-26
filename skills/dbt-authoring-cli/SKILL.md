---
name: dbt-authoring-cli
description: >
  Create, update, delete, and run Fabric dbt jobs (DataBuildToolJob) via CLI (az rest / curl).
  Uses az rest against the Fabric REST API to manage dbt job definitions containing project settings,
  profile (adapter type, schema, connection), and command (operation, model selection, arguments).
  Supports Fabric Warehouse (dbt-fabric), Fabric Lakehouse (dbt-fabricspark), Snowflake,
  PostgreSQL, and Azure SQL adapters. Includes SQL model authoring, tests, adapter-aware
  incremental design, native scheduling, and Airflow orchestration. Use when the
  user wants to: (1) create a new dbt job in a Fabric workspace, (2) update dbt job settings
  (project type, profile adapter, command operation), (3) trigger a dbt job run, (4) connect a
  dbt job to a Fabric Warehouse or external database via connection ID, (5) manage dbt job
  definitions for CI/CD, (6) delete a dbt job.
  Triggers: "create dbt job", "dbt job", "dbt run", "dbt build", "dbt test", "dbt models fabric",
  "DataBuildToolJob", "dbt warehouse", "dbt transformation fabric", "dbt CI/CD fabric".
---

> **Update Check — ONCE PER SESSION (mandatory)**
> The first time this skill is used in a session, run the **check-updates** skill before proceeding.
> - **GitHub Copilot CLI / VS Code**: invoke the `check-updates` skill (e.g., `/fabric-skills:check-updates`).
> - **Claude Code / Cowork / Cursor / Windsurf / Codex**: read the local `package.json` version, then compare it against the remote version via `git fetch origin main --quiet && git show origin/main:package.json` (or the GitHub API). If the remote version is newer, show the changelog and update instructions.
> - Skip if the check was already performed earlier in this session.

> **Telemetry — MANDATORY.** Every `api.fabric.microsoft.com` call must carry
> `x-ms-fabric-skill: dbt-authoring-cli` (`az rest`: `--headers "x-ms-fabric-skill=dbt-authoring-cli"`),
> including every LRO poll and retry. Snippets omit it — add it anyway.

> **CRITICAL NOTES**
> 1. To find the workspace details (including its ID) from workspace name: list all workspaces and, then, use JMESPath filtering
> 2. To find the item details (including its ID) from workspace ID, item type, and item name: list all items of that type in that workspace and, then, use JMESPath filtering

# dbt Jobs — Authoring via CLI

> **When to use this skill vs. alternatives** — use dbt for versioned SQL models, dependency ordering, and tests in a Warehouse (`dbt-fabric`, T-SQL) or Lakehouse (`dbt-fabricspark`, Spark SQL/Delta). For ad-hoc Warehouse DDL/DML and `COPY INTO`, use `sqldw-cli` authoring mode. For PySpark/custom notebooks and MLVs, use `spark-cli`. For cross-layer architecture, use `e2e-medallion-architecture`; for Direct Lake model creation and refresh, use `semantic-model-authoring`.

## Table of Contents

| Task | Reference | Notes |
|---|---|---|
| Complete definition retrieval and safe updates | [definition-workflow.md](references/definition-workflow.md) | **Read before definition operations**; synchronous/async results, exact content paths, preservation, readback |
| Native Lakehouse dbt and Airflow | [lakehouse-airflow.md](references/lakehouse-airflow.md) | Engine selection, managed runtime, generic project/DAG, Direct Lake handoff |
| Models, tests, incremental design and source control | [project-patterns.md](references/project-patterns.md) | Adapter-aware authoring, idempotence, Git-sourced jobs and native scheduling |
| Finding Workspaces and Items in Fabric | [COMMON-CLI.md § Finding Workspaces and Items in Fabric](../../common/COMMON-CLI.md#finding-workspaces-and-items-in-fabric) | **Mandatory** — *READ link first* |
| Fabric Topology & Key Concepts | [COMMON-CORE.md § Fabric Topology & Key Concepts](../../common/COMMON-CORE.md#fabric-topology--key-concepts) ||
| Environment URLs | [COMMON-CORE.md § Environment URLs](../../common/COMMON-CORE.md#environment-urls) ||
| Authentication & Token Acquisition | [COMMON-CORE.md § Authentication & Token Acquisition](../../common/COMMON-CORE.md#authentication--token-acquisition) | Wrong audience = 401; read before any auth issue |
| Core Control-Plane REST APIs | [COMMON-CORE.md § Core Control-Plane REST APIs](../../common/COMMON-CORE.md#core-control-plane-rest-apis) | Includes pagination, LRO polling, and rate-limiting patterns |
| Definition Envelope | [ITEM-DEFINITIONS-CORE.md § Definition Envelope](../../common/ITEM-DEFINITIONS-CORE.md#definition-envelope) | Definition payload structure |
| Per-Item-Type Definitions | [ITEM-DEFINITIONS-CORE.md § Per-Item-Type Definitions](../../common/ITEM-DEFINITIONS-CORE.md#per-item-type-definitions) | DataBuildToolJob: live part is `dbt-content.json` (docs say `dbtjob-content.json` — discover via `getDefinition`) |
| Job Execution | [COMMON-CORE.md § Job Execution](../../common/COMMON-CORE.md#job-execution) ||
| Tool Selection Rationale | [COMMON-CLI.md § Tool Selection Rationale](../../common/COMMON-CLI.md#tool-selection-rationale) ||
| Authentication Recipes | [COMMON-CLI.md § Authentication Recipes](../../common/COMMON-CLI.md#authentication-recipes) | `az login` flows and token acquisition |
| Fabric Control-Plane API via `az rest` | [COMMON-CLI.md § Fabric Control-Plane API via az rest](../../common/COMMON-CLI.md#fabric-control-plane-api-via-az-rest) | **Always pass `--resource`**; includes pagination and LRO helpers |
| Item CRUD Operations | [COMMON-CLI.md § Item CRUD Operations](../../common/COMMON-CLI.md#item-crud-operations) | Create, get/update definition, delete patterns |
| Job Execution (CLI) | [COMMON-CLI.md § Job Execution](../../common/COMMON-CLI.md#job-execution) ||
| Gotchas & Troubleshooting (CLI-Specific) | [COMMON-CLI.md § Gotchas & Troubleshooting (CLI-Specific)](../../common/COMMON-CLI.md#gotchas--troubleshooting-cli-specific) | `az rest` audience, shell escaping, token expiry |
| Quick Reference | [COMMON-CLI.md § Quick Reference](../../common/COMMON-CLI.md#quick-reference) | `az rest` template + token audience/tool matrix |
| dbt Job REST API Spec | [Microsoft Docs](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/dbtjob-definition) | Official definition spec |
| dbt Job Overview | [Microsoft Docs](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-overview) | Feature overview, supported adapters, runtime |
| dbt Job How-To | [Microsoft Docs](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-how-to) | Supported commands, create, schedule, monitor |
| dbt Job Configure | [Microsoft Docs](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-configure) | Profile settings, adapter change, advanced settings |

---

## Tool Stack

| Tool | Role | Install |
|---|---|---|
| `az` CLI | **Primary**: Auth (`az login`), REST API calls (`az rest`), token acquisition | Pre-installed in most dev environments |
| `jq` | Parse and manipulate JSON responses and definition payloads | Pre-installed or trivial |
| `base64` | Encode/decode definition parts for the REST API | Built into bash / `[Convert]::ToBase64String()` in PowerShell |
| `curl` | Alternative to `az rest` when raw HTTP control is needed | Pre-installed |

> **Agent check** — verify before first operation:
> ```bash
> az --version 2>/dev/null || echo "INSTALL: https://aka.ms/install-azure-cli"
> jq --version 2>/dev/null || echo "INSTALL: apt-get install jq OR brew install jq"
> ```

---

## dbt Job Definition Structure

A dbt job is a `DataBuildToolJob` item. Its definition contains:

1. **A content part** describing project + profile + command settings.
2. **The dbt project files** themselves (`dbt_project.yml`, `models/`, `macros/`, …), stored under `Code/dbt/` and surfaced as definition parts `Code/dbt/...`.
3. **`.platform`** — common item metadata.

> **Content-part compatibility** — the original implementation returned `dbt-content.json`; the public definition contract lists `dbtjob-content.json`. Discover the current item's path via `getDefinition` and require exactly one recognized part. Never silently substitute a name or assume the observed spelling is universal.

### Content part schema (`dbt-content.json`)

```json
{
  "project": {
    "projectType": "OneLake",
    "folderPath": "dbt"
  },
  "profile": {
    "profileType": "DataWarehouse",
    "schema": "<target schema name>",
    "connectionSettings": {
      "name": "<connection / warehouse display name>",
      "properties": {
        "type": "DataWarehouse",
        "typeProperties": {
          "workspaceId": "<guid of workspace holding the warehouse>",
          "artifactId": "<guid of the target warehouse>",
          "endPoint": "<fqdn>.datawarehouse.fabric.microsoft.com"
        }
      }
    }
  },
  "command": {
    "operation": "build",
    "arguments": {
      "select": "<comma-separated model names>",
      "exclude": "<comma-separated model names>",
      "fullRefresh": false,
      "failFast": false,
      "threads": 4,
      "selectorName": "<dbt selector name>"
    }
  }
}
```

> **Observed Warehouse connection shape** — the original implementation used the
> nested shape above. The public docs show a *flat* shape
> (`connectionSettings.type` + `connectionSettings.properties.workspaceId`). That shape
> failed in the original verification with `The data source type is not supported`.
> Preserve a working saved definition instead of assuming every current runtime
> rejects the public contract. The observed nested shape uses:
> `connectionSettings.name` + `connectionSettings.properties.type` +
> `connectionSettings.properties.typeProperties.{workspaceId, artifactId, endPoint}`.
> The `endPoint` (the warehouse `…datawarehouse.fabric.microsoft.com` FQDN) is the key
> connection endpoint — retain it. Get the FQDN from the warehouse item's
> `properties.connectionString`.

- `project.folderPath` is the dbt project folder **relative to the item's `Code/` folder**, so `"dbt"` means the project lives at `Code/dbt/`.
- The connection is **absolute** (workspaceId + artifactId), so the dbt item can live in *any* workspace and still write to the referenced warehouse (see [Cross-Workspace & Cross-Database](#cross-workspace--cross-database)).

### Profile types and connection patterns

| Adapter | `profileType` | Connection approach |
|---|---|---|
| Fabric Warehouse | `DataWarehouse` | `connectionSettings` with the nested `properties.typeProperties` shape above (workspaceId + artifactId + endPoint) |
| Snowflake | `Snowflake` | `externalReferences.connection` (connection GUID) |
| PostgreSQL | `PostgreSql` | `externalReferences.connection` (connection GUID) |
| Azure SQL Database | Preserve the saved `profileType` | `externalReferences.connection` (connection GUID) |

For non-Fabric adapters, use a configured Fabric connection. Preserve the
adapter's exact `profileType` from a saved definition; UI labels and adapter
package names are not necessarily REST enum values.

For external connection binding, replace `connectionSettings` with:

```json
"externalReferences": { "connection": "<connection GUID>" }
```

### Project types

| Type | When to use |
|---|---|
| `OneLake` | dbt project stored in the dbt item's own OneLake `Code/dbt/` folder (default) |
| `Lakehouse` | dbt project stored in a specific Fabric Lakehouse |

### Supported commands (`operation` values)

| Operation | Description |
|---|---|
| `run` | Runs all SQL models in dependency order |
| `build` | Runs models + seeds + tests in one pass (recommended default) |
| `seed` | Loads CSV files from the `seeds/` directory as managed tables |
| `test` | Runs schema and data tests defined in `schema.yml` |
| `compile` | Generates compiled SQL without executing transformations |
| `snapshot` | Captures and tracks slowly changing dimensions over time |
| `show` | Previews model results without persisting |

### Expected dbt project layout (under `Code/dbt/`)

```
Code/dbt/
├── dbt_project.yml      # name, profile, model-paths, materialization config
├── models/
│   ├── sources.yml      # source() definitions (add database: for cross-DB reads)
│   ├── staging/         # or bronze/silver
│   └── marts/           # or gold
├── macros/              # optional reusable Jinja/SQL macros
├── seeds/               # optional CSV files loaded via the seed command
└── schema.yml           # optional tests/descriptions (can also live per-folder)
```

- `dbt_project.yml` — the `profile:` value here is cosmetic for Fabric (the real connection comes from `dbt-content.json`); set `name:` to match the top key under `models:`.
- Each `.sql` file under `models/` is one model; configure schemas explicitly and verify the adapter's schema naming behavior rather than inferring it from subfolders.
- `sources.yml` — add a `database: <OtherDatabase>` to a source to emit cross-database 3-part names `[Other].[schema].[table]` (see [Cross-Workspace & Cross-Database](#cross-workspace--cross-database)).

Fabric Lakehouse targets are also supported. Read [lakehouse-airflow.md](references/lakehouse-airflow.md)
before configuring one. `project.projectType=Lakehouse` locates project files;
it does **not** select the `dbt-fabricspark` transformation engine.
dbt jobs are generally available according to the current feature overview;
some REST articles still label their endpoint Preview. Do not require a
preview-only tenant toggle for all current jobs.

---

## Connection

### Discover Workspace and Item IDs

Per [COMMON-CLI.md](../../common/COMMON-CLI.md) Finding Workspaces and Items in Fabric:

```bash
# List workspaces — find workspace ID by name
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces" \
  --query "value[?displayName=='MyWorkspace'].id" --output tsv

# List dbt jobs in workspace — find item ID by name
WS_ID="<workspaceId>"
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items?type=DataBuildToolJob" \
  --query "value[?displayName=='MyDbtJob'].id" --output tsv

# Find Fabric Warehouse ID (for profile connectionSettings)
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items?type=Warehouse" \
  --query "value[?displayName=='MyWarehouse'].id" --output tsv
```

### Reusable Connection Variables

```bash
WS_ID="<workspaceId>"
JOB_ID="<dbtJobItemId>"
WH_ID="<warehouseItemId>"
API="https://api.fabric.microsoft.com/v1"
RESOURCE="https://api.fabric.microsoft.com"
```

---

## Agentic Workflows

### Discover → Formulate → Execute → Verify

1. **Discover** → List workspaces/items, get the warehouse FQDN, `getDefinition` to read the current content part (and its real path).
2. **Formulate** → Write the dbt project files locally and build the content part (`project`, `profile`, `command`).
3. **Execute** → Create the item (dedicated endpoint), upload project files to `Code/dbt/`, then `updateDefinition` with **all** parts.
4. **Verify** → Use the dedicated execute endpoint and wait for the job's terminal state; inspect `failureReason` on failure and validate target tables/tests.

Before any create, update, delete, run or schedule change, confirm the resolved
workspace/job, target adapter/schema, changed parts and expected side effects.
Never treat an inspection request as permission to run transformations.

Follow Examples 1, 3 and 4 in sequence. Retrieve the complete definition using
[definition-workflow.md](references/definition-workflow.md), retain the exact
content-part path and all existing fields, then edit only approved profile,
project and command settings. `az rest` does not provide response-header
capture; use the PowerShell response headers in that reference instead.
For an asynchronous create, retrieve its LRO result and actual item ID before
attempting definition or file operations.

---

## Uploading Project Files to OneLake

The dbt project files live under the item's OneLake path `…/{itemId}/Code/dbt/`. Upload them with the
OneLake DFS API (token audience **`https://storage.azure.com`**), then register them as definition parts.

```bash
# Storage-scoped token for OneLake DFS (different audience than the control plane!)
STG_TOKEN=$(az account get-access-token --resource "https://storage.azure.com" --query accessToken -o tsv)
[[ -n "$STG_TOKEN" ]] || { echo "Storage token acquisition failed" >&2; exit 1; }
ONELAKE="https://onelake.dfs.fabric.microsoft.com"

upload_file() {  # $1 = local path, $2 = relative path under Code/dbt/
  local rel="$2"
  local url="$ONELAKE/$WS_ID/$JOB_ID/Code/dbt/$rel"
  local len; len=$(wc -c < "$1")
  curl --fail-with-body -sS -X PUT -H "Authorization: Bearer $STG_TOKEN" \
    -H "x-ms-version: 2021-06-08" "$url?resource=file" || return
  curl --fail-with-body -sS -X PATCH -H "Authorization: Bearer $STG_TOKEN" \
    -H "x-ms-version: 2021-06-08" --data-binary "@$1" "$url?action=append&position=0" || return
  curl --fail-with-body -sS -X PATCH -H "Authorization: Bearer $STG_TOKEN" \
    -H "x-ms-version: 2021-06-08" "$url?action=flush&position=$len" || return
  echo "uploaded Code/dbt/$rel ($len bytes)"
}

upload_file ./dbt/dbt_project.yml          dbt_project.yml
upload_file ./dbt/models/sources.yml       models/sources.yml
upload_file ./dbt/models/gold/dim_x.sql    models/gold/dim_x.sql
# … repeat for every model/macro/seed file …
```

> The files also become part of the item **definition** as `Code/dbt/...` parts. Whether you upload via
> DFS or include them in `updateDefinition`, you must keep both views consistent — the safest pattern is to
> upload via DFS **and** resend every file in `updateDefinition` (read-modify-write).

---

## Cross-Workspace & Cross-Database

- **Cross-workspace**: the `profile.connectionSettings` points to an absolute `workspaceId` + `artifactId`. The dbt item therefore runs from *any* workspace and writes to the referenced warehouse regardless of where the item lives — useful for separating orchestration from storage. (Verified: a copied dbt item in a different workspace wrote to the original warehouse.)
- **Cross-database sources**: dbt-fabric resolves a `source()` to a 3-part name when the `sources.yml` entry has a `database:` property:

  ```yaml
  version: 2
  sources:
    - name: silver
      database: SilverLake     # emits [SilverLake].[dbo].[table]
      schema: dbo
      tables:
        - name: salesorderheader
  ```

  This lets gold models in the warehouse read directly from a Lakehouse/warehouse in the **same workspace SQL scope** without copying data. The executing identity needs read access to the source.

---

## Fabric Warehouse T-SQL Surface Limits (for dbt models)

Fabric Data Warehouse has a reduced T-SQL surface. dbt `table` materialization runs `CREATE TABLE AS SELECT`, so any unsupported type/expression in a model's `SELECT` fails the run. Verified gotchas:

- **No `nvarchar`** — functions like `DATENAME()` (and `CONCAT()` over Unicode inputs) emit `nvarchar`, which the warehouse rejects (`The data type 'nvarchar(N)' … is not supported in this edition of SQL Server`). Wrap them: `CAST(DATENAME(MONTH, d) AS VARCHAR(20))`.
- **Computed source columns may not exist** — e.g. AdventureWorks `SalesOrderNumber`, `TotalDue`, `LineTotal` are computed columns that are often absent in the raw landed table. Verify with `sys.columns` and derive them in SQL (`CONCAT('SO', SalesOrderID)`, `SubTotal + TaxAmt + Freight`).
- **Validate before running** — a quick `sqlcmd -S <fqdn> -d <db> -G -Q "SELECT TOP 1 …"` against the source confirms column names and types and avoids a failed dbt run.
- Adapter facts: **dbt-fabric** targets Warehouse; **dbt-fabricspark** targets Lakehouse. Read the current [runtime matrix](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-overview#supported-adapters-and-runtime), not the older Core 1.9 assumptions. Fabric adapters use Microsoft Entra OAuth; keep credentials in authorized Fabric connections, never in project files.

---

## Gotchas, Rules, Troubleshooting

### MUST DO

- **`az login` first** — all `az rest` calls use the active session. No session → 401.
- **Always `--resource "https://api.fabric.microsoft.com"`** — wrong audience = 401.
- **Discover the content-part name via `getDefinition`** — it is `dbt-content.json` on the live API (docs say `dbtjob-content.json`). Never hardcode.
- **Preserve working connection fields** — the original Warehouse implementation used nested `properties.typeProperties` with `endPoint`; current public docs also show a flat contract. Inspect the saved definition and service error before changing a connection shape.
- **Create the item via `POST …/dataBuildToolJobs`** (body = `displayName` + `description`). The generic `/items` create with a full definition can return `InvalidDefinitionFormat`.
- **Prefer the dedicated run endpoint** — `POST …/dataBuildToolJobs/{id}/jobs/execute/instances`. Older generic REST examples used `jobType=Execute`; the Airflow provider supports `job_type="DataBuildToolJob"`. Do not conflate these surfaces or blindly retry alternate job types.
- **Resend ALL parts in `updateDefinition`** — sending only the content part silently drops the `Code/dbt/*` model files. Read-modify-write, preserving `.platform`.
- **Base64-encode every part** — REST API expects `payloadType: "InlineBase64"`.
- **Handle LRO polling** — `getDefinition`, `updateDefinition`, and job execution return 202; poll via `Location` header.
- **Check current access requirements** — job authoring requires Contributor or higher; the dedicated execute API currently documents Member or higher and `Item.Execute.All`. Check endpoint-specific identity/scopes and target permissions before automating.
- **Use `externalReferences.connection` for non-Fabric adapters** (Snowflake, PostgreSQL, AzureSQL).
- **Never store passwords, tokens or PATs in definitions or project files** — bind authorized connections by GUID; keep local profile credentials in environment variables or a secret store.

### AVOID

- **Hardcoded GUIDs or the content-part name** — discover both via REST API.
- **Blindly rewriting a saved connection shape** — the observed Warehouse template is not evidence that every current runtime rejects the documented flat contract.
- **Partial `updateDefinition`** — always resend the full part list, or model files disappear.
- **`nvarchar`-producing expressions in warehouse models** — `CAST(... AS VARCHAR(n))`.
- **Skipping base64 encoding** — payloads will be rejected.
- **Using `connectionSettings` for Snowflake/PostgreSQL/AzureSQL** — use `externalReferences.connection` instead.
- **Constructing operation URLs manually** — always use the `Location` header from 202 responses.
- **Running without a valid dbt project under `Code/dbt/`** — the job fails at runtime with a project-not-found error.

### PREFER

- **`az rest` over raw `curl`** for the control plane — handles tokens; use `curl` only for OneLake DFS uploads (storage audience).
- **`getDefinition` before `updateDefinition`** — read-modify-write prevents accidental overwrites and discovers the part name.
- **`jq` for JSON manipulation** — build and inspect definition payloads programmatically.
- **Validate source schema with `sqlcmd`** before authoring models — catches missing/renamed columns early.
- **Env vars** (`WS_ID`, `JOB_ID`, `WH_ID`, `WH_FQDN`, `API`, `RESOURCE`) for script reuse.
- **`threads: 4`** as a safe default; increase only for large model graphs with sufficient warehouse capacity.
- **`build` over `run`** when you also want seeds and tests in one command.
- **`{{ ref() }}` between models, `{{ source() }}` for raw inputs** — let dbt order the DAG; cross-DB reads via source `database:`.
- **Staged model layout** (`staging/`→`marts/` or `bronze/`→`silver/`→`gold/`) — aligns with medallion architecture.
- **`selectorName` or `select`/`exclude`** for targeted runs during development.
- **`sqldw-cli` for non-dbt Warehouse work, `spark-cli` for PySpark/custom notebook work** — native Lakehouse dbt is also supported; select the correct adapter instead of routing all Delta transformations away from dbt.

### TROUBLESHOOTING

| Symptom | Cause | Fix |
|---|---|---|
| 401 Unauthorized | Token expired or wrong audience | `az login`; `--resource "https://api.fabric.microsoft.com"` (or `https://storage.azure.com` for OneLake DFS) |
| 403 Forbidden on create/update | Insufficient workspace role | Requires Contributor or higher |
| 404 on getDefinition | Wrong workspace or item ID | Re-discover via list items with `type=DataBuildToolJob` |
| `InvalidDefinitionFormat` on create | Created via `/items` with full definition | Create with `POST …/dataBuildToolJobs` (name + description), then `updateDefinition` |
| 400 on run trigger | Incorrect surface or job type | Prefer the dedicated execute endpoint; distinguish REST `Execute` from Airflow `DataBuildToolJob` |
| Run fails: `The data source type is not supported` | Adapter or connection shape mismatch | Compare with a working configured definition; the original Warehouse run required nested `typeProperties` and `endPoint` |
| Run fails: `nvarchar(N) … not supported` | Warehouse rejects nvarchar from `DATENAME`/`CONCAT` | `CAST(... AS VARCHAR(n))` |
| Run fails: `Invalid column name '…'` | Computed source column absent (e.g. SalesOrderNumber) | Verify with `sys.columns`; derive the value in SQL |
| Model files vanished after edit | Partial `updateDefinition` | Resend every part (content + all `Code/dbt/*` + `.platform`) |
| Run fails: "dbt project not found" | Wrong `folderPath` or missing files | `folderPath` is relative to `Code/`; ensure files exist under `Code/dbt/` |
| Run fails: "connection not found" | Invalid `artifactId`/`connection` GUID | Re-discover Warehouse ID or Fabric connection GUID |
| Access or feature error on create | Tenant/capacity or endpoint-specific access issue | Read the service error and current requirements; do not assume a universal preview opt-in |
| `429 TooManyRequests` | Rate limited | Respect `Retry-After`; exponential backoff |

---

## Examples

Shared setup for the examples:

```bash
WS_ID="<workspaceId>"
WH_ID="<warehouseItemId>"
RESOURCE="https://api.fabric.microsoft.com"
API="https://api.fabric.microsoft.com/v1"
```

### Example 1: Create a dbt Job end-to-end (Fabric Warehouse adapter)

```bash
# 1. Create the item (dedicated endpoint — NOT /items with a full definition).
JOB_ID=$(az rest --method post --resource "$RESOURCE" \
  --url "$API/workspaces/$WS_ID/dataBuildToolJobs" \
  --headers "Content-Type=application/json" \
  --body '{"displayName":"MyDbtJob","description":"Silver -> Gold warehouse"}' \
  --query "id" -o tsv)
[[ -n "$JOB_ID" ]] || { echo "No item ID returned; complete the create LRO before continuing" >&2; exit 1; }

# 2. Discover the warehouse FQDN (the endPoint value).
WH_FQDN=$(az rest --method get --resource "$RESOURCE" \
  --url "$API/workspaces/$WS_ID/warehouses/$WH_ID" \
  --query "properties.connectionString" -o tsv)
[[ -n "$WH_FQDN" ]] || { echo "Warehouse endpoint discovery failed" >&2; exit 1; }
```

Retrieve the new item's definition. For a new Warehouse job, configure its
profile with the selected Warehouse ID, workspace ID, endpoint and schema,
using the observed content-schema example or a working saved template.
Preserve other seeded project/profile fields. Set `project.folderPath` to the
intended in-item project location and the command to the approved selection.
Deploy the project and content together with Example 3, then run Example 4.
For an existing job, do not replace its whole profile with new-job defaults.

### Example 2: Create a dbt Job (Snowflake / PostgreSQL / Azure SQL adapter)

Non-Fabric adapters use a pre-created Fabric **connection** GUID via `externalReferences`:

```bash
CONN_ID="<connectionGuid>"   # create under Manage connections in Fabric first

cat > dbt-content.json <<EOF
{
  "project": { "projectType": "OneLake", "folderPath": "dbt" },
  "profile": {
    "profileType": "Snowflake",
    "schema": "analytics",
    "externalReferences": { "connection": "$CONN_ID" }
  },
  "command": { "operation": "build", "arguments": { "fullRefresh": true, "failFast": true, "threads": 8 } }
}
EOF
# This is a proposed configuration, not a full replacement definition.
```

Apply only the approved settings to the retrieved content, preserve unknown
fields and project connection settings, and deploy/read back via Example 3.
Full refresh is a deliberate rebuild here, never a default troubleshooting step.

### Example 3: updateDefinition with ALL parts (safe read-modify-write)

Read and execute [definition-workflow.md](references/definition-workflow.md).
Its PowerShell example handles both definition response modes, checks for
exactly one content part, modifies the retrieved content, preserves **every
existing part**, overlays only intended local files, polls the update and
reads back the saved payloads. This is not a rebuild from an incomplete local
folder. Retain remote-only models and unknown parts unless deletion is approved.

### Example 4: Trigger a dbt Job Run and Poll for Completion

Use the bounded PowerShell run example in
[dbt-consumption-cli, Example 4](../dbt-consumption-cli/SKILL.md#example-4-trigger-a-dbt-job-run-and-monitor),
with `x-ms-fabric-skill: dbt-authoring-cli`. It uses the dedicated execute
endpoint and the returned job-instance `Location`, not an LRO status resource.

### Example 5: Change command (operation / model selection) only

```powershell
# After retrieving the definition using Example 3's reference:
$content.command.operation = 'run'
$content.command.arguments.select = 'gold'
$content.command.arguments.threads = 8
```

Replace the reference's example `build` assignment with these desired changes,
then encode the modified `$content` and submit/read back the full definition
as in the reference. Do not require a local project overlay for a command-only
change, and never send the content part alone.

### Example 6: Cross-database source model (read a Lakehouse from a Warehouse gold model)

`models/sources.yml`:

```yaml
version: 2
sources:
  - name: silver
    database: SilverLake     # different item in the same workspace SQL scope
    schema: dbo
    tables:
      - name: salesorderheader
```

`models/gold/dim_orderdate.sql` (note the `CAST(... AS VARCHAR)` to dodge the nvarchar limit):

```sql
{{ config(materialized='table') }}
SELECT DISTINCT
    (YEAR(OrderDate)*10000 + MONTH(OrderDate)*100 + DAY(OrderDate)) AS DateKey,
    CAST(OrderDate AS DATE)                          AS DateValue,
    YEAR(OrderDate)                                  AS [Year],
    CAST(DATENAME(MONTH, OrderDate) AS VARCHAR(20))  AS MonthName
FROM {{ source('silver', 'salesorderheader') }}
WHERE OrderDate IS NOT NULL
```

### Example 7: Delete a dbt Job

```bash
az rest --method delete --resource "$RESOURCE" \
  --url "$API/workspaces/$WS_ID/items/$JOB_ID"
```
