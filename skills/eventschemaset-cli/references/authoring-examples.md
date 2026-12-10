# authoring: Examples

> **Read `references/authoring.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Examples](#examples)
- [Example 1 — Create an empty Event Schema Set](#example-1--create-an-empty-event-schema-set)
- [Example 2 — Rename an Event Schema Set / change its description](#example-2--rename-an-event-schema-set--change-its-description)
- [Example 3 — Override the definition to add an event type](#example-3--override-the-definition-to-add-an-event-type)
- [Example 4 — Create an Event Schema Set with an inline definition](#example-4--create-an-event-schema-set-with-an-inline-definition)
- [Example 5 — Delete an Event Schema Set](#example-5--delete-an-event-schema-set)

## Examples

### Example 1 — Create an empty Event Schema Set

**Prompt:** "Create an Event Schema Set called `orders-catalog` in my `Analytics` workspace."

**Flow:**
1. Resolve the workspace name → ID via `GET /v1/workspaces` + JMESPath (see the Table of Contents' *Finding Workspaces and Items in Fabric* reference).
2. `POST /v1/workspaces/${WORKSPACE_ID}/eventSchemaSets` with `{"displayName":"orders-catalog"}`.
3. If the response is `202 Accepted`, capture `Location` and poll until `Succeeded`. Report the new item's `id`.

### Example 2 — Rename an Event Schema Set / change its description

**Prompt:** "Rename the `orders-catalog` Event Schema Set to `orders-catalog-v2` in `Analytics`."

**Flow:**
1. Resolve the workspace ID, then resolve the item ID by filtering the list on `displayName=='orders-catalog'`. If none matches, report not found and stop.
2. `PATCH /v1/workspaces/${WORKSPACE_ID}/eventSchemaSets/${ITEM_ID}` with `{"displayName":"orders-catalog-v2"}`.
3. Confirm the updated `displayName` in the response.

### Example 3 — Override the definition to add an event type

**Prompt:** "Add a `BusinessEventType` event `OrderPlaced` (JSON format) to the `orders-catalog` Event Schema Set."

**Flow:**
1. Resolve the workspace ID and item ID (as above).
2. Retrieve and decode the current definition (delegate to the `consumption` mode Get Definition), so the override preserves existing event types/schemas.
3. Append the new `eventTypes` entry (`id: OrderPlaced`, `eventTypeCategory: BusinessEventType`, `format: CloudEvents/1.0`, and — since the user said JSON — `schemaFormat: JsonSchema/draft-07`) to the decoded document.
4. Base64-encode the **complete** updated document and `POST .../updateDefinition` with the wrapped `definition.parts` body, reusing the exact part `path` returned by Get Definition.
5. If `202 Accepted`, poll the `Location` until `Succeeded`. Confirm the new event type is present by re-decoding.

### Example 4 — Create an Event Schema Set with an inline definition

**Prompt:** "Create `payments-catalog` in `Analytics` with a `JsonSchema` schema `PaymentSchema` and an `EventType` event `PaymentReceived`."

**Flow:**
1. Resolve the workspace ID.
2. Build the definition document with the requested `schemas` (`PaymentSchema`, `format: JsonSchema/draft-07`, each entry under `versions` carrying the same `format`) and `eventTypes` (`PaymentReceived`, `format: CloudEvents/1.0`, `schemaFormat: JsonSchema/draft-07`).
3. Base64-encode it and `POST /v1/workspaces/${WORKSPACE_ID}/eventSchemaSets` with `{ displayName, definition: { parts: [...] } }`.
4. Handle `201`/`202`; report the created item `id`.

### Example 5 — Delete an Event Schema Set

**Prompt:** "Delete the `orders-catalog-old` Event Schema Set from `Analytics`."

**Flow:**
1. Resolve the workspace ID and the item ID by filtering on `displayName=='orders-catalog-old'`. If none matches, report not found and stop.
2. Echo the resolved `displayName` + `id`. The prompt already named the item and the delete, so that instruction IS the confirmation — proceed (delete is permanent if `hardDelete=true`).
3. Issue `DELETE /v1/workspaces/${WORKSPACE_ID}/eventSchemaSets/${ITEM_ID}`.
4. Report success (HTTP 200).

---
