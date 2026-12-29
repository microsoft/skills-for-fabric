---
name: semantic-views-cli
description: "Manages lakehouse Semantic Views and their generated models: inspect, edit YAML, publish, validate DAX, delete, OneLake shortcuts. Other models: semantic-model-authoring. Triggers: list semantic views, publish semantic view, shortcut semantic view."
---

> **Telemetry — MANDATORY.** Every `api.fabric.microsoft.com` call must carry
> `x-ms-fabric-skill: semantic-views-cli` (`az rest`: `--headers "x-ms-fabric-skill=semantic-views-cli"`),
> including every LRO poll, `fabric_lro` and retry. Snippets omit it — add it anyway.

> **Updates**: Refresh this skill through your host's plugin or marketplace update flow. For a manual clone, use `git pull`; this skill does not run an automatic session-start update check.

> **CRITICAL NOTES**
> 1. To find the workspace details (including its ID) from workspace name: list all workspaces and, then, use JMESPath filtering
> 2. To find the item details (including its ID) from workspace ID, item type, and item name: list all items of that type in that workspace and, then, use JMESPath filtering
> 3. A Semantic View stores its definition files in a lakehouse view folder, not a standalone Fabric item. Resolve the Lakehouse item, then discover its views. Never invent a `SemanticView` item type.
> 4. Definition files in Context are the source of truth. The generated Direct Lake model and SystemContext output are not direct authoring targets; do not use model-authoring MCP, XMLA (even read-only), or model-definition APIs on them.

# Semantic Views CLI

Create and manage semantic views in Fabric lakehouses. A semantic view stores reusable business definitions in a view folder. In this preview, only `.yaml` definition files are published; other extensions, including `.yml`, are ignored. Publishing creates or updates a read-only Direct Lake on OneLake semantic model that reports and agents query. Edit the definition files, not the generated model. Saving changes does not publish them.

In this preview, [Microsoft Learn](https://learn.microsoft.com/en-us/fabric/fundamentals/semantic-views-overview) says publishing through the Fabric public API with a third-party token is unsupported. Learn does not define which clients that covers, so do not refuse an approved publish on that basis alone: send it once and let the service decide. See [publication support](references/kb/publication.md#authentication-and-eligibility).

## Start here

1. Find the requested workspace, lakehouse and view using existing access. Ask the user when a name is ambiguous or a business decision is missing.
2. Choose a workflow below. Its reference pointers name the guides you need and give paths relative to that workflow file. Resolve links from the file containing them, not from the current shell directory: `../../common/` from this entry page is beside the installed `skills` folder, not inside it. Clickable links are also available in [Reference guides](#reference-guides).
3. Follow the steps in order. Before making changes, read the safety checks and obtain approval for the exact resources and changes.
4. [Report what completed](#report-the-result), what you checked and what remains unknown.

Use the checklist to track progress. Mark a step complete only after its checks pass. Explain blocked or skipped checks and label steps that do not apply.

For **"which views do I have and what are their metrics?"**, follow [Inspect](references/inspect.md#list-views-and-their-metrics). Read the view's files and shared files reached through shortcuts, show each metric's saved expression and source file, then stop. Publication and calculation checks are separate tasks.

## Choose a workflow

Choose the task the user requested. The mode column identifies its category; it is not an extra step.

| User wants to... | Mode | Workflow |
|---|---|---|
| List views, explain definitions or check whether they are published | Consumption | [Inspect](references/inspect.md) |
| Create or edit definitions, update them after table changes, or add a table | Authoring | [Create / edit](references/create-edit.md) |
| Publish saved definitions or republish an existing view | Operations | [Publish](references/publish.md) |
| Query the generated model or prove a change is correct | Consumption / Operations | [Query / validate](references/query-validate.md) |
| Reuse definitions through OneLake shortcuts | Authoring | [Share definitions with shortcuts](references/compose-shortcuts.md) |
| Investigate errors, wrong results or unpublished changes | Operations | [Diagnose](references/diagnose.md) |
| Choose whether to delete view definitions, the generated model, or both | Authoring | [Delete](references/delete.md) |

For combined requests, finish one workflow before starting the next. Stop after saving and checking files unless publishing is also approved. One explicit approval can cover both. Permission to publish does not authorize definition edits; inspection, diagnosis and queries do not authorize changes.

## Terminal write -- the step you must not skip

Reading the reference and planning the change is NOT completing the task. Each mutating workflow ends with one state-changing call. If you did not issue it, nothing was persisted -- say so explicitly rather than reporting success.

| Workflow | Terminal write |
|---|---|
| Save (create / edit) | OneLake `PATCH ...?action=flush` of each approved `.yaml` file (new files), or the conditional rename onto the destination (replacements). Showing the YAML or appending bytes is not saving; read each file back and compare its bytes. |
| Publish | One `POST .../lakehouses/{lakehouseId}/semanticViews/{escapedViewName}/publish?beta=true` with no body, answered `200`, or `202` polled until `Succeeded`. A `202` alone is not success. |
| Delete | OneLake `DELETE` of the approved view folder or files (or the shortcut `DELETE` when the view folder is itself a shortcut), and/or `DELETE .../workspaces/{workspaceId}/items/{modelId}` for the approved model. Listing what would be deleted is not deleting. Then list view folders and workspace items (all pages) to confirm each approved item is gone and retained items remain; a single 404 is not proof. |
| Shortcut | `POST .../items/{lakehouseId}/shortcuts?shortcutConflictPolicy=Abort` answered `201`, then `GET` the shortcut and check its target. |
| Inspect / query | none -- read-only |

Before you report the task done, confirm the terminal call returned success and read the result back as the workflow describes.

## Reference guides

Read only the sections needed for the task.

| Guide | Covers |
|---|---|
| [Source and access](references/kb/source-and-access.md) | Sign-in, permissions, finding views and saving files without overwriting other edits |
| [YAML definitions](references/kb/yaml-definitions.md) | Supported syntax, merged definitions, limits, examples and UI authoring alternatives |
| [List and publish APIs](references/kb/publication.md) | API support, requests, warnings and incomplete publish operations |
| [Run queries and troubleshoot errors](references/kb/query-and-diagnostics.md) | Running DAX, comparing results with source data, and investigating errors |
| [Find the model and check publishing](references/kb/state.md) | Checking saved files, generated files, model IDs and whether the latest changes were published |
| [Sharing definitions with shortcuts](references/kb/shortcuts.md) | Sharing definitions, checking targets and updating consuming views |
| [Validation checks](references/kb/validation.md) | Checking YAML, saved files, API responses and affected reports or agents |

## Access and limits

- Read [COMMON-CLI](../../common/COMMON-CLI.md#authentication-recipes) for authentication and [workspace/item discovery](../../common/COMMON-CLI.md#finding-workspaces-and-items-in-fabric). Use existing authorized context; never switch tenants, broaden permissions or change settings automatically.
- Read [COMMON-CORE](../../common/COMMON-CORE.md#authentication--token-acquisition) for token audiences and [API request handling](../../common/COMMON-CORE.md#core-control-plane-rest-apis) for pagination, throttling and long-running operations (LROs). Use [source and access](references/kb/source-and-access.md) for view permissions and file operations.
- Publishing is one beta Publish REST call; send it with any Fabric REST client the host supports. See [List and publish APIs](references/kb/publication.md#build-the-request-and-check-the-response).
- Use [semantic-model-authoring](../semantic-model-authoring/SKILL.md) for ordinary Power BI model editing and [fabriciq](../fabriciq/SKILL.md) for natural-language questions over reports. Use this skill for YAML-backed Semantic Views, including requests that name a model generated from one: change its view definitions and republish instead of editing the model.
- OneLake shortcuts share definitions within or across lakehouses, not tables or models. The lakehouse using the shortcut needs compatible tables.
- Preserve supported UI alternatives, but never silently substitute UI for an API-only request or bypass browser compliance.

## Must

- Follow the selected workflow. Use [validation checks](references/kb/validation.md) for edits, publication or explicit validation, not as a prerequisite to listing saved metrics.
- Before claiming a metric is missing, model-only or needs copying into local YAML, inspect all contributing local and shortcut files. An incomplete source comparison cannot establish model drift, including in follow-up answers.
- Before saving or publishing, check all `.yaml` files that contribute to the view, including shortcut targets. Reject duplicate keys and unresolved references. Use conditional writes to prevent overwriting other edits, then read the saved files back and compare their contents.
- Obtain approval for the exact changes. Leave unrelated files, tables, models, reports and agents unchanged. Check saving, publishing, the model ID and calculations separately.
- Before deletion, ask whether to remove the saved definitions, the generated model, or both. Explain which reports and agents could be affected, then wait for approval. If a required check fails, stop; an earlier identity check does not replace it.
- Keep actual responses. Report timeouts, warnings, incomplete results and access limits; do not treat them as success.

## Prefer

- Make the smallest change that meets the request. Keep the existing file layout and model ID; do not split files without approval. Explain unsupported features and get approval before substituting an alternative.
- Find facts with read-only requests before asking the user. Ask when a business definition is missing.
- When validating calculations, derive expected results separately from source data. Check both changed metrics and metrics that should remain unchanged.

## Avoid

- Editing generated models or output, broad cleanup, or publishing unrelated views to remove leftover files.
- Overwriting without checking for other edits, retrying a publish before checking its status, or replacing shortcuts with copied YAML.
- Assuming that publishing shared definitions updates consuming views, or that success for one user and lakehouse proves other callers and configurations work.

## Report the result

Keep the report proportional to the request. A list request needs names and the scope searched, not a publication checklist. For changes, identify the target and report the relevant outcomes separately:

- **Saved:** files changed and whether their saved contents matched. For drafts or save-only work, say **not published**.
- **Definition:** datasets, relationships and each metric's exact saved expression, language and source file, alongside a short explanation. Do not substitute paraphrases for formulas.
- **Published:** whether the operation completed, warnings, the verified model ID and whether it stayed the same.
- **Checked:** queries run, expected and actual results, and checks of unchanged metrics. Do not call ordinary query results independently validated.
- **Deleted:** source and model deletion results separately, plus generated files that remain.
- **Still unresolved:** failed, blocked or skipped checks; reports, agents or shortcuts you could not inspect; and the next safe action.

Label checks **passed, failed, blocked, not run or not applicable**. Saving a file or receiving HTTP success does not prove calculations are correct. Keep API responses, resource IDs and query results privately outside this package.

## Examples

| Request | Expected approach |
|---|---|
| "Show me all of the semantic views in lakehouse X." | Find X, read every page of the view list and return the names. The list does not show whether views are published. |
| "What is the definition of semantic view X?" | Read its definition files and explain datasets, relationships and metrics. If you also check whether the model includes the latest changes, report that separately. |
| "Create a semantic view on lakehouse X with tables A, B, C and metrics X, Y, Z." | Inspect schemas and rows. Confirm business definitions with the user, obtain approval for the YAML, save without overwriting other edits, and check the saved contents. |
| "Publish semantic view X." | Check saved definitions and permissions, confirm approval, send the beta Publish request once with no body, then verify the returned model and DAX checks. |
| "My lakehouse schema changed. Update and republish my view." | Find changed columns and affected definitions. Approve the smallest fix, keep the model ID, and check changed and unchanged metrics. |
| "Add my new table to the view and republish." | Find the table. Confirm with the user its name in the model and its relationships. Preserve existing definitions, then save and publish the approved changes. |
| "Delete semantic view X." | Find reports, agents and shortcuts that use it. Confirm folder and model deletion separately, check both results and report generated files left behind. |
| "Shortcut view X from lakehouse Y into view Z, then republish." | Check shortcut targets and tables in Z's lakehouse. Approve links with conflict policy `Abort`, check all YAML together, and publish only Z. |

Example completion: "Saved the YAML. Publishing completed and the model ID is unchanged. Revenue checks passed. Regional totals were not checked because source access was unavailable."
