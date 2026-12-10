# authoring: Ontology Item Concepts, Tool Stack, Eventhouse / KQL Database (for TimeSeries bindings)

> **Read `references/authoring.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Ontology Item Concepts](#ontology-item-concepts)
- [Tool Stack](#tool-stack)
- [Eventhouse / KQL Database (for TimeSeries bindings)](#eventhouse--kql-database-for-timeseries-bindings)
- [Schema Discovery](#schema-discovery)
- [PowerShell request files and readback](#powershell-request-files-and-readback)
- [LRO capture — Bash](#lro-capture--bash)
- [Authoring Scope table](#authoring-scope-table)
- [Authoring Reference](#authoring-reference)

## Ontology Item Concepts

A Fabric Ontology item is authored as a **tree of JSON files** inside the item definition. Each file is carried as a part in the `parts[]` array of the Create/Update definition envelope (payloadType `InlineBase64`).

| Concept | Definition file path | Purpose |
|---|---|---|
| Ontology envelope | `definition.json` | Empty `{}`; required |
| Platform metadata | `.platform` | `{ "metadata": { "type": "Ontology", "displayName": "<name>" } }` |
| Entity type | `EntityTypes/{entityTypeId}/definition.json` | Name, namespace, key(s), display name property, properties[], timeseriesProperties[] |
| Entity type data binding | `EntityTypes/{entityTypeId}/DataBindings/{guid}.json` | Maps a lakehouse **or eventhouse** table to properties; `dataBindingType` = `NonTimeSeries` or `TimeSeries`. Eventhouse (`KustoTable`) sources are allowed **only** for `TimeSeries` |
| Entity type documents | `EntityTypes/{entityTypeId}/Documents/{name}.json` | Optional doc links |
| Entity type overviews | `EntityTypes/{entityTypeId}/Overviews/definition.json` | Optional widgets layout |
| Entity type resource links | `EntityTypes/{entityTypeId}/ResourceLinks/definition.json` | Optional Power BI / item links |
| Relationship type | `RelationshipTypes/{relTypeId}/definition.json` | Source + target entity type IDs, name |
| Relationship contextualization | `RelationshipTypes/{relTypeId}/Contextualizations/{guid}.json` | Source/target key bindings onto a lakehouse table |

Property `valueType` allowed values (exact): `String`, `Boolean`, `DateTime`, `Object`, `BigInt`, `Double`. Use `BigInt` — **not** `Int64` — for integers; there is no `Guid` value type (model GUIDs as `String`). Timeseries bindings require a timestamp column (source type `datetime` / `date` / `timestamp`) and a `TimeSeries` binding with `timestampColumnName`. See ONTOLOGY-AUTHORING-CORE.md § EntityTypeProperty (`authoring/ONTOLOGY-AUTHORING-CORE.md#entitytypeproperty`) for the full source-column → `valueType` mapping.

> **⚠️ Property names must be unique across both `properties[]` and `timeseriesProperties[]`** within a single entity type. If a lakehouse table and an Eventhouse table both contain a column with the same name (e.g., `tenant_id`), you **must** rename one of the ontology property names to avoid a collision. The `sourceColumnName` in the binding can still point to the original column — only the ontology property `name` must be unique. For example, keep the static property as `TenantId` and name the timeseries one `TsTenantId`.
>
> **⚠️ Property names with the same `name` across different entity types must share the same `valueType`** — the ontology enforces name-level type consistency across the entire definition. If `SerialNum` is `String` on one entity type, it cannot be `BigInt` on another. Either use the same `valueType` everywhere, or disambiguate with a prefix (e.g., `SerialNumStr` vs `SerialNumInt`).
>
> **⚠️ Part paths must always use forward slashes** (`EntityTypes/{id}/definition.json`), never backslashes. On Windows, PowerShell path-joining operators (`Join-Path`, `\`) produce backslashes that the Fabric API rejects with `ALMOperationBadRequest`. Always build part paths with string interpolation using `/`.

---

## Tool Stack

Ontology authoring uses the same Fabric control-plane tool stack as every other CLI skill — see COMMON-CLI.md § Tool Selection Rationale (`../../../common/COMMON-CLI.md#tool-selection-rationale`) for the canonical list (install commands, prerequisite checks, base64 helpers, JSON tooling) and COMMON-CLI.md § Authentication Recipes (`../../../common/COMMON-CLI.md#authentication-recipes`) for `az login` + token acquisition.

Ontology-specific tool guidance below covers only the gotchas that hit `createItem` / `updateDefinition` payloads.

> **⚠️ PowerShell `ConvertTo-Json` Warning**: PowerShell's `ConvertTo-Json` can silently reorder keys and serialize `$null` differently than JSON `null`, which can cause `ALMOperationImportFailed` errors on `updateDefinition`. To avoid this:
>
> 1. **Always use `[System.IO.File]::WriteAllText`** with `[System.Text.UTF8Encoding]::new($false)` to write JSON files — `Out-File` and `Set-Content` add a BOM that corrupts the payload.
> 2. **Build JSON with `jq`** instead of `ConvertTo-Json` where possible — `jq -nc` produces deterministic, compact JSON without PowerShell serialization quirks:
>    ```powershell
>    $json = '{}' | jq -nc --arg id "$ET_ID" --arg name "Site" '{id:$id,name:$name}'
>    ```
> 3. **Validate** the JSON before sending: `Get-Content envelope.json | jq .` — if `jq` fails, the payload is malformed.
> 4. **Use `-Depth 10`** on `ConvertTo-Json` — the default depth of 2 silently truncates nested objects.

> **⚠️ Avoid `certutil -encode` for `InlineBase64` parts.** Its output is line-wrapped with a header/footer and must be post-processed before use. On Windows, use PowerShell's `[Convert]::ToBase64String([IO.File]::ReadAllBytes($path))` instead.

---

### Eventhouse / KQL Database (for TimeSeries bindings)

Ontology `TimeSeries` bindings backed by Eventhouse require three fields in the `KustoTable` data-binding payload — sourced from the KQL database record returned by `GET /v1/workspaces/{WS_ID}/kqlDatabases`:

| KustoTable binding field | Source field on the KQL-database record |
|---|---|
| `itemId`        | `properties.parentEventhouseItemId` — **the Eventhouse item ID, not the KQL database's own `id`** |
| `clusterUri`    | `properties.queryServiceUri` |
| `databaseName`  | `displayName` (use the canonical casing returned by the API) |

> **Eventhouse tables can back `TimeSeries` bindings only.** The entity type's static (`NonTimeSeries`) binding must still come from a managed lakehouse table.

#### Binding identity preflight

Keep `KQL_DATABASE_ID` (the record's `id`) and `EVENTHOUSE_ID`
(`properties.parentEventhouseItemId`) as separate values. Before presenting a
preview, decode each staged `KustoTable` binding and compare its `itemId` with
`EVENTHOUSE_ID` from the discovered database record. It must equal that parent ID,
not `KQL_DATABASE_ID`; also compare `clusterUri` and `databaseName` with the same
record. Include both source IDs in the preview so the distinction is reviewable.

If the parent ID is absent, retrieve the
[KQL database details](https://learn.microsoft.com/rest/api/fabric/kqldatabase/items/get-kql-database)
before composing the binding. If it remains unresolved or any comparison fails,
stop before confirmation or any write. Never substitute the database ID, and never
repair an already-confirmed payload silently; corrected bindings need a new preview.

For the generic `kqlDatabases` listing call (pagination + JMESPath filter by `displayName`), see COMMON-CLI.md § Finding Workspaces and Items in Fabric (`../../../common/COMMON-CLI.md#finding-workspaces-and-items-in-fabric`).

### Schema Discovery

Before composing bindings, discover the source table schemas so you map the correct column names. **Use companion skills for schema discovery** — they are faster and more reliable than raw REST calls.

- **Lakehouse tables** → route to the `sqldw-cli` skill and query `INFORMATION_SCHEMA.COLUMNS` against the lakehouse SQL endpoint (returns all tables + columns in one query). If unavailable, fall back to the Fabric Tables REST API plus the OneLake Table API for Iceberg metadata.
- **Eventhouse / KQL tables** → route to the `eventhouse-cli` skill and run `.show database schema as json` (returns every table + column in a single response). For a single table, use `.show table <name> schema as json`.

Use the column types returned here to fill `valueType` on each `EntityTypeProperty` — see the source-column → `valueType` mapping in ONTOLOGY-AUTHORING-CORE.md § EntityTypeProperty (`authoring/ONTOLOGY-AUTHORING-CORE.md#entitytypeproperty`).

### PowerShell request files and readback

Before preview, stage and locally validate the complete UTF-8-without-BOM envelope
at an absolute path. After `yes`, submit the unchanged file once with quoted
`--body "@$payloadPath"`. Never use inline JSON or `--body $body` from `Get-Content`:
Windows native argument passing can strip JSON quotes. Never rewrite or
reserialize the confirmed file. Any HTTP error consumes that attempt; correcting
the transport or payload requires a new preview and confirmation.

Save `getDefinition` to a separate response file and decode in the current shell:

```powershell
$d = Get-Content -LiteralPath '.\readback.json' -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
$part = $d.definition.parts | Where-Object path -eq 'definition.json'
[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($part.payload))
```

Do not nest `pwsh -Command` for readback or diagnostics: outer string expansion
can consume child variables. Never overwrite the confirmed file with readback.

---

## LRO capture — Bash

Rules and the PowerShell recipe: authoring.md § LRO Header Capture (`authoring.md` § lro-header-capture-with-az-rest).

```bash
# Bash — capture x-ms-operation-id from az rest --verbose stderr
OP_ID=$(az rest --method POST \
  --url "https://api.fabric.microsoft.com/v1/workspaces/${WS_ID}/items" \
  --resource "https://api.fabric.microsoft.com" \
  --headers "Content-Type=application/json" \
  --body @envelope.json --verbose 2>&1 \
  | grep -oiP "(?<=x-ms-operation-id': ')[^']+")

# Poll the Fabric operations endpoint (stays on api.fabric.microsoft.com)
while :; do
  OP=$(az rest --method GET \
    --url "https://api.fabric.microsoft.com/v1/operations/${OP_ID}" \
    --resource "https://api.fabric.microsoft.com")
  STATUS=$(printf '%s' "$OP" | jq -r .status)
  case "$STATUS" in
    Succeeded) break ;;
    Failed|Cancelled)
      # Read the error and FIX the payload — never blind-retry the same body.
      printf '%s' "$OP" | jq -r '.error | "\(.errorCode // .code): \(.message)"' >&2
      exit 1 ;;
    *) sleep 5 ;;
  esac
done
```

## Authoring Scope table

Every operation targets legacy V1 item definitions only.

| Operation | Fabric REST Call | Definition Parts Touched |
|---|---|---|
| Create empty ontology | `POST /v1/workspaces/{ws}/items` with `type=Ontology` | `.platform`, `definition.json` |
| Add / alter entity type | `POST /v1/workspaces/{ws}/items/{id}/updateDefinition` | `EntityTypes/{id}/definition.json` |
| Bind entity type to table (non-timeseries) | `updateDefinition` | `EntityTypes/{id}/DataBindings/{guid}.json` with `NonTimeSeries` |
| Bind entity type to table (timeseries) | `updateDefinition` | `EntityTypes/{id}/DataBindings/{guid}.json` with `TimeSeries` + `timestampColumnName` |
| Add relationship type | `updateDefinition` | `RelationshipTypes/{id}/definition.json` |
| Bind relationship (contextualization) | `updateDefinition` | `RelationshipTypes/{id}/Contextualizations/{guid}.json` |
| Delete entity / relationship | `updateDefinition` with that path omitted from parts | — |
| Rename ontology | `updateDefinition` with `updateMetadata=true` and new `.platform` | `.platform` |

## Authoring Reference

Full JSON shapes, field contracts, and verification recipes for each operation live in authoring-mechanics.md (`authoring/authoring-mechanics.md`). Worked end-to-end bash recipes live in examples.md (`authoring/examples.md`). Use the [Quick index](#quick-index) table to find each topic.

### Quick index

| Topic | Reference |
|---|---|
| Definition envelope (`parts[]`, `InlineBase64`, base64 helpers) | authoring-mechanics.md § Definition Envelope (`authoring/authoring-mechanics.md#definition-envelope-for-ontology`) |
| ID generation (64-bit ints, GUIDs, `name → id` map) | authoring-mechanics.md § ID Generation Pattern (`authoring/authoring-mechanics.md#id-generation-pattern`) |
| Create empty ontology | authoring-mechanics.md § Create the Ontology Item (`authoring/authoring-mechanics.md#create-the-ontology-item`) |
| Add an entity type | authoring-mechanics.md § Add an Entity Type (`authoring/authoring-mechanics.md#add-an-entity-type`) |
| Bind to lakehouse / eventhouse | authoring-mechanics.md § Bind an Entity Type (`authoring/authoring-mechanics.md#bind-an-entity-type-to-a-lakehouse-or-eventhouse-table`) |
| Relationship types + contextualizations | authoring-mechanics.md § Add a Relationship Type (`authoring/authoring-mechanics.md#add-a-relationship-type`) |
| Apply a definition update (fetch → mutate → send) | authoring-mechanics.md § Apply a Definition Update (`authoring/authoring-mechanics.md#apply-a-definition-update`) |
| Verify and inspect | authoring-mechanics.md § Verify and Inspect (`authoring/authoring-mechanics.md#verify-and-inspect`) |
| Complete Bash / PowerShell scaffolds | definition-script-templates.md (`authoring/definition-script-templates.md`) |

**Core invariants to keep in mind when authoring (full detail in the reference files):**

- Envelope shape: `{ "displayName", "type": "Ontology", "definition": { "parts": [ { "path", "payload", "payloadType": "InlineBase64" } ] } }`; `definition.json` is literally `{}`; `.platform` carries `metadata.type: "Ontology"` + `displayName`.
- IDs: entity / relationship / property IDs are **positive 64-bit integers**, data binding / contextualization IDs are **GUIDs**. Persist the `name → id` map in source control; never reuse an ID for a different concept.

**ID map template** — persist this alongside your deployment scripts (JSON or YAML):

```json
{
  "ontologyName": "SkillTest_Fleet",
  "entityTypes": {
    "Site":      { "id": "1048860412765431174", "properties": { "SiteId": "1428056703884423742", "SiteName": "4251708967918658190" } },
    "Equipment": { "id": "3332700945676096991", "properties": { "EquipmentId": "4585483423451989345" } }
  },
  "relationshipTypes": {
    "EquipmentAtSite": { "id": "4242053467032157032" }
  },
  "bindings": {
    "Site_static":      "25e3a44a-b62a-40e3-a64a-a43caaa92d19",
    "Equipment_static": "5dc4cadd-3700-4c96-bb1e-41e4c909ae4d"
  }
}
```
- Bindings: `NonTimeSeries` is **lakehouse-only** and at most one per entity type; a `NonTimeSeries` binding is required **before** any `TimeSeries` binding on the same entity type; `TimeSeries` can be lakehouse or Eventhouse; for `KustoTable`, `itemId` is the **Eventhouse item ID** (not the KQL database ID).
- Relationships: `source.entityTypeId` and `target.entityTypeId` must be distinct and must reference entity types present in the parts tree.
- Updates replace the included parts wholesale — **always** fetch the current definition, mutate locally, then send.

---
