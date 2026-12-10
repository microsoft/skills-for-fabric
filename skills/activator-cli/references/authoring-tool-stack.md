# authoring: Tool Stack, Connection, Item CRUD

> **Read `references/authoring.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Tool Stack](#tool-stack)
- [Python Patterns](#python-patterns)
- [Connection](#connection)
- [Item CRUD](#item-crud)
- [Create — Request Body](#create--request-body)
- [ReflexEntities.json — Assembly Procedure](#reflexentitiesjson--assembly-procedure)
- [Examples](#examples)
- [Agent Integration Notes](#agent-integration-notes)

## Tool Stack
| Tool | Purpose |
|---|---|
| **az CLI** | Fabric authentication and REST API token acquisition |
| **curl** | Header-aware Fabric REST calls through the shared `fabric_lro` helper |
| **jq** | JSON filtering and decoded definition inspection |
| **python** | **MUST use for building ReflexEntities.json** — `json.dumps()` handles nested stringification correctly. PowerShell's `ConvertTo-Json` corrupts nested JSON strings. |

> ⚠️ **CRITICAL: Always use Python (not PowerShell) to build the ReflexEntities.json payload and the API request body.**

### Python Patterns

```python
import json, base64, uuid

# Stringify template → JSON string for definition.instance
instance_string = json.dumps(template_dict, separators=(',', ':'))

# Encode entities and write updateDefinition request body
payload_b64 = base64.b64encode(json.dumps(entities).encode('utf-8')).decode('utf-8')
body = json.dumps({"definition": {"parts": [{"path": "ReflexEntities.json", "payload": payload_b64, "payloadType": "InlineBase64"}]}})
with open('update-body.json', 'w', encoding='utf-8') as f:
    f.write(body)
# Then: az rest --method POST --url "...updateDefinition" --resource "https://api.fabric.microsoft.com" --body @update-body.json

# Decode a getDefinition response
response = json.loads(api_output)
for part in response['definition']['parts']:
    if part['path'] == 'ReflexEntities.json':
        entities = json.loads(base64.b64decode(part['payload']).decode('utf-8'))

# Generate GUIDs for uniqueIdentifier and step id fields
entity_id = str(uuid.uuid4())
```

---

## Connection

Use the shared authentication guidance in COMMON-CLI.md § Authentication Recipes (`../../../common/COMMON-CLI.md#authentication-recipes`). Resolve workspace and item IDs per COMMON-CLI.md § Finding Workspaces and Items in Fabric (`../../../common/COMMON-CLI.md#finding-workspaces-and-items-in-fabric`). Examples below assume `WS_ID` and `REFLEX_ID` are already resolved.

---

## Item CRUD

Use the shared mechanics in COMMON-CLI-recipes.md § Item CRUD Operations (`../../../common/COMMON-CLI-recipes.md#item-crud-operations`). Activator uses the `reflexes` endpoint rather than the generic `items` endpoint:

| Operation | Endpoint | Method | Scopes | Notes |
|---|---|---|---|---|
| Create | `/v1/workspaces/{workspaceId}/reflexes` | POST | `Reflex.ReadWrite.All` or `Item.ReadWrite.All` | Body **must** use `displayName` (see below). May return 202 LRO — use `fabric_lro` from COMMON-CLI |
| Update metadata | `/v1/workspaces/{workspaceId}/reflexes/{reflexId}` | PATCH | `Reflex.ReadWrite.All` or `Item.ReadWrite.All` | Follow COMMON-CLI metadata update pattern |
| Delete | `/v1/workspaces/{workspaceId}/reflexes/{reflexId}` | DELETE | `Reflex.ReadWrite.All` or `Item.ReadWrite.All` | Add `?hardDelete=true` for permanent deletion |
| `getDefinition` | `/v1/workspaces/{workspaceId}/reflexes/{reflexId}/getDefinition` | POST | `Reflex.ReadWrite.All` or `Item.ReadWrite.All` | Empty body required; may return 202 LRO — use `fabric_lro` |
| `updateDefinition` | `/v1/workspaces/{workspaceId}/reflexes/{reflexId}/updateDefinition` | POST | `Reflex.ReadWrite.All` or `Item.ReadWrite.All` | Use Python to build `update-body.json`, then follow COMMON-CLI updateDefinition pattern |

### Create — Request Body

The item envelope uses **`displayName`**, not `name`. Omitting it fails with HTTP 400 `DisplayName field is required`.

```bash
az rest --method post \
  --url "https://api.fabric.microsoft.com/v1/workspaces/${WS_ID}/reflexes" \
  --resource "https://api.fabric.microsoft.com" \
  --headers "Content-Type=application/json" \
  --body '{"displayName":"MyActivator","description":"Alerts on order volume"}'
```

> **`displayName` vs `name` — the two are not interchangeable.**
> `displayName` belongs to the **item envelope** (create and update-metadata bodies). `name` appears only **inside** `ReflexEntities.json` entity objects — rules, bindings, data sources, and action arguments — which is why `"name"` is by far the more common key in the rest of this skill. Do not carry it over to the create body.

In PowerShell, do **not** inline the JSON: the quoting is mangled before Fabric sees it and the create fails with `InvalidInput` / `Unexpected character encountered while parsing value`. Write the body to a file first, and always send `Content-Type` or the call fails with `UnsupportedMediaType`.

```powershell
'{"displayName":"MyActivator","description":"Alerts on order volume"}' |
  Set-Content -Path "$env:TEMP\create-reflex-body.json" -Encoding utf8
az rest --method post `
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/reflexes" `
  --resource "https://api.fabric.microsoft.com" `
  --headers "Content-Type=application/json" `
  --body "@$env:TEMP\create-reflex-body.json"
```

---

### ReflexEntities.json — Assembly Procedure

Build a JSON array of entities in order. Each needs a fresh GUID for `uniqueIdentifier`. For the hand-authored pull-source flows in this skill, use templateVersion `1.2.4`. For Eventstream sink-created flows, preserve the template version already present in the decoded Activator definition; those readbacks can use `1.1`.

**Step 1 — Container** (exactly 1):
- Type: `container-v1`. Use the container payload type that matches the source graph: `kqlQueries` for KQL sources, `rthSubscriptions` for Real-Time Hub workspace subscriptions, exact case-sensitive `pbiMetrics` for Power BI sources, or the service-created type already present in readback for Eventstream flows.
- All other entities reference this via `parentContainer.targetUniqueIdentifier`

**Step 2 — Data Source** (exactly 1, pick the right type):
- See eventstream-source.md (`authoring/eventstream-source.md`), kql-source.md (`authoring/kql-source.md`), dtb-source.md (`authoring/dtb-source.md`), real-time-hub-source.md (`authoring/real-time-hub-source.md`), or powerbi-source.md (`authoring/powerbi-source.md`) for the supported source workflows
- For hand-authored pull sources, set `parentContainer.targetUniqueIdentifier` → Container GUID
- For `eventstreamSource-v1`: do **not** start by hand-authoring the source. Create or update the Eventstream with an `Activator` destination first, then read the Activator definition and continue from the auto-created `eventstreamSource-v1` + SourceEvent entities. In public readback, those sink-created entities can appear without explicit `parentContainer`.
- For `kqlSource-v1`: the KQL query should return ALL data (do NOT pre-filter conditions — let the rule handle that). Must include `eventhouseItem`, `metadata`, and `queryParameters`. For Fabric Eventhouse/KQL DB sources, use `eventhouseItem: { itemId, workspaceId, itemType: "KustoDatabase" }`. For external ADX/Kusto sources, use `eventhouseItem: { clusterHostName, databaseName }`. **Before creating the Activator, run the KQL directly against the target source first and confirm the returned columns, timestamp field, and row shape are correct.** **Use `eventTimeSettings` plus `DURATION_START`/`DURATION_END` queryParameters whenever the query results have a reasonable timestamp column, and declare those parameters in the KQL with `declare query_parameters(startTime:datetime, endTime:datetime);`.** Only use snapshot mode (`queryParameters: []`, no `eventTimeSettings`, no time filtering) when the underlying data has no reasonable timestamp column and each row represents current state. See kql-source.md (`authoring/kql-source.md`).
- For `digitalTwinBuilderSource-v1`: use a DTB / Ontology `connection` item ref `{ itemId, workspaceId, itemType }`, where `itemType` is either `DigitalTwinBuilder` or `Ontology`. `query.queryString` must be a JSON-string payload, not KQL. **Before creating the Activator, run the DTB / Ontology query directly first and confirm the returned columns, key fields, and timestamp field are correct.** Prefer `eventTimeSettings` plus `DURATION_START`/`DURATION_END` query parameters when the returned rows include a reasonable timestamp field; unlike KQL, those duration parameters are applied as DTB endpoint URL query params rather than referenced inside the query body. See dtb-source.md (`authoring/dtb-source.md`).
- For `powerBiSource-v1`: build the source deterministically from a scoped report/page/visual plus semantic model metadata. Its parent container must use exact `payload.type: "pbiMetrics"`. Store the source query payload as JSON text in `query.queryString` and a matching `DatasetMetric` in `metricDefinition`. Persist with `updateDefinition`, require explicit HTTP `200` (or terminal LRO success), and stop on any import error. See powerbi-source.md (`authoring/powerbi-source.md`).

**Step 3 — SourceEvent view** (exactly 1):
- Type: `timeSeriesView-v1`, definition.type: `"Event"`, instance: `SourceEvent` template referencing Source by `entityId`
- For hand-authored pull-source flows, set `parentContainer` → Container GUID
- For Eventstream sink-created flows, reuse the auto-created SourceEvent from readback instead of creating a second one

**Step 4 — Choose the entity graph based on trigger type**

- **For `AttributeTrigger` rules** (thresholds, ranges, text matches, boolean checks, aggregations):
  - Create an **Object** view
  - Optionally create **SplitEvent** if events must be mapped to object instances
  - Create **IdentityPartAttribute** and any required **BasicEventAttribute** entities
  - One attribute entity **per source field**, and each entity's name must be unique in the graph. `IdentityPartAttribute` already covers the identity field (for example `DeviceId`) — do not add a second `BasicEventAttribute` with that same name
  - When you clone an existing attribute entity to add another (the fastest way to reuse a service-accepted envelope), update **both** the payload `name` **and** the `EventFieldSelector` `fieldName` to the new field. Cloning `Temperature` and renaming only the payload leaves every copy still selecting `Temperature`, which the service accepts silently and which makes the rule read the wrong column
  - The rule then references those value attributes in `ScalarSelectStep`

- **For `EventTrigger` rules** (fire on every event, heartbeat, event field state/change):
  - Use the minimal graph: **Container → Source → SourceEvent → Rule** (+ optional `fabricItemAction-v1`)
  - **Do NOT create Object, SplitEvent, IdentityPartAttribute, or BasicEventAttribute entities** unless the scenario truly needs attribute-based modeling
  - `FieldsDefaultsStep` must contain an `EventSelector` row whose nested `EventReference.entityId` points to the SourceEvent entity. A top-level `EventReference` row is invalid.
  - EventTrigger reads raw event fields directly in `FieldsDefaultsStep` / `EventDetectStep`

**Step 5 — Rule** (1 per alert):
- Type: `timeSeriesView-v1`, definition.type: `"Rule"`
- **Always add `"description": "Created by: skills-for-fabric"`** for user clarity
- Instance: rule template (see rule-conditions.md (`authoring/rule-conditions.md`))
  - `AttributeTrigger` (v1.2.4): ScalarSelectStep → ScalarDetectStep → (DimensionalFilterStep)* → ActStep
  - `EventTrigger` (v1.2.4): FieldsDefaultsStep → (EventDetectStep)+ → (DimensionalFilterStep)* → ActStep
- `instance` **MUST be a JSON string** (use `json.dumps()`)
- Every template step inside `instance.steps[]` needs an `id` GUID. Missing step IDs can produce invalid expression graphs because backend translators use the step ID as the output node ID.
- For `AttributeTrigger`, set `parentObject` → Object and `parentContainer` → Container
- For `EventTrigger`, set `parentContainer` → Container and omit `parentObject` unless the design explicitly requires it
- Default to `settings: { "shouldRun": true, "shouldApplyRuleOnUpdate": false }` so newly created rules start in the **started / running** state
- Only set `shouldRun: false` when the user explicitly asks for a stopped rule or when a specific safe verification / eval workflow requires a disabled rule to avoid side effects
- For `TeamsMessage` actions with dynamic content, preserve the field-specific reference shapes from working readback: inline mixed-content fragments in `headline` / `optionalMessage` use `AttributeReference` with `type: "complex"`, while structured `additionalInformation` entries use `NameReferencePair` + `AttributeReference` / `EventFieldReference` with `type: "complexReference"` and `name: "reference"`

Example rule entity:
```python
{
    "uniqueIdentifier": "<rule-guid>",
    "payload": {
        "name": "My Rule Name",
        "description": "Created by: skills-for-fabric",  # Required for user clarity
        "parentObject": {"targetUniqueIdentifier": "<object-guid>"},
        "parentContainer": {"targetUniqueIdentifier": "<container-guid>"},
        "definition": {
            "type": "Rule",
            "instance": stringify_instance(rule_template),
            "settings": {"shouldRun": True, "shouldApplyRuleOnUpdate": False}
        }
    },
    "type": "timeSeriesView-v1"
}
```

**Step 6 — Fabric Item Action** (only for `FabricItemInvocation`):
- Type: `fabricItemAction-v1` — use this standalone action entity whenever the rule invokes a Fabric item such as a Pipeline, Notebook, Spark job definition, Dataflow, or UDF / Function Set
- In the rule's `FabricItemBinding`, set `fabricJobConnectionDocumentId` to the standalone `fabricItemAction-v1.uniqueIdentifier`
- The target is carried in **`payload.fabricItem`** — **not** `targetItem`, and the ids are not siblings of `jobType`:

```json
{
  "uniqueIdentifier": "<action-guid>",
  "payload": {
    "name": "Run alert notebook",
    "fabricItem": { "itemId": "<item-guid>", "workspaceId": "<workspace-guid>", "itemType": "SynapseNotebook" },
    "jobType": "RunNotebook",
    "parentContainer": { "targetUniqueIdentifier": "<container-guid>" }
  },
  "type": "fabricItemAction-v1"
}
```

- `itemType` / `jobType` pairs: `SynapseNotebook`/`RunNotebook`, `SparkJobDefinition`/`sparkjob`, `DataflowFabric`/`Execute`, `UserDataFunctions`/`Execute`, `Pipeline`/`Pipeline`
- See action-types.md (`authoring/action-types.md`) for per-target schemas and UDF-specific gotchas (`itemType` vs readback `FunctionSet`, `subitemId`, canonical `parameterType` mapping, dynamic parameter shape)

## Examples

Follow the [Assembly Procedure](#reflexentitiesjson--assembly-procedure) to build definitions. See reference docs for complete entity schemas: source-types.md (`authoring/source-types.md`), rule-conditions.md (`authoring/rule-conditions.md`), action-types.md (`authoring/action-types.md`).

---

## Agent Integration Notes

- This skill uses the Fabric Items API (`/reflexes`) for CRUD and the Definition API for rule management
- No additional data-plane protocols are needed — all operations use `az rest` with the Fabric API audience
- For **reading** Activator items and rules without modifying them, use the consumption mode (`consumption.md`) skill instead
