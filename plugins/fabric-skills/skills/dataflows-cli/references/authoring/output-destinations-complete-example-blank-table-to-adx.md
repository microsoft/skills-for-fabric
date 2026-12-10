# output-destinations: Complete Example: Blank Table to ADX, Troubleshooting

> **Read `references/authoring/output-destinations.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Complete Example: Blank Table to ADX](#complete-example-blank-table-to-adx)
- [Troubleshooting](#troubleshooting)

## Complete Example: Blank Table to ADX

**Prompt**: "Create a dataflow with a blank table that writes to an Azure Data Explorer destination."

**Prerequisites:** An ADX connection must already exist (OAuth2 connections require portal creation). The ADX database must be writable.

**PowerShell implementation:**

```powershell
# Prerequisites: az login, ADX connection pre-created in portal, database writable.
$WS_ID = "<workspaceId>"
$ADX_CLUSTER = "https://mycluster.northeurope.kusto.windows.net/"  # Must match connection path EXACTLY
$ADX_DB = "MyDatabase"
$DF_NAME = "my-adx-od-dataflow"
$RESOURCE = "https://api.fabric.microsoft.com"
$API = "$RESOURCE/v1"
$PBI_RESOURCE = "https://analysis.windows.net/powerbi/api"

# Step 1: Create empty dataflow
$createBody = @{ displayName = $DF_NAME } | ConvertTo-Json
$createFile = "$env:TEMP\df_create.json"
[IO.File]::WriteAllText($createFile, $createBody, [Text.UTF8Encoding]::new($false))
$dfResponse = az rest --method post --resource $RESOURCE `
  --url "$API/workspaces/$WS_ID/dataflows" --body "@$createFile" | ConvertFrom-Json
$DF_ID = $dfResponse.id
Remove-Item $createFile

# Step 2: Find existing ADX connection (must be pre-created in portal for OAuth2)
$ADX_CONN_ID = az rest --method get --resource $RESOURCE `
  --url "$API/connections" `
  --query "value[?connectionDetails.type=='AzureDataExplorer' && contains(connectionDetails.path, 'mycluster')] | [0].id" --output tsv

# Step 3: Resolve ClusterId
$ADX_CLUSTER_ID = az rest --method get --resource $PBI_RESOURCE `
  --url "https://api.powerbi.com/v2.0/myorg/me/gatewayClusterDatasources" `
  --query "value[?id=='$ADX_CONN_ID'] | [0].clusterId" --output tsv

# Step 4: Build definition
$mashupPq = @"
section Section1;

[DataDestinations = {[
  Definition = [Kind = "Reference", QueryName = "BlankTable_DataDestination", IsNewTarget = true],
  Settings = [Kind = "Automatic", TypeSettings = [Kind = "Table"]]
]}]
shared BlankTable = let
    Source = #table({"Name", "Value", "Timestamp"}, {{"TestRow", "123", "2024-01-01"}}),
    Typed = Table.TransformColumnTypes(Source, {{"Name", type text}, {"Value", type text}, {"Timestamp", type text}})
in
    Typed;

shared BlankTable_DataDestination = let
    Source = AzureDataExplorer.Contents("$ADX_CLUSTER", "$ADX_DB", null, [CreateNavigationProperties = false]),
    Table = Source{[Name = "BlankTable"]}?[Data]?
in
    Table;
"@

$queryMetadataJson = @"
{
  "formatVersion": "202502",
  "computeEngineSettings": {},
  "name": "$DF_NAME",
  "allowNativeQueries": false,
  "queriesMetadata": {
    "BlankTable": {
      "queryName": "BlankTable",
      "queryId": "$([guid]::NewGuid().ToString())",
      "loadEnabled": true
    },
    "BlankTable_DataDestination": {
      "queryName": "BlankTable_DataDestination",
      "queryId": "$([guid]::NewGuid().ToString())",
      "isHidden": true,
      "loadEnabled": false
    }
  },
  "connections": [
    {
      "connectionId": "{\"ClusterId\": \"$ADX_CLUSTER_ID\", \"DatasourceId\": \"$ADX_CONN_ID\"}",
      "kind": "AzureDataExplorer",
      "path": "$ADX_CLUSTER"
    }
  ]
}
"@

# Get existing .platform
$defResult = az rest --method post --resource $RESOURCE `
  --url "$API/workspaces/$WS_ID/dataflows/$DF_ID/getDefinition" `
  --headers "Content-Length=0" | ConvertFrom-Json
$platformB64 = ($defResult.definition.parts | Where-Object { $_.path -eq ".platform" }).payload

$mashupB64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($mashupPq))
$qmB64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($queryMetadataJson))

# Step 5: Save definition
$updateBody = @"
{
  "definition": {
    "parts": [
      {"path": "mashup.pq", "payload": "$mashupB64", "payloadType": "InlineBase64"},
      {"path": "queryMetadata.json", "payload": "$qmB64", "payloadType": "InlineBase64"},
      {"path": ".platform", "payload": "$platformB64", "payloadType": "InlineBase64"}
    ]
  }
}
"@
$updateFile = "$env:TEMP\df_update.json"
[IO.File]::WriteAllText($updateFile, $updateBody, [Text.UTF8Encoding]::new($false))
az rest --method post --resource $RESOURCE `
  --url "$API/workspaces/$WS_ID/dataflows/$DF_ID/updateDefinition" `
  --headers "Content-Type=application/json" --body "@$updateFile"
Remove-Item $updateFile

# Step 6: Verify connections persisted
$verifyResult = az rest --method post --resource $RESOURCE `
  --url "$API/workspaces/$WS_ID/dataflows/$DF_ID/getDefinition" `
  --headers "Content-Length=0" | ConvertFrom-Json
$qmVerify = [Text.Encoding]::UTF8.GetString(
  [Convert]::FromBase64String(
    ($verifyResult.definition.parts | Where-Object { $_.path -eq "queryMetadata.json" }).payload
  )) | ConvertFrom-Json
if ($qmVerify.connections.Count -gt 0) { Write-Host "OK: connections persisted." }
else { Write-Error "FAIL: connections missing after updateDefinition." }

# Step 7: Refresh with ApplyChangesIfNeeded
$refreshBody = '{"executionData":{"executeOption":"ApplyChangesIfNeeded"}}'
$refreshFile = "$env:TEMP\df_refresh.json"
[IO.File]::WriteAllText($refreshFile, $refreshBody, [Text.UTF8Encoding]::new($false))
az rest --method post --resource $RESOURCE `
  --url "$API/workspaces/$WS_ID/dataflows/$DF_ID/jobs/instances?jobType=Refresh" `
  --body "@$refreshFile"
Remove-Item $refreshFile

Write-Host "Refresh triggered. Table 'BlankTable' will be created in ADX database $ADX_DB."
```

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `ModelBuilderOutputDestinationInvalidOutputDestinationConfiguration: Destination query should have loadEnabled set to false` | Destination query missing `loadEnabled: false` in queryMetadata | Add `"loadEnabled": false` to the `_DataDestination` entry in `queriesMetadata` |
| `DestinationColumnNotFound` | Using `Settings.Kind = "Manual"` for a new table | Switch to `"Automatic"` — manual mode validates against a table that does not exist yet |
| "The key didn't match any rows in the table" | Destination query uses `[Data]` instead of `?[Data]?` | Add null-safe `?` operators to the final navigation steps |
| Refresh fails with generic "Job instance failed without detail error" | Multiple possible causes: expired OAuth, wrong connection, draft not published | Verify connection via `GET /v1/connections/{id}`; ensure `ApplyChangesIfNeeded`; retry after 30s |
| `IsNewTarget = false` fails on first refresh | API-created dataflow annotations not yet published | Always use `IsNewTarget = true` for API-created dataflows |
| Table not created after successful refresh | Source query `loadEnabled` not set or stripped | Verify source query produces data via `executeQuery` before refresh |
| `Required property 'queryName' not found` on updateDefinition | queryMetadata entries missing `queryName` field | Add `"queryName": "<name>"` to each entry in `queriesMetadata` |
| `A query with a data destination has only columns whose types are not supported by the destination` | Source query produces untyped (`Any`) columns | Add `Table.TransformColumnTypes(Source, {{"Col", type text}, ...})` to cast all columns to supported types (text, Int64.Type, number, logical, datetime, etc.) |
| `ActionUserFailure: Data source credentials are missing or invalid` (error code 999999) | M code URL does not exactly match the connection's registered `path` | Ensure the URL in the M code (including trailing slash) matches `connectionDetails.path` from `GET /v1/connections/{id}` |
| `The CredentialType input is not supported for this API` on `POST /v1/connections` | Attempting to create an OAuth2 connection via API | OAuth2 connections require the Fabric portal (interactive browser consent). Use ServicePrincipal or WorkspaceIdentity for API-creatable connections |
| ADX table not created after refresh success | Table name in destination query `{[Name = "X"]}` does not match source query name | Ensure `Name` value matches the source query's `shared` name exactly |
| `EntityUserFailure` with relative references (`workspaceId = "."` or `warehouseName`) | Name-based and relative navigation keys not supported for API-created dataflows | Always use GUID-based keys: `workspaceId = "<guid>"`, `warehouseId = "<guid>"`, `lakehouseId = "<guid>"` |
| `EntityUserFailure` on Warehouse/SQL destination | Stale connection credentials or wrong connection type (gateway vs cloud) | Verify connection is `ShareableCloud` or `PersonalCloud` type (not `OnPremisesGateway`); check credentials in portal |
