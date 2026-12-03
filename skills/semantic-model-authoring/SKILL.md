---
name: semantic-model-authoring
description: "Create, inspect and modify Power BI semantic models in Fabric, Power BI Desktop or PBIP/TMDL. Covers DAX, metadata discovery, AI readiness, best-practice reviews, connection binding, refresh, permissions and deployment. Load before semantic-model operations, including read-only requests. With report edits, use powerbi-report-cli skill for report authoring and PBIP reload/preview; keep model changes here. Use fabriciq for business-data questions."
---

> **Telemetry — MANDATORY.** Every `api.fabric.microsoft.com` call must carry
> `x-ms-fabric-skill: semantic-model-authoring` (`az rest`: `--headers "x-ms-fabric-skill=semantic-model-authoring"`),
> including every LRO poll, `fabric_lro` and retry. Snippets omit it — add it anyway.

> **CRITICAL NOTES**
> 1. To find the workspace details (including its ID) from workspace name: list all workspaces and, then, use JMESPath filtering
> 2. To find the item details (including its ID) from workspace ID, item type, and item name: list all items of that type in that workspace and, then, use JMESPath filtering
> 3. Always consider the [Tool selection priority](#tools) when choosing which tool to use for each operation. Do not default to TMDL edits or direct REST API calls if MCP supports the requested operation and is connected to the target model.
> 4. For operations not exposed by the modeling tools, call the REST API using available tools (see [Service API calls](#service-api-calls)). Verify the authenticated identity and target access before proceeding.
> 5. For Power BI Report edits in the same task: use `powerbi-report-cli` for report authoring, PBIP reload and rendered-page review. If TMDL also changed, follow its model-aware reload workflow. This skill still owns model edits, processing and DAX verification. For model-only work, follow the reload steps below; PBIP alone is not a reason to invoke the report skill.

# Power BI Semantic Model Authoring

Deliver the requested model change, leave everything outside its scope untouched, and prove the result works. A successful save, deployment or query is one piece of evidence, not proof that the model meets the business need.

## Start here

1. **Understand the outcome.** What the user wants, which model and where it lives, and what you may change. Establish who consumes the model when it affects the requested design or assessment. Reuse what the user already said.
2. **Pick the workflow before model operations.** Read the selected workflow and only the applicable knowledge sections named by **Uses:**. Complete these reads in a separate step and wait for successful content results before the first model connection, inspection or edit call; do not issue the reads in parallel with model calls. Resolve Uses paths relative to that workflow's folder. Before changing the model, also read [test-model](./references/test-model.md) to select the relevant checks. Reuse guidance already successfully read in this session; skill activation alone, listing a path or reading tool help is not a substitute.
3. **Set up the tools once** (see [Tools](#tools)) and say which authoring mode you're using.
4. **Discover before asking.** Inspect the model, its conventions and its sources yourself. Ask only for business decisions you can't retrieve. An explicit, complete request already authorizes its stated operation and scope; don't ask for that approval again.
5. **Work in small, tested batches.** Change, validate, test, fix, repeat.
6. **Report back** with the template in [Definition of done](#definition-of-done).

## Workflow selector

| User wants to... | Workflow |
| --- | --- |
| Build a new model, or add a new subject area (fact and its dimensions) | [create-model](./references/create-model.md) |
| Add, change, rename or remove model objects; apply naming conventions | [modify-model](./references/modify-model.md) |
| Discover/list model metadata only | [review-model](./references/review-model.md) |
| Review, audit or explain a model | [review-model](./references/review-model.md) |
| Prepare a model for AI consumption, Copilot or data agents, including descriptions-only work | [optimize-for-ai](./references/optimize-for-ai.md) |
| Check that a model or a change returns correct results | [test-model](./references/test-model.md) |
| Make a measure, query or visual faster | [optimize-performance](./references/optimize-performance.md) |
| Deploy, refresh, inspect refresh history, list permissions, export to PBIP, bind existing Fabric connections, change data sources or access | [manage-model](./references/manage-model.md) |

Workflows are step-by-step procedures in `references/`; follow their checklist, scoped to the requested outcome and affected objects. Load only applicable knowledge sections, reuse evidence already collected, and perform the checks relevant to the change. A narrow request does not require a full-model audit. Let dependencies and risk determine depth, not just the number of objects.

These apply on top of any workflow:

- **Read references narrowly:** use the contents list to select bounded line ranges, or a content-returning search (`grep`/`Select-String`) with enough context to read the applicable section. Do not use filename-only results as guidance. If output is truncated, retrieve only the missing relevant range rather than repeating whole-file reads.
- **AI readiness, even measure-descriptions-only:** read [optimize-for-ai](./references/optimize-for-ai.md) before editing metadata. A metadata inventory is read-only, not authorization to change descriptions.
- **Changing the model:** finish with the applicable checks in [test-model](./references/test-model.md); report runtime checks that cannot run offline as not run.
- **Writing or reviewing DAX** (measures, calculated columns, calculation items, RLS filters, queries): load the applicable sections of [dax](./references/kb/dax.md) first.
- **Writing or reviewing TMDL:** load [tmdl](./references/kb/tmdl.md) first.

## Knowledge files

Knowledge files in `references/kb/` hold the standards and best practices. Each workflow's **Uses:** line says which of these files and sections to load.

| File | Covers |
| --- | --- |
| [modeling-standards](./references/kb/modeling-standards.md) | Shape, storage mode, columns and data types, relationships, date table, measures, reusable logic, security, naming, data source parameters |
| [dax](./references/kb/dax.md) | DAX standards, evaluation context, performance patterns, DAX queries and functions |
| [tmdl](./references/kb/tmdl.md) | TMDL syntax, rules that break loading, safe edits, validation |
| [pbip](./references/kb/pbip.md) | Project structure, editing a project open in Desktop, empty report for a model, deploy |
| [service-apis](./references/kb/service-apis.md) | Fabric model creation with a definition, OneLake sources or empty; connection discovery and binding; definition APIs; Power BI refresh, parameters, permissions and query fallback |

## Tools

Choose one authoring mode at the start of the session and keep it.

1. **Find the modeling tools.** The Power BI authoring MCP server can be registered under any name. Recognize it by its capabilities: operations on tables, columns, measures and relationships, DAX queries, traces, deploy. If you can't see it, search the available tools (for example "semantic model", "Power BI modeling", "DAX query") before you conclude it's missing. Check which targets it supports: a hosted Fabric-only server cannot open Desktop instances or local project folders.

    **Service-only operations:** For operations the modeling MCP doesn't expose, such as Fabric connection binding, check [Service API calls](#service-api-calls) for available APIs and prerequisites. These operations don't require switching authoring mode or accessing TMDL files.

2. **Choose the authoring mode.** Prefer modeling MCP tools that support the target and operation. An existing PBIP/TMDL project remains the source of truth, even when open in Desktop.

    | Situation | Mode | How to work |
    | --- | --- | --- |
    | Desktop or Fabric-hosted model; MCP available | **Live (MCP)** | Connect and edit the running model. Changes are immediately visible; |
    | PBIP/TMDL files; MCP available with ability to load local files | **Offline (MCP)** | [Deserialize, edit and serialize](./references/kb/pbip.md#offline-authoring) through MCP. No running database, queries or refreshes. |
    | MCP unavailable; TMDL available locally or retrievable from Fabric | **File** | Edit [TMDL](./references/kb/tmdl.md) directly. [Service APIs](#service-api-calls) can retrieve, create or update Fabric definitions. |
    | MCP unavailable and no way to access the model TMDL | **Stop** | Ask the user to enable modeling MCP, provide PBIP/TMDL files, or enable [API access](#service-api-calls) for a Fabric target. |

    After offline or file-mode development, follow the [load/deploy and verification steps](./references/kb/pbip.md#offline-authoring); saving files alone does not update a running model.

3. **Keep the mode for the session.** The tools hold the model in memory, so a hand edit to a file while connected is either ignored or overwritten on the next save. Never mix modes in one change. Connecting to a live instance after a reload or deploy to run tests is part of the flow, not a switch: use that connection read-only and keep making changes in the folder. If you must switch (the tools disappear, an operation is unsupported, or the user asks), say so, save or discard pending work first, and reload from the source of truth before continuing. Switch only to a mode that supports the same target and meets its prerequisites.

In MCP mode (live or offline):

- **Read the tool schema before calling it.** Don't write operation names, parameters or enum values from memory: check the tool definition or its help operation, and copy property values from similar objects already in the model.
- **Batch related changes** in one transaction or batch request where the tools support it, so a failure doesn't leave a half-applied change. A complete database definition may include tables, relationships and measures; separate per-object calls aren't required when the tool supports creating them together.
- **Read narrowly and reuse evidence.** List, then get what you need. Don't repeat schema discovery, help calls or definition exports whose results are already in context. For a large model, don't export the whole definition to answer a question about one table.
- **Use the engine.** On a live model (Desktop or Fabric), test with DAX queries, diagnose speed with traces and test security with role or user impersonation. These are the main advantages of tool mode; use them. An offline folder only supports metadata checks until its changes are reloaded or deployed (see [test-model](./references/test-model.md)).


### Service API calls

> **Prerequisite:** Only consider this fallback when an API-capable tool, such as Azure CLI or Fabric CLI, is available and authenticated as the intended principal in the correct tenant, with access to the target Fabric workspace and permission for the requested operation. If these prerequisites are not met, report the limitation and the required setup or manual action instead of attempting API calls.

For service operations or source discovery not exposed by the modeling tools, call the appropriate REST API using an available tool. Read the applicable section of [service-apis](./references/kb/service-apis.md) for the API, audience and constraints.

- **Azure CLI (`az rest`):** reuse the existing Azure CLI authentication and the REST patterns in [COMMON-CLI](../../common/COMMON-CLI.md).
    - Pass `--resource` with the API's token audience from [service-apis](./references/kb/service-apis.md#api-endpoints-and-audiences).
- **Fabric CLI (`fab`):** use [`fab api`](https://microsoft.github.io/fabric-cli/commands/api/) for REST operations, with `-A fabric` or `-A powerbi` for the target API. It also supports [importing a semantic model folder](https://microsoft.github.io/fabric-cli/examples/item_examples/#import-item) for deployment. Check its current help rather than guessing commands or options.

Before calling an API, read the authentication, control-plane, pagination and applicable LRO sections of [COMMON-CLI](../../common/COMMON-CLI.md). Do not change CLI saved login without approval. REST supports service operations not exposed by modeling tools, definition inspection/export, and [creating](./references/kb/service-apis.md#create-semantic-model) or [updating](./references/kb/service-apis.md#update-semantic-model-definition) Fabric models from prepared definitions. Follow the mode and source-of-truth rules above. REST cannot edit a local Desktop model.

## Rules

- **Business meaning first.** Know the grain of every fact and the meaning of every metric before you write DAX. Additive amounts sum; ratios divide totals; entities spanning many rows use distinct counts; balances and snapshots are not additive over time; mixed currencies and units are never summed. A fast or elegant measure that answers the wrong question is a defect.
- **Never invent business definitions.** Sources, join keys, security rules and definitions such as "active customer", "churn" or "fiscal year" come from the user or the data. If one is missing and you can't ask, don't write a guess into the model: propose two or three concrete options with draft DAX and stop.
- **Resolve technical ambiguity with evidence.** Exchange-rate direction, units, signs and key formats can usually be settled by querying the data. If they're still unclear, build on a stated assumption, write it in the description and the summary, and give the alternative.
- **Consistency with what exists comes first.** On an existing model, new work looks like it was always there. Match its naming, measure placement, display folders, format strings and description style, and also its patterns: DAX style and variable naming, how base measures are reused, how time intelligence, currency or scenarios are done (measures, calculation groups or functions), and how relationships and tables are shaped. Do this even where you'd do it differently. You can propose a better approach, but separately, with the reason and the impact, and build with the existing approach unless the user agrees. The exception is a convention that produces wrong results: say so before you follow it. Mention inconsistencies; don't fix them unasked.
- **Smallest complete change, in scope.** Change only what the request needs. Unrequested renames, reformatted DAX, regenerated lineage tags or a compatibility upgrade turn a small change into a risky one. Technical names (partitions, shared expressions, parameters, functions, roles) stay as they are unless the user names them: scripts, refresh and deployment tools depend on them. Review and inspect requests stay read-only until the user approves changes.
- **Preserve what you didn't touch.** Keep lineage tags, partitions, roles, translations, perspectives, annotations, AI metadata and anything you don't recognize.
- **Confirm irreversible or far-reaching changes.** Deleting or renaming objects that reports may use, changing storage mode or data types, upgrading the compatibility level, changing security or overwriting a deployed model need explicit agreement first. Unless the user already authorized that operation and scope, present the exact proposed change so they can approve it in one step.
- **Check what's current.** Preview features, compatibility levels, Direct Lake limits and Copilot behavior change often. Check learn.microsoft.com or the tool's help before relying on them, and say when you couldn't.
- **Errors aren't obstacles to remove.** Never delete or recreate a model or object to get past an error. Stop on permission, credential or sensitivity-label errors and explain what is needed.

## Gotchas

- **Some updates replace the whole object.** Properties you leave out of the request are deleted. Send the complete definition unless the tool documents a partial update.
- **A successful save isn't a working object.** A measure, calculated column or calculation item can save and still be in an error state. Check after every save.
- **A TOM model name isn't the Fabric item display name.** After creation or a rename, verify the workspace item by its ID and requested display name. A query against an old connection proves neither the published name nor the deployment location.
- **Desktop doesn't watch the PBIP folder.** It only sees edits after a reload, and its next save overwrites them (see [pbip](./references/kb/pbip.md#edit-a-project-open-in-desktop)).
- **Explicit partitions don't create columns.** Writing a partition doesn't add its columns to the model; declare each one with a `sourceColumn` that matches the source exactly. For Import and DirectQuery, that's the output of the Power Query query, so infer the columns and types from its final step. For Direct Lake, it's the Delta table's column name in the lakehouse. The separate OneLake-source creation API does infer tables and columns; inspect those instead of recreating them. A missing or misspelled column only fails at refresh or query time.
- **Direct Lake needs framing.** New or changed tables return nothing, or fall back to DirectQuery, until the model is framed. Results alone don't prove a query ran in Direct Lake mode.
- **Hidden isn't secure.** Hidden objects, perspectives and the AI data schema only guide users and AI; anyone with access to the model can still query them. Use row-level or object-level security to restrict access.
- **Names are used where you can't see.** Reports, composite models and AI configuration reference objects by name, so a rename or delete can break them silently.
- **Compatibility upgrades are one-way.** A higher level can't be lowered again, and it needs recent Desktop and service versions.
- **Field parameters:** inspect the actual generated column names before querying the parameter table. Use a bounded table query, not guessed `Value` or `Order` subproperties. Keep measure references valid after table renames; refresh rather than recreating an unprocessed parameter.

## Definition of done

Report each check as passed, failed, not run or not applicable, with evidence. Never report a skipped check as passed.

- **Scope:** only the intended objects changed; everything else is intact (in file mode, review the diff).
- **Valid:** the model loads; all references, relationships, sort-by columns and partition sources resolve; no measure is in an error state.
- **Correct:** new and changed objects passed the applicable checks in [test-model](./references/test-model.md); unrelated results in the affected dependency set remain unchanged.
- **Persisted:** saved, deployed or refreshed as the request required, and the summary says exactly where the change now lives (for example "saved to PBIP, not reloaded in Desktop, not deployed").

End every task with this report; each workflow's Report step says what to add.

```markdown
**Changed:** <objects and what changed, or "nothing (read-only)">
**Where it lives:** <for example: saved to PBIP, reloaded in Desktop, not deployed>

| Check | Result | Evidence |-
| --- | --- | --- |
| Scope | passed / failed / not run / n/a | <how you know?> |
| Valid | ... | ... |
| Correct | ... | ... |
| Persisted | ... | ... |

**Not tested:** <what and why>
**Noticed, not changed:** <side findings>
**Assumptions and open questions:** <list>
```
