# EVENTSTREAM-AUTHORING-CORE: Eventstream Resource Model, Source Configuration, Operator Type Catalog (API-Supported)

> **Read `common/EVENTSTREAM-AUTHORING-CORE.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Eventstream Resource Model](#eventstream-resource-model)
- [Graph Flow](#graph-flow)
- [Eventstream Properties](#eventstream-properties)
- [Source Configuration](#source-configuration)
- [Source Type Catalog (API-Supported)](#source-type-catalog-api-supported)
- [Source Node Schema](#source-node-schema)
- [Sources Not in Official API Template](#sources-not-in-official-api-template)
- [Operator Type Catalog (API-Supported)](#operator-type-catalog-api-supported)
- [AggregateFunction Enum Values](#aggregatefunction-enum-values)
- [Operator Node Schema](#operator-node-schema)
- [FilterOperatorType Enum Values](#filteroperatortype-enum-values)
- [Aggregate vs GroupBy — Schema Difference](#aggregate-vs-groupby--schema-difference)
- [Window Types (for GroupBy)](#window-types-for-groupby)
- [Literal Data Types](#literal-data-types)
- [Filter Operator Example](#filter-operator-example)
- [GroupBy Operator Example (Tumbling Window)](#groupby-operator-example-tumbling-window)
- [Join Operator Example](#join-operator-example)
- [ManageFields Operator Example](#managefields-operator-example)
- [SQL Operator Example](#sql-operator-example)
- [CDC Sources — SQL Routing Pattern](#cdc-sources--sql-routing-pattern)
- [Aggregate Operator Example](#aggregate-operator-example)
- [Expand Operator Example](#expand-operator-example)
- [Preview Operators](#preview-operators)

## Eventstream Resource Model

An Eventstream is a **graph-based real-time event ingestion and routing pipeline** in Microsoft Fabric's Real-Time Intelligence experience. Its topology consists of four node types connected by `inputNodes` references:

| Node Type | Role | Direction |
|-----------|------|-----------|
| **Source** | Ingests events into the pipeline | Entry point |
| **Operator** | Transforms events in-flight (filter, aggregate, join, etc.) | Middle |
| **Stream** | Publishes processed events (DefaultStream or DerivedStream) | Middle / Output |
| **Destination** | Routes events to a Fabric item or external endpoint | Exit point |

### Graph Flow

```text
Source → DefaultStream → [Operator(s)] → Destination(s)
                                       → DerivedStream → Destination(s)
```

**Topology optimization**: Push-based destinations (Lakehouse, Eventhouse, Custom Endpoint) can connect directly to an operator's output via `inputNodes` — a DerivedStream in between is **not required**. Use a DerivedStream only when you need the operator's output to be published to Real-Time Hub or consumed by multiple downstream nodes.

Nodes reference their inputs via `inputNodes: [{"name": "<upstream-node-name>"}]`.

### Eventstream Properties

| Property | Type | Default | Range | Description |
|----------|------|---------|-------|-------------|
| `retentionTimeInDays` | Integer | 1 | 1–90 | How long events are retained |
| `eventThroughputLevel` | Enum | `Low` | `Low`, `Medium`, `High` | Throughput tier |

---

## Source Configuration

### Source Type Catalog (API-Supported)

29 source types are available via the REST API `type` enum (per the official `microsoft/fabric-event-streams` template, verified 2026-07):

| Category | Type Enum | Description | Key Properties |
|----------|-----------|-------------|----------------|
| **Azure Messaging** | `AzureEventHub` | Azure Event Hubs — high-volume event ingestion | `dataConnectionId`, `consumerGroupName`, `inputSerialization` |
| | `AzureEventHubExtended` | Azure Event Hubs with additional start-position controls | `dataConnectionId`, `consumerGroupName`, `startPosition` (canonical template shows `Earliest`; consult Learn for other supported values) |
| | `AzureIoTHub` | Azure IoT Hub — device telemetry | `dataConnectionId`, `consumerGroupName`, `inputSerialization` |
| | `AzureServiceBus` | Azure Service Bus (Topic or Queue) | `dataConnectionId`, `serviceBusType` (`Topic`/`Queue`), `topicOrQueueName`, `subscriptionName` (Topic mode only) |
| **Change Data Capture** | `AzureSQLDBCDC` | Azure SQL Database CDC | `dataConnectionId`, `tableName`, `decimalHandlingMode` |
| | `AzureSQLMIDBCDC` | Azure SQL Managed Instance CDC | `dataConnectionId`, `tableName`, `decimalHandlingMode` |
| | `AzureCosmosDBCDC` | Azure Cosmos DB CDC | `dataConnectionId`, `containerName`, `databaseName`, `offsetPolicy` |
| | `MongoDBCDC` | MongoDB CDC (self-hosted or Atlas) | `dataConnectionId`, `includedDatabases`, `includedCollections`, `snapshotMode` |
| | `MySQLCDC` | MySQL database CDC | `dataConnectionId`, `tableName`, `serverId`, `port`, `decimalHandlingMode`, `snapshotLockingMode` |
| | `PostgreSQLCDC` | PostgreSQL database CDC | `dataConnectionId`, `tableName`, `slotName`, `port`, `decimalHandlingMode`, `publicationName`, `publicationAutoCreateMode` |
| | `SQLServerOnVMDBCDC` | SQL Server on VM CDC | `dataConnectionId`, `tableName`, `decimalHandlingMode` |
| **Cloud Streaming** | `ApacheKafka` | Apache Kafka (self-hosted) | `dataConnectionId`, `topic`, `consumerGroupName`, `autoOffsetReset`, `saslMechanism`, `securityProtocol` |
| | `ConfluentCloud` | Confluent Cloud for Apache Kafka | `dataConnectionId`, `topic`, `consumerGroupName`, `autoOffsetReset` |
| | `AmazonKinesis` | Amazon Kinesis Data Streams | `dataConnectionId`, `region`, `startPosition`, `startTimestamp` |
| | `AmazonMSKKafka` | Amazon Managed Streaming for Kafka | `dataConnectionId`, `topic`, `consumerGroupName`, `autoOffsetReset`, `saslMechanism`, `securityProtocol` |
| | `GooglePubSub` | Google Cloud Pub/Sub | `dataConnectionId` |
| **Azure Services** | `AzureEventGridNamespace` | Azure Event Grid Namespace | `namespaceResourceId`, `topic` |
| | `AzureDataExplorer` | Azure Data Explorer (Kusto) | `dataConnectionId`, `databaseName`, `tableNames` |
| | `AzureBlobStorageEvents` | Azure Blob Storage change events (multiple storage accounts per source) | `azureBlobStorageEvents[]` (each with `id`, `azureResourceId`, `includedEventTypes[]`), `streamEvents` |
| **IoT / Messaging** | `Mqtt` | MQTT broker | `dataConnectionId`, `serverVersion`, `topic` |
| | `SolacePubSub` | Solace PubSub+ broker | `dataConnectionId`, `pubSubType`, `messageVpnName`, `topics`, `queue`, `mapUserProperties`, `mapSolaceProperties` |
| | `RealTimeWeather` | Live weather for a GPS coordinate (Azure Maps, updated every minute, no extra Azure subscription needed) | `latitude` (float), `longitude` (float) |
| **HTTP / Polling** | `Http` | HTTP polling source — periodically fetches from an HTTP endpoint | `dataConnectionId`, `method`, `requestHeaders[]`, `requestParameters[]`, `requestBody`, `pollIntervalMs`, `maxRetries`, `retryBackoffMs`, `retriableHttpStatusCodes` |
| **Custom** | `CustomEndpoint` | Custom app or Kafka client via connection string. Also the documented pattern for **Azure IoT Operations** ingestion (Learn overview) — no dedicated `AzureIoTOperations` type is present in the canonical template | (empty — connection-string based) |
| **Sample** | `SampleData` | Built-in sample data generators | `type`: one of `Bicycles`, `YellowTaxi`, `StockMarket`, `Buses`, `SP500Stocks`, `SemanticModelLogs` |
| **Fabric System Events** | `FabricCapacityOverviewEvents` | Fabric capacity state / summary events | `eventScope` (`Capacity`), `capacityId`, `includedEventTypes[]` (`Microsoft.Fabric.Capacity.State`, `Microsoft.Fabric.Capacity.Summary`), `filters[]` |
| | `FabricWorkspaceItemEvents` | Workspace item create/update/delete events | `eventScope`, `workspaceId`, `includedEventTypes[]`, `filters[]` |
| | `FabricJobEvents` | Fabric job lifecycle events | `eventScope`, `workspaceId`, `itemId`, `includedEventTypes[]`, `filters[]` |
| | `FabricOneLakeEvents` | OneLake file/folder change events | `tenantId`, `workspaceId`, `itemId`, `oneLakePaths[]`, `includedEventTypes[]`, `filters[]` |

> **Note**: The current canonical template uses `FabricCapacityOverviewEvents`; older Learn revisions referenced `FabricCapacityUtilizationEvents` (which was not present in the earlier template — see previous audit notes). If your CI/CD templates or stored definitions still reference the older name, update them to `FabricCapacityOverviewEvents` before their next redeploy. `AzureServiceBus`, `Http`, `MongoDBCDC`, `AzureEventHubExtended`, and `AzureBlobStorageEvents` are five newly template-supported types (2026-07 quarterly audit); `FabricCapacityOverviewEvents` is the currently template-supported capacity-events type.

### Source Node Schema

```json
{
  "name": "<unique-name>",
  "type": "<SourceTypeEnum>",
  "properties": {
    "dataConnectionId": "<cloud-connection-guid>",
    "consumerGroupName": "$Default",
    "inputSerialization": {
      "type": "Json",
      "properties": { "encoding": "UTF8" }
    }
  }
}
```

- `id` (UUID): Optional on CREATE, required on UPDATE — system-generated.
- `dataConnectionId`: References a Fabric cloud connection. Required for most source types.
- `consumerGroupName`: Applies to Event Hub, IoT Hub, and Kafka-based sources.
- `inputSerialization`: Encoding of incoming events (`Json`, `Csv`, `Avro`).

### Sources Not in Official API Template

5 sources remain available in the Fabric UI but are not present in the official `eventstream-definition.json` template: **Anomaly Detection**, **Cribl**, **Azure IoT Operations** (typically wired via the `CustomEndpoint` source pattern per Learn overview), **Oracle Database CDC** (preview), and **Mirrored Database Change Feed** (preview).

---

### Operator Type Catalog (API-Supported)

8 operator types are available via the REST API `type` enum:

| Type | Purpose | Key Properties |
|------|---------|----------------|
| `Filter` | Select rows matching conditions | `conditions[]` with column reference, `operatorType`, value; **`value.dataType` must match the source column type** — see Literal Data Types table |
| `Aggregate` | Compute aggregates with partitioning | `aggregations[]` with `aggregateFunction`, `partitionBy`, **`duration`** (flat — NOT inside a `window` object) |
| `GroupBy` | Group by columns + aggregate within time window | `aggregations[]`, `groupBy[]`, `window` (with nested `type` + `properties.duration`) |
| `Join` | Combine two streams on a matching key | `joinType`, `joinOn[]`, `duration` |
| `ManageFields` | Rename, cast, or compute columns | `columns[]` with `type` (Rename/Cast/FunctionCall) + `alias` |
| `Union` | Merge streams with matching schemas | Input from multiple `inputNodes` |
| `Expand` | Flatten **arrays** into individual rows | `column`, `ignoreMissingOrEmpty`; **column must be array-type** — nested objects/records are rejected at runtime |
| `SQL` | Streaming SQL (Azure Stream Analytics syntax) | `query` — `SELECT...INTO...FROM` with windowing; **inputNodes must be Stream-type** (see gotcha #21) |

### AggregateFunction Enum Values

The `aggregateFunction` property on Aggregate and GroupBy operators accepts these exact values (case-sensitive):

| Value | Alias NOT Accepted |
|-------|-------------------|
| `Average` | — |
| `Sum` | — |
| `Count` | — |
| `Minimum` | `Min` ❌ is rejected |
| `Maximum` | `Max` ❌ is rejected |

### Operator Node Schema

```json
{
  "name": "<unique-name>",
  "type": "<OperatorTypeEnum>",
  "inputNodes": [{"name": "<upstream-node>"}],
  "properties": { },
  "inputSchemas": []
}
```

### FilterOperatorType Enum Values

The `operatorType` property on Filter conditions accepts these exact values:

| Value | Meaning |
|-------|---------|
| `GreaterThan` | `>` |
| `LessThan` | `<` |
| `GreaterThanOrEqual` | `>=` |
| `LessThanOrEqual` | `<=` |
| `NotEqual` | `!=` |

> **Note**: No `EqualTo` / `Equal` / `Equals` enum has been confirmed to work. For integer equality (e.g., `x == 0`), use `LessThan` with value `1` as a workaround.

### Aggregate vs GroupBy — Schema Difference

**Aggregate** uses a flat `duration` per aggregation entry:
```json
{ "aggregateFunction": "Sum", "column": {...}, "alias": "SUM_x",
  "partitionBy": [{...}], "duration": { "value": 1, "unit": "Minute" } }
```

**GroupBy** uses a nested `window` object at the properties level:
```json
"properties": { "aggregations": [...], "groupBy": [...],
  "window": { "type": "Tumbling", "properties": { "duration": {...}, "offset": {...} } } }
```

These are NOT interchangeable. Using `window` on Aggregate or `duration` on GroupBy will fail.

### Window Types (for GroupBy)

| Window | Behaviour |
|--------|-----------|
| `Tumbling` | Fixed-size, non-overlapping intervals. Properties: `duration` (value + unit), `offset` |
| `Hopping` | Fixed-size, overlapping intervals. Properties: `duration`, `hop` |
| `Sliding` | Triggered by events, not wall-clock time |

### Literal Data Types

When building Filter conditions (or any operator property with a `value` literal), the `dataType` field **must** match the source column's actual type. There is no implicit type coercion — a type mismatch causes runtime errors and a blank operator in the UI.

| Source Column Type | `dataType` Value | Example `value` |
|--------------------|------------------|-----------------|
| int / integer      | `BigInt`         | `"100"`         |
| float / double     | `Float`          | `"50.0"`        |
| string / varchar   | `Nvarchar(max)`  | `"active"`      |
| datetime           | `DateTime`       | `"2025-01-01T00:00:00Z"` |
| boolean            | `Bit`            | `"true"`        |

> All values are passed as strings regardless of type. The `dataType` tells the engine how to interpret and compare the value.

### Filter Operator Example

```json
{
  "name": "HighTempFilter",
  "type": "Filter",
  "inputNodes": [{"name": "myEventstream-stream"}],
  "properties": {
    "conditions": [{
      "column": {
        "node": null,
        "columnName": "temperature",
        "columnPath": null,
        "expressionType": "ColumnReference"
      },
      "operatorType": "GreaterThan",
      "value": {
        "dataType": "Float",
        "value": "30.0",
        "expressionType": "Literal"
      }
    }]
  }
}
```

### GroupBy Operator Example (Tumbling Window)

```json
{
  "name": "AvgTempPerRoom",
  "type": "GroupBy",
  "inputNodes": [{"name": "myEventstream-stream"}],
  "properties": {
    "aggregations": [{
      "aggregateFunction": "Average",
      "column": {
        "node": null,
        "columnName": "temperature"
      },
      "alias": "AvgTemp"
    }],
    "groupBy": [{
      "node": null,
      "columnName": "roomId"
    }],
    "window": {
      "type": "Tumbling",
      "properties": {
        "duration": { "value": 5, "unit": "Minute" },
        "offset": { "value": 1, "unit": "Minute" }
      }
    }
  }
}
```

### Join Operator Example

```json
{
  "name": "SensorJoin",
  "type": "Join",
  "inputNodes": [{"name": "FilteredStream"}, {"name": "ReferenceStream"}],
  "properties": {
    "joinType": "Inner",
    "joinOn": [{
      "left": { "node": "leftNodeName", "columnName": "deviceId" },
      "right": { "node": "rightNodeName", "columnName": "deviceId" }
    }],
    "duration": { "value": 1, "unit": "Minute" }
  }
}
```

### ManageFields Operator Example

```json
{
  "name": "FieldTransforms",
  "type": "ManageFields",
  "inputNodes": [{"name": "myEventstream-stream"}],
  "properties": {
    "columns": [
      {
        "type": "Rename",
        "properties": {
          "column": { "node": null, "columnName": "temp" }
        },
        "alias": "temperature_celsius"
      },
      {
        "type": "Cast",
        "properties": {
          "targetDataType": "BigInt",
          "column": { "node": null, "columnName": "sensorId" }
        },
        "alias": "sensor_id_int"
      }
    ]
  }
}
```

### SQL Operator Example

```json
{
  "name": "SqlTransform",
  "type": "SQL",
  "inputNodes": [{"name": "myEventstream-stream"}],
  "properties": {
    "query": "SELECT deviceId, AVG(temperature) AS avg_temp INTO [OutputStream] FROM [myEventstream-stream] GROUP BY deviceId, TumblingWindow(minute, 5)"
  }
}
```

### CDC Sources — SQL Routing Pattern

When using CDC sources (e.g., `AzureSQLDBCDC`), events arrive in **Debezium envelope format** with nested `schema` and `payload` objects. The `payload` contains:
- `op`: operation type (`r`=read/snapshot, `c`=create, `u`=update, `d`=delete)
- `before`: row state before change (null for inserts/snapshots)
- `after`: row state after change (null for deletes)
- `source.table`: the originating table name

**Use the SQL operator to flatten and route CDC events by table:**

```sql
-- Route and flatten Orders
SELECT
    payload.op AS cdc_operation,
    payload.after.OrderId AS OrderId,
    payload.after.CustomerId AS CustomerId,
    payload.after.Status AS Status,
    payload.source.[table] AS source_table,
    EventProcessedUtcTime
INTO [LHOrders]
FROM [CdcStream]
WHERE payload.source.[table] = 'Orders'

-- Route and flatten Products to a separate destination
SELECT
    payload.op AS cdc_operation,
    payload.after.ProductId AS ProductId,
    payload.after.ProductName AS ProductName,
    payload.source.[table] AS source_table,
    EventProcessedUtcTime
INTO [LHProducts]
FROM [CdcStream]
WHERE payload.source.[table] = 'Products'
```

**Design notes:**
- **Dot notation** (`payload.after.ColumnName`) extracts nested Debezium fields into flat columns
- **`payload.source.[table]`** requires bracket escaping because `table` is a reserved word
- **Delete events** have null `after` — all extracted `after.*` columns will be empty
- **Multiple `INTO` clauses** in a single SQL operator route to different destination nodes
- **Without flattening**, Lakehouse destinations drop the nested `payload` — only metadata columns (`EventProcessedUtcTime`, `PartitionId`) survive. Eventhouse preserves the raw payload as `dynamic` columns
- **DeltaFlow (Preview)** automates this flattening and routing via the portal UI; REST API support is not yet documented

### Aggregate Operator Example

```json
{
  "name": "AvgByDevice",
  "type": "Aggregate",
  "inputNodes": [{"name": "myEventstream-stream"}],
  "properties": {
    "aggregations": [{
      "aggregateFunction": "Average",
      "column": { "node": null, "columnName": "temperature" },
      "alias": "AVG_temperature",
      "partitionBy": [{ "node": null, "columnName": "deviceId" }],
      "duration": { "value": 1, "unit": "Minute" }
    }]
  }
}
```

### Expand Operator Example

> **Expand only works on array-type columns.** If the column is a nested object/record (e.g., `temperatureSummary: { past6Hours: {...} }`), Expand will fail at runtime with: *"The column referenced is invalid because it is not of the same type as the upstream."* Use SQL with dot notation (e.g., `temperature.value`) to extract nested object fields instead.

```json
{
  "name": "FlattenTags",
  "type": "Expand",
  "inputNodes": [{"name": "myEventstream-stream"}],
  "properties": {
    "column": { "node": null, "columnName": "tags" },
    "ignoreMissingOrEmpty": true
  }
}
```

### Preview Operators

No operators are currently known to be UI-only / preview. The SQL operator was previously preview but is now confirmed in the official API template.
