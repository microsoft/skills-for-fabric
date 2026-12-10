<!-- Mode reference for the `ontology-cli` skill. Loaded on demand from `skills/ontology-cli/SKILL.md` when the request matches the `authoring` mode. -->

> **CRITICAL NOTES**
> 1. Ontology is **preview**. The item type value is `Ontology`. Features and wire format may change; validate against the current docs before production use.
> 2. **This authoring mode is legacy V1-only.** Its `EntityTypes/.../definition.json` tree cannot create or upgrade the TMDL-backed new Ontology experience (V2). V2 creation, conversion, and upgrade must happen outside this skill.
> 3. To find the workspace details (including its ID) from workspace name: list all workspaces and use JMESPath filtering.
> 4. To find the item details (including its ID) from workspace ID, item type (`Ontology`), and item name: list all items of that type in that workspace and use JMESPath filtering.
> 5. Authoring a relationship type requires **two distinct entity types** that already exist in the ontology. The `source.entityTypeId` and `target.entityTypeId` values are the **entity type IDs you assigned**, not item IDs.
> 6. Data bindings reference a source table by `workspaceId`, `itemId`, `sourceTableName`, and — for lakehouse sources — `sourceSchema`. Lakehouse (`LakehouseTable`) sources carry the lakehouse item ID; Eventhouse (`KustoTable`) sources carry the **Eventhouse item ID** plus `clusterUri` and `databaseName`. Key column(s) on the source side must match the entity type's key property(ies). Eventhouse sources are `TimeSeries`-only; the static (`NonTimeSeries`) binding must come from a lakehouse.

# ontology-cli authoring mode — Legacy V1 Ontology Authoring via CLI

This mode creates and mutates the legacy V1 JSON definition tree. It does not author, recreate,
convert, or upgrade a new-experience (V2) Ontology. If the user asks for V2 creation or migration,
state that the operation is outside this CLI authoring flow and stop before any write.

## Table of Contents

| Task | Reference | Notes |
|---|---|---|
| Finding Workspaces and Items in Fabric | [COMMON-CLI.md § Finding Workspaces and Items in Fabric](../../../common/COMMON-CLI.md#finding-workspaces-and-items-in-fabric) | **Mandatory** — resolve workspace/item IDs before authoring |
| Fabric Topology & Key Concepts | [COMMON-CORE.md § Fabric Topology & Key Concepts](../../../common/COMMON-CORE.md#fabric-topology--key-concepts) | Workspace → Item hierarchy |
| Authentication & Token Acquisition | [COMMON-CORE.md § Authentication & Token Acquisition](../../../common/COMMON-CORE.md#authentication--token-acquisition) | Use `https://api.fabric.microsoft.com` audience for control plane |
| Core Control-Plane REST APIs | [COMMON-CORE.md § Core Control-Plane REST APIs](../../../common/COMMON-CORE.md#core-control-plane-rest-apis) | Create Item, Get/Update Item Definition |
| Long-Running Operations (LRO) | [COMMON-CORE.md § Long-Running Operations (LRO)](../../../common/COMMON-CORE.md#long-running-operations-lro) | Item create/update returns an LRO |
| Rate Limiting & Throttling | [COMMON-CORE.md § Rate Limiting & Throttling](../../../common/COMMON-CORE.md#rate-limiting--throttling) | |
| Authentication Recipes | [COMMON-CLI.md § Authentication Recipes](../../../common/COMMON-CLI.md#authentication-recipes) | `az login`; token acquisition |
| Fabric Control-Plane API via `az rest` | [COMMON-CLI.md § Fabric Control-Plane API via az rest](../../../common/COMMON-CLI.md#fabric-control-plane-api-via-az-rest) | **Always** pass `--resource https://api.fabric.microsoft.com` |
| Long-Running Operations (LRO) Pattern | [COMMON-CLI-recipes.md § Long-Running Operations (LRO) Pattern](../../../common/COMMON-CLI-recipes.md#long-running-operations-lro-pattern) | For Ontology create/update, poll `/v1/operations/{x-ms-operation-id}` on the Fabric host — see [LRO Header Capture](#lro-header-capture-with-az-rest) |
| Gotchas & Troubleshooting (CLI-Specific) | [COMMON-CLI.md § Gotchas & Troubleshooting (CLI-Specific)](../../../common/COMMON-CLI.md#gotchas--troubleshooting-cli-specific) | Token audience, shell escaping |
| `az rest` Template | [COMMON-CLI-quick-reference.md § `az rest` Template](../../../common/COMMON-CLI-quick-reference.md#az-rest-template) | |
| Definition Envelope (parts, payloadType) | [ITEM-DEFINITIONS-CORE.md § Definition Envelope](../../../common/ITEM-DEFINITIONS-CORE.md#definition-envelope) | `InlineBase64` parts pattern used for Ontology |
| Ontology Definition Reference | [ONTOLOGY-AUTHORING-CORE.md § Definition Tree](authoring/ONTOLOGY-AUTHORING-CORE.md#definition-tree) | Authoritative file/folder layout for the ontology item |
| EntityType & EntityTypeProperty schema | [ONTOLOGY-AUTHORING-CORE.md § EntityType file](authoring/ONTOLOGY-AUTHORING-CORE.md#entitytype-file--entitytypesiddefinitionjson) | Allowed `valueType` values, key constraints, name regex |
| DataBinding schema + source-type mapping | [ONTOLOGY-AUTHORING-CORE.md § DataBinding file](authoring/ONTOLOGY-AUTHORING-CORE.md#databinding-file--entitytypesiddatabindingsguidjson) | Lakehouse & Eventhouse shapes; value-type mapping; binding rules |
| RelationshipType + Contextualization schema | [ONTOLOGY-AUTHORING-CORE.md § RelationshipType file](authoring/ONTOLOGY-AUTHORING-CORE.md#relationshiptype-file--relationshiptypesiddefinitionjson) | Source/target constraints, link table requirements |
| Ontology Concepts | [Ontology Item Concepts](authoring-ontology-item-concepts.md#ontology-item-concepts) | Entity types, properties, bindings, relationship types |
| Tool Stack | [Tool Stack](authoring-ontology-item-concepts.md#tool-stack) | |
| Connection | [Connection](#connection) | Discover workspace, lakehouse, ontology IDs |
| Authoring Scope | [Authoring Scope](#authoring-scope) | Supported operations at a glance |
| Authoring Mechanics (full reference) | [authoring-mechanics.md](authoring/authoring-mechanics.md) | Envelope, IDs, create, entity types, bindings, relationships, update, verify |
| Worked Examples | [examples.md](authoring/examples.md) | End-to-end bash recipes (create → bind → relationship → timeseries) |
| Preview & Confirm (mandatory before LRO write) | [preview-and-confirm.md](authoring/preview-and-confirm.md) | ASCII proposal (greenfield) / change-set diff (brownfield) |
| Script Templates | [definition-script-templates.md](authoring/definition-script-templates.md) | Bash / PowerShell fetch-mutate-send scaffolds |
| Must / Prefer / Avoid / Troubleshooting | [Must / Prefer / Avoid / Troubleshooting](#must--prefer--avoid--troubleshooting) | LLM decision rules |
| Agentic Workflows | [Agentic Workflows](#agentic-workflows) | Exploration-before-authoring, script generation |
| Agent Integration Notes | [Agent Integration Notes](#agent-integration-notes) | How this skill composes with agents / other skills |

---

## Detail sections (moved)

One read: [authoring-ontology-item-concepts.md](authoring-ontology-item-concepts.md) — Ontology Item Concepts, Tool Stack, Eventhouse / KQL Database (binding identity preflight), Schema Discovery, PowerShell request files and readback, Authoring Reference.

## Connection

Ontology authoring targets the Fabric control plane. Before composing the definition you need: `WS_ID` (workspace), `LH_ID` (lakehouse item ID for static + lakehouse-timeseries bindings), and — for Eventhouse-backed timeseries — the Eventhouse item ID, KQL cluster URI, and KQL database name.

- Sign in + acquire the Fabric control-plane token → [COMMON-CLI.md § Authentication Recipes](../../../common/COMMON-CLI.md#authentication-recipes) (always `--resource https://api.fabric.microsoft.com`).
- Resolve workspace, folder, lakehouse, and ontology item IDs by `displayName` → [COMMON-CLI.md § Finding Workspaces and Items in Fabric](../../../common/COMMON-CLI.md#finding-workspaces-and-items-in-fabric) (covers pagination + JMESPath filtering).
- Generic `az rest` invocation template → [COMMON-CLI.md § Fabric Control-Plane API via az rest](../../../common/COMMON-CLI.md#fabric-control-plane-api-via-az-rest).

The Ontology-specific resolution gotchas (folder GUID vs. portal numeric ID, Eventhouse ID field mapping, schema discovery for bindings, LRO header capture on the preview redirect host) follow.

### Folder (Ontology-specific gotcha)

The `folderId` field on the Ontology create payload requires the **folder GUID** — not the numeric `subfolderId` shown in portal URLs. Passing the portal number fails with `400 InvalidParameter … cannot convert "<numeric>" to Guid … Path 'folderId'`. Resolve the GUID by listing `GET /v1/workspaces/{WS_ID}/folders` (per [COMMON-CLI.md § Finding Workspaces and Items in Fabric](../../../common/COMMON-CLI.md#finding-workspaces-and-items-in-fabric)) and filter by `displayName`.

### LRO Header Capture with `az rest`

`az rest` does not expose response headers by default. Both `createItem` and `updateDefinition` return **202 Accepted** with an `x-ms-operation-id` header (and a `Location` header). Use `--verbose` and parse stderr to capture the operation id:

> **Prefer polling with `x-ms-operation-id` over the raw `Location` header for Ontology create/update.** The public [Fabric LRO contract](https://learn.microsoft.com/en-us/rest/api/fabric/articles/long-running-operation) supports polling either the `Location` header or `https://api.fabric.microsoft.com/v1/operations/{operationId}` (from `x-ms-operation-id`). In **current Ontology preview behavior**, observed `Location` values point at an `analysis.windows.net` redirect host (e.g. `https://df-…-redirect.analysis.windows.net/v1/operations/{id}`), not `api.fabric.microsoft.com`; polling that URL with `az rest --resource https://api.fabric.microsoft.com` re-authenticates against the wrong audience and fails with 401/403 — which hides the LRO status/error and leads to blind-retry loops. So capture `x-ms-operation-id` and poll `https://api.fabric.microsoft.com/v1/operations/{operationId}` (Fabric host, Fabric token). If you do follow `Location`, use the audience that URL requires.

Bash variant: [authoring-ontology-item-concepts.md § LRO capture — Bash](authoring-ontology-item-concepts.md#lro-capture--bash).

```powershell
# PowerShell — capture x-ms-operation-id from az rest --verbose stderr
$payloadPath = (Resolve-Path -LiteralPath 'envelope.json' -ErrorAction Stop).Path
$null = Get-Content -LiteralPath $payloadPath -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
$result = az rest --method POST `
  --resource "https://api.fabric.microsoft.com" `
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/items" `
  --headers "Content-Type=application/json" `
  --body "@$payloadPath" --verbose 2>&1
$opId = ($result | Select-String -Pattern "x-ms-operation-id': '([^']+)'" |
  ForEach-Object { $_.Matches[0].Groups[1].Value })

# Poll the Fabric operations endpoint (stays on api.fabric.microsoft.com)
do {
  Start-Sleep -Seconds 5
  $op = az rest --method GET `
    --url "https://api.fabric.microsoft.com/v1/operations/$opId" `
    --resource "https://api.fabric.microsoft.com" | ConvertFrom-Json
} while ($op.status -notin 'Succeeded','Failed','Cancelled')
if ($op.status -ne 'Succeeded') {
  # Read .error and FIX the payload — never blind-retry the same body.
  throw "createItem LRO $($op.status): $($op.error.errorCode) $($op.error.message)"
}
```

> **Important**: `createItem` returns 202 with **no response body** — `az rest` exits with code 0 and prints nothing. This is normal. After the operation reaches `Succeeded`, list items to capture the new item ID. If `status` is `Failed`, the `error` field names the cause (e.g. a malformed entity-type part) — fix the payload and submit a corrected request rather than re-sending the same body.
>
> **One confirmation authorizes one write attempt, including an attempt that returns HTTP 400.** Capture the complete verbose output from that call and inspect the captured variable for status and headers. If the operation ID is not parsed, do not repeat `createItem` or `updateDefinition` just to expose headers; inspect the original output, list/read back the target item, and report an ambiguous result if success still cannot be established. A retry requires a corrected preview and fresh confirmation, even when only the shell transport needs correction.

## Authoring Scope

Every operation targets legacy V1 item definitions only. Operation → REST call → parts table: [authoring-ontology-item-concepts.md § Authoring Scope table](authoring-ontology-item-concepts.md#authoring-scope-table).

> **Update Item Definition replaces the full tree of included parts.** Always fetch the current definition via `Get Item Definition`, mutate the parts locally, and resend the complete desired set.

---

## Must / Prefer / Avoid / Troubleshooting

### Must

- **Reject V2 creation, conversion, and upgrade requests** — this authoring surface emits the legacy V1 JSON definition tree and cannot produce the TMDL-backed new experience. Do not create another V1 item when the user needs V2.
- **Require explicit ontology context before routing here** — the prompt must ask to create or change an "ontology" (or reference an ontology item). Generic "Fabric IQ" prompts without ontology context are not ontology-authoring tasks; defer them to the matching skill. This keeps the shared "Fabric IQ" brand from over-triggering this skill.
- **Clarify before acting on ambiguous prompts** — never infer schema or bindings. If the user says "create an ontology for airline data" without naming entity types, their keys, or the lakehouse tables, ask what entities, what keys, and which lakehouse tables. Irreversible side-effects (replacing an ontology definition) require explicit user intent.
- **Resolve `WS_ID` and source item IDs before composing any binding** — hardcoded GUIDs are a top-3 failure mode. Lakehouse bindings need the lakehouse `itemId`; eventhouse bindings need the eventhouse `itemId`, cluster URI, and database name.
- **Fetch the current definition before any update** — `updateDefinition` replaces included parts wholesale. Merging with stale local state silently drops recent changes. Handle the LRO 202 on `getDefinition` (poll and retrieve via the operation's `result` endpoint).
- **Persist the `name → id` map** for entity types, relationship types, and properties in source control alongside the skill consumer's repo. Regenerating IDs on every run creates duplicates and breaks references.
- **Add the static (`NonTimeSeries`) binding before any timeseries binding** on an entity type — each entity type supports at most one static binding, and timeseries binding requires the static key property to already be populated.
- **Bind only to managed lakehouse tables** — external tables, lakehouses with OneLake security enabled, and delta tables with column mapping enabled are not supported.
- **Ensure property names are unique across `properties[]` and `timeseriesProperties[]`** within each entity type. When a lakehouse table and an Eventhouse table share a column name (e.g., `tenant_id`, `device_id`), rename the ontology timeseries property (e.g., `TsTenantId`) while keeping `sourceColumnName` pointing at the original column. Duplicate property names cause `ALMOperationImportFailed`.
- **Observed (preview): restrict entity keys (`entityIdParts`) to properties whose `valueType` is `String` or `BigInt`** — other value types have not been accepted as keys in current preview behavior. This restriction is not documented on public Microsoft Learn; verify against your tenant before relying on it.
- **Use forward slashes in all part paths** — `EntityTypes/{id}/definition.json`, never `EntityTypes\{id}\definition.json`. On Windows, `Join-Path` and `\` produce backslashes that the Fabric API rejects. Build paths with string interpolation: `"EntityTypes/$ET_ID/definition.json"`.
- **Verify permissions** — authoring requires at least `Contributor` on the workspace.
- **Treat the item type as `Ontology`** (not `OntologyPreview` or similar) in both the envelope's `type` and the `.platform` metadata.
- **Render a Preview & Confirm gate before every LRO write** — include the ASCII proposal (greenfield) or change-set diff vs. `getDefinition` (brownfield) in the **final assistant message**, then obtain explicit `yes` before calling `createItem` or `updateDefinition`. Tool output alone is not the preview. See [preview-and-confirm.md](authoring/preview-and-confirm.md). Anything other than `yes` means stop and revise; never partially apply.
- **Use the confirmed request file once and verify in the same PowerShell process** — follow [PowerShell request files and readback](authoring-ontology-item-concepts.md#powershell-request-files-and-readback); an HTTP failure still consumes that write authorization.

### Prefer

- **Building the definition tree on disk** (one JSON per logical part) and base64-encoding it into the staged envelope before preview. This keeps diffs reviewable without rebuilding the confirmed request.
- **Starting from a `getDefinition` dump** of an existing known-good ontology when onboarding, then mutating.
- **Lakehouse-first static binding; Eventhouse for time-series** — OneLake (lakehouse) is the only supported source for `NonTimeSeries` bindings. Use Eventhouse (`KustoTable`) for high-volume telemetry on `TimeSeries` bindings, or mirror/shortcut the data into a lakehouse table if the team prefers a single source kind.
- **Idempotent deploy scripts** — re-running the script with unchanged inputs should produce an unchanged ontology.
- **Scripted workflow over UI** when more than one entity type or environment is involved.
- **Triggering a manual graph-model refresh** after upstream data writes — new rows in bound sources are not visible in the preview experience until the ontology is refreshed.

### Avoid

- **Generating monolithic `.ps1` or `.sh` script files** — execute commands directly in the shell. Large generated scripts introduce escaping bugs, PowerShell parse errors, and are hard to debug when a single line fails. Build JSON with `jq -nc`, write to a temp file, and pass to `az rest --body @file`.
- **Hand-editing base64 payloads** — always decode, edit the JSON, then re-encode.
- **Reusing a property/entity/relationship ID** for a different concept.
- **Relying on relationship-name uniqueness outside the ontology scope** — today, relationship names appear to be unique within an ontology (observed behavior); collect the full set of desired relationship names up front so you can disambiguate with prefixes if needed. Confirm naming collisions with the consumer rather than guessing.
- **Embedding secrets, SAS tokens, or user tokens** in `.platform` or any part.
- **Creating relationship types before their source and target entity types exist in the parts list**.
- **Treating `Object` / JSON properties as fully queryable** — observed behavior today is that nested JSON bound to an `Object` property surfaces as an opaque payload rather than being addressable like a scalar. For nested payloads, keep the raw data in Eventhouse and bind only the addressable scalar fields. Verify with a `getDefinition` round-trip before promising downstream consumers a specific query shape.
- **Relying on "delete by omission"** — parts not included in the `updateDefinition` body are observed to be removed, but the skill should tell the user this is destructive and confirm before generating an envelope that drops parts.

### Troubleshooting

See [authoring-troubleshooting.md](authoring-troubleshooting.md).

## Agentic Workflows

See [authoring-troubleshooting.md](authoring-troubleshooting.md): Exploration Before Authoring; Script Generation Workflow.

## Examples

See [authoring-troubleshooting.md](authoring-troubleshooting.md).

## Agent Integration Notes

See [authoring-troubleshooting.md](authoring-troubleshooting.md).
