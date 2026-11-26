$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$definitionDoc = Get-Content -LiteralPath "$root\skills\dbt-authoring-cli\references\definition-workflow.md" -Raw
$definitionCode = [regex]::Match($definitionDoc, '```powershell\r?\n(.*?)\r?\n```', 'Singleline').Groups[1].Value
$functions = $definitionCode.Substring(0, $definitionCode.IndexOf('$SkillName ='))
. ([scriptblock]::Create($functions))
$runDoc = Get-Content -LiteralPath "$root\skills\dbt-consumption-cli\SKILL.md" -Raw
$runCode = [regex]::Match($runDoc, 'function Invoke-DbtJobRun \{.*?(?=\r?\n\$result =)', 'Singleline').Value
. ([scriptblock]::Create($runCode))

$script:responses = [Collections.Generic.Queue[object]]::new()
$script:requests = [Collections.Generic.List[object]]::new()
function Invoke-WebRequest {
    param($Uri, $Method, $Headers, $TimeoutSec, $MaximumRedirection, $Body, $ContentType)
    $script:requests.Add([pscustomobject]@{ Uri = $Uri; Method = $Method; Headers = $Headers; Body = $Body })
    if (-not $script:responses.Count) { throw 'Unexpected extra HTTP request.' }
    return $script:responses.Dequeue()
}
function Start-Sleep { param($Seconds) }
function Queue-Response {
    param([int]$StatusCode, [string]$Content, [hashtable]$Headers = @{})
    $script:responses.Enqueue([pscustomobject]@{
        StatusCode = $StatusCode
        Content = $Content
        Headers = $Headers
    })
}
function Assert-Throws {
    param([scriptblock]$Action, [string]$Pattern)
    try { & $Action } catch {
        if ($_.Exception.Message -notmatch $Pattern) { throw }
        return
    }
    throw "Expected failure matching: $Pattern"
}

$headers = @{ Authorization = 'Bearer test'; 'x-ms-fabric-skill' = 'dbt-authoring-cli' }
$uri = 'https://api.fabric.microsoft.com/v1/workspaces/ws/items/job/getDefinition'
$config = '{"project":{"projectType":"OneLake"},"command":{"operation":"run","arguments":{"threads":4}}}'
$configPayload = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($config))
foreach ($path in @('dbt-content.json', 'dbtjob-content.json')) {
    $source = @{ definition = @{ parts = @(
        @{ path = $path; payload = $configPayload; payloadType = 'InlineBase64' }
        @{ path = 'Code/dbt/models/remote_only.sql'; payload = 'c2VsZWN0IDE='; payloadType = 'InlineBase64' }
        @{ path = 'custom-part.json'; payload = 'e30='; payloadType = 'InlineBase64' }
        @{ path = '.platform'; payload = 'e30='; payloadType = 'InlineBase64' }
    ) } } | ConvertTo-Json -Depth 100 -Compress
    Queue-Response 200 $source
    $definition = Invoke-DbtDefinitionRequest -Uri $uri -Headers $headers -ExpectDefinition
    $part = Get-DbtContentPart $definition
    if ($part.path -ne $path) { throw 'Content path was not preserved.' }
}
Queue-Response 202 '' @{ Location = @('https://api.fabric.microsoft.com/v1/operations/op'); 'Retry-After' = @('0') }
Queue-Response 200 '{"status":"Running"}'
Queue-Response 200 '{"status":"Succeeded"}' @{ Location = @('https://api.fabric.microsoft.com/v1/operations/op/result') }
Queue-Response 200 $source
$definition = Invoke-DbtDefinitionRequest -Uri $uri -Headers $headers -ExpectDefinition
if (-not $definition.definition.parts) { throw 'LRO result was not retrieved.' }
if ($script:requests[-1].Uri -notlike '*/result') { throw 'Decoded operation state instead of result.' }

Queue-Response 200 '{"status":"Succeeded"}'
Assert-Throws { Invoke-DbtDefinitionRequest -Uri $uri -Headers $headers -ExpectDefinition } 'Location'
Queue-Response 200 '{"status":"Failed","error":{"message":"test failure"}}'
Assert-Throws { Invoke-DbtDefinitionRequest -Uri $uri -Headers $headers -ExpectDefinition } 'test failure'
Queue-Response 202 '' @{ Location = @('https://example.invalid/result') }
Assert-Throws { Invoke-DbtDefinitionRequest -Uri $uri -Headers $headers -ExpectDefinition } 'outside'
$ambiguous = @{ definition = @{ parts = @(
    @{ path = 'dbt-content.json'; payloadType = 'InlineBase64' }
    @{ path = 'dbtjob-content.json'; payloadType = 'InlineBase64' }
) } }
Assert-Throws { Get-DbtContentPart $ambiguous } 'exactly one'

$temp = Join-Path $PSScriptRoot ("dbt-example-fixture-" + [guid]::NewGuid())
$null = New-Item -ItemType Directory -Path "$temp\dbt\models", "$temp\dbt\target"
try {
    [IO.File]::WriteAllText("$temp\dbt\models\local.sql", 'select 2')
    [IO.File]::WriteAllText("$temp\dbt\target\compiled.sql", 'select 99')
    [IO.File]::WriteAllText("$temp\dbt\profiles.yml", 'do-not-deploy')
    $contentPart = Get-DbtContentPart $definition
    $content = $config | ConvertFrom-Json
    $definitionUri = 'https://api.fabric.microsoft.com/v1/workspaces/ws/items/job'
    $updateCode = [regex]::Matches($definitionDoc, '```powershell\r?\n(.*?)\r?\n```', 'Singleline')[1].Groups[1].Value
    $submission = $updateCode.Substring(0, $updateCode.IndexOf('$null = Invoke-DbtDefinitionRequest'))
    Push-Location $temp
    try { . ([scriptblock]::Create($submission)) } finally { Pop-Location }
    $proposed = $body | ConvertFrom-Json
    foreach ($path in @('dbtjob-content.json', 'Code/dbt/models/remote_only.sql', 'custom-part.json', '.platform', 'Code/dbt/models/local.sql')) {
        if ($path -notin $proposed.definition.parts.path) { throw "Lost part: $path" }
    }
    if ($proposed.definition.parts.path -match 'target/|profiles.yml') { throw 'Deployed generated files or credentials.' }
    $decoded = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($contentPart.payload)) | ConvertFrom-Json
    if ($decoded.command.operation -ne 'build') { throw 'Command update did not land in payload.' }
    Queue-Response 200 '{"status":"Succeeded"}'
    Queue-Response 200 $body
    . ([scriptblock]::Create($updateCode.Substring($updateCode.IndexOf('$null = Invoke-DbtDefinitionRequest'))))
    if ($script:requests[-2].Uri -notlike '*updateMetadata=true') { throw 'Platform update contract missing.' }
} finally {
    Remove-Item -LiteralPath "$temp\dbt\models\local.sql", "$temp\dbt\target\compiled.sql", "$temp\dbt\profiles.yml"
    Remove-Item -LiteralPath "$temp\dbt\models", "$temp\dbt\target", "$temp\dbt", $temp
}

$runUri = 'https://api.fabric.microsoft.com/v1/workspaces/ws/dataBuildToolJobs/job/jobs/execute/instances/run'
Queue-Response 202 '' @{ Location = @($runUri); 'Retry-After' = @('0') }
Queue-Response 200 '{"id":"run","status":"InProgress"}'
Queue-Response 200 '{"id":"run","status":"Completed"}'
$result = Invoke-DbtJobRun -WorkspaceId ws -JobId job -Headers $headers
if ($result.status -ne 'Completed') { throw 'Run did not complete.' }
foreach ($status in @('Failed', 'Cancelled', 'Deduped')) {
    Queue-Response 202 '' @{ Location = @($runUri) }
    Queue-Response 200 "{`"status`":`"$status`",`"failureReason`":{`"message`":`"test`"}}"
    Assert-Throws { Invoke-DbtJobRun -WorkspaceId ws -JobId job -Headers $headers } $status
}
Queue-Response 202 '' @{ Location = @('https://example.invalid/run') }
Assert-Throws { Invoke-DbtJobRun -WorkspaceId ws -JobId job -Headers $headers } 'non-Fabric'
if ($script:responses.Count) { throw 'Unconsumed HTTP fixture responses.' }
'PASS: synchronous/LRO definitions, content names, failure handling, remote part preservation, artifact exclusion, update readback and job monitoring.'
