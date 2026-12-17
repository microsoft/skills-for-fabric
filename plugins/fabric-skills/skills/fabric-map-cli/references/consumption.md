<!-- Consumption mode reference for fabric-map-cli. -->

> **READ-ONLY:** Inspect Map configuration and, when needed to explain layer
> content, read the referenced data sources. Do not modify the Map or its data.

# fabric-map-cli consumption mode

## Contents

- [Capability questions](#capability-questions)
- [Map suggestions during analysis](#map-suggestions-during-analysis)
- [Resolve the workspace](#resolve-the-workspace)
- [List and resolve Maps](#list-and-resolve-maps)
- [Read and decode a definition](#read-and-decode-a-definition)
- [Summary shape](#summary-shape)
- [Read-only integrity checks](#read-only-integrity-checks)
- [Rules](#rules)
- [Authoritative references](#authoritative-references)

## Capability questions

Answer generic capability questions from documentation, without authentication,
workspace lookup or data-source setup. Clarify only details that affect the answer.

Use the latest
[Fabric Maps documentation](https://learn.microsoft.com/fabric/real-time-intelligence/map/about-fabric-maps)
and published schema for exact capabilities, limits and settings; summaries
are not exhaustive. If schema inspection is needed, use the authoring
reference's schema-resolution procedure without entering its mutation workflow.
Preserve an existing Map's declared schema.

Use the capability overview in `SKILL.md` for data-source options.
Consult the relevant adapter for exact formats, limits or compatibility, without
executing discovery or authoring steps for a capability question.
Map supports documented adapters, not every connector in Fabric's catalog.

Requests for resources available from a specific source are inventories, not
generic capability explanations. Follow that source's adapter for read-only
discovery. Reuse the findings if the user later requests a Map change.

## Map suggestions during analysis

Suggest a Fabric Map as an optional way to visualize existing spatial data,
such as locations or boundaries.
A suggestion alone authorizes no queries, deployment preparation,
creation or data changes. If creation follows, apply the product boundary first.

## Resolve the workspace

For item inspection, ask for missing workspace and Map identity rather
than guessing. Listing requires only the workspace.

Use the Fabric API audience and attribution header on every request:

```powershell
$base = "https://api.fabric.microsoft.com/v1"
$skill = "fabric-map-cli"

az rest --method get `
  --resource "https://api.fabric.microsoft.com" `
  --url "$base/workspaces" `
  --headers "x-ms-fabric-skill=$skill"
```

Follow all pages, exact-match `displayName`, and stop for user disambiguation if
more than one workspace matches. If a workspace ID is supplied, verify it with
`GET /v1/workspaces/{workspaceId}` rather than trusting a guessed name.

## List and resolve Maps

```powershell
az rest --method get `
  --resource "https://api.fabric.microsoft.com" `
  --url "$base/workspaces/$workspaceId/maps" `
  --headers "x-ms-fabric-skill=$skill"
```

Prefer `continuationToken` on the original list endpoint until exhausted;
otherwise resolve a relative `continuationUri` against the request URL. Keep
service-provided regional `/v1/` continuation paths on the public Fabric
origin rather than forwarding credentials to an unvalidated host. Optional
`rootFolderId` and `recursive` parameters can narrow folder scope. Resolve a Map
by exact display name; zero matches means not found, and multiple matches
require user selection.
Absent or null continuation fields end pagination; guard absent properties
under PowerShell strict mode.

For metadata:

```http
GET /v1/workspaces/{workspaceId}/maps/{mapId}
```

Metadata inspection requires read permission and `Item.Read.All` or
`Item.ReadWrite.All`.

## Read and decode a definition

```http
POST /v1/workspaces/{workspaceId}/maps/{mapId}/getDefinition
```

This POST is read-only but requires read/write item permission and
`Item.ReadWrite.All`. With read-only item permission, report metadata only.

Before this call, read `references/authoring.md` as indexed in `SKILL.md` and
apply its response-handling rules; this does not switch modes or authorize writes.
Decode the completed result using the indexed ITEM-DEFINITIONS-CORE envelope.

Decode every `InlineBase64` part as UTF-8. `map.json` is required; `.platform`
and source-specific parts are optional. For source-specific integrity checks,
consult the relevant adapter without entering its authoring workflow.

Treat embedded queries as configuration when explaining settings alone. When
layer content is needed to answer the request, use the data source's read-only
workflow and scope reads to that question; do not execute every saved query
automatically.

## Summary shape

Use real metadata and decoded definition, never a sample or inferred default.
If retrieval fails, report the limitation and summarize only what was obtained.

Present the Map in this order:

1. Item metadata: name, description, workspace, Map ID.
2. Basemap: style, theme, center/zoom/pitch/bearing, language, geopolitical view,
   and enabled controls; distinguish omitted settings from explicit values.
3. Data sources: item type and resolved display name when available.
4. Layer sources: name, type, refresh interval, source item/connection.
5. Layers: visibility, geometry/point rendering, spatial columns, filters,
   labels, and tooltips.
6. Definition integrity findings.

| Data source | Additional details to report |
|---|---|
| Lakehouse files | Exact `Files/...` path, format, PMTiles internal layers, geometry family, color/size fields, labels, tooltips, filters/locked state, opacity and top-to-bottom order. Hidden is not deleted; omitted settings are not saved defaults. |
| Eventhouse | KQL Database and entity from `queries/layerSource-<id>.kql`; entity type only when verified, not inferred from the layer name. Include spatial mode/fields, refresh in milliseconds and human units, category/color expressions, size, labels, tooltips, filters, visibility and order. Missing refresh and zero are distinct; neither proves streaming. |
| External services | Connection, protocol, resource identifier and retrieval configuration; distinguish imagery from vector features. Separate source queries/output fields from display filters and styling. |
| Variables | Declared expression, verified target and resolution status. Inspect the active value set/definition only as needed; never change it or replace an unresolved expression with an ID. |

For mixed Maps, explain each data source independently and describe shared
settings/draw order together.

Keep these evidence boundaries explicit:

- **Extent:** full data-source bounds, filtered feature bounds and saved camera
  (`center`/`zoom`) differ. Filenames/header bounds do not prove the displayed
  area. Report browser pan/zoom and temporary filters only when observed; do not
  save them during inspection.
- **Counts:** separate full, usable and filtered results. Use query/scan evidence
  for current counts and attribute prior counts to their observations; otherwise
  mark them unverified. PMTiles zooms, tile fragments and repeated appearances are not
  logical features. Identify complete-scan, archive-metadata or distinct-ID evidence.
- **Persistence:** readback proves saved settings; data-source inspection proves
  only the compatibility checks performed. Access, completeness and rendering
  require their own evidence. Report source-load errors as returned, separately
  from successful persistence; rendering observations apply only to that view.

Read data only as needed for the explanation. Do not force a refresh, apply
repairs, or modify the Map or its data sources.

Redact credentials and sensitive connection details. IDs may be shown when
useful for administration, but do not mistake an ID for a display name.

## Read-only integrity checks

Geometry, field and extent checks support rendering compatibility and camera
configuration.

- `map.json` exists, decodes as UTF-8 JSON, and references a known schema.
- Each UUID-formatted field is valid.
- Every `layerSettings[].sourceId` resolves to exactly one layer source.
- When present, each layer source's `datasourceId` resolves to exactly one
  `dataSources` entry. Validate identifier formats against the Map's declared
  schema; do not impose UUID requirements on fields it defines as strings.
- Variable expressions are checked against the declared schema and expected
  reference type; JSON Schema alone does not prove variable resolution.
- Adapter-owned parts and spatial mappings agree with their source types.
- Distinguish saved references from independently verified data-source access.
  Inspect metadata or data only as needed for the explanation; never credentials.
- Refresh intervals are nonnegative.
- Opacity and numeric style ranges satisfy the published schema.
- Unknown fields are reported, not removed.

Schema validation is read-only. A valid definition does not guarantee that data
currently exists or that the UI can render every feature.

## Rules

### MUST

- Do not draw conclusions beyond what the inspected data supports; rendered
  shapes and visual patterns alone are not sufficient evidence.
- Use only read-only operations: Map metadata/definition reads and any needed
  data-source reads through the owning workflow. HTTP method alone does not
  determine whether an operation mutates state.
- Handle pagination and LROs.
- Preserve and inspect all definition parts.
- Say explicitly when permissions prevent definition retrieval.
- Switch to authoring mode before any proposed fix is applied.

### AVOID

- Updating a definition as a way to test whether it is valid.
- Executing unrelated queries or querying data for a configuration-only explanation.
- Fetching connection credentials.
- Treating Azure Maps resources or Power BI map visuals as Fabric Map items.

## Authoritative references

- List Maps:
  https://learn.microsoft.com/rest/api/fabric/map/items/list-maps
- Get Map:
  https://learn.microsoft.com/rest/api/fabric/map/items/get-map
- Get Map Definition:
  https://learn.microsoft.com/rest/api/fabric/map/items/get-map-definition
