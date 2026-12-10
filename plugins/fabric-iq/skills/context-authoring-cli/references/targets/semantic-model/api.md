# Semantic-model API reference

Endpoints, wire shapes, write semantics, and errors for semantic-model topics. Procedures live in the semantic-model target guide. Model template authoring and maintenance are unsupported; the fixed non-writing permission probe below is the only permitted `/templates` call.

## Endpoints

| Surface | Endpoint |
|---|---|
| Context REST, `{workspaceId}` = model-owning workspace GUID, `{artifactId}` = model GUID | `https://api.fabric.microsoft.com/v1/fabricaihub/__private/context/workspaces/{workspaceId}/items/{artifactId}` |
| FabricIQ MCP: schema, DAX, value search, report metadata | `https://fabriciq.svc.cloud.microsoft/v1/mcp/fabriciq`, with `X-VARIANTS: Fabric.Routing.FabricIQ.V1` only |
| Hosted Power BI modeling MCP, for `ExportVerifiedAnswers` only | `https://api.fabric.microsoft.com/v1/mcp/powerbi/authoring` |
| Power BI [Execute Queries](https://learn.microsoft.com/en-us/rest/api/power-bi/datasets/execute-queries), used by the common issues script | `https://api.powerbi.com/v1.0/myorg/datasets/{modelId}/executeQueries` |
| Fabric item, to confirm a paginated report's type | `GET https://api.fabric.microsoft.com/v1/workspaces/{ws}/items/{id}` |
| [Paginated report definition](https://learn.microsoft.com/en-us/rest/api/fabric/paginatedreport/items/get-paginated-report-definition), read-only export | `POST https://api.fabric.microsoft.com/v1/workspaces/{ws}/paginatedReports/{id}/getDefinition`, no body |

Token audience is `https://api.fabric.microsoft.com` for Fabric endpoints and `https://analysis.windows.net/powerbi/api` for Power BI `api.powerbi.com` endpoints such as `executeQueries`; a Fabric token on a Power BI endpoint returns 401. Every Fabric request carries `x-ms-fabric-skill: context-authoring-cli`. Keep tokens out of logs, files, and evidence. Topics reject service principals (schema read 401); use `az login` as a user. MCP registrations follow the shared Fabric setup. The `__private` context route is **undocumented, unsupported and can change without notice**; use no other private endpoint.

Resolve the model's owning workspace and model GUID before any context request; a report's workspace is not necessarily its bound model's workspace. Use this workspace-qualified base on the resolved environment for the fixed permission probe, topic operations, pagination, and authored/served verification. If the route is unavailable or access is denied, stop and report the API error. The API host does not change the Fabric token audience.

Send every request with `az rest`, passing the endpoint's audience above explicitly as `--resource` (it cannot infer it for these context URLs) and the attribution header with `--headers`. Add `--verbose` to any call whose status or ETag a check needs: stderr then carries `INFO: Response status: <code>` and `INFO:     'ETag': '<value>'`. Quote URLs with `&` or `?`. Retain statuses, bodies, and ETags for every check.

In shell query URLs, delimit interpolated variables: `"${base}/${id}?scope=system"` or `"${base}?detail=full"`.

## Paths and wire shapes

| Operation | Method and path | Success |
|---|---|---|
| Topic inventory or read | `GET /topics`, `?detail=full`, `?ids=...`, `/{id}` | `value`, `usage`, full resources |
| Topic create | `POST /topics` raw `{id,title,summary,keywords,body}` | HTTP 201, `Location`, non-empty `ETag`, canonical fields, valid `sizeBytes` |
| Topic update or re-save | `PATCH /topics/{id}` merge payload with `If-Match` | HTTP 200, canonical fields, `ETag`, valid `sizeBytes` |
| Topic delete | `DELETE /topics/{id}` with `If-Match`, no body | HTTP 200, deleted `id` |
| Fixed non-writing Write probe | `POST /templates?validateOnly=true` with only the fixed probe below | HTTP 200, `ok: true`, no error diagnostics |

Never send a `scope` mutation parameter, an MCP envelope, a wrapper `template`, `artifactId`, `force`, `delete`, or a body `ifMatch`. The fixed probe proves no candidate's validity, object existence, or later ETag success. Topics have no validation-only mode: `POST /topics` writes immediately.

Collections return `value`, `usage`, `continuationToken`, and `continuationUri`; consume every same-origin page before deciding absence or capacity. Invalid files count as stored content.

## Write probe

For topic create or update, including distillation, start this check once the target model and environment are resolved, without an upfront save-intent question. If binding requires source metadata or a definition export, resolve that identity first. Explicit draft-only/no-save, inspection/comparison, and export-only requests skip it.

Use supported background/parallel tool execution to overlap the probe with work authorized by the current stage, including expensive acquisition, analysis, grounding, and drafting. Track the check for that resolved model/environment and reuse a pending or successful result rather than launching a duplicate. Handle the result as soon as available. If concurrent tools are unavailable, disclose that limitation and run the check at the first available tool step; never claim a background job or notification mechanism that does not exist.

A unique constant-DAX raw `query_blueprint` posted to `/templates?validateOnly=true`. It never persists or executes DAX and validates no future candidate. Use one random lowercase hex suffix in both names:

```json
{"kind":"query_blueprint","schema_version":2,"id":"write-permission-probe-<8-lowercase-hex>","tool_name":"write_permission_probe_<8_lowercase_hex>","description":"No-write semantic-model permission preflight.","data_sources":[{"id":"model","kind":"semantic_model","dialect":"dax"}],"parameters":[],"queries":[{"id":"probe","role":"tool_output","data_source":"model","body":"EVALUATE ROW(\"write_permission\", 1)"}],"output":{"tool_result_query":"probe"}}
```

Require HTTP 200, `ok: true`, and no error diagnostics; inspect warnings. On success, report that the check passed for this target at this time, not that saving is approved or guaranteed.

On failure or an inconclusive result, report the actual status, diagnostics, or unavailable result without diagnosing missing Write from an ambiguous error. Preserve completed evidence/drafts unsaved and pause further acquisition, analysis, grounding, and drafting for that model. Already-running authorized reads may finish, but start no more affected work until the user explicitly chooses whether to continue as a draft without saving. Do not silently switch modes. If the user already explicitly chose draft-only work, do not ask again; that choice never overrides a source access denial.

Pending, failed, or inconclusive checks cannot support **Ready to save**, save approval, or a mutation. If draft-only work later becomes save-intended, start the probe while authorized work continues; require success, the remaining authoring gates, exact approval, and the normal drift recheck before saving. Unchanged re-save runs it before its review. Read-only exports and queries do not implicitly select draft-only mode.

On failure, never try another environment, a mutating topic probe, direct storage, context-authoring MCP, or a production fallback.

## ETags

Retain the quoted HTTP `ETag` header and the body `eTag`. Send the HTTP tag verbatim as `If-Match`; if only the body token remains, wrap it once in double quotes (body `abc123` becomes `If-Match: "abc123"`). Never use `*`, double-quote twice, omit the precondition, or silently refresh after review. Backslashes only escape JSON strings.

## Errors

| Status | Meaning |
|---|---|
| 400 `InvalidRequest`, `LimitExceeded` | Repair or curate |
| 403 `InsufficientPrivileges` | Access denied or the model can't be resolved, not necessarily missing Write alone |
| 404 `ContextDocumentNotFound` | The document is missing; distinguish from a route failure |
| 409 `ContextDocumentAlreadyExists`, `Conflict` | Create collision: stop |
| 412 `PreconditionFailed` | Re-read, reconcile, reapprove |
| 429, `RequestBlocked` | Temporary: wait the time named, or 30 seconds, then retry up to three times |

After a timeout, 5xx, or dropped connection on a create, update, or delete, read state before any retry: the write may have succeeded.

## Authored and served context

Default reads are authored (`scope=user`); `?scope=system` reads served `SystemContext`. Never use served ETags for authoring. `replicated: true` means the service reports projection, which still needs a served read; `false` means the authored write succeeded and projection did not complete; absent means no projection claim. Neither authored nor served post-save verification proves runtime selection.
