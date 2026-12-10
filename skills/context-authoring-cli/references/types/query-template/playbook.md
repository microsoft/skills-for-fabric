# Query template playbook

A query template is a `query_blueprint` v2 document, saved only on a Data Agent, that answers a recurring parameterized question the same way every time. The target owns resolution and writes; this playbook owns grounding, drafting, validation, and review.

## 1. Needs from inspection

The Data Agent guide's snapshot (full blueprint sources, existing coverage, source identities and readiness), capacity, and tool names; never model templates.

## 2. Target rules

| Target | Data sources and dialect | Limits | Validation route |
|---|---|---|---|
| Data Agent | `lakehouse`, `lakehouse_tables`, `data_warehouse` / `tsql`; `semantic_model` / `dax`; `kusto` / `kql`; bound to a source already on the agent | 64 current blueprints; tool names unique across current and legacy | Live read-only execution only; with no validate-only write, the approved save is the first package gate |

A variant or refinement starts from the exact stored `source` of the closest one or two blueprints, never from a summary, and keeps their authored fields; an added filter is a predicate, not a new grouping column.

## 3. Author

1. Bind each query to an existing data source on the destination Data Agent. An explicit model-template request remains unsupported, including a draft; ask before changing its output or destination.
2. Select focused question families (as the contract defines them), proposing to refine close coverage the user selects rather than duplicate it.
3. Ground schema, values, terminology, and report and existing context, including Custom Instructions and Verified Answers:
   - DAX: `fabriciq` `ExecuteQuery(artifactId=<model GUID>, daxQueries=[...])` with rendered DAX unchanged, up to four queries per call. Resolve named values with `ValueSearch(artifactId=<model GUID>, searchTerms=[...])`; if it returns nothing (its index can lag a recently published model), list real values with a read-only DAX query instead of stopping.
   - SQL (Warehouse, Lakehouse SQL endpoint): `sqldw-cli` in read-only consumption mode when available; otherwise an environment-compatible SQL MCP or an already installed, authenticated read-only TDS client (server from the source connection string, the item display name as database). A Fabric API token is not a SQL token. Never start another sign-in, switch accounts, or install a client. With no read-only SQL path, keep a static draft, explicitly unvalidated and unsaved (**Needs your input**). After an approved save of a live-grounded template, read its blueprint validation state (`valid`, `invalid`, or `needsValidation` with `validationError`); `invalid` is a repair, not a success.
   - KQL: `eventhouse-cli` in read-only consumption mode when available; if absent, report the missing skill and keep any draft unvalidated and unsaved, with no invented replacement path, invocation, or installation.
   - Check a source tool's environment against the target's before calling it, and ask for one intent-driven grounding batch per source: schema, selected definitions, joins, bounded samples, distinct values, row-bound evidence. Don't repeat answered catalogs.
4. Draft complete documents under the contract, with the field and conversion references (and their sources) when the SKILL.md index says; converted templates stay on the Data Agent and start no distillation batch.
5. Validate in the contract's layers, covering each optional parameter omitted (or default) and populated, each required parameter with a real value, branches, and every existence, recovery, and output query, through live execution and business confirmation; the write-time package gate comes only after save approval. A populated case must return non-blank rows; a changed query can't reuse earlier rows; batch cases only when their errors and result shapes stay distinguishable. A 429 or `RequestBlocked` is temporary: wait the time it names (or 30 seconds) and retry, up to three times, before calling a case a gap. Validation is not execution, existence proof, ETag proof, or save approval.

## 4. From distillation

Not supported on a Data Agent; artifact queries and curated answers can ground a selected per-item requirement but never authorize a target change or replace live execution.

## 5. Review

The review item is one template, presented with the approval review's batch and revision rules; every complete review, for any action, uses this table in this row order:

| Field | Review content |
|---|---|
| Target and action | Target, type, GUID, workspace, environment, action; source identities and dialects when applicable |
| Template | Exact ID, tool name, and draft version |
| Description | Exact authored description |
| Example questions | Every authored question, or None |
| Output | Columns and types, grain, ordering, row limits, empty-result behavior, file or output routing |
| Validation and results | Structural, grammar, target validation, and case outcomes; business-confirmation status |
| Changes and preservation | Action impact, update diff, stored version, retained content, collisions, capacity |
| Warnings | Material limitations or None |
| Save scope | Exact revision and action, save, publish, and runtime choices, draft and stored versions; approval pending |

Below it:

- **Parameters:** name, type, required, default or omission behavior, constraints, nested fields, enum symbols and values, collection limits, value-check routing, or None. `validation_value` stays in details.
- **Query behavior** in plain language: metric, filters, grouping, existence, recovery, and file behavior, output, row limits, and source and role when needed.
- **Queries:** each exact body once in a fenced block labeled `dax`, `sql`, or `kql`, headed by its query ID and role, with parameter placeholders, directives, and auxiliary queries; never with sample values substituted, paraphrased, or truncated.
- **Result sample** for every materially different case: observed columns and types, representative rows, row count, grain, and interpretation, labeling supplied or offline fixture evidence. A case with no rows is still evidence.

Say when `enabled: false` keeps a template inactive, and when an `embedding_text` override masks a changed description or examples, ask whether to update it too. Deletion reviews show the stored identity, version, removal impact, and exact stored queries; generation validation and execution are Not applicable: deletion. The review also shows each changed or removed record's source and role, whole-collection scope, and what remains unchanged; the payload hash stays in technical details.

## 6. Update, re-save, and delete

- **Update:** read the full definition and ETag or record; preserve unmodified authored fields and omit service-owned stamps and receipts. Any change to query text, parameters, routing, output, description, retrieval metadata, or behavior repeats affected checks, live execution, business review, and target validation. Review the complete replacement with its diff.
- **Delete:** read the exact stored definition, behavior, and version. No validate-and-delete.
- **Re-save unchanged:** follows the target guide's approved-plan rules; never POST an existing ID or convert Verified Answers.

## 7. Failures

400 diagnostics or any rejected save: keep codes, paths, spans, and hints, repair together, rerun affected checks, and get fresh exact-content approval; say the earlier approval covered only the rejected draft. 409 duplicate ID or tool name: reuse the intended record or choose a unique name. Over capacity: consolidate or remove before retrying. Source query errors: correct from the live schema and rerun. Permission denial: report the blocker and keep the draft unsaved. After two focused corrections to one template, set it aside rather than blocking validated siblings.
