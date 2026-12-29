# Query / validate

Run read-only queries on the model that belongs to the view. Answering a question and proving a calculation is correct are different tasks.

**Before you start, read how to:**

- Verify the model ID: see **Find the model and check publishing** (`kb/state.md`).
- Check permissions, send a query and inspect its response: see **Run queries and troubleshoot errors** (`kb/query-and-diagnostics.md`).
- To validate calculations, read that guide's *Check calculations against source data* section and the comparison rules in **Validation checks** (`kb/validation.md`).

## Checklist

```text
- [ ] 1. Check the model ID and query access
- [ ] 2. Choose the query; for validation, calculate expected results separately
- [ ] 3. Run read-only queries and check the responses
- [ ] 4. Check whether the latest changes were published, when relevant
- [ ] 5. Report results and any validation limits
```

## 1. Check the model ID and query access

Identify the view's model using a checked publish result, generated metadata or a feature-provided link. Verify the workspace and item GUIDs and SemanticModel type. Stop if you cannot prove the model belongs to the view; never substitute one with a matching name.

Confirm query audience, caller permissions and underlying OneLake data access. Do not change tenant settings, identities or grants. Generated models remain off-limits to XMLA, model-authoring MCP and model-definition APIs.

## 2. Choose the query and any expected results

For an ordinary query, inspect the definitions needed to answer the question and clarify missing business meaning. Do not require a separate SQL query or predetermined expected values merely to return results.

To validate correctness, calculate expected values separately using read-only SQL or a Delta reader with the current transaction-log snapshot. Choose the checks relevant to the change:

- Totals, what each row represents, and distinct counts.
- Individual and combined filters, including filtering through relationships.
- Blanks and keys without matching rows.
- Changed measures, measures that depend on them, and metrics that should stay unchanged.

Include a query that returns different results for the old and new definitions. Before comparing results, specify the expected fields, groups, row count and allowed numeric differences.

Without source-query access, independent correctness validation is blocked, but an ordinary model query may still be possible. Never copy model outputs into expected values or alter source data to manufacture test cases.

## 3. Run queries and check responses

Use the documented Execute Queries request with serialized `serializerSettings.includeNulls: true`. Validate the setting spelling before sending; keep queries within service limits.

Parse the actual HTTP response. Check for errors at the top level and within results and tables. Reject partial or unexpected response shapes. Keep null, zero and missing values distinct; reject nonfinite values. Never substitute previous rows or fabricated results.

For correctness validation, use code to compare actual rows with the expected fields, groups, unique keys and allowed numeric differences. For an ordinary query, return the actual rows and explain any limits; do not claim you checked them against source data.

For a negative test, require the actual error for the exact absent measure, not an arbitrary 400 or authentication failure.

## 4. Explain what the results prove

A successful query shows that this model answered that query for this account. To confirm the latest changes were published, also check that publishing completed, approved file hashes have not changed, and a query reflects the new calculation. When needed, inspect definitions in the supported model view. Matching numbers alone do not prove the exact formula or relationship direction.

If API execution is unavailable, offer **SystemContext > Semantic Views > view > Validate in DQV** only in an authorized managed browser and only when acceptable. For API-only work, report the blocker. Runnable but unexecuted checks remain untested.

## 5. Report

For a query, report the answer, model queried and any limits. For validation, also show expected and actual results, the source used to calculate expectations, filters tested, checks of unchanged metrics and edge cases not covered. Investigate mismatches with **Diagnose** (`diagnose.md`); do not automatically repair or republish.
