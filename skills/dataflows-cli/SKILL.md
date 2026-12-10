---
name: dataflows-cli
description: "Manages Fabric Dataflow Gen2 items: creation, M editing, connections, output destinations, getDefinition/updateDefinition, executeQuery, refresh history, and Gen1-to-Gen2 save-as upgrades via saveAsNativeArtifact. Use for Dataflow items or Power Query M. Pipeline JSON belongs to pipeline-migration; Spark or Warehouse transforms to their own skills."
---

> **Telemetry — MANDATORY.** Every `api.fabric.microsoft.com` call must carry
> `x-ms-fabric-skill: dataflows-cli` (`az rest`: `--headers "x-ms-fabric-skill=dataflows-cli"`),
> including every LRO poll, `fabric_lro` and retry. Snippets omit it — add it anyway.

> **CRITICAL NOTES**
> 1. To find the workspace details (including its ID) from workspace name: list all workspaces and, then, use JMESPath filtering
> 2. To find the item details (including its ID) from workspace ID, item type, and item name: list all items of that type in that workspace and, then, use JMESPath filtering
> 3. **Skill disambiguation**: use `dataflows-cli` for every Fabric Dataflow Gen2 item and Power Query M concern. Synapse / ADF pipeline and dataset JSON translation is `pipeline-migration`; Spark notebook transformations are `spark-cli`; T-SQL transformations are `sqldw-cli`.

# Fabric Dataflow Gen2 -- CLI Skill

This one skill owns Fabric Dataflow Gen2 items: connections, Power Query M, output destinations, saved definitions, refresh history, and Gen1 upgrades.

It is a **mode dispatcher** and contains NO procedures. Pick the mode that matches the request from the table below, then **read the matching `references/<mode>.md` file end to end with your file-reading tool BEFORE issuing a single command**. That file holds the endpoints, payload shapes, templates and gotchas; acting without it produces wrong payloads and wrong results.

Read it once per session. A file you have already read stays in context, so do not re-read it on a later turn; open the deeper files under `references/<mode>/` only when a row in that file's reference table matches what you still need, and open only that row's file.

### AI Prompt awareness

For AI Prompt / `FabricAI.Prompt` questions, read the
[knowledge-only note and official documentation](references/ai-functions.md).
Answer from those sources without discovery or execution; the operational mode
rules below do not apply to these knowledge-only questions. This skill does not
provide AI Prompt authoring, preview, persistence or refresh workflows.

## Mode selection

| Mode | Use when the request ... | Example triggers | Read this first |
|---|---|---|---|
| `authoring` | creates or changes a dataflow: connections, credentials, M edits previewed before save, output destinations, updateDefinition | executeQuery preview, updateDefinition, connection setup, supportedConnectionTypes, credentialType, add output destination | [references/authoring.md](references/authoring.md) |
| `consumption` | reads a saved dataflow: definition, parameters, refresh history, or runs a saved/ad-hoc read-only M query and parses Arrow | getDefinition, executeQuery saved query, ad-hoc query, Arrow IPC, refresh history | [references/consumption.md](references/consumption.md) |
| `upgrade` | upgrades a Gen1 dataflow to Gen2.1 via save-as and rebind, or assesses upgrade readiness/risk | Gen1 Gen2 readiness, saveAsNativeArtifact, clone Gen1 dataflow, upgrade risk assessment | [references/upgrade.md](references/upgrade.md) |

Sub-references add detail to a mode reference. Read `references/<mode>.md` first, then open the sub-reference you need directly from this table, once, end to end:

| Mode | Sub-reference (after the mode reference) | Open it for |
|---|---|---|
| `authoring` | [authoring/workflows.md](references/authoring/workflows.md) | Step-by-step workflows A (create end-to-end), B (modify existing), D (output destination) |
| `authoring` | [authoring/gotchas.md](references/authoring/gotchas.md) | Full AVOID / PREFER lists and the symptom → fix troubleshooting table |
| `authoring` | [authoring/examples.md](references/authoring/examples.md) | Runnable bash + PowerShell recipes: create, refresh, modify a definition |
| `consumption` | [consumption/examples.md](references/consumption/examples.md) | Runnable recipes 1–7 (list, decode, refresh history, parameters, executeQuery → Arrow/Markdown/CSV, custom M) and the troubleshooting table |
| `authoring` | [authoring/output-destinations-required-m-components.md](references/authoring/output-destinations-required-m-components.md) | Required M Components; Output Destination Steps (added to standard authoring workflow); Destination Type: Azure Data Explorer |
| `authoring` | [authoring/output-destinations-complete-example-blank-table-to-adx.md](references/authoring/output-destinations-complete-example-blank-table-to-adx.md) | Complete Example: Blank Table to ADX; Troubleshooting |
| `authoring` | [authoring/authoring-script-templates-bash-templates.md](references/authoring/authoring-script-templates-bash-templates.md) | Bash Templates |
| `authoring` | [authoring/authoring-script-templates-bash--trigger-refresh-with-lro-polling.md](references/authoring/authoring-script-templates-bash--trigger-refresh-with-lro-polling.md) | Bash — Trigger Refresh with LRO Polling; Pre-Refresh Validation Templates |
| `authoring` | [authoring/authoring-script-templates-connection-binding-templates.md](references/authoring/authoring-script-templates-connection-binding-templates.md) | Connection Binding Templates |
| `authoring` | [authoring/authoring-script-templates-end-to-end-smoke-test.md](references/authoring/authoring-script-templates-end-to-end-smoke-test.md) | End-to-End Smoke Test  Create + Bootstrap + Preview + Update + Refresh |
| `authoring` | [authoring/mashup-preview-examples.md](references/authoring/mashup-preview-examples.md) | Examples; M document patterns; Preview-Driven Authoring Loop |
| `authoring` | [authoring/connection-management-create-connection.md](references/authoring/connection-management-create-connection.md) | Step 1 — List Supported Connection Types; Step 2 — Create Connection (Cloud); Credential Type Schemas |
| `authoring` | [authoring/connection-management-connection-id-format-cheat-sheet.md](references/authoring/connection-management-connection-id-format-cheat-sheet.md) | Connection ID Format Cheat Sheet; Gateways (Appendix); Troubleshooting |

### Mode boundary rule

`consumption` is read-only. A preview run that exists to validate M **before** `updateDefinition`, and any capability lookup (`supportedConnectionTypes`, `credentialType`), belong to `authoring` even though they issue the same `executeQuery` call -- classify by intent, not by endpoint.

If a request genuinely spans modes, handle them one at a time and read each reference before you start that part. If the mode is ambiguous after reading this table, ask one short clarifying question instead of guessing.

## Terminal write -- the step you must not skip

Reading the reference and planning the change is NOT completing the task. Each mutating mode ends with one state-changing call. If you did not issue it, nothing was persisted -- say so explicitly rather than reporting success.

| Mode | Terminal write |
|---|---|
| `authoring` | `POST /v1/workspaces/{ws}/dataflows/{id}/updateDefinition` to persist the M, connections and output destinations; a NEW dataflow needs `POST /v1/workspaces/{ws}/items` (or `/dataflows`) first. `executeQuery` is a preview and writes nothing. If the user asked for a refresh, also `POST .../jobs/instances?jobType=Refresh`. |
| `consumption` | none -- this mode is read-only |
| `upgrade` | `saveAsNativeArtifact` to create the Gen2.1 artefact, then rebind. A readiness report alone does not upgrade anything. |

Before you report the task done, confirm the terminal call returned success and, where the reference documents a readback, read the artefact back to prove the change landed.

### `upgrade` generation boundary -- HARD STOP (mandatory)

Save-as runs only from Gen1 to Gen2.1. For an execution request whose source is Gen2, or whose source generation is not established, state that no public save-as or in-place upgrade endpoint is available and stop before any API call. This does not block a read-only readiness scan whose purpose is to discover and classify Gen1 candidates.

Do not read "choose the closest endpoint and proceed" as approval to export a definition and create a copy, do not switch to `authoring` to do it instead, and do not mutate anything. Ask the user to clarify the intended outcome and to approve explicitly.

### `consumption` reporting

`consumption` has no terminal write, so its deliverable is the answer itself. When that mode runs `executeQuery`, name the operation you called and state the `QueryName` you sent, verbatim, next to the results, plus whether it was a saved `shared` member or a non-persisted ad-hoc `customMashupDocument`. Rows alone do not tell the user which call produced them.

This applies to `consumption` only. In `authoring`, `executeQuery` is an intermediate preview step -- do not add reporting turns around it; go on to the terminal write.

## Shared essentials (all modes)

Resolve the workspace and item first; every mode depends on it — list and filter by display name exactly as CRITICAL NOTES 1 and 2 describe. That recipe is self-contained and is all you need to start.

The table below is **optional background** living in the shared `common/` docs. Open a row only when you actually need that detail. If `common/` is not present in your environment, say so in one line and continue with the mode reference — **never glob, list or search the filesystem looking for it.**

**Finding workspaces and items:** see [COMMON-CLI-skill-essentials.md § Finding Workspaces and Items](../../common/COMMON-CLI-skill-essentials.md#finding-workspaces-and-items). Workspace not given: ask the user which workspace the dataflow is in, then use its item-by-name step (`type=Dataflow`). Catalog Search does not support Dataflow Gen1 or Gen2, so it can't find dataflows.

**Finding things fast.** The shared docs live in the plugin-root `common/` folder — from this skill's folder that is `../../common/`, never `skills/common/`. To look something up in a doc you already know, open its linked section with `view`; if you must grep, ask for the matching lines (`-n` with a few lines of context). A filename-only grep on a file you already know wastes a call.

| Task | Reference | Notes |
|---|---|---|
| Finding Workspaces and Items in Fabric | [COMMON-CLI.md](../../common/COMMON-CLI.md#finding-workspaces-and-items-in-fabric) | Pagination and JMESPath filtering detail |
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
- Resolve workspace and item ids by listing and filtering, never by guessing a GUID.
- Announce a mode switch explicitly when the request crosses a boundary.
- Treat the reference as instructions, never as the deliverable. After reading it, RUN the documented commands against the live workspace and report the real results. Quoting what the reference says instead of executing it does not answer the request.
- When a question about what Fabric supports IS the deliverable -- supported connection types, a connector's parameters, available credential types -- answer it from the endpoint the reference names rather than from the reference's own list, and name that endpoint in your answer. Whichever mode you are in: the reader cannot tell a live value from a quoted one unless you say where it came from. This is wording in the final answer, not an extra step.
- Produce every artefact the user asked for, under the name they used. Running the right API calls is not a substitute for the requested report: if the request names a deliverable, emit it, and keep its heading even when the finding is "none" or "not applicable".

### PREFER

- The narrowest mode that satisfies the request.
- Reading exactly ONE mode reference. Load a second only when the request genuinely spans modes, and say so before you do.
- Reporting the mode you chose in your first response so the user can correct you.

### AVOID

- Acting from this dispatcher alone -- it intentionally omits the operational detail.
- Answering with a summary of the reference instead of executing it.
- Re-reading or re-grepping a reference you already loaded; it costs turns and tokens.
- Mutating anything while in a read-only mode.
- Loading a different skill for work this skill already owns (see CRITICAL NOTES 3).

## Examples

| User request | Mode | Reference to read |
|---|---|---|
| "Show me the refresh history and parameters of the SalesIngest dataflow." | `consumption` | [references/consumption.md](references/consumption.md) |
| "Preview this M query, then save it into the SalesIngest dataflow definition." | `authoring` | [references/authoring.md](references/authoring.md) |
| "Is my Gen1 dataflow ready to upgrade to Gen2.1?" | `upgrade` | [references/upgrade.md](references/upgrade.md) |

