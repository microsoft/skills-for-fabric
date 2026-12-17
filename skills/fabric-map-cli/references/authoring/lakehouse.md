# Lakehouse data source adapter

Use after `../authoring.md` for Lakehouse files. Capability questions need only
[Capabilities](#capabilities), not tenant discovery. Shared authoring owns
the Map lifecycle.

## Contents

- [Capabilities](#capabilities)
- [Required information](#required-information)
- [Resolve files and layers](#resolve-files-and-layers)
- [Build the definition](#build-the-definition)
- [Verify the saved definition](#verify-the-saved-definition)
- [References](#references)

## Capabilities

Lakehouse spatial files support reference/boundary data, vector tiles and imagery:

- GeoJSON for point, line, and polygon features in EPSG:4326
  (longitude/latitude), up to 100,000 features per file.
- PMTiles for vector tiles or raster imagery. Fabric can consume both, but its
  tileset generation supports vector tiles only.
- Cloud Optimized GeoTIFF (COG) for raster imagery. Current documented support
  requires EPSG:3857 and three-band RGB or four-band RGBA. Arbitrary TIFF files
  are not a substitute for COG.
- Image files used by `iconSources`.

This adapter does not query Lakehouse SQL/Delta tables directly.

The limits above describe product support, not a requirement to audit file
contents before authoring. A schema-valid definition does not guarantee that
the referenced data will load or render.

## Required information

Resolve the following from the request, saved definition, variable references
or scoped discovery; this is not a questionnaire for the user.

| Information | Required when | How to resolve it |
|---|---|---|
| Workspace and Lakehouse | Referencing a Lakehouse | Reuse the requested, saved or variable-resolved item. Variables identify items, not files. |
| File(s) | Adding or changing a layer's file reference | Verify supplied files directly; discover paths only when unspecified and present matches if selection is needed. |
| Internal layers, for vector PMTiles | Adding or changing a vector PMTiles layer's source | Reuse supplied or saved internal layer identifiers, or discover them from readable file metadata. If metadata is unavailable, ask the user for the exact archive layer identifiers. |

On edits, reuse references from the existing Map definition unless the requested
change affects them.

Follow focused clarification in `authoring.md`: ask only
for an unresolved blocking value or choice, presenting discovered names when
available. Optional styling remains optional; use the shared defaults and
preserve existing settings on edits.

Do not fabricate missing required bindings, omit a requested source or
substitute a blank Map to bypass an unresolved input.

## Resolve files and layers

Follow COMMON-CLI workspace/item discovery and OneLake file access, indexed
in `SKILL.md`, to resolve the Lakehouse and discover files for the requested layers.

- Use the verified Lakehouse's `properties.oneLakeFilesPath` and the workspace's
  OneLake endpoint metadata, not a guessed hostname. For discovery, use file
  listings, not table listings, including for schemas-enabled Lakehouses.
- Narrow discovery to the requested `Files/...` subdirectory when supplied.
  Follow the `x-ms-continuation` response header until exhausted.
- Verify supplied files through the Lakehouse file endpoint before writing;
  use listings to resolve unspecified paths. Preserve supplied paths in `relativePath`.
- When only a basename is supplied, exact-match it among non-directory entries;
  duplicate basenames require selection, not the first match.
- Preserve filename case and spaces. URL-encode path segments for HTTP, but
  store the original `Files/...` path in the definition. Reject traversal paths.
- Send Storage tokens only to verified OneLake hosts and Fabric tokens only
  to the public Fabric API; do not forward either to arbitrary redirects.
- Report missing files only after complete discovery or confirmed
  path-not-found, not permission errors, timeouts or incomplete pages.

Use supplied or saved bindings and scoped read-only metadata to determine the
source format, geometry, requested fields or bounds only as needed for the
requested configuration.

A vector PMTiles file can contain multiple named layers. Reuse existing bindings
or read the available layer names from the file's metadata. Use the requested
layers; if none were specified, select the sole layer or ask the user to choose
by name.

If any source resolution fails, report the failure and stop. Do not create the
Map or save changes to an existing Map.

Do not require whole-file scans, exhaustive property/type inventories, tile
decoding, cross-file equivalence checks or structural COG validation for Map
authoring. Missing local data readers are not themselves a write blocker.

On failure, report the file/layer and returned code/message. Do not repair,
reproject, convert, simplify or derive source files as recovery; data preparation
belongs to a separately requested Lakehouse/Spark workflow.

## Build the definition

Build the Lakehouse data-source entry and requested layers from the selected schema.
Use the resolved workspace and Lakehouse item IDs in the data-source reference.
Preserve existing IDs and aliases, and keep layer-source links consistent.

Give each layer source a stable ID and link its layer settings through
`sourceId`. Store the exact original `Files/...` path in `relativePath`.
Do not mix schema branches or migrate implicitly.

The following describes the source/rendering bindings; include properties only
as supported or required by the selected schema.

| Source format | Layer source | Layer settings |
|---|---|---|
| GeoJSON | `type: "geojson"` | `options.type: "vector"`; no internal source layer |
| Vector PMTiles | `type: "pmtiles"` | `options.type: "vector"`; use the actual internal ID consistently in `sourceLayerId` and `options.sourceLayer` where required |
| Raster PMTiles | `type: "pmtiles"` | `options.type: "raster"`; no vector source layer or field bindings |
| COG | `type: "cog"` | `options.type: "raster"`; no vector source layer or field bindings |

`cog` is the source type, not `raster`, `tiff` or `geotiff`; `raster` is rendering.
Use the documented supported formats, not arbitrary values accepted by a
permissive `type` string. Before writing, check definition bindings and follow
the shared full-schema validation/read-modify-write procedure. Follow
`styling.md` for rendering, fields, filters and camera selection.
This validates the Map definition, not the contents or renderability of its
source files.

## Verify the saved definition

Follow shared verification and reporting in `authoring.md`
for definition readback and preservation checks. Confirm:

- the Lakehouse reference has the expected workspace/item IDs and reference branch;
- requested layers have the original requested or resolved file paths, source
  types and IDs, and layer links; compare paths with that intent, not just the submitted definition;
- vector PMTiles layers use the intended internal identifiers consistently.

Readback proves persistence, not file loading or rendering.

## References

- [Lakehouse capabilities](https://learn.microsoft.com/fabric/real-time-intelligence/map/about-lakehouse-layers)
- [File limits and layer setup](https://learn.microsoft.com/fabric/real-time-intelligence/map/add-lakehouse-layer)
- [Vector and raster PMTiles](https://learn.microsoft.com/fabric/real-time-intelligence/map/about-tile-sets)
- [OneLake API access and Storage authentication](https://learn.microsoft.com/fabric/onelake/onelake-access-api)
- [PMTiles v3 contract](https://github.com/protomaps/PMTiles/blob/main/spec/v3/spec.md)
- [Layer-scoped filtering](https://learn.microsoft.com/fabric/real-time-intelligence/map/about-data-filtering)
