<!-- Mode reference for the `eventhouse-cli` skill. Loaded on demand from `skills/eventhouse-cli/SKILL.md` when the request matches the `table-shortcuts` mode. -->

> **PRE-MUTATION REQUIREMENTS GATE (mandatory)**
> Create a table shortcut only when the request names the target KQL database and
> the source: the item (Lakehouse, Warehouse or KQL database) and the table or
> folder in it. A request that names all of them is the approval. If you had to
> choose the table or the shortcut name yourself, show the plan and wait for a yes.
> Query acceleration needs no question: it defaults to on for a Delta table; state
> it, and that it adds storage and compute cost, in the plan or the result. Delete
> only a shortcut the user named exactly. If the request is generic ("create a
> shortcut in my eventhouse"), ask which source table and which KQL database, and
> stop before any create.

# eventhouse-cli table-shortcuts mode — OneLake table shortcuts in a KQL database

## Contents

- [What a table shortcut is](#what-a-table-shortcut-is)
- [Resolve the target KQL database](#resolve-the-target-kql-database)
- [Resolve the source table](#resolve-the-source-table)
- [Choose and check the name](#choose-and-check-the-name)
- [Create the shortcut](#create-the-shortcut)
- [Verify](#verify)
- [Query acceleration](#query-acceleration)
- [List, get and delete](#list-get-and-delete)
- [Errors and recovery](#errors-and-recovery)
- [Must / Prefer / Avoid](#must--prefer--avoid)
- [Examples](#examples)

> Shared Fabric guidance (auth, pagination, LRO, gotchas) and the other references
> for this skill are indexed in `SKILL.md`. Read them from there, not from here.

---

## What a table shortcut is

A **table shortcut** is a shortcut in a KQL database that points to table data stored in
OneLake. The source can be a Lakehouse, Warehouse, or another KQL database, which are the
source item types supported by the API. In Kusto, the shortcut is exposed as an external
table, allowing the data to be queried without copying it into the KQL database.

One call to the KQL database **Table Shortcuts** REST API
(`/v1/workspaces/{ws}/kqlDatabases/{db}/shortcuts`) does all of the following:

1. Reserves the shortcut name in the KQL database.
2. Creates a OneLake shortcut inside the KQL database.
3. Creates an external table over the shortcut:
   - a Delta external table for a Delta table;
   - a file-based external table for a folder containing Parquet, CSV, or JSON files.
4. Optionally enables **query acceleration** for a Delta table.

If a step fails, the service rolls the whole create back and the operation ends `Failed`
with an error code. Facts to rely on:

- Query it with `external_table('<name>')`. Names are case-sensitive in the API and in KQL.
- It is read-only: no ingestion, schema change or rename. To change its name or source,
  delete it and create it again.
- One shortcut points at one table or folder. A source with `*` in a column name can't be
  used until that column is renamed.
- Its columns come from the source and sync automatically while acceleration is on. If a
  source schema change doesn't show up, offer to recreate the shortcut.

Not this mode:

- The generic OneLake shortcuts API (`/items/{id}/shortcuts`, in `COMMON-CLI.md`) only
  creates a OneLake link in a KQL database, which KQL cannot query.
- A hand-written `.create external table ... abfss://...` creates no shortcut, and this API
  does not list it.
- External storage (ADLS Gen2, Amazon S3, Google Cloud Storage, Azure Blob) needs a Fabric
  connection, which this mode does not cover. Say so and stop.
- Mirrored Azure Monitor (Log Analytics) catalogs belong to the
  `azmon-mirroredcatalogs-operations-cli` skill.

---

## Resolve the target KQL database

Resolve the workspace id first (see Finding Workspaces and Items in `SKILL.md`). Then:

```bash
FABRIC="https://api.fabric.microsoft.com/v1"
WS_ID="<workspace-id>"
az rest --method get --resource "https://api.fabric.microsoft.com" \
  --url "$FABRIC/workspaces/$WS_ID/kqlDatabases" \
  --headers "x-ms-fabric-skill=eventhouse-cli" \
  | jq '.value[] | {name: .displayName, id: .id, queryUri: .properties.queryServiceUri}'

KQLDB_ID="<id>"           # item id: the path segment of every Table Shortcuts call
CLUSTER_URI="<queryUri>"  # for KQL: /v1/rest/query and /v1/rest/mgmt
DB="<name>"               # the "db" value in KQL request bodies
```

The Table Shortcuts API takes the KQL database **item id**, never its name; it is also
`DatabaseName` in `.show databases entities`.

KQL in this mode goes to the KQL endpoint with a Kusto-audience token, never a Fabric one:
`/v1/rest/mgmt` for commands that start with `.`, `/v1/rest/query` for queries.

```bash
read -r -d '' CSL <<'KQL' || true
<KQL command or query>
KQL
jq -n --arg db "$DB" --arg csl "$CSL" '{db: $db, csl: $csl}' > /tmp/kql_body.json
az rest --method post --url "$CLUSTER_URI/v1/rest/mgmt" --resource "https://kusto.kusto.windows.net" \
  --headers "Content-Type=application/json" --body @/tmp/kql_body.json | jq '.Tables[0].Rows'
```

In PowerShell, put the KQL in a single-quoted here-string (`@'` … `'@`) so policy JSON needs
no escaping, write `@{ db = $Db; csl = $Csl } | ConvertTo-Json -Compress` to a file, and
pass `--body "@<file>"` to the same `az rest` call.

---

## Resolve the source table

1. **Find the source item id.** List the items of its type in its workspace and filter by
   name: `/lakehouses`, `/warehouses` or `/kqlDatabases`. Other item types aren't accepted
   as a source. The source may be in another workspace; you need read access to it. A
   Lakehouse with schemas returns `properties.defaultSchema` (for example `dbo`).
2. **List its tables with OneLake DFS** (global host, GUID paths), not the Lakehouse
   list-tables API, which fails on schema-enabled lakehouses.

```bash
STORAGE_TOKEN=$(az account get-access-token --resource https://storage.azure.com --query accessToken -o tsv)
ONELAKE="https://onelake.dfs.fabric.microsoft.com"
OL=(-H "Authorization: Bearer $STORAGE_TOKEN" -H "x-ms-version: 2021-06-08")
SRC_WS_ID="<source-workspace-id>"; SRC_ITEM_ID="<source-item-id>"

# Folders under Tables/ (prints e.g. Tables/dbo or Tables/sales)
curl -sS "$ONELAKE/$SRC_WS_ID?resource=filesystem&recursive=false&directory=$SRC_ITEM_ID/Tables" "${OL[@]}" \
  | jq -r '.paths[] | select(.isDirectory == "true") | .name | sub("^[^/]+/"; "")'

# Delta table? 200 = yes. 404 = no; on a schema-enabled item it is a schema folder
# (e.g. Tables/dbo): list one level deeper.
curl -sS -o /dev/null -w '%{http_code}\n' "${OL[@]}" \
  "$ONELAKE/$SRC_WS_ID?resource=filesystem&recursive=false&maxResults=1&directory=$SRC_ITEM_ID/Tables/dbo/sales/_delta_log"
```

In PowerShell, write `${SrcWsId}?resource=...`; in `"$SrcWsId?..."` the `?` joins the variable name.

```powershell
$ol = @{ Authorization = "Bearer $(az account get-access-token --resource https://storage.azure.com --query accessToken -o tsv)"; 'x-ms-version' = '2021-06-08' }
(Invoke-RestMethod -Headers $ol -Uri "https://onelake.dfs.fabric.microsoft.com/${SrcWsId}?resource=filesystem&recursive=false&directory=$SrcItemId/Tables").paths |
  Where-Object isDirectory -eq 'true' | ForEach-Object { $_.name -replace '^[^/]+/', '' }
```

- The `path` for the create call is relative to the item, with no leading `/`:
  `Tables/<table>`, or `Tables/<schema>/<table>` when the listing shows a schema folder
  (for example `Tables/dbo/music`; `Tables/music` there fails with "Target path doesn't
  exist"). It is case-sensitive. A folder of files is `Files/<folder>`. The API drops a
  leading `/` anyway, so compare paths without it.
- From a portal URL, take only the workspace and item ids, and URL-decode `selectedPath`
  to find the table (`dbo%2Fmusic` is `Tables/dbo/music`). Never send the URL as the path.
- An `x-ms-continuation` response header means more results: repeat with
  `&continuation=<value>`. A `403` means you can't read the item, so a create would fail.
- If the user named only the item, list its tables and ask which one. Never add tables
  the user did not ask for, and never guess a path: if the listing doesn't show the table,
  ask.

---

## Choose and check the name

- Use only letters, digits and `_` (for example `sales_orders`). Keep the user's name when
  it fits. With no name given, derive one from the source table and show it in the plan.
  The API rejects `? : / \ " ] [ + # %` and a `'` would break this mode's `'<name>'` KQL
  literals, so if the user's name has any other character, propose a cleaned name and ask.
- Tables, external tables, functions and materialized views share one namespace. Check the
  name with this management command:

```kql
.show databases entities
| where DatabaseName == '<KQLDB_ID>' and EntityName == '<name>'
| project EntityType, EntityName
```

- **No row:** the name is free.
- **`ExternalTable`:** `GET .../kqlDatabases/$KQLDB_ID/shortcuts/<name>`. If its
  `target.oneLake` (`workspaceId`, `itemId`, `path` without a leading `/`) equals the
  requested source, it already exists: reuse it. If the user asked for acceleration on or
  off and the shortcut's setting differs, change it (see Query acceleration). Go to Verify.
- **Anything else** (a table, function, materialized view, or a shortcut to another
  source): do not delete or overwrite it. Propose a free name and ask.

---

## Create the shortcut

The create either finishes at once (`201 Created`, the shortcut in the body) or, more
often, answers `202 Accepted` with `x-ms-operation-id` and `Retry-After` headers and runs
for seconds to minutes. Send it with `curl` or `Invoke-WebRequest`, never `az rest` (see
Avoid). Poll `https://api.fabric.microsoft.com/v1/operations/<x-ms-operation-id>`, not the
`Location` header, which can point to an internal host. Before each poll, wait the last
response's `Retry-After` (5 s if absent). Poll again after a 429 or 5xx. A 200 is not
success: read `status`; poll while it is `NotStarted` or `Running`, for at most 10 minutes.

```bash
SC_NAME="sales_orders"; SRC_PATH="Tables/dbo/orders"; ACCEL=true   # false for a folder of non-Delta files
FABRIC_TOKEN=$(az account get-access-token --resource https://api.fabric.microsoft.com --query accessToken -o tsv)
FH=(-H "Authorization: Bearer $FABRIC_TOKEN" -H "x-ms-fabric-skill: eventhouse-cli")
jq -n --arg n "$SC_NAME" --argjson a "$ACCEL" --arg ws "$SRC_WS_ID" --arg item "$SRC_ITEM_ID" --arg p "$SRC_PATH" \
  '{name: $n, enableQueryAcceleration: $a, target: {oneLake: {workspaceId: $ws, itemId: $item, path: $p}}}' \
  > /tmp/sc_body.json
CODE=$(curl -sS -X POST "$FABRIC/workspaces/$WS_ID/kqlDatabases/$KQLDB_ID/shortcuts" "${FH[@]}" \
  -H "Content-Type: application/json" --data @/tmp/sc_body.json \
  -D /tmp/sc_headers.txt -o /tmp/sc_resp.json -w '%{http_code}')
echo "HTTP $CODE"; cat /tmp/sc_resp.json      # 201 = created now; 4xx = rejected, see errorCode
if [ "$CODE" = "202" ]; then
  OP_ID=$(grep -i '^x-ms-operation-id:' /tmp/sc_headers.txt | tr -d '\r' | awk '{print $2}')
  END=$((SECONDS + 600))   # stop polling after 10 minutes
  while [ "$SECONDS" -lt "$END" ]; do
    WAIT=$(grep -i '^retry-after:' /tmp/sc_headers.txt | tr -d '\r' | awk '{print $2}')
    sleep "${WAIT:-5}"
    CODE=$(curl -sS "$FABRIC/operations/$OP_ID" "${FH[@]}" -D /tmp/sc_headers.txt -o /tmp/sc_resp.json -w '%{http_code}')
    case "$CODE" in 429|5??|000) continue ;; esac   # transient: poll again
    case "$(jq -r '.status' /tmp/sc_resp.json)" in NotStarted|Running) ;; *) break ;; esac
  done
  echo "operation $OP_ID, HTTP $CODE"; cat /tmp/sc_resp.json
fi
```

PowerShell 7 equivalent (Windows):

```powershell
$ScName = 'sales_orders'; $SrcPath = 'Tables/dbo/orders'   # with $WsId, $KqlDbId, $SrcWsId, $SrcItemId from discovery
$h = @{ Authorization = "Bearer $(az account get-access-token --resource https://api.fabric.microsoft.com --query accessToken -o tsv)"
        'x-ms-fabric-skill' = 'eventhouse-cli' }
$body = @{ name = $ScName
           enableQueryAcceleration = $true   # $false for a folder of non-Delta files
           target = @{ oneLake = @{ workspaceId = $SrcWsId; itemId = $SrcItemId; path = $SrcPath } } } | ConvertTo-Json -Depth 5
$r = Invoke-WebRequest -Method Post -Uri "https://api.fabric.microsoft.com/v1/workspaces/$WsId/kqlDatabases/$KqlDbId/shortcuts" `
       -Headers $h -ContentType 'application/json' -Body $body -SkipHttpErrorCheck
"HTTP $($r.StatusCode)"; $r.Content
if ($r.StatusCode -eq 202) {
  $opId = [string]$r.Headers['x-ms-operation-id']
  $end = (Get-Date).AddMinutes(10)
  do {
    Start-Sleep -Seconds $(if ($r.Headers['Retry-After']) { [int][string]$r.Headers['Retry-After'] } else { 5 })
    $r = Invoke-WebRequest -Uri "https://api.fabric.microsoft.com/v1/operations/$opId" -Headers $h -SkipHttpErrorCheck
    $op = if ($r.StatusCode -eq 200) { $r.Content | ConvertFrom-Json }
  } while (($r.StatusCode -eq 429 -or $r.StatusCode -ge 500 -or $op.status -in 'NotStarted', 'Running') -and (Get-Date) -lt $end)
  "operation $opId, HTTP $($r.StatusCode)"; $r.Content
}
```

- **`201`, or `Succeeded`:** created; `.../operations/<id>/result` also returns it. Go to
  Verify.
- **`Failed`:** never report success. Show `errorCode`, `message`, `requestId`,
  `isRetriable` and the operation id; nothing was left behind. If `isRetriable` is `true`,
  wait and resend it. If it is `false`, never resend it unchanged: fix what the error
  points to (see Errors and recovery) or ask the user.
- **Any other status, or still running after 10 minutes:** not success. Show the status
  and operation id, then see Recovery.

---

## Verify

Showing the request body is not creating the shortcut. After `201` or `Succeeded`:

1. `GET .../kqlDatabases/$KQLDB_ID/shortcuts/<name>`: `target.oneLake` matches the source,
   and `enableQueryAcceleration` is what you asked for.
2. Query it through `/v1/rest/query`: `external_table('<name>') | take 1`. Use `| count`
   only when the user asks for a count: it reads every file.
   A result row that holds `Exceptions` instead of values is a query error, not data: report it.
3. If acceleration is on, `.show external table ['<name>'] operations query_acceleration statistics`
   returns `IsEnabled` and `AccelerationCompletePercentage`; caching continues in the background.

Report the name, source, acceleration setting (if on, that it adds storage and compute
cost), and how to query it.

---

## Query acceleration

- It caches the source in the Eventhouse so queries run faster, at extra storage and
  compute cost. Delta tables only, up to 900 columns.
- Default: on for a Delta table (say so in the plan); off for a folder of files, or when
  the user asks for it off. When the create turns it on, it caches the database's hot-cache
  period (`.show database policy caching`).
- Turn it on or off later with this management command (database admin):

```kql
.alter external table ['<name>'] policy query_acceleration '{"IsEnabled":true,"Hot":"7.00:00:00"}'
```

`Hot` is required: the number of days of data to keep cached, at least `1.00:00:00`. To
turn it off, send the same command with `"IsEnabled":false`; never delete and recreate the
shortcut for this. The shortcut's `enableQueryAcceleration` follows the policy.

Send the disable directly. Learn's step to first set `AutoUpdateSchema` to `false` returns
403 on a shortcut, where the service manages that setting.

---

## List, get and delete

```bash
# List (if the response has continuationUri, GET it for the next page)
az rest --method get --resource "https://api.fabric.microsoft.com" \
  --url "$FABRIC/workspaces/$WS_ID/kqlDatabases/$KQLDB_ID/shortcuts" \
  --headers "x-ms-fabric-skill=eventhouse-cli" \
  | jq '.value[] | {name, enableQueryAcceleration, source: .target.oneLake}'

# Get one (exact, case-sensitive name)
az rest --method get --resource "https://api.fabric.microsoft.com" \
  --url "$FABRIC/workspaces/$WS_ID/kqlDatabases/$KQLDB_ID/shortcuts/$SC_NAME" \
  --headers "x-ms-fabric-skill=eventhouse-cli"

# Delete: synchronous; removes the shortcut and its external table, never the source data
az rest --method delete --resource "https://api.fabric.microsoft.com" \
  --url "$FABRIC/workspaces/$WS_ID/kqlDatabases/$KQLDB_ID/shortcuts/$SC_NAME" \
  --headers "x-ms-fabric-skill=eventhouse-cli"
```

- List and get return only shortcuts, not hand-written external tables.
- Delete only a shortcut the user named. Then confirm with a `GET`: 404
  `TableShortcutNotFound` means it is gone.

---

## Errors and recovery

| Error code | Cause | Do |
|---|---|---|
| `FailureToReserveTableShortcutName` | The name is taken | Check it (see above): same source, reuse it; else propose a name |
| `FailureToCreateOnelakeShortcut` | "Target path doesn't exist", "User is not authorized ...", or a bad name | Path: list the source again and use the listed path (often a missing schema: `Tables/dbo/music`, not `Tables/music`). Access: ask. Name: pick another |
| `ShortcutDestinationFolderEmpty` | The folder has no files | Ask for another path |
| `QueryAccelerationNotSupportedForNonDeltaTables`, `QueryAccelerationNotSupportedForWideSchema` | Not Delta, or over 900 columns | Tell the user; retry with `enableQueryAcceleration: false` |
| `FailureToCreateExternalTable`, `FailureToDetermineShortcutSchema`, `FailureToDetermineExternalTableKindAndFormat`, `FailureToEnableQueryAcceleration` | That step failed; rolled back | Report it; if `isRetriable` is `true`, retry once; else ask |
| `InvalidShortcutName` | The name was rejected | Propose another name |
| `Unauthorized`, `UserHasNoPermission` | No read and write permission on the KQL database | Stop and ask for access |
| `TableShortcutNotFound` (404) | No shortcut with that exact name | Expected for a free name |
| HTTP 429, or `isRetriable: true` | Throttled or transient | Wait `Retry-After`; retry the same call |

**Recovery when the result is unclear** (polling stopped, or the session dropped): `GET` the
shortcut by name. Found, with the same source: it was created; verify and report it. Not
found: a running create holds the name but isn't visible yet, so poll its operation if you
have the id, or wait a minute and `GET` again, before creating again. Make at most 3 create
attempts per source, then stop and report what failed.

---

## Must / Prefer / Avoid

### Must

- Use the Table Shortcuts API for OneLake tables.
- Take ids from listings and paths from OneLake discovery, never from guesses.
- After a `202`, poll until `status` is no longer `NotStarted` or `Running`. Report
  success only after `201` or `Succeeded`, and only once Verify passes.
- Send `x-ms-fabric-skill: eventhouse-cli` on every Fabric call, including each poll.

### Prefer

- One shell command per phase (discover, create and poll, verify), so the user approves
  fewer commands.

### Avoid

- `az rest` for the create call: it prints nothing for a `202` and hides
  `x-ms-operation-id`, so the operation can't be polled and a failure looks like success.
- The `/items/{id}/shortcuts` API on a KQL database.
- Deleting or overwriting an existing entity to free a name, or deleting and recreating a
  shortcut to change its acceleration.
- Adding tables the user did not ask for, or guessing a path. On a schema-enabled source
  keep the schema (`Tables/dbo/music`, not `Tables/music`); if it isn't listed, ask.
- `shortcuts/bulkCreate` and other routes that are not in the public API.

---

## Examples

| Request | Steps |
|---|---|
| "Create a shortcut named `trips` in KQL database Telemetry to the `nyctlc` table in lakehouse Sales" | Resolve both items; DFS finds `Tables/dbo/nyctlc` (`_delta_log` 200); name check finds no row; create with acceleration on and poll; verify; report |
| "Make my Sales lakehouse queryable in the Telemetry eventhouse" | List the lakehouse tables; ask which ones; show the plan (names, acceleration); wait for a yes |
| "Turn off query acceleration for `trips`" | `.alter external table ['trips'] policy query_acceleration '{"IsEnabled":false,"Hot":"1.00:00:00"}'`; `GET` shows `false` |
