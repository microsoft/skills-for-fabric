# consumption: Get Event Schema Set Definition

> **Read `references/consumption.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Get Event Schema Set Definition](#get-event-schema-set-definition)

## Get Event Schema Set Definition

Retrieve the full definition of a selected Event Schema Set with the
[Get Event Schema Set Definition](https://learn.microsoft.com/en-us/rest/api/fabric/eventschemaset/items/get-event-schema-set-definition)
operation. The definition contains a schema part (named `EventSchemaSetDefinition.json` per the
definition article; the API may return a versioned name such as `EventSchemaSetV1.json`) plus a
`.platform` metadata part. The schema part's `payload` is base64-encoded JSON describing the
item's `eventTypes` and `schemas`.

> Spec: [EventSchemaSet definition](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/eventschemaset-definition)
>
> **Scope**: `getDefinition` requires `Item.ReadWrite.All` (read + write workspace permissions),
> even though it only reads the definition. (List and Get require read permissions.)
>
> **Identity**: Microsoft Learn documents `getDefinition` (like List and Get) as supporting
> **delegated (user) identity only**, with service principals and managed identities not
> supported. In practice this is **Preview** behavior and service-principal / managed-identity
> access can succeed depending on the tenant (see the top-level Identity note). Prefer a
> delegated user; on **401/403** with an SP/MI, fall back to `az login`.

#### Step 1: Retrieve the Definition

`getDefinition` is a **POST** (not GET) on the Event Schema Set endpoint. It supports an optional
`?format={format}` query parameter. Always send an explicit empty JSON body (`--body '{}'`) —
a POST without a body can return `411 Length Required`.

The examples below assume the common **synchronous `200 OK`** response, whose body is the
definition. `getDefinition` may instead return a **`202 Accepted`** long-running operation with an
**empty body** — the definition is *not* in the 202 response, so piping it straight into `jq`
yields nothing. Handle the async path explicitly (see **If `getDefinition` returns `202 Accepted`** below).

```bash
az rest --method POST \
  --url "https://api.fabric.microsoft.com/v1/workspaces/${WORKSPACE_ID}/eventSchemaSets/${ITEM_ID}/getDefinition" \
  --resource "https://api.fabric.microsoft.com" \
  --body '{}'
```

#### Step 2: Decode the Definition Part

Extract the schema part (everything except `.platform`) and base64-decode its `payload`:

```bash
# Using jq + base64 (Linux; on macOS use base64 -D instead of -d)
az rest --method POST \
  --url "https://api.fabric.microsoft.com/v1/workspaces/${WORKSPACE_ID}/eventSchemaSets/${ITEM_ID}/getDefinition" \
  --resource "https://api.fabric.microsoft.com" \
  --body '{}' \
  | jq -r '.definition.parts[] | select(.path != ".platform") | .payload' \
  | base64 -d | jq .
```

```powershell
# PowerShell (Windows)
$def = az rest --method POST `
  --url "https://api.fabric.microsoft.com/v1/workspaces/$WORKSPACE_ID/eventSchemaSets/$ITEM_ID/getDefinition" `
  --resource "https://api.fabric.microsoft.com" `
  --body '{}' | ConvertFrom-Json
$payload = ($def.definition.parts | Where-Object { $_.path -ne '.platform' }).payload
[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($payload)) | ConvertFrom-Json | ConvertTo-Json -Depth 10
```

#### If `getDefinition` returns `202 Accepted` (async)

1. Capture the original POST's response headers with a header-aware client (for example, `curl -D`).
   `az rest` prints the body only. Save `Location` and `x-ms-operation-id` from the `202`.
2. Poll `Location`, honoring `Retry-After` from the latest response, including a `429`. Stop on
   `Failed` or timeout. HTTP `200` on a poll doesn't mean the operation succeeded; check `.status`.
3. After `Succeeded`, `GET /v1/operations/{operationId}/result` using the saved operation ID,
   or GET the result URL from the successful poll's `Location` header. The poll body holds the
   operation status, not the definition. Decode `definition.parts` from the result body as above.

Send the same Fabric auth and `x-ms-fabric-skill: eventschemaset-cli` on polls and the result GET.

On a synchronous `200 OK`, skip this and decode the POST response directly as shown above.

#### Step 3: Summarize the Definition

The decoded schema part has two top-level collections (both optional):

| Field | Type | Description |
|---|---|---|
| `eventTypes` | `EventType[]` | Event metadata used to communicate between source, Eventstream, and destination items |
| `schemas` | `Schema[]` | Formats used to represent the messages stored in the catalog |

Each **EventType** exposes: `id` (required), `description`, `eventTypeCategory`
(`EventType` or `BusinessEventType`), `format` (required), `envelopeMetadata`, `schemaUrl`,
`schemaFormat`, `schema`, `protocol`, and `protocolOptions`. `schemaUrl` and `schema` are mutually
exclusive.

Each **Schema** exposes: `id` (required), `description`, `format` (required), and `versions` (the
iterations of that schema, each carrying its own `format`).

`format` means different things on either side: `eventTypes[].format` is the envelope format
(`CloudEvents/1.0`), while `eventTypes[].schemaFormat`, `schemas[].format` and each
`schemas[].versions[].format` are payload-schema formats (`JsonSchema/draft-07`, `Avro/1.12.0`).
Report them as they are stored — a bare `Json` is not a value the service accepts.

When reporting to the user, enumerate the event types (id, category, format, and whether they carry
an inline `schema` or a `schemaUrl`) and the schemas (id, format, and version count).

---
