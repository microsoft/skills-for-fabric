# Complete dbt definitions: retrieve, edit, preserve

Read this before retrieving or updating a dbt definition. Use PowerShell 7 and
the functions below for both `dbt-authoring-cli` and `dbt-consumption-cli`.
Set `$SkillName` to the active skill's name.

`getDefinition` can return a synchronous definition or `202 Accepted`.
For `202`, follow `Location`, honor `Retry-After`, wait for `Succeeded`,
then follow the result `Location`. An operation-status response is **not**
the definition. HTTP errors, failed operations, missing result headers, and
timeouts must stop the workflow, never produce an empty definition.

Reference: [Fabric long-running operations](https://learn.microsoft.com/en-us/rest/api/fabric/articles/long-running-operation).

```powershell
function Invoke-DbtDefinitionRequest {
    param(
        [Parameter(Mandatory)][string]$Uri,
        [Parameter(Mandatory)][hashtable]$Headers,
        [ValidateSet('Get', 'Post')][string]$Method = 'Post',
        [string]$Body,
        [switch]$ExpectDefinition
    )

    $deadline = [DateTime]::UtcNow.AddMinutes(10)
    while ($true) {
        $target = [uri]$Uri
        if ($target.Scheme -ne 'https' -or $target.Host -ne 'api.fabric.microsoft.com' -or
            -not $target.IsDefaultPort -or $target.UserInfo) {
            throw 'Refusing to send Fabric credentials outside the public Fabric API host.'
        }
        if ([DateTime]::UtcNow -ge $deadline) {
            throw "Timed out waiting for dbt definition operation: $Uri"
        }
        $request = @{
            Uri = $Uri
            Method = $Method
            Headers = $Headers
            TimeoutSec = 60
            MaximumRedirection = 0
        }
        if ($Method -eq 'Post' -and $Body) {
            $request.Body = $Body
            $request.ContentType = 'application/json'
        }
        $response = Invoke-WebRequest @request
        $data = if ($response.Content) {
            $response.Content | ConvertFrom-Json
        } else { $null }
        if ($response.StatusCode -ne 202 -and $data -and $data.definition) {
            return $data
        }
        if ($data -and $data.status -in @('Failed', 'Cancelled', 'Canceled')) {
            throw ($data | ConvertTo-Json -Depth 100 -Compress)
        }
        $running = $response.StatusCode -eq 202 -or
            ($data -and $data.status -in @('NotStarted', 'Running', 'InProgress'))
        if (-not $running -and -not $ExpectDefinition) {
            if (-not $data -or $data.status -eq 'Succeeded') { return $data }
            throw "Unexpected operation response: $($response.Content)"
        }
        if (-not $running -and (-not $data -or $data.status -ne 'Succeeded')) {
            throw "Expected a complete definition, received: $($response.Content)"
        }
        $location = [string](@($response.Headers['Location'])[0])
        if ($location) {
            $Uri = $location
        } elseif (-not $running -or $Method -eq 'Post') {
            throw 'Definition operation did not provide the required Location header.'
        }
        $delay = 5
        $retryAfter = [string](@($response.Headers['Retry-After'])[0])
        if ($retryAfter) { $delay = [int]$retryAfter }
        if ($delay -lt 0 -or [DateTime]::UtcNow.AddSeconds($delay) -ge $deadline) {
            throw 'Retry-After exceeds the definition operation timeout.'
        }
        if ($running) { Start-Sleep -Seconds $delay }
        $Method = 'Get'
        $Body = $null
    }
}

function Get-DbtContentPart {
    param([Parameter(Mandatory)]$Definition)

    $parts = @($Definition.definition.parts | Where-Object {
        $_.path -in @('dbt-content.json', 'dbtjob-content.json')
    })
    if ($parts.Count -ne 1 -or $parts[0].payloadType -ne 'InlineBase64') {
        throw 'Expected exactly one supported InlineBase64 dbt content part.'
    }
    return $parts[0]
}

$SkillName = 'dbt-authoring-cli' # use dbt-consumption-cli when inspecting
$token = az account get-access-token --resource https://api.fabric.microsoft.com `
    --query accessToken --output tsv
if ($LASTEXITCODE -ne 0 -or -not $token) { throw 'Fabric token acquisition failed.' }
$headers = @{
    Authorization = "Bearer $token"
    'x-ms-fabric-skill' = $SkillName
}
$definitionUri = "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items/$JOB_ID"
$definition = Invoke-DbtDefinitionRequest -Uri "$definitionUri/getDefinition" `
    -Headers $headers -ExpectDefinition
$contentPart = Get-DbtContentPart -Definition $definition
$content = [Text.Encoding]::UTF8.GetString(
    [Convert]::FromBase64String($contentPart.payload)
) | ConvertFrom-Json
```

For inspection, present `$content` and `$definition.definition.parts.path`.
Stop here for read-only requests. Do not print the token or authorization header.

## Update without losing files

Only run after the user approves the target and intended changes. Modify
`$content` from the retrieved definition rather than rebuilding it from defaults.
This example changes the command and overlays a local project. Unchanged remote
models, macros, seeds, metadata, and unknown parts are retained. **Omission from
the local folder is not a deletion**; remove a remote part only with explicit
approval. Keep the retrieved content path, even when it is `dbtjob-content.json`.

```powershell
$content.command.operation = 'build'
$contentPart.payload = [Convert]::ToBase64String(
    [Text.Encoding]::UTF8.GetBytes(
        ($content | ConvertTo-Json -Depth 100 -Compress)
    )
)
$localRoot = (Resolve-Path -LiteralPath '.\dbt').Path
$parts = @($definition.definition.parts)
foreach ($file in Get-ChildItem -LiteralPath $localRoot -Recurse -File) {
    $relative = [IO.Path]::GetRelativePath($localRoot, $file.FullName).Replace('\', '/')
    if ($relative -match '(^|/)(target|logs|dbt_packages|\.git)/' -or
        $file.Name -in @('profiles.yml', 'profiles.yaml', '.env')) {
        continue
    }
    $path = "Code/dbt/$relative"
    $parts = @($parts | Where-Object { $_.path -cne $path })
    $parts += [pscustomobject]@{
        path = $path
        payload = [Convert]::ToBase64String([IO.File]::ReadAllBytes($file.FullName))
        payloadType = 'InlineBase64'
    }
}
$definition.definition.parts = $parts
$body = $definition | ConvertTo-Json -Depth 100 -Compress
# .platform is resubmitted unchanged; updateMetadata=true permits that part.
$null = Invoke-DbtDefinitionRequest -Uri "$definitionUri/updateDefinition?updateMetadata=true" `
    -Headers $headers -Body $body
$saved = Invoke-DbtDefinitionRequest -Uri "$definitionUri/getDefinition" `
    -Headers $headers -ExpectDefinition
foreach ($part in $parts) {
    $actual = @($saved.definition.parts | Where-Object { $_.path -ceq $part.path })
    if ($actual.Count -ne 1 -or $actual[0].payload -cne $part.payload) {
        throw "Definition readback mismatch: $($part.path)"
    }
}
```

Do not deploy generated `target/`, `logs/`, credentials, or an unrelated local
project. Confirm the intended local project and remote item before overlaying
files. A definition readback proves persistence, not that a dbt run succeeded.
