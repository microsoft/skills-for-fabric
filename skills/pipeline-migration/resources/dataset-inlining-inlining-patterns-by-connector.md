# dataset-inlining: Inlining Patterns by Connector

> **Read `resources/dataset-inlining.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Inlining Patterns by Connector](#inlining-patterns-by-connector)
- [Parquet on ADLS Gen2](#parquet-on-adls-gen2)
- [CSV / DelimitedText on Azure Blob Storage](#csv--delimitedtext-on-azure-blob-storage)
- [Azure SQL Table](#azure-sql-table)
- [Delta Lake on ADLS Gen2](#delta-lake-on-adls-gen2)
- [Binary (File Copy — no format parsing)](#binary-file-copy--no-format-parsing)

## Inlining Patterns by Connector

### Parquet on ADLS Gen2

**Synapse Dataset (`properties`):**
```json
{
  "type": "Parquet",
  "linkedServiceName": {
    "referenceName": "AzureDataLakeStorage1",
    "type": "LinkedServiceReference"
  },
  "typeProperties": {
    "location": {
      "type": "AzureBlobFSLocation",
      "fileSystem": "raw",
      "folderPath": "sales/orders",
      "fileName": "orders.parquet"
    },
    "compressionCodec": "snappy"
  }
}
```

**Fabric Copy Activity — Source inline:**
```json
{
  "source": {
    "type": "ParquetSource",
    "storeSettings": {
      "type": "AzureBlobFSReadSettings",
      "recursive": false
    }
  }
}
```

**Fabric Copy Activity — fully inlined** (connection and location in-place). Note that `linkedService` is a **root-level activity property**, a sibling of `typeProperties` (which contains `source`/`sink`) — *not* nested inside `source`:

```json
{
  "name": "CopyParquet",
  "type": "Copy",
  "typeProperties": {
    "source": {
      "type": "ParquetSource",
      "storeSettings": {
        "type": "AzureBlobFSReadSettings",
        "recursive": false,
        "fileSystem": "raw",
        "folderPath": "path/to/data"
      }
    },
    "sink": { "type": "ParquetSink" }
  },
  "linkedService": {
    "referenceName": "AzureDataLakeStorage1",
    "type": "LinkedServiceReference"
  }
}
```

> Fabric Data Factory has no Dataset item type. The `inputs`/`outputs` arrays and `DatasetReference` objects from Synapse are removed entirely during inlining — connection and location settings move inline into the activity.

> The `linkedServiceName.referenceName` from the Synapse dataset becomes the Fabric connection name in the activity's `linkedService` or dataset block.

---

### CSV / DelimitedText on Azure Blob Storage

**Synapse Dataset:**
```json
{
  "type": "DelimitedText",
  "linkedServiceName": {
    "referenceName": "AzureBlobStorage1",
    "type": "LinkedServiceReference"
  },
  "typeProperties": {
    "location": {
      "type": "AzureBlobStorageLocation",
      "container": "landing",
      "folderPath": "incoming",
      "fileName": "data.csv"
    },
    "columnDelimiter": ",",
    "rowDelimiter": "\n",
    "quoteChar": "\"",
    "escapeChar": "\\",
    "firstRowAsHeader": true,
    "nullValue": "NULL"
  }
}
```

**Fabric Copy Source inline:**
```json
{
  "source": {
    "type": "DelimitedTextSource",
    "storeSettings": {
      "type": "AzureBlobStorageReadSettings",
      "recursive": false
    },
    "formatSettings": {
      "type": "DelimitedTextReadSettings"
    }
  }
}
```

---

### Azure SQL Table

**Synapse Dataset:**
```json
{
  "type": "AzureSqlTable",
  "linkedServiceName": {
    "referenceName": "AzureSqlDB_Sales",
    "type": "LinkedServiceReference"
  },
  "typeProperties": {
    "schema": "dbo",
    "table": "Orders"
  }
}
```

**Fabric Copy Sink inline:**
```json
{
  "sink": {
    "type": "AzureSqlSink",
    "writeBehavior": "upsert",
    "upsertSettings": {
      "useTempDB": true,
      "keys": ["OrderId"]
    },
    "tableOption": "autoCreate",
    "disableMetricsCollection": false
  }
}
```

---

### Delta Lake on ADLS Gen2

**Synapse Dataset:**
```json
{
  "type": "Parquet",
  "linkedServiceName": {
    "referenceName": "AzureDataLakeStorage1",
    "type": "LinkedServiceReference"
  },
  "typeProperties": {
    "location": {
      "type": "AzureBlobFSLocation",
      "fileSystem": "silver",
      "folderPath": "products"
    }
  }
}
```

**Fabric Copy Sink (Delta):**
```json
{
  "sink": {
    "type": "ParquetSink",
    "storeSettings": {
      "type": "AzureBlobFSWriteSettings"
    },
    "formatSettings": {
      "type": "ParquetWriteSettings"
    }
  }
}
```

> For true Delta Lake tables in Fabric, consider writing via a `TridentNotebook` activity using `delta.write()` — it gives full ACID semantics including schema evolution, merge, and table history.

---

### Binary (File Copy — no format parsing)

```json
{
  "source": {
    "type": "BinarySource",
    "storeSettings": {
      "type": "AzureBlobFSReadSettings",
      "recursive": true,
      "deleteFilesAfterCompletion": false
    }
  },
  "sink": {
    "type": "BinarySink",
    "storeSettings": {
      "type": "AzureBlobFSWriteSettings"
    }
  }
}
```

---
