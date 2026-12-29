# Delete

Start by confirming what the user wants removed: the saved view folder, the generated semantic model, or both. **"Delete the view" does not by itself approve deleting its model.** These are separate resources with separate consequences; there is no single Semantic View DELETE operation. Do not send any deletion request until the user has approved the exact scope after seeing the impact.

**Before you start, read how to:**

- Delete files safely in OneLake: see **Source and access** (`kb/source-and-access.md`).
- Find the model that belongs to the view: see **Find the model and check publishing** (`kb/state.md`).
- Check which reports, agents and shortcuts depend on the view: see **Validation checks** (`kb/validation.md`).
- If the view uses shortcuts, remove them without deleting shared files: see **Sharing definitions with shortcuts** (`kb/shortcuts.md`).

## Checklist

```text
- [ ] 1. Find the view folder, model and anything that uses them
- [ ] 2. Confirm exactly what to delete
- [ ] 3. Remove approved shortcuts without deleting their targets
- [ ] 4. Delete the approved folder and model separately
- [ ] 5. Check what was deleted and what remains
- [ ] 6. Report both deletion results and any files left behind
```

## 1. Find the view, model and anything that uses them

Find the view folder under `Context/Semantic Views`. Use a checked publish response, generated metadata or feature-provided link to identify its model. Find reports, agents and shortcuts that use the view or model. Read every page of the lists you request.

Report which workspaces, lakehouses and types of dependency you checked. Name anything you could not access or discover with the available APIs. Searching one workspace does not rule out dependencies elsewhere.

Read the current folder contents, discover shortcuts and verify the associated model before proposing deletion. Check whether the view folder is itself a shortcut to a view in another lakehouse. Use **Source and access** (`kb/source-and-access.md`), section **Build listing and file URLs correctly**, for request construction.

**Saved but never published:** a view has no model until it is published. Treat it as unpublished only when complete, successful reads find no generated output for it under `SystemContext/Semantic Views` and no semantic model with its name in the workspace. Then mark the model checks **not applicable** and offer folder-only deletion; every source, shortcut, dependency and approval check still applies. A 404 for the generated folder counts as "no generated output" only when a complete listing of its nearest existing parent (`SystemContext/Semantic Views`, then `SystemContext`, then the lakehouse root) succeeds and does not contain the next folder. Any other failed or denied read, or incomplete paging, is a blocker, not evidence that no model exists. A view renamed after publishing can look unpublished, so tell the user that a model under an earlier name may remain.

**If a required read fails, stop. Do not delete anything.** Correct the request and complete the check before continuing. Previously remembered IDs or file contents do not replace current checks. The user may accept specific gaps in finding external dependencies, as described below, but that does not excuse failed checks of the target or its shortcuts. Do not broaden access or invent a global dependency API.

## 2. Confirm exactly what to delete

Show the folder path, model name and GUID (or **no model: unpublished**), affected reports/agents/shortcuts, and generated files that may remain. Explain the choices:

- **View folder only:** removes the saved definitions; the generated model is not deleted by this operation. Do not promise continued model usability without checking it.
- **Generated model only:** can break connected reports and agents; the saved definitions remain. Recreating the model gives it a new ID and does not reconnect those consumers.
- **Both:** removes the saved definitions and the model, with the combined impact above.

Ask the user to select and approve the scope, including any shortcut removals, then wait. A generic "go ahead and delete the view" is insufficient unless it directly confirms an already disclosed exact scope and impact. One explicit response may approve both resources; two separate prompts are not required. Never infer model deletion from permission to delete files or from creating the model earlier in the conversation.

If dependency discovery outside the checked scope is incomplete, explain the specific risk and obtain separate acceptance; a general cleanup request is not enough. Keep shared target folders unless the user separately approves their deletion.

## 3. Remove approved shortcuts

Use the shortcut DELETE API for only the approved shortcuts. Check that each shortcut is gone and its target folder remains. If the view folder is itself a shortcut, its verified removal completes the folder deletion: skip the folder DELETE in step 4 and continue with the model if approved. The source view in the other lakehouse stays unchanged. Never recursively delete through a shortcut. Before deleting a shared target, separately check ownership and dependencies and obtain approval.

## 4. Delete only the selected resources

Delete only the resources the user approved, after all required checks succeed. If the target or planned deletion changes, ask for approval again. Approval does not replace the checks.

1. Unless step 3 already removed the view folder as a shortcut, delete only the approved `L/Context/Semantic Views/V/` through OneLake Path Delete: `DELETE H/W/{escaped L/Context/Semantic Views/V}?recursive=true`. Use Storage authentication, preserve conditions/ETags where supported and complete returned continuations. Never delete its parent, lakehouse or tables.
2. If approved, separately delete the verified model with `DELETE https://api.fabric.microsoft.com/v1/workspaces/{workspaceId}/items/{modelId}`. Use Fabric authentication, required telemetry, `Item.ReadWrite.All` delegated scope and item Write. General success is 200; omit `hardDelete` and never escalate to permanent deletion after a rejection.

If deletion fails, stop and report the error and which resources remain. Ask before switching to the Fabric UI.

## 5. Check what was deleted and what remains

For an approved folder deletion, list view folders under `Context/Semantic Views` and confirm the folder is gone. For an approved model deletion, separately list workspace items and confirm that model is gone. Read every page of the applicable lists. Verify any component the user chose to keep still exists. One 404 response or a denied listing does not prove deletion. Check that unrelated views, models, tables and shared targets remain intact.

If only one deletion succeeded, say which one. Check the remaining resource and obtain approval before retrying only that deletion. Do not recreate what was deleted.

## 6. Report what remains

Report each component as deleted, retained by request, failed or unverified. Do not call a deliberately retained model an incomplete deletion. List the dependencies checked, checks you could not complete, and resources kept.

In this preview, SystemContext files are cleaned up only when a view in the same lakehouse is published. There is no background cleanup. Deleting the last view can leave generated files indefinitely, including exposed table and column metadata.

Do not delete system files or publish an unrelated view to trigger cleanup. Publishing a remaining view also updates its model and needs separate review and approval. Recreating a deleted model gives it a new ID; it does not reconnect existing reports or agents.

See [Fabric Delete Item](https://learn.microsoft.com/en-us/rest/api/fabric/core/items/delete-item) and [ADLS Path Delete](https://learn.microsoft.com/en-us/rest/api/storageservices/datalakestoragegen2/path/delete) for the general contracts, not feature compatibility guarantees.
