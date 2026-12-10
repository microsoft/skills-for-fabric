# Source: the model

Applies to every semantic model a topic distillation binds, whether the user shared the model or a report, paginated report, or Fabric app led to it. With no other source supplied or found through artifact discovery, it is the only source. The same read-only evidence may ground a selected Data Agent requirement against an already bound semantic-model source; that is not Data Agent distillation.

## Read the model once

1. From the schema overview, run up to five focused JMESPath queries for the expressions, descriptions, and format strings candidates use. `ValueSearch(artifactId=<model GUID>, searchTerms=[...])` the values candidates name. Never repeat Custom Instructions: a conflict between them and an artifact or a finding is a question for the model owner. When no route returns Custom Instructions, list that as a review warning, not a blocker.
2. After the selection, run the common issues check once per model:

```bash
python3 "<skill-dir>/scripts/find_common_issues.py" --model-url "<model link>" --output-path model-findings [--api-host "<resolved Power BI API host>"]
```

Use `--workspace-id` and `--semantic-model-id` when there is no model link. The API host defaults to `api.powerbi.com` and is not read from the link: for any other environment, pass that environment's verified Power BI API host (not the Fabric API host); if none is supported, skip the check and report it as a gap rather than querying production. It reads `INFO.VIEW` metadata and runs read-only DAX through the Power BI [`executeQueries`](https://learn.microsoft.com/en-us/rest/api/power-bi/datasets/execute-queries) API, the JSON-response alternative to `executeDaxQueries`. That needs Read and Build permission on the model and the tenant setting that allows the API, and errors can arrive with HTTP 200; the full execution policy is in the `semantic-model-authoring` skill's service-APIs reference when that skill is installed. Measure expressions also need Write permission, and without it the review lists the checks that didn't run. It runs the most answer-changing checks first, stops at 60 queries or 120 seconds of query time, and never queries DirectQuery or Dual tables, whose queries would run on the source: report what it lists under "Checks not run" as a gap, and raise `--max-queries` or add `--include-direct-query` only when the user accepts the extra load. If the script fails, continue from the schema and report the check as a gap. It prints counts and paths; read `review.md` (and `findings.json` when you need the queries), which list one finding per fact: suggested wording, the expression it comes from, and each confirming query with its result; delete the folder afterwards unless the user asked to keep it. Findings cover a measure filter that replaces the question's filter on a column (and an equivalent column), how latest and current dates are computed, and fact rows missing from their dimension.

## Triage the findings

Findings are evidence, not candidates: you decide what the context keeps, and save nothing from the script as is.

- Check each finding against its evidence. Drop or rewrite a `filter override` marked not confirmed, and any finding whose query failed; group a not-checked override yourself with `ExecuteQuery` before keeping it. An override is confirmed for the measure its grouped query names; group any other measure you name the same way. A finding's queries ran on the model, so the objects it names exist even when a schema projection omits them.
- Keep these confirmed traps; they change answers without any sign in the schema:
  - a `filter override` on a column people filter or group by (a feature, product, account, or region, not a technical flag): those measures give every member the overall total. Name the measures and the column to filter instead.
  - `clock-based measures` and measures `blank with nothing filtered`: latest and current questions come back blank or stale. Give the `latest-date recipe` query.
  - `relationship coverage` on a dimension people group by: those fact rows fall under a blank member, or drop out when the relationship assumes referential integrity. Name the fact column to group or rank by.
- Keep other findings only when they change an answer to the questions the context serves: the artifact's views and Verified Answers, the user's request, or, from the model alone, the measures a business user asks about. Skip what Custom Instructions, descriptions, or existing context already state. `filter default` findings rarely qualify.
- State rules, not snapshots. A measure's last date with a value can be earlier than its date column's latest date and can differ by filter: give the latest-date query, not a date. When sources end on different dates, name each source's date column and say so; cite current dates only as of the check.
- A finding alone never becomes a query shape, and an artifact's scope wins: a measure's default value never joins a view's filter list.

## Other model evidence

Also worth a rule: a measure whose name or description disagrees with its expression, several measures or columns for one concept, inactive or ambiguous relationships, and existing context to refine instead of duplicating.

A measure's name or description that disagrees with its expression or a query result is not a disagreement between sources to stop on: the expression is what the model does. State that behavior and list the stale description as a question for the model owner; it blocks neither drafting nor approval, with or without the common issues check.

## Leave out

Hygiene (missing descriptions, naming, table roles, hierarchy order), measure catalogs and per-concept guides, lists of fixed scopes, defaults, or grains, description or model edits (a `semantic-model-authoring` handoff), and claims that a measure is canonical. They change no answer, and long guidance slows answers and crowds out an artifact's facts.
