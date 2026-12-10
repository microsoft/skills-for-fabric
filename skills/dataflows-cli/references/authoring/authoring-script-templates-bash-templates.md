# authoring-script-templates: Bash Templates

> **Read `references/authoring/authoring-script-templates.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Bash Templates](#bash-templates)
- [Bash — Create Dataflow with Inline Definition](#bash--create-dataflow-with-inline-definition)
- [Bash — Read-Modify-Write Dataflow Definition](#bash--read-modify-write-dataflow-definition)
- [PowerShell — Read-Modify-Write Dataflow Definition](#powershell--read-modify-write-dataflow-definition)
- [Bash — Author + Preview + Save Loop (executeQuery → updateDefinition)](#bash--author--preview--save-loop-executequery--updatedefinition)

## Bash Templates

### Bash — Create Dataflow with Inline Definition

```bash
#!/usr/bin/env bash
set -euo pipefail

WS_ID="${WS_ID:?Set WS_ID env var}"
API="https://api.fabric.microsoft.com/v1"
RESOURCE="https://api.fabric.microsoft.com"
DATAFLOW_NAME="${1:?Usage: $0 <dataflow_name>}"

command -v az >/dev/null 2>&1 || { echo "ERROR: az CLI not found."; exit 1; }
command -v jq >/dev/null 2>&1 || { echo "ERROR: jq not found."; exit 1; }
az account show >/dev/null 2>&1 || { echo "Run 'az login' first."; exit 1; }

# Define M code (Power Query section document)
MASHUP='section Section1;

shared SalesData = let
    Source = Lakehouse.Contents([]),
    Nav1 = Source{[workspaceId = "'"$WS_ID"'"]}[Data],
    Nav2 = Nav1{[lakehouseId = "your-lakehouse-id"]}[Data],
    Nav3 = Nav2{[Id = "sales", ItemKind = "Table"]}[Data]
in
    Nav3;'

# Define query metadata
QUERY_METADATA='{
  "formatVersion": "202502",
  "computeEngineSettings": {"allowFastCopy": true, "maxConcurrency": 1},
  "name": "'"$DATAFLOW_NAME"'",
  "queryGroups": [],
  "documentLocale": "en-US",
  "queriesMetadata": {
    "SalesData": {
      "queryId": "'$(uuidgen | tr '[:upper:]' '[:lower:]')'",
      "queryName": "SalesData",
      "isHidden": false
    }
  },
  "connections": [],
  "fastCombine": false,
  "allowNativeQueries": true,
  "parametric": false
}'

# Define .platform
PLATFORM='{
  "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
  "metadata": {"type": "Dataflow", "displayName": "'"$DATAFLOW_NAME"'"},
  "config": {"version": "2.0", "logicalId": "'$(uuidgen | tr '[:upper:]' '[:lower:]')'"}
}'

# Base64-encode all parts
QM_B64=$(echo -n "$QUERY_METADATA" | base64 -w0)
MASHUP_B64=$(echo -n "$MASHUP" | base64 -w0)
PLATFORM_B64=$(echo -n "$PLATFORM" | base64 -w0)

# Build request body
BODY=$(jq -n \
  --arg name "$DATAFLOW_NAME" \
  --arg qm "$QM_B64" --arg mash "$MASHUP_B64" --arg plat "$PLATFORM_B64" \
  '{displayName:$name,definition:{parts:[
    {path:"queryMetadata.json",payload:$qm,payloadType:"InlineBase64"},
    {path:"mashup.pq",payload:$mash,payloadType:"InlineBase64"},
    {path:".platform",payload:$plat,payloadType:"InlineBase64"}
  ]}}')

echo "Creating dataflow '$DATAFLOW_NAME' ..."
RESULT=$(az rest --method post \
  --resource "$RESOURCE" \
  --url "$API/workspaces/$WS_ID/dataflows" \
  --body "$BODY")

echo "$RESULT" | jq '{id, displayName}'
echo "✓ Dataflow created"
```

### Bash — Read-Modify-Write Dataflow Definition

```bash
#!/usr/bin/env bash
set -euo pipefail

WS_ID="${WS_ID:?Set WS_ID env var}"
DF_ID="${DF_ID:?Set DF_ID env var}"
API="https://api.fabric.microsoft.com/v1"
RESOURCE="https://api.fabric.microsoft.com"
WORK_DIR="${1:-./_df_work}"

command -v az >/dev/null 2>&1 || { echo "ERROR: az CLI not found."; exit 1; }
command -v jq >/dev/null 2>&1 || { echo "ERROR: jq not found."; exit 1; }
az account show >/dev/null 2>&1 || { echo "Run 'az login' first."; exit 1; }

mkdir -p "$WORK_DIR"

echo "[1/4] Getting current definition ..."
# getDefinition is an LRO — handle both 200 (sync) and 202 + Location (async).
# See § Fabric LRO Polling Pattern above for the full contract.
TOKEN=$(az account get-access-token --resource "$RESOURCE" --query accessToken -o tsv)
GET_DEF_HDR=$(mktemp); GET_DEF_BODY=$(mktemp)
HTTP_CODE=$(curl -sS -X POST \
  -H "Authorization: Bearer $TOKEN" -H "Content-Length: 0" \
  "$API/workspaces/$WS_ID/dataflows/$DF_ID/getDefinition" \
  -D "$GET_DEF_HDR" -o "$GET_DEF_BODY" -w "%{http_code}")
if [ "$HTTP_CODE" = "202" ]; then
  LOCATION=$(tr -d '\r' < "$GET_DEF_HDR" | grep -i "^location:" | awk '{print $2}')
  RETRY=$(tr -d '\r' < "$GET_DEF_HDR" | grep -i "^retry-after:" | awk '{print $2}'); RETRY=${RETRY:-5}
  while :; do
    sleep "$RETRY"
    OP=$(az rest --method get --resource "$RESOURCE" --url "$LOCATION")
    case "$(echo "$OP" | jq -r '.status // empty')" in
      Succeeded) RESULT=$(az rest --method get --resource "$RESOURCE" --url "${LOCATION%/}/result"); break ;;
      Failed|Cancelled) echo "ERROR: getDefinition $(echo "$OP" | jq -r '.status')" >&2; echo "$OP" >&2; exit 1 ;;
    esac
  done
else
  RESULT=$(cat "$GET_DEF_BODY")
fi
rm -f "$GET_DEF_HDR" "$GET_DEF_BODY"

echo "[2/4] Decoding definition parts ..."
echo "$RESULT" | jq -r '.definition.parts[] | select(.path=="queryMetadata.json") | .payload' | base64 -d > "$WORK_DIR/queryMetadata.json"
echo "$RESULT" | jq -r '.definition.parts[] | select(.path=="mashup.pq") | .payload' | base64 -d > "$WORK_DIR/mashup.pq"
echo "$RESULT" | jq -r '.definition.parts[] | select(.path==".platform") | .payload' | base64 -d > "$WORK_DIR/.platform"

echo "Files written to $WORK_DIR/"
echo "  - queryMetadata.json"
echo "  - mashup.pq"
echo "  - .platform"
echo ""
echo "Edit the files as needed, then re-run with --upload flag."
echo ""

if [[ "${2:-}" == "--upload" ]]; then
  echo "[3/4] Re-encoding definition parts ..."
  QM_B64=$(base64 -w0 < "$WORK_DIR/queryMetadata.json")
  MASHUP_B64=$(base64 -w0 < "$WORK_DIR/mashup.pq")
  PLATFORM_B64=$(base64 -w0 < "$WORK_DIR/.platform")

  jq -n \
    --arg qm "$QM_B64" --arg mash "$MASHUP_B64" --arg plat "$PLATFORM_B64" \
    '{definition:{parts:[
      {path:"queryMetadata.json",payload:$qm,payloadType:"InlineBase64"},
      {path:"mashup.pq",payload:$mash,payloadType:"InlineBase64"},
      {path:".platform",payload:$plat,payloadType:"InlineBase64"}
    ]}}' > "$WORK_DIR/definition.json"

  echo "[4/4] Uploading updated definition ..."
  az rest --method post \
    --resource "$RESOURCE" \
    --url "$API/workspaces/$WS_ID/dataflows/$DF_ID/updateDefinition?updateMetadata=true" \
    --body @"$WORK_DIR/definition.json"

  echo "✓ Definition updated"
fi
```

### PowerShell — Read-Modify-Write Dataflow Definition

PowerShell port of the bash template above. Same Discover → Formulate → Execute → Verify shape as workflows.md § B. Modify an Existing Dataflow (`workflows.md#b-modify-an-existing-dataflow`).

> **Verbatim-string trap (PowerShell only)** — once you base64-decode `queryMetadata.json` and `.platform`, the result is **already a JSON-formatted string**. Do **not** pipe it through `ConvertFrom-Json | ConvertTo-Json` if you are not modifying it: that re-quotes the entire JSON document as a single string literal and the server rejects the part with `400 InvalidDefinitionParts / InvalidPlatformFile`. Treat unchanged parts as opaque text and base64 them verbatim. If you *do* mutate one, mutate the deserialized object then `ConvertTo-Json -Depth 10 -Compress` **once** before re-encoding.

```powershell
#Requires -Version 5.1
param(
  [Parameter(Mandatory)][string]$WorkspaceId,
  [Parameter(Mandatory)][string]$DataflowId,
  [string]$WorkDir = (Join-Path $env:TEMP "_df_work")
)
$ErrorActionPreference = 'Stop'
$null = az account show 2>$null
if ($LASTEXITCODE -ne 0) { Write-Error "Not logged in. Run: az login"; exit 1 }

$Resource = "https://api.fabric.microsoft.com"
$Api = "$Resource/v1"
New-Item -ItemType Directory -Force -Path $WorkDir | Out-Null

# 1. Discover — getDefinition (handle sync 200 or 202 + LRO).
#    az rest cannot capture response headers, so we use curl.exe for the initial POST.
$Token = az account get-access-token --resource $Resource --query accessToken -o tsv
$HdrFile  = Join-Path $env:TEMP "getdef-hdr.txt"
$BodyFile = Join-Path $env:TEMP "getdef-body.json"
$Code = & curl.exe -sS -X POST -H "Authorization: Bearer $Token" -H "Content-Length: 0" `
  "$Api/workspaces/$WorkspaceId/dataflows/$DataflowId/getDefinition" `
  -D $HdrFile -o $BodyFile -w "%{http_code}"
if ($Code -eq "202") {
  $Location = (Get-Content $HdrFile) -match "^Location:" | ForEach-Object { ($_ -split ":\s*", 2)[1].Trim() }
  while ($true) {
    Start-Sleep -Seconds 5
    $Op = az rest --method get --resource $Resource --url $Location | ConvertFrom-Json
    if ($Op.status -eq "Succeeded") {
      $Def = az rest --method get --resource $Resource --url "$Location/result" | ConvertFrom-Json
      break
    } elseif ($Op.status -in 'Failed','Cancelled') {
      Write-Error "getDefinition $($Op.status): $($Op | ConvertTo-Json)"; exit 1
    }
  }
} else {
  $Def = Get-Content $BodyFile -Raw | ConvertFrom-Json
}
Remove-Item $HdrFile, $BodyFile -Force

# 2. Decode all three parts. The decoded strings are already JSON text where applicable;
#    keep them as raw strings unless you need to mutate them.
function From-B64([string]$b64) { [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b64)) }
function To-B64([string]$s)     { [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($s)) }
$MashupText   = From-B64 (($Def.definition.parts | Where-Object path -eq "mashup.pq").payload)
$MetaText     = From-B64 (($Def.definition.parts | Where-Object path -eq "queryMetadata.json").payload)
$PlatformText = From-B64 (($Def.definition.parts | Where-Object path -eq ".platform").payload)

# Persist a working copy for diffing / editing offline (optional).
Set-Content -LiteralPath (Join-Path $WorkDir "mashup.pq")          -Value $MashupText   -NoNewline -Encoding UTF8
Set-Content -LiteralPath (Join-Path $WorkDir "queryMetadata.json") -Value $MetaText     -NoNewline -Encoding UTF8
Set-Content -LiteralPath (Join-Path $WorkDir ".platform")          -Value $PlatformText -NoNewline -Encoding UTF8

# 3. Formulate — edit mashup.pq. Example: append a Table.SelectRows filter step.
#    For real changes, read $WorkDir\mashup.pq from disk after editing it externally.
$NewMashup = $MashupText -replace 'in\s+PromotedHeaders;', @'
,
    FilterFirstClass = Table.SelectRows(PromotedHeaders, each [Pclass] = "1")
in
    FilterFirstClass;
'@

# 4. Execute — re-encode all 3 parts (full replacement per SKILL.md MUST DO) and POST.
$UpdateBody = @{
  definition = @{
    parts = @(
      @{ path = "mashup.pq";          payload = (To-B64 $NewMashup);    payloadType = "InlineBase64" }
      @{ path = "queryMetadata.json"; payload = (To-B64 $MetaText);     payloadType = "InlineBase64" }
      @{ path = ".platform";          payload = (To-B64 $PlatformText); payloadType = "InlineBase64" }
    )
  }
}
$UpdateFile = Join-Path $env:TEMP "df-update-body.json"
[IO.File]::WriteAllText($UpdateFile, ($UpdateBody | ConvertTo-Json -Depth 10 -Compress), [Text.UTF8Encoding]::new($false))
az rest --method post --resource $Resource `
  --url "$Api/workspaces/$WorkspaceId/dataflows/$DataflowId/updateDefinition?updateMetadata=true" `
  --headers "Content-Type=application/json" --body "@$UpdateFile"
Remove-Item $UpdateFile -Force
Write-Host "✓ Definition updated"
```

### Bash — Author + Preview + Save Loop (executeQuery → updateDefinition)

Author a Power Query M change, preview it via `executeQuery` against the dataflow's bound connections, and only call `updateDefinition` if the preview succeeds. Catches M syntax / schema / credential errors at authoring time, before refresh. Includes `Table.FirstN` cap on the preview only — the persisted mashup omits the cap.

For the bootstrap branch (new credentialed dataflow needing initial connection binding), see mashup-preview.md § Bootstrap branch (`mashup-preview.md#bootstrap-branch--new-dataflow--new-credentialed-source`).

```bash
#!/usr/bin/env bash
set -euo pipefail

WS_ID="${WS_ID:?Set WS_ID env var}"
DF_ID="${DF_ID:?Set DF_ID env var}"
QUERY_NAME="${QUERY_NAME:?Set QUERY_NAME env var (must match a 'shared' member)}"
API="https://api.fabric.microsoft.com/v1"
RESOURCE="https://api.fabric.microsoft.com"

command -v az >/dev/null 2>&1 || { echo "ERROR: az CLI not found."; exit 1; }
command -v jq >/dev/null 2>&1 || { echo "ERROR: jq not found."; exit 1; }
az account show >/dev/null 2>&1 || { echo "Run 'az login' first."; exit 1; }

# 1. Compose the candidate document (production form — no Table.FirstN cap).
#    NOTE: the `shared` member name MUST match $QUERY_NAME, otherwise executeQuery
#    returns `Query '$QUERY_NAME' not found in customMashupDocument`.
PROD_M_DOC=$(cat <<EOF
section Section1;

shared $QUERY_NAME = let
    Source = Sql.Database("server.database.windows.net", "salesdb"),
    $QUERY_NAME = Source{[Schema="dbo", Item="$QUERY_NAME"]}[Data]
in
    $QUERY_NAME;
EOF
)

# 2. Preview form — same logic but with Table.FirstN cap to keep evaluation cheap.
PREVIEW_M_DOC=$(cat <<EOF
section Section1;

shared $QUERY_NAME = let
    Source = Sql.Database("server.database.windows.net", "salesdb"),
    $QUERY_NAME = Source{[Schema="dbo", Item="$QUERY_NAME"]}[Data],
    Limited = Table.FirstN($QUERY_NAME, 100)
in
    Limited;
EOF
)

# 3. Preview against bound connections.
#    executeQuery returns raw Apache Arrow IPC bytes (NOT a JSON envelope) via az rest.
#    Pass --output-file so az captures the binary; failures are embedded as
#    {"Error":"..."} inside the stream and HTTP 200 alone does NOT mean success.
echo "→ Previewing '$QUERY_NAME' via executeQuery ..."
PREVIEW_REQ=$(mktemp); PREVIEW_OUT="$(mktemp).arrow"
jq -n --arg q "$QUERY_NAME" --arg m "$PREVIEW_M_DOC" \
  '{QueryName: $q, customMashupDocument: $m}' > "$PREVIEW_REQ"

az rest --method post \
  --resource "$RESOURCE" \
  --url "$API/workspaces/$WS_ID/dataflows/$DF_ID/executeQuery" \
  --body "@$PREVIEW_REQ" \
  --output-file "$PREVIEW_OUT"

if grep -q '"Error":"' "$PREVIEW_OUT"; then
  echo "✗ Preview failed (embedded source error):"
  python3 -c "import re,sys; raw=open(sys.argv[1],'rb').read().decode('utf-8','replace'); m=re.search(r'\\{\"Error\":\"[^\"]+\"\\}', raw); print(m.group(0) if m else '(marker present, JSON not parsed)')" "$PREVIEW_OUT"
  echo "Adjust M and re-run. updateDefinition NOT called."
  rm -f "$PREVIEW_REQ" "$PREVIEW_OUT"
  exit 1
fi

PREVIEW_BYTES=$(wc -c < "$PREVIEW_OUT")
echo "✓ Preview OK. capturedBytes=$PREVIEW_BYTES"
rm -f "$PREVIEW_REQ" "$PREVIEW_OUT"

# 4. Build the production definition payload (PROD_M_DOC — no cap).
#    Read existing definition to preserve queryMetadata.json connection bindings.
#    getDefinition can return 200 (sync, body inline) or 202 + Location header (LRO).
TOKEN=$(az account get-access-token --resource "$RESOURCE" --query accessToken -o tsv)
GET_DEF_BODY=$(mktemp); GET_DEF_HDR=$(mktemp)
HTTP_CODE=$(curl -sS -X POST \
  -H "Authorization: Bearer $TOKEN" -H "Content-Length: 0" \
  "$API/workspaces/$WS_ID/dataflows/$DF_ID/getDefinition" \
  -D "$GET_DEF_HDR" -o "$GET_DEF_BODY" -w "%{http_code}")
if [ "$HTTP_CODE" = "202" ]; then
  # Fabric LRO: poll operation state, then GET /result. See § Fabric LRO Polling Pattern.
  LOCATION=$(tr -d '\r' < "$GET_DEF_HDR" | grep -i "^location:" | awk '{print $2}')
  RETRY=$(tr -d '\r' < "$GET_DEF_HDR" | grep -i "^retry-after:" | awk '{print $2}'); RETRY=${RETRY:-5}
  while :; do
    sleep "$RETRY"
    OP=$(az rest --method get --resource "$RESOURCE" --url "$LOCATION")
    case "$(echo "$OP" | jq -r '.status // empty')" in
      Succeeded) EXISTING_DEF=$(az rest --method get --resource "$RESOURCE" --url "${LOCATION%/}/result"); break ;;
      Failed|Cancelled) echo "ERROR: getDefinition $(echo "$OP" | jq -r '.status')" >&2; echo "$OP" >&2; exit 1 ;;
    esac
  done
else
  EXISTING_DEF=$(cat "$GET_DEF_BODY")
fi
rm -f "$GET_DEF_BODY" "$GET_DEF_HDR"

QM_B64=$(echo "$EXISTING_DEF" | jq -r '.definition.parts[] | select(.path=="queryMetadata.json") | .payload')
PLATFORM_B64=$(echo "$EXISTING_DEF" | jq -r '.definition.parts[] | select(.path==".platform") | .payload')
NEW_MASHUP_B64=$(echo -n "$PROD_M_DOC" | base64 -w0)

DEFINITION_PAYLOAD=$(jq -n \
  --arg qm "$QM_B64" --arg mp "$NEW_MASHUP_B64" --arg pl "$PLATFORM_B64" '{
    definition: { parts: [
      {path:"queryMetadata.json", payload:$qm, payloadType:"InlineBase64"},
      {path:"mashup.pq",          payload:$mp, payloadType:"InlineBase64"},
      {path:".platform",          payload:$pl, payloadType:"InlineBase64"}
    ]}
  }')

# 5. Persist the production mashup (always write to temp file — never inline --body for large payloads).
#    updateDefinition can return 200 (sync) or 202 + Location (LRO). Use curl so we can
#    observe the status / Location header, then poll until the operation terminates BEFORE
#    the verify step — otherwise the read-back can race the in-flight save and report
#    stale connections[]. See § Fabric LRO Polling Pattern.
echo "→ Saving via updateDefinition ..."
UPDATE_BODY=$(mktemp); UPDATE_HDR=$(mktemp); UPDATE_OUT=$(mktemp)
echo "$DEFINITION_PAYLOAD" > "$UPDATE_BODY"
UPDATE_CODE=$(curl -sS -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  --data-binary @"$UPDATE_BODY" \
  "$API/workspaces/$WS_ID/dataflows/$DF_ID/updateDefinition?updateMetadata=true" \
  -D "$UPDATE_HDR" -o "$UPDATE_OUT" -w "%{http_code}")
if [ "$UPDATE_CODE" = "202" ]; then
  UPD_LOC=$(tr -d '\r' < "$UPDATE_HDR" | grep -i "^location:" | awk '{print $2}')
  UPD_RETRY=$(tr -d '\r' < "$UPDATE_HDR" | grep -i "^retry-after:" | awk '{print $2}'); UPD_RETRY=${UPD_RETRY:-5}
  while :; do
    sleep "$UPD_RETRY"
    OP=$(az rest --method get --resource "$RESOURCE" --url "$UPD_LOC")
    case "$(echo "$OP" | jq -r '.status // empty')" in
      Succeeded) break ;;
      Failed|Cancelled) echo "ERROR: updateDefinition $(echo "$OP" | jq -r '.status')" >&2; echo "$OP" >&2; exit 1 ;;
    esac
  done
elif [ "$UPDATE_CODE" != "200" ] && [ "$UPDATE_CODE" != "201" ]; then
  echo "ERROR: updateDefinition HTTP $UPDATE_CODE" >&2; cat "$UPDATE_OUT" >&2; exit 1
fi
rm -f "$UPDATE_BODY" "$UPDATE_HDR" "$UPDATE_OUT"
echo "✓ Saved."

# 6. Verify connections survived the full-replacement write.
#    getDefinition can return 200 or 202 + Location (LRO) — handle both.
VERIFY_TOKEN=$(az account get-access-token --resource "$RESOURCE" --query accessToken -o tsv)
VERIFY_BODY=$(mktemp); VERIFY_HDR=$(mktemp)
VERIFY_CODE=$(curl -sS -X POST \
  -H "Authorization: Bearer $VERIFY_TOKEN" -H "Content-Length: 0" \
  "$API/workspaces/$WS_ID/dataflows/$DF_ID/getDefinition" \
  -D "$VERIFY_HDR" -o "$VERIFY_BODY" -w "%{http_code}")
if [ "$VERIFY_CODE" = "202" ]; then
  # Fabric LRO: poll operation state, then GET /result. See § Fabric LRO Polling Pattern.
  VERIFY_LOC=$(tr -d '\r' < "$VERIFY_HDR" | grep -i "^location:" | awk '{print $2}')
  VERIFY_RETRY=$(tr -d '\r' < "$VERIFY_HDR" | grep -i "^retry-after:" | awk '{print $2}'); VERIFY_RETRY=${VERIFY_RETRY:-5}
  while :; do
    sleep "$VERIFY_RETRY"
    OP=$(az rest --method get --resource "$RESOURCE" --url "$VERIFY_LOC")
    case "$(echo "$OP" | jq -r '.status // empty')" in
      Succeeded) POST_DEF=$(az rest --method get --resource "$RESOURCE" --url "${VERIFY_LOC%/}/result"); break ;;
      Failed|Cancelled) echo "ERROR: verify getDefinition $(echo "$OP" | jq -r '.status')" >&2; echo "$OP" >&2; exit 1 ;;
    esac
  done
else
  POST_DEF=$(cat "$VERIFY_BODY")
fi
rm -f "$VERIFY_BODY" "$VERIFY_HDR"
SURVIVING_CONNS=$(echo "$POST_DEF" | jq -r '.definition.parts[] | select(.path=="queryMetadata.json") | .payload' \
  | base64 -d | jq -r '.connections | length')
echo "✓ queryMetadata.json connections[] count after save: $SURVIVING_CONNS"
```
