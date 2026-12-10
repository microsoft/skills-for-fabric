# COMMON-CLI: Authentication Recipes, Fabric Control-Plane API via `az rest`, Job Execution

> **Read `common/COMMON-CLI.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Authentication Recipes](#authentication-recipes)
- [Environment Detection and API Configuration](#environment-detection-and-api-configuration)
- [Token Acquisition for Specific Audiences](#token-acquisition-for-specific-audiences)
- [Token-in-Variable Pattern](#token-in-variable-pattern)
- [Validate a Token (Debugging)](#validate-a-token-debugging)
- [Fabric Control-Plane API via `az rest`](#fabric-control-plane-api-via-az-rest)
- [Common Operations Reference](#common-operations-reference)
- [Resolve Workspace Properties by Name](#resolve-workspace-properties-by-name)
- [Resolve Item Properties by Name](#resolve-item-properties-by-name)
- [Item CRUD Operations](#item-crud-operations)
- [Pagination Pattern](#pagination-pattern)
- [Long-Running Operations (LRO) Pattern](#long-running-operations-lro-pattern)
- [Job Execution](#job-execution)
- [Run a Notebook](#run-a-notebook)
- [Run a Pipeline](#run-a-pipeline)
- [Refresh a Semantic Model](#refresh-a-semantic-model)
- [Check Job Status](#check-job-status)
- [Cancel a Running Job](#cancel-a-running-job)
- [Job Scheduling](#job-scheduling)
- [Composite Recipes](#composite-recipes)
- [End-to-End: Find Workspace → List Lakehouses → Read OneLake File](#end-to-end-find-workspace--list-lakehouses--read-onelake-file)
- [End-to-End: Discover SQL Endpoint → Query via sqlcmd](#end-to-end-discover-sql-endpoint--query-via-sqlcmd)
- [Run Notebook and Wait for Completion](#run-notebook-and-wait-for-completion)

## Authentication Recipes

All recipes below correspond to COMMON-CORE.md Authentication & Token Acquisition section. See COMMON-CORE.md for detailed prerequisites, Entra app registration requirements, and permission models.

```bash
# Interactive login (opens browser)
az login

# Fabric tenant with no Azure subscription:
az login --allow-no-subscriptions --tenant <tenantId>

# Headless / SSH / no-browser (device code):
az login --use-device-code --tenant <tenantId>

# Service Principal (client secret) — for CI/CD:
az login --service-principal --username <appId> --password <clientSecret> --tenant <tenantId>

# Service Principal (certificate) — preferred, no secret to rotate:
az login --service-principal --username <appId> --certificate /path/to/cert.pem --tenant <tenantId>

# Managed Identity (system-assigned):
az login --identity

# Managed Identity (user-assigned):
az login --identity --username <clientId>
```

> **`--allow-no-subscriptions`**: Many Fabric users lack an Azure subscription. Without this flag, `az login` reports "No subscriptions found" and subsequent commands may fail.

### Environment Detection and API Configuration

**All Fabric skills use environment-aware API configuration** (see COMMON-CORE.md Environment Detection Pattern for centralized pattern):

```bash
# Standard API Configuration - implemented per COMMON-CORE.md Environment Detection Pattern
FABRIC_API_BASE="https://api.fabric.microsoft.com"
FABRIC_RESOURCE_SCOPE="https://api.fabric.microsoft.com"

# API Versions (centrally managed)
FABRIC_API_VERSION="v1"
LIVY_API_VERSION="2023-12-01"

# Derived URLs
FABRIC_API_URL="$FABRIC_API_BASE/$FABRIC_API_VERSION"
LIVY_API_PATH="livyapi/versions/$LIVY_API_VERSION"
```

### Token Acquisition for Specific Audiences

After login, acquire tokens targeting the correct audience (COMMON-CORE.md Token Audiences / Scopes per Workload). Template:

```bash
az account get-access-token --resource <AUDIENCE> --query accessToken --output tsv
```

| Audience | Use For |
|---|---|
| `https://api.fabric.microsoft.com` | Fabric REST API |
| `https://storage.azure.com` | OneLake (DFS/Blob) and OneLake Table APIs |
| `https://database.windows.net` | SQL / TDS (Warehouse, SQL Endpoint, SQL Database) |
| `https://analysis.windows.net/powerbi/api` | Power BI / XMLA |

> **Note**: `az account get-access-token --resource` uses the v1.0 token endpoint internally. The double-slash gotcha for `database.windows.net` (COMMON-CORE.md) does **not** apply here — `az` handles it correctly.

### Token-in-Variable Pattern

For `curl` calls, capture tokens once and reuse:

```bash
FABRIC_TOKEN=$(az account get-access-token --resource https://api.fabric.microsoft.com --query accessToken --output tsv)
STORAGE_TOKEN=$(az account get-access-token --resource https://storage.azure.com --query accessToken --output tsv)
SQL_TOKEN=$(az account get-access-token --resource https://database.windows.net --query accessToken --output tsv)
```

> **Token lifetime**: Entra tokens typically expire after 60–90 minutes. For long-running scripts, check `--query expiresOn` and re-acquire before expiry.

### Validate a Token (Debugging)

```bash
TOKEN=$(az account get-access-token --resource https://api.fabric.microsoft.com --query accessToken --output tsv)
echo "$TOKEN" | cut -d'.' -f2 | base64 -d 2>/dev/null | jq .
```

Check key claims: `aud` (must match target resource), `exp` (Unix timestamp), `oid` (principal object ID), `tid` (tenant ID).

---

## Fabric Control-Plane API via `az rest`

All calls in this section correspond to COMMON-CORE.md Core Control-Plane REST APIs.
The `--resource` parameter ensures `az rest` acquires the correct Fabric token.
Every call must also carry the `--headers "x-ms-fabric-skill=$SKILL_NAME"` skill-attribution
header, where `$SKILL_NAME` is your `SKILL.md` `name:` value — assign it first, or inline
the literal name — see [§ Skill Attribution Header](COMMON-CLI.md#skill-attribution-header--x-ms-fabric-skill-required-on-every-fabric-api-call).

### Common Operations Reference

All operations use the `az rest` template from the Quick Reference section. Key endpoints:

| Operation | Method | URL Path | Notes |
|---|---|---|---|
| Catalog Search | POST | `/v1/catalog/search` | Body: `search`, `filter`, `pageSize`. Returns items with workspace context. |
| List Workspaces | GET | `/v1/workspaces` | Add `?roles=Admin` to filter by role |
| Get Workspace by ID | GET | `/v1/workspaces/$WS_ID` | |
| List Items | GET | `/v1/workspaces/$WS_ID/items` | Add `?type=Lakehouse` to filter |
| Get Item by ID | GET | `/v1/workspaces/$WS_ID/items/$ITEM_ID` | |
| List Items by Type | GET | `/v1/workspaces/$WS_ID/{type}s` | Returns richer `properties` (connection strings, etc.) |
| Get Item by Type + ID | GET | `/v1/workspaces/$WS_ID/{type}s/$ITEM_ID` | Returns richer `properties` |
| Create Workspace | POST | `/v1/workspaces` | Body: `displayName`, `description`, `capacityId` |
| Workspace Role Assignment | POST | `/v1/workspaces/$WS_ID/roleAssignments` | Body: `principal` (id, type), `role` |
| Provision Workspace Identity | POST | `/v1/workspaces/$WS_ID/provisionIdentity` | |
| List Capacities | GET | `/v1/capacities` | |

Where `{type}` is one of: `lakehouse`, `warehouse`, `sqlDatabase`, `notebook`, etc.

**Example — List workspaces as table**:
```bash
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces" \
  --query "value[].{name:displayName, id:id}" \
  --output table
```

**Example — List type-specific items with properties**:
```bash
# Lakehouses — returns sqlEndpointProperties, oneLakeTablesPath, etc.
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/lakehouses"
```

### Resolve Workspace Properties by Name

See [COMMON-CLI.md § Finding Workspaces and Items in Fabric](COMMON-CLI.md#finding-workspaces-and-items-in-fabric).

### Resolve Item Properties by Name

See [COMMON-CLI.md § Finding Workspaces and Items in Fabric](COMMON-CLI.md#finding-workspaces-and-items-in-fabric).

### Item CRUD Operations

**Create** (generic — works for any item type):
```bash
cat > /tmp/body.json << 'EOF'
{"displayName": "MyItem", "type": "Lakehouse", "description": "Optional description"}
EOF
az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items" \
  --body @/tmp/body.json
```

Common item types: `Lakehouse`, `Warehouse`, `Notebook`, `DataPipeline`, `SemanticModel`.

**Create with inline definition** (e.g., notebook with content):
```bash
# Base64-encode your .ipynb file, then:
ENCODED_CONTENT=$(base64 -w 0 < ./notebook.ipynb)
cat > /tmp/body.json << EOF
{
  "displayName": "MyNotebook",
  "type": "Notebook",
  "definition": {
    "format": "ipynb",
    "parts": [{
      "path": "notebook-content.ipynb",
      "payload": "$ENCODED_CONTENT",
      "payloadType": "InlineBase64"
    }]
  }
}
EOF
az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items" \
  --body @/tmp/body.json
```

> See ITEM-DEFINITIONS-CORE.md for per-item-type `format`, `path`, and content structure.

**Get definition** (retrieve content from existing item):
```bash
# getDefinition is a POST (not GET); empty body required or 411 error
RESPONSE=$(az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$ITEM_ID/getDefinition?format=ipynb" \
  --body '{}' \
  --output json 2>/dev/null)
```

> The `?format=` parameter is item-type-specific (e.g. `ipynb` for Notebook, `TMDL` for SemanticModel). Omit for item types with a single default format. See ITEM-DEFINITIONS-CORE.md for per-item-type parts and content structure.

**Update definition** (deploy content to existing item):
```bash
cat > /tmp/body.json << EOF
{
  "definition": {
    "format": "ipynb",
    "parts": [{
      "path": "notebook-content.ipynb",
      "payload": "$ENCODED_CONTENT",
      "payloadType": "InlineBase64"
    }]
  }
}
EOF
az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$ITEM_ID/updateDefinition" \
  --body @/tmp/body.json
```

**Update metadata**:
```bash
cat > /tmp/body.json << 'EOF'
{"displayName": "Updated Name", "description": "Updated description"}
EOF
az rest --method patch \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$ITEM_ID" \
  --body @/tmp/body.json
```

**Delete**:
```bash
az rest --method delete \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$ITEM_ID"
```

**Extract created item ID**:
```bash
cat > /tmp/body.json << 'EOF'
{"displayName": "DataLakehouse", "type": "Lakehouse"}
EOF
ITEM_ID=$(az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items" \
  --body @/tmp/body.json \
  --query "id" --output tsv)
```

### Pagination Pattern

Corresponds to COMMON-CORE.md Core Control-Plane REST APIs § Pagination.

The Fabric API uses continuation tokens for paged results. `az rest` combined
with a simple bash loop handles this:

```bash
# Generic paginated fetcher
fetch_all_pages() {
  local URL="$1"
  local RESOURCE="https://api.fabric.microsoft.com"
  local ALL_ITEMS="[]"
  local NEXT_URL="$URL"

  while [ -n "$NEXT_URL" ]; do
    RESPONSE=$(az rest --method get \
      --resource "$RESOURCE" \
      --url "$NEXT_URL" \
      --output json 2>/dev/null)

    PAGE_ITEMS=$(echo "$RESPONSE" | jq -c '.value // []')
    ALL_ITEMS=$(echo "$ALL_ITEMS $PAGE_ITEMS" | jq -sc 'add')

    NEXT_URL=$(echo "$RESPONSE" | jq -r '.continuationUri // empty')
  done

  echo "$ALL_ITEMS"
}

# Usage:
ALL_WORKSPACES=$(fetch_all_pages "https://api.fabric.microsoft.com/v1/workspaces")
echo "$ALL_WORKSPACES" | jq '.[].displayName'
```

### Long-Running Operations (LRO) Pattern

Corresponds to COMMON-CORE.md Core Control-Plane REST APIs § Long-Running Operations (LRO).

When an API returns `202 Accepted`, poll the `Location` header URL until a terminal state. Use this reusable helper:

```bash
# Usage: fabric_lro POST "https://api.fabric.microsoft.com/v1/..." '{"body":"..."}'
fabric_lro() {
  local METHOD="$1" URL="$2" BODY="$3"
  # Skill attribution: set SKILL_NAME to your SKILL.md `name:` value before calling.
  # If unset, the call is simply unattributed — never fail a request over a missing header.
  local TOKEN=$(az account get-access-token \
    --resource https://api.fabric.microsoft.com \
    --query accessToken --output tsv)

  local CURL_ARGS=(-si -X "$METHOD" "$URL" \
    -H "Authorization: Bearer $TOKEN" \
    -H "x-ms-fabric-skill: $SKILL_NAME" \
    -H "Content-Type: application/json")
  [ -n "$BODY" ] && CURL_ARGS+=(-d "$BODY")

  local RESPONSE=$(curl "${CURL_ARGS[@]}")
  local HTTP_STATUS=$(echo "$RESPONSE" | head -1 | awk '{print $2}')

  # If not 202, return the body directly (synchronous response)
  if [ "$HTTP_STATUS" != "202" ]; then
    echo "$RESPONSE" | sed '1,/^\r$/d'
    return 0
  fi

  local OP_URL=$(echo "$RESPONSE" | grep -i '^location:' | tr -d '\r' | awk '{print $2}')
  local RETRY=$(echo "$RESPONSE" | grep -i '^retry-after:' | tr -d '\r' | awk '{print $2}')
  RETRY=${RETRY:-5}

  echo "LRO started, polling $OP_URL every ${RETRY}s..." >&2
  while true; do
    sleep "$RETRY"
    local STATUS_JSON=$(curl -s "$OP_URL" \
      -H "Authorization: Bearer $TOKEN" \
      -H "x-ms-fabric-skill: $SKILL_NAME")
    local STATUS=$(echo "$STATUS_JSON" | jq -r '.status')
    echo "  status: $STATUS" >&2
    case "$STATUS" in
      Succeeded) echo "$STATUS_JSON"; return 0 ;;
      Failed)    echo "$STATUS_JSON"; return 1 ;;
    esac
  done
}
```

---

## Job Execution

Corresponds to COMMON-CORE.md Job Execution.

### Run a Notebook

```bash
NOTEBOOK_ID="<notebookId>"
az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$NOTEBOOK_ID/jobs/instances?jobType=RunNotebook"
```

> **Critical**: Use `jobType=RunNotebook`, NOT `DefaultJob`.
> `DefaultJob` silently fails for most item types.

### Run a Pipeline

```bash
PIPELINE_ID="<pipelineId>"
az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$PIPELINE_ID/jobs/instances?jobType=Pipeline"
```

### Refresh a Semantic Model

```bash
MODEL_ID="<semanticModelId>"
az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$MODEL_ID/jobs/instances?jobType=Refresh"
```

### Check Job Status

The POST above returns `202 Accepted` with a `Location` header. Use the LRO
pattern from Long-Running Operations (LRO) Pattern section, or:

```bash
JOB_INSTANCE_ID="<jobInstanceId>"
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$NOTEBOOK_ID/jobs/instances/$JOB_INSTANCE_ID"
```

### Cancel a Running Job

```bash
az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$NOTEBOOK_ID/jobs/instances/$JOB_INSTANCE_ID/cancel"
```

### Job Scheduling

URL pattern: `POST /v1/workspaces/$WS_ID/items/$ITEM_ID/jobs/{jobType}/schedules`

```bash
cat > /tmp/body.json << 'EOF'
{
  "enabled": true,
  "configuration": {
    "startDateTime": "2026-01-01T06:00:00.000Z",
    "endDateTime": "2027-01-01T06:00:00.000Z",
    "type": "Daily",
    "interval": 1,
    "localTimeZoneId": "UTC",
    "times": ["06:00"]
  }
}
EOF
az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$ITEM_ID/jobs/Pipeline/schedules" \
  --body @/tmp/body.json
```

**Required fields**: `enabled`, `configuration.startDateTime`, `configuration.endDateTime`, `configuration.type`

> **Gotchas**: URL path is `/jobs/{jobType}/schedules` — NOT `/jobs/instances/schedules`. `endDateTime` is required — omitting it returns 400. `type` values: `Daily`, `Weekly`, `Monthly`; `Weekly` also requires `weekDays` array.

**List / Delete schedules**:
```bash
# List
az rest --method get --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$ITEM_ID/jobs/Pipeline/schedules"
# Delete
az rest --method delete --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$ITEM_ID/jobs/Pipeline/schedules/$SCHEDULE_ID"
```

---

## Composite Recipes

These recipes combine multiple calls into common real-world workflows.
They use the helpers and patterns defined above (workspace resolution, token acquisition, `fabric_lro`).

### End-to-End: Find Workspace → List Lakehouses → Read OneLake File

```bash
#!/usr/bin/env bash
set -euo pipefail

WS_NAME="Marketing"
LH_NAME="SalesLakehouse"
FILE_PATH="Files/raw/latest_export.csv"

# Step 1: Resolve workspace ID (see Finding Workspaces and Items)
WS_ID=$(az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces" \
  --query "value[?displayName=='$WS_NAME'] | [0].id" \
  --output tsv)

# Step 2: Resolve lakehouse ID
LH_ID=$(az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/lakehouses" \
  --query "value[?displayName=='$LH_NAME'] | [0].id" \
  --output tsv)

# Step 3: Read file from OneLake (Storage token, not Fabric token)
STORAGE_TOKEN=$(az account get-access-token --resource https://storage.azure.com --query accessToken --output tsv)
curl -s "https://onelake.dfs.fabric.microsoft.com/$WS_ID/$LH_NAME.Lakehouse/$FILE_PATH" \
  -H "Authorization: Bearer $STORAGE_TOKEN" -H "x-ms-version: 2021-06-08"
```

### End-to-End: Discover SQL Endpoint → Query via sqlcmd

```bash
#!/usr/bin/env bash
set -euo pipefail

WS_ID="<workspaceId>"
LH_NAME="SalesLakehouse"

# Step 1: Resolve lakehouse and get SQL endpoint info
LH_ID=$(az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/lakehouses" \
  --query "value[?displayName=='$LH_NAME'] | [0].id" \
  --output tsv)

SQL_INFO=$(az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/lakehouses/$LH_ID" \
  --query "properties.sqlEndpointProperties" --output json)

SERVER=$(echo "$SQL_INFO" | jq -r '.connectionString')
STATUS=$(echo "$SQL_INFO" | jq -r '.provisioningStatus')

# Step 2: Query (if endpoint is ready)
if [ "$STATUS" = "Success" ]; then
  sqlcmd -S "$SERVER" -d "$LH_NAME" -G \
    -Q "SELECT TABLE_SCHEMA, TABLE_NAME FROM INFORMATION_SCHEMA.TABLES"
else
  echo "SQL endpoint not ready yet: $STATUS"
fi
```

### Run Notebook and Wait for Completion

Uses the `fabric_lro` helper from the Long-Running Operations (LRO) Pattern section:

```bash
#!/usr/bin/env bash
set -euo pipefail

WS_ID="<workspaceId>"
NOTEBOOK_ID="<notebookId>"

# fabric_lro handles the 202 → poll → terminal-state cycle
RESULT=$(fabric_lro POST \
  "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$NOTEBOOK_ID/jobs/instances?jobType=RunNotebook")

echo "$RESULT" | jq .
```

---
