# dataset-inlining: Connection Reference Placement in Fabric Data Pipeline JSON

> **Read `resources/dataset-inlining.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Connection Reference Placement in Fabric Data Pipeline JSON](#connection-reference-placement-in-fabric-data-pipeline-json)
- [Same-System Copy (source and sink share one connection)](#same-system-copy-source-and-sink-share-one-connection)
- [Cross-System Copy (source and sink use different connections)](#cross-system-copy-source-and-sink-use-different-connections)

---

## Connection Reference Placement in Fabric Data Pipeline JSON

In Fabric Data Pipeline JSON, `linkedService` is a **root-level property of the activity** — a sibling of `typeProperties`, not nested inside `source` or `sink`:

```json
{
  "name": "CopyData",
  "type": "Copy",
  "typeProperties": {
    "source": { "type": "ParquetSource", "storeSettings": { "..." : "..." } },
    "sink":   { "type": "ParquetSink",   "storeSettings": { "..." : "..." } }
  },
  "linkedService": { "referenceName": "MyADLSConnection", "type": "LinkedServiceReference" }
}
```

The same rule applies to `GetMetadata`, `Lookup`, and `Delete` activities.

### Same-System Copy (source and sink share one connection)

A single `activity.linkedService` covers both sides:

```json
{
  "name": "CopyBlobToBlob",
  "type": "Copy",
  "typeProperties": {
    "source": { "type": "ParquetSource", "storeSettings": { "type": "AzureBlobFSReadSettings" } },
    "sink":   { "type": "ParquetSink",   "storeSettings": { "type": "AzureBlobFSWriteSettings" } }
  },
  "linkedService": { "referenceName": "ADLSGen2Connection", "type": "LinkedServiceReference" }
}
```

### Cross-System Copy (source and sink use different connections)

The source connection goes to the activity root (`activity.linkedService`). The sink connection is embedded directly inside the `sink` block, since only one root-level `linkedService` key exists:

```json
{
  "name": "CopySqlToParquet",
  "type": "Copy",
  "typeProperties": {
    "source": {
      "type": "AzureSqlSource",
      "queryTimeout": "02:00:00"
    },
    "sink": {
      "type": "ParquetSink",
      "storeSettings": { "type": "AzureBlobFSWriteSettings" },
      "linkedService": { "referenceName": "ADLSGen2Connection", "type": "LinkedServiceReference" }
    }
  },
  "linkedService": { "referenceName": "AzureSqlConnection", "type": "LinkedServiceReference" }
}
```

The Python inlining helper (`inline_dataset`) applies this pattern automatically: when source and sink resolve to the same Fabric connection name a single root key is emitted; when they differ the source connection goes to `activity["linkedService"]` and the sink connection is written into `typeProperties.sink.linkedService`.
