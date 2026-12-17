# COMMON-CLI.md — CLI Implementation Patterns for Microsoft Fabric

> **Purpose**: This document translates every REST specification in
> `COMMON-CORE.md` into concrete, copy-pasteable CLI
> invocations using **the lowest-footprint tooling available** in the target
> agent environments (GitHub Copilot CLI, Claude Code / Cowork).
>
> **Local-development recipes**: `az` (Azure CLI ≥ 2.55), `curl`, standard POSIX shell
> (`bash`), and `jq`.  These are pre-installed or trivially available in most
> development environments, not guaranteed in hosted agents. Follow the tool
> selection rules below before using a recipe.

---

## Tool Selection Rationale

**Shared execution instructions, not per-skill dependencies.** Skills describe
the operation, public API method/path, payload, expected result and safety
conditions. Before live service calls, read the applicable canonical guidance
or a qualifying generated excerpt that covers the operation. Do not choose an
executable in skill content or hand-copy authentication and header recipes into
`SKILL.md`, references or scripts. The mandatory per-skill telemetry block is
an intentional exception: keep the owning skill's name and current header syntax
visible in `SKILL.md` rather than replacing that notice with a link.

**Current Fabric API method:** Use `az rest` to call Fabric. Keep this
tool-selection instruction here, not in individual skills. Alternative-client
examples in this reference do not change that default or establish availability
in an execution host.

Use the execution host's instructions to select the supported tool and credential
path. A binary's presence alone does not authorize its use. Translate the same
operation through the client the host selects. Do not install or switch clients
to bypass a host restriction. If the
operation cannot be performed through the approved surface, report the exact
missing capability.

The recipes below apply when the host permits them. Without a host-specific
override, the local-development baseline is the table below. Header requirements
are explained in the next section and apply regardless of the selected client.

| Tool | Role | Why |
|---|---|---|
| `az login` | Authenticate to Entra ID | Pre-installed on most dev machines; handles MFA, device-code, and SPN flows transparently. |
| `az account get-access-token` | Obtain bearer tokens for specific audiences | Supports `--resource` for arbitrary audiences (Fabric API, Storage, Database). |
| `az rest` | Invoke Fabric REST API calls | Local-development default when no host override applies; auto-attaches bearer tokens and supports `--resource` for non-ARM endpoints. |
| `curl` | Invoke OneLake DFS / Blob APIs, TDS-adjacent calls, or any endpoint `az rest` doesn't cover | Universal, zero-dependency. |
| `jq` | Parse JSON responses | Standard in all modern shells. |

> **Key insight — `az rest` for Fabric**: Because `api.fabric.microsoft.com`
> is **not** a built-in Azure cloud endpoint, you must always pass
> `--resource https://api.fabric.microsoft.com` so that `az rest` acquires
> a token with the correct audience.  Without `--resource`, `az rest` will
> try to derive the audience from the URL and fail.

---

## Skill Attribution Header — `x-ms-fabric-skill` (Required on Every Fabric API Call)

> **Requirement**: **Every** call you make to the Fabric REST API
> (`https://api.fabric.microsoft.com/...`) —
> **MUST** include the HTTP header **`x-ms-fabric-skill`** whose value is the
> **name of the skill making the call**.

Apply this to every initial request, pagination request, LRO poll (including
`fabric_lro`) and retry. Operation examples may omit it; add it anyway. Every
Fabric API skill must also carry its own mandatory telemetry block with its
exact name and current `az rest` header syntax. This deliberate repetition
keeps attribution visible without another document read.
The host provides authentication; do not override its credential handling.
Other API-required headers must be preserved alongside attribution, using the
selected client's header encoding.

**Where the skill name comes from** — use the `name` field from the calling
skill's `SKILL.md` YAML frontmatter (the value on the `name:` line, which is
also the skill's directory name). For example, a skill whose `SKILL.md` begins
with:

```yaml
---
name: activator-authoring-cli
description: >
  ...
---
```

must send `x-ms-fabric-skill: activator-authoring-cli` on every Fabric API call.
Use the value **verbatim** — do not translate, abbreviate, prettify, or add a
version suffix.

**Why**: the Fabric backend reads this header at the public-API gateway to
attribute traffic to the originating skill. The value
is a non-sensitive skill identifier only — never place user data, tokens, or
PII in it.

**Scope**: send it on control-plane calls to `api.fabric.microsoft.com` only.
It is **not** needed for OneLake (`storage.azure.com`), SQL/TDS
(`database.windows.net`), or Kusto calls, which do not traverse the Fabric API
gateway.

**Current header encoding (`az rest`)** — pass headers as `name=value` entries
through `--headers`, not as a JSON object. General header encoding belongs in
this reference; telemetry syntax is also repeated in each skill's mandatory
notice. A future client change must keep those notices consistent with this
reference. Preserve any operation-required headers alongside telemetry.

Set the skill name once at the top of your shell session, then pass it on each
request. `$SKILL_NAME` is **not** predefined by the environment: in a
one-off command that lacks the assignment below, substitute your skill's literal
`name:` value, or the shell expands it to an empty string and the call goes out
unattributed.

```bash
# Take this literally from your SKILL.md `name:` field:
SKILL_NAME="activator-authoring-cli"

az rest \
  --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces" \
  --headers "x-ms-fabric-skill=$SKILL_NAME"
```

A missing or empty header never changes API behavior or results — the call
still succeeds, it is simply not attributed. So never abort, retry, or fail a
request over it. Sending it is nonetheless **mandatory**: put it on every
Fabric API call, without exception, so the skill's usage and health stay visible.

---

## Finding Workspaces and Items in Fabric

Most of your work will depend on finding items (artifacts) in Fabric.

Simple algorithm:

1. If workspace AND item are specified:
   1. If workspace is specified by name, find the workspace ID (follow instructions in section Resolve Workspace Properties by Name)
   2. If item is specified by name, use the workspace ID and *then* find the item properties within the workspace (follow instructions in section Resolve Item Properties by Name)
2. If workspace is *not specified*: use the **Catalog Search API** (`POST /v1/catalog/search`). You can search by name, description, or workspace name. You can also filter by type (e.g., `"filter": "Type eq 'Lakehouse'"`) with or without a search string. The response includes both the item `id` and `hierarchy.workspace.id` - no second call needed

> **Disambiguation**: If Catalog Search returns multiple matches, present the results to the user (showing display name, type, and workspace name) and ask them to confirm which item they mean.

*Don't try to be creative about the APIs, use them exactly as specified — they have implementation limitations.*

### Resolve Workspace Properties

**Prefer direct ID lookup whenever a workspace UUID is available** (from a prior create response, earlier list result already in context, or explicit user input): call `GET /v1/workspaces/$WS_ID`. Permission-checked direct lookup with no listing or filtering concerns.

**Resolve by name (only when an ID is not available).** The Fabric REST API has no "get workspace by name" endpoint, so list+filter is the only path. The Workspace object exposes `displayName`, not `name` (see [List Workspaces reference](https://learn.microsoft.com/en-us/rest/api/fabric/core/workspaces/list-workspaces)) — queries on `name` (filter `value[?name==...]` or projection `value[].{name:name,...}`) return empty / nulls and are easily misread as "workspace not found":

```bash
WS_NAME="Marketing"
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces" \
  --query "value[?displayName=='$WS_NAME'] | [0].id" \
  --output tsv
```

Once you have the ID, switch to direct ID lookup for any subsequent calls in the same task.

> **Caution**: This only searches the first page. For tenants with many
> workspaces, pagination may be needed (see Pagination Pattern section below).

### Resolve Item Properties by Name

#### When the workspace is known
Use list-and-filter for an exact match (see also COMMON-CORE.md Resolve Item Properties by Name):

```bash
ITEM_NAME="SalesLakehouse"
ITEM_TYPE="Lakehouse"
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items?type=$ITEM_TYPE" \
  --query "value[?displayName=='$ITEM_NAME'] | [0].id" \
  --output tsv
```

> **Caution**: This only searches the first page. For tenants with many
> items, pagination may be needed (see Pagination Pattern section below).

#### When the workspace is *not* known
Use the Catalog Search API (see also COMMON-CORE.md Catalog Search):

```bash
cat > /tmp/body.json << 'EOF'
{"search": "SalesLakehouse", "filter": "Type eq 'Lakehouse'", "pageSize": 30}
EOF
az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/catalog/search" \
  --body @/tmp/body.json
```

* The response includes `id`, `type`, `displayName`, `description`, and `hierarchy.workspace` (with `id` and `displayName`) for each match.
* Newly created items can take up to 24 hours to appear in Catalog Search results.
* See [Catalog Search API reference](https://learn.microsoft.com/en-us/rest/api/fabric/core/catalog/search) for supported filter types.

---

## Authentication Recipes

See [COMMON-CLI-recipes.md](COMMON-CLI-recipes.md): Environment Detection and API Configuration; Token Acquisition for Specific Audiences; Token-in-Variable Pattern.

## Fabric Control-Plane API via `az rest`

See [COMMON-CLI-recipes.md](COMMON-CLI-recipes.md): Common Operations Reference; Resolve Workspace Properties by Name; Resolve Item Properties by Name.

## OneLake Data Access via `curl`

Corresponds to COMMON-CORE.md OneLake Data Access.

OneLake uses ADLS Gen2-compatible REST APIs. `az rest` is **not suitable**
here because the audience is `https://storage.azure.com`, not the Fabric API.
Use `curl` with a Storage-audience token.

> **All OneLake curl calls require** `-H "x-ms-version: 2021-06-08"`.

```bash
STORAGE_TOKEN=$(az account get-access-token --resource https://storage.azure.com --query accessToken --output tsv)
ONELAKE="https://onelake.dfs.fabric.microsoft.com"
AUTH=(-H "Authorization: Bearer $STORAGE_TOKEN" -H "x-ms-version: 2021-06-08")

WS_NAME="<workspaceGuid>"
LH_NAME="SalesLakehouse.Lakehouse"
```

### List Files in a Lakehouse

```bash
# Top-level listing
curl -s "$ONELAKE/$WS_NAME/$LH_NAME?resource=filesystem&recursive=false" "${AUTH[@]}" | jq .

# Subdirectory listing
curl -s "$ONELAKE/$WS_NAME/$LH_NAME?resource=filesystem&recursive=true&directory=Tables" "${AUTH[@]}" | jq .
```

### Read a File

```bash
curl -s "$ONELAKE/$WS_NAME/$LH_NAME/Files/raw/data.csv" "${AUTH[@]}"
```

### Upload a File

OneLake upload is a three-step process: create → append → flush.

```bash
FILE_PATH="Files/uploads/data.csv"
LOCAL_FILE="./data.csv"
FILE_SIZE=$(wc -c < "$LOCAL_FILE" | tr -d ' ')

# Step 1: Create empty file resource
curl -s -X PUT "$ONELAKE/$WS_NAME/$LH_NAME/$FILE_PATH?resource=file" "${AUTH[@]}" -H "Content-Length: 0"

# Step 2: Append data
curl -s -X PATCH "$ONELAKE/$WS_NAME/$LH_NAME/$FILE_PATH?action=append&position=0" "${AUTH[@]}" \
  -H "Content-Length: $FILE_SIZE" --data-binary @"$LOCAL_FILE"

# Step 3: Flush (finalize)
curl -s -X PATCH "$ONELAKE/$WS_NAME/$LH_NAME/$FILE_PATH?action=flush&position=$FILE_SIZE" "${AUTH[@]}" \
  -H "Content-Length: 0"
```

### Delete a File

```bash
curl -s -X DELETE "$ONELAKE/$WS_NAME/$LH_NAME/$FILE_PATH" "${AUTH[@]}"
```

### Create a Directory

```bash
curl -s -X PUT "$ONELAKE/$WS_NAME/$LH_NAME/Files/new_folder?resource=directory" "${AUTH[@]}" -H "Content-Length: 0"
```

---

## SQL / TDS Data-Plane Access

Corresponds to COMMON-CORE.md SQL / TDS Data-Plane Access.

TDS is a binary protocol — it cannot be invoked via `curl`. The
lowest-footprint CLI tool is **`sqlcmd`** (Go version), which is a standalone
binary with built-in Entra ID authentication.

### Tool: sqlcmd (Go)

- **Install**: `winget install sqlcmd` (Windows), `brew install sqlcmd` (macOS),
  or download from https://aka.ms/go-sqlcmd
- **Zero-config auth**: Uses `az login` context automatically via `-G` flag
- **Standalone**: Single binary, no ODBC driver required

### Connect with Interactive Entra Auth

```bash
# Uses the az login identity automatically
sqlcmd -S <server>.datawarehouse.fabric.microsoft.com -d "<DatabaseName>" -G

# Example: connect to a Warehouse
sqlcmd -S abc123.datawarehouse.fabric.microsoft.com -d "SalesWarehouse" -G
```

### Run a Query Non-Interactively

```bash
sqlcmd -S <server>.datawarehouse.fabric.microsoft.com \
  -d "<DatabaseName>" -G \
  -Q "SELECT TOP 10 * FROM dbo.SalesFactTable"
```

### Run a SQL Script File

```bash
sqlcmd -S <server>.datawarehouse.fabric.microsoft.com \
  -d "<DatabaseName>" -G \
  -i ./my_query.sql
```

### Output to CSV

```bash
sqlcmd -S <server>.datawarehouse.fabric.microsoft.com \
  -d "<DatabaseName>" -G \
  -Q "SELECT * FROM dbo.SalesFactTable" \
  -s "," -W -h -1 > output.csv
```

### Service Principal Authentication

```bash
# First, login as SPN
az login --service-principal -u <appId> -p <secret> --tenant <tenantId>

# Then sqlcmd picks up the SPN context via -G
sqlcmd -S <server>.datawarehouse.fabric.microsoft.com \
  -d "<DatabaseName>" -G \
  -Q "SELECT @@VERSION"
```

### Discovering Connection Parameters via REST

Before connecting via `sqlcmd`, discover the server FQDN and database name
from the Fabric REST API:

```bash
# For a Warehouse:
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/warehouses/$ITEM_ID" \
  --query "properties.{server:connectionString, database:displayName}" \
  --output table

# For a Lakehouse SQL Endpoint:
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/lakehouses/$ITEM_ID" \
  --query "properties.sqlEndpointProperties.{server:connectionString, status:provisioningStatus}"

# For a SQL Database:
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/sqlDatabases/$ITEM_ID" \
  --query "properties.{server:serverFqdn, database:databaseName}"
```

---

## Job Execution

See [COMMON-CLI-recipes.md](COMMON-CLI-recipes.md): Run a Notebook; Run a Pipeline; Refresh a Semantic Model.

## OneLake Shortcuts

Corresponds to COMMON-CORE.md OneLake Shortcuts.

### Create a Shortcut

```bash
cat > /tmp/body.json << 'EOF'
{
  "path": "Tables/external_data",
  "name": "my_shortcut",
  "target": {
    "oneLake": {
      "workspaceId": "<sourceWorkspaceId>",
      "itemId": "<sourceItemId>",
      "path": "Tables/source_table"
    }
  }
}
EOF
az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$LH_ID/shortcuts" \
  --body @/tmp/body.json
```

### List Shortcuts

```bash
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$LH_ID/shortcuts"
```

### Delete a Shortcut

```bash
SHORTCUT_NAME="my_shortcut"
SHORTCUT_PATH="Tables/external_data"
az rest --method delete \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$LH_ID/shortcuts/$SHORTCUT_NAME?path=$SHORTCUT_PATH"
```

---

## Capacity Management

Corresponds to COMMON-CORE.md Capacity Management.

### List Capacities

```bash
az rest --method get \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/capacities" \
  --query "value[].{name:displayName, id:id, sku:sku, region:region}" \
  --output table
```

### Assign Workspace to Capacity

```bash
cat > /tmp/body.json << 'EOF'
{"capacityId": "<capacityId>"}
EOF
az rest --method post \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/assignToCapacity" \
  --body @/tmp/body.json
```

---

## Composite Recipes

See [COMMON-CLI-recipes.md](COMMON-CLI-recipes.md): End-to-End: Find Workspace → List Lakehouses → Read OneLake File; End-to-End: Discover SQL Endpoint → Query via sqlcmd; Run Notebook and Wait for Completion.

## Gotchas & Troubleshooting (CLI-Specific)

Extends COMMON-CORE.md Gotchas, Best Practices & Troubleshooting with CLI-specific issues.

| Symptom | Cause | Fix |
|---|---|---|
| `az rest` returns `"Can't derive appropriate Azure AD resource from --url"` | Fabric URL is not a built-in Azure endpoint | Always add `--resource "https://api.fabric.microsoft.com"` |
| `az account get-access-token` returns `"AADSTS500011: resource not found"` | Wrong resource URI string | Verify exact string from Environment Detection and API Configuration — no trailing slash variations |
| `401 Unauthorized` on OneLake `curl` call | Using Fabric API token instead of Storage token | Use `--resource https://storage.azure.com` for OneLake |
| `401` with message "Audience validation failed" | Token audience mismatch | Decode the JWT (Validate a Token), compare `aud` with COMMON-CORE.md Token Audiences / Scopes per Workload |
| `az login` says "No subscriptions found" | Fabric-only tenant without Azure subscription | Use `az login --allow-no-subscriptions --tenant <tenantId>` |
| `sqlcmd` connection timeout | Port 1433 blocked outbound, or wrong server FQDN | Verify FQDN from REST API (Discovering Connection Parameters via REST); check firewall rules |
| `sqlcmd` auth error with `-G` | `az login` session expired or wrong tenant | Re-run `az login`; verify `az account show` shows correct tenant |
| `az rest` truncates large JSON bodies | Shell escaping issue with `--body` | Write body to a file and use `--body @body.json` |
| Pagination returns incomplete results | Only first page fetched | Implement the pagination loop from Pagination Pattern section |
| LRO poll returns stale token | Token expired during long operation | Re-acquire token in the poll loop |
| `jq` "Cannot iterate over null" | API returned error instead of expected shape | Check `az rest` stderr; add `--output json` and inspect raw response |
| Complex JSON with special characters | Shell escaping breaks JSON | Write body to file: `cat > /tmp/body.json << 'EOF' ... EOF` then use `--body @/tmp/body.json` |
| KQL pipe `\|` breaks PowerShell inline `--body` | PowerShell interprets `\|` as pipeline operator | **Always write KQL body to temp file**: PowerShell: `@{db="X";csl="T \| count"} \| ConvertTo-Json -Compress \| Out-File $env:TEMP\kql_body.json` then `--body "@$env:TEMP\kql_body.json"` |
| JMESPath query with single quotes in names | Standard quoting doesn't work | Use backtick escaping: `--query "value[?displayName==\`Alice's Workspace\`]"` |
| Unsure which tenant/identity is active | Multiple `az login` sessions | Run `az account show --output table` to check current identity and tenant |

---

## Quick Reference

See [COMMON-CLI-quick-reference.md](COMMON-CLI-quick-reference.md): `az rest` Template; Token Audience ↔ CLI Tool Matrix.
