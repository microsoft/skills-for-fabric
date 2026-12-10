# query_blueprint field reference

Load this when a draft goes beyond plain scalar parameters and a single optional filter: enum, multi-valued, boolean, object, or identifier parameters; value checks; branches or repeated blocks; output formatting; or a validation diagnostic that names a field. The query-template contract owns the document overview and target policies. The template playbook's validation layers still apply to any field change or repair: every optional parameter omitted and populated, each with its own execution evidence.

## Root, source, and query fields

| Field | Rule |
|---|---|
| `enabled` | Optional; default `true`. A disabled template is never offered at runtime |
| `example_questions` | At most 10 strings of at most 256 characters |
| `embedding_text` | Optional retrieval override, at most 2048 characters |
| `data_sources[].id` | snake_case, at most 32 characters; queries reference it, not the GUID |
| `data_sources[].artifact_id` | Exact source item GUID already bound to the destination Data Agent |
| `queries[].id` | Unique snake_case, at most 64 characters |
| `queries[].data_source` | Optional only when exactly one source exists |
| `queries[].description` | Optional, at most 512 characters |

`origin`, `compiled`, `created_at`, `updated_at`, and `data_sources[].binding` are server-owned.

## Parameters

Each parameter declares `name`, `type`, `description` (1-512 characters), and `required`, plus optional `default`, `validation_value`, and the fields below. Reserved names: `bind`, `literal`, `if`, `else`, `each`, `in`, `as`, `sep`, `has_value`, `is`, `and`, `or`, `not`.

| Field | Rule |
|---|---|
| `multi_valued`, `max_items` | Collections; set `max_items` to 16 or less because one `each` block renders at most 16 elements |
| `minimum`, `maximum` | `integer`, `number`, `date`, `datetime`; only numeric bounds are enforced on tool arguments |
| `max_length` | Strings, 1-4096 |
| `allowed_values` | Required for `enum`: 1-32 objects with `symbol` (snake_case starting with a letter: `^[a-z][a-z0-9_]*$`) and optional `value` (string), `aliases` (omitted, or a list of non-empty strings, never `null`), and `description` |
| `literal_role` | `value` (default), `sql_identifier`, `dax_table`, `dax_column`, or `kql_identifier`; identifier roles need enum values and never use `bind` |
| `value_check` | `existence_query` (required), `recovery_query` (only with an existence query), `on_absent` `recover` (default), `fail`, or `ignore`; at most four parameters |
| `fields` | `object` parameters; at most 12 non-object nested fields |

Enums: callers send the published `symbol`; the renderer also accepts the declared `value` or an alias, ignoring case and separators. `is(name, symbol)` compares symbols. `bind` and value-role `literal` emit the declared string `value` (the symbol when none is declared); do not embed query-literal quotes inside that JSON string, because `literal` adds them. An identifier-role `literal` emits only the author-declared `value`, never caller text.

Enum `allowed_values[].value` is string-valued in the Data Agent package contract: a JSON number there fails deserialization (`E_JSON_MALFORMED`), even when manually rendered numeric DAX executes successfully. The repair is new content: it needs fresh exact-content approval, which an approval of the rejected draft does not cover. For numeric comparisons, use an `integer` or `number` parameter instead, with grounded bounds and a numeric authoring-only `validation_value`. For example, an optional integer month can use `"type": "integer", "minimum": 1, "maximum": 12, "validation_value": 6` with `required: false`, no runtime default, and the unchanged `{{literal month}}` directive. Do not repair a text-versus-integer DAX comparison by changing an enum's JSON value to a number. A text-valued enum with explicit DAX `VALUE` conversion is an unverified alternative, not a certified workaround; validate and execute it separately before recommending a save. Test both omitted and populated cases, and keep source execution distinct from the approved save's package gate.

Every required non-enum parameter without a default needs a representative, non-secret `validation_value`: a real value for which the main query returns rows, such as the top value of the parameter's column by the main measure under the template's fixed filters. It is used only for authoring and validation, never at runtime. A `default` is applied before `has_value`, so omit it when a branch must detect omission. Test a boolean's value with `is(flag, true)` or `is(flag, false)`; `has_value(flag)` is true whenever any value, including `false`, was supplied.

A DAX value check for a `customer` parameter with the contract's tiers: the existence query returns a row only when the name exists; recovery returns its first non-empty tier, and nothing when no tier matches. End the parameter's `description` this way, adapted to the entity: "Customer name, full or partial. If no stored name matches, close names are returned: re-run with the one that clearly names the same customer; ask only when several could." The example checks the whole column, which suits a per-entity answer: a stored name with no rows in scope is a valid "no data" answer. When the template returns the main query's own rows (a report's row list), scope both queries to those rows instead: group the name column under the main query's filters with a measure and filter it to the name. Fact-table filters don't narrow `VALUES` of a dimension column, so a name outside the rows would pass and the main query would return nothing. Never use the answer query as the existence check: it returns a row for any name.

```dax
EVALUATE FILTER(VALUES('Account'[Name]), 'Account'[Name] = {{literal customer}})

DEFINE
  VAR __in = LOWER(SUBSTITUTE(SUBSTITUTE(SUBSTITUTE({{literal customer}}, " ", ""), ".", ""), "-", ""))
  VAR __names = ADDCOLUMNS(VALUES('Account'[Name]), "__n", LOWER(SUBSTITUTE(SUBSTITUTE(SUBSTITUTE('Account'[Name], " ", ""), ".", ""), "-", "")))
  VAR __pattern = CONCATENATEX(GENERATESERIES(1, LEN(__in)), MID(__in, [Value], 1), "*", [Value])
  VAR __tiers = FILTER(ADDCOLUMNS(__names, "__tier", SWITCH(TRUE(), [__n] = __in, 1, LEFT([__n], LEN(__in)) = __in, 2,
      CONTAINSSTRING([__n], __in), 3, SEARCH(__pattern, [__n], 1, 0) = 1, 4)), NOT ISBLANK([__tier]))
  VAR __best = MINX(__tiers, [__tier])
EVALUATE TOPN(10, SELECTCOLUMNS(FILTER(__tiers, [__tier] = __best), "Name", 'Account'[Name]), [Name], ASC)
```

## Directives

```text
{{bind name}}  {{literal name}}
{{#if has_value(name)}} ... {{else}} ... {{/if}}
{{#if is(name, symbol_a, symbol_b)}} ... {{/if}}
{{#each items as |item| sep comma}} ... {{bind item}} ... {{/each}}
```

- Predicates use only `has_value(...)`, `is(...)`, `and`, `or`, `not`, and parentheses: no comparisons, arithmetic, string operations, or another query's result.
- Separators: `none`, `comma`, `and`, `or`, `plus`, `union_all`, `newline`.
- Use `bind` only where the source supports named binding; DAX and literal-only sources reject it.
- Write a literal `{{` in query text as `\{{`.
- Body limits: 65,536 UTF-8 bytes, nesting depth 8, 64 conditional blocks and branches, 8 `each` blocks, 16 rendered elements per block, parenthesis depth 8, negation depth 4, and 32 symbols per `is`.

## Output

| Field | Rule |
|---|---|
| `empty_result_text` | Message for no rows, at most 240 characters |
| `result_noun` | Singular noun for one row, at most 32 characters |
| `columns[]` | At most 64 entries: `name`, `display_name`, `format`, `decimals` (0-6), `currency_code` (uppercase three letters, only with `currency`), `unit` (at most 16 characters), `emphasis` (headline column), `hide` (omit from the answer, keep in file output) |
| `file` | Optional CSV from a `file_output` query, at most 1000 rows |

`format` is one of `text`, `integer`, `decimal`, `percent`, `currency`, `date`, `datetime`, or `duration`. Map an artifact's labels and number formats to `display_name`, `format`, and `decimals` instead of formatting inside the query.

Name each `columns[]` entry as the runtime returns it: the bare column name (`Region`, not the `Sales Region` label FabricIQ `ExecuteQuery` prints) or the measure alias. A declared list limits the answer to those columns, so declare every column the answer needs, or omit `columns[]`.
