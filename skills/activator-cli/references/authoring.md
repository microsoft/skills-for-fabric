<!-- Mode reference for the `activator-cli` skill. Loaded on demand from `skills/activator-cli/SKILL.md` when the request matches the `authoring` mode. -->

# activator-cli authoring mode — Activator Item & Rule Authoring via CLI

## Table of Contents

| Task | Reference | Notes |
|---|---|---|
| Finding Workspaces and Items in Fabric | [COMMON-CLI.md § Finding Workspaces and Items in Fabric](../../../common/COMMON-CLI.md#finding-workspaces-and-items-in-fabric) | Optional background; skip if `common/` is unavailable |
| Authentication & Token Acquisition | [COMMON-CORE.md § Authentication & Token Acquisition](../../../common/COMMON-CORE.md#authentication--token-acquisition) | Wrong audience = 401 |
| Authentication Recipes | [COMMON-CLI.md § Authentication Recipes](../../../common/COMMON-CLI.md#authentication-recipes) | Use the shared `az login` / token guidance from common docs |
| Core Control-Plane REST APIs | [COMMON-CORE.md § Core Control-Plane REST APIs](../../../common/COMMON-CORE.md#core-control-plane-rest-apis) | List Workspaces, List Items, Item Creation |
| Long-Running Operations (LRO) | [COMMON-CORE.md § Long-Running Operations (LRO)](../../../common/COMMON-CORE.md#long-running-operations-lro) | Create, getDefinition, updateDefinition may return 202 |
| Fabric Item Definitions | [ITEM-DEFINITIONS-CORE.md § Definition Envelope](../../../common/ITEM-DEFINITIONS-CORE.md#definition-envelope) | Base64-encoded parts structure |
| Fabric Control-Plane API via `az rest` | [COMMON-CLI.md § Fabric Control-Plane API via az rest](../../../common/COMMON-CLI.md#fabric-control-plane-api-via-az-rest) | **Always pass `--resource https://api.fabric.microsoft.com`** |
| LRO Pattern | [COMMON-CLI-recipes.md § Long-Running Operations (LRO) Pattern](../../../common/COMMON-CLI-recipes.md#long-running-operations-lro-pattern) | Poll 202 responses |
| Entity Types, Sources & Views | [source-types.md](authoring/source-types.md) | Entity envelope, source entities, and `timeSeriesView-v1` variants |
| Eventstream Source | [eventstream-source.md](authoring/eventstream-source.md) | Push-source workflow: create Eventstream sink first, then extend the discovered Activator entities |
| KQL Source | [kql-source.md](authoring/kql-source.md) | KQL source schema, time-axis support, design guidance |
| Digital Twin Builder / Ontology Source | [dtb-source.md](authoring/dtb-source.md) | DTB / ontology source schema, JSON-string query payloads, snapshot vs time-axis guidance |
| Real-time Hub Source | [real-time-hub-source.md](authoring/real-time-hub-source.md) | Real-time Hub source schema, workspace event types |
| Power BI Source | [powerbi-source.md](authoring/powerbi-source.md) | `powerBiSource-v1`, stored query payloads, `DatasetMetric`, filters, persistence, and ALM readback limits |
| Rule Conditions | [rule-conditions.md](authoring/rule-conditions.md) | Rule template structure, detection conditions, aggregation, time windows, occurrence options, enrichments |
| Action Types | [action-types.md](authoring/action-types.md) | TeamsMessage, EmailMessage, FabricItemInvocation action schemas |

---

## Tool Stack

See [authoring-tool-stack.md](authoring-tool-stack.md): Python Patterns.

## Connection

See [authoring-tool-stack.md](authoring-tool-stack.md).

## Item CRUD

See [authoring-tool-stack.md](authoring-tool-stack.md): Create — Request Body.

## Rule Management via Definitions

Rules are managed through `getDefinition` and `updateDefinition`. The payload is `ReflexEntities.json`, a Base64-encoded JSON array of entity objects. Workflow: **Get → Decode → Modify → Re-encode → Update**.

### Get Definition

> `getDefinition` is a **POST** (not GET), requires **ReadWrite** scopes, and may return **202 LRO**: `az rest` then prints nothing, so rerun it through `fabric_lro` from [COMMON-CLI-recipes.md § LRO](../../../common/COMMON-CLI-recipes.md#long-running-operations-lro-pattern), which prints only the status if it polls; then decode the operation's `/result`.

```bash
URL="https://api.fabric.microsoft.com/v1/workspaces/${WS_ID}/reflexes/${REFLEX_ID}/getDefinition"
DEFINITION=$(az rest --method POST --url "$URL" --resource "https://api.fabric.microsoft.com" \
  --headers "Content-Type=application/json" --body '{}') || exit 1
if [ -z "$DEFINITION" ]; then  # 202
  DEFINITION=$(SKILL_NAME=activator-cli fabric_lro POST "$URL" '{}' 2>lro.log) || exit 1
  OP_URL=$(awk '/^LRO started/{print $4}' lro.log)  # empty if the retry returned 200
  if [ -n "$OP_URL" ]; then DEFINITION=$(az rest --method get --url "$OP_URL/result" \
    --resource "https://api.fabric.microsoft.com" --headers "x-ms-fabric-skill=activator-cli") || exit 1; fi
fi
jq -e .definition.parts <<<"$DEFINITION" >/dev/null || exit 1  # not status or error JSON

echo "$DEFINITION" \
  | jq '.definition.parts[] | select(.path=="ReflexEntities.json") | .payload' -r \
  | base64 -d | jq .
```

### Update Definition

> **MUST use Python** to build `update-body.json` (see [Python Patterns](authoring-tool-stack.md#python-patterns)), then upload it using the COMMON-CLI updateDefinition pattern against `/v1/workspaces/{workspaceId}/reflexes/{reflexId}/updateDefinition`.

### ReflexEntities.json — Assembly Procedure

See [authoring-tool-stack.md § ReflexEntities.json — Assembly Procedure](authoring-tool-stack.md#reflexentitiesjson--assembly-procedure).

### Reference Integrity Preflight

Before every `updateDefinition`, validate the exact entity array you will send:

1. Build the set of every top-level `uniqueIdentifier` in `ReflexEntities.json`.
2. Confirm every `parentContainer.targetUniqueIdentifier`, `parentObject.targetUniqueIdentifier`, `SourceReference.entityId`, `EventReference.entityId`, `AttributeReference.entityId`, and `fabricJobConnectionDocumentId` resolves to an entity in that same array (or to an unchanged entity from the latest decoded readback that is included in the re-encoded array).
3. Confirm each reference points to the expected entity type: containers to `container-v1`, source/event/attribute/rule/object references to `timeSeriesView-v1` when the template expects a view, source references to the source entity, and Fabric item action bindings to `fabricItemAction-v1`.
4. If any reference is missing, rebuild the graph from the latest `getDefinition` output and do not call `updateDefinition`.

`FailedToResolveEntity` with `DocumentType timeSeriesView not found` means a rule, attribute, split event, or event reference points at a `timeSeriesView-v1` GUID missing from the submitted definition: an entity-wiring bug to fix before retrying, not a transient backend failure.

### Entity Wiring Summary

```text
Container ← everything references this via parentContainer
    │
    ├── Source ← parentContainer → Container
    │
    ├── SourceEvent ← parentContainer → Container
    │        │         instance references Source by entityId
    │        │
    │        ├── EventTrigger Rule ← parentContainer → Container
    │        │       minimal event-only path; reads raw event fields directly
    │        │
    │        └── Object ← parentContainer → Container
    │              │
    │              ├── (SplitEvent) ← OPTIONAL, parentObject → Object, parentContainer → Container
    │              │       instance references SourceEvent by entityId
    │              │       maps events to objects via FieldIdMapping
    │              │
    │              ├── Identity Attr ← parentObject → Object, parentContainer → Container
    │              │
    │              ├── Value Attr(s) ← parentObject → Object, parentContainer → Container
    │              │       instance references SourceEvent (or SplitEvent if used) by entityId
    │              │
    │              └── AttributeTrigger Rule ← parentObject → Object, parentContainer → Container
    │                      instance references Value Attr by entityId in ScalarSelectStep
    │
    └── (FabricItemAction) ← parentContainer → Container (for any FabricItemInvocation action: Pipeline, Notebook, Spark job, Dataflow, or UDF / Function Set)
```

### Critical: `definition.instance` is a JSON String

`instance` inside `timeSeriesView-v1` entity's `definition` is a **JSON-encoded string**, not a nested object. Always wrap rule templates in the full entity envelope.

**❌ WRONG — raw template object (will fail):**

```json
{
  "templateId": "AttributeTrigger",
  "templateVersion": "1.2.4",
  "steps": [...]
}
```

**✅ CORRECT — entity envelope with stringified instance:**

```json
{
  "uniqueIdentifier": "<new-guid>",
  "payload": {
    "name": "My Rule Name",
    "parentObject": { "targetUniqueIdentifier": "<object-guid>" },
    "parentContainer": { "targetUniqueIdentifier": "<container-guid>" },
    "definition": {
      "type": "Rule",
      "instance": "{\"templateId\":\"AttributeTrigger\",\"templateVersion\":\"1.2.4\",\"steps\":[...]}",
      "settings": { "shouldRun": true, "shouldApplyRuleOnUpdate": false }
    }
  },
  "type": "timeSeriesView-v1"
}
```

Use `json.dumps()` to stringify. **Do NOT use PowerShell's `ConvertTo-Json`.**

### Two Rule Template Types

| Template | When to Use | Steps |
|----------|-------------|-------|
| `AttributeTrigger` | Monitor attribute value (numeric, text, boolean) | ScalarSelectStep → ScalarDetectStep → (DimensionalFilterStep)* → ActStep |
| `EventTrigger` | Fire on event occurrence (state, change, heartbeat) | FieldsDefaultsStep → (EventDetectStep)+ → (DimensionalFilterStep)* → ActStep |

> **EventTrigger** has no ScalarSelectStep/ScalarDetectStep: it acts on events directly, detecting state, change, and heartbeat via EventDetectStep.

---

## Source Validation Gate

Before authoring **any** rule that references a signal (a measurement, field, or event property), confirm the source is real. A requested source only counts as **real** after all three checks pass:

1. **Resolve** the source in the **requested** workspace only -- do not search or substitute another workspace.
2. **Validate** that the requested signal column/field exists on that source (KQL table/column, Eventstream field, Real-Time Hub event property, or DTB / Ontology property).
3. **Observe** at least one representative row/event/sample carrying that signal -- run the KQL / DTB query or inspect the stream and confirm it actually returns data.

Treat **schema-only**, **zero-row**, **non-emitting**, or **stale** evidence as **missing source data**, not a real source. When the source is missing, **stop and ask** which source and fields provide the signal (plus any missing threshold, recipient, or action details). Do **not** create a Reflex or call `updateDefinition` on any existing Activator / Eventstream to force-fit the request, and state plainly that **no Activator / Reflex / Eventstream was created or updated**. The only exception is when the user explicitly instructs you to author against a future / not-yet-emitting source.

---

## Must / Prefer / Avoid

### MUST DO

- **Confirm a real source before authoring** -- follow the [Source Validation Gate](#source-validation-gate): resolve the source in the requested workspace, validate the requested signal column/field, and observe at least one representative row/event/sample before authoring. Schema-only, zero-row, non-emitting, or stale evidence is **missing source data** -- **stop and ask** which source and fields provide it (plus any missing threshold, recipient, or action details), and state that no Activator/Reflex/Eventstream was created or updated, instead of authoring the rule. If the user explicitly instructs authoring against a future / not-yet-emitting source, state that assumption and continue without claiming the source was observed.
- **Always use `--resource https://api.fabric.microsoft.com`** with `az rest` — without it, token audience is wrong
- **Always send `--body '{}'`** for `getDefinition` — it is a POST and omitting the body can cause 411 errors
- **Always Base64-encode** `ReflexEntities.json` payload when calling `updateDefinition`
- **Always JSON.stringify** the `definition.instance` field in `timeSeriesView-v1` entities — it must be a string, not a nested object. **Always wrap rule templates in the full entity envelope** (see the ❌/✅ example above), never a raw template object
- **Always use the correct template type** — `AttributeTrigger` for value-based conditions (has ScalarSelectStep + ScalarDetectStep), `EventTrigger` for event-based firing (has FieldsDefaultsStep + EventDetectStep, no ScalarDetectStep)
- **Always use the canonical EventTrigger selector** — `FieldsDefaultsStep.rows` contains `EventSelector` (`kind: Event`) with a nested complex `EventReference`; never put `EventReference` directly in `rows`
- **Always use new GUIDs** for `uniqueIdentifier` when adding entities — duplicate GUIDs cause corruption
- **Always update all cross-references** when changing a `uniqueIdentifier` — other entities reference it via `targetUniqueIdentifier`
- **Always run the [Reference Integrity Preflight](#reference-integrity-preflight) before `updateDefinition`** -- every `targetUniqueIdentifier`, `entityId`, and `fabricJobConnectionDocumentId` in the payload must resolve to an entity included in the submitted `ReflexEntities.json`

### PREFER

- **Read-modify-write** over full replacement — get the current definition, modify the entity array, and update
- **Soft delete** over hard delete unless permanent removal is intended
- **Discover IDs dynamically** via workspace listing + JMESPath rather than hardcoding GUIDs
- **Transition-based alert conditions** over steady-state conditions for most alerts — prefer detectors such as `NumberBecomes`, `NumberEntersOrLeavesRange`, `LogicalBecomes`, or explicit change conditions even when the user says casual state-like wording such as "is greater than", "is below", or "is outside the range". Treat ordinary alert wording as "notify me when it crosses into that state" to avoid repeated notifications while the condition remains true
- **Steady-state conditions** such as `IsGreaterThan`, `IsLessThan`, or `IsOutsideRange` only when the user explicitly asks for repeated firing while the value stays in the triggered state, for example "notify me every time it is greater than 30", "fire on every evaluation while it is above 30", or when a downstream occurrence / windowing pattern truly depends on that semantics

### AVOID

- **`name` in the Activator item create body** — item creation requires `displayName`; `{"name": ...}` fails with HTTP 400 `DisplayName field is required`. `name` is valid only **inside** `ReflexEntities.json` entity objects, never on the item envelope. See [Create — Request Body](authoring-tool-stack.md#create--request-body)
- **`targetItem` in a `fabricItemAction-v1` payload** — the target object is `payload.fabricItem` with `itemId`, `workspaceId` and `itemType` inside it. `targetItem` is not part of the schema; a rule built that way is accepted by `updateDefinition` but never resolves its target. `targetUniqueIdentifier` is a different thing and belongs to `parentContainer`. See [authoring-tool-stack.md § ReflexEntities.json — Assembly Procedure](authoring-tool-stack.md#reflexentitiesjson--assembly-procedure), Step 6
- **A cloned attribute that still selects the source attribute's field** — after copying a `BasicEventAttribute` entity, change the `EventFieldSelector` `fieldName` as well as the payload `name`. A `BatteryLevel` attribute whose `fieldName` is still `Temperature` is accepted by `updateDefinition` and silently reads the wrong column
- **Two attribute entities with the same name** — the identity field already has an `IdentityPartAttribute`; adding a `BasicEventAttribute` of the same name makes `ScalarSelectStep` references ambiguous
- **Forgetting the `.platform` part** — only include it with `updateDefinition` when using `?updateMetadata=true`
- **SELECT * without filtering** on list endpoints — use pagination for large workspaces
- **Modifying definitions of items with encrypted sensitivity labels** — `getDefinition` is blocked
- **Pre-filtering conditions in the KQL query** — return all data from KQL and let the Activator rule steps handle thresholds, text conditions, and dimensional filters. KQL is the data source, not the rule engine
- **Inline JSON in PowerShell `az rest --body`** — PowerShell mangles quotes and special characters. Always write JSON to a temp file with `[System.IO.File]::WriteAllText($path, $json, [System.Text.UTF8Encoding]::new($false))` and pass `--body @$path`
- **Reusing display names after deletion** — soft-deleted items hold their name for several minutes. Use a unique name or hard-delete first
- **Force-fitting a request onto unrelated existing items** -- when no source clears the [Source Validation Gate](#source-validation-gate) (missing, schema-only, zero-row, non-emitting, or stale), do NOT create a Reflex or call `updateDefinition` on an unrelated existing Activator / Eventstream to satisfy it; ask for the missing source first
- **Read-only listing or inspection** -- use [consumption mode](consumption.md) for prompts like "show me all Activators", "list Activators", "show the rules", "inspect this alert", or "decode the definition". This authoring skill should only run when the user asks to create, update, delete, configure, or change something.

---

## Examples

See [authoring-tool-stack.md](authoring-tool-stack.md).

## Agent Integration Notes

See [authoring-tool-stack.md](authoring-tool-stack.md).
