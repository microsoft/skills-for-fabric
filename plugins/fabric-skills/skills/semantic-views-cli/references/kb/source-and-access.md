# Source and access

## Contents

- [Scope](#scope)
- [Authentication and API routing](#authentication-and-api-routing)
- [Discovery and source contracts](#discovery-and-source-contracts)
- [Before changing files](#before-changing-files)


Use this reference to find views, check access and save files safely. Follow the shared authentication, discovery and telemetry rules on the entry page (`../../SKILL.md`).

## Scope

These rules cover YAML `0.2.0.dev0`. Check current support; do not change versions without approval. Keep private source documents, conversations, resource IDs and run logs outside the skill directory.

A Semantic View stores its definition files in a lakehouse view folder; it is not a standalone Fabric item or query engine. In this preview, only `.yaml` files are published. Publishing compiles the definitions into a read-only Direct Lake on OneLake semantic model. **The definition files in Context are the source of truth**, not that model or generated SystemContext TMDL.

Before publishing, check the requirements in **List and publish APIs** (`publication.md`). Read-only inspection needs only the List contract and read permissions. On access, unsupported-feature or API contract errors, stop the affected request and keep the response.

Work on the requested task only. Reuse an existing lakehouse and data unless creation is explicitly requested. Do not introduce tutorial data, fixed business metrics, extra reports/agents or environment provisioning.

## Authentication and API routing

| API | Purpose | Token audience |
|---|---|---|
| Fabric REST | Resolve workspaces/lakehouses/items; generated-item lifecycle where supported | `https://api.fabric.microsoft.com` |
| OneLake ADLS REST | Find/read/create/update/delete view folders and definition files | `https://storage.azure.com` |
| Power BI Execute Queries | Read-only DAX against an identified generated model | `https://analysis.windows.net/powerbi/api` |
| Semantic View list/publish REST | Discover views; compile/update the generated model | `https://api.fabric.microsoft.com` (Fabric REST bearer token; endpoint scopes/permissions below) |

Use the existing authorized identity and the shared authentication instructions linked from the entry page (`../../SKILL.md`). Confirm the account and tenant before switching context. The user enters credentials and completes MFA. Keep tokens in memory and send them only in HTTPS Authorization headers, never URLs, logs or files. Do not broaden permissions or change settings to fix an access error.

Check token audience, OAuth scopes and resource permissions separately. Workspace discovery documents `Workspace.Read.All`; Get Lakehouse accepts scopes such as `Lakehouse.Read.All` or `Item.Read.All`. Verify each endpoint's current scopes and identity support. Listing items does not establish access to publish or query.

For list/publish scopes and supported identities, follow **List and publish APIs** (`publication.md`). That guide also covers the preview restriction on third-party tokens.

For OneLake requests, use the returned DFS host and a documented `x-ms-version`, such as `2023-08-03`. Check the status, service error and request ID to distinguish sign-in failures, missing permissions and unsupported operations. Do not retry with other identities. Read access does not establish publish support.

## Discovery and source contracts

- Use the authorized account and the exact IDs supplied in the current request or verified responses. Extract IDs from URLs rather than retyping them. Resolve missing names, then reuse the IDs for this operation. Verify the model ID only when needed. Read every page of lists; do not substitute unrelated IDs from another run.
- For a new view, inspect the data first. Confirm unresolved choices with the user: datasets, what each row represents, relationships, calculations, units, intended reports or agents, and expected results.
- For edits, read **all contributing `.yaml` files**, including subfolders and shortcut targets. Find table aliases and dependent metrics before proposing changes.
- Before edits, publication or correctness validation, check actual schemas, columns, types, key uniqueness and data access. Merely reporting saved metric definitions does not require querying table data.
- Saving requires lakehouse **Write** permission. Publishing also requires workspace **Contributor or higher**. Being able to list resources proves neither.
- Check availability and workspace restrictions. In this preview, publication excludes workspaces connected to Git, deployment pipelines or Power Platform solutions, or using workspace-level private links. Do not change settings or permissions to proceed.
- `Context` does not support OneLake security. Generated TMDL can expose OLS-restricted table and column metadata to `SystemContext` readers; restricted data stays protected. Explain this before publishing.

Use these documented control-plane routes, not an invented SemanticView item type:

- `GET https://api.fabric.microsoft.com/v1/workspaces` when resolving a workspace by name; ask if multiple matches remain.
- `GET https://api.fabric.microsoft.com/v1/workspaces/{workspaceId}/items`
- `GET https://api.fabric.microsoft.com/v1/workspaces/{workspaceId}/lakehouses/{lakehouseId}`
- `GET https://api.fabric.microsoft.com/v1/workspaces/{workspaceId}/lakehouses/{lakehouseId}/semanticViews?beta=true` (beta API; `maxResults` 1-100, default 100; follow pagination).

Get Lakehouse returns the default schema and OneLake paths. Use those properties to build file URLs. Find views through their view folders in OneLake, not as standalone workspace items. After publication, verify the generated model separately. List returns `value: [{"name": "..."}]` (during preview, possibly `data` instead; read `value` when present, otherwise `data`), not publication status or model IDs. If list is unavailable, try read-only OneLake enumeration; this says nothing about publish availability.

### Check saved files and the generated model

List saved files under `Context/Semantic Views/{viewName}/` and generated files under `SystemContext/Semantic Views/{viewName}/` separately. A saved view may have no generated files.

If generated `metadata.json` contains `workspaceId` and `modelObjectId`, follow **Find the model and check publishing** (`state.md`) to decode and verify them before using the ID. These fields are not a stable API schema or a publish response.

Distinguish missing, invalid, inaccessible and incomplete results. An error does not prove a view is unpublished or authorize creating a replacement.

### OneLake paths and operations

Requests in this skill use `H` for the returned DFS origin, `W` for the workspace GUID (the filesystem), `L` for the lakehouse GUID and `V` for the view name. View files are under `L/Context/Semantic Views/V`. URI-escape each path segment and query value once, keeping path separators.

OneLake supports the ADLS Gen2 path operations: [List](https://learn.microsoft.com/en-us/rest/api/storageservices/datalakestoragegen2/path/list), [Create](https://learn.microsoft.com/en-us/rest/api/storageservices/datalakestoragegen2/path/create), [Update](https://learn.microsoft.com/en-us/rest/api/storageservices/datalakestoragegen2/path/update), [Read](https://learn.microsoft.com/en-us/rest/api/storageservices/datalakestoragegen2/path/read) and [Delete](https://learn.microsoft.com/en-us/rest/api/storageservices/datalakestoragegen2/path/delete). See [OneLake API access](https://learn.microsoft.com/en-us/fabric/onelake/onelake-access-api). Keep the ETag from each file read. Complete paging before claiming discovery or deletion is finished.

Do not create or delete Fabric-managed item roots or top-level `Context` through these APIs. If a required managed root is absent, use the supported Fabric experience.

### Build listing and file URLs correctly

List at the workspace filesystem URL, with the lakehouse ID and folder in the `directory` query parameter, not in the URL path. For a file read, put the lakehouse ID and file path after the workspace ID. Pass URLs containing `&` to the HTTP client without shell reinterpretation.

```http
GET H/W?resource=filesystem&directory={escaped L/Context/Semantic Views/V}&recursive=true
Authorization: Bearer {Storage token}
x-ms-version: 2023-08-03
```

Expect HTTP 200 with a JSON `paths` array; `isDirectory` is the string `"true"` for folders. While the response has an `x-ms-continuation` header, request the next page with `&continuation={escaped token}`.

For each file read, use the full returned `name`, which already includes the lakehouse ID. To discover and resolve shortcuts, including those in subfolders, follow **Sharing definitions with shortcuts** (`shortcuts.md`), section **Find and read all contributing definitions**. An error, truncated output or directory entry alone does not establish that a folder is empty.

### Create files safely

Path Create overwrites by default, so send `If-None-Match: *`. Create the `Semantic Views` folder if needed, then the approved view folder and an empty file (`PUT ...?resource=file`). Append the UTF-8 bytes (`PATCH ...?action=append&position=0`), then flush with a zero-length body (`PATCH ...?action=flush&position={byte count}`). Append alone does not save the file. Read the file back and compare its bytes before publishing.

### Replace files safely

1. Create, upload and flush a uniquely named `.tmp` staging file. Read it back and compare its length and SHA-256 with the intended bytes **before renaming**.
2. Rename it onto the destination with `PUT H/W/{escaped destination path}`, `x-ms-rename-source: /{W}/{escaped staged path}` and `If-Match` set to the destination's original quoted ETag. Do not add `resource=file`.
3. Compare the destination bytes with the intended content and confirm that the staging file is gone.

On 409/412, stop. Do not fetch a new ETag just to force an overwrite; read the current file and compare changes. A multi-file save can partly succeed: report saved files and leftover staging files, and check every file before publishing.

If this method is unavailable, explain the limitation and offer the supported editor. Do not switch an API-only task to UI without asking. OneLake file operations do not publish the view.

## Before changing files

Show the exact target, file diff, expected model changes and planned checks. Obtain approval before external writes or publication. Reading, drafting local YAML or checking connectivity is not publication approval.

- **New view:** use the requested folder and model name; ask if either is missing or ambiguous. Include both in the approval request before writing. Check all workspace items and view folders for matching names, including case differences. Repeat before publishing. Verify which view a model belongs to using IDs and feature-provided links, not names.
- **Existing view:** preserve unrelated definitions and supported metadata. Before renaming or removing a dataset, column or metric, find expressions that use it. Review the effects of deletion, security changes and rollback.
- **Save versus publish:** one explicit approval can cover both. Saving does not update the model. Publishing changes the live model used by reports and agents, not a test copy.
- **Before publication:** record paths, saved-file hashes and ETags, model ID and previous query results. Coordinate with other editors so no files change and no other publish starts during the operation. Neither saving nor publishing guarantees one consistent version across all files.
