# Source: Verified Answers

Applies to a semantic model, as target or as a Data Agent's semantic-model data source, when its schema lists Verified Answers (VAs) or their presence is unknown. VAs are curated questions with DAX on a semantic model. Acquiring them is a read-only export: it never edits VAs, executes DAX, or changes the model. On a model target they ground topics and conflict checks; on a Data Agent they may ground a user-selected template requirement through its playbook, never an automatic conversion batch.

## Decide whether to export

In topic distillation, export when the schema lists VAs or their presence is unknown. For a per-item topic or a selected Data Agent requirement, read relevant VAs when needed to ground claims or check for conflicting guidance. An authoritative, complete empty inventory skips the export. Honor explicit no-export choices. Export-only work resolves identity and exports, with no Write probe, execution, validation, or save review.

## Hosted export

Discover the registered hosted Power BI modeling MCP (endpoint in the semantic-model API reference; often registered as `powerbi-modeling-mcp`) and inspect its live `model_operations` schema; require `ExportVerifiedAnswers`. Never use a local stdio modeling server, guessed hosts, environment fallback, public-route header spoofing, internal routes, or any modeling operation other than `ExportVerifiedAnswers`.

MCP `tools/call` params shape:

```json
{"name":"model_operations","arguments":{"request":{"operation":"ExportVerifiedAnswers","exportVerifiedAnswersOptions":{"workspaceId":"<resolved-model-workspace-guid>","modelObjectId":"<resolved-semantic-model-guid>"}}}}
```

When invoking the tool directly through a host, pass only the inner `arguments` object. Use the model's workspace and GUID, not a report's. No active modeling connection is needed. Do not store tokens.

## Response contract

Parse JSON from the MCP content. Require `contractVersion: 1`, matching workspace and model IDs, complete JSON, unique nonempty VA IDs, recognized statuses, and summary counts consistent with entries.

`translated` entries require nonempty DAX. `notRendered` and `translationFailed` are reported with their actual errors. Unknown versions, truncation, malformed entries, inconsistent counts, or a target mismatch prevent using the affected entries as grounded evidence until reconciled. An empty response means no entries returned, not proof that none exist. Partial failure does not block the successful entries.

## In a topic-distillation proposal

Show relevant questions with their stable VA IDs and the topic subjects they support. Do not propose one template or topic per answer: the topic playbook determines subject scope. A stale Custom Instructions name, a question for the model owner, or the number of answers never stops the selection. Inventory alone is not save approval.

## What to report

Always state the Verified Answers outcome: inspected, verified absent, or not exported and why. Never claim a model has none from a schema response alone. Name the entries used as evidence, conflicting guidance, and any entries unavailable for inspection; no conversion is required for a topic review.
