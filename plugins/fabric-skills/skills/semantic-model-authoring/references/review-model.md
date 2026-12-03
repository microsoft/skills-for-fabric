# Review a model

Return the requested inventory or give the owner a short, prioritized assessment of what's wrong and why it matters. Both are read-only until the user approves changes.

**Uses:** `kb/modeling-standards.md`, all sections for a full review or the matching section for a focused one; `kb/dax.md`, Standards and Context for measure logic or DAX Queries for metadata queries. A metadata inventory alone needs no modeling-standards assessment or `test-model.md` pass.

## Checklist

```
- [ ] 1. Understand the context
- [ ] 2. Take an inventory
- [ ] 3. Evaluate
- [ ] 4. Report
```

## 1. Understand the context

Establish whether the request is an inventory or an assessment, the exact target model and the requested categories or areas. For inventory only, that is enough context: do not ask about consumers or business definitions. For an assessment, find out, or infer and state, who consumes the model, how widely it's shared, and whether it's in development or production. Severity depends on it: a model that Copilot answers from across the company is held to a higher bar than a personal prototype.

## 2. Take an inventory

Retrieve only the inventory needed for the requested scope. Reuse metadata already collected unless the model has changed or the user requests fresh execution. For a full review, get the big picture before the details:

- Tables with storage mode, partition source, row counts and size when available; parameters and shared expressions.
- Relationships with cardinality, direction and active state.
- Measure count per table, calculation groups, field parameters, roles, perspectives, cultures.
- Compatibility level and model settings (auto date/time, discourage implicit measures).

For an inventory-only request, return every requested category, not just table and measure names: columns with data types, measures with their home table and format string, relationships with endpoints, and counts when requested. An empty category has a count of zero. Stop after the inventory and report; don't expand the request into an audit or ask who consumes the model.

For a standards review, prefer structured metadata operations when available; do not retrieve the same inventory again through DAX just to reconfirm it. When the user explicitly asks for DAX INFO discovery, or metadata operations are unavailable, use `INFO.VIEW.TABLES()`, `INFO.VIEW.COLUMNS()`, `INFO.VIEW.MEASURES()` and `INFO.VIEW.RELATIONSHIPS()`. Inspect a bounded sample of the returned schema before projecting fields; do not guess column names or retry guessed alternatives. Batch compatible queries when supported. For large models, bound or page the output instead of reading every expression.

When asked to run a scope-estimation query, execute a fresh `EVALUATE ROW(...)` using `COUNTROWS(INFO.VIEW.TABLES())`, `COUNTROWS(INFO.VIEW.COLUMNS())` and `COUNTROWS(INFO.VIEW.MEASURES())` for the requested categories. Return its actual counts, including zero, rather than reusing counts from earlier turns.

Only if a required INFO function is unavailable, enumerate the functions exposed by the active engine/version:

    ```dax
    EVALUATE
    SELECTCOLUMNS(
        FILTER(
            INFO.FUNCTIONS(),
            LEFT([FUNCTION_NAME], 5) = "INFO."
        ),
        [FUNCTION_NAME], [DESCRIPTION]
    )
    ```

## 3. Evaluate

For inventory-only requests, this step is not applicable. Otherwise check against `kb/modeling-standards.md`, in this order. When the user asks about one area (naming, performance, security), evaluate that area and its relevant correctness and security implications; say what you didn't review. Go lighter on the lower categories when critical findings already decide the next step.

1. **Correctness.** Sums over mixed currencies or units, averaged ratios, non-additive balances summed over time, measures in an error state, broken sort-by or references, invalid format strings, ambiguous filter paths, duplicate keys on the "one" side, inactive relationships nothing uses.
2. **Security and exposure.** Sensitive or personal columns visible without need, missing or fail-open RLS, perspectives or hidden flags used as security.
3. **Design.** Star-schema violations, unmarked or gappy date table, auto date/time on, bidirectional or many-to-many without a reason, calculated columns that belong upstream.
4. **Performance and size.** High-cardinality columns that aren't needed, unsplit DateTime, unused columns and tables, storage mode that doesn't fit the source.
5. **Usability and AI.** Missing descriptions and format strings, visible keys, names that break the model's convention, duplicate or overlapping measures (for AI consumers, go deeper with `optimize-for-ai.md`).

Not every standard fits every model. Explain why a finding matters for this model, and don't report rule violations that have no consequence.

## 4. Report

For inventory only, return the requested categories and counts, including empty categories, identify the model and any retrieval limitations, and confirm nothing changed. Do not produce a findings table or ask for approval to fix things.

For an assessment:

List the findings in this table, sorted by severity (high, medium, low). Name specific objects: "some columns are missing descriptions" is not actionable, a count with examples is.

```markdown
| # | Severity | Object | Problem | Why it matters here | Proposed fix |
| --- | --- | --- | --- | --- | --- |
| 1 | High | [Margin (%)] | Averages a ratio across rows | Totals are wrong in every visual | Divide summed margin by summed revenue |
```

Then say what you'd fix first and what you didn't review. A review changes nothing, so the Definition of done report is only needed once fixes are applied.

**Stop for approval:** ask which fixes to apply. Make the approved ones through `modify-model.md`, which has its own testing and report.

## Gotchas

- **Do not use `INFO` DAX functions to retrieve role memberships.** `INFO.ROLEMEMBERSHIPS()` returns empty or incomplete results. Role members are assigned at the service level (Entra ID) after deployment, not in the model definition — so DAX `INFO` functions cannot reliably surface them.