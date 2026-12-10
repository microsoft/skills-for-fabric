# authoring-script-templates: End-to-End Smoke Test  Create + Bootstrap + Preview + Update + Refresh

> **Read `references/authoring/authoring-script-templates.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [End-to-End Smoke Test  Create + Bootstrap + Preview + Update + Refresh](#end-to-end-smoke-test--create--bootstrap--preview--update--refresh)
- [PowerShell  E2E Smoke Test](#powershell--e2e-smoke-test)
- [Bash  E2E Smoke Test](#bash--e2e-smoke-test)

## End-to-End Smoke Test  Create + Bootstrap + Preview + Update + Refresh

This is the **canonical happy-path** flow for a brand-new dataflow with a credentialed source. It is the script that was live-validated against `DataflowTests` workspace on 2026-05-13 (Northwind OData, PersonalCloud anonymous). Use it as the smoke-test starting point when introducing a new connection type or validating skill changes.

**The five-step contract** the script enforces:

1. **Create** the dataflow via `POST /v1/workspaces/{ws}/dataflows` with `displayName` + all three definition parts.
2. **Bootstrap-save** via `updateDefinition`  *required* before the first `executeQuery` against a credentialed source, even if the create payload already included `queryMetadata.connections[]`. Without this save, preview fails with `"Credentials are required to connect to the <source> source"`.
3. **Preview** the candidate `customMashupDocument` via `executeQuery` (with a `Table.FirstN` cap). Check the Arrow stream for an embedded `{"Error":"..."}` marker.
4. **Persist** the validated mashup via `updateDefinition` (strip the cap before saving).
5. **Refresh** via `POST /v1/workspaces/{ws}/dataflows/{df}/jobs/instances?jobType=Refresh`; poll the job-instance enum (`NotStarted` / `InProgress` / **`Completed`** / `Failed` / `Cancelled`)  see `references/authoring-cli-quickref.md  Status Enum Reference`.

**Preconditions** the script assumes:

- Workspace ID is on a capacity that supports Dataflow Gen2.
- A connection of the target type exists in the tenant; for cloud-only public sources prefer a `PersonalCloud` connection (see `connection-management.md  Picking between PersonalCloud and OnPremisesGateway`).

### PowerShell  E2E Smoke Test

```powershell
$ErrorActionPreference = 'Stop'
$ProgressPreference    = 'SilentlyContinue'

# ============== Config (caller fills these in) ==============
$resource    = 'https://api.fabric.microsoft.com'
$pbiResource = 'https://analysis.windows.net/powerbi/api'
$wsId        = '<workspace-guid>'
$connId      = '<connection-guid>'            # PersonalCloud anonymous OData for the smoke test
$sourceUrl   = 'http://services.odata.org/V3/Northwind/Northwind.svc'
$sourceKind  = 'OData'
$dfName      = "skill-e2e-test-$(Get-Date -Format 'yyyyMMdd-HHmmss')"

# ============== Step 0: ClusterId for the composite connectionId ==============
# List the user's gateway-cluster datasources and filter by `id`. The per-id
# route (.../gatewayClusterDatasources/$connId) returns PowerBIEntityNotFound
# for cloud connections.
$dsList = az rest --method get --resource $pbiResource `
  --url "https://api.powerbi.com/v2.0/myorg/me/gatewayClusterDatasources" | ConvertFrom-Json
$clusterId = ($dsList.value | Where-Object { $_.id -eq $connId } | Select-Object -First 1).clusterId
$composite = @{ ClusterId = $clusterId; DatasourceId = $connId } | ConvertTo-Json -Compress

# ============== Step 1: Create dataflow ==============
$logicalId = [guid]::NewGuid().ToString()
$queryId   = [guid]::NewGuid().ToString()

# Bootstrap mashup. loadEnabled defaults to true (Fabric auto-attaches a staging Lakehouse and loads every
# query to it by default). Set false only on helper queries you do NOT want loaded. Refresh with
# executeOption = ApplyChangesIfNeeded to reconcile the draft state of an API-created dataflow.
$mashup = @"
section Section1;
shared Customers = let
    Source = OData.Feed("$sourceUrl", null, [Implementation="2.0"]),
    Customers_table = Source{[Name="Customers",Signature="table"]}[Data],
    Selected = Table.SelectColumns(Customers_table, {"CustomerID","CompanyName","Country","City"})
in
    Selected;
"@

$queryMeta = @{
  formatVersion   = '202502'
  name            = $dfName
  queriesMetadata = @{ Customers = @{ queryId = $queryId; queryName = 'Customers' } }   # loadEnabled omitted = load (default)
  connections     = @(@{ path = $sourceUrl; kind = $sourceKind; connectionId = $composite })
} | ConvertTo-Json -Depth 8 -Compress

$platform = @{
  '$schema' = 'https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json'
  metadata  = @{ type = 'Dataflow'; displayName = $dfName }
  config    = @{ version = '2.0'; logicalId = $logicalId }
} | ConvertTo-Json -Depth 6 -Compress

$enc = [System.Text.Encoding]::UTF8
$body = @{
  displayName = $dfName
  definition  = @{ parts = @(
    @{ path = 'mashup.pq';          payload = [Convert]::ToBase64String($enc.GetBytes($mashup));    payloadType = 'InlineBase64' }
    @{ path = 'queryMetadata.json'; payload = [Convert]::ToBase64String($enc.GetBytes($queryMeta)); payloadType = 'InlineBase64' }
    @{ path = '.platform';          payload = [Convert]::ToBase64String($enc.GetBytes($platform));  payloadType = 'InlineBase64' }
  ) }
} | ConvertTo-Json -Depth 8 -Compress

$bodyFile = Join-Path $env:TEMP "df-body-$([guid]::NewGuid()).json"
[System.IO.File]::WriteAllText($bodyFile, $body, [System.Text.UTF8Encoding]::new($false))
try {
  $token = az account get-access-token --resource $resource --query accessToken -o tsv
  $resp = Invoke-WebRequest -Method POST -UseBasicParsing `
    -Uri "$resource/v1/workspaces/$wsId/dataflows" `
    -Headers @{ Authorization = "Bearer $token"; 'Content-Type' = 'application/json' } `
    -InFile $bodyFile
} finally { Remove-Item -Path $bodyFile -ErrorAction SilentlyContinue }

# Handle 201 sync / 202 LRO (Succeeded  /result for the dataflow id)
if ($resp.StatusCode -eq 201) {
  $dfId = ($resp.Content | ConvertFrom-Json).id
} else {
  $loc = $resp.Headers['Location']; if ($loc -is [array]) { $loc = $loc[0] }
  do {
    Start-Sleep -Seconds 5
    $op = az rest --method get --resource $resource --url $loc | ConvertFrom-Json
  } until ($op.status -in 'Succeeded','Failed','Cancelled')
  if ($op.status -ne 'Succeeded') { throw "Create $($op.status)" }
  $dfId = (az rest --method get --resource $resource --url "$($loc.TrimEnd('/'))/result" | ConvertFrom-Json).id
}
Write-Host "Created dataflow: $dfId"

# ============== Step 2: Bootstrap save (REQUIRED for credentialed sources) ==============
# Persists the connections[] binding into the preview engine's context.
# Without this, the next executeQuery returns: {"Error":"Credentials are required..."}
$updBody = @{ definition = @{ parts = @(
    @{ path = 'mashup.pq';          payload = [Convert]::ToBase64String($enc.GetBytes($mashup));    payloadType = 'InlineBase64' }
    @{ path = 'queryMetadata.json'; payload = [Convert]::ToBase64String($enc.GetBytes($queryMeta)); payloadType = 'InlineBase64' }
    @{ path = '.platform';          payload = [Convert]::ToBase64String($enc.GetBytes($platform));  payloadType = 'InlineBase64' }
) } } | ConvertTo-Json -Depth 8 -Compress
$updFile = Join-Path $env:TEMP "df-upd-$([guid]::NewGuid()).json"
[System.IO.File]::WriteAllText($updFile, $updBody, [System.Text.UTF8Encoding]::new($false))
try {
  $token = az account get-access-token --resource $resource --query accessToken -o tsv
  $u = Invoke-WebRequest -Method POST -UseBasicParsing `
    -Uri "$resource/v1/workspaces/$wsId/dataflows/$dfId/updateDefinition" `
    -Headers @{ Authorization = "Bearer $token"; 'Content-Type' = 'application/json' } `
    -InFile $updFile
} finally { Remove-Item -Path $updFile -ErrorAction SilentlyContinue }
if ($u.StatusCode -eq 202) {
  $loc = $u.Headers['Location']; if ($loc -is [array]) { $loc = $loc[0] }
  do {
    Start-Sleep -Seconds 5
    $op = az rest --method get --resource $resource --url $loc | ConvertFrom-Json
  } until ($op.status -in 'Succeeded','Failed','Cancelled')
  if ($op.status -ne 'Succeeded') { throw "Bootstrap save $($op.status)" }
}
Write-Host "Bootstrap save complete"

# ============== Step 3: Preview via executeQuery (Table.FirstN-capped) ==============
$candidate = @"
section Section1;
shared Customers = let
    Source = OData.Feed("$sourceUrl", null, [Implementation="2.0"]),
    Customers_table = Source{[Name="Customers",Signature="table"]}[Data],
    Selected = Table.SelectColumns(Customers_table, {"CustomerID","CompanyName","Country","City"}),
    Preview = Table.FirstN(Selected, 5)
in
    Preview;
"@
$execBody = @{ QueryName = 'Customers'; customMashupDocument = $candidate } | ConvertTo-Json -Compress
$execFile = Join-Path $env:TEMP "df-exec-$([guid]::NewGuid()).json"
[System.IO.File]::WriteAllText($execFile, $execBody, [System.Text.UTF8Encoding]::new($false))
$arrowFile = Join-Path $env:TEMP "preview-$([guid]::NewGuid()).arrow"
try {
  az rest --method post --resource $resource `
    --url "$resource/v1/workspaces/$wsId/dataflows/$dfId/executeQuery" `
    --headers 'Content-Type=application/json' --body "@$execFile" --output-file $arrowFile | Out-Null
} finally { Remove-Item -Path $execFile -ErrorAction SilentlyContinue }
$arrowText = [System.IO.File]::ReadAllText($arrowFile, [System.Text.Encoding]::UTF8)
if ($arrowText -match '\{"Error":') {
  $i = $arrowText.IndexOf('{"Error":')
  throw "Preview error: $($arrowText.Substring($i, [Math]::Min(400, $arrowText.Length - $i)))"
}
Remove-Item $arrowFile
Write-Host 'Preview OK'

# ============== Step 4: Persist validated mashup ==============
# Strip the Table.FirstN preview cap so the saved mashup returns all rows.
# Reuses $queryMeta, $platform, $enc from Step 1; same Invoke-WebRequest + LRO branch
# as Step 2's bootstrap save. Skipping this step leaves the bootstrap (full-row) mashup
# in place — fine for this Northwind smoke test, but in real use you'd never preview a
# different candidate than the one you save.
$finalMashup = @"
section Section1;
shared Customers = let
    Source = OData.Feed("$sourceUrl", null, [Implementation="2.0"]),
    Customers_table = Source{[Name="Customers",Signature="table"]}[Data],
    Selected = Table.SelectColumns(Customers_table, {"CustomerID","CompanyName","Country","City"})
in
    Selected;
"@
$saveBody = @{ definition = @{ parts = @(
    @{ path = 'mashup.pq';          payload = [Convert]::ToBase64String($enc.GetBytes($finalMashup)); payloadType = 'InlineBase64' }
    @{ path = 'queryMetadata.json'; payload = [Convert]::ToBase64String($enc.GetBytes($queryMeta));   payloadType = 'InlineBase64' }
    @{ path = '.platform';          payload = [Convert]::ToBase64String($enc.GetBytes($platform));    payloadType = 'InlineBase64' }
) } } | ConvertTo-Json -Depth 8 -Compress
$saveFile = Join-Path $env:TEMP "df-save-$([guid]::NewGuid()).json"
[System.IO.File]::WriteAllText($saveFile, $saveBody, [System.Text.UTF8Encoding]::new($false))
try {
  $token = az account get-access-token --resource $resource --query accessToken -o tsv
  $s = Invoke-WebRequest -Method POST -UseBasicParsing `
    -Uri "$resource/v1/workspaces/$wsId/dataflows/$dfId/updateDefinition" `
    -Headers @{ Authorization = "Bearer $token"; 'Content-Type' = 'application/json' } `
    -InFile $saveFile
} finally { Remove-Item -Path $saveFile -ErrorAction SilentlyContinue }
if ($s.StatusCode -eq 202) {
  $loc = $s.Headers['Location']; if ($loc -is [array]) { $loc = $loc[0] }
  do {
    Start-Sleep -Seconds 5
    $op = az rest --method get --resource $resource --url $loc | ConvertFrom-Json
  } until ($op.status -in 'Succeeded','Failed','Cancelled')
  if ($op.status -ne 'Succeeded') { throw "Final save $($op.status)" }
}
Write-Host 'Final save complete'

# ============== Step 5: Trigger refresh + poll job-instance enum ==============
$token = az account get-access-token --resource $resource --query accessToken -o tsv
$r = Invoke-WebRequest -Method POST -UseBasicParsing `
  -Uri "$resource/v1/workspaces/$wsId/dataflows/$dfId/jobs/instances?jobType=Refresh" `
  -Headers @{ Authorization = "Bearer $token"; 'Content-Length' = '0' }
$refreshLoc = $r.Headers['Location']; if ($refreshLoc -is [array]) { $refreshLoc = $refreshLoc[0] }

# Note: refresh poll uses the JOB-INSTANCE enum: terminal-success = "Completed" (NOT "Succeeded").
while ($true) {
  $status = az rest --method get --url $refreshLoc --resource $resource --query 'status' -o tsv
  Write-Host "Refresh status: $status"
  if ($status -in 'Completed','Failed','Cancelled') { break }
  Start-Sleep -Seconds 10
}
if ($status -ne 'Completed') { throw "Refresh $status (expected Completed)" }
Write-Host 'E2E smoke passed.'
```

### Bash  E2E Smoke Test

The bash variant is structurally identical. Reuse the LRO and refresh-poll patterns from earlier sections:

- Create:  Bash Templates  `Create Dataflow with Definition`
- Bootstrap save and final save:  Bash  Read-Modify-Write Dataflow Definition (LRO-aware version)
- Preview:  Mashup Preview (`executeQuery` + Arrow `{"Error":"..."}` detection)
- Refresh:  Bash  Trigger Dataflow Refresh and Poll (terminal-success = `Completed`)
