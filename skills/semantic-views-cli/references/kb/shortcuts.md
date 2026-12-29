# Sharing definitions with shortcuts

## Contents

- [What is combined](#what-is-combined)
- [Find and read all contributing definitions](#find-and-read-all-contributing-definitions)
- [Check support for shortcuts under Context](#check-support-for-shortcuts-under-context)
- [Shared changes and recovery](#shared-changes-and-recovery)
- [API documentation](#api-documentation)


Use this reference to inspect shared definitions, create shortcuts, update shared definitions or remove links. Follow the approval and telemetry rules on the entry page (`../../SKILL.md`).

Definitions can be shared within or across lakehouses. Check shortcut targets, all contributing definition files, results from the consuming model and anything that uses the shared definitions.

## What is combined

- To reuse a whole view, place its shortcut directly under `Context/Semantic Views`. To combine definitions, place shortcuts to shared view folders or schema/metrics subfolders **inside a view folder or any of its subfolders**. The view using these shortcuts is the consuming view.
- All local `.yaml` files and shortcut targets combine into one view. Publishing creates or updates one model; it does not combine source models. Shared definitions do not need their own model.
- All table references resolve in the **consuming lakehouse**. Shortcuts share definitions, not data. Compatible tables, columns, schemas and data permissions must already exist there.
- Renaming a shortcut does not fix duplicate aliases, metrics or relationships in YAML. Confirm any changes with the source owners or choose folders without overlapping definitions. Do not rename or discard definitions without approval.

## Find and read all contributing definitions

A recursive OneLake listing may return a shortcut as a directory without returning its files. **That does not mean the shortcut is empty.** Use both the file listing and shortcut metadata before describing a view or checking an edit.

1. List the view's files and ordinary subfolders through OneLake, following every page. Keep each file's path relative to the view.
2. Discover shortcuts with the following read-only Fabric request, following every page. Listing the item's shortcuts without `parentPath` avoids assuming that a filtered request covers every nested folder.

   ```http
   GET https://api.fabric.microsoft.com/v1/workspaces/{workspaceId}/items/{lakehouseId}/shortcuts
   ```

3. Join each returned shortcut's `path` and `name`. Select the shortcut at the view root, if present, and every shortcut whose full path starts with the view root followed by `/`. Use this path boundary so a view named `sales` does not include `sales_archive`. Do not read unrelated shortcut targets.
4. For each selected shortcut, use Get Shortcut to verify its target workspace, item and path. For a `target.oneLake`, discover the target item's DFS host and read the target folder and all eligible `.yaml` files using the same authorized identity. Read through the consuming shortcut where supported; if enumerating the verified source directly, retain its mapping to the consuming view. Do not require the shared folder to have a published model.
5. Repeat file and shortcut discovery within each target folder, including nested shortcuts. Track `(workspaceId, itemId, path)` on the active traversal chain; stop and report a cycle if a target repeats on that chain. Read the same logical file only once if both listing methods found it. Do not silently drop definitions reached through different shortcut locations to hide duplicate names.
6. Combine local files and resolved target files into one definition. Record both the path inside the consuming view and the target source location for shared expressions. Check metric dependencies and name conflicts across the combined set. Tables still resolve in the consuming lakehouse.

If shortcut discovery is denied, a target is missing or unreadable, a target type cannot be resolved, or traversal is incomplete, report **definition incomplete** and name what was not inspected. You may explain the files read so far, but must not call an unresolved shortcut empty or claim to have described the whole view. Block dependent edits and publishing until the missing definitions are resolved; never copy, repair or delete a shortcut to make inspection succeed.

For example, `regional_sales/view.yaml` and `regional_sales/metrics/metrics.yaml` reached through a shortcut both contribute to `regional_sales`. Its answer must include the shared metrics and their exact expressions, not just metrics in the local file.

## Check support for shortcuts under Context

The public shortcut API describes `path` as including **Files or Tables**, but Semantic Views use **Context**. General shortcut API documentation alone does not establish support for this location.

Check support in the target environment. If the service rejects the location, keep the error and stop. Do not move definitions to Files/Tables, copy YAML instead, invent an endpoint or bypass access restrictions. Offer the feature UI only if acceptable to the user; otherwise report that the API-only task is blocked.

UI and API availability can differ. A missing UI command does not prove the API is unavailable; API success does not prove the UI is enabled. Enable UI only through a supported, owner-approved procedure. Do not invent flags or change tenant settings.

Shortcut API calls use the **Fabric** audience `https://api.fabric.microsoft.com`, not the Storage audience used for file reads:

- GET requires delegated `OneLake.Read.All` or `OneLake.ReadWrite.All` and item Read.
- Create/delete requires delegated `OneLake.ReadWrite.All` and item Read/Write.
- Access to the target is also required.

The general API lists user, service-principal and managed-identity support. Check the chosen identity's permissions and support for the requested Context operation.

### Create without replacing

```http
POST https://api.fabric.microsoft.com/v1/workspaces/{consumerWorkspaceId}/items/{consumerLakehouseId}/shortcuts?shortcutConflictPolicy=Abort
Authorization: Bearer {Fabric token}
Content-Type: application/json
```

Example for a shared metrics folder. Replace the IDs and paths with the verified targets:

```json
{
  "path": "Context/Semantic Views/combined_view",
  "name": "shared_metrics",
  "target": {
    "oneLake": {
      "workspaceId": "00000000-0000-0000-0000-000000000001",
      "itemId": "00000000-0000-0000-0000-000000000002",
      "path": "Context/Semantic Views/shared_view/metrics"
    }
  }
}
```

`path` is the folder containing the shortcut, **not** the shortcut's full path. `name` is the shortcut name. The target path is relative to its lakehouse: no lakehouse ID, host or `/v1` prefix. Use exactly one target type (`oneLake`), with no invented read-only flag. Shortcuts use `/items/`; publishing uses `/lakehouses/`.

The general contract returns 201 for creation or 200 for update. With Abort, stop on an unexpected update or existing target and check what changed. Do not report new creation or retry with CreateOrOverwrite. Check for conflicts with ordinary folders and existing shortcuts before creating links.

### Check or remove a shortcut

```http
GET https://api.fabric.microsoft.com/v1/workspaces/{consumerWorkspaceId}/items/{consumerLakehouseId}/shortcuts/{escapedShortcutPath}/{escapedShortcutName}
DELETE https://api.fabric.microsoft.com/v1/workspaces/{consumerWorkspaceId}/items/{consumerLakehouseId}/shortcuts/{escapedShortcutPath}/{escapedShortcutName}
```

Escape each path segment once, keeping separators in the parent path. GET returns 200 with path/name, `target.oneLake` and target type metadata. Compare **all** target workspace, item and path values with the approved values. Then read the YAML through the shortcut and compare its bytes with the source. Matching file contents alone do not prove a shortcut exists.

DELETE removes the shortcut, **not its target folder**; general success is 200. Obtain explicit deletion approval. Remove shortcuts before recursively deleting their containing folder. Never edit or delete shared target files through a consuming view; changes to those files need separate approval.

## Shared changes and recovery

- Obtain approval for shared YAML changes and their effect on views that use them. State where you searched for dependencies and what you could not check. Local shortcuts do not rule out uses elsewhere. Do not delete shared targets if required checks are incomplete.
- Publishing a source does **not** update consuming models. After a shared change, check and explicitly republish each intended consuming view.
- Do not experiment with shared definitions during normal work. Testing how changes reach consuming views needs separate approval and isolated test resources; it must not affect production. For an approved test, compare model results before the source change, after the source change but before republishing the consuming view, and after republishing it.
- If a target is missing, moved or inaccessible, stop. Propose a supported shortcut or permission fix; do not copy YAML or recreate the source. Separately check whether the previous model still works.
- For approved cleanup, remove the consuming view's shortcuts first, then its view folder (skip this if the view folder was itself a removed shortcut) and, if approved, its model. Delete **only owned test targets** after checking that nothing else needs them. Otherwise keep targets unless the user separately accepts a specific risk from incomplete dependency checks. Report leftover SystemContext files; do not delete them or publish unrelated views for cleanup.

## API documentation

- [List shortcuts](https://learn.microsoft.com/en-us/rest/api/fabric/core/onelake-shortcuts/list-shortcuts)
- [Create shortcut](https://learn.microsoft.com/en-us/rest/api/fabric/core/onelake-shortcuts/create-shortcut)
- [Get shortcut](https://learn.microsoft.com/en-us/rest/api/fabric/core/onelake-shortcuts/get-shortcut)
- [Delete shortcut](https://learn.microsoft.com/en-us/rest/api/fabric/core/onelake-shortcuts/delete-shortcut)

Generic shortcut API documentation alone does not prove Context support.
