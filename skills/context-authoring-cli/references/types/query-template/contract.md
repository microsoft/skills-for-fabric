# Query template contract

Read when drafting or validating a Data Agent template. This file owns the `query_blueprint` v2 document and its Data Agent destination policy. A semantic-model data source does not make the model a template destination. Unknown fields fail closed. Do not author server-owned fields such as `origin`, `compiled`, timestamps, bindings, receipts, hashes, or validation stamps unless the target explicitly requires round-tripping them.

## Root document

Required/important fields: `kind: "query_blueprint"`, `schema_version: 2`, `id` kebab-case max 64, `tool_name` snake_case max 60 and no `tpl_`, `description` 1-1024 chars, 1-4 `data_sources`, up to 12 `parameters`, 1-16 `queries`, and `output`. `enabled`, `example_questions` (max 10), and `embedding_text` are optional. Newly authored `chart` is rejected; preserve historical charts only when round-tripping requires it.

Minimal complete document; replace `<bound-model-guid>` with the exact source model GUID already bound to the Data Agent. Each query's text goes in `body`, never in a `text`, `query`, `dax`, or `sql` key:

```json
{
  "kind": "query_blueprint",
  "schema_version": 2,
  "id": "sales-by-region",
  "tool_name": "sales_by_region",
  "description": "Total sales by region, highest first.",
  "data_sources": [{"id": "model", "kind": "semantic_model", "dialect": "dax", "artifact_id": "<bound-model-guid>"}],
  "parameters": [],
  "queries": [{"id": "main", "role": "tool_output", "data_source": "model", "max_rows": 100,
               "body": "EVALUATE SUMMARIZECOLUMNS('Region'[Name], \"sales\", [Total Sales]) ORDER BY [sales] DESC"}],
  "output": {"tool_result_query": "main", "max_answer_rows": 100, "result_noun": "region"}
}
```

Legacy replacements: `query_template` body becomes `query_blueprint`; `primary=true` becomes query `role`; `output_mode` becomes `output.tool_result_query` plus output fields.

## Data sources, parameters, directives, queries, output

Source `kind`: `lakehouse`, `lakehouse_tables`, `data_warehouse`, `semantic_model`, or `kusto`; dialect `tsql`, `dax`, or `kql` must match. Queries reference local source ID.

Parameter names are snake_case max 48. Types: `string`, `integer`, `number`, `boolean`, `date`, `datetime`, `enum`, `object`. `validation_value` is authoring-only, not a runtime default. Do not add defaults just to make `has_value` true. Collections should cap at 16 because one `each` renders at most 16 elements. Identifier literals require enum values and `literal_role`. Enum entries, aliases, literal roles, value-check fields, reserved names, boolean tests, directive limits, and output columns and formats are in the template field reference.

For entity/value parameters, `value_check` routes validation by query ID, for example `"value_check":{"existence_query":"region_exists","recovery_query":"region_recovery","on_absent":"recover"}`. Keep the existence check exact, because the main query filters on the exact value, and return a row only when the value exists: a `ROW(...)`, `CONTAINS`, or count result always has a row, so every value would pass. A recovery query returns candidates from its first non-empty tier, so the likely match is not buried among prefix matches: equal to the input ignoring case, spaces, and punctuation; then starting with it; then containing it; then, for abbreviations, containing its letters in order from the first (`SEARCH("c*d*s", name, 1, 0) = 1` finds "Contoso Data Systems" for "CDS"). A model's documented matching rule adds a tier; it doesn't replace these. The field reference has a DAX example. Map end users' words (part of a name, a label the artifact shows, a cohort name) to stored values through enum `aliases` or these tiers, never to guessed ones. The `description` ends with the field reference's re-run sentence; without it, the runtime declines a clear match. Never say the candidates are for the user to choose, even when Custom Instructions do: the runtime then asks instead of re-running. Execute every referenced existence and recovery query during live validation.

Directive language is closed, not Scriban: `{{bind name}}`, `{{literal name}}`, `{{#if has_value(name)}}`, `{{#if is(name, symbol)}}`, `{{#each items as |item| sep comma}}`. No comparisons, arithmetic, arbitrary string operations, or access to another query’s result. DAX and literal-only sources reject `bind`.

Query roles: `tool_output`, `file_output`, `existence`, `recovery`. Defaults/max rows: tool_output 500/1000; file_output 1000/1000; existence 1/1; recovery 10/25. Read-only dialect behavior is required: T-SQL query, one DAX `EVALUATE`, KQL tabular query.

`output.tool_result_query` references a `tool_output`. `max_answer_rows` defaults to 50 and maxes at 500. Optional CSV file output uses a `file_output` query and max 1000 rows.

Stable template question families share source/join path, grain, projection, aggregation, ordering, and output semantics. Split when those change materially.

## Validation layers

Keep layers separate: structural contract; package grammar/compile rendering; bounded live read-only execution; business review; target-native validation or write-time package gate. Package validation is not live execution or business correctness. Live execution is not persistence. Runtime selection needs explicit identity/trace evidence.

If package compiler/renderer is unavailable, label checks offline authoring preflight and never clone the package grammar. Execute each optional parameter omitted (or at its default) and populated, each required parameter with a valid representative value (an omitted required parameter only shows the error), materially different branch/boundary cases, and every existence/recovery/output query.

## Semantic-model data-source policy

For a semantic-model source already bound to the Data Agent, use source kind `semantic_model`, dialect `dax`, and that source's exact `artifact_id`. DAX is literal-only; use `{{literal}}`, never `{{bind}}`. `{{literal}}` emits a complete DAX literal: it quotes and escapes string, enum, and date values (`"2023-06-30"`) and leaves numbers bare, so never wrap it in quotes, and compare a date parameter with a date column as `DATEVALUE({{literal start_date}})`. Render execution cases the same way and execute them through FabricIQ. Never use semantic-model template REST for candidate validation or persistence.

Optional DAX filters use `has_value` with an optional declaration that has no runtime default. Keep a representative `validation_value` for authoring/rendering only:

```json
{"name":"year","type":"integer","description":"Calendar year to filter on; omit for all years.","required":false,"validation_value":2025}
```

```dax
EVALUATE
SUMMARIZECOLUMNS(
  'Calendar'[Calendar Year],
  {{#if has_value(year)}} TREATAS({ {{literal year}} }, 'Calendar'[Calendar Year]), {{/if}}
  "total_sales", [Total Sales]
)
```

Do not add `default` when omitted behavior must mean “all years”; a default makes `has_value(year)` true.

## Data Agent target policy

Container is a Fabric Data Agent. Editable state is staging settings; live state follows publish. Sources may be `lakehouse`, `lakehouse_tables`, `data_warehouse`, `semantic_model`, or `kusto` with compatible dialect. Bind to exact source artifact GUID already bound to the agent.

Current collection is `experimental.blueprints`; legacy `experimental.templates` counts as coverage and must be preserved unchanged. Max current blueprints: 64. A `tool_name` must be unique across current blueprints and legacy templates. Mutation replaces the whole `experimental` object through `PATCH staging/settings`; optional activation is `POST staging/publish`.

Each blueprint record stores the complete authored source as a JSON string: `{"experimental":{"blueprints":[{"source":"{...query_blueprint...}"}]}}`. Preserve unrelated records/sibling keys byte-safely. Delete by filtering approved IDs from the full collection. Successful post-save verification must prove source strings, IDs/tool names, `sourceHash`, `parameterRouteHash`, receipts, and preserved siblings.

## Destination boundary

Only a Data Agent is a supported template destination, including for drafts, validation, maintenance, and re-save. Never copy a persisted envelope or receipt across targets, silently translate unsupported sources/dialects, or turn a model-template request into a Data Agent draft without an explicit target change. Re-ground an approved Data Agent requirement against its own bound sources and keep its tool name unique across current and legacy collections.
