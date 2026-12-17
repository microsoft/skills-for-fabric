# Eventhouse data source adapter

Use after `../authoring.md` for KQL Database sources and layers. Capability
questions need only [Capabilities](#capabilities), not tenant discovery.
Shared authoring owns the Map lifecycle.

## Contents

- [Capabilities](#capabilities)
- [Required information](#required-information)
- [Resolve the KQL Database and entity](#resolve-the-kql-database-and-entity)
- [Build the definition](#build-the-definition)
  - [Refresh](#refresh)
- [Verify the saved definition](#verify-the-saved-definition)
- [References](#references)

## Capabilities

- Tables, materialized views and stored parameterless tabular functions in a
  KQL Database.
- Numeric latitude/longitude columns for points, or a dynamic GeoJSON geometry
  column for points, lines or polygons.
- Configurable automatic refresh of KQL-backed layers.
- Query results up to 100,000 features and 20 MB. Display filters do not reduce
  the query result size; table previews are limited and do not establish the
  complete result.

Embedded KQL Querysets are not supported for new layers. Use a supported KQL
entity instead.

These are product capabilities and limits, not a requirement to audit every
source row before authoring. A schema-valid definition does not guarantee that
the query will execute or its result will render.

## Required information

Resolve the following from the request, saved definition, variable references
or scoped discovery; this is not a questionnaire for the user.

| Information | Required when | How to resolve it |
|---|---|---|
| Workspace and KQL Database | Referencing a KQL Database | Reuse the requested, saved or variable-resolved item. If an Eventhouse is supplied, resolve its child KQL Database. |
| Entity | Adding or changing a KQL layer's source | Reuse the selected table, materialized view or stored parameterless tabular function; otherwise discover available entities and resolve the selection with the user if needed. |
| Spatial columns | Adding a KQL layer or changing its source or spatial mapping | Reuse saved mappings or discover the entity's output columns. Select latitude/longitude columns or a geometry column; ask by column name only if the choice remains ambiguous. |

On edits, reuse references and mappings from the existing Map definition unless
the requested change affects them.

Follow focused clarification in `authoring.md`: ask only
for an unresolved blocking value or choice, presenting names rather than asking
for internal IDs. Styling and refresh settings are optional; preserve existing
settings on edits.

If required information cannot be resolved from context or discovery, ask the
user and wait before writing. Do not fabricate bindings, omit a requested
source or substitute a blank Map.

## Resolve the KQL Database and entity

Load and follow `eventhouse-cli`, indexed in `SKILL.md`, in
**consumption** mode to resolve the KQL Database and perform any entity, column
or read-only query discovery needed for the requested layers. Use its indexed
discovery references rather than duplicating KQL inventories or query procedures
here. Describe those checks in plans without executing queries merely to plan.

Map-specific requirements on top of that workflow:

- The Map references the **KQL Database item**, not its parent Eventhouse or
  an Eventstream. When an Eventhouse is supplied, restrict selection to its
  child databases; ask only when the target remains ambiguous.
- For requested layers, use the query endpoint and database name that
  eventhouse-cli resolves; do not construct them from display names.
- Resolve the selected entity type and output columns through that workflow.
  For functions, use the returned tabular columns, not just the function body.
  Read additional metadata or a bounded sample only as needed for the requested
  spatial mappings, fields or view.
- Name an unresolved entity and list the available entities after complete
  discovery. Access failures or incomplete inventories do not prove an entity
  is missing.

If any source resolution fails, report the failure and stop. Do not create the
Map or save changes to an existing Map.

Do not require full-result downloads, exact feature counts, size estimates or
row-by-row coordinate/geometry audits for Map authoring. A bounded sample
does not prove complete coverage; report actual query failures or incomplete
discovery rather than treating them as proof that an entity is absent.

Map work does not authorize creating/changing KQL entities or repairing source
data. Those changes require a separate Eventhouse authoring request.

## Build the definition

Build the KQL Database data-source entry and requested layers from the
selected schema. Use the resolved workspace and KQL Database item IDs in the
data-source reference. Preserve existing IDs and aliases, and keep layer-source
links consistent.

| Definition element | Location / value |
|---|---|
| Kusto layer source | `layerSources[].type: "kusto"` with a stable `id` and the database reference link |
| Layer settings | `layerSettings[].sourceId` references that `layerSources[].id`; `options.type: "vector"` where required |
| Latitude/longitude mode | Map the existing numeric output columns with `latitudeColumnName` and `longitudeColumnName`; omit the geometry-column mapping |
| Geometry-column mode | Map the existing dynamic GeoJSON geometry column with `geometryColumnName`; omit both coordinate-column mappings |

Use the mapping locations defined by the selected schema. A raw WKT string
is not a GeoJSON geometry column; use suitable existing output rather than
adding conversions or changing the source as recovery.

Save each layer's read-only KQL as a separate UTF-8 definition part:

```text
queries/layerSource-<stable-layer-source-id>.kql
```

The identifier in the filename must exactly match `layerSources[].id`.
Base64-encode the KQL file like every other definition part.

Reference the selected table/materialized view or invoke the stored parameterless
function with parentheses. Preserve the requested scope and existing reduction
and freshness policies. Do not persist a discovery-only sample limit or silently
drop rows to make a source fit the Map limits. The query part is not an embedded
Queryset.

Follow `styling.md` for rendering, fields, filters, order and camera
selection, and the shared full-schema validation/read-modify-write procedure.
Validate the complete Map definition, not the contents or renderability of
every query result. Do not mix schema branches or migrate implicitly.

### Refresh

Save requested refresh intervals in `layerSources[].refreshIntervalMs`, using
milliseconds. Omit an unspecified interval on creation and preserve it on
edits; zero does not mean continuous streaming.

Patch only requested refresh and layer settings in the retrieved full
definition. Preserve unrelated IDs, query parts, geometry mappings, styling,
labels, filters, visibility, order, and camera. Refresh is layer-source-scoped:
confirm the intended scope when a change also affects other layers sharing
that source.

## Verify the saved definition

Follow shared verification and reporting in `authoring.md`
for definition readback and preservation checks. Confirm:

- the KQL Database reference has the expected workspace/item IDs and reference branch;
- requested layers have the intended source IDs, links and spatial mappings;
- each layer's query filename matches its source ID and the saved query text
  matches the intended query;
- configured layer refresh intervals use the intended millisecond values.

Readback proves persistence, not query execution, rendering or refresh execution.

## References

- [Kusto entities and limits](https://learn.microsoft.com/fabric/real-time-intelligence/map/about-kusto-integration)
- [Geometry modes and Kusto layer limits](https://learn.microsoft.com/fabric/real-time-intelligence/map/create-layers-using-kusto-data)
- [Map definition](https://learn.microsoft.com/rest/api/fabric/articles/item-management/definitions/map-definition)
