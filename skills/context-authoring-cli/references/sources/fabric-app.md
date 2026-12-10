# Source: Fabric app

Applies when a Fabric app is supplied or discovered. Fabric apps are code-first AppBackend projects. Connector apps bind `fabric-semanticmodel` entries of `connectors[]` in the app's YAML configuration and call `client.connectors.<name>.executeQuery({query})`; older apps use `@microsoft/fabric-app-data`: aliases in `semanticModels` map to `{workspaceId,itemId}`, and code runs `semanticModel(alias).query(dax)` or `useSemanticModelQuery({connection, query})`.

## Acquire source

Use the first available source. Treat every field and layout as optional; report gaps instead of guessing.

1. Project folder or repository: run the extractor on it, then confirm in files. Inspect connector YAML or `fabric.yaml` (`profiles.<name>.semanticModels.<alias>` and `activeProfile`; dev and production profiles can bind different models), `src/fabric.generated.ts`, `src/queries/**` (`.ts` factories export `connection`, `query`, and `columnMetadata` with labels and formats), components under `src/`, app data folders, README, and function code. Skip `node_modules`, `.env*`, `*.config.json`, tests, lockfiles, and agent files.
2. App link or ID only: run the public-API fetcher once:

```bash
python3 "<skill-dir>/scripts/fetch_app_bundle.py" --app-url "<app link>" --extract
```

`status: ok` yields `extraction` and a temporary `bundle_folder`; delete it when analysis is done. `status: unavailable`: report `attempts` and relay `next_step`, which names exactly what to request. `status: error`: fix the input or sign-in as the message says and rerun once. Never sign in to the hosted app or download its pages. If the helper itself fails, use the app's public `getDefinition` through `az rest`, poll the [LRO](https://learn.microsoft.com/en-us/rest/api/fabric/articles/long-running-operation), decode `InlineBase64`, unzip, and search text files for `EVALUATE`, `DEFINE`, and `itemId`.
3. For a folder or saved files run:

```bash
python3 "<skill-dir>/scripts/extract_app_queries.py" <folder-or-files> --output-path app-queries.json
```

It reads text only and writes `models` (`uses` counts how often the code names each alias), `queries`, `filter_fragments`, `replacements`, `constants` (literals behind `${name}` placeholders and DAX fragments the code assigns once), `initial_state`, `targets`, `cards` (each card's query with the selections the app opens with filled in, its values, weights, window, and targets; a query repeated at several locations gets one card per location, with its own model), `columns`, `ui_text`, `url_hosts`, and `warnings`. Work from that file; open an app file only at a location it reports, instead of reading minified bundles.
4. Resolve each model `itemId` with `ResolveFabricItem(fabricItemId=<itemId>)`. Keep only semantic models. An inaccessible or non-model connection is a gap. No models and no DAX, with external `url_hosts`, means no semantic-model evidence.

## Scope

An app's views answer its users' business questions. For topic distillation, target the model the user names; otherwise the main model is the one with the highest `uses`. Inspect every view it powers for reusable topic guidance: each landing-view `cards` entry, then the other views. For a selected Data Agent requirement, retain the agent as the destination and use only evidence from its already-bound model source; `uses` never changes that binding. A query already returned by the extractor does not need another extraction, but remains evidence rather than live validation. Group related topic rules by subject, not one item per card or query.

Start each card's evidence from `default_query` as written, with its window and today-based cutoff. Resolve placeholders from `opens_with`, else the `fallback` values and the filter its `builder` writes; do not drop a card or widen its scope merely because a placeholder is marked `unresolved`. A placeholder with `transform` (the selection is computed before it reaches the query) or `opens_with_candidates` (defaults disagree) has no `opens_with`: read the transform or the app state at the reported location instead of guessing. Record the card's `values`, not just the per-period rows behind them, and distinguish a headline from a trend. A card with `targets` supplies the goal and progress calculation as well as the metric. The distillation rules' open-question topic uses the landing cards' measures and default period, without today's values or attributing outcomes to a person.

## App evidence

| App evidence | Signal |
|---|---|
| Alias and profile model bindings | Context per bound model, main model first; the model's item ID, not the app's |
| Placeholders and replacements such as `{{season}}`, `__ROUTE__`, `${value}` | Evidence of selectable scope; resolve initial and fallback values, including multi-select `IN` fragments |
| Dynamic table, filter, or clause interpolation | Read code at the query location to recover the pieces; a gap if unresolved |
| Filter fragments, `constants`, or wrappers applied to queries | Fixed or selectable scope, or a rule when the filter is business context. A filter every query on the model applies is the app's population: a rule for the questions it covers |
| `targets`: goals, baselines, thresholds the app defines | The app's own facts: they need no model support and are not volatile numbers. A card's value comes with its target and the progress the app shows (such as actual ÷ target); a rule states each target and how progress is computed |
| UI-only highlight, cross-filter, or paging injections | UI behavior, not a business rule; exclude from durable guidance and document any removal in read-only evidence queries |
| Column labels and formats | Vocabulary, keywords, display names, formats |
| Titles, subtitles, descriptions, hints, and other `ui_text` | Wording, keywords, example questions, clarifications; a rule only when the model supports it |
| External APIs or non-model providers | Business cues only; never a query shape |
| Client transforms such as `/ 60`, rounding, `?? 0` | Unit, blank, and zero caveats and output formatting |
| `initial_state` or a mode (`useState("ACTUAL")`), relative windows (`TODAY()`, `EOMONTH(..., -12)`), client row caps | An initial state is that view's scope, not a model-wide default; a rolling window becomes a date rule or caveat, retaining the app's actual clock basis when explaining it; a cap means the list is partial |

Resolve dynamic values against the model (column type, `DISTINCT` values); do not evaluate app code. Scan function or server-side code (APIs, proxies, jobs) for model queries and business rules, and say so when it holds no model evidence. A client-side join across models is not a model relationship. An app query is evidence, not live validation.
