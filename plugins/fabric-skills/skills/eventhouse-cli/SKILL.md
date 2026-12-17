---
name: eventhouse-cli
description: "Manages Fabric Eventhouse and KQL databases: tables, functions, policies, materialized views, ingestion, OneLake shortcuts, and read-only KQL. Use eventstream-cli for Eventstreams and eventschemaset-cli for Event Schema Sets."
---

> **Telemetry — MANDATORY.** Every `api.fabric.microsoft.com` call must carry
> `x-ms-fabric-skill: eventhouse-cli` (`az rest`: `--headers "x-ms-fabric-skill=eventhouse-cli"`),
> including every LRO poll, `fabric_lro` and retry. Snippets omit it — add it anyway.

> **CRITICAL NOTES**
> 1. To find the workspace details (including its ID) from workspace name: list all workspaces and, then, use JMESPath filtering
> 2. To find the item details (including its ID) from workspace ID, item type, and item name: list all items of that type in that workspace and, then, use JMESPath filtering
> 3. **Skill disambiguation**: use `eventhouse-cli` for anything expressed in KQL or stored in a KQL Database. Use the matching `eventstream-cli` mode for streaming topology, and the matching `sqldw-*` skill for T-SQL against a Warehouse or Lakehouse SQL endpoint.

# Fabric Eventhouse / KQL Database -- CLI Skill

This one skill owns Fabric Eventhouse and KQL Database: schema and ingestion management plus read-only KQL analytics.

It is a **mode dispatcher** and contains NO procedures. Pick the mode that matches the request from the table below, then **read the matching `references/<mode>.md` file end to end with your file-reading tool BEFORE issuing a single command**. That file holds the endpoints, payload shapes, templates and gotchas; acting without it produces wrong payloads and wrong results.

## Mode selection

| Mode | Use when the request ... | Example triggers | Read this first |
|---|---|---|---|
| `authoring` | runs KQL management commands (`.create`, `.alter`, `.ingest`, `.drop`), policies, mappings, functions or materialized views | create kql table, kql ingestion, kql retention policy, kql function, materialized view, kql mapping | [references/authoring.md](references/authoring.md) |
| `consumption` | runs read-only KQL (`where`, `summarize`, `join`, `render`), discovers schema with `.show`, or monitors ingestion health | kql query, query eventhouse, time-series kql, show tables kql, explore eventhouse | [references/consumption.md](references/consumption.md) |
| `table-shortcuts` | creates, lists, inspects or deletes a OneLake table shortcut in a KQL database (the Table Shortcuts REST API), or turns its query acceleration on or off, so a Lakehouse, Warehouse or other KQL database table can be queried with `external_table()` | table shortcut in KQL database, KQL shortcut to OneLake table, KQL shortcut to Lakehouse table, KQL shortcut to Warehouse table, create table shortcut, OneLake shortcut in Eventhouse, list KQL shortcuts, delete table shortcut, shortcut query acceleration | [references/table-shortcuts.md](references/table-shortcuts.md) |

### Mode boundary rule

`consumption` may only issue read-only KQL and `.show` commands. Any dot-command that changes state (`.create`, `.alter`, `.ingest`, `.drop`, `.set-or-append`) requires the authoring mode: say so, read `references/authoring.md`, then proceed.

`table-shortcuts` owns creating and deleting table shortcuts and changing their query acceleration; `consumption` may query an existing one with `external_table('<name>')`. To make a OneLake table queryable in KQL, use `table-shortcuts`, not a hand-written `.create external table` and not the generic OneLake shortcuts API, which creates a link that KQL cannot query. A shortcut created inside a Lakehouse rather than a KQL database is not this skill's work.

If a request genuinely spans modes, handle them one at a time and read each reference before you start that part. If the mode is ambiguous after reading this table, ask one short clarifying question instead of guessing.

## Reference index

Read the mode reference first; open a topic file below only when the task needs it. Every
reference is listed here, so read it from this table rather than following a link out of
another reference.

| Reference | Read it when |
|---|---|
| [references/authoring.md](references/authoring.md) | any `authoring` request -- start here |
| [references/authoring-core.md](references/authoring-core.md) | you need the capability matrix, table/schema, ingestion, policy, external table or permission detail behind an authoring task |
| [references/authoring-advanced-operations.md](references/authoring-advanced-operations.md) | materialized views, stored functions, update policies, schema evolution, or monitoring authoring operations |
| [references/authoring-scripts.md](references/authoring-scripts.md) | you want a ready-to-run script for create-and-ingest, schema deployment, export or policies -- **run them from `scripts/`, do not read them** |
| [references/consumption.md](references/consumption.md) | any `consumption` request -- start here |
| [references/consumption-discovery-queries.md](references/consumption-discovery-queries.md) | you need the `.show` discovery queries for schema, tables or ingestion health |
| [references/table-shortcuts.md](references/table-shortcuts.md) | any `table-shortcuts` request -- start here |
| [EVENTHOUSE-CONSUMPTION-CORE.md](../../common/EVENTHOUSE-CONSUMPTION-CORE.md) | connection fundamentals, schema discovery and security, monitoring, performance best practices, or common KQL query patterns -- **read before writing KQL** |

## Terminal write -- the step you must not skip

Reading the reference and planning the change is NOT completing the task. Each mutating mode ends with one state-changing call. If you did not issue it, nothing was persisted -- say so explicitly rather than reporting success.

| Mode | Terminal write |
|---|---|
| `authoring` | `POST .../v1/rest/mgmt` carrying the literal `.create-merge table` (or `CREATE TABLE`-equivalent), `.alter` or `.ingest` command. Composing the KQL management command and showing it to the user is not executing it. |
| `consumption` | none -- this mode is read-only |
| `table-shortcuts` | `POST .../kqlDatabases/{id}/shortcuts` answered `201 Created`, or `202 Accepted` and polled until the operation is `Succeeded`; `DELETE .../kqlDatabases/{id}/shortcuts/{name}`; or the `.alter external table ... policy query_acceleration` command. A `202` alone is not success, and showing the request body is not creating the shortcut; finish with a `GET` of the shortcut by name. |

Before you report the task done, confirm the terminal call returned success and, where the reference documents a readback, read the artefact back to prove the change landed.

## Shared essentials (all modes)

Use supplied IDs directly. Resolve names with CRITICAL NOTES 1 and 2 only when a call needs an ID.

The table below is **optional background** living in the shared `common/` docs. Open a row only when you actually need that detail. If `common/` is not present in your environment, say so in one line and continue with the mode reference — **never glob, list or search the filesystem looking for it.**

**Finding workspaces and items:** see [Item-by-name lookup and pagination](references/shared/item-lookup.md#finding-workspaces-and-items) when needed.

**OneLake DFS requests for table shortcuts:** the [source-table discovery section](references/table-shortcuts.md#resolve-the-source-table) has the host, token audience, storage header and path. For a request about the listing contract only, read that section without issuing the request.

| Task | Reference | Notes |
|---|---|---|
| Fabric Topology & Key Concepts | [COMMON-CORE.md](../../common/COMMON-CORE.md#fabric-topology--key-concepts) | Item types, workspaces, capacities |
| Environment URLs | [COMMON-CORE.md](../../common/COMMON-CORE.md#environment-urls) | Sovereign / non-public cloud hosts |
| Authentication & Token Acquisition | [COMMON-CORE.md](../../common/COMMON-CORE.md#authentication--token-acquisition) | Wrong audience = 401; read before any auth issue |
| Authentication Recipes | [COMMON-CLI.md](../../common/COMMON-CLI.md#authentication-recipes) | `az login` flows and token acquisition |
| Core Control-Plane REST APIs | [COMMON-CORE.md](../../common/COMMON-CORE.md#core-control-plane-rest-apis) | Pagination, LRO polling, rate limiting |
| Gotchas & Troubleshooting | [COMMON-CLI.md](../../common/COMMON-CLI.md#gotchas--troubleshooting-cli-specific) | `az rest` audience, shell escaping, token expiry |

## Rules

### MUST

- Select exactly one mode from the table above before doing anything else.
- Read `references/<mode>.md` end to end, as your FIRST tool call, before the first command of that mode. Read it ONCE, in a single full read: do not re-open it, do not grep it again, and do not page through it. You already have it.
- Apply the same read-once discipline to every other file you load, including nested `references/<mode>/*.md` sub-references and shared `common/*.md` files: open only the ones you actually need, read each ONCE end to end, and never grep or re-open one you already loaded.
- Resolve workspace and item ids by listing and filtering, never by guessing a GUID.
- Announce a mode switch explicitly when the request crosses a boundary.
- When asked to perform an operation, run the documented commands against the live workspace and report the real results.

### PREFER

- The narrowest mode that satisfies the request.
- Reading exactly ONE mode reference. Load a second only when the request genuinely spans modes, and say so before you do.
- Reporting the mode you chose in your first response so the user can correct you.

### AVOID

- Acting from this dispatcher alone -- it intentionally omits the operational detail.
- Answering with a summary of the reference instead of executing it.
- Re-reading or re-grepping a reference you already loaded; it costs turns and tokens.
- Mutating anything while in a read-only mode.
- Loading a different skill for work this family already owns (see CRITICAL NOTES 3).

## Examples

| User request | Mode | Reference to read |
|---|---|---|
| "How many events arrived per hour in the last day in the Telemetry eventhouse?" | `consumption` | [references/consumption.md](references/consumption.md) |
| "Create a KQL table for the sensor feed and a 30-day retention policy." | `authoring` | [references/authoring.md](references/authoring.md) |
| "Show me the tables in the KQL database and their row counts." | `consumption` | [references/consumption.md](references/consumption.md) |
| "Create a shortcut in the Telemetry KQL database to the Orders table in my Sales lakehouse." | `table-shortcuts` | [references/table-shortcuts.md](references/table-shortcuts.md) |
