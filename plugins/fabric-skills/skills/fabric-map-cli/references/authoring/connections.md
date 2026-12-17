# Fabric connection data source adapter

Use for external data sources represented by Fabric connections; load
`../authoring.md` before writes. Named-connection layer inventories use the
read-only discovery workflow below. Generic capability questions need only
[Capabilities](#capabilities), not tenant discovery. Shared authoring owns the
Map lifecycle.

## Contents

- [Capabilities](#capabilities)
- [Required information](#required-information)
- [Resolve the connection and resource](#resolve-the-connection-and-resource)
  - [Connection](#connection)
  - [Layer resource](#layer-resource)
  - [Failures and setup](#failures-and-setup)
- [Build the definition](#build-the-definition)
  - [Feature-service queries](#feature-service-queries)
- [Verify the saved definition](#verify-the-saved-definition)
- [References](#references)

## Capabilities

External service integration is **preview**, not support for arbitrary Fabric
connectors.

| Connection type (Fabric UI) | Supported sources |
|---|---|
| Geospatial Web Services | WMS / WMTS raster imagery; WFS, OGC API - Features and Esri Feature Service vector features |
| Microsoft Planetary Computer | Microsoft Planetary Computer Pro (MPC Pro) GeoCatalog imagery through WMTS |

- WMS/WMTS imagery requires EPSG:3857 and JPEG or PNG.
- Feature services must support EPSG:4326 (longitude/latitude) responses.
  WFS and Esri must support GeoJSON output.
- Feature-service layers render up to 100,000 features. Retrieval depends on
  the viewport, source query and provider paging; it is not an exhaustive
  inventory of the service.
- A Map can reference up to 100 external connections.

| Service | Supported authentication |
|---|---|
| WMS/WMTS, WFS, OGC API - Features | Anonymous, Basic, API key |
| Esri Feature Service | Anonymous, API key |
| MPC Pro | Microsoft Entra OAuth 2.0 |

Authentication stays in the Fabric Connection.

Feature services must be reachable through the public internet; private
endpoints and gateway-based access are not supported. WFS and OGC API - Features
can return mixed geometry, but those layers do not support clustering or polygon
extrusion. Esri does not support mixed-geometry responses; GeometryCollection
features are not rendered.

These are product capabilities and limits, not a requirement to audit every
remote feature before authoring.

## Required information

Resolve the following from the request, saved definition, variable references
or Fabric connection discovery; this is not a questionnaire for the user.

| Information | Required when | How to resolve it |
|---|---|---|
| Connection | Referencing a Fabric connection | Use the connection supplied in the request, referenced in the existing Map definition or resolved through a variable; otherwise discover compatible connections and resolve selection with the user if needed. |
| WMS layer | Adding a WMS layer or changing its resource or connection | Exact published layer name (`Name`), not its display title. |
| WMTS layer | Adding a WMTS layer or changing its resource or connection | Exact published layer identifier (`Identifier`), not its display title. |
| WFS feature type | Adding a WFS layer or changing its resource or connection | Exact published feature-type name, including any namespace prefix, such as `workspace:roads`. |
| OGC API - Features collection | Adding an OGC API - Features layer or changing its resource or connection | Exact collection ID (`id`), not its display title. |
| Esri Feature Service layer | Adding an Esri layer or changing its resource or connection | Numeric feature-layer ID within the service, not its layer name. |
| MPC Pro imagery layer | Adding an MPC Pro layer or changing its resource or connection | Exact WMTS layer identifier published by the configured endpoint, not the GeoCatalog or collection display name. |

Resolve only the resource identifier for the selected protocol; the protocol
rows are alternatives. Use the identifier supplied in the request, or reuse
`layerSources[].connectionResourceId` when keeping an existing Map's source.
Discover only missing identifiers or explicitly requested choices through the
layer-resource workflow below.

Follow focused clarification in `authoring.md`: ask only
for an unresolved blocking value or choice. Present discovered connection names
when available; resolve an exact resource identifier only when it is missing
from the request and existing definition. Styling and feature-service query
options are optional; preserve existing settings on edits.

Do not fabricate bindings, omit a requested source or substitute a blank Map
to bypass an unresolved input.

## Resolve the connection and resource

### Connection

Verify the connection identity, connector type and protocol from the supplied
reference, existing Map definition or resolved variable. Connections are
tenant-scoped, not workspace items; use connector metadata, not UI labels.

Follow the COMMON-CLI Fabric API guidance indexed in `SKILL.md`
for authentication and request handling. Use
[List connections](https://learn.microsoft.com/rest/api/fabric/core/connections/list-connections)
(`GET /v1/connections`) for paginated read-only discovery with the Fabric
audience and skill telemetry header. Exact-match requested names after all
pages; ask only when more than one compatible match remains. The caller needs
connection permission and `Connection.Read.All` or `Connection.ReadWrite.All`.

Fabric connection reads expose metadata, not stored passwords, keys or OAuth
tokens. A connection ID does not give the CLI authenticated access to its
provider; Fabric Maps uses the connection's credentials internally at runtime.
Keep authentication in the Fabric Connection. Never retrieve stored credentials,
request separate provider credentials, or output credential-bearing connection
payloads.
Never send Fabric API credentials to provider endpoints. Stop if a provider
requires secrets in the Map definition rather than a Fabric Connection reference.

### Layer resource

When adding or changing a layer's source, resolve its resource identifier from
the request or an existing Map definition. If unavailable, ask the user for
the protocol-specific identifier listed in
[Required information](#required-information), not a display label.

Alternatively, the user can add the layer in Fabric and the agent can read its
configuration from that Map's definition.

Do not query provider endpoints as part of Map authoring, including public
metadata endpoints or test queries. Provider discovery or investigation requires
a separate request; do not perform or delegate it as part of this workflow.

### Failures and setup

Report a missing Fabric connection only after complete connection discovery.
Access failures, timeouts and incomplete inventories do not establish absence.
An unresolved resource identifier does not establish that the provider resource
is missing.

If any source resolution fails, report the failure and stop. Do not create the
Map or save changes to an existing Map.

For a missing connection or user-reported missing provider resource, guide user
setup using [References](#references) and wait. After setup, verify the Fabric
connection and resolve any required resource identifier from the request or
saved Map definition; do not claim to have verified provider access or
compatibility. Connection creation, credential rotation, endpoint registration
and publishing resources stay user-owned; never perform, delegate or offer to
provision them. MPC Pro connection setup requires GeoCatalog Reader access and
a nonguest tenant account.

## Build the definition

Build the connection data-source entry and requested layers from the
selected schema. Use the resolved connection ID in the data-source reference.
Preserve existing IDs and aliases, and keep layer-source links consistent.

| Definition element | Location / value |
|---|---|
| Connection layer source | `layerSources[].type: "connection"` with a stable `id` and the connection reference link |
| Service resource | `layerSources[].connectionResourceId` contains the protocol-specific resource identifier listed in Required information, not a display label |
| Layer settings | `layerSettings[].sourceId` references that `layerSources[].id` |
| Imagery | `layerSettings[].options.type: "raster"` where required; no vector-only `options.sourceLayer` |
| Feature service | `layerSettings[].options.type: "vector"` where required; use geometry-compatible shared styling |

Include properties only as supported or required by the selected schema.
Do not mix reference branches or migrate implicitly. Store connection/resource
references, never credentials, SAS tokens, API keys or bearer tokens.

Connection replacement is a data-source change, not restyling; resolve the new
provider resource for each affected layer before saving. Follow
`styling.md` for rendering, fields, filters, order and camera
selection; ask for geometry or field names only when needed for the requested
styling. Follow the shared full-schema validation/read-modify-write procedure.
Validate the complete Map definition, not the contents or renderability of every
service response.

### Feature-service queries

Keep server-side source queries separate from Map display filters. Where
supported by the selected schema, store the protocol-native filter in
`layerSources[].options.featureServiceQuery.filter` and requested field names in
`layerSources[].options.featureServiceQuery.outputFields`.

For a requested source query, resolve field names and supported filter operators
from the request or existing Map configuration; ask only for missing values
needed by that query. Configure the query in the definition, not by executing
it. Preserve the requested retrieval scope; do not silently add a
sample limit or drop fields to make a source fit. Preserve source queries and
output fields during visual edits; changing them requires explicit
retrieval-change intent. They belong to the layer source and can affect multiple
layers sharing it.

## Verify the saved definition

Follow shared verification and reporting in `authoring.md`
for definition readback and preservation checks.

- Confirm the persisted connection ID and reference branch.
- For requested layer changes, verify the resource identifier, layer-source
  ID/type and links, raster/vector setting, and any configured source query/output
  fields.

## References

- [WMS/WMTS and MPC Pro capabilities](https://learn.microsoft.com/fabric/real-time-intelligence/map/about-external-sourced-imagery)
- [Connection setup and MPC Pro prerequisites](https://learn.microsoft.com/fabric/real-time-intelligence/map/add-external-sourced-imagery-layer)
- [Feature-service capabilities and restrictions](https://learn.microsoft.com/fabric/real-time-intelligence/map/about-external-feature-services)
- [Feature-service setup and metadata checks](https://learn.microsoft.com/fabric/real-time-intelligence/map/add-external-feature-service-layer)
- [List connections](https://learn.microsoft.com/rest/api/fabric/core/connections/list-connections)
- [Get connection metadata](https://learn.microsoft.com/rest/api/fabric/core/connections/get-connection)
- [Map definition](https://learn.microsoft.com/rest/api/fabric/articles/item-management/definitions/map-definition)
