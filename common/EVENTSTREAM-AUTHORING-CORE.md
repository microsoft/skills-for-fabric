# EVENTSTREAM-AUTHORING-CORE.md — Eventstream Topology and Lifecycle Patterns for Fabric

> **Purpose**: Shared reference for Eventstream authoring skills. Covers the Eventstream resource model, source configuration, operator (transformation) types, destination configuration, stream types, item definitions, and lifecycle management via the Fabric REST API.
> **Language-agnostic** — all API references are raw REST specifications (verb, URL, headers, payload). No CLI commands or SDK code.
> **Schema source**: Property schemas are aligned with the official [`eventstream-definition.json`](https://github.com/microsoft/fabric-event-streams/blob/main/API%20Templates/eventstream-definition.json) template from `microsoft/fabric-event-streams`.

---

## Eventstream Resource Model

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md): Graph Flow; Eventstream Properties.

## Source Configuration

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md): Source Type Catalog (API-Supported); Source Node Schema; Sources Not in Official API Template.

## Transformation Operators

### Operator Type Catalog (API-Supported)

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### AggregateFunction Enum Values

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### Operator Node Schema

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### Node Naming Rules

**All user-defined node names (sources, operators, destinations, DerivedStreams) MUST be:**
- **Alphanumeric only** — no underscores, hyphens, dots, or spaces
- **3–63 characters** long
- **Unique** within the topology

Use **PascalCase**: `EHStockAggregates`, `FilterPremium`, `LakehouseDest` (not `EH_stock_aggregates`, `filter-premium`)

> **Exception — DefaultStream names:** The platform auto-generates the DefaultStream name using the pattern `{eventstreamName}-stream` (e.g., `myEventstream-stream`). This system-generated name *may* contain hyphens — it is the only exception to the alphanumeric constraint. When referencing any stream in `inputNodes`, use the exact name from the topology.

> At runtime, the ASA engine generates internal identifiers by prefixing node names (e.g., `dst-`). Underscores in user-defined names cause rejection: *"Invalid output name. Please use only alphanumeric identifiers."*

### FilterOperatorType Enum Values

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### Aggregate vs GroupBy — Schema Difference

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### Window Types (for GroupBy)

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### Literal Data Types

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### Filter Operator Example

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### GroupBy Operator Example (Tumbling Window)

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### Join Operator Example

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### ManageFields Operator Example

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### SQL Operator Example

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### SQL Operator — Design Rules

The SQL operator uses Azure Stream Analytics (ASA) SQL syntax and has the following **by-design** requirements:

1. **`INTO [alias]` must match a downstream node name.** The `INTO` clause in the SQL query routes output to a named node in the topology. The alias must exactly match the `name` of a Destination or DerivedStream node that lists this SQL operator in its `inputNodes`. If no node matches the alias, the ASA engine rejects the query at activation with: *"The output {alias} used in the query was not defined."*

2. **`FROM [alias]` must match an upstream node name.** The `FROM` clause must reference the exact `name` of the stream listed in `inputNodes` (typically the DefaultStream or a DerivedStream).

3. **Input must be a Stream-type node.** The SQL operator's `inputNodes` must reference a `DefaultStream` or `DerivedStream` — not another operator (see Gotcha #21).

4. **SQL → DerivedStream → Destination is blocked.** A Destination cannot follow a DerivedStream that is fed by a SQL operator (see Gotcha #23). Use SQL → Destination directly, or SQL → DerivedStream for Real-Time Hub publishing only.

**Example topology showing correct alias alignment:**

```text
Source → DefaultStream("MainStream") → SQL(INTO [AlertStream]) → DerivedStream("AlertStream")
                                                                          ↑ names must match
```

### CDC Sources — SQL Routing Pattern

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### Aggregate Operator Example

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### Expand Operator Example

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### Preview Operators

See [EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md](EVENTSTREAM-AUTHORING-CORE-eventstream-resource-model.md).

### Choosing the Right Operator — Decision Tree

See [EVENTSTREAM-AUTHORING-CORE-operators-destinations-streams.md](EVENTSTREAM-AUTHORING-CORE-operators-destinations-streams.md).

### SQL Operator — Intent-to-Pattern Library

See [EVENTSTREAM-AUTHORING-CORE-operators-destinations-streams.md](EVENTSTREAM-AUTHORING-CORE-operators-destinations-streams.md): Tier 1: Simple Filtering (Low Risk ⭐); Tier 2: Time-Windowed Aggregation (Medium Risk ⭐⭐); Tier 3: Window Functions / Anomaly Detection (High Risk ⭐⭐⭐).

### SQL Operator — Error Troubleshooting

See [EVENTSTREAM-AUTHORING-CORE-operators-destinations-streams.md](EVENTSTREAM-AUTHORING-CORE-operators-destinations-streams.md).

### SQL Operator — Anti-Patterns

See [EVENTSTREAM-AUTHORING-CORE-operators-destinations-streams.md](EVENTSTREAM-AUTHORING-CORE-operators-destinations-streams.md).

## Destination Configuration

See [EVENTSTREAM-AUTHORING-CORE-operators-destinations-streams.md](EVENTSTREAM-AUTHORING-CORE-operators-destinations-streams.md): Destination Type Catalog (API-Supported); Destination Node Schema; Eventhouse Ingestion Modes.

## Stream Types

See [EVENTSTREAM-AUTHORING-CORE-operators-destinations-streams.md](EVENTSTREAM-AUTHORING-CORE-operators-destinations-streams.md): Stream Node Schema.

## Eventstream Lifecycle (REST API)

See [EVENTSTREAM-AUTHORING-CORE-eventstream-lifecycle-rest-api.md](EVENTSTREAM-AUTHORING-CORE-eventstream-lifecycle-rest-api.md): CRUD Endpoints; Definition Endpoints; Topology API Endpoints.

## Item Definitions and Deployment

See [EVENTSTREAM-AUTHORING-CORE-eventstream-lifecycle-rest-api.md](EVENTSTREAM-AUTHORING-CORE-eventstream-lifecycle-rest-api.md): Definition Structure; Create with Definition Payload; Compatibility Level.

## Gotchas and Limitations

| # | Issue | Cause | Workaround |
|---|-------|-------|------------|
| 1 | Max 11 combined sources + destinations | Limit applies only to CustomEndpoint sources and CustomEndpoint/Eventhouse-direct-ingestion destinations | Other types don't count toward this limit |
| 2 | Definition payload must be base64-encoded | API contract — raw JSON is rejected | Encode the `eventstream.json` content to base64 before submitting |
| 3 | Eventstream name with `_` or `.` breaks SQL operator | Known preview limitation | Avoid underscores and dots in Eventstream display names |
| 4 | `403 Forbidden` on create | Insufficient permissions | Caller needs Contributor role or higher on the workspace |
| 5 | Source with cloud connection fails | Identity lacks connection access | Grant the calling identity (user or SPN) access to the cloud connection |
| 6 | Eventhouse DirectIngestion fails | `connectionName` references a Fabric-managed data stream connection that can only be created via UI. Deploying with `connectionName: null` leaves destination in permanent error. | **Prefer `ProcessedIngestion` mode for API automation** (no data connection needed). If DirectIngestion is required, create the data connection via Eventhouse UI first, then reference its name. See *Eventhouse Ingestion Modes* section. |
| 7 | Update Definition returns `202 Accepted` | Long-running operation | Poll the `Location` header URL until completion |
| 8 | `FabricCapacityUtilizationEvents` is not in the current template | The current canonical template does not include `FabricCapacityUtilizationEvents`; the template-supported capacity-events type is `FabricCapacityOverviewEvents`. CI/CD templates or stored definitions that still reference the older name must be updated before their next redeploy. `AzureBlobStorageEvents`, previously flagged as "Learn-only," is now template-supported. | Replace `type: "FabricCapacityUtilizationEvents"` with `type: "FabricCapacityOverviewEvents"` in `eventstream.json` and submit an Update Definition. `AzureBlobStorageEvents` may now be used per the canonical template. |
| 9 | `429 Too Many Requests` | API throttling | Implement exponential backoff; respect `Retry-After` header |
| 10 | DerivedStream not visible in Real-Time Hub | Missing `inputSerialization` | Add `inputSerialization` to the DerivedStream properties |
| 11 | Destination tables are created on first data arrival | Destination tables (e.g., Lakehouse Delta tables, Eventhouse KQL tables) are not created until data actually flows through the pipeline | After deploying, allow time for the first events to arrive before querying destinations; the tables appear automatically once data flows |
| 12 | Throughput level change requires empty topology | Cannot change `eventThroughputLevel` while sources are active | Deploy an empty topology first (clear sources/operators/destinations), update the definition with the new throughput level, then redeploy the full topology |
| 13 | Only one DefaultStream per topology | API rejects definitions with multiple `DefaultStream` nodes | Use `DerivedStream` nodes (connected via operators) for additional stream branches |
| 14 | Eventhouse ProcessedIngestion destination requires `inputSerialization` | API rejects the destination without it | Add `"inputSerialization": {"type": "Json", "properties": {"encoding": "UTF8"}}` to the destination properties |
| 15 | No schema validation at deployment time | The API accepts Filter/Aggregate/GroupBy operators referencing columns that do not exist in the source (e.g., filtering on `speed` when the SampleData Bicycles schema only has `BikepointID`, `Street`, `Neighborhood`, `Latitude`) — deployment succeeds silently | Always verify operator column references against the actual source schema before deploying. See **Source Output Schemas** below |
| 16 | Create-with-definition is async (202, not 200) | `POST .../eventstreams` with a `definition` body returns `202 Accepted` + `Location` header for long-running operation polling — NOT `200 OK` | Poll the `Location` URL every 10-20s until `status` is `Succeeded` or `Failed`; `az rest` returns exit code 0 for 202 so check response status explicitly |
| 17 | Eventhouse `itemId` must be KQL Database ID | The `itemId` in Eventhouse destination properties must be the **KQL Database** GUID, not the Eventhouse item GUID. Error: "Unable to extract cluster URL from the Eventhouse KQL database item ID" | Look up the KQL Database ID via `GET .../kqlDatabases` or in the Fabric portal; `databaseName` must be the KQL DB display name |
| 18 | Join/Union operators unusable with multi-source topologies | API enforces: (1) only one `DefaultStream`, (2) `DerivedStream` must come from an operator output, (3) operators can't reference sources directly — this makes native Join/Union impossible with two separate sources | Use SQL operator with self-join (`FROM [stream] s1 JOIN [stream] s2`) or `UNION ALL` syntax within a single stream |
| 19 | Node names must be ≥3 characters | Names like `"LH"` or `"EH"` (2 chars) are rejected: "Property 'Name's value 'LH' is invalid" | Use descriptive names like `"LakehouseDest"`, `"FilterOp"`, `"EventhouseDest"` |
| 20 | Deleted Eventstream names have a cooldown period | After deleting an Eventstream, recreating with the same name fails with "ItemDisplayNameNotAvailableYet" for several minutes | Use unique suffixes (e.g., timestamps) or implement retry with backoff |
| 21 | SQL operator requires Stream-type parent node | Unlike other operators (Filter, ManageFields, etc.) which can chain directly from other operators, `SQL` requires its `inputNodes` to reference a `DefaultStream` or `DerivedStream` — not another operator. Error: "Operator 'SQL' must have parent(s) of type 'Stream'" | Insert a `DerivedStream` between the upstream operator and the SQL operator (e.g., Expand → DerivedStream → SQL) |
| 22 | `Min`/`Max` are not valid AggregateFunction enums | `"Min"` and `"Max"` are rejected. The correct values are `"Minimum"` and `"Maximum"`. See **AggregateFunction Enum Values** table above | Use `Minimum` and `Maximum` (not `Min`/`Max`) |
| 23 | SQL→DerivedStream→Destination path is blocked | A Destination node cannot be downstream of a path containing a SQL operator followed by a DerivedStream. Error: "Destination cannot be in a path that contains SQL operator followed by a derived stream" | Connect SQL directly to the Destination (no DerivedStream in between); use DerivedStream from SQL only for Real-Time Hub publishing with no downstream Destination |
| 24 | `EqualTo` is not a valid FilterOperatorType | The equality comparison enum is not confirmed. Known valid values: `GreaterThan`, `LessThan`, `GreaterThanOrEqual`, `LessThanOrEqual`, `NotEqual` | For integer equality (e.g., `x == 0`), use `LessThan` with value `1` as a workaround |
| 25 | Aggregate operator uses flat `duration`, not `window` | Unlike GroupBy which uses a nested `window` object, Aggregate requires `duration` as a direct property per aggregation entry. Using `window` on Aggregate causes "Required property 'duration' not found" | Use `"duration": { "value": N, "unit": "Minute" }` directly inside each aggregation |
| 26 | Data flow starts automatically after successful deployment | A correct topology begins processing events as soon as the `Create with Definition` POST succeeds (202 → completion). No manual portal activation is needed — this is by design | Ensure the topology is correct before deploying; incorrect definitions may deploy successfully but fail at runtime |
| 27 | Node names must be alphanumeric only (no underscores) | At runtime the ASA engine generates internal output identifiers by prefixing node names (e.g., `dst-`). If the node name contains underscores, the resulting identifier is rejected: *"Invalid output name 'dst-eh_stock_aggregates'. Please use only alphanumeric identifiers with [3-63] characters."* | Use PascalCase for ALL node names — sources, operators, destinations, and streams (e.g., `EHStockAggregates` not `EH_stock_aggregates`) |
| 28 | Expand operator requires array-type columns | Expand only works on columns that contain JSON arrays (e.g., `[{...}, {...}]`). Nested objects/records (e.g., `temperatureSummary: { past6Hours: {...} }`) are rejected at runtime: *"The column referenced is invalid because it is not of the same type as the upstream."* | Use SQL with dot notation to extract nested object fields (e.g., `SELECT temperature.value AS temp_c FROM [stream]`) |
| 29 | CDC Debezium events lose payload in Lakehouse destinations | CDC sources (e.g., `AzureSQLDBCDC`) emit Debezium-envelope JSON with deeply nested `schema` and `payload` objects. When sent directly to a Lakehouse Delta table, only flat metadata columns (`EventProcessedUtcTime`, `PartitionId`, `EventEnqueuedUtcTime`) survive — the nested payload is dropped. Eventhouse handles this correctly via `dynamic` columns | Use a SQL operator to flatten the Debezium payload before the Lakehouse destination (e.g., `SELECT payload.op, payload.after.CustomerId ... INTO [LHDest] FROM [stream]`), or enable DeltaFlow (Preview) which handles CDC-to-analytics transformation automatically |

### Source Output Schemas

See [EVENTSTREAM-AUTHORING-CORE-eventstream-lifecycle-rest-api.md](EVENTSTREAM-AUTHORING-CORE-eventstream-lifecycle-rest-api.md): SampleData Schemas; RealTimeWeather Schema.
