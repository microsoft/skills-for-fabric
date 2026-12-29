# List and publish APIs

## Contents

- [1. List and publish requests](#1-list-and-publish-requests)
- [2. Check what completed before retrying](#2-check-what-completed-before-retrying)


Use this reference for list and publish requests. Follow the entry page (`../../SKILL.md`) for authentication and mandatory telemetry.

The public [Semantic Views REST API reference](https://learn.microsoft.com/en-us/rest/api/fabric/lakehouse/semantic-views) documents [List (beta)](https://learn.microsoft.com/en-us/rest/api/fabric/lakehouse/semantic-views/list%28beta%29) and [Publish (beta)](https://learn.microsoft.com/en-us/rest/api/fabric/lakehouse/semantic-views/publish%28beta%29). During preview, these beta APIs are provided for evaluation and development only, may change based on feedback, and are not recommended for production use. Both require `beta=true`.

Check that the operation is available in the target environment. An API definition does not prove deployment or support there. Keep private documents, links, resource IDs and run logs outside the skill package.

## 1. List and publish requests

### Authentication and eligibility

In this preview, the [published overview](https://learn.microsoft.com/en-us/fabric/fundamentals/semantic-views-overview) says publishing through the Fabric public API with a third-party token is unsupported. It does not define "third-party token" or list the affected clients. The REST API reference lists user, service-principal and managed-identity support; that does not guarantee the service accepts a particular client.

Do not refuse an approved publish because client support is unconfirmed. Send the request once with the current authorized identity and let the service decide. If it rejects the client or identity, stop: report the service error, offer the documented UI, and do not retry or switch identities to bypass the rejection. Do not describe the beta API as generally supported because one call succeeded.

| Check | Requirement |
|---|---|
| Host and audience | HTTPS `api.fabric.microsoft.com`, base `/v1`, audience `https://api.fabric.microsoft.com`. Do not use Storage or Power BI tokens. |
| List | Lakehouse **Read**; delegated `Lakehouse.Read.All`, `Lakehouse.ReadWrite.All`, `Item.Read.All` or `Item.ReadWrite.All`. |
| Publish | Lakehouse **Read and Write**, workspace **Contributor or higher**; delegated `Lakehouse.ReadWrite.All` or `Item.ReadWrite.All`. |
| Target | A Lakehouse. Check workspace restrictions in **Source and access** (`source-and-access.md`). |
| Availability | The API definition declares no feature-specific tenant switch. Support is not established for every capacity, region or environment. Do not create capacity or change settings to proceed. |

Do not add delegated scopes to app-only tokens. Check resource permissions separately. Keep service errors and request IDs.

### List

```http
GET https://api.fabric.microsoft.com/v1/workspaces/{workspaceId}/lakehouses/{lakehouseId}/semanticViews?beta=true
Authorization: Bearer {Fabric token}
Accept: application/json
```

Send no body. Omit optional `maxResults` unless a smaller page is needed; it accepts 1-100 and defaults to 100. A 200 response contains a `value` array; during preview the service may return a `data` array instead. Read `value` when present, otherwise `data`; each object requires `name`. If neither array is present, retain the response and report the mismatch rather than treating it as an empty list.

Read every page. Check HTTPS and the service origin before following `continuationUri`. Alternatively, URI-escape `continuationToken` on the same list route. Include `beta=true` exactly once on every page.

Pass URLs containing `&` to the HTTP client without shell reinterpretation; follow **Source and access** (`source-and-access.md`), section **Build listing and file URLs correctly**. A shell error such as `'maxResults' is not recognized` is not an API rejection, even if the command also printed an API response. Correct the read request and verify pagination before claiming a complete list.

Report no views only after all authorized list requests succeed. List does **not** return publication status, model IDs or a version.

### Publish / republish

```http
POST https://api.fabric.microsoft.com/v1/workspaces/{workspaceId}/lakehouses/{lakehouseId}/semanticViews/{escapedViewName}/publish?beta=true
Authorization: Bearer {Fabric token}
Accept: application/json
Content-Length: 0
```

**Send no request body**, not even `{}`, but always send `Content-Length: 0`. Some HTTP clients omit that header on a POST without a body, and the service then rejects the request with 411. Use only the path parameters and required `beta=true`, included once in the URL. Do not send YAML, a model definition or an invented compile flag. Use `/lakehouses/`, not `/items/{id}/semanticViews/...`.

Use the same POST to republish. It reads saved definitions and updates the same model rather than creating duplicates. No idempotency key is required. Publishes can still overlap; do not retry a timeout without checking what completed.

**200:** publishing completed synchronously, as specified for v1. Check the response, then inspect and query the returned model.

```json
{
  "semanticModel": {
    "referenceType": "ById",
    "itemId": "00000000-0000-0000-0000-000000000002",
    "workspaceId": "00000000-0000-0000-0000-000000000001"
  },
  "warnings": []
}
```

Require a `warnings` array, even when empty. Each warning needs `code` and `message`; `sourcePath`, `line` and `column` are optional. Review all warnings, including unknown codes: definitions may have been skipped. HTTP 200 does not prove calculations are correct.

`semanticModel` is an `ItemReference`. The documented types are `ById` (`itemId` and `workspaceId`) and `ByVariable` (`variableReference`, formatted `$(/**/VarLibrary/VarName)`, with no model ID). More reference types may be added.

**Model ID (`ById`, or no `referenceType`):** the schema uses `semanticModel.itemId`. Also accept `semanticModel.id` for response compatibility. Either must be a valid, nonempty GUID; if both exist, they must match. Keep the raw response and use that ID for item, query and republish checks. A missing `itemId` is not a reason to submit again when `id` is valid.

**`ByVariable` or another reference type:** a 200 still means publication succeeded; do not report failure or submit again. Report **published; generated model not yet verified**, with the raw reference. Model checks (item, republish identity and query) are blocked until you identify the model. For `ByVariable`, a nonempty `variableReference` is required. Resolve that variable or use **Find the model and check publishing** (`state.md`); never pick a model by name alone.

**202:** the contract supports this response, but says v1 does not emit it. It has no body and returns `Location`, `x-ms-operation-id` and `Retry-After`. Follow the polling steps below. Do not parse an empty body as JSON or treat other 2xx codes, such as 201/204, as success.

### Build the request and check the response

Send the publish request with any Fabric REST client the host supports, following the shared execution guidance linked from the entry page (`../../SKILL.md`). The client must return the HTTP status, response headers and body, which the checks below need, and must not retry a POST automatically.

Before sending one POST:

1. Require nonempty workspace and lakehouse GUIDs. For republish, also validate the recorded model GUID.
2. Require one direct-child view name. Reject blank names, `.` and `..`, or names containing `/` or `\`. URI-escape the name once as a single segment.
3. Check permissions, workspace restrictions, saved files and approval. Send **no body**, one `beta=true` and the mandatory telemetry header. Send the request once; do not resend it automatically.

Check the response:

| Response | Expected result |
|---|---|
| 200, `ById` (or no `referenceType`) | `warnings` array (each with nonempty `code` and `message`); `semanticModel.itemId` or `id` a nonempty GUID (equal if both); `semanticModel.workspaceId` equal to the target workspace. On republish, the model ID equals the recorded ID. Report **published** and continue with the model checks. |
| 200, `ByVariable` or another type | `warnings` array as above; for `ByVariable`, a nonempty `variableReference`. Report **published; generated model not yet verified** and identify the model before model checks. Do not submit again. |
| 200 with an error payload or no `semanticModel` | Malformed; keep the response and check what completed before any approved retry. |
| 202 | `Location`, `x-ms-operation-id` and `Retry-After` all present. Report **accepted, not completed** until polling and result checks finish. |
| Any other status, missing 202 headers, or a client or connection failure | Completion is unknown. Keep the response and request/correlation headers privately; do not resubmit. |

Keep authentication tokens out of all output.

After completion, GET the identified item and confirm its workspace, ID and `type: SemanticModel`. Then follow **Query / validate** (`../query-validate.md`).
### Saving and publishing are separate

1. **Save** writes the view's definition files in Context. It does not update the model.
2. **Publish** checks and compiles the definitions, then tries to update the generated model.
3. **Model update** happens during publishing. It does not authorize direct model editing.

Obtain approval for the files, view and effect on anything using it. One approval can explicitly cover save and publish. Read saved files back, pause edits during publication, and recheck hashes and ETags afterward. Files, SystemContext and the model can update separately; an operation may partly succeed.

## 2. Check what completed before retrying

Check saved definitions, publish status and the generated model to determine what completed. Use actual API responses with this table.

| What happened | What to do |
|---|---|
| First publication; no model yet | Record the definition files and all pages of workspace items. Stop if any item has the same name, including case differences. After publishing, verify the model ID and query it. |
| Republish an existing view | Record the model ID and previous query results. Keep the ID and connected reports or agents; do not delete and recreate the model as a fix. Check changed and unchanged calculations. |
| Unsaved, incomplete or invalid YAML; missing file or column | Read saved YAML and actual table schemas. Obtain approval for corrections before saving. Valid YAML syntax does not guarantee compilation. |
| Compilation fails | Prior compiled output/model should remain. Retain the error and source snapshot; confirm the old model still responds before reporting preservation as verified. |
| Compilation succeeds; model update fails | SystemContext may be newer than the model. Keep both, inspect the model by its recorded ID and rerun previous queries. Diagnose the update failure before an approved republish. Never send generated TMDL to model-authoring APIs. |
| Source changes during publication | The service does not guarantee a locked source snapshot. Pause edits, compare current file hashes with the approved version and report that the published version is uncertain. |
| Publishes overlap | The last write wins. Coordinate one publisher. Check saved files, publish responses, the model and query results before deciding whether to publish again. |
| Timeout, connection loss, repeated request | Completion is unknown, not necessarily failed. Check the original operation, saved files and current model before an approved retry. A repeated request does not prove the previous operation stopped or prevent concurrent publication. |
| Workspace item name conflict | Stop. Check IDs and feature-provided links. Do not overwrite, delete or rename another resource without approval. Ask the user for a different new-view name, or correct which model was identified. |
| Only YAML or model exists; generated files remain | Check the files, model and anything using them. Keep existing resources until the user approves republishing or specific deletions. Old generated files do not prove a model still exists. |

Automatic rollback is not promised. Restoring old definition files does not restore the live model. Obtain approval to save the old definitions and publish them again.

### Complete a 202 using the Fabric LRO protocol

Follow the [Fabric long-running operation protocol](https://learn.microsoft.com/en-us/rest/api/fabric/articles/long-running-operation) to poll state and retrieve the result. For this publish:

- Before attaching a token, verify that the polling URL uses HTTPS and the expected service origin.
- On `Succeeded`, retrieve the result and apply the same reference, model and warning checks as for 200. Report `Failed`, `Cancelled` and unknown states as such, never as success.
- Send telemetry on every poll and result request. Do not add `beta=true` to operation URLs.
- A client deadline or 504 does not cancel server work. Check the original operation before another POST.
