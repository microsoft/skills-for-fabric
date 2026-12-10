# Converting report and app queries to query templates

Read only for user-selected Data Agent template requirements grounded in a Power BI report visual, paginated report dataset, or Fabric app query. Resolve the Data Agent first and use a semantic-model source already bound to it; never change that destination to the model behind the artifact. Source files own acquisition and evidence interpretation; this file owns conversion. Verified Answers have their own conversion file. Neither an artifact link nor its extracted queries authorize an automatic conversion batch or Data Agent distillation.

## Any artifact query

- Start from real DAX when available: app query text or an RDL DAX dataset. With only visual bindings, author DAX and label it as authored.
- Parameterize only what the artifact varies (slicers, selectors, report parameters, placeholders, entity keys) as typed parameters rendered with `{{literal ...}}`: an integer for years and counts, an enum for a small stable set confirmed with a `DISTINCT` query, otherwise a string with `value_check`. Keep invariant filters fixed and state them in `description`.
- Keep a multi-select multi-valued (`{{#each}}`); when measures read a selection's minimum and maximum, such as a date range, expose both ends. Omitting a parameter returns the view's scope, computed in the query rather than frozen to today's values: no filter when the picker offers every value; for a verified latest-N available-date selection, an integer count defaulting to the view's N that accepts more, `TOPN({{literal latest_n}}, DISTINCT('Date'[Date]), 'Date'[Date], DESC)`. This is not a substitute for a calendar-relative window. Never turn a picker into a required list of literal values.
- Remove UI-only constructs (highlight or cross-filter injections, generated row caps, paging, formatting-only `FORMAT` wrappers) and list each removal.
- Keep grain, ordering, and ranking. Make a Top N an integer `top_n` with `minimum` 1, a `maximum`, and the artifact's N as default, rendered as `TOPN({{literal top_n}}, ...)`; its `description` says it returns only the top N, not a complete list. Map the artifact's labels and formats to `output.columns`.

## Power BI visual coverage within the selected requirement

Copilot uses a template only when its result, as returned, is the answer: it never filters, ranks, re-aggregates, or compares the rows itself, and each question it declines gets a slower agent answer. For the selected question families, cover every relevant data visual, cards included, merging visuals only when grain, filters, and measures match. Selected Verified Answers add families, never replace a visual's. Give every family optional parameters that reproduce the visual when omitted; a family never narrows the visual's period when omitted:

- **Each grouping or filter column end users name** (product, region, store, channel, category): an enum of every stored value when the set is small, with aliases for colloquial names, otherwise a string with `value_check`. A page filter or saved selection is the default, not the only value; a filter that only excludes values (test rows, blanks) stays fixed.
- **`top_n`** when the family lists rows, ordered by the measure the question ranks by; a rank-by enum when the visual shows several measures.
- **The period end users name** at the axis's displayed level (year and month for a monthly axis, or a date range), defaulting to the period the visual shows: all dates with data when no date filter or saved date selection narrows it; otherwise preserve the verified anchor, range, date column, clock basis and inclusive boundaries. A today-relative filter stays today-relative (UTC in the published Power BI service); a verified first/last-date anchor stays tied to that column's earliest/latest date. Use the latest period with data only when the source explicitly uses that rule, not merely because the visual is a card or says "current". If the anchor is unknown, ask rather than substitute `MAX` or today's date. A trailing latest-N window doesn't answer a question that names a month. A trend also answers the change between two periods. See [relative date slicers and filters](https://learn.microsoft.com/en-us/power-bi/visuals/desktop-slicer-filter-date-range).
- **Shapes end users ask:** counts per category, every row ranked with the top first ("which is highest"), and one entity's row by its key.

Draft those behaviors within the selected requirement rather than asking whether to add every parameter. For example, a product table on a published page saved to one region and the verified relative-date filter **This calendar month**, anchored to **Today (UTC)**, with a monthly axis:

```dax
DEFINE VAR __m = {{#if has_value(year)}} DATE({{literal year}}, {{literal month}}, 1) {{else}} EOMONTH(UTCNOW(), -1) + 1 {{/if}}
EVALUATE TOPN({{literal top_n}}, SUMMARIZECOLUMNS('Product'[Product],
    TREATAS({ {{literal region}} }, 'Store'[Region]),
    {{#if has_value(product)}} TREATAS({ {{literal product}} }, 'Product'[Product]), {{/if}}
    DATESBETWEEN('Sales'[Order Date], __m, EOMONTH(__m, 0)),
    "Units", [Units Sold]), [Units], DESC)
ORDER BY [Units] DESC
```

Here `region` is an enum of every stored region defaulting to the page's selection, `product` an optional string with `value_check`, and `top_n` defaults to the visual's N. `year` and `month` must be supplied together or both omitted. In November with data ending in September, the omitted period remains November, even if it returns no rows; it must not fall back to September. A verified last-date-anchored filter instead derives its range from that anchor. Without the saved date filter, the same family omits the date filter when `year` is omitted. Batch each visual's execution cases.

Use grain from bindings, measures from values or corrected aggregation, and the visual's scope; label DAX authored from bindings as such. When its title overstates its measures, add a caveat, not a substitute calculation. Return what answers the question in one call: labels as stored, every category end users compare, a ratio's numerator and denominator, and the as-of date of latest values. Name those columns in `description`. Cards or KPIs may share one template returning their values in one row with each as-of date. When templates share a metric, each description distinguishes its question from a near miss (latest versus monthly, active versus new). Compare to visual values only when filter state matches.

## Paginated report conversion

Start from `CommandText`: keep the `DEFINE` variables that carry fixed filters and keep `ORDER BY`. Replace RDL macros with contract parameters using `{{literal ...}}`, for example `TREATAS({ {{literal branch}} }, 'Branch'[Code])`; multi-value macros use `{{#each}}`, except for dates reshaped as below. Ground valid values by executing the value dataset or model query read-only. Use an enum for a small stable set, otherwise a value check. Remove generated body caps unless the report is a ranking, use query `max_rows`, and list each removal. Keep every row the normal run shows, blank and total rows included.

1. **Omitted means the normal run,** computed in DAX as the picker rule above says (every available value means no filter, not a list of all values); a verified latest-N available-date list becomes a count defaulting to the report's N, otherwise retain its start/end dates or anchored relative window.
2. **Names:** the rows template takes an optional single name parameter with `value_check` whose existence and recovery queries filter the main query's own rows, as the field reference explains, so a name stored elsewhere recovers to the report's row. Recovery returns the main query's columns, so one call answers. Check that a stored name outside the report rows fails the existence query.
3. **Selected question families:** the rows as shown (one entity's row through the name parameter); a ranking of the same rows, total rows included, with measure and direction parameters and an optional `top_n`; row counts with named and blank rows counted separately; the normal run's selected dates and each measure's actual date; and, when stored total rows exist, the whole population on the latest measure's date, computed once, overall and by each unfiltered column, with the fact's metrics. Each description states that scope in business terms.

## Fabric app conversion

Within the selected requirement, cover every relevant `cards` entry and other view. Views sharing a query shape and differing only by metric or filter may share a family with an enum. A card starts from its extracted `default_query` as written, window and today-based cutoff included; each placeholder becomes a parameter defaulting to `opens_with`, else `fallback`. Return the card's `values`, not the per-period rows behind them; a trend is a separate family. An `unresolved` placeholder takes the filter its `builder` writes for the fallback values; never drop the card or broaden it to every value. A card with `targets` returns its value, target, and progress.

Preserve multi-select interpolation as multi-valued. Name fixed filters in the description, parameterize selectable scope, and map column labels, formats, units, blank and zero transforms to output behavior. Remove UI-only highlight, cross-filter, and paging injections and list each removal. A rolling window becomes a grounded date parameter or caveat; a client cap becomes a bounded `top_n` and a partial-list description.

All converted documents follow the Data Agent template contract, live execution gates, exact review, approved staging-settings save, and separate publish approval. Artifact queries alone are not validation or save consent.
