# DAX

DAX that runs is not the same as DAX that is right, or fast on a large model. Load this before you write or review any DAX: measures, calculated columns, calculation items, RLS filters, functions and queries. On an existing model, its DAX style wins (see the consistency principle in the skill); these are the defaults and the traps.

## Contents

- [Standards](#standards)
- [Context: where wrong numbers come from](#context-where-wrong-numbers-come-from)
- [Performance patterns](#performance-patterns)
- [DAX Queries](#dax-queries)
- [DAX Functions](#dax-functions)

## Standards

- **References:** model columns always as `'Table'[Column]`, with the table name in single quotes even when it doesn't need them; measures always as `[Measure]` without a table. Moving a measure then never breaks an expression, and a reader can tell measures from columns.
- **Extension columns** are created inside an expression by `SUMMARIZECOLUMNS`, `ADDCOLUMNS`, `SELECTCOLUMNS` or `ROLLUPADDISSUBTOTAL`, and usually have no table. Name them with an `@` prefix and refer to them as `[@Name]`, so they aren't mistaken for measures.
- **Variables split the logic.** Use clearly named variables for meaningful intermediate results, scalar or table, and expressions reused in the same evaluation context. A variable captures its value in the context where it's defined; it is not a reusable expression. Keep measure references inside each context where they must be evaluated. Variables improve readability; do not assume they improve performance. Prefix variables with `_` unless the model uses another style.
- **Build on base measures.** Reuse `[Revenue]` rather than repeating `SUM ( 'Sales'[Net Amount] )` with a filter. One definition per business rule.
- **Ratios with `DIVIDE`.** For a complement that should stay blank when the denominator is zero or blank, use `DIVIDE ( y - x, y )`, not `1 - DIVIDE ( x, y )`: the latter returns 1 when the division returns BLANK. Use `/` when the denominator is known to be nonzero and nonblank; benchmark performance-sensitive rewrites.
- **BLANK is a feature.** Don't add `+ 0`, `COALESCE ( ..., 0 )` or `IF ( ISBLANK ( ... ), 0 )` unless the business definition requires zero: they can make visuals show members with no data. Defaults must express a business rule.
- **Filter columns, not tables.** Don't use a whole table as a filter argument in `CALCULATE` or `CALCULATETABLE`, such as `FILTER ( 'Date', ... )`: it filters the expanded table, including columns from related lookup tables reached through regular many-to-one relationships, and can constrain more than the intended columns. Use column predicates, with separate arguments for independent conditions. Compound predicates with `&&` or `||` are valid when needed. Use `KEEPFILTERS` to intersect with an existing filter rather than replace it. This rule concerns table-valued filter arguments, not intentional filter removal with `REMOVEFILTERS ( 'Table' )`.
- **Measures in filter conditions.** A boolean filter can't reference a measure. A variable can supply a fixed scalar threshold. For a condition reevaluated per entity, use `FILTER` over only the columns of the required grain, such as `FILTER ( VALUES ( 'Product'[Product Key] ), [Revenue] > 1000 )`.
- **Prefer functions that state the intent.** Use `REMOVEFILTERS` to clear filters and keep `ALL` for when a table is needed, so a reader knows which of the two `ALL` would mean. Use `TREATAS` to apply a filter across tables without a relationship, rather than `INTERSECT` or `FILTER` with `CONTAINS`; it is clearer and usually faster. Use `SELECTEDVALUE` rather than `IF ( HASONEVALUE ( ... ), VALUES ( ... ) )`.
- **No errors as control flow.** Avoid `IFERROR` and `ISERROR`; guard expected invalid inputs with `DIVIDE` or explicit checks using `IF`. `COALESCE` handles BLANK, not errors. Never leave `EVALUATEANDLOG` in a model.
- **Keep numeric measures numeric.** Use format strings or dynamic format strings instead of `FORMAT` unless the requested output is text.
- **Format for reading.** One function argument per line when an expression doesn't fit on one line, and consistent indentation. Comments only for business rules the code can't show.

The standards together, in one measure: meaningful variables, base measures reused, a column filter that respects the user's selection, `DIVIDE` keeping BLANK when there is no revenue, and a comment only for the business rule.

```dax
High Discount Revenue (%) =
VAR _revenue = [Revenue]
VAR _highDiscountRevenue =
    CALCULATE (
        [Revenue],
        KEEPFILTERS ( 'Sales'[Discount Rate] >= 0.2 ) // 20% or more needs manager approval
    )
RETURN
    DIVIDE ( _highDiscountRevenue, _revenue )
```

A column predicate instead of a table filter: when rewriting existing DAX, verify results because the original may also constrain other columns or related lookup tables. `KEEPFILTERS` preserves intersection on the specified column; it does not guarantee equivalence with the original table filter. Measure performance rather than assuming a speedup.

```dax
// Avoid
CALCULATE ( [Orders], FILTER ( 'Date', 'Date'[Year] = 2025 ) )
// Prefer
CALCULATE ( [Orders], KEEPFILTERS ( 'Date'[Year] = 2025 ) )
```

A table variable reused in two places:

```dax
// Peak month versus the average of months with nonblank orders
VAR _monthly =
    SUMMARIZECOLUMNS ( 'Date'[Year], 'Date'[Month], "@Orders", [Orders] )
RETURN
    DIVIDE ( MAXX ( _monthly, [@Orders] ), AVERAGEX ( _monthly, [@Orders] ) )
```

## Context: where wrong numbers come from

- **Context transition.** A measure reference, or `CALCULATE`, inside an iterator or a calculated column turns row context into filter context. It filters by column values, not row identity, so duplicate rows can cause overcounting. Check the iteration grain and the cost of repeated transitions.

    ```dax
    // Calculated column on 'Sales'. When two rows have identical values in every column,
    // the transition filters both rows, so each one returns their combined amount.
    Line Revenue = [Revenue]
    // Prefer the row's own columns for a row value
    Line Revenue = 'Sales'[Net Amount]
    ```

- **Variables do not reevaluate under new filters.** `VAR _sales = [Sales] RETURN CALCULATE ( _sales, ... )` returns the captured value, not `[Sales]` under the new filters. Put the measure expression inside `CALCULATE` when it must reevaluate.
- **Calculated columns** start with row context, not a filter on the current row. Without context transition, `SUM ( 'Sales'[Amount] )` returns the grand total on every row.
- **Totals are evaluated, not summed.** A total evaluates the measure in its own filter context. Ratios, distinct counts and conditional measures need not add up from the displayed rows. Only when the business definition requires a sum of contributions, iterate that grain explicitly: `SUMX ( VALUES ( 'Product'[Category] ), [Measure] )`.
- **Grouping is not selection.** Use `ISINSCOPE` to detect the grouping level in a visual. `HASONEVALUE` tests cardinality and can be true at a total when a slicer selects one member.

    In a matrix with `'Product'[Product]` on rows, show revenue on product rows but leave the grand total blank. With a slicer selecting one product, `ISINSCOPE` is true on its row and false at the grand total; `HASONEVALUE` is true in both places and would incorrectly show revenue at the total.

    ```dax
    Product Row Revenue =
    IF (
        ISINSCOPE ( 'Product'[Product] ),
        [Revenue]
    )
    ```

- **BLANK is not zero.** `=` can treat BLANK as zero or an empty string. Use `ISBLANK` or strict equality (`==`) when those states have different meanings.
- **Filter the dimension, not the fact.** For shared attributes, filter `'Date'[Date]` or `'Product'[Category]`, not a copy on the fact or its foreign key. In a typical single-direction star schema, a fact filter does not reach other facts. Attributes that exist only on the fact are an exception.
- **Sort-by columns can retain filters.** Visuals may group by both a displayed column and its sort-by column. When clearing the displayed grouping, check whether its sort-by filter must also be removed.

    ```dax
    // 'Date'[Month] is sorted by 'Date'[Month Number]: clearing only 'Date'[Month]
    // leaves the month number filter in place, and the result stays at month level
    CALCULATE ( [Revenue], REMOVEFILTERS ( 'Date'[Month], 'Date'[Month Number] ) )
    ```

- **Time intelligence** must match the model's classic or calendar-based approach and its date-table requirements. Verify the anchor date, window boundaries and partial-period treatment; the correct offset depends on the function and the intended endpoints. In a query without date grouping, provide the intended date context explicitly, not an assumed `TODAY()`.
    - **Anchor and scope.** Today, selected period end and last fact date differ. Sibling `CALCULATE`/`CALCULATETABLE` filter arguments evaluate independently: a category filter won't constrain `MAX` inside another filter argument.
    - **Selected dates or full period.** [`DATEADD`](https://learn.microsoft.com/dax/dateadd-function-dax) shifts selected dates; [`PARALLELPERIOD`](https://learn.microsoft.com/dax/parallelperiod-function-dax) returns full periods. Check month-end, leap-day and classic/calendar-based differences.
    - **Rolling averages.** Define daily/monthly grain and whether incomplete or no-data periods count. A fixed divisor must match that definition.

    Classic YTD anchored to the last Bikes sale, with an empty scope left BLANK:

    ```dax
    DEFINE
        VAR _category = TREATAS ( { "Bikes" }, 'Product'[Category] )
        VAR _anchor = CALCULATE ( MAX ( 'Sales'[Order Date] ), _category )
    EVALUATE
    ROW (
        "@Revenue YTD",
        IF (
            NOT ISBLANK ( _anchor ),
            CALCULATE (
                [Revenue (YTD)],
                _category,
                TREATAS ( { _anchor }, 'Date'[Date] )
            )
        )
    )
    ```

    Use the existing YTD measure and a date-only fact column (business timezone). Include requested period filters when computing the anchor.
- **`ALLSELECTED`** depends on the visual's shape and on outer iterators. Use it only for "share of what's visible" and test it in the target visual.

## Performance patterns

Rewrites are hypotheses. Apply one, then measure and compare results per `../optimize-performance.md`. A pattern can help, do nothing or hurt, depending on the data and the model. Table filters are covered in [Standards](#standards).

**Iterate the smallest grain that gives the right answer.** Here, `[Revenue]` must be additive across products so products with the same commission rate can be combined. This is not a general rewrite for distinct counts, ratios or conditional measures. Preserve unknown-member behavior too: `VALUES` can include an extra blank member for unmatched fact keys.

```dax
// Avoid: one context transition per product
SUMX ( 'Product', [Revenue] * 'Product'[Commission Rate] )
// Prefer: one per distinct commission rate, usually a handful
SUMX ( VALUES ( 'Product'[Commission Rate] ), [Revenue] * 'Product'[Commission Rate] )
```

**Keep row-level logic simple inside iterators.** Per-row conditions and measure evaluations can be expensive; use traces to establish the cost. A column condition may move to a filter when the base aggregation is equivalent. Here, `[Revenue]` must be `SUM ( 'Sales'[Net Amount] )`, and `KEEPFILTERS` preserves any existing discount selection.

```dax
// Avoid: IF evaluated on every sales row
SUMX ( 'Sales', IF ( 'Sales'[Discount Rate] >= 0.2, 'Sales'[Net Amount] ) )
// Prefer: the condition becomes a filter on the base measure
CALCULATE ( [Revenue], KEEPFILTERS ( 'Sales'[Discount Rate] >= 0.2 ) )
```

**Apply shared filters once when equivalent.** Here, each LY measure must be exactly its base measure under the same `SAMEPERIODLASTYEAR` filter, and `[Revenue per Order]` must be `DIVIDE ( [Revenue], [Orders] )`. Applying the filter to the combination may help, but does not guarantee a single scan.

```dax
// Avoid: each with its own SAMEPERIODLASTYEAR
DIVIDE ( [Revenue (LY)], [Orders (LY)] )
// Prefer
CALCULATE ( [Revenue per Order], SAMEPERIODLASTYEAR ( 'Date'[Date] ) )
```

**Other signals worth testing:**

- `DISTINCTCOUNT` on a high-cardinality column: test `COUNTROWS ( VALUES ( ... ) )` or `SUMX ( DISTINCT ( ... ), 1 )`. Preserve blank-member and empty-result behavior; these expressions are not unconditional substitutes.
- `SWITCH` over measure branches (for example a measure selector): keep each branch a simple aggregation and read the column the slicer filters directly.
- Bidirectional or many-to-many paths: test `TREATAS` or `CROSSFILTER` inside the measure before changing the model.
- Text searches (`SEARCH`, `CONTAINSSTRING`) and complex logic in RLS filters run for every query: precompute a column upstream.

## DAX Queries

```dax
// Compare year-month results and the grand total over two years
DEFINE
    MEASURE 'Sales'[Margin Candidate] = [Revenue] - SUM ( 'Sales'[Cost Amount] )
    VAR _years = TREATAS ( { 2024, 2025 }, 'Date'[Year] )
    VAR _comparison =
        SUMMARIZECOLUMNS (
            ROLLUPADDISSUBTOTAL (
                ROLLUPGROUP ( 'Date'[Year], 'Date'[Month Number], 'Date'[Month] ),
                "@IsTotal"
            ),
            _years,
            "@Current", [Margin],
            "@Candidate", [Margin Candidate]
        )
EVALUATE
ADDCOLUMNS (
    _comparison,
    "@Difference", [@Candidate] - [@Current],
    "@SameBlankStatus", ISBLANK ( [@Candidate] ) == ISBLANK ( [@Current] ),
    "@ExactMatch", [@Candidate] == [@Current]
)
ORDER BY [@IsTotal] DESC, 'Date'[Year], 'Date'[Month Number]
```

The inner query suppresses rows where both results are BLANK before comparison flags are added. Strict equality distinguishes BLANK from zero. For floating-point results, use a justified absolute or relative tolerance for the numeric comparison, while still requiring the same BLANK status. If expected rows are part of the requirement, check their presence separately.

- One `DEFINE` block at the top. Define a query measure on its host table (`MEASURE 'Sales'[Name] = ...`) and refer to it as `[Name]`.
- `SUMMARIZECOLUMNS` is the default for grouped results with measures: group-by columns, then filters, then name and expression pairs. It drops rows where every non-ignored expression is blank, which is usually what a visual does too.
- **Auxiliary output affects row presence.** Nonblank formats, labels or flags can retain groups with BLANK business results. Wrap auxiliaries in [`IGNORE`](https://learn.microsoft.com/dax/summarizecolumns-function-dax#with-ignore), or add diagnostics afterwards as above. Keep business expressions outside `IGNORE` to retain the non-empty gate. Discover actual dynamic-format expressions; don't guess helper-measure names.
- **Grouping is not a fact-backed join.** `SUMMARIZECOLUMNS` cross-joins columns from different tables and auto-exists columns from one table. Without measure-based non-empty elimination, relationships don't ensure observed fact combinations. Use fact-anchored `SUMMARIZE` for those, checking relationship paths.
- Filter with `TREATAS` or a table variable passed as a `SUMMARIZECOLUMNS` filter argument, not with a boolean expression inside `SUMMARIZECOLUMNS`.
- **Preserve filter tuples.** [`TREATAS`](https://learn.microsoft.com/dax/treatas-function-dax) requires matching source/target column count and order. `TREATAS ( { ( 2024, 12 ), ( 2025, 1 ) }, 'Date'[Year], 'Date'[Month Number] )` selects December 2024 and January 2025; separate year/month lists admit two unintended periods. Absent target values are silently ignored: verify requested members/tuples matched when completeness matters.
- `SUMMARIZE` only for distinct combinations of columns, never to add calculated columns. `SELECTCOLUMNS` to rename or keep duplicate rows; later expressions use the new names.
- Add `ORDER BY` when a query returns several rows. Use `TOPN` or a filter for bounded diagnostics; don't return an entire fact table in a query result or silently limit a requested complete result.
- **Top-N is not a strict row cap.** [`TOPN`](https://learn.microsoft.com/dax/topn-function-dax) includes boundary ties and doesn't guarantee order. Strict caps need unique tie-breakers and a final `ORDER BY`; business rankings need an agreed tie policy. Preserve required rollup totals separately or reserve/prioritize their slots; all-BLANK totals can be absent. Evaluate totals over the intended scope: all filtered data or only top-N members.
- `ROW` for a single row of values, wrapped in `CALCULATETABLE` when it needs filters.
- [`COUNTROWS`](https://learn.microsoft.com/dax/countrows-function-dax) returns BLANK for an empty table. In validation queries that require a numeric violation count, use `COALESCE ( COUNTROWS ( ... ), 0 )`. A blank count is not a query failure; check execution errors separately. Preserve BLANK semantics in business measures.

## DAX Functions

DAX user-defined functions remove repeated logic. Read the model's level first and see the "Reusable logic" section in `modeling-standards.md` before using them. A parameter is declared as `name : [type] [subtype] [mode]`, with an optional `= default`.

- **The parameter mode decides when an argument is evaluated.** `VAL`, the default for scalar and table parameters, evaluates the argument once in the caller's row and filter context, before the call. Like a variable, it does not reevaluate under filters the function applies. `EXPR` passes the argument unevaluated: the function can evaluate it in different filter contexts and potentially multiple times, without inheriting the caller's row context. Use `EXPR` when the function changes context around the argument, for example inside `CALCULATE`. Reference types (`ColumnRef`, `MeasureRef`, `TableRef`, `CalendarRef`, `AnyRef`) are always `EXPR`.
- **State the types.** Type hints such as `Scalar`, `Table`, `MeasureRef` and subtypes such as `Numeric` or `Int64` document accepted arguments and enforce type compatibility, not business constraints. Value parameters support implicit conversion: `Int64` can round fractional values or accept convertible text rather than reject them. Validate integer-only inputs before coercion, and check allowed ranges explicitly.
- **Document and test.** Describe the function and each parameter with `///` comments (`@param`, `@returns`). Test it in a query with `DEFINE FUNCTION` and compare against the logic it replaces before adding it to the model.

```dax
DEFINE
    /// Evaluates a measure over the same period last year
    /// @param {MEASUREREF} metric - Measure to shift
    /// @returns The measure value for the same period last year
    FUNCTION PriorYear =
        ( metric : MEASUREREF ) =>
            CALCULATE ( metric, SAMEPERIODLASTYEAR ( 'Date'[Date] ) )
EVALUATE
SUMMARIZECOLUMNS (
    'Date'[Year],
    "@Revenue", [Revenue],
    "@Revenue LY", PriorYear ( [Revenue] )
)
// With metric : SCALAR VAL, [Revenue] is evaluated before CALCULATE
// and "@Revenue LY" silently equals "@Revenue"
```
