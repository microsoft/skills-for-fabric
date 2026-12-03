# Create a model

Design before you build. The most expensive mistakes in a model (wrong grain, wrong storage mode, wrong keys) are made before the first table exists. Nothing is built until the user agrees with the design.

**Uses:** `manage-model.md` for deployment and refresh; `kb/modeling-standards.md`, sections matching the model's objects and features; `kb/dax.md`, Standards for measures, Context for context-sensitive logic and DAX Queries for validation; `kb/tmdl.md` when writing TMDL; `kb/pbip.md` when creating a PBIP project; `test-model.md` for validation. Load only guidance relevant to the requested scope.

## Checklist

```
- [ ] 1. Frame the model
- [ ] 2. Discover the sources
- [ ] 3. Propose the design
- [ ] 4. Build in dependency order
- [ ] 5. Persist and load data
- [ ] 6. Test
```

## 1. Frame the model

Collect, reusing what the user already said:

- **Purpose and consumers.** Which decisions it supports; reports, self-service analysts, Copilot or agents (AI consumers raise the bar on names and descriptions, see `optimize-for-ai.md`).
- **Business process and grain.** What one fact row is (an order line, a daily balance, a ticket event).
- **Priority metrics.** Their definitions, and the dimensions people slice by.
- **Sources.** Their location, freshness and volume.
- **Security.** Who may see which rows or columns.
- **Target.** Desktop, Fabric workspace or PBIP folder, and the name.

Never fabricate a source or a business definition. When the user is still deciding what to build, do the read-only discovery in step 2 first, then ask one focused round of questions.

For a new subject area in an existing model, design only the new fact and its dimensions: reuse the existing dimensions and follow the model's conventions instead of the naming defaults.

## 2. Discover the sources

Use available tools to inspect the source schema and retrieve the metadata needed for model development, following the Tools section of SKILL.md. Read-only queries only. If nothing can reach the source, ask the user for the schema or a sample query result rather than guessing.

- Inspect schemas, data types with precision and scale, and keys through the source's metadata (SQL endpoint, catalog, file headers). Except for file sources (e.g. CSV), don't download data to learn its shape.
- Use aggregate queries to check key uniqueness, null keys, row counts, date ranges and orphan foreign keys. A sample can't prove a key is unique.
- Look for an existing date table, existing views that already model the business, and calculations already done upstream.

## 3. Propose the design

Write a short design brief:

- Tables with their role (fact or dimension), grain, source and storage mode.
- Relationships with keys and cardinality.
- Measures with their exact definitions.
- Security roles, if any.
- Open questions and the assumptions you'd make otherwise.

If you're blocked (no source, a missing business definition), still deliver the brief with options and a numbered list of exact questions. "Blocked" alone is not an answer.

**Stop for approval** before building, unless the request was already explicit and complete.

## 4. Build in dependency order

For live Fabric authoring, an intentional empty or OneLake-generated model can be the starting point; create it once through `manage-model.md` and inspect existing objects before adding more. If the user requested only an empty model, skip object construction and verify that deliverable through `manage-model.md`.

1. Source parameters or the Direct Lake shared expression.
2. Tables with partitions and columns (types, hidden flags, summarization, sort-by, data categories). Declare columns for explicit partitions, or verify those inferred by OneLake creation, mapped to the query output or the lakehouse column (see Gotchas in SKILL.md).
3. Relationships.
4. Measures with format strings, descriptions and folders.
5. Reusable DAX Functions in dependency order, creating each function before a measure that calls it.
6. Security roles, hierarchies, calculation groups.
7. Model-level settings: discourage implicit measures, turn off auto date/time.

Apply the relevant sections of `kb/modeling-standards.md` throughout and respect the agreed design and object names. Use a current compatibility level. Prefer supported batch operations over separate calls for every column and measure, and avoid unnecessary deploy-fix-redeploy cycles.

## 5. Persist and load data

Save, deploy or export as the user asked, following `manage-model.md` for deployment and verification. If a single complete deployment was requested, finish the entire definition before publishing it. For Fabric deployments, inspect and resolve required source bindings through that workflow before loading data; reuse eligible existing connections without replacing intentional SSO. Refresh the persisted model before testing data; an explicitly requested empty model needs no refresh or data tests.

## 6. Test

Run the applicable layers in `test-model.md` across the new model. A new model passes only when every table has rows within any requested limits, dimension keys are unique and non-blank, every relationship has matching keys, date tables are correctly marked and cover the facts, and every priority metric agrees with an independent calculation at the total and by at least one dimension. Verify the persisted item name too. Report actual results and any checks not run; a model without security roles needs no role-impersonation tests. If a check fails, fix the cause and return to step 5.