# Test a model

A model is tested when its numbers have been checked against something independent. Saving, deploying and "the query ran" are not tests. Use this workflow on its own ("test this model", "check this measure") and as the last step of every change.

**Uses:** `kb/dax.md`, section DAX queries, for test queries.

## Checklist

```
- [ ] 1. Decide what you can test
- [ ] 2. Pick the test layers
- [ ] 3. Get a reference
- [ ] 4. Write and run the queries
- [ ] 5. Fix failures and rerun
```

## 1. Decide what you can test

Start from the requested outcome, changed objects and affected dependencies, using the authoring workflow's scope and evidence rather than rediscovering the model. An inventory-only request is verified in `review-model.md`, not by running this change-validation workflow.

| Situation | Possible tests |
| --- | --- |
| Tool mode on a live model (Desktop or Fabric) | Every layer. |
| Tool mode on an offline PBIP or TMDL folder | Structure only: the definition loads and serializes, references resolve. No data, so no DAX execution, refresh, traces or impersonation. Once the changes are reloaded in Desktop or deployed, connect to that live model to run the rest. |
| File mode | Parse the definition if any parser is available; otherwise review the diff. Write the DAX test queries and hand them to the user, or run them once the changes are live and tools can connect. |

Report unavailable runtime checks as not run, with the queries and prerequisites needed to complete them. Do not deploy or switch authoring modes solely to turn a pending check into a pass.

## 2. Pick the test layers

Run the layers that apply to the change and its dependencies, cheapest first. A new model needs coverage across its objects; a narrow edit does not require a full-model audit. Description or display-folder edits need metadata read-back and confirmation that expressions and unrelated properties stayed unchanged, not numerical tests. Calculation changes need results and relevant regression checks; data and security checks apply when the change can affect those layers. Mark inapplicable layers as such, with the reason. Use aggregate queries; don't pull large row sets.

1. **Structure.** The model loads. References, relationships, sort-by columns and partition sources in the affected scope resolve. Read back saved expressions and metadata; no affected measure, calculated column or calculation item is in an error state (check the object state or error message through the tools or INFO functions after saving).
2. **Data.** New or affected tables have the expected rows after refresh or framing. Relationship keys behave: the "one" side is unique and non-blank, and few or no fact rows fail to match a dimension (unmatched rows show up as a blank member in visuals). Date tables are marked correctly, with unique, contiguous dates covering the facts. Verify any requested row limits for every generated table, including the calendar.
3. **Results.** Query each new measure or measure whose calculation can be affected:
   - by a relevant dimension and at the total, so non-additive logic and total behavior show up;
   - against an independent calculation: a simpler DAX expression, a source SQL query, or a figure the user trusts;
   - at edges: blanks, an empty selection, a single member, the first and last period for time intelligence. For period logic, include partial periods, sparse data and month/year boundaries; verify the anchor within the intended filter scope. For parent-share calculations, test with the parent both present and absent from the grouping.
4. **Regression.** Compare the baseline captured before the change with the same queries after it. Every difference must be explained by the request.
5. **Security.** For each affected role, run the same query with role or user impersonation and check the expected rows are visible, the rest are not, and an unmatched user sees nothing.
6. **Usability.** In the affected scope, visible measures have format strings and descriptions, keys and helper columns are hidden, sort orders work.

## 3. Get a reference

Results are only checked when they're compared with something: the baseline captured before a change, a source SQL query, a simpler DAX expression, or a figure the user trusts. When this workflow ends another one, reuse that workflow's baseline. A single number is weak evidence; a breakdown that adds up to an independently checked total is strong evidence.

## 4. Write and run the queries

When the selected layers require data queries, follow the query rules in the "DAX Queries" section in `kb/dax.md`. Metadata-only checks do not require these query steps.

- Use `EVALUATE` with `SUMMARIZECOLUMNS` for breakdowns and `ROW` for single values. Put the old and new versions of a measure side by side, plus a difference column, to make comparisons obvious.
- Establish the expected result shape before execution: output columns and types, grouping grain, filter scope, ordering, and required subtotal/total rows. For bounded queries, distinguish a ranked subset from a complete result, specify the tie policy and total scope, and verify any strict row cap. A sample or shortened tool preview is not evidence of completeness; inspect truncation/limit indicators and use aggregate checks over the full intended result when needed.
- Define temporary measures in the query (`DEFINE MEASURE`) to try a definition before you write it into the model.
- Use dependency information (for example `INFO.CALCDEPENDENCY`) to find what a change can affect, and include those measures in the regression set.
- Keep queries small, named and reusable. If the project keeps saved DAX queries, offer to add the tests there.
- Batch compatible checks and reuse existing baselines and reference calculations. Run fresh queries after changes that can affect their results, and report actual values rather than just successful execution.

## 5. Fix failures and rerun

Find the cause before fixing: a wrong definition, a wrong relationship or filter path, bad keys in the data, or a wrong expected value. Don't adjust a measure until it matches a number you haven't verified. Data problems (duplicate keys, orphan rows) are reported and fixed at the source, not masked in DAX. After a fix, return to step 4.

Successful queries can still reveal a semantic mismatch. Investigate these signals against the requested business meaning, not as automatic failures:

| Signal | Check first |
| --- | --- |
| The same measure value repeats across groups that should differ | Grouping grain, disconnected dimensions, relationship propagation, helper-table selections and filters intentionally removed by the measure. |
| Distinct requested metrics have identical outputs | The selected measure/parameter mapping and calculation-group context; equal values can also be legitimate. |
| Every row ranks 1 | Whether the comparison set collapsed to the current row, and whether the rank expression reevaluates for each member; genuine ties are valid. |
| All-blank, empty or all-zero grouped output | Whether the scope has data, filter values/tuples exist, date anchors align, and the chosen relationship path reaches the fact. A zero scalar or a legitimate no-data selection is not a failure. |
| Unexpected extra groups or a missing total | Auxiliary nonblank expressions defeating non-empty elimination, cross-table grouping without a fact-backed measure, top-N ties/limits, and all-BLANK total expressions. |

Accept an unusual shape only when supported by the definition and evidence. Correct the query or model cause, not the values to manufacture variation or fill blanks. Rerun affected checks after a fix and reuse unaffected evidence.
