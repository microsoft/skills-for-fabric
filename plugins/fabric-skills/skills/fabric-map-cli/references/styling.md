# Fabric Map styling and camera

Use with the selected mode and data source adapters. Authoring owns the REST
lifecycle/schema; consumption may inspect these settings but not change them.

Use the selected schema and current
[layer settings documentation](https://learn.microsoft.com/fabric/real-time-intelligence/map/customize-map)
for supported properties and values. Follow `authoring.md` for
definition retrieval, updates and verification; change only requested settings
and preserve `$schema`, unrelated properties, arrays, IDs and defaults.

## Contents

- [Basemap](#basemap)
- [Map view](#map-view)
- [Data layers](#data-layers)
  - [Shared layer controls](#shared-layer-controls)
  - [Filters](#filters)
  - [Color styling](#color-styling)
  - [Points](#points)
  - [Lines](#lines)
  - [Polygons](#polygons)
  - [Raster imagery](#raster-imagery)

## Basemap

| Request | JSON location | Values / constraints |
|---|---|---|
| Basemap style | `basemap.options.style` | `road`, `satellite`, `satellite_road_labels` (Hybrid), `grayscale_light`, `grayscale_dark`, `night`, `high_contrast_light`, `high_contrast_dark`, `blank`, `blank_accessible`; see [basemap styles](https://learn.microsoft.com/fabric/real-time-intelligence/map/configure-map-settings#style) |
| Theme | `basemap.theme` | `default`, `classic`, `innovate`, `storm`, `temperature`, `colorBlindSafe` |
| Label language | `basemap.options.language` | Supported render language code, e.g. `en-US`, `fr-FR`, or `auto`; see [localization settings](https://learn.microsoft.com/fabric/real-time-intelligence/map/configure-map-settings#localization) |
| Geopolitical view | `basemap.options.view` | Supported region code, e.g. `IN` for India's view; changing it must not recenter the camera to that country. See [localization settings](https://learn.microsoft.com/fabric/real-time-intelligence/map/configure-map-settings#localization) |
| Label visibility | `basemap.options.showLabels` | Boolean; preserve when only changing language |

## Map view

| Request | JSON location | Values / constraints |
|---|---|---|
| Center | `basemap.options.center` | `[longitude, latitude]`; longitude -180..180, latitude -90..90 |
| Zoom | `basemap.options.zoom` | 1..22 |
| Pitch | `basemap.options.pitch` | 0..60 degrees |
| Bearing / compass | `basemap.options.bearing` | Degrees clockwise from north; -180..180; normalize equivalent rotations if necessary |

Choose the view in this order:

1. **Use the user's requested view.** For a named place, resolve an unambiguous
   geographic center using an authoritative geographic source, or ask for
   coordinates if ambiguous. Explain approximate centers of large regions.
2. **Otherwise, preserve the Map's saved view**, if present.
3. **Otherwise, fit to an available geographic extent, with padding.**
   Use supplied, saved or adapter-resolved bounds. If none are available, omit
   optional camera settings rather than requiring extent discovery.

When fitting to data, calculate center and zoom rather than using a fixed zoom.
Handle empty or point-only extents and antimeridian crossings, and respect
tileset zoom limits.
Do not copy a tileset's minimum source zoom into `layerSettings[].options.minZoom`;
that setting controls layer visibility, not camera fitting.

## Data layers

Use `layerSettings[].options.type: "vector"` for feature geometry or `"raster"`
for imagery. GeoJSON, vector PMTiles, Kusto results and external features share
geometry-family styling; adapter capabilities determine supported renderings.
MultiPoint, MultiLineString, and MultiPolygon follow their geometry family.
Adapters supply source types, paths/query parts, spatial mappings and internal
tile-layer bindings. Validate Kusto coordinate/geometry mappings per entity;
preserve existing mappings on unrelated changes.

Resolve label, tooltip, color, size and filter fields from the request, saved
configuration or the adapter's permitted discovery. Check field types only as
needed for the requested settings; numeric-looking text is not numeric. Ask for
unresolved field names or types, not null/category inventories or full-result
profiling. Never silently substitute fields, invent aliases or guess feature
names. Report unsupported requests; do not invent settings or change geometry.

### Shared layer controls

Use the rendering-specific opacity setting in 0..1.

| Request | JSON location | Values / constraints |
|---|---|---|
| Show/hide | `layerSettings[].options.visible` | Boolean; retain the layer source, settings, and ID |
| Vector labels (points, lines, polygons) | `layerSettings[].options.dataLabelOptions.enabled` and `layerSettings[].options.dataLabelKeys` | `true` to enable; keys: `["<real-field>"]` |
| Tooltips | `layerSettings[].options.enablePopups` and `layerSettings[].options.tooltipKeys` | `true` to enable; keys: `["<real-field>", ...]` |

`layerSettings` controls drawing order: the first layer appears on top.
For example, to show point markers over an image, place the point layer's
entry before the image layer's entry. `layerSources` order does not control
drawing. Preserve untouched relative order and each ID's labels/tooltips/styles/filters.

### Filters

| Request | JSON location | Values / constraints |
|---|---|---|
| Filter identity | `layerSettings[].filters[].id` | Stable UUID; reuse when editing the same filter |
| Filter type | `layerSettings[].filters[].type` | `text`, `boolean`, `number`, `datetime`; GeoJSON and PMTiles do not support date/time filters |
| Filter field | `layerSettings[].filters[].field` | Existing field with a compatible scalar type |
| Lock setting | `layerSettings[].filters[].locked` | Explicit Boolean |
| Text values | `layerSettings[].filters[].value` | Array of verified values, e.g. `["<verified-value>"]` |
| Numeric range | `layerSettings[].filters[].min` and `layerSettings[].filters[].max` | Both required; bounds are inclusive |

For numeric filters, translate comparisons using verified field types and
bounds. For an integer count > 0, first verify that the field contains integer
counts; then use `min: 1` and the verified upper bound. Do not translate a strict
decimal comparison to `min: 0`, guess an epsilon, or invent an upper bound.
If the supported filter cannot express the requested predicate, explain that
limitation before writing.

Filters are layer-scoped, combined with AND, and do not alter source files or
KQL entities. Region filters select features by attribute membership, not by
spatial overlap.
Persist regional scope filters on every applicable layer; filtering one layer
does not filter the others. Keep identifier codes in their actual type:
string `"06"` must not become number `6`.
On edits, preserve unrelated filters.

### Color styling

Use fixed styling for uniform display or data-driven styling for categories,
numeric ranges and gradients.

| Request | JSON location | Values / constraints |
|---|---|---|
| Uniform color | `layerSettings[].options.color` and the applicable `bubbleOptions.color`, `markerOptions.fillColor`, `lineOptions.strokeColor`, `polygonOptions.fillColor` or `polygonExtrusionOptions.fillColor` under `layerSettings[].options` | Requested fixed color; set `enableSeriesGroup: false` in affected rendering options and replace existing data-driven color bindings; preserve other styling, including extrusion height/base |
| Color by category | `layerSettings[].options.bubbleOptions`, `layerSettings[].options.markerOptions`, `layerSettings[].options.lineOptions`, `layerSettings[].options.polygonOptions` or `layerSettings[].options.polygonExtrusionOptions` | Set `enableSeriesGroup: true`, `seriesGroupType: "category"`, `seriesGroup: "<real-field>"`, `customColors`, and a matching color expression in `color`, `strokeColor`, or `fillColor`, according to rendering |

When coloring by category, save both the category/color mapping and the matching
rule that colors map features. Otherwise, the legend may show category colors
while the features remain a single color.

### Points

| Request | JSON location | Values / constraints |
|---|---|---|
| Point rendering | `layerSettings[].options.pointLayerType` | One of `bubble`, `marker`, `heatmap` |
| Rendering options | `layerSettings[].options.bubbleOptions`, `layerSettings[].options.markerOptions` or `layerSettings[].options.heatmapOptions` | Use the options corresponding to the selected point rendering |
| Fixed bubble size | `layerSettings[].options.bubbleOptions.sizeType` and `layerSettings[].options.bubbleOptions.fixedSize` | `"fixed"`; size in 1..50 |
| Bubble size by data | `layerSettings[].options.bubbleOptions.sizeType` and `layerSettings[].options.bubbleOptions.sizeProperty` | `"data-driven"`; existing numeric field |

Clustering requires compatible point data and rendering; it is not available
to every vector layer.

### Lines

| Request | JSON location | Values / constraints |
|---|---|---|
| Line color | `layerSettings[].options.lineOptions.strokeColor` | Fixed color or supported data-driven color expression |
| Line width | `layerSettings[].options.lineOptions.strokeWidth` | Pixels; nonnegative |

### Polygons

| Request | JSON location | Values / constraints |
|---|---|---|
| Fill and border styling | `layerSettings[].options.polygonOptions` | Geometry-compatible settings, including `fillColor` for polygon fill |
| Fill opacity | `layerSettings[].options.polygonOptions.fillOpacity` | 0..1 |
| Extrusions | `layerSettings[].options.allowExtrusions` and `layerSettings[].options.polygonExtrusionOptions` | Enable and configure only on compatible polygon data |

Polygon overlays use existing geometry, supported fills and requested order,
not derived boundary lines. Clarify "outline" if it could mean an overlay or
border-only style.

### Raster imagery

| Request | JSON location | Values / constraints |
|---|---|---|
| Imagery opacity | `layerSettings[].options.opacity` | 0..1 (75% = `0.75`); not vector fill opacity |
| Drawing order | `layerSettings` | Place imagery before layers it should cover or after layers that should appear above it |

Imagery is raster, not vector geometry, and has no feature labels, fields or
attribute filters.
