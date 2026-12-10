# Source: paginated report

Applies when a paginated report is supplied or discovered. A DAX dataset bound to a model provides query evidence; its parameters are picker selections that establish the normal-run scope, not automatically business defaults.

## Acquire safely

1. `ResolveFabricItem` and `GetReportMetadata` do not cover paginated reports. Parse workspace and report from `/groups/{ws}/rdlreports/{id}` and confirm `type: PaginatedReport` with a GET of the Fabric item. A `/groups/me/` link needs catalog search or the owner's workspace.
2. Get the definition from a local `.rdl` or the paginated report's [`getDefinition`](https://learn.microsoft.com/en-us/rest/api/fabric/paginatedreport/items/get-paginated-report-definition) (POST, no body), a read-only export that changes nothing. HTTP 200 returns `definition.parts` directly; HTTP 202 is an [LRO](https://learn.microsoft.com/en-us/rest/api/fabric/articles/long-running-operation): poll `Location` until `Succeeded`, then GET `/result`. Save the response. On 401 or 403 (the export requires Read and Write permission on the report), report the gap and ask the owner for the `.rdl` file.
3. Run `python3 "<skill-dir>/scripts/extract_rdl.py" <saved response or .rdl> --output-path rdl.json`; it prints counts and writes the details. It reads every RDL version safely, never running expressions or code, and writes data sources, datasets (query, query parameters, fields, filters, DAX macros, row caps), report parameters (`multiValue`, defaults, valid values), and data regions (rows, groups, filters, visibility, no-rows text). Work from that file; check the `.rdl` where `warnings` point.
4. If the helper itself fails, parse with DTD prohibited and no resolver, never evaluate expressions or embedded code, and read the same items.

## Bind each dataset

| Provider | Meaning |
|---|---|
| `PBIDATASET` | Semantic model; `Initial Catalog=sobe_wowvirtualserver-<modelId>` names the model GUID and `Data Source=pbiazure://<host>/` its environment; confirm it |
| SQL/OLEDB/ORACLE | Relational source: business cues, not a DAX query shape |
| `OLEDB-MD`/Analysis Services | MDX or DAX against another model; bind separately |
| `ENTERDATA` | Embedded data; no model evidence |
| Shared source or dataset | Gap until resolved |

Bind each dataset through its `DataSourceName`; one report can mix sources.

## RDL evidence

| Evidence | Signal |
|---|---|
| `RdlCustomDaxParameter(@P, Type)` or `RSCustomDaxFilter(@P, EqualToCondition, [T].[C], Type)` | The filtered column, type from the macro and `DataType`, and whether the report selects multiple values; retain its normal-run scope |
| `ValidValues` dataset | Grounded keys and labels. A query offering part of the column, such as `TOPN` over dates sorted descending, sets the normal-run scope; a generated cap above the list's size only limits the picker |
| `DefaultValue` | Sets the normal-run scope, whether a literal (`West`) or a query or expression (latest date) |
| Generated body cap (`__DS0BodyLimited = TOPN(500, ...)`) | A UI row limit, not a business top-N rule; record that the displayed list may be partial |
| Dataset, tablix, or group filters | Fixed or selectable report scope; a rule if it silently changes totals |
| Group expressions and aggregate scope | Grain and totals; a rule when report totals differ from visible groups |
| Calculated fields and textbox expressions | A definition; translate into read-only DAX evidence only when the exact expression is known |
| `DEFINE MEASURE` in a dataset | A report-local calculation definition; preserve it in evidence rather than assume it is a stored model measure |
| Visibility, no-rows text, hide duplicates | A blank, zero, or suppression caveat; visibility is not security and never justifies bypassing row-level security |
| Labels, prompts, key-label fields | Vocabulary; the parameter takes the key while users say the label |

Check the fact table for slicing columns the dataset leaves unfiltered, such as scenario or channel: summing across them, or summing a snapshot or distinct-count metric across dates, double counts. Keep the report's logic so answers match the report, and state the caveat; when the column mixes values that never add, such as actual and forecast, ask the owner before adding a filter.

## The report's normal run

End users ask business questions ("who grew most", "latest"), name entities partially, and never list picker values; the report's normal run shows the correct answer, so it sets the defaults. A default written in the report sets it, literal or query/expression; a parameter with no default, or one that cannot be resolved, needs the owner's intended selection: ask rather than assume every offered value. After the selection, execute the main dataset once that way and record the row count, what each blank-labeled row holds (group its fact rows by the relationship key: a key such as `All` or `Total` is a stored total row, even though the report adds no rollup), and the date each measure reads; when one reads an earlier date than the last selected, compare row counts per date, because the last date may be incomplete.

## Topic guidance from the normal run

Ground scope and behavior in `CommandText`, its fixed-filter `DEFINE` variables, `ORDER BY`, and the parameter/default datasets. Resolve macros to real normal-run selections for read-only evidence; never execute RDL expressions or code. Preserve the meaning of blank and total rows rather than silently discarding them.

1. **Scope:** state the normal population, fixed filters, and how a different selection changes it. Every available value selected may mean no filter; a latest-N date list is a relative window, not a permanent list of literal dates.
2. **Names and rows:** distinguish stored entities from those that have rows under this scope, and name the relevant key and label. Explain blank-labeled members and stored total rows with evidence.
3. **Dates and totals:** distinguish first and last selected dates from the date each measure reads. When a latest measure skips an incomplete last date, use its actual date for whole-population guidance. If stored total rows exist, overall and unfiltered breakdown questions use those rows rather than summing totals with their components.

Write reusable rules in business terms, not one topic per dataset or a copy of the report query.
