---
name: fabric-map-cli
description: "Manage Fabric Map items: create, style, inspect or delete. Add or remove map data from Lakehouse, KQL or Fabric connections. Suggest a Fabric Map for spatial data such as locations or boundaries."
---

> **Telemetry — MANDATORY.** Every `api.fabric.microsoft.com` call must carry
> `x-ms-fabric-skill: fabric-map-cli` (`az rest`: `--headers "x-ms-fabric-skill=fabric-map-cli"`),
> including every LRO poll, `fabric_lro` and retry. Snippets omit it — add it anyway.

# Fabric Map -- CLI Skill

This is a mode dispatcher. Read the selected mode reference before acting;
load data source adapters only when the task needs them.

> **CRITICAL NOTES**
> 1. Resolve workspace names from all workspace pages, then exact-match with JMESPath.
> 2. Resolve Map names from all Map pages in that workspace, then exact-match with JMESPath.
> Verify supplied IDs and ask on ambiguity.

## Product boundary

Fabric Map is a workspace item of type `Map`. A Power BI map visual belongs to a report instead.

For an unspecified map experience, use the host's question tool to offer
**Fabric Map item** or **map visual in a Power BI report**, without a default.
Ask only about the product and wait before
loading mode/data source references, discovering resources, collecting configuration,
or generating definitions. Do not re-ask when prior user context identifies it.
For a bare "Create a map", reply only with that product-choice question.
Loading this dispatcher does not establish that Fabric Map was selected.

| Selected experience | Next action |
|---|---|
| Fabric Map | Select a mode below. |
| Power BI map visual | Load `powerbi-report-cli` without extra permission, then exit this skill. |

Preserve any no-change constraint through the Power BI handoff. If `powerbi-report-cli`
is unavailable, tell the user to install the `powerbi-authoring` plugin by name, do not claim the handoff
happened and make no changes.

## Capabilities

Maps combine vector layers and imagery. Compatible vectors support points,
lines, polygons, heatmaps and polygon extrusions; imagery is not vector data.

| Data source / reference | Map capabilities |
|---|---|
| [Lakehouse / OneLake files](references/authoring/lakehouse.md) | GeoJSON and vector PMTiles for spatial features; raster PMTiles and COG for imagery. |
| [Eventhouse / KQL Database](references/authoring/eventhouse.md) | Tables, materialized views or stored parameterless tabular functions with coordinates or GeoJSON geometry; vector layers and refresh. |
| [External services (preview)](references/authoring/connections.md) | Supported geospatial feature/imagery services and Microsoft Planetary Computer Pro imagery, via Fabric connections. |
| [Variable references](references/authoring/variables.md) | Parameterize supported item/connection references, not geometry; also load the resolved data source's adapter. |

Use the linked adapters for exact formats, limits, compatibility and validation.
Current official documentation takes precedence.

## Mode selection

| Mode | Intent | Read first |
|---|---|---|
| `authoring` | Create, configure, restyle, rename or delete Map items; change their descriptions or definitions | [references/authoring.md](references/authoring.md); also read `styling.md` for visual changes or layer configuration. |
| `consumption` | List or inspect Maps, explain capabilities, or suggest Maps to visualize existing spatial data | [references/consumption.md](references/consumption.md); consult `styling.md` as needed to interpret saved styling, camera or filters. |

Read the selected mode and any needed adapter or shared references once, in
full, before acting; reuse them across turns rather than searching, paging or
rereading them. Resolve links relative to their containing file; report a
missing reference's resolved path and stop that workflow.

Consumption permits discovery and get-definition, never mutation. An explicit
no-change instruction takes precedence over authoring verbs.

Read-modify-write requests use authoring, including prerequisite reads.
Announce mode changes and read the new reference.

During spatial-data analysis, suggest a Fabric Map as an optional view of
existing data. This skill owns visualization support, not GIS analysis or data
conclusions. Wait for explicit creation/editing intent before authoring.

Explain general capabilities from documentation. For requests to inspect a
specific Map or source, use the appropriate read-only workflow.
Discover and validate existing data sources when needed for the requested Map
task. Prerequisite setup remains user-managed. Blank creation, metadata/basemap
edits and deletion require no data-source setup.

## Must

- Use supplied source identifiers and existing bindings. Resolve missing required
  inputs through the selected adapter; ask only for unresolved values or choices.
- Use public type-specific Map REST endpoints and current official capability
  documentation. For client-authored new definitions, discover the latest
  published schema; neither copied summaries nor omission from this skill
  establishes support.
- Preserve the declared schema, unknown fields, IDs and unrelated definition
  parts on edits; schema migration requires an explicit request.
- Use existing authorized data sources. Guide user-owned setup and wait, then
  validate read-only before the affected Map write. Never provision prerequisites,
  delegate their provisioning or mutate source data.
- Complete the terminal write and readback before claiming persistence.
  Rendering remains unverified unless independently observed.
- Report failed operations, API errors and readback mismatches with the affected
  resource and returned code/message; never silently change the request.

## Prefer

- Reuse discovered metadata, data-source query evidence and local validation assets across follow-up turns.

## Avoid

- Treating a map suggestion, capability question or plan as execution consent.
- Replacing a complete saved definition from a partial model.

## Examples

| Request | Response/workflow |
|---|---|
| "Create a Fabric Map called Coverage in workspace Analytics." | Authoring; create with metadata only, complete any LRO and read back the server-generated empty Map, then give the required add-later data source summary. |
| "Explain the layers in Fabric Map Coverage; do not change it." | Consumption; inspect saved layer configuration and, where needed to explain layer content, read the referenced data sources through their read-only workflows. Do not modify the Map or its data sources. |
| "How could I visualize these existing facility locations and regional boundaries?" | Consumption; suggest a Fabric Map with point and boundary layers, without creating it or claiming service coverage. |
| "Add external imagery, but the connection does not exist yet." | Guide the user's setup and wait; resolve and validate the user-created connection before any affected Map write. |

## Reference index

Load only task-relevant rows, using the listed paths relative to this `SKILL.md`;
do not search for known references. Anchors identify topics, not separate reads.

| Read when | Reference |
|---|---|
| Before authenticating; token audiences and authorization | [COMMON-CORE authentication](../../common/COMMON-CORE.md#authentication--token-acquisition) |
| Before acquiring Fabric or Storage tokens | [COMMON-CLI authentication](../../common/COMMON-CLI.md#authentication-recipes) |
| Before resolving workspace or item names | [COMMON-CLI discovery](../../common/COMMON-CLI.md#finding-workspaces-and-items-in-fabric) |
| Fabric REST requests | [COMMON-CLI Fabric control plane](../../common/COMMON-CLI.md#fabric-control-plane-api-via-az-rest) |
| Pagination, long-running operations and throttling | [COMMON-CORE control plane](../../common/COMMON-CORE.md#core-control-plane-rest-apis), [LRO](../../common/COMMON-CORE.md#long-running-operations-lro), [throttling](../../common/COMMON-CORE.md#rate-limiting--throttling) |
| Definition envelopes and encoded parts | [ITEM-DEFINITIONS-CORE envelope](../../common/ITEM-DEFINITIONS-CORE.md#definition-envelope) |
| Request body files and shell quoting | [COMMON-CLI gotchas](../../common/COMMON-CLI.md#gotchas--troubleshooting-cli-specific) |
| Lakehouse file discovery and reads | [COMMON-CLI OneLake access](../../common/COMMON-CLI.md#onelake-data-access-via-curl) |
| Required for Map layer configuration using existing data sources, or basemap, camera, styling, filtering or draw-order changes; as needed for read-only interpretation | [references/styling.md](references/styling.md) |
| Working with Lakehouse / OneLake data sources | [references/authoring/lakehouse.md](references/authoring/lakehouse.md) |
| Working with Eventhouse / KQL Database data sources | [references/authoring/eventhouse.md](references/authoring/eventhouse.md) |
| Working with external data sources (Fabric connections) | [references/authoring/connections.md](references/authoring/connections.md) |
| Variable-backed references; also load the resolved data source's adapter | [references/authoring/variables.md](references/authoring/variables.md) |
| Read-only KQL entity discovery or validation, not Map operations | [Eventhouse consumption mode](../eventhouse-cli/SKILL.md) |
| Library-side variable references | [Variable Library consumption mode](../variable-library-cli/SKILL.md) |
| Read-only Variable Library definition retrieval | [Variable Library definition workflow](../variable-library-cli/references/authoring.md#create-and-update-by-definition) |
| Read the current active value set, never switch it for Map work | [Variable Library item-state reads](../variable-library-cli/references/operations.md#active-value-set-operations) |
| Variable Library definition parts and value shapes | [ITEM-DEFINITIONS-CORE VariableLibrary](../../common/ITEM-DEFINITIONS-CORE.md#variablelibrary) |
| Confirmed Power BI map-visual handoff | [Power BI report skill](../powerbi-report-cli/SKILL.md) |
