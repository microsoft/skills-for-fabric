# Find the model and check publishing

## Contents

- [1. Find files, model and publish results](#1-find-files-model-and-publish-results)
- [2. Find the model ID in generated metadata](#2-find-the-model-id-in-generated-metadata)
- [3. Describe what is known](#3-describe-what-is-known)


Check source files, generated output and the live model separately. Finding them does not authorize changes.

Generated metadata is an implementation detail, not a stable API schema or publication-status API. Use the fields below only when present and verify their IDs against the actual model. Do not create or edit system metadata to repair a view.

## 1. Find files, model and publish results

Find the tenant, workspace and lakehouse. Use the returned OneLake DFS origin, not a hard-coded host. Below, `H` is that origin, `W` the workspace GUID, `L` the lakehouse GUID and `V` the confirmed direct-child view name. Use Storage tokens for OneLake and Fabric tokens for workspace items.

| What to check | Where to read | What it tells you |
|---|---|---|
| Saved definition files | `L/Context/Semantic Views/V/`, recursively including shortcuts | Which definitions this account can read; not whether they were published. |
| View list | `GET /v1/workspaces/{W}/lakehouses/{L}/semanticViews?beta=true`, all pages | Names of authored views, not published-state flags or model IDs. |
| Generated files | `L/SystemContext/Semantic Views/V/`, recursively | Which generated files are visible; not whether the live model was updated. |
| Model metadata | `L/SystemContext/Semantic Views/V/metadata.json` when present | Workspace and model IDs to check against the actual item. |
| Generated model | Fabric workspace items and `GET /v1/workspaces/{W}/items/{modelId}` | Whether the item exists, its type and whether it is accessible; not which definitions it uses or whether queries work. |
| Query results | Documented Power BI Execute Queries or feature DQV | Whether this model answers this query for this account; compare with expected results. |
| Publish response | Completed beta publish response: `semanticModel.workspaceId`, `itemId` or `id`, and `warnings` | The preferred way to identify this operation's model when the reference is `ById`. If both ID fields exist, they must match. A `ByVariable` or other reference does not identify the model; use the metadata below. Also check saved files, the model and queries. A 202 means accepted, not completed. |

Use the List Paths and GET requests in **Source and access** (`source-and-access.md`). For either folder: `GET H/W?resource=filesystem&directory={encoded L/folder path}&recursive=true`. Read every continuation page before reporting a file or folder as absent. List actual `.tmdl` filenames; do not require a fixed filename.

Read metadata with `GET H/W/{escaped L/SystemContext/Semantic Views/V/metadata.json}`. A 401/403 is an access problem, not an empty folder. For 404, check the host and path and successfully list `SystemContext/Semantic Views/V/`, or its nearest existing parent if that folder is also missing, before concluding the file is absent. Never replace a failed read with `{}`.

## 2. Find the model ID in generated metadata

After a successful API publish with a `ById` reference, prefer its `semanticModel.workspaceId` and `itemId` or `id`. If both ID fields exist, require valid, equal GUIDs. Verify the item with Get Item. Use metadata below when inspecting an existing view, when the publish response used a `ByVariable` or other reference, or when investigating an incomplete publish response.

Look for `workspaceId` and `modelObjectId`. OneLake can return the JSON as **application/octet-stream**; treat the body as bytes and decode them as UTF-8 before parsing, rather than converting a byte array to text. Stop on invalid encoding or JSON.

Check metadata with read-only requests:

1. Require a successful HTTP 200 metadata GET. Keep its ETag and Last-Modified when returned.
2. If the response is bytes, decode strict UTF-8 before parsing JSON. Stop on invalid encoding or JSON.
3. Require valid, nonempty GUIDs for `workspaceId` and `modelObjectId`. The workspace must match the verified target workspace.
4. With the Fabric audience token and telemetry header, GET `/v1/workspaces/{workspaceId}/items/{modelObjectId}`. Require `type: SemanticModel` and an item ID equal to `modelObjectId`.
5. Record the verified IDs and note that they came from generated metadata. Keep authentication tokens out of all output. Do not describe metadata as a publish response.

If metadata is missing or invalid, try a verified feature-provided model/DQV link or publish response. Otherwise report that you could not identify the model. Do not repair metadata or choose a model by name. If the ID changed, investigate deletion, recreation or renaming and affected reports or agents before making changes.

Metadata does not establish the last successful publish, file hash or model version. Do not invent fields such as `publishStatus`, `lastPublishedVersion`, `errorLog` or `operationId`; a 202 operation ID comes from response headers. List actual files and inspect only understood formats. SystemContext layout is useful for diagnosis but is not a stable public API.

## 3. Describe what is known

Describe only what the current checks establish. Say "could not confirm with current access" when absence is uncertain.

| What you found | What to report and check next |
|---|---|
| No definition files, generated files or verified model | You have not found an accessible view. Check the target and permissions. If it is new, confirm what to create with the user before creating anything. |
| Definition files exist; no generated files or verified model | Check the definitions. Publication is needed before model-query validation. This does not prove a publish was never attempted. |
| Definition files and TMDL exist; model not identified | Generated files exist, but you have not identified the live model. Check publish responses, errors and model metadata. If this run received a checked publish 200 (any reference type), report **published; generated model not yet verified** and keep model checks blocked. Otherwise, do not report successful publication. |
| Metadata points to missing/inaccessible item | The model link is unresolved or stale. Check 403/404 errors, workspace mismatch and deletion. Do not clear metadata or automatically recreate the model. |
| Model has metrics absent from the local definition file | Read all contributing subfolders and shortcut targets before comparing. Shared definitions are part of the saved source. Do not call these model-only metrics or recommend copying them into local YAML while source discovery is incomplete. |
| Model exists but definition files were not found | The files may have moved, been deleted or be inaccessible. Check ownership and anything using the model. Do not reconstruct definitions from generated files without an explicit migration task. |
| Definition files, generated files and exact model exist | The model is identified, but it may not reflect the latest definitions. Check the publish result, approved file snapshot and change-specific query results. |
| Source changed after recorded successful publication | Changes may be unpublished. Compare file hashes with the approved/published snapshot. A newer timestamp alone does not establish changed definitions or which version was compiled. |
| TMDL is newer but model still returns old results | Compilation may have succeeded while the model update failed, or publishes may have overlapped. Keep the files, check the publish response and live definitions, then request approval for any needed republish. |
| Verified model runs expected DAX | Those checks passed. Report filters, blank handling, what each row represents and comparisons with source data. This alone does not prove the latest edit was published. |
| Any read/query denied, malformed, truncated or incomplete | State is unknown or incomplete. Name the failed request. Do not report its failure as empty source, an absent model or successful validation. |

Report which files and model you found, how you verified the model ID, which queries ran and whether the model reflects the latest saved definitions. Finding metadata alone does not authorize publication.
