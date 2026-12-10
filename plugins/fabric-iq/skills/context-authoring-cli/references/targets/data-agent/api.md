# Data Agent API reference

Endpoints, fields, write semantics, and errors for Data Agent context. The configuration APIs are in preview. Procedures live in the Data Agent target guide.

## Endpoints

Base: `https://{api_host}/v1/workspaces/{workspace_id}/dataAgents/{data_agent_id}`. Resolve `{api_host}` from the portal link using the target guide's `app`/`www` versus named-environment mapping; pass the verified `--api-host` to both target helpers for non-production rather than assuming generic automatic parsing. Token audience is `https://api.fabric.microsoft.com` on every API host. Every call on every API host carries `x-ms-fabric-skill: context-authoring-cli`.

| Operation | Method and path | Persists |
|---|---|---|
| [Staging settings](https://learn.microsoft.com/en-us/rest/api/fabric/dataagent/staging/get-settings) | `GET {base}/staging/settings` | No |
| [Update staging settings](https://learn.microsoft.com/en-us/rest/api/fabric/dataagent/staging/update-settings) | `PATCH {base}/staging/settings` (`experimental`) | **Yes, always**, even with `?validateOnly=true` |
| Data sources | `GET {base}/staging/datasources`; one: `GET {base}/staging/datasources/{id}` | No |
| Schema elements | `GET {base}/staging/datasources/{id}/elements[?rootId=&continuationToken=]`, level by level, paginated | No |
| Example queries | `GET {base}/staging/datasources/{id}/fewshots` | No |
| [Publish](https://learn.microsoft.com/en-us/rest/api/fabric/dataagent/items/publish-data-agent) | `POST {base}/staging/publish` with `{}` | Yes (promotes staging) |
| Published settings | `GET {base}/settings`; exact `404` `EntityNotFound` / "Stage configuration not found" is the first-publish baseline for an otherwise resolved target | No |
| Runtime MCP | `https://{api_host}/v1/mcp/workspaces/{workspace_id}/dataagents/{data_agent_id}/agent` | No |
| Lakehouse SQL endpoint | `GET /v1/workspaces/{source_workspace_id}/lakehouses/{item_id}` → `properties.sqlEndpointProperties` | No |
| Warehouse or Lakehouse SQL MCP | `https://api.fabric.microsoft.com/v1/mcp/dataPlane/sqlEndpoint` | No |

## Settings fields

- `aiInstructions`: the agent's instructions (string); evidence, never sent by the composer.
- `experimental.blueprints`: current templates, at most 64; each record's `source` is the complete `query_blueprint` as a JSON string: `{"experimental":{"blueprints":[{"source":"{...}"}]}}`. Service fields per record: `id`, `toolName`, `sourceHash`, `parameterRouteHash`, compiler, grammar, AST, validation, timestamps.
- `experimental.templates`: legacy templates; they count as coverage and are preserved unchanged. A `tool_name` must be unique across both collections.
- A `PATCH` with `experimental` replaces the whole `experimental` object.

## Data source and element fields (read only)

- Data source: `id`, `type` (`FabricItem`, `LakehouseTables`), `fabricItemType` (such as `Warehouse`, `Lakehouse`, `SemanticModel`, `KQLDatabase`), `displayName`, `instructions`, `description`. `FabricItem` uses `itemReference` (`itemId`, `workspaceId`); `LakehouseTables` uses `lakehouseReference` with those same identity fields. Keep the source workspace separate from the agent workspace.
- Element: `id` (opaque; use as `rootId` to drill down), `type` (`Schema`, `Table`, `View`, `Column`, `Measure`, and containers), `displayName`, `dataType` (columns), `description`, `isSelected`, `state` (`Available`, `NotAvailable`, `AccessDenied`, `AccessDeniedOap`, `DatasourceNotFound`, `SchemaUnavailable`), `lastSyncDateTime`.

## Errors

| Status | Meaning |
|---|---|
| 400 with package diagnostics | Repair, rerun checks, reapprove |
| 404 `ItemNotFound` | Wrong agent, data source, or element; check identities |
| 404 `EntityNotFound` / "Stage configuration not found" on published `GET {base}/settings` only | Not yet published when staging reads resolve the target; requires separate full-stage first-publish approval, never a probe |
| 409 | Duplicate ID or tool name |
| 412 or changed ETag | Stop, re-read and merge; fresh approval if an approved item changed. Send `If-Match` when the immediate fresh read provides an ETag; do not assume server-enforced protection otherwise |
| 429 | Wait `Retry-After`, then retry |
| `InvalidRequest` | Invalid update request |

After a timeout, 5xx, or dropped connection on a write, read state before any retry.
