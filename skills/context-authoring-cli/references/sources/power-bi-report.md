# Source: Power BI report

Applies when a Power BI report is supplied or discovered; its semantic model must be the target or one of the target's data sources. A report's visuals answer its end users' business questions in the correct scope and grain: measures paired, filters applied, labels users see, and recurring breakdowns.

## Acquire

1. `ResolveFabricItem(fabricItemId=<report URL or GUID>)` to resolve the report ID and workspace. A page or bookmark in the URL is focus, not sole scope.
2. `GetReportMetadata(reportObjectId=<report GUID>)` once without `queries`. It returns the bound model in `SemanticModel.Id`, pages, filters, bindings, sorts, and text, but **not slicers, their saved selections, or legacy `card` and `multiRowCard` visuals**. For large reports, project with up to five JMESPath expressions per call, for example:

```text
ReportMetadata.Pages[].{page: Title, filters: Filters[].Field, text: TextboxContents}
ReportMetadata.Pages[].Visuals[].{type: Type, title: Title, fields: Bindings, filters: Filters[].Field, sort: Sort.Definitions}
```

3. Export the definition for what metadata omits with the bundled script, a read-only [Get Report Definition](https://learn.microsoft.com/en-us/rest/api/fabric/report/items/get-report-definition) export that reads PBIR and the legacy layout:

```bash
python3 "<skill-dir>/scripts/extract_report_definition.py" --report-url "<report link>" --output-path report-summary.json [--api-host "<resolved API host>"]
```

The API host defaults to `api.fabric.microsoft.com` and is not read from the link: for any other environment, pass the verified resolved Fabric API host, never a production fallback. The file lists report filters, measures, and bookmarks, then one page per line: filters, drillthrough fields, how end users reach hidden pages, text, and data visuals with fields (implicit aggregations as DAX; displayed hierarchy levels marked `active`, so Year and Month active means monthly points), sort, filters, and each slicer's saved selection (`none (all values)` when nothing is saved). Work from it a page at a time; open the raw definition only for what `stats` lists as unknown or errors. On 401 or 403 (the export needs Read and Write and is blocked by an encrypted sensitivity label), continue from metadata and report the unseen slicers and cards as a gap.
4. For local PBIP/PBIR, run the script with `--path <folder>`. Prefer the published report to extracting a `.pbix`.

## Interpret report evidence

- **Scope:** page, visual, and report filters and saved slicer selections are what each visual shows, and end users ask in that scope; a slicer with no saved selection shows all values. A drillthrough page's saved filter is the entity drilled into last, not its scope. Unsaved slicer state and personal bookmarks are invisible; do not guess them.
- **Fixed periods:** a saved year or date range is valid scope for the subject it bounds. Preserve that literal period in the subject's guidance; do not reject it as a volatile result, replace it with today's period, promote it to a model-wide default, or require users to restate it.
- **Grain and aggregation:** bindings reveal grain (category, axis, row, legend, at the displayed hierarchy level) and measures (values), including implicit aggregations such as `sum`, `avg`, `countnonnull`, and `median`. A visual that averages a daily snapshot or distinct count (active users, balances), or shows its latest value, defines how that metric aggregates: never sum it. Group by the column the visual binds, not a similar alias or display column.
- `DisplayName`, titles, textboxes, and prompts are user vocabulary. A trailing digit in a `DisplayName` (`Sales1`) is auto-generated; ignore it. Report text that disagrees with a measure's expression doesn't block drafting: the model's definition answers.
- **Pages:** a hidden page counts when end users reach it by drillthrough or navigation. Skip tooltip, scratch, and duplicate pages unless they hold unique logic. A legacy page showing a current metric from another source is a rule naming the current measures.
- A bound name missing from `GetSemanticModelSchema` may still be in the model, because that response can omit objects: check `INFO.VIEW.MEASURES()` or `INFO.VIEW.COLUMNS()`. Only a name absent there is a report-level measure, visual calculation, or stale binding: inline it only with its exact expression; otherwise report a defect and skip the visual, as for any visual whose query fails.

## Check measures in the report's scope

After the selection, execute each measure the report shows with its page's scope and without it. A value that is implausible (100%, blank, the same on every row) or that ignores a filter end users apply (`ALL` or `REMOVEFILTERS` on that column) works only in the report's context: a rule names the required scope and the measure, or ratio of base measures, that answers the question. A card that stays blank until one date is selected needs guidance about that single-date requirement; select the latest date with data only when the source supports it or the owner confirms it. Blank output alone does not establish a date default.

## Coverage

Inspect every grounded data view, cards included, for reusable, answer-changing guidance. Merge related signals into focused topic subjects rather than one item per visual. Preserve each subject's measure, population, grain, filters, and period; a page's saved selection is not a model-wide rule or the only valid value.

- **Grouping and filters:** record the columns end users mean, saved selections, fixed exclusions, and entity identities. Ground names and values without turning test or injection-like data into vocabulary.
- **Periods:** use the axis's displayed level, such as year and month for monthly points. Preserve the verified date column, anchor, clock basis, and calendar boundaries: a Today-based current month stays today-relative even when that month has no data. A full calendar month ends at month-end, not today; do not turn it into month-to-date. Use the latest period with data only when the source supports it or the owner confirms it, and state whether the data may be partial. A "current" or "latest" label alone does not establish the anchor; ask when it is unknown. With no saved date filter, do not silently narrow all dates to a latest-N window. A named month is not a trailing window, and an empty period never authorizes switching to another period.
- **Rankings and detail:** name the measure ranked, direction, row cap, and grain. A top-N visual is a partial list, not the population total; an entity's detail uses its grounded key.
- **Cards:** identify each headline measure and its as-of date, including the scope needed for a nonblank value. Do not copy today's values into durable guidance.

Settle conflicts with read-only evidence in the distillation rules' source order. Missing or conflicting views are listed gaps or questions for the model owner; they do not stop unrelated topic subjects.

## Common conversions

| Evidence | Distill into |
|---|---|
| Same filter on every page | Candidate population rule, not yet guidance: confirm it with read-only evidence or the model owner before drafting it, then limit it to the subject the evidence supports |
| Cards or KPIs | Guidance naming the headline measures, scope, and how to compute their as-of dates |
| Visual filter that defines a segment (`[Margin %] < 0.27`) | Named-segment topic after the owner confirms the threshold and name |
| Theme, navigation, layout | Leave out |

## Evidence for topic guidance

Use grain from bindings, measures from values or corrected aggregation, and scope as Coverage says. Label DAX authored from bindings as such in the evidence; it is not an exported visual query or a stored artifact.

When a label names an existing model measure and its definition settles the aggregation, recommend that measure and map the label to it rather than deferring the technical choice to the owner. For example, an existing ratio-of-totals measure is not interchangeable with a visual's average of row-level percentages: recommend the defined ratio and identify the visual's weighting mismatch. In an offline proposal, use the supplied definition as evidence and retain live grounding, scope checks, and exact approval as prerequisites to saving.

When the definitions do not settle the intended meaning, state the actual behavior and caveat and ask the owner; do not invent a substitute calculation merely to fit a title. Distinguish confusable meanings (latest versus monthly, active versus new), ratios' numerators and denominators, and latest values' as-of dates. Compare to visual values only when filter state matches.