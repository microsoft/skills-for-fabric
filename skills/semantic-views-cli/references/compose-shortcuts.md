# Share definitions with shortcuts

Use OneLake shortcuts to share semantic view definitions without copying files or moving data. The view that uses the shared files is called the consuming view.

**Before you start, read how to:**

- Find views and save files safely: see **Source and access** (`kb/source-and-access.md`).
- Write supported YAML and check files together: see **YAML definitions** (`kb/yaml-definitions.md`) and **Validation checks** (`kb/validation.md`).
- Create and check shortcuts: see **Sharing definitions with shortcuts** (`kb/shortcuts.md`).
- If the consuming view has a model, verify its ID: see **Find the model and check publishing** (`kb/state.md`).

## Checklist

```text
- [ ] 1. Find shared definitions and tables in the consuming lakehouse
- [ ] 2. Check shortcut targets and all contributing YAML
- [ ] 3. Obtain approval for the shortcuts and file changes
- [ ] 4. Create shortcuts without overwriting; check targets and file contents
- [ ] 5. Publish and check only the consuming view, if approved
- [ ] 6. Report changes, checks and anything left unresolved
```

## 1. Find the shared files and consuming view

Find each workspace and lakehouse, the folders containing shared definitions and the consuming view. Record source workspace IDs, item IDs, paths, file hashes and ETags. If the consuming view has a model, record its ID and query results before changes.

Check tables, columns, keys and data permissions in the consuming lakehouse. Shortcuts share definitions, not source data or generated models. Tables with the same name can have different schemas. Check the support limits before sharing across lakehouses.

## 2. Check how the definitions fit together

Choose the fewest folders of shared definitions needed, without overlapping definitions. Identify any datasets, joins or metrics that must be defined locally. Check for name conflicts with ordinary folders and existing shortcuts.

Find each target by workspace ID, item ID and path, not display name. Stop if a target is unreadable or shortcuts form a cycle. Follow shortcuts explicitly; recursive storage listing may not follow them.

Check all reachable YAML together for duplicate aliases, metrics and relationships, missing descriptions, unresolved dependencies and file/byte limits. Different shortcut names do not make duplicate definitions unique. Do not rename shared definitions or discard duplicates without approval.

## 3. Confirm the shortcuts and file changes

Show the target folders, shortcut paths, local file changes, expected model changes and resources to leave unchanged. Obtain approval for the shortcuts and files. One explicit approval can also cover publishing the consuming view; otherwise ask before publishing. Do not edit or publish source views just to share their definitions.

## 4. Create and check the shortcuts

Create only approved folders and files, using conditional writes to avoid overwriting existing ones. Create shortcuts with **Abort**, never CreateOrOverwrite. If the service unexpectedly updates a shortcut, stop and compare its actual target with the approved target.

GET each shortcut and compare its target workspace ID, item ID and path with the approved values. Read files through the shortcut and compare their bytes with the source files. Check all YAML together again. Matching file contents alone do not prove a shortcut exists.

If the service rejects the Context location or cross-lakehouse path, stop and report the error and anything already created. Do not move definitions to Files/Tables, copy YAML, change settings or broaden permissions. Offer UI only if acceptable to the user.

## 5. Publish only when requested

If only shortcuts or files were requested, check them and report **not published**. Otherwise follow **Publish** (`publish.md`) for only the consuming view, using its previous model ID and approved file hashes.

Compare model results with expected totals from the consuming lakehouse. Check individual and combined filters and local metrics that depend on shared measures. Verify that protected source views, models and data stayed unchanged. Do not make experimental source changes to prove propagation during a normal shortcut task.

For later changes to shared definitions, use **Create / edit** (`create-edit.md`). Check and explicitly republish each intended consuming view. Publishing the source view does not refresh their models.

## 6. Report

Report the shortcut targets, file-content checks, publication status and anything only partly created. Say whether the shortcuts stay within one lakehouse or cross lakehouses. Cleanup needs separate approval through **Delete** (`delete.md`); never recursively delete through a shortcut.
