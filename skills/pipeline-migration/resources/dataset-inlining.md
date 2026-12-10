# Dataset Inlining — Synapse Datasets → Fabric Inline Activity Properties

Synapse pipelines reference datasets as separate workspace items. Fabric Data Factory has no standalone Dataset items — dataset properties are declared inline inside each activity's `typeProperties` (source, sink, or dataset block).

This file explains how to extract dataset properties from Synapse and embed them directly into pipeline activity JSON.

---

## Why Inlining Is Required

| Synapse | Fabric |
|---|---|
| Dataset is a separate JSON resource with its own name | No Dataset item type in Fabric |
| Activity references dataset by `referenceName` | Activity carries all connector settings inline |
| Dataset can be reused across multiple activities | Each activity carries its own copy of the settings |

> If a Synapse dataset is reused by 5 Copy activities, you must inline its properties into all 5 activities in Fabric.

---

## How to Get Dataset Definitions from Synapse

```python
import requests

SYNAPSE_TOKEN = "<synapse-data-plane-token>"
SYNAPSE_ENDPOINT = "https://myworkspace.dev.azuresynapse.net"
headers = {"Authorization": f"Bearer {SYNAPSE_TOKEN}"}

def get_all_datasets():
    url = f"{SYNAPSE_ENDPOINT}/datasets?api-version=2020-12-01"
    items = []
    while url:
        r = requests.get(url, headers=headers)
        r.raise_for_status()
        data = r.json()
        items.extend(data.get("value", []))
        url = data.get("nextLink")
    return items

def build_dataset_map(datasets: list) -> dict:
    """Return {datasetName: datasetProperties} for lookup during inlining."""
    return {d["name"]: d["properties"] for d in datasets}

datasets = get_all_datasets()
dataset_map = build_dataset_map(datasets)
```

---

## Activity → Dataset Slot Mapping

Different activity types reference datasets in different slots:

| Activity Type | Dataset Slot | `typeProperties` Key |
|---|---|---|
| `Copy` (source) | Source dataset | `source.storeSettings` + `source.formatSettings` |
| `Copy` (sink) | Sink dataset | `sink.storeSettings` + `sink.formatSettings` |
| `Lookup` | Dataset | `dataset` |
| `GetMetadata` | Dataset | `dataset` (or inlined storeSettings) |
| `Delete` | Dataset | `dataset` |

---

## Inlining Patterns by Connector

See [dataset-inlining-inlining-patterns-by-connector.md](dataset-inlining-inlining-patterns-by-connector.md): Parquet on ADLS Gen2; CSV / DelimitedText on Azure Blob Storage; Azure SQL Table.

## Python Inlining Helper

See [dataset-inlining-python-inlining-helper.md](dataset-inlining-python-inlining-helper.md).

(Continued in [dataset-inlining-connection-reference-placement.md](dataset-inlining-connection-reference-placement.md).)

## Dataset Parameters

Some Synapse datasets use parameters (e.g., dynamic file paths). When inlining, incorporate the parameter values into the activity's `typeProperties` directly or via pipeline expression:

**Synapse Dataset with parameter:**
```json
{
  "type": "Parquet",
  "parameters": {
    "folderPath": { "type": "String" }
  },
  "typeProperties": {
    "location": {
      "type": "AzureBlobFSLocation",
      "fileSystem": "raw",
      "folderPath": {
        "value": "@dataset().folderPath",
        "type": "Expression"
      }
    }
  }
}
```

**Fabric — Inline with pipeline expression:**
```json
{
  "source": {
    "type": "ParquetSource",
    "storeSettings": {
      "type": "AzureBlobFSReadSettings",
      "recursive": false,
      "wildcardFolderPath": {
        "value": "@pipeline().parameters.folderPath",
        "type": "Expression"
      }
    }
  }
}
```

> Replace `@dataset().paramName` with the actual pipeline parameter or expression that the activity was passing to the dataset at runtime.

---

## Connection Reference Placement in Fabric Data Pipeline JSON

See [dataset-inlining-connection-reference-placement.md](dataset-inlining-connection-reference-placement.md): Same-System Copy (source and sink share one connection); Cross-System Copy (source and sink use different connections).
