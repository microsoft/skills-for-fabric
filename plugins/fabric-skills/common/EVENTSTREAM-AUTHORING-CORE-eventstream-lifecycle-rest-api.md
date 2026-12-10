# EVENTSTREAM-AUTHORING-CORE: Eventstream Lifecycle (REST API), Item Definitions and Deployment, Source Output Schemas

> **Read `common/EVENTSTREAM-AUTHORING-CORE.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Eventstream Lifecycle (REST API)](#eventstream-lifecycle-rest-api)
- [CRUD Endpoints](#crud-endpoints)
- [Definition Endpoints](#definition-endpoints)
- [Topology API Endpoints](#topology-api-endpoints)
- [Custom Endpoint Source — Retrieving Connection Details](#custom-endpoint-source--retrieving-connection-details)
- [Pause and Resume](#pause-and-resume)
- [Create Eventstream (Simple)](#create-eventstream-simple)
- [Item Definitions and Deployment](#item-definitions-and-deployment)
- [Definition Structure](#definition-structure)
- [Create with Definition Payload](#create-with-definition-payload)
- [Compatibility Level](#compatibility-level)
- [Source Output Schemas](#source-output-schemas)

## Eventstream Lifecycle (REST API)

### CRUD Endpoints

| Operation | Method | Endpoint |
|-----------|--------|----------|
| Create | POST | `/v1/workspaces/{workspaceId}/eventstreams` |
| Get | GET | `/v1/workspaces/{workspaceId}/eventstreams/{eventstreamId}` |
| List | GET | `/v1/workspaces/{workspaceId}/eventstreams` |
| Update | PATCH | `/v1/workspaces/{workspaceId}/eventstreams/{eventstreamId}` |
| Delete | DELETE | `/v1/workspaces/{workspaceId}/eventstreams/{eventstreamId}` |

### Definition Endpoints

| Operation | Method | Endpoint |
|-----------|--------|----------|
| Get Definition | POST | `/v1/workspaces/{workspaceId}/eventstreams/{eventstreamId}/getDefinition` |
| Update Definition | POST | `/v1/workspaces/{workspaceId}/eventstreams/{eventstreamId}/updateDefinition` |
| Create with Definition | POST | `/v1/workspaces/{workspaceId}/items` (type: `Eventstream`) |

Get and update definition operations can return `202 Accepted`; poll the
`Location` header until the long-running operation completes.

### Topology API Endpoints

The Topology API provides runtime inspection, connection retrieval, and operational control — separate from the Items/Definition API. [Reference](https://learn.microsoft.com/en-us/rest/api/fabric/eventstream/topology).

| Operation | Method | Endpoint | Scope |
|-----------|--------|----------|-------|
| Get Topology | GET | `.../eventstreams/{id}/topology` | Read |
| Get Source | GET | `.../eventstreams/{id}/sources/{sourceId}` | Read |
| Get Destination | GET | `.../eventstreams/{id}/destinations/{destId}` | Read |
| Get Source Connection | GET | `.../eventstreams/{id}/sources/{sourceId}/connection` | ReadWrite |
| Get Dest Connection | GET | `.../eventstreams/{id}/destinations/{destId}/connection` | ReadWrite |
| Pause Eventstream | POST | `.../eventstreams/{id}/pause` | ReadWrite |
| Pause Source | POST | `.../eventstreams/{id}/sources/{sourceId}/pause` | ReadWrite |
| Pause Destination | POST | `.../eventstreams/{id}/destinations/{destId}/pause` | ReadWrite |
| Resume Eventstream | POST | `.../eventstreams/{id}/resume` | ReadWrite |
| Resume Source | POST | `.../eventstreams/{id}/sources/{sourceId}/resume` | ReadWrite |
| Resume Destination | POST | `.../eventstreams/{id}/destinations/{destId}/resume` | ReadWrite |

> All paths are prefixed with `/v1/workspaces/{workspaceId}`. Read scope = `Eventstream.Read.All`; ReadWrite scope = `Eventstream.ReadWrite.All`.

### Custom Endpoint Source — Retrieving Connection Details

The Items API `getDefinition` returns `"properties": {}` for Custom Endpoint sources. Use the **Topology API** to retrieve the Kafka/Event Hub connection info:

```text
GET /v1/workspaces/{workspaceId}/eventstreams/{eventstreamId}/sources/{sourceId}/connection
```

Response:

```json
{
  "fullyQualifiedNamespace": "namespace.servicebus.windows.net",
  "eventHubName": "es_<guid>",
  "accessKeys": {
    "primaryKey": "...",
    "secondaryKey": "...",
    "primaryConnectionString": "Endpoint=sb://namespace.servicebus.windows.net/;...",
    "secondaryConnectionString": "..."
  }
}
```

**Limitation**: Only Custom Endpoint sources are supported by this endpoint.

**Kafka producer configuration** using the connection details:

| Setting | Value |
|---------|-------|
| `bootstrap_servers` | `{fullyQualifiedNamespace}:9093` |
| `topic` | `{eventHubName}` |
| `security_protocol` | `SASL_SSL` |
| `sasl_mechanism` | `PLAIN` |
| `sasl_plain_username` | `$ConnectionString` |
| `sasl_plain_password` | `{primaryConnectionString}` |

### Pause and Resume

Use pause/resume for operational control without deleting the topology. Pause is
bodyless:

```text
POST /v1/workspaces/{workspaceId}/eventstreams/{eventstreamId}/pause
```

Resume requires a JSON request body:

```http
POST /v1/workspaces/{workspaceId}/eventstreams/{eventstreamId}/resume
Content-Type: application/json

{
  "startType": "WhenLastStopped"
}
```

Supported `startType` values are `Now`, `WhenLastStopped`, and `CustomTime`.
`CustomTime` also requires `customStartDateTime` in UTC. Granular control is
available per source or destination (see the correctly ordered paths above);
node-level resume requests require the same body.

### Create Eventstream (Simple)

```text
POST /v1/workspaces/{workspaceId}/eventstreams
Content-Type: application/json

{
  "displayName": "my-eventstream",
  "description": "IoT sensor data pipeline"
}
```

Response: `201 Created` with `id`, `displayName`, `description`, `type`.

---

## Item Definitions and Deployment

### Definition Structure

An Eventstream item definition consists of up to 3 parts, each base64-encoded:

| Part | Path | Required | Content |
|------|------|----------|---------|
| Topology | `eventstream.json` | ✅ | Sources, destinations, operators, streams |
| Properties | `eventstreamProperties.json` | ❌ | `retentionTimeInDays`, `eventThroughputLevel` |
| Platform | `.platform` | ❌ | Item metadata (type, displayName, logicalId) |

### Create with Definition Payload

```text
POST /v1/workspaces/{workspaceId}/items
Content-Type: application/json

{
  "displayName": "my-eventstream",
  "type": "Eventstream",
  "description": "Full topology deployment",
  "definition": {
    "parts": [
      {
        "path": "eventstream.json",
        "payload": "<base64-encoded-topology-json>",
        "payloadType": "InlineBase64"
      },
      {
        "path": "eventstreamProperties.json",
        "payload": "<base64-encoded-properties-json>",
        "payloadType": "InlineBase64"
      }
    ]
  }
}
```

### Compatibility Level

The `eventstream.json` object includes `"compatibilityLevel": "1.0"` (or `"1.1"`). Use the latest version supported by your Fabric capacity.

---

### Source Output Schemas

Reference these schemas when building operators that reference source columns. The API performs **no validation** — incorrect column names deploy silently but produce runtime errors.

#### SampleData Schemas

| Type Enum | Fields |
|-----------|--------|
| `Bicycles` | `BikepointID` (int), `Street` (string), `Neighborhood` (string), `Latitude` (float), `Longitude` (float), `No_Bikes` (int), `No_Empty_Docks` (int) |
| `YellowTaxi` | `VendorID` (int), `tpep_pickup_datetime` (datetime), `tpep_dropoff_datetime` (datetime), `passenger_count` (int), `trip_distance` (float), `RatecodeID` (int), `store_and_fwd_flag` (string), `PULocationID` (int), `DOLocationID` (int), `payment_type` (int), `fare_amount` (float), `extra` (float), `mta_tax` (float), `tip_amount` (float), `tolls_amount` (float), `improvement_surcharge` (float), `total_amount` (float) |
| `StockMarket` | `symbol` (string), `price` (float), `volume` (int), `time` (datetime) |
| `Buses` | `Timestamp` (datetime), `TripId` (string), `StationNumber` (int), `SchedulTime` (datetime), `Properties` (string) |
| `SP500Stocks` | `Date` (datetime), `Open` (float), `High` (float), `Low` (float), `Close` (float), `Adjusted_Close` (float), `Volume` (int), `Ticker` (string) |
| `SemanticModelLogs` | `Timestamp` (datetime), `OperationName` (string), `ItemId` (string), `ItemKind` (string), `ItemName` (string), `WorkspaceId` (string), `WorkspaceName` (string), `CapacityId` (string) |

#### RealTimeWeather Schema

Powered by Azure Maps Weather service. Updated every minute per location. No Azure Maps account needed — cost is included in Fabric capacity.

| Field | Type | Description |
|-------|------|-------------|
| `dateTime` | datetime | Observation time (ISO 8601) |
| `description` | string | Weather condition phrase (e.g., "Partly cloudy") |
| `iconCode` | int | Numeric icon identifier |
| `hasPrecipitation` | boolean | Whether precipitation is occurring |
| `temperature` | object | `{ "value": float, "unit": string }` — current temperature |
| `realFeelTemperature` | object | RealFeel™ temperature |
| `realFeelTemperatureShade` | object | RealFeel™ in shade |
| `relativeHumidity` | int | Humidity percentage (0–100) |
| `dewPoint` | object | Dew point temperature |
| `wind` | object | `{ "speed": { "value", "unit" }, "direction": { "degrees", "localizedDescription" } }` |
| `windGust` | object | Wind gust speed and direction |
| `uvIndex` | int | UV radiation strength |
| `visibility` | object | Visibility distance |
| `cloudCover` | int | Cloud cover percentage (0–100) |
| `pressure` | object | Atmospheric pressure |
| `precipitationSummary` | object | Precipitation totals over past 1/6/12/24 hours |
| `temperatureSummary` | object | Temperature min/max over past 6/12/24 hours |
| `daytime` | boolean | `true` = day, `false` = night |

> **Tip:** For Filter/Aggregate on nested fields (e.g., `temperature.value`), use the `Expand` operator first or reference via `columnPath`. For simple comparisons, use top-level fields like `relativeHumidity`, `uvIndex`, `cloudCover`.
