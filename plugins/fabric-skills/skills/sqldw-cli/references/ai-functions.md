# Warehouse AI Functions

Use this guide for preview AI Functions in a Fabric Warehouse or SQL analytics endpoint. Live operations follow the selected `authoring` or `consumption` mode; shared safety and prerequisites are linked from the dispatcher.

For explanation or code-only requests, return guidance or SQL without discovery, queries, persistence, or unrequested files. This overrides execution requirements in the dispatcher and mode reference; documentation lookup does not authorize execution.

Read the current [Warehouse AI Functions article](https://learn.microsoft.com/en-us/fabric/data-warehouse/ai-functions) and the [T-SQL function reference](https://learn.microsoft.com/en-us/sql/t-sql/functions/ai-functions-transact-sql?view=fabric) before generating SQL.

Follow the index to each selected function's reference when checking input limits.
The overview currently states 99 KB, but individual references such as
[AI_EXTRACT](https://learn.microsoft.com/en-us/sql/t-sql/functions/ai-extract-transact-sql?view=fabric)
state 15 KB. Disclose this documentation discrepancy rather than promising either
as a verified service limit. Keep samples below the smaller documented limit until
clarified or tested with authorization; do not silently truncate source text.

## Contents

- [Route by intent and target](#route-by-intent-and-target)
- [Supported functions](#supported-functions)
- [Explore results read-only](#explore-results-read-only)
- [Choose explicit error behavior](#choose-explicit-error-behavior)
- [JSON extraction and translation](#json-extraction-and-translation)
- [Persist results authoring](#persist-results-authoring)
- [Cost and repeat execution](#cost-and-repeat-execution)
- [MUST](#must)
- [PREFER](#prefer)
- [AVOID](#avoid)

## Route by intent and target

| Request | Mode | Boundary |
|---|---|---|
| Run a bounded `SELECT` to preview or answer a question | `consumption` | Read-only in Warehouse and SQL analytics endpoints |
| Persist results with CTAS, INSERT, or UPDATE | `authoring` | Warehouse only; SQL analytics endpoint tables are read-only |
| Generate chunks or embeddings in SQL database in Fabric | `sqldb-cli` | Not a Warehouse AI Functions capability |

A standalone preview is `consumption`. A bounded sample that validates an already-requested Warehouse write stays in `authoring`; review it and satisfy the existing approval requirements before writing. Do not turn an exploratory preview into an unrequested write.

Warehouse and SQL analytics endpoint AI Functions are preview. Confirm paid Fabric capacity, the required tenant AI settings, and current region availability. Built-in model usage appears under the AI Functions operation in the Copilot and AI meter; Warehouse or SQL analytics endpoint compute is billed separately.

## Supported functions

| Function | Purpose |
|---|---|
| `AI_ANALYZE_SENTIMENT` | Detect positive, negative, mixed, or neutral sentiment |
| `AI_CLASSIFY` | Choose from caller-provided labels |
| `AI_EXTRACT` | Extract requested fields |
| `AI_FIX_GRAMMAR` | Correct spelling, grammar, and punctuation |
| `AI_GENERATE_RESPONSE` | Generate a response from instructions and optional data |
| `AI_SUMMARIZE` | Summarize text |
| `AI_TRANSLATE` | Translate text to a supported language code |

`AI_GENERATE_CHUNKS` and `AI_GENERATE_EMBEDDINGS` do not apply to Fabric Warehouse or its SQL analytics endpoint. Route SQL database in Fabric requests for those functions to `sqldb-cli`.

## Explore results read-only

1. Discover the target item and columns; do not guess names or IDs.
2. Start with a deterministic `TOP` sample or narrow filter.
3. Execute through `fabric-sqlendpoint-execute_query`.
4. Report output shape, latency, blocked or `NULL` rows, preview status, prerequisites, and separate model billing.
5. Review generated content before relying on it. Responsible-AI filtering, input beyond the selected function's supported limit, transient service issues, or other processing failures can return `NULL`.
6. For a read-only request, stop without persistence. CTAS, INSERT, or UPDATE requires an authorized `authoring` task.

```sql
-- This code uses AI. Always review output for mistakes.
SELECT TOP 10
    ReviewId,
    ReviewText,
    AI_ANALYZE_SENTIMENT(ReviewText) AS Sentiment,
    AI_SUMMARIZE(ReviewText NULL ON ERROR) AS Summary,
    AI_EXTRACT(ReviewText, 'product', 'issue', 'severity') AS ExtractedFields
FROM dbo.Reviews
WHERE ReviewText IS NOT NULL
ORDER BY ReviewId;
```

## Choose explicit error behavior

Every supported Warehouse AI Function accepts an optional `ON ERROR` clause at
the end of its arguments, **without a separating comma**: `AI_SUMMARIZE(ReviewText NULL ON ERROR)`.

- `NULL ON ERROR` returns `NULL` and is the default.
- `ERROR ON ERROR` fails the entire query when any value cannot be processed.
- `DEFAULT <value> ON ERROR` returns a caller-selected fallback.

Use `ERROR ON ERROR` when partial results are unacceptable. Use a default only
when it is semantically valid and type-compatible; otherwise retain `NULL`,
inspect failed rows, and retry only those values when appropriate.

```sql
SELECT TOP 10
    ReviewId,
    AI_CLASSIFY(
        ReviewText,
        'service',
        'cleanliness',
        'location',
        'other'
        DEFAULT 'unknown' ON ERROR
    ) AS Category
FROM dbo.Reviews
WHERE ReviewText IS NOT NULL
ORDER BY ReviewId;
```

## JSON extraction and translation

`AI_EXTRACT` returns JSON text. Check for a `NULL` AI result before treating the
extraction as complete, and use `OPENJSON` when separate typed columns are
needed.

`AI_TRANSLATE` currently documents these language codes: `cs`, `de`, `el`,
`en`, `es`, `fi`, `fr`, `it`, `pl`, and `sv`. Recheck the function reference
before promising language availability.

## Persist results authoring

1. Confirm the target is a Fabric Warehouse. Do not mutate Lakehouse or Mirrored Database tables through a SQL analytics endpoint.
2. Run and review a small read-only `TOP` sample before any mutation.
3. Prefer CTAS or a staging table for reusable enrichment instead of recalculating model output in downstream queries.
4. For in-place updates, preserve source text with `ISNULL(<ai function>, <original>)`.
5. Execute through `fabric-sqlendpoint-execute_query`.
6. Read the target back, verify row counts and output shape, and report rows with `NULL` AI output. Include the Warehouse and schema-qualified table name in the final report, including on subsequent readback turns.

```sql
-- This code uses AI. Always review output for mistakes.
CREATE TABLE dbo.ReviewEnrichment
AS
SELECT
    ReviewId,
    AI_ANALYZE_SENTIMENT(ReviewText) AS Sentiment,
    AI_SUMMARIZE(ReviewText) AS Summary,
    AI_EXTRACT(ReviewText, 'product', 'issue', 'severity') AS ExtractedFields
FROM dbo.Reviews
WHERE ReviewText IS NOT NULL;
```

```sql
UPDATE dbo.Reviews
SET CleanReviewText = ISNULL(AI_FIX_GRAMMAR(ReviewText), ReviewText)
WHERE ReviewText IS NOT NULL;
```

## Cost and repeat execution

- Keep text enrichment in set-based T-SQL rather than having an agent transform
  each row separately. Reuse the reviewed SQL in data pipelines.
- Materialize output in a Warehouse staging or target table; process new or
  changed rows instead of repeating model calls in dashboards or downstream queries.
- A repeatable SQL workflow does not guarantee identical AI output on reruns.
- The [Warehouse overview](https://learn.microsoft.com/en-us/fabric/data-warehouse/ai-functions)
  cites 20-100 rows/second near the introduction, but its Remarks cite 10-30 text
  values/second. Disclose the conflicting estimates; neither is a throughput
  guarantee.
- Do not promise fixed throughput; input size, complexity, capacity, and
  service load affect execution. Measure model charges and query compute together.

## MUST

- Use only the seven supported Warehouse functions.
- Bound and review a read-only sample before any persisted enrichment.
- State preview status, paid capacity, tenant AI settings, region availability, separate billing and selected-function input limits, including in code-only answers; disclose conflicting documentation.
- Read mutations back and preserve source values when `NULL` must not erase them.

## PREFER

- CTAS or staging tables for reusable output.
- `TOP` plus `ORDER BY`, or a narrow predicate, for deterministic sampling.
- Current documentation over fixed throughput or model promises.

## AVOID

- `AI_GENERATE_CHUNKS` or `AI_GENERATE_EMBEDDINGS` in Warehouse.
- DML against SQL analytics endpoint tables.
- Recomputing the same model result in every downstream query.
- Large mutations without cost, latency, and `NULL` review.
