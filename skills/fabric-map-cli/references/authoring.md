# Fabric Map authoring

Use for Map creation, configuration and deletion. Read `styling.md` for
visual/camera settings and the relevant data source adapter for discovery,
validation or additional definition parts.

## Contents

- [Requirements](#requirements)
- [Execution guidelines](#execution-guidelines)
- [Resolve workspace and Map](#resolve-workspace-and-map)
- [Schema resolution](#schema-resolution)
- [Map operations](#map-operations)
- [Verification and reporting](#verification-and-reporting)
- [References](#references)

## Requirements

| Operation | Required inputs / references |
|---|---|
| Create | Workspace and a new display name. For data layers, identify the existing sources and what to show. Include any requested visual settings. |
| Edit / delete | Workspace and existing Map identity; the intended value for each requested change. |
| Add / change map data | Identified data sources and their adapters. If the goal requires data but the source is unknown, clarify before creation; do not substitute a blank Map. |
| Metadata / basemap edit | No data source adapter required. |
| Variable-backed data source | `authoring/variables.md` and the resolved data source's adapter. |

Use the request, prior context and verified configuration to resolve inputs.
Before supplying a definition, validate affected sources through their adapters,
then assemble and validate the full definition against the selected schema.
Preserve an existing Map's schema unless migration is explicitly requested.

Use existing authorized data sources. For missing prerequisites, guide user
setup and wait before the affected Map write. Do not provision prerequisites,
delegate provisioning or create/modify source data.

### Focused clarification

Source adapters describe what to verify, not what to ask the user.

- Discover details from context, existing definitions and scoped read-only
  metadata.
- Ask only for the next blocking value or unresolved choice. Combine related
  questions and offer verified names, not internal IDs.
- On creation, omit optional styling/refresh settings where permitted; use
  documented geometry-compatible defaults for required rendering choices.
  Ask if a required choice has no verified default. Preserve settings on edits.
- Access failures, incompatible data and missing bindings remain blockers;
  clarification does not replace permission or compatibility checks.

## Execution guidelines

Batch work by phase, applying [Response handling](#response-handling) from the
first create or definition request:

1. Authenticate without printing tokens, paginate discovery and group independent
   metadata checks. For edits, save an immutable definition baseline.
2. For definition writes, download the selected schema and inspect its contracts
   locally; skip this for metadata-only requests.
3. Assemble or minimally patch and validate in one local pass. Reuse the exact
   query's column metadata and rows; requery only if data may have changed.
4. Keep preflight and writes separately observable; recheck edit baselines
   immediately before writing.

Complete each create or definition request -- submission, LRO, result retrieval
and decoding all parts -- in one bounded tool execution. For writes, include
saved readback and comparison. Return compact status, IDs, verification and file
paths, not intermediate status or part listings.
Preserve failure, timeout and host-validation checks; batching never authorizes
resubmitting a write.

Reuse schemas, validators and staged files across turns. After verified success,
clean up only workflow-owned files, retaining edit baselines. Do not print full
schemas or Base64 payloads.

## Resolve workspace and Map

Use Azure CLI authentication with audience `https://api.fabric.microsoft.com`.
All examples use `$base = "https://api.fabric.microsoft.com/v1"` and the
`x-ms-fabric-skill: fabric-map-cli` header.

| Lookup | Endpoint |
|---|---|
| Workspace by name | `GET /v1/workspaces` |
| Verify workspace ID | `GET /v1/workspaces/{workspaceId}` |
| Map by name | `GET /v1/workspaces/{workspaceId}/maps` |
| Verify Map ID / read metadata | `GET /v1/workspaces/{workspaceId}/maps/{mapId}` |

- Paginate with URL-encoded `continuationToken` on the same endpoint, retaining
  filters. Otherwise resolve `continuationUri`; keep regional `/v1/` paths and
  queries on the public Fabric origin, never an unvalidated host.
- Exact-match names after all pages: zero means not found; multiple require
  selection. Never guess IDs, choose the first match or overwrite on creation.
  Output only the resolved target's metadata or ambiguity candidates, not the
  full workspace or Map name lists.
- Optional Map folder filters: `rootFolderId`, `recursive`. Guard absent and
  null continuation properties under PowerShell strict mode.

## Schema resolution

| Contract decision | Rule |
|---|---|
| Creation without a definition | The service selects the default schema and basemap. No client-side schema discovery, validation or encoding is needed; report the saved schema during readback. |
| Metadata update / delete / list | No schema discovery required. |
| Whole definition | Use one selected Map schema and its referenced contracts for every property, data-source entry and layer/icon link. Never borrow fields or formats from another version. |
| Existing definition | Retrieve and validate against its declared `$schema`; preserve it unless migration is explicitly requested. If that schema cannot express the requested change, explain the limitation and ask about migration before writing. |
| Schema migration | Requires user approval, target-contract review and full validation while preserving unrelated content. Changing `$schema` alone is not a migration. |
| Validator | Validate the downloaded schema and complete Map definition using the schema's own `$schema` dialect and format checking, not the Map version. Resolve all transitive references; reject unsupported dialects without fallback. |

For client-authored creation or requested migration, resolve the requested or
latest published schema from the
[Map schema directory on main](https://github.com/microsoft/json-schemas/tree/main/fabric/item/map/definition)
and read applicable repository/directory instructions; never reuse a remembered
version or example URL.

Select the highest stable numeric `major.minor.patch` directory, or verify the
user's requested directory. Never invent versions or probe incremented URLs.
Resolve its published developer.microsoft.com schema, not a GitHub page/raw URL.
A `main` entry can precede live publication: download the complete JSON Schema;
a preview or directory listing is insufficient. Retrieve transitive references
only over HTTPS from `developer.microsoft.com/json-schemas/`; reject other
origins. Reuse downloaded schemas and compiled validators across follow-up turns.

Stop before mutation if discovery, publication, retrieval or validation fails;
do not fall back to another version or retry a rejected write with another
schema. Use one resolved schema through assembly, submission and readback.

## Map operations

Follow COMMON-CORE control-plane, LRO and throttling rules. Use the
ITEM-DEFINITIONS-CORE definition envelope and COMMON-CLI body-file guidance;
these references and authentication are indexed in `SKILL.md`.

| Operation | Method and path | Body |
|---|---|---|
| Create | `POST /v1/workspaces/{workspaceId}/maps` | `displayName`; optional `description` and `definition` |
| Get metadata | `GET /v1/workspaces/{workspaceId}/maps/{mapId}` | None |
| Get definition | `POST /v1/workspaces/{workspaceId}/maps/{mapId}/getDefinition` | Empty |
| Update definition | `POST /v1/workspaces/{workspaceId}/maps/{mapId}/updateDefinition` | Complete `definition` |
| Update metadata | `PATCH /v1/workspaces/{workspaceId}/maps/{mapId}` | Only requested `displayName` and/or `description` |
| List | `GET /v1/workspaces/{workspaceId}/maps` | None |
| Delete | `DELETE /v1/workspaces/{workspaceId}/maps/{mapId}` | None |

Create a metadata-only empty Map if no configuration is requested. Otherwise,
include the requested data sources, layers or styling in a validated inline
definition; clarify missing required inputs before creation.

For intentional create-then-configure workflows, use metadata-only creation and
read back the created item before updating its definition.
Report failed follow-up writes as partial creation with the created ID and saved
state. Never retry a failed inline create as metadata-only or claim the requested
configuration was saved.

Get-definition is read-only despite POST and may require read/write item
permission and `Item.ReadWrite.All`. Decode every part; never substitute an
empty definition for malformed or unsupported payloads.

Update-definition **replaces**, not merges: retain an immutable baseline,
patch minimally and validate before
submitting all intended parts. Use `?updateMetadata=true` only for intentional
`.platform` changes; prefer PATCH for name/description (256-character limit).

Immediately before update-definition, retrieve the definition again and check
it against the baseline. If another edit intervened, report the conflict and
stop before submitting. This check is not atomic; avoid simultaneous edits
between the check and submission.

Definition writes require `map.json`; preserve all other parts, including
`.platform` and adapter-owned parts. Use full-depth JSON (`ConvertTo-Json -Depth 100`)
and UTF-8 without BOM for changed parts and request-body files; retain untouched
payloads exactly.

Before deletion, resolve and echo the exact name/ID. Explicit deletion of that
Map is confirmation; clarify ambiguous targets or destructive scope.
Omit `hardDelete` by default; `hardDelete=true` requires explicit permanent-delete
authorization. If soft deletion fails or is unsupported, report it; never escalate.

Creation requires workspace Contributor and a supported Fabric capacity; write
operations require `Item.ReadWrite.All`. Metadata reads use `Item.Read.All` or
`Item.ReadWrite.All`; list uses Viewer and `Workspace.Read.All` or
`Workspace.ReadWrite.All`. Do not assume authentication implies authorization.

### Response handling

Create, get-definition and update-definition may return an empty `202`. Capture
original status and headers; prefer `Invoke-WebRequest` over body-only `az rest`
output. Retain `Location`, `x-ms-operation-id` and `Retry-After`, using the first
string for array-valued headers.

Handle synchronous `201` creation and `200` completion directly. For `202`, follow
the COMMON-CORE LRO/throttling rules indexed in `SKILL.md`: honor `Retry-After`,
bound polling, stop on failure/cancellation/timeout and retrieve the successful
result before decoding or claiming completion.
Resolve relative Locations against the request URL; for regional
Locations, use the validated operation ID with public
`/v1/operations/{operationId}` and `/result` routes. Send credentials only to
the trusted Fabric API host, retaining authentication and the skill header on
every poll, result, retry and page. Keep tokens out of output and disable
verbose authentication logs.

An empty or lost response does not prove write failure. Never create again to
recover headers; reconcile the original operation and saved item read-only and
report remaining uncertainty. Retain submitted definitions and item/operation
IDs without credentials.

## Verification and reporting

Complete each write's readback before the next mutation:

| Write | Required readback |
|---|---|
| Create | Get metadata and get/decode definition; verify ID, workspace, type and name. Compare the supplied definition when present; otherwise confirm no data sources/layers and report the server-selected schema. |
| Definition update | Get/decode definition; verify requested values and unchanged semantic fields, IDs, and part paths/payloads against the baseline |
| Metadata update | Get metadata; verify changed values and preservation of other user-set metadata |
| Delete | Verify ID absent from all active list pages and/or GET returns documented not-found/deleted state |

A `401`, `403`, network error, or incomplete list is not proof of deletion.
Compare changed JSON parts as parsed content, not by whitespace or property
order. Report server normalization and accept it only when verified against the
applicable contract; retain returned fields. Stop on failed, cancelled or
timed-out operations, validation errors or unexplained readback differences.
Report the API error code/message, request ID and related resource when available.
Never discard unknown fields to force a write or delete users' source assets
during cleanup.

After successful creation or definition update and readback, report the actual
workspace, Map name/ID and persisted schema. Explain that definition readback
does not validate visual rendering. Tell the user to open the Map in Fabric,
confirm the expected layers render and check for source-loading errors.

For blank Maps, confirm that no data sources or layers exist and explain that
they can be added later. Include a compact add-later table from the
capability overview in `SKILL.md`, not just a link or an offer to
explain. Describe the follow-up inputs: a data source and what to show; a variable
reference or library/variable name can identify the source.
These are future options, not a questionnaire or creation prerequisite.
Omit setup, payloads and authentication.

## References

- [Map REST operations](https://learn.microsoft.com/rest/api/fabric/map/items)
- [Definition contract](https://learn.microsoft.com/rest/api/fabric/articles/item-management/definitions/map-definition)
- [Map schema versions and instructions](https://github.com/microsoft/json-schemas/tree/main/fabric/item/map/definition)
- [Customize a Map](https://learn.microsoft.com/fabric/real-time-intelligence/map/customize-map)
- [Style IDs](https://learn.microsoft.com/azure/azure-maps/supported-map-styles)
- [Languages and geopolitical views](https://learn.microsoft.com/azure/azure-maps/supported-languages)
