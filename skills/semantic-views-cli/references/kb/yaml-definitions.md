# YAML definitions

Use these rules to read, edit and check YAML `0.2.0.dev0` before publishing.

## YAML structure and how files combine

| Area | Rules |
|---|---|
| Files | Put the view folder directly under `Context/Semantic Views`, using that exact spelling. All `.yaml` files below it, including shortcut targets, combine into one view. Other extensions, including `.yml`, are ignored without warnings. |
| Names | The folder determines the view and model name. Every file needs `version` and `name`, but YAML `name` does not identify the view. Keep it consistent by convention. Folder names are case-sensitive; model names are not. |
| Limits | Maximum 20 YAML files, 16 MB combined YAML and 30 MB generated TMDL per view, including subfolders/shortcuts. |
| File structure | Use supported `version: 0.2.0.dev0`. Definitions can span files. Empty values, nulls and empty or comment-only files are invalid. |
| Description | Define top-level model `description` once, or repeat identical text wherever present. Conflicts fail publication. Dataset/metric descriptions are separate. |
| Datasets | Each entry requires a unique `name` and schema-qualified `source`, such as `dbo.orders`. Aliases become model table names. Columns and types come from the table; SQL queries are unsupported as sources. |
| Relationships | Each needs a unique `name` plus `from`, `to`, `from_columns` and `to_columns`. Use dataset aliases: `from` is the many side, `to` the one side. Each side has exactly one column; `to` values must be unique. Relationships are active. Avoid circular or ambiguous paths. Relationship descriptions are unsupported. |
| Metrics | Require `name` and `expression.dialects`, with at least one entry containing `dialect` and a nonempty `expression`. Published measures need `dialect: DAX`; quote expression strings. Names cannot match table names or differ from another metric only by case. |
| References | DAX uses dataset aliases, such as `'orders'[Amount]`, not physical source names. Reference metrics as `[Metric Name]`; dependencies must resolve without cycles. |

Include only definitions needed for the task. A view can have datasets without metrics. Explicitly declare datasets when using relationships or non-`dbo` sources: inferred tables use `dbo`, and relationships are not inferred. Published measures appear in a `Metrics` table.

Publishing may **skip unsupported definitions with warnings**: field/column declarations, primary/unique keys, metric datatype, AI context, custom extensions and non-DAX dialects. A YAML datatype does not convert the generated measure. Check what was skipped and which definitions depend on it. Successful publishing with warnings may not produce the intended behavior.

## Unsupported or unverified features

Explain what Fabric supports and any limitations that affect the request. Offer a supported alternative where appropriate and obtain approval before substituting it. Do not invent fields, promise unsupported behavior or remove existing fields without approval. Supported descriptions can provide business context; they do not enforce agent behavior.

## Example

Replace the example names and formula with actual tables, columns and the calculation confirmed by the user. Do not create sample data unless requested. Every `.yaml` file needs its own `version` and `name`.

```yaml
version: 0.2.0.dev0
name: order_metrics
datasets:
  - name: orders
    source: dbo.orders
  - name: customers
    source: dbo.customers
relationships:
  - name: orders_to_customers
    from: orders
    to: customers
    from_columns:
      - CustomerId
    to_columns:
      - CustomerId
metrics:
  - name: Order Amount
    expression:
      dialects:
        - dialect: DAX
          expression: "SUM('orders'[Amount])"
```

Relationships and DAX use dataset aliases, not physical source names. Do not add column declarations, key enforcement or SQL queries to YAML. To validate this example, calculate the sum and customer-grouped totals separately from source data, then compare model results. Parsing YAML locally does not prove Fabric can publish it or that its DAX is correct.

## Create or edit files

- **API:** follow safe file creation and replacement in **Source and access** (`source-and-access.md`). Saving does not publish.
- **Create in UI:** in the **Lakehouse** view, not its SQL analytics endpoint, select **New semantic view**. Enter the confirmed name and inspect the starter file. Existing folders are not overwritten. Obtain approval to replace or rename the placeholder, and do not leave duplicate definitions.
- **Edit in UI:** open the Context `.yaml`, apply approved changes and select **Save**. Uploading files saves them automatically. Keep the existing file layout; one or several files are supported, but splitting is not required. New views default to one file unless separation is requested or justified and approved. Subfolders are not separate views.

Use UI only when acceptable, never silently instead of an API-only request. Read saved files back and apply the validation checks, including duplicate-key rejection and checking all dependent definitions.

## Use the generated model

Reports/agents connect to the generated semantic model. Lakehouse Read grants model Read/Build, but querying also needs underlying OneLake table access or ReadAll when OneLake security is not enabled.

The generated model is not a direct authoring target: no web/REST/remote edits, XMLA access (including read-only), model-authoring MCP, model-definition APIs or ontology creation. A separate composite model can extend consumption without editing the generated model.

## References

General API documentation does not by itself establish Semantic View compatibility; verify the requested operation in the target environment.

- [Semantic views overview and preview limitations](https://learn.microsoft.com/en-us/fabric/fundamentals/semantic-views-overview)
- [Publish semantic views](https://learn.microsoft.com/en-us/fabric/fundamentals/semantic-views-publish)
- [Semantic view YAML reference](https://learn.microsoft.com/en-us/fabric/fundamentals/semantic-views-yaml-reference)
- [Get Lakehouse](https://learn.microsoft.com/en-us/rest/api/fabric/lakehouse/items/get-lakehouse)
- [List workspaces](https://learn.microsoft.com/en-us/rest/api/fabric/core/workspaces/list-workspaces)
- [List workspace items](https://learn.microsoft.com/en-us/rest/api/fabric/core/items/list-items)
- [OneLake API access](https://learn.microsoft.com/en-us/fabric/onelake/onelake-access-api)
- [OneLake API parity and managed-folder boundaries](https://learn.microsoft.com/en-us/fabric/onelake/onelake-api-parity)
- [ADLS List Paths](https://learn.microsoft.com/en-us/rest/api/storageservices/datalakestoragegen2/path/list)
- [ADLS Path Create and conditional rename](https://learn.microsoft.com/en-us/rest/api/storageservices/datalakestoragegen2/path/create)
- [ADLS Path Update: append and flush](https://learn.microsoft.com/en-us/rest/api/storageservices/datalakestoragegen2/path/update)
- [ADLS Path Delete](https://learn.microsoft.com/en-us/rest/api/storageservices/datalakestoragegen2/path/delete)
- [Fabric Delete Item](https://learn.microsoft.com/en-us/rest/api/fabric/core/items/delete-item)
- [Power BI Execute Queries in group](https://learn.microsoft.com/en-us/rest/api/power-bi/datasets/execute-queries-in-group)
- [Fabric LRO protocol, not a Semantic View publish contract](https://learn.microsoft.com/en-us/rest/api/fabric/articles/long-running-operation)
