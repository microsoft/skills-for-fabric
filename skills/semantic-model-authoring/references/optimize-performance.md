# Optimize performance

Make it faster without changing what it returns. Speed claims need a measurement; equivalence claims need a comparison. Changes to what the user sees, or to the model and data, wait for approval.

**Uses:** `kb/dax.md`, section Performance patterns; `kb/modeling-standards.md`, sections Storage mode, Columns and data types and Relationships, only for model changes.

## Checklist

```
- [ ] 1. Reproduce
- [ ] 2. Capture a baseline
- [ ] 3. Diagnose from the evidence
- [ ] 4. Change one thing at a time
```

## 1. Reproduce

- Get the exact slow query: from the report's Performance Analyzer, the user, or by writing the query a visual would generate (grouping columns, filters, measures).
- Resolve the full definitions involved: the measures, the measures they reference, calculation groups in scope, functions, relationships on the filter path, and the storage mode of the tables.

## 2. Capture a baseline

- Run the query with a server trace through the tools: total duration, formula engine versus storage engine time, number of storage engine queries, and their shape. 
- Compare baseline and candidate under the same cache and residency conditions. Separate warm-up from measured runs, repeat measurements, and require improvement beyond run-to-run noise.
- For Direct Lake, distinguish column-loading cost from query execution. Clearing the storage-engine query cache does not necessarily evict resident columns; report cold-start and resident-data timings separately.
- Save the result set. Every candidate must reproduce it exactly: rows, subtotals, totals, blanks.

If you can't trace (no live model, no tools), still help, but say clearly that the gain isn't measured. Propose a rewrite only when it removes a cost you can name; restructuring an iterator without removing per-row work is not an improvement. Keep the original as a hidden `<name> (original)` measure, or leave it unchanged and add the candidate alongside, and give the user a DAX query that compares old and new by a relevant dimension and at the total. Don't launch Power BI Desktop or another engine to get a trace unless the user asked.

## 3. Diagnose from the evidence

Read the trace before you rewrite. Common signals:

| Signal | Usual cause |
| --- | --- |
| Callbacks from the storage engine, or high formula-engine time | Row-by-row work in iterators: context transition per row, `IF` or `DIVIDE` inside an iterator, iterating at a finer grain than needed. |
| Storage engine returns far more rows than the result | Filtering whole tables instead of columns, or materializing a large intermediate table. |
| Many similar storage engine queries | Sibling measures or branches that the engine can't combine into one scan. |
| Expensive distinct counts | Distinct count over a high-cardinality column. |
| Few, clean storage engine queries that are still slow | Data layout: cardinality, data types, relationship design, or for Direct Lake the Delta file layout. |

Treat any rewrite chosen without a trace as a hypothesis. The "Performance patterns" section in `kb/dax.md` lists the rewrites that usually match these signals.

If ordinary rewrites do not help, deepen the diagnosis before changing more DAX:

- **Trace detail.** Inspect per-scan CPU versus elapsed time, materialized rows and peak query memory; aggregate timings can hide bottlenecks. When deriving storage-engine wall-clock time from raw traces, use the union of overlapping intervals, not their sum.
- **Computed key sets.** Investigate large `TREATAS` or `IN` filters and `ININDEX` trace signals that send derived key sets back into fact scans.
- **DirectQuery.** Consider [aggregation tables](https://learn.microsoft.com/power-bi/transform-model/aggregations-advanced) when queries repeatedly scan large facts at a coarser grain.
- **Direct Lake.** Inspect [residency and Delta layout](https://learn.microsoft.com/fabric/fundamentals/direct-lake-understand-storage), including memory pressure, V-Order, file sizes and row-group sizing.

These are hypotheses, not automatic fixes. Upstream source or ETL changes need user approval and belong in the data-engineering workflow, not model-editing tools.

## 4. Change one thing at a time

| Kind of change | Autonomy |
| --- | --- |
| Rewrite a measure or function with identical results | Apply, measure and compare. |
| Change the query shape (grain, filters, blank handling) | **Stop for approval.** It changes what the user sees. |
| Change the model or data (relationships, columns, types, aggregations, upstream layout) | **Stop for approval.** High impact: discuss the trade-offs and prefer testing on a copy. |

Keep the original definition so you can roll back. After each change, compare results with the baseline, then compare timings using the same baseline protocol. A faster version with different numbers is a regression: revert it. If it's still too slow, return to step 3. Stop when the gain is negligible or the user's target is met.

When the model is a PBIP folder open in Desktop, trace and compare on the Desktop instance, but make each change in the folder and reload it before you measure (see the "Edit a project open in Desktop" section in `kb/pbip.md`). To try candidates without reloading, define them as query measures (`DEFINE MEASURE`) in the trace query.
