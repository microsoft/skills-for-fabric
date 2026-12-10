# authoring-script-templates: Connection Binding Templates

> **Read `references/authoring/authoring-script-templates.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Connection Binding Templates](#connection-binding-templates)
- [Bash — Bind Connections to a Dataflow](#bash--bind-connections-to-a-dataflow)
- [PowerShell — Bind a Single Connection to a Dataflow](#powershell--bind-a-single-connection-to-a-dataflow)

## Connection Binding Templates

### Bash — Bind Connections to a Dataflow

```bash
#!/usr/bin/env bash
set -euo pipefail

# Bind one or more connections to a dataflow
# Usage: $0 <workspace_id> <dataflow_id> <connection_id1> [connection_id2] ...

WS_ID="${1:?Usage: $0 <workspace_id> <dataflow_id> <connection_id1> [connection_id2] ...}"
DF_ID="${2:?Dataflow ID required}"
shift 2
CONN_IDS=("$@")

if [ ${#CONN_IDS[@]} -eq 0 ]; then
  echo "Usage: $0 <workspace_id> <dataflow_id> <connection_id1> [connection_id2] ..."
  exit 1
fi

API="https://api.fabric.microsoft.com/v1"
RESOURCE="https://api.fabric.microsoft.com"

echo "Binding ${#CONN_IDS[@]} connection(s) to dataflow $DF_ID..."

# Step 1: Get current definition
# getDefinition can return 200 (sync, body inline) or 202 + Location header (LRO) — handle both.
# az rest cannot return response headers; use curl with an az-acquired token to capture Location.
echo "Step 1: Fetching definition..."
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
      Succeeded) DEF=$(az rest --method get --resource "$RESOURCE" --url "${LOCATION%/}/result"); break ;;
      Failed|Cancelled) echo "ERROR: getDefinition $(echo "$OP" | jq -r '.status')" >&2; echo "$OP" >&2; exit 1 ;;
    esac
  done
else
  DEF=$(cat "$GET_DEF_BODY")
fi
rm -f "$GET_DEF_BODY" "$GET_DEF_HDR"

# Extract all parts
QUERY_META_B64=$(echo "$DEF" | jq -r '.definition.parts[] | select(.path=="queryMetadata.json") | .payload')
QUERY_META=$(echo "$QUERY_META_B64" | base64 --decode)
MASHUP_B64=$(echo "$DEF" | jq -r '.definition.parts[] | select(.path=="mashup.pq") | .payload')
PLATFORM_B64=$(echo "$DEF" | jq -r '.definition.parts[] | select(.path==".platform") | .payload')

# Step 2: Get ClusterIds for all connections
# Endpoint is on the Power BI control plane (not api.fabric.microsoft.com) and the
# response field is `clusterId` (camelCase). Use the Power BI token audience.
# IMPORTANT: list the user's gateway-cluster datasources and filter by `id` — the
# per-id route (gatewayClusterDatasources/$id) returns PowerBIEntityNotFound for
# cloud connections. List once; reuse across all conn ids.
echo "Step 2: Retrieving ClusterIds..."
PBI_RESOURCE="https://analysis.windows.net/powerbi/api"
declare -A CLUSTER_IDS
DS_LIST=$(az rest --method get --resource "$PBI_RESOURCE" \
  --url "https://api.powerbi.com/v2.0/myorg/me/gatewayClusterDatasources")
for conn_id in "${CONN_IDS[@]}"; do
  echo "  Getting ClusterId for $conn_id..."
  cluster_id=$(echo "$DS_LIST" | jq -r --arg cid "$conn_id" \
    '.value[] | select(.id==$cid) | .clusterId' | head -n 1)
  CLUSTER_IDS[$conn_id]="$cluster_id"
  echo "    ClusterId: $cluster_id"
done

# Step 3: Add connections to queryMetadata.json
echo "Step 3: Adding connections to queryMetadata.json..."
UPDATED_META="$QUERY_META"
for conn_id in "${CONN_IDS[@]}"; do
  cluster_id="${CLUSTER_IDS[$conn_id]}"
  echo "  Adding connection $conn_id (cluster: $cluster_id)..."
  
  UPDATED_META=$(echo "$UPDATED_META" | jq \
    --arg cid "$conn_id" \
    --arg clid "$cluster_id" \
    '.connections += [{
      "connectionId": "{\"ClusterId\": \"" + $clid + "\", \"DatasourceId\": \"" + $cid + "\"}",
      "kind": "Sql",
      "path": "[dbo]"
    }]')
done

# Step 4: Re-encode and update
echo "Step 4: Updating dataflow definition..."
UPDATED_QUERY_META_B64=$(echo "$UPDATED_META" | base64 -w0)

# Write the body to a temp file and pass it as --body "@<path>".
# DO NOT use inline `--body "{...}"` — embedded escaped quotes + base64 are fragile
# under shell quoting (and outright broken on Windows where az.exe is invoked
# through cmd.exe's argument parser). See SKILL.md MUST DO: pass JSON via @file.
UPDATE_BODY=$(mktemp --suffix=.json 2>/dev/null || mktemp)
jq -n \
  --arg qm "$UPDATED_QUERY_META_B64" \
  --arg mp "$MASHUP_B64" \
  --arg pf "$PLATFORM_B64" \
  '{ definition: { parts: [
       { path: "queryMetadata.json", payload: $qm, payloadType: "InlineBase64" },
       { path: "mashup.pq",          payload: $mp, payloadType: "InlineBase64" },
       { path: ".platform",          payload: $pf, payloadType: "InlineBase64" }
     ]}}' > "$UPDATE_BODY"

# updateDefinition can return 200 (sync) or 202 + Location (LRO). Use curl so we can
# observe the status / Location header, then poll until the operation terminates BEFORE
# the verify step — otherwise the read-back can race the in-flight save and report
# stale connections[]. See § Fabric LRO Polling Pattern.
UPDATE_HDR=$(mktemp); UPDATE_OUT=$(mktemp)
UPDATE_CODE=$(curl -sS -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  --data-binary @"$UPDATE_BODY" \
  "$API/workspaces/$WS_ID/dataflows/$DF_ID/updateDefinition" \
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

# Step 5: Verify connections survived the full-replacement write.
#   updateDefinition replaces all parts atomically, so a malformed queryMetadata.json
#   payload (e.g. doubly-wrapped composite connectionId) saves successfully but with
#   an empty connections[]. Always read-back and assert count > 0 before refreshing.
echo "Step 5: Verifying connections[] survived save..."
VERIFY_HDR=$(mktemp); VERIFY_BODY=$(mktemp)
VERIFY_CODE=$(curl -sS -X POST \
  -H "Authorization: Bearer $TOKEN" -H "Content-Length: 0" \
  "$API/workspaces/$WS_ID/dataflows/$DF_ID/getDefinition" \
  -D "$VERIFY_HDR" -o "$VERIFY_BODY" -w "%{http_code}")
if [ "$VERIFY_CODE" = "202" ]; then
  # Fabric LRO: poll operation until terminal status, then GET /result for the payload.
  # A single GET on Location returns the operation status ({"status":"Running",…}), not the definition.
  VERIFY_LOC=$(tr -d '\r' < "$VERIFY_HDR" | grep -i "^location:" | awk '{print $2}')
  VERIFY_RETRY=$(tr -d '\r' < "$VERIFY_HDR" | grep -i "^retry-after:" | awk '{print $2}'); VERIFY_RETRY=${VERIFY_RETRY:-5}
  while :; do
    sleep "$VERIFY_RETRY"
    VERIFY_OP=$(az rest --method get --resource "$RESOURCE" --url "$VERIFY_LOC")
    case "$(echo "$VERIFY_OP" | jq -r '.status // empty')" in
      Succeeded) POST_DEF=$(az rest --method get --resource "$RESOURCE" --url "${VERIFY_LOC%/}/result"); break ;;
      Failed|Cancelled) echo "ERROR: post-save getDefinition $(echo "$VERIFY_OP" | jq -r '.status')" >&2; exit 1 ;;
    esac
  done
else
  POST_DEF=$(cat "$VERIFY_BODY")
fi
rm -f "$VERIFY_HDR" "$VERIFY_BODY"
SURVIVING_CONNS=$(echo "$POST_DEF" \
  | jq -r '.definition.parts[] | select(.path=="queryMetadata.json") | .payload' \
  | base64 -d | jq -r '.connections | length')
if [ "$SURVIVING_CONNS" -lt "${#CONN_IDS[@]}" ]; then
  echo "❌ Expected ${#CONN_IDS[@]} connection(s) after save, found $SURVIVING_CONNS. Aborting before refresh."
  exit 1
fi

echo "✅ Connections bound successfully ($SURVIVING_CONNS in queryMetadata.json)"
```

### PowerShell — Bind a Single Connection to a Dataflow

```powershell
#Requires -Version 5.1
param(
    [Parameter(Mandatory)][string]$WorkspaceId,
    [Parameter(Mandatory)][string]$DataflowId,
    [Parameter(Mandatory)][string]$ConnectionId
)

$null = az account show 2>$null
if ($LASTEXITCODE -ne 0) { Write-Error "Not logged in. Run: az login"; exit 1 }

$api = "https://api.fabric.microsoft.com/v1"
$resource = "https://api.fabric.microsoft.com"

Write-Host "Binding connection $ConnectionId to dataflow..."

# Step 1: Get definition
# getDefinition can return 200 (sync, body inline) or 202 + Location header (LRO).
# az rest cannot capture response headers, so use Invoke-WebRequest with an az-acquired token.
Write-Host "Step 1: Fetching definition..."
$token = az account get-access-token --resource $resource --query accessToken -o tsv
$headers = @{ Authorization = "Bearer $token"; "Content-Length" = "0" }
try {
    $resp = Invoke-WebRequest -Method Post -Uri "$api/workspaces/$WorkspaceId/dataflows/$DataflowId/getDefinition" `
        -Headers $headers -UseBasicParsing
} catch {
    Write-Error "getDefinition failed: $_"; exit 1
}
if ($resp.StatusCode -eq 202) {
    # Fabric LRO: poll operation state, then GET /result. See § Fabric LRO Polling Pattern.
    $location = $resp.Headers["Location"]
    if ($location -is [array]) { $location = $location[0] }
    $retryRaw = $resp.Headers["Retry-After"]
    if ($retryRaw -is [array]) { $retryRaw = $retryRaw[0] }
    $retryAfter = 5; [void][int]::TryParse([string]$retryRaw, [ref]$retryAfter)
    $result = $null
    while ($null -eq $result) {
        Start-Sleep -Seconds $retryAfter
        $op = az rest --method get --resource $resource --url $location | ConvertFrom-Json
        switch ($op.status) {
            'Succeeded' { $result = az rest --method get --resource $resource --url "$($location.TrimEnd('/'))/result" | ConvertFrom-Json }
            'Failed'    { Write-Error "getDefinition failed: $($op.error.message)"; exit 1 }
            'Cancelled' { Write-Error "getDefinition cancelled"; exit 1 }
        }
    }
} else {
    $result = $resp.Content | ConvertFrom-Json
}

# Extract parts
$queryMetaB64 = $result.definition.parts | Where-Object { $_.path -eq "queryMetadata.json" } | Select-Object -ExpandProperty payload
$queryMetaJson = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($queryMetaB64))
$queryMeta = $queryMetaJson | ConvertFrom-Json

$mashupB64 = $result.definition.parts | Where-Object { $_.path -eq "mashup.pq" } | Select-Object -ExpandProperty payload
$platformB64 = $result.definition.parts | Where-Object { $_.path -eq ".platform" } | Select-Object -ExpandProperty payload

# Step 2: Get ClusterId (Power BI control-plane endpoint; field is `clusterId`)
# Note: the resource audience here is Power BI, NOT api.fabric.microsoft.com —
# calling the Fabric audience against this URL returns 404. Use the LIST endpoint
# and filter by `id`; the per-id route (gatewayClusterDatasources/$ConnectionId)
# returns PowerBIEntityNotFound for cloud connections.
Write-Host "Step 2: Retrieving ClusterId for $ConnectionId..."
$pbiResource = "https://analysis.windows.net/powerbi/api"
$dsList = az rest --method get --resource $pbiResource `
    --url "https://api.powerbi.com/v2.0/myorg/me/gatewayClusterDatasources" | ConvertFrom-Json
$clusterId = ($dsList.value | Where-Object { $_.id -eq $ConnectionId } | Select-Object -First 1).clusterId
Write-Host "  ClusterId: $clusterId"

# Step 3: Add connection to queryMetadata.
# connectionId is a STRINGIFIED COMPOSITE — a JSON-string value whose CONTENT
# is itself the JSON object {"ClusterId":"…","DatasourceId":"…"}. Build the
# composite as a plain .NET string here; ConvertTo-Json below will encode it
# (escape its inner quotes) exactly once. Wrapping it in extra literal `"…`"
# produces a doubly-quoted string that Fabric rejects silently (refresh binds
# to no datasource).
Write-Host "Step 3: Adding connection to queryMetadata..."
# Ensure the queryMetadata object actually has a `connections` property — a PSCustomObject
# produced by ConvertFrom-Json rejects `+=` on a missing property ("cannot be found on this
# object"), so we must materialize the array first for definitions that omit connections[].
if (-not $queryMeta.PSObject.Properties['connections']) {
    $queryMeta | Add-Member -NotePropertyName connections -NotePropertyValue @()
}
$compositeConnectionId = "{`"ClusterId`": `"$clusterId`", `"DatasourceId`": `"$ConnectionId`"}"
$connectionEntry = @{
    connectionId = $compositeConnectionId
    kind = "Sql"
    path = "[dbo]"
}
$queryMeta.connections += $connectionEntry

# Step 4: Update definition
Write-Host "Step 4: Updating dataflow..."
# -Depth 10: queryMetadata.json has nested queriesMetadata + connections[] objects; the
# default depth (2) silently serializes them as "@{...}" placeholders, base64-encoding
# corruption into the saved definition. Always pass an explicit depth here.
$updatedQueryMetaJson = $queryMeta | ConvertTo-Json -Depth 10 -Compress
$updatedQueryMetaB64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($updatedQueryMetaJson))

$body = @{
    definition = @{
        parts = @(
            @{ path = "queryMetadata.json"; payload = $updatedQueryMetaB64; payloadType = "InlineBase64" },
            @{ path = "mashup.pq"; payload = $mashupB64; payloadType = "InlineBase64" },
            @{ path = ".platform"; payload = $platformB64; payloadType = "InlineBase64" }
        )
    }
} | ConvertTo-Json -Depth 10 -Compress

# Write the body to a temp file with UTF-8 (no BOM) and pass via --body "@<path>".
# DO NOT use `--body $body` inline — cmd.exe argument parsing mangles the embedded
# quotes and base64, which is the root cause of flaky-test #132.
$bodyFile = Join-Path $env:TEMP "df-bind-$([guid]::NewGuid()).json"
[System.IO.File]::WriteAllText($bodyFile, $body, [System.Text.UTF8Encoding]::new($false))

try {
    # updateDefinition can return 200 (sync) or 202 + Location (LRO). Use Invoke-WebRequest
    # so we can observe the status / Location header, then poll until the operation
    # terminates BEFORE the verify step — otherwise the read-back can race the in-flight
    # save and report stale connections[]. See § Fabric LRO Polling Pattern.
    $updResp = Invoke-WebRequest -Method Post -Uri "$api/workspaces/$WorkspaceId/dataflows/$DataflowId/updateDefinition" `
        -Headers @{ Authorization = "Bearer $token"; "Content-Type" = "application/json" } `
        -InFile $bodyFile -UseBasicParsing
    if ($updResp.StatusCode -eq 202) {
        $updLoc = $updResp.Headers["Location"]
        if ($updLoc -is [array]) { $updLoc = $updLoc[0] }
        $updRetryRaw = $updResp.Headers["Retry-After"]
        if ($updRetryRaw -is [array]) { $updRetryRaw = $updRetryRaw[0] }
        $updRetry = 5; [void][int]::TryParse([string]$updRetryRaw, [ref]$updRetry)
        while ($true) {
            Start-Sleep -Seconds $updRetry
            $op = az rest --method get --resource $resource --url $updLoc | ConvertFrom-Json
            if ($op.status -eq 'Succeeded')    { break }
            if ($op.status -eq 'Failed')       { Write-Error "updateDefinition failed: $($op.error.message)"; exit 1 }
            if ($op.status -eq 'Cancelled')    { Write-Error "updateDefinition cancelled"; exit 1 }
        }
    }
} finally {
    Remove-Item -Path $bodyFile -ErrorAction SilentlyContinue
}

# Step 5: Verify connections survived the full-replacement write.
Write-Host "Step 5: Verifying connections[] survived save..."
try {
    $verifyResp = Invoke-WebRequest -Method Post -Uri "$api/workspaces/$WorkspaceId/dataflows/$DataflowId/getDefinition" `
        -Headers $headers -UseBasicParsing
} catch {
    Write-Error "Post-save getDefinition failed: $_"; exit 1
}
if ($verifyResp.StatusCode -eq 202) {
    # Fabric LRO: poll operation until terminal status, then GET /result for the payload.
    # A single GET on Location returns {status:"Running",…}, NOT the definition.
    $verifyLoc = $verifyResp.Headers["Location"]
    if ($verifyLoc -is [array]) { $verifyLoc = $verifyLoc[0] }
    $verifyRetryRaw = $verifyResp.Headers["Retry-After"]
    if ($verifyRetryRaw -is [array]) { $verifyRetryRaw = $verifyRetryRaw[0] }
    $verifyRetry = 5; [void][int]::TryParse([string]$verifyRetryRaw, [ref]$verifyRetry)
    $postDef = $null
    while ($null -eq $postDef) {
        Start-Sleep -Seconds $verifyRetry
        $op = az rest --method get --resource $resource --url $verifyLoc | ConvertFrom-Json
        switch ($op.status) {
            'Succeeded' { $postDef = az rest --method get --resource $resource --url "$($verifyLoc.TrimEnd('/'))/result" | ConvertFrom-Json }
            'Failed'    { Write-Error "Post-save getDefinition failed: $($op.error.message)"; exit 1 }
            'Cancelled' { Write-Error "Post-save getDefinition cancelled"; exit 1 }
        }
    }
} else {
    $postDef = $verifyResp.Content | ConvertFrom-Json
}
$postQmB64 = $postDef.definition.parts | Where-Object { $_.path -eq "queryMetadata.json" } | Select-Object -ExpandProperty payload
$postQmJson = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($postQmB64))
$postQm = $postQmJson | ConvertFrom-Json
$survivingConns = @($postQm.connections).Count
if ($survivingConns -lt 1) {
    Write-Error "Expected at least 1 connection after save, found $survivingConns. Aborting before refresh."
    exit 1
}

Write-Host "✅ Connection bound successfully ($survivingConns in queryMetadata.json)" -ForegroundColor Green
```
