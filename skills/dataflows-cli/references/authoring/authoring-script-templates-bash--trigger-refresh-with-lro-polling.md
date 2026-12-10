# authoring-script-templates: Bash — Trigger Refresh with LRO Polling, Pre-Refresh Validation Templates

> **Read `references/authoring/authoring-script-templates.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Bash — Trigger Refresh with LRO Polling](#bash--trigger-refresh-with-lro-polling)
- [Bash — CI/CD Export and Import](#bash--cicd-export-and-import)
- [Pre-Refresh Validation Templates](#pre-refresh-validation-templates)
- [Bash — Validate All Connections in a Dataflow](#bash--validate-all-connections-in-a-dataflow)
- [PowerShell — Validate All Connections in a Dataflow](#powershell--validate-all-connections-in-a-dataflow)
- [Bash — Batch Refresh with Connection Validation](#bash--batch-refresh-with-connection-validation)

### Bash — Trigger Refresh with LRO Polling

```bash
#!/usr/bin/env bash
set -euo pipefail

WS_ID="${WS_ID:?Set WS_ID env var}"
DF_ID="${DF_ID:?Set DF_ID env var}"
API="https://api.fabric.microsoft.com/v1"
RESOURCE="https://api.fabric.microsoft.com"
POLL_INTERVAL="${POLL_INTERVAL:-15}"
MAX_POLLS="${MAX_POLLS:-60}"

command -v az >/dev/null 2>&1 || { echo "ERROR: az CLI not found."; exit 1; }
az account show >/dev/null 2>&1 || { echo "Run 'az login' first."; exit 1; }

echo "Triggering refresh for dataflow $DF_ID ..."

# Trigger the job — capture Location header for polling.
# az rest cannot return response headers; use curl with an az-acquired token.
TOKEN=$(az account get-access-token --resource "$RESOURCE" --query accessToken -o tsv)
OP_URL=$(curl -sS -X POST \
  -H "Authorization: Bearer $TOKEN" -H "Content-Length: 0" \
  "$API/workspaces/$WS_ID/dataflows/$DF_ID/jobs/instances?jobType=Refresh" \
  -o /dev/null -D - | tr -d '\r' | grep -i "^location:" | awk '{print $2}')

if [[ -z "$OP_URL" ]]; then
  echo "No operation URL captured. Check Azure portal for refresh status."
  exit 1
fi

echo "Polling: $OP_URL"
ATTEMPT=0
while [[ $ATTEMPT -lt $MAX_POLLS ]]; do
  STATUS=$(az rest --method get --resource "$RESOURCE" --url "$OP_URL" --query "status" --output tsv 2>/dev/null)
  PCT=$(az rest --method get --resource "$RESOURCE" --url "$OP_URL" --query "percentComplete" --output tsv 2>/dev/null || echo "?")
  echo "  [$ATTEMPT] Status: $STATUS ($PCT%)"

  case "$STATUS" in
    Completed)
      echo "✓ Refresh completed successfully"
      exit 0
      ;;
    Failed)
      echo "✗ Refresh failed"
      az rest --method get --resource "$RESOURCE" --url "$OP_URL" 2>/dev/null | jq .
      exit 1
      ;;
    Cancelled)
      echo "✗ Refresh was cancelled"
      exit 1
      ;;
  esac

  sleep "$POLL_INTERVAL"
  ATTEMPT=$((ATTEMPT + 1))
done

echo "✗ Polling timed out after $((MAX_POLLS * POLL_INTERVAL))s"
exit 1
```

### Bash — CI/CD Export and Import

```bash
#!/usr/bin/env bash
set -euo pipefail

API="https://api.fabric.microsoft.com/v1"
RESOURCE="https://api.fabric.microsoft.com"
ACTION="${1:?Usage: $0 <export|import> [options]}"

command -v az >/dev/null 2>&1 || { echo "ERROR: az CLI not found."; exit 1; }
command -v jq >/dev/null 2>&1 || { echo "ERROR: jq not found."; exit 1; }
az account show >/dev/null 2>&1 || { echo "Run 'az login' first."; exit 1; }

case "$ACTION" in
  export)
    SRC_WS="${2:?Usage: $0 export <src_workspace_id> <dataflow_id> <output_dir>}"
    SRC_DF="${3:?Usage: $0 export <src_workspace_id> <dataflow_id> <output_dir>}"
    OUT_DIR="${4:?Usage: $0 export <src_workspace_id> <dataflow_id> <output_dir>}"
    mkdir -p "$OUT_DIR"

    echo "Exporting dataflow $SRC_DF from workspace $SRC_WS ..."
    RESULT=$(az rest --method post \
      --resource "$RESOURCE" \
      --url "$API/workspaces/$SRC_WS/dataflows/$SRC_DF/getDefinition")

    echo "$RESULT" | jq -r '.definition.parts[] | select(.path=="queryMetadata.json") | .payload' | base64 -d > "$OUT_DIR/queryMetadata.json"
    echo "$RESULT" | jq -r '.definition.parts[] | select(.path=="mashup.pq") | .payload' | base64 -d > "$OUT_DIR/mashup.pq"
    echo "$RESULT" | jq -r '.definition.parts[] | select(.path==".platform") | .payload' | base64 -d > "$OUT_DIR/.platform"
    echo "✓ Exported to $OUT_DIR/"
    ;;

  import)
    TGT_WS="${2:?Usage: $0 import <tgt_workspace_id> <dataflow_id> <input_dir>}"
    TGT_DF="${3:?Usage: $0 import <tgt_workspace_id> <dataflow_id> <input_dir>}"
    IN_DIR="${4:?Usage: $0 import <tgt_workspace_id> <dataflow_id> <input_dir>}"

    echo "Importing definition from $IN_DIR to dataflow $TGT_DF ..."
    QM_B64=$(base64 -w0 < "$IN_DIR/queryMetadata.json")
    MASHUP_B64=$(base64 -w0 < "$IN_DIR/mashup.pq")
    PLATFORM_B64=$(base64 -w0 < "$IN_DIR/.platform")

    jq -n \
      --arg qm "$QM_B64" --arg mash "$MASHUP_B64" --arg plat "$PLATFORM_B64" \
      '{definition:{parts:[
        {path:"queryMetadata.json",payload:$qm,payloadType:"InlineBase64"},
        {path:"mashup.pq",payload:$mash,payloadType:"InlineBase64"},
        {path:".platform",payload:$plat,payloadType:"InlineBase64"}
      ]}}' > /tmp/df_import_payload.json

    az rest --method post \
      --resource "$RESOURCE" \
      --url "$API/workspaces/$TGT_WS/dataflows/$TGT_DF/updateDefinition?updateMetadata=true" \
      --body @/tmp/df_import_payload.json

    rm -f /tmp/df_import_payload.json
    echo "✓ Definition imported"
    ;;

  *)
    echo "Usage: $0 <export|import> [options]"
    exit 1
    ;;
esac
```

## Pre-Refresh Validation Templates

> **Critical**: Always validate all connections before triggering a dataflow refresh. Missing connections cause cryptic errors that are difficult to debug.

### Bash — Validate All Connections in a Dataflow

```bash
#!/usr/bin/env bash
set -euo pipefail

WS_ID="${1:?Usage: $0 <workspace_id> <dataflow_id>}"
DF_ID="${2:?Usage: $0 <workspace_id> <dataflow_id>}"

API="https://api.fabric.microsoft.com/v1"
RESOURCE="https://api.fabric.microsoft.com"

command -v az >/dev/null 2>&1 || { echo "ERROR: az CLI not found."; exit 1; }
command -v jq >/dev/null 2>&1 || { echo "ERROR: jq not found."; exit 1; }
az account show >/dev/null 2>&1 || { echo "Run 'az login' first."; exit 1; }

echo "Retrieving dataflow definition..."
# getDefinition can return 200 (sync, body inline) or 202 + Location header (LRO).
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
      Succeeded) RESULT=$(az rest --method get --resource "$RESOURCE" --url "${LOCATION%/}/result"); break ;;
      Failed|Cancelled) echo "ERROR: getDefinition $(echo "$OP" | jq -r '.status')" >&2; echo "$OP" >&2; exit 1 ;;
    esac
  done
else
  RESULT=$(cat "$GET_DEF_BODY")
fi
rm -f "$GET_DEF_BODY" "$GET_DEF_HDR"

QUERY_META=$(echo "$RESULT" | jq -r '.definition.parts[] | select(.path=="queryMetadata.json") | .payload' | base64 -d)

# List all connections once for efficiency
ALL_CONNECTIONS=$(az rest --method get \
  --resource "$RESOURCE" \
  --url "https://api.fabric.microsoft.com/v1/connections" \
  --query "value" -o json)

echo "Validating connections..."
MISSING=0

# queryMetadata.json connections[].connectionId is a STRINGIFIED COMPOSITE
# of shape {"ClusterId":"…","DatasourceId":"…"}. The plain-GUID `id` returned
# by GET /v1/connections matches the DatasourceId field. Parse before comparing.
# Use process substitution so the while loop runs in the current shell and
# updates to MISSING persist (a piped `... | while` would run in a subshell).
while IFS= read -r row; do
  RAW_CONN_ID=$(echo "$row" | jq -r '.connectionId')
  CONN_PATH=$(echo "$row" | jq -r '.path')

  DATASOURCE_ID=$(echo "$RAW_CONN_ID" | jq -r '.DatasourceId? // empty' 2>/dev/null)
  [ -z "$DATASOURCE_ID" ] && DATASOURCE_ID="$RAW_CONN_ID"

  CONN_NAME=$(echo "$ALL_CONNECTIONS" | jq -r ".[] | select(.id==\"$DATASOURCE_ID\") | .displayName" 2>/dev/null || echo "")

  if [ -z "$CONN_NAME" ]; then
    echo "  ❌ $CONN_PATH: $DATASOURCE_ID — NOT FOUND"
    MISSING=$((MISSING + 1))
  else
    echo "  ✅ $CONN_PATH: $DATASOURCE_ID ($CONN_NAME)"
  fi
done < <(echo "$QUERY_META" | jq -c '.connections[]')

echo ""
if [ $MISSING -eq 0 ]; then
  echo "✅ All connections validated. Safe to refresh."
  exit 0
else
  echo "❌ Validation failed: $MISSING missing connection(s)"
  echo "Run: az rest --method get --resource 'https://api.fabric.microsoft.com' --url 'https://api.fabric.microsoft.com/v1/connections' --query 'value[] | {id, name:displayName}'"
  exit 1
fi
```

### PowerShell — Validate All Connections in a Dataflow

```powershell
#Requires -Version 5.1
param(
    [Parameter(Mandatory)][string]$WorkspaceId,
    [Parameter(Mandatory)][string]$DataflowId
)

$null = az account show 2>$null
if ($LASTEXITCODE -ne 0) { Write-Error "Not logged in. Run: az login"; exit 1 }

$api = "https://api.fabric.microsoft.com/v1"
$resource = "https://api.fabric.microsoft.com"

Write-Host "Retrieving dataflow definition..."
# getDefinition can return 200 (sync, body inline) or 202 + Location header (LRO).
# az rest cannot capture response headers, so use Invoke-WebRequest with an az-acquired token.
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

# Decode queryMetadata.json
$queryMetaB64 = $result.definition.parts | Where-Object { $_.path -eq "queryMetadata.json" } | Select-Object -ExpandProperty payload
$queryMetaJson = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($queryMetaB64))
$queryMeta = $queryMetaJson | ConvertFrom-Json

# List all connections once for efficiency
$allConnections = az rest --method get --resource $resource `
    --url "https://api.fabric.microsoft.com/v1/connections" `
    --query "value" | ConvertFrom-Json

Write-Host "Validating $($queryMeta.connections.Count) connection(s)..."
$missing = 0

# queryMetadata.json connections[].connectionId is a STRINGIFIED COMPOSITE
# of shape {"ClusterId":"…","DatasourceId":"…"}. The plain-GUID `id` returned
# by GET /v1/connections matches the DatasourceId field. Parse before comparing.
foreach ($conn in $queryMeta.connections) {
    $rawConnId = $conn.connectionId
    $connPath = $conn.path

    $datasourceId = $rawConnId
    try {
        $parsed = $rawConnId | ConvertFrom-Json -ErrorAction Stop
        if ($parsed.DatasourceId) { $datasourceId = $parsed.DatasourceId }
    } catch {
        # Not composite JSON — assume plain GUID
    }

    $connCheck = $allConnections | Where-Object { $_.id -eq $datasourceId } | Select-Object -ExpandProperty displayName

    if ($connCheck) {
        Write-Host "  ✅ $connPath`: $datasourceId ($connCheck)"
    } else {
        Write-Host "  ❌ $connPath`: $datasourceId — NOT FOUND"
        $missing++
    }
}

Write-Host ""
if ($missing -eq 0) {
    Write-Host "✅ All connections validated. Safe to refresh." -ForegroundColor Green
    exit 0
} else {
    Write-Error "Validation failed: $missing missing connection(s)"
    Write-Host "To see available connections, run:"
    Write-Host "  az rest --method get --resource 'https://api.fabric.microsoft.com' --url 'https://api.fabric.microsoft.com/v1/connections' --query 'value[] | {id, name:displayName}'"
    exit 1
}
```

### Bash — Batch Refresh with Connection Validation

```bash
#!/usr/bin/env bash
set -euo pipefail

# Validate and refresh multiple dataflows
# Usage: $0 <workspace_id> <dataflow_id1> <dataflow_id2> ...

WS_ID="${1:?Usage: $0 <workspace_id> <dataflow_id1> <dataflow_id2> ...}"
shift
DATAFLOWS=("$@")

if [ ${#DATAFLOWS[@]} -eq 0 ]; then
  echo "Usage: $0 <workspace_id> <dataflow_id1> <dataflow_id2> ..."
  exit 1
fi

API="https://api.fabric.microsoft.com/v1"
RESOURCE="https://api.fabric.microsoft.com"

validate_and_refresh() {
  local df_id="$1"
  echo ""
  echo "Processing dataflow: $df_id"
  
  # Get definition — getDefinition can return 200 or 202 + Location (LRO).
  TOKEN=$(az account get-access-token --resource "$RESOURCE" --query accessToken -o tsv)
  GET_DEF_BODY=$(mktemp); GET_DEF_HDR=$(mktemp)
  HTTP_CODE=$(curl -sS -X POST \
    -H "Authorization: Bearer $TOKEN" -H "Content-Length: 0" \
    "$API/workspaces/$WS_ID/dataflows/$df_id/getDefinition" \
    -D "$GET_DEF_HDR" -o "$GET_DEF_BODY" -w "%{http_code}")
  if [ "$HTTP_CODE" = "202" ]; then
    # Fabric LRO: poll operation state, then GET /result. See § Fabric LRO Polling Pattern.
    LOCATION=$(tr -d '\r' < "$GET_DEF_HDR" | grep -i "^location:" | awk '{print $2}')
    RETRY=$(tr -d '\r' < "$GET_DEF_HDR" | grep -i "^retry-after:" | awk '{print $2}'); RETRY=${RETRY:-5}
    while :; do
      sleep "$RETRY"
      OP=$(az rest --method get --resource "$RESOURCE" --url "$LOCATION")
      case "$(echo "$OP" | jq -r '.status // empty')" in
        Succeeded) RESULT=$(az rest --method get --resource "$RESOURCE" --url "${LOCATION%/}/result"); break ;;
        Failed|Cancelled) echo "  ❌ getDefinition $(echo "$OP" | jq -r '.status') for $df_id"; return 1 ;;
      esac
    done
  else
    RESULT=$(cat "$GET_DEF_BODY")
  fi
  rm -f "$GET_DEF_BODY" "$GET_DEF_HDR"
  
  QUERY_META=$(echo "$RESULT" | jq -r '.definition.parts[] | select(.path=="queryMetadata.json") | .payload' | base64 -d)
  
  # List all connections once for efficiency
  ALL_CONNECTIONS=$(az rest --method get \
    --resource "$RESOURCE" \
    --url "https://api.fabric.microsoft.com/v1/connections" \
    --query "value" -o json)
  
  # Validate connections — connectionId is a composite; parse DatasourceId before comparing.
  # Use process substitution so MISSING updates persist (a piped `... | while` runs in a subshell).
  MISSING=0
  while IFS= read -r row; do
    RAW_CONN_ID=$(echo "$row" | jq -r '.connectionId')
    DATASOURCE_ID=$(echo "$RAW_CONN_ID" | jq -r '.DatasourceId? // empty' 2>/dev/null)
    [ -z "$DATASOURCE_ID" ] && DATASOURCE_ID="$RAW_CONN_ID"
    CONN_NAME=$(echo "$ALL_CONNECTIONS" | jq -r ".[] | select(.id==\"$DATASOURCE_ID\") | .displayName" 2>/dev/null || echo "")
    
    if [ -z "$CONN_NAME" ]; then
      echo "  ❌ Connection not found: $DATASOURCE_ID"
      MISSING=$((MISSING + 1))
    fi
  done < <(echo "$QUERY_META" | jq -c '.connections[]')
  
  if [ $MISSING -gt 0 ]; then
    echo "  ⚠️  Skipping refresh: $MISSING missing connection(s)"
    return 1
  fi
  
  # Trigger refresh
  # az rest cannot return response headers; use curl with an az-acquired token to capture Location.
  echo "  Triggering refresh..."
  TOKEN=$(az account get-access-token --resource "$RESOURCE" --query accessToken -o tsv)
  LOCATION=$(curl -sS -X POST \
    -H "Authorization: Bearer $TOKEN" -H "Content-Length: 0" \
    "$API/workspaces/$WS_ID/dataflows/$df_id/jobs/instances?jobType=Refresh" \
    -o /dev/null -D - | tr -d '\r' | grep -i "^location:" | awk '{print $2}')
  
  if [ -z "$LOCATION" ]; then
    echo "  ⚠️  No operation URL; cannot poll"
    return 0
  fi
  
  # Poll for completion (max 5 minutes)
  ATTEMPTS=0
  MAX_ATTEMPTS=20
  while [ $ATTEMPTS -lt $MAX_ATTEMPTS ]; do
    STATUS=$(az rest --method get --resource "$RESOURCE" --url "$LOCATION" --query "status" --output tsv 2>/dev/null || echo "Unknown")
    echo "  Status: $STATUS"
    
    case "$STATUS" in
      Completed) echo "  ✅ Refresh completed"; return 0 ;;
      Failed) echo "  ❌ Refresh failed"; return 1 ;;
      Cancelled) echo "  ⚠️  Refresh cancelled"; return 1 ;;
      *) sleep 15; ATTEMPTS=$((ATTEMPTS + 1)) ;;
    esac
  done
  
  echo "  ⚠️  Polling timed out"
  return 0
}

# Validate connections and refresh all dataflows
for df_id in "${DATAFLOWS[@]}"; do
  validate_and_refresh "$df_id" || true
done

echo ""
echo "✅ Batch refresh complete"
```

---
