# Authoring Script Templates

Self-contained templates for generating reusable Dataflows Gen2 authoring scripts.

**Common prerequisites** (validated in each template):
- `az` CLI installed — `https://aka.ms/install-azure-cli`
- `az login` session active
- `jq` installed — `apt-get install jq` / `brew install jq`
- Env vars: `WS_ID` (workspace ID), `API`, `RESOURCE`

## Fabric LRO Polling Pattern

`getDefinition` (and other Fabric mutations) follow the [Fabric Long-Running Operation contract](https://learn.microsoft.com/rest/api/fabric/articles/long-running-operation):

- **200 / 201** — operation completed synchronously; body holds the result.
- **202 Accepted** — body is empty. Three headers are returned:
  - `Location` — operation-state URL `…/v1/operations/{id}`.
  - `Retry-After` — seconds to wait before polling.
  - `x-ms-operation-id` — operation ID (can also be extracted from the Location URL).

**The correct sequence**: poll the operation-state URL until `status` is `Succeeded` / `Failed` / `Cancelled`, then GET `…/v1/operations/{id}/result` for the actual payload. A **single GET** on `Location` will most often return `{"status":"Running"}` and cause downstream parsing (`jq '.definition.parts[]'`, `ConvertFrom-Json`) to fail silently.

The reusable bash / PowerShell branches below are inlined in every template in this file; copy them into your own scripts wherever you call a Fabric LRO endpoint.

### Bash — LRO branch (drop-in)

```bash
# Prerequisites: $RESOURCE, $TOKEN, headers file $HDR, body file $BODY, $HTTP_CODE (e.g. from curl -D -o -w "%{http_code}")
if [ "$HTTP_CODE" = "202" ]; then
  LOCATION=$(tr -d '\r' < "$HDR" | grep -i "^location:" | awk '{print $2}')
  RETRY=$(tr -d '\r' < "$HDR" | grep -i "^retry-after:" | awk '{print $2}'); RETRY=${RETRY:-5}
  while :; do
    sleep "$RETRY"
    OP=$(az rest --method get --resource "$RESOURCE" --url "$LOCATION")
    case "$(echo "$OP" | jq -r '.status // empty')" in
      Succeeded) RESULT=$(az rest --method get --resource "$RESOURCE" --url "${LOCATION%/}/result"); break ;;
      Failed|Cancelled) echo "ERROR: LRO $(echo "$OP" | jq -r '.status')" >&2; echo "$OP" >&2; exit 1 ;;
    esac
  done
else
  RESULT=$(cat "$BODY")
fi
```

### PowerShell — LRO branch (drop-in)

```powershell
# Prerequisites: $resource, $resp (from Invoke-WebRequest -UseBasicParsing)
if ($resp.StatusCode -eq 202) {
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
            'Failed'    { Write-Error "LRO failed: $($op.error.message)"; exit 1 }
            'Cancelled' { Write-Error "LRO cancelled"; exit 1 }
        }
    }
} else {
    # Synchronous success — body may be JSON (e.g. getDefinition 200) OR empty (e.g.
    # updateDefinition 200, job triggers, deletes). Don't pipe an empty string to
    # ConvertFrom-Json — it throws even though the operation succeeded. Callers that
    # need a definition object should branch on $null before dereferencing it.
    if ([string]::IsNullOrWhiteSpace($resp.Content)) {
        $result = $null
    } else {
        $result = $resp.Content | ConvertFrom-Json
    }
}
```

> **Why `Invoke-WebRequest` and not `az rest` on PowerShell?** `az rest` cannot surface response headers (no `--include-response-headers` flag), so it cannot capture the `Location` header on a 202. Use `Invoke-WebRequest -UseBasicParsing` for the initial call, then `az rest --method get` (which carries the cached token) for the poll URL.

## Bash Templates

See [authoring-script-templates-bash-templates.md](authoring-script-templates-bash-templates.md): Bash — Create Dataflow with Inline Definition; Bash — Read-Modify-Write Dataflow Definition; PowerShell — Read-Modify-Write Dataflow Definition.

### Bash — Trigger Refresh with LRO Polling

See [authoring-script-templates-bash--trigger-refresh-with-lro-polling.md](authoring-script-templates-bash--trigger-refresh-with-lro-polling.md).

## PowerShell Templates

### PowerShell — Create Dataflow with Definition

> **Windows / PowerShell escaping rule** — do NOT pass JSON via `--body $body` inline:
> `az.exe` is invoked through `cmd.exe`'s argument parser which mangles embedded
> quotes and breaks base64 payloads. Always write the body to a temp file with
> **UTF-8, no BOM** and use `--body "@<path>"`. (Same pattern documented in
> [COMMON-CLI.md § Gotchas — Complex JSON with special characters](../../../../common/COMMON-CLI.md#gotchas--troubleshooting-cli-specific)
> and [EVENTHOUSE-CONSUMPTION-CORE.md § Querying via az rest](../../../../common/EVENTHOUSE-CONSUMPTION-CORE.md#querying-via-az-rest).)

```powershell
#Requires -Version 5.1
param(
    [Parameter(Mandatory)][string]$WorkspaceId,
    [Parameter(Mandatory)][string]$DataflowName,
    [string]$Description = "Created via CLI"
)

$null = az account show 2>$null
if ($LASTEXITCODE -ne 0) { Write-Error "Not logged in. Run: az login"; exit 1 }

$api = "https://api.fabric.microsoft.com/v1"
$resource = "https://api.fabric.microsoft.com"

# Define M code
$mashup = @"
section Section1;

shared SalesData = let
    Source = Lakehouse.Contents([]),
    Nav1 = Source{[workspaceId = "$WorkspaceId"]}[Data]
in
    Nav1;
"@

# Define query metadata (top-level `name` MUST match displayName)
$queryMetadata = @{
    formatVersion = "202502"
    computeEngineSettings = @{ allowFastCopy = $true; maxConcurrency = 1 }
    name = $DataflowName
    queryGroups = @()
    documentLocale = "en-US"
    queriesMetadata = @{
        SalesData = @{
            queryId = [guid]::NewGuid().ToString()
            queryName = "SalesData"
            isHidden = $false
        }
    }
    connections = @()
    fastCombine = $false
    allowNativeQueries = $true
    parametric = $false
} | ConvertTo-Json -Depth 5 -Compress

# Define .platform
$platform = @{
    "`$schema" = "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json"
    metadata = @{ type = "Dataflow"; displayName = $DataflowName }
    config = @{ version = "2.0"; logicalId = [guid]::NewGuid().ToString() }
} | ConvertTo-Json -Depth 3 -Compress

# Base64-encode each part (InlineBase64 payload required by the Items API)
$qmB64       = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($queryMetadata))
$mashupB64   = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($mashup))
$platformB64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($platform))

# Build the request body. The /dataflows endpoint accepts the same parts[] shape as the
# Items API but does NOT require `type` (the path implies it). Body must NOT include
# `definition.format` (sending it returns 400 InvalidDefinitionFormat).
$body = @{
    displayName = $DataflowName
    description = $Description
    definition = @{
        parts = @(
            @{ path = "queryMetadata.json"; payload = $qmB64;       payloadType = "InlineBase64" }
            @{ path = "mashup.pq";          payload = $mashupB64;   payloadType = "InlineBase64" }
            @{ path = ".platform";          payload = $platformB64; payloadType = "InlineBase64" }
        )
    }
} | ConvertTo-Json -Depth 6 -Compress

# Write to temp file with UTF-8 (no BOM) and pass via --body "@<path>".
# DO NOT use `--body $body` inline — cmd.exe quoting will corrupt the JSON / base64.
$bodyFile = Join-Path $env:TEMP "df-create-$([guid]::NewGuid()).json"
[System.IO.File]::WriteAllText($bodyFile, $body, [System.Text.UTF8Encoding]::new($false))

try {
    Write-Host "Creating dataflow '$DataflowName' ..."
    $result = az rest --method post --resource $resource `
        --url "$api/workspaces/$WorkspaceId/dataflows" `
        --headers "Content-Type=application/json" `
        --body "@$bodyFile" | ConvertFrom-Json

    Write-Host "Created: $($result.id) - $($result.displayName)"
}
finally {
    Remove-Item -Path $bodyFile -ErrorAction SilentlyContinue
}
```

### PowerShell — Trigger Refresh with Polling

```powershell
#Requires -Version 5.1
param(
    [Parameter(Mandatory)][string]$WorkspaceId,
    [Parameter(Mandatory)][string]$DataflowId,
    [int]$PollIntervalSec = 15,
    [int]$TimeoutMin = 30
)

$null = az account show 2>$null
if ($LASTEXITCODE -ne 0) { Write-Error "Not logged in. Run: az login"; exit 1 }

$api = "https://api.fabric.microsoft.com/v1"
$resource = "https://api.fabric.microsoft.com"

Write-Host "Triggering refresh ..."
# az rest cannot return response headers; use Invoke-WebRequest with an az-acquired token.
$token = az account get-access-token --resource $resource --query accessToken -o tsv
$headers = @{
    Authorization    = "Bearer $token"
    "Content-Length" = "0"
}
try {
    $resp = Invoke-WebRequest -Method Post `
        -Uri "$api/workspaces/$WorkspaceId/dataflows/$DataflowId/jobs/instances?jobType=Refresh" `
        -Headers $headers -UseBasicParsing
    $opUrl = $resp.Headers["Location"]
} catch {
    Write-Error "Failed to trigger refresh: $($_.Exception.Message)"
    exit 1
}

if (-not $opUrl) {
    Write-Warning "No operation URL captured. Check portal."
    exit 1
}

$deadline = (Get-Date).AddMinutes($TimeoutMin)
while ((Get-Date) -lt $deadline) {
    $op = az rest --method get --resource $resource --url $opUrl | ConvertFrom-Json
    Write-Host "  Status: $($op.status) ($($op.percentComplete)%)"

    switch ($op.status) {
        "Completed" { Write-Host "Refresh completed"; exit 0 }
        "Failed"    { Write-Error "Refresh failed"; $op | ConvertTo-Json; exit 1 }
        "Cancelled" { Write-Warning "Refresh cancelled"; exit 1 }
    }

    Start-Sleep -Seconds $PollIntervalSec
}

Write-Error "Polling timed out after $TimeoutMin minutes"
exit 1
```

## Pre-Refresh Validation Templates

See [authoring-script-templates-bash--trigger-refresh-with-lro-polling.md](authoring-script-templates-bash--trigger-refresh-with-lro-polling.md): Bash — Validate All Connections in a Dataflow; PowerShell — Validate All Connections in a Dataflow; Bash — Batch Refresh with Connection Validation.

## Connection Binding Templates

See [authoring-script-templates-connection-binding-templates.md](authoring-script-templates-connection-binding-templates.md): Bash — Bind Connections to a Dataflow; PowerShell — Bind a Single Connection to a Dataflow.

## Connection Creation Templates

For schemas, decision tree, credential variants, and pitfalls, see [connection-management.md](connection-management.md). The templates below cover the most common case (cloud SQL with Basic auth) and are designed to compose with the existing **Connection Binding** templates above.

### Bash — Create Cloud SQL Connection (Basic auth)

Schema-accurate `POST /v1/connections` using `passwordReference` (Key Vault-backed via a Fabric Key Vault connection).

```bash
#!/usr/bin/env bash
set -euo pipefail

API="https://api.fabric.microsoft.com/v1"
RESOURCE="https://api.fabric.microsoft.com"

DISPLAY_NAME="${DISPLAY_NAME:?Set DISPLAY_NAME (e.g. ContosoSqlConnection)}"
SQL_SERVER="${SQL_SERVER:?Set SQL_SERVER}"
SQL_DATABASE="${SQL_DATABASE:?Set SQL_DATABASE}"
SQL_USER="${SQL_USER:?Set SQL_USER}"
KV_CONN_ID="${KV_CONN_ID:?Set KV_CONN_ID to the Fabric Key Vault connection id}"
KV_SECRET_NAME="${KV_SECRET_NAME:?Set KV_SECRET_NAME}"

command -v az >/dev/null 2>&1 || { echo "ERROR: az CLI not found."; exit 1; }
command -v jq >/dev/null 2>&1 || { echo "ERROR: jq not found."; exit 1; }
az account show >/dev/null 2>&1 || { echo "Run 'az login' first."; exit 1; }

# Step 1 — list supported types and confirm parameter names match
az rest --method get --resource "$RESOURCE" \
  --url "$API/connections/supportedConnectionTypes" \
  --query "value[?type=='SQL'].creationMethods[].parameters[].{name:name,dataType:dataType,required:required}" \
  --output table

# Step 2 — build the Key Vault-backed credentials block
CREDENTIALS=$(jq -n \
  --arg user "$SQL_USER" \
  --arg kvConn "$KV_CONN_ID" --arg secret "$KV_SECRET_NAME" \
  '{ credentialType: "Basic", username: $user,
     passwordReference: { connectionId: $kvConn, secretName: $secret } }')

# Step 3 — assemble the request body
BODY=$(jq -n \
  --arg name "$DISPLAY_NAME" \
  --arg server "$SQL_SERVER" --arg db "$SQL_DATABASE" \
  --argjson creds "$CREDENTIALS" \
  '{
    connectivityType: "ShareableCloud",
    displayName: $name,
    connectionDetails: {
      type: "SQL", creationMethod: "SQL",
      parameters: [
        { dataType: "Text", name: "server",   value: $server },
        { dataType: "Text", name: "database", value: $db }
      ]
    },
    privacyLevel: "Organizational",
    credentialDetails: {
      singleSignOnType: "None",
      connectionEncryption: "Encrypted",
      skipTestConnection: false,
      credentials: $creds
    }
  }')

# Step 4 — create and capture the plain-GUID id
NEW_CONN_ID=$(az rest --method post --resource "$RESOURCE" \
  --url "$API/connections" --body "$BODY" \
  --query "id" --output tsv)

echo "✅ Created connection: $NEW_CONN_ID ($DISPLAY_NAME)"
echo "    Use NEW_CONN_ID with the Bash — Bind Connection template above."
```

### PowerShell — Create Cloud SQL Connection (Basic auth)

```powershell
# Schema-accurate POST /v1/connections (cloud, Basic auth)
# Requires passwordReference (Key Vault-backed via a Fabric Key Vault connection).

param(
    [Parameter(Mandatory=$true)] [string]$DisplayName,
    [Parameter(Mandatory=$true)] [string]$Server,
    [Parameter(Mandatory=$true)] [string]$Database,
    [Parameter(Mandatory=$true)] [string]$Username,
    [Parameter(Mandatory=$true)] [string]$KvConnectionId,
    [Parameter(Mandatory=$true)] [string]$KvSecretName
)

$api      = "https://api.fabric.microsoft.com/v1"
$resource = "https://api.fabric.microsoft.com"

# Step 1 — confirm parameter names from the live tenant
az rest --method get --resource $resource `
    --url "$api/connections/supportedConnectionTypes" `
    --query "value[?type=='SQL'].creationMethods[].parameters[].{name:name,required:required}" `
    --output table

# Step 2 — build the Key Vault-backed credentials block
$credentials = @{
    credentialType = "Basic"
    username = $Username
    passwordReference = @{
        connectionId = $KvConnectionId
        secretName = $KvSecretName
    }
}

# Step 3 — assemble request body
$body = @{
    connectivityType = "ShareableCloud"
    displayName = $DisplayName
    connectionDetails = @{
        type = "SQL"
        creationMethod = "SQL"
        parameters = @(
            @{ dataType = "Text"; name = "server";   value = $Server },
            @{ dataType = "Text"; name = "database"; value = $Database }
        )
    }
    privacyLevel = "Organizational"
    credentialDetails = @{
        singleSignOnType = "None"
        connectionEncryption = "Encrypted"
        skipTestConnection = $false
        credentials = $credentials
    }
} | ConvertTo-Json -Depth 10 -Compress

# Step 4 — create and capture the plain-GUID id.
# Write body to a UTF-8 (no-BOM) temp file and pass via --body "@<path>".
# DO NOT use `--body $body` inline on Windows — cmd.exe argument parsing mangles
# the embedded quotes (same root cause as flaky-test #132 for dataflow create/update).
$bodyFile = Join-Path $env:TEMP "conn-create-$([guid]::NewGuid()).json"
[System.IO.File]::WriteAllText($bodyFile, $body, [System.Text.UTF8Encoding]::new($false))

try {
    $newConnId = az rest --method post --resource $resource `
        --url "$api/connections" --body "@$bodyFile" `
        --query "id" --output tsv
} finally {
    Remove-Item -Path $bodyFile -ErrorAction SilentlyContinue
}

Write-Host "✅ Created connection: $newConnId ($DisplayName)" -ForegroundColor Green
Write-Host "   Use `$newConnId with the PowerShell — Bind Connection template above."
```

---

## End-to-End Smoke Test  Create + Bootstrap + Preview + Update + Refresh

See [authoring-script-templates-end-to-end-smoke-test.md](authoring-script-templates-end-to-end-smoke-test.md): PowerShell  E2E Smoke Test; Bash  E2E Smoke Test.
