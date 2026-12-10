# authoring: Troubleshooting, Agentic Workflows, Examples

> **Read `references/authoring.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Troubleshooting](#troubleshooting)
- [Agentic Workflows](#agentic-workflows)
- [Exploration Before Authoring](#exploration-before-authoring)
- [Script Generation Workflow](#script-generation-workflow)
- [Examples](#examples)
- [Agent Integration Notes](#agent-integration-notes)

### Troubleshooting

| Symptom | Likely Cause | Fix |
|---|---|---|
| `400 Bad Request` on create — "Invalid item type" | Wrong item type string | Use `"type": "Ontology"` and `metadata.type: Ontology` in `.platform` |
| `400 InvalidItemType` on createItem with `type: Ontology` | Tenant / workspace does not have Fabric IQ Ontology (preview) enabled | Surface to the user — do **not** retry. Ontology preview enrollment is required at the tenant level. |
| `400 InvalidParameter` on create — `Error converting value "<number>" to … Guid … Path 'folderId'` | Passed the numeric `subfolderId` from a portal URL instead of the folder GUID | Resolve the folder GUID via `GET /v1/workspaces/{WS_ID}/folders` (see Connection § Folder) and pass that |
| `400` — "Invalid value type" on property | Using `Int64` / `Guid` / `Float` as `valueType` | Allowed values are exactly `String`, `Boolean`, `DateTime`, `Object`, `BigInt`, `Double` |
| `400` — "Invalid identifier" on entity type / property | Name violates regex | Match `^[a-zA-Z][a-zA-Z0-9_-]{0,127}$`; prefer the stricter 1–26 char portal rule to stay portable |
| `400` — "Source and target must differ" | Relationship points at the same entity type twice | Choose distinct source/target entity types |
| `400` — "Referenced property not found" | `targetPropertyId` doesn't match any property in the entity type | Check IDs; ensure property was added in the same update |
| `400` — "Time series binding requires existing static binding" | Timeseries binding added before the static binding on an entity type | Add a `NonTimeSeries` binding with the key property first, then the `TimeSeries` binding |
| `400` — key column issue | Key property `valueType` is not `String` or `BigInt` | Change the property to `String` / `BigInt`, or choose a different key |
| `404` on binding | `workspaceId` / `itemId` wrong, or source item deleted | Re-resolve IDs via `list items` / `list lakehouses` / `list eventhouses` |
| Binding accepted but no instances appear | Source is external table, column-mapped delta, or OneLake-secured | Rebuild the table as a managed delta table without column mapping; remove OneLake security on the lakehouse |
| Instances empty after binding | `propertyBindings` column names don't match source columns | Inspect the source schema and fix `sourceColumnName` / `sourceSchema` |
| New upstream rows not appearing | No refresh performed | Trigger a manual graph-model refresh on the ontology item |
| Timeseries widget shows no data | `timestampColumnName` not set, or timestamp column is not a supported date/time type | Set `timestampColumnName` in the TimeSeries binding; ensure column type is `datetime` / `date` / `timestamp` |
| `getDefinition` returns `200` or `202` | LRO-capable response (may be inline envelope or operation-id) | If `202`, poll the operation until `Succeeded`, then `GET https://api.fabric.microsoft.com/v1/operations/{operationId}/result`; if `200`, parse the returned envelope directly — see LRO Header Capture (`authoring.md` § lro-header-capture-with-az-rest) |
| LRO poll returns `401`/`403`, or the `Location` header host is `*.analysis.windows.net` | The create/update `Location` redirects to an Analysis Services host; polling it with `az rest --resource https://api.fabric.microsoft.com` re-auths against the wrong audience | Poll `https://api.fabric.microsoft.com/v1/operations/{x-ms-operation-id}` on the Fabric host instead of following the `Location` URL — see LRO Header Capture (`authoring.md` § lro-header-capture-with-az-rest). Do not blind-retry the create while the poll is failing |
| `Conflict` on `updateDefinition` | Concurrent edit from the portal | Re-fetch definition, re-apply mutations, show the revised preview, and obtain fresh confirmation before resending |
| `ALMOperationImportFailed` on `updateDefinition` | Malformed JSON payload — often caused by PowerShell `ConvertTo-Json` serialization quirks (`$null` vs `null`, key reordering, BOM in file) | Build JSON with `jq -nc` instead of `ConvertTo-Json`; write files with `[System.IO.File]::WriteAllText` + `UTF8Encoding($false)` to avoid BOM; validate with `jq .` before sending — see Tool Stack § PowerShell Warning (`authoring-ontology-item-concepts.md` § tool-stack) |
| `ALMOperationImportFailed` on `createItem` or `updateDefinition` — duplicate property name | A property name appears in both `properties[]` and `timeseriesProperties[]` on the same entity type | Property names must be unique across both arrays. If a lakehouse and Eventhouse table share a column name, rename the timeseries ontology property (e.g., `TenantId` → `TsTenantId`) — the binding's `sourceColumnName` can still reference the original column |
| `ALMOperationImportFailed` — "Property 'X' has conflicting value types" | The same property `name` appears on two different entity types with different `valueType` values (e.g., `String` on one, `BigInt` on another) | Property names are unique across the entire ontology — if two entity types share a property name, both must use the same `valueType`. Disambiguate with a prefix (e.g., `SerialNumStr` vs `SerialNumInt`) or unify the type |
| `ALMOperationBadRequest` — "directory name … is not valid for EntityType" | Part `path` uses backslashes (`EntityTypes\\{id}\\definition.json`) instead of forward slashes | Always use forward slashes in part paths: `EntityTypes/{id}/definition.json`. On Windows, avoid `Join-Path` or `\` for part paths — use string interpolation with `/` |
| `createItem` returns exit code 0 but no output | Normal — `createItem` returns `202 Accepted` with no body; `az rest` treats this as success | List items after the LRO completes to capture the new item ID; use `--verbose` to capture the `x-ms-operation-id` header for LRO polling |
| `409 ItemDisplayNameAlreadyInUse` on `createItem` | Ontology with the same `displayName` already exists in the workspace | List existing ontologies first; delete or rename the existing one, or choose a different name |
| `definition.json` payload causes import error | Extra whitespace, BOM, or newlines in the base64 payload | `definition.json` must be exactly `{}` — its base64 is `e30=`. On Windows, ensure no BOM by using `[System.IO.File]::WriteAllText` with `UTF8Encoding($false)` |

---

## Agentic Workflows

> **⚠️ Do NOT generate monolithic `.ps1` / `.sh` script files.** Execute each step directly in the shell as individual commands. Generating a large script file introduces escaping bugs, parse errors, and property-access issues that are hard to debug. Instead:
> - Run `az rest`, `jq`, and PowerShell commands **directly** in the terminal
> - Build JSON payloads incrementally using `jq -nc` piped through variables
> - Write the final envelope to a temp file, then pass it to `az rest --body @file`
> - If a step fails, diagnose it without regenerating the entire script. Local preparation and reads may be rerun; another write requires a corrected preview and fresh confirmation.

### Exploration Before Authoring

> **Greenfield vs brownfield execution strategy:**
>
> - **Greenfield (new ontology)**: Build the **complete** definition — entity types, bindings, relationships, contextualizations, timeseries — as a single `createItem` call with all parts in one envelope. This is faster and avoids intermediate states. The `createItem` payload accepts the full `definition.parts[]` array, not just `.platform` + `definition.json`.
> - **Brownfield (updating existing)**: Execute **incrementally** — fetch the current definition, mutate, send. Verify with `getDefinition` after each `updateDefinition` to catch errors early. A failure partway through preserves prior progress.

#### Parallel Schema Discovery

When the ontology binds to **multiple data sources** (lakehouse tables + Eventhouse tables), discover schemas in parallel rather than sequentially. Launch separate discovery tasks that run concurrently:

```text
┌─────────────────────────────────────────────────────────────────┐
│  ORCHESTRATOR (this skill)                                       │
│                                                                   │
│  Step 0 → Resolve workspace, folder, lakehouse ID, eventhouse ID │
│                                                                   │
│  Step 1 → Fan out schema discovery (parallel):                   │
│     ┌──────────────────────────┐  ┌────────────────────────────┐ │
│     │ TASK A: Lakehouse schemas │  │ TASK B: Eventhouse schemas │ │
│     │ sqldw-cli     │  │ eventhouse-cli │ │
│     │ or INFORMATION_SCHEMA     │  │ or .show database schema   │ │
│     │ → all tables + columns    │  │ → all tables + columns     │ │
│     └──────────┬───────────────┘  └──────────┬─────────────────┘ │
│                │                              │                   │
│  Step 2 → Merge schemas ◄────────────────────┘                   │
│     - Match entity tables (lakehouse) to telemetry (eventhouse)  │
│     - Detect property name collisions across sources             │
│     - Detect property type conflicts across entity types         │
│     - Rename collisions (e.g., TenantId → TsTenantId)           │
│                                                                   │
│  Step 3 → Stage full envelope → PREVIEW & CONFIRM               │
│                                                                   │
│  Step 4 → Submit unchanged envelope → createItem (single call)  │
└─────────────────────────────────────────────────────────────────┘
```

**How to fan out** (agent-specific):
- **GitHub Copilot CLI / Claude Code**: launch two background `task` agents — one for lakehouse (`sqldw-cli` or `INFORMATION_SCHEMA.COLUMNS` query), one for Eventhouse (`.show database schema as json`). Read both results when they complete.
- **Single-threaded environments**: run the two discovery queries sequentially — each is a single call, so the overhead is minimal.

The merge step (Step 2) is where most authoring bugs are caught — deduplicate property names, unify `valueType` across entities, and prefix timeseries properties that collide with static ones.

#### Detailed Step Flow

```text
Step 0 → Is the request specific? Are the entity types, keys, and lakehouse tables named?
         → NO  → Ask: "Which entity types? What is the key of each? Which lakehouse table binds to each?
                  Any timeseries properties? Any relationships and their link tables?"
                  STOP — do not proceed until the user answers.
         → YES → Continue.
Step 1 → Resolve IDs: workspace, folder, lakehouse, eventhouse     [COMMON-CLI.md]
Step 2 → Discover source schemas (parallel where possible):
           a. Lakehouse: invoke `sqldw-cli` or query INFORMATION_SCHEMA.COLUMNS
           b. Eventhouse: invoke `eventhouse-cli` or run `.show database schema as json`
Step 3 → Merge schemas: detect property name collisions + type conflicts; rename as needed
Step 4 → If ontology exists: getDefinition → decode parts              (capture current IDs)
         Else: plan `createItem` with the FULL definition (all parts in one call).
Step 5 → For each entity type:
           a. Generate/reuse 64-bit IDs for entity + properties
           b. Build EntityTypes/{id}/definition.json
           c. Build one or two DataBindings/{guid}.json files
Step 6 → For each relationship:
           a. Confirm both entity types exist in Step 5 output
           b. Generate/reuse relationship type ID
           c. Build RelationshipTypes/{id}/definition.json
           d. Build RelationshipTypes/{id}/Contextualizations/{guid}.json
Step 7 → Base64-encode all parts; stage and locally validate the complete envelope file
Step 8 → **PREVIEW & CONFIRM** — render proposal (greenfield) or change-set diff (brownfield)
         and obtain explicit `yes` from the user. See preview-and-confirm.md (`authoring/preview-and-confirm.md`).
         Do not proceed on anything other than `yes`.
Step 9 → Submit the unchanged confirmed file once: createItem OR updateDefinition (LRO)
Step 10 → Poll LRO until Succeeded; getDefinition; decode in the current shell; verify IDs and bindings; persist a separate post-write snapshot
```

### Script Generation Workflow

```text
Step 1 → Capture user intent (entity types, keys, properties, relationships, source tables)
Step 2 → Save intent as a YAML/JSON spec in the consumer's repo — single source of truth
Step 3 → Generate: (a) the ID map, (b) per-file JSON parts, (c) the composite envelope
Step 4 → **PREVIEW & CONFIRM** — render proposal/diff and require explicit `yes`
         (see preview-and-confirm.md (`authoring/preview-and-confirm.md`)). The textual
         diff against the last-applied envelope snapshot feeds the brownfield change-set.
Step 5 → Submit the unchanged file once (PowerShell: az rest --body "@$payloadPath")
Step 6 → Poll LRO; on success, commit the envelope snapshot + ID map
```

---

## Examples

End-to-end worked examples (create empty ontology → add entity type + non-timeseries binding → add relationship type + contextualization → add timeseries property + Eventhouse binding) live in examples.md (`authoring/examples.md`). Complete fetch-mutate-send bash and PowerShell scripts live in definition-script-templates.md (`authoring/definition-script-templates.md`).


---

## Agent Integration Notes

- This skill is authoring-focused. Pair with a consumption skill (e.g., a Fabric Graph query skill) to validate the ontology end-to-end.
- **Parallelize schema discovery** when the ontology binds to multiple source types:
  - Launch a background `sqldw-cli` task for lakehouse schemas (`INFORMATION_SCHEMA.COLUMNS`) — returns all tables + columns in one query.
  - Launch a background `eventhouse-cli` task for Eventhouse schemas (`.show database schema as json`) — returns all tables + columns in one call.
  - Both run concurrently. Merge results when both complete, then build the ontology model.
- **Merge step is critical** — after discovery, deduplicate property names across `properties[]` and `timeseriesProperties[]`, unify `valueType` for same-named properties across entity types, and prefix collisions before building the envelope.
- When orchestrating multi-step customer workstreams that span Ontology + Eventhouse + Lakehouse, route via an agent (e.g., `FabricDataEngineer`) rather than chaining skills directly.
- Reasonable upstream dependencies to assume: lakehouse tables already exist and have the key columns the user described. If not, the caller should invoke a lakehouse authoring skill first.
