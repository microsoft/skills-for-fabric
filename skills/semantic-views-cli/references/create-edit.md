# Create / edit

Create or edit the view's definition files in Context, including changes for new tables, changed columns or shared definitions. Saving does not publish.

**Before you start, read only these sections, in one batch.** Open other sections only when a step below names them.

- Find the view and save files safely: **Source and access** (`kb/source-and-access.md`), sections **Discovery and source contracts** and **Before changing files**.
- Write supported YAML: **YAML definitions** (`kb/yaml-definitions.md`), sections **YAML structure and how files combine** and **Example**.
- Check all files together: **Validation checks** (`kb/validation.md`), section **1. Check all YAML together**.
- If the view has a model, verify its ID: **Find the model and check publishing** (`kb/state.md`), section **2. Find the model ID in generated metadata**.
- If definitions are shared: **Sharing definitions with shortcuts** (`kb/shortcuts.md`), section **Find and read all contributing definitions**.
- Authentication and request handling: read only the `COMMON-CLI.md` and `COMMON-CORE.md` sections linked from the skill's **Access and limits**, not whole files. They are in the `common` folder beside the installed `skills` folder, two levels above this skill's `SKILL.md`.

## Checklist

```text
- [ ] 1. Find the view and check what already exists
- [ ] 2. Understand the requested change and what it affects
- [ ] 3. Show and check the proposed changes; stop here for a draft
- [ ] 4. Save approved changes without overwriting other edits
- [ ] 5. Read the files back; publish only if approved
- [ ] 6. Report what changed and what was checked
```

## 1. Find the view

Find the workspace, lakehouse and view, reading every page of each list. Check the definition files, generated files and model separately. For a new view, check for an existing folder or workspace item with the same name, including case differences. Check all item types, not just SemanticModel. A matching name does not prove a model belongs to the view; verify its ID and connection to the view.

Edit existing files rather than recreating the view. Read every `.yaml` file that contributes to it, including subfolders and shortcut targets. Use **Sharing definitions with shortcuts** (`kb/shortcuts.md`), section **Find and read all contributing definitions**, to discover links even when the file listing shows only directories. Do not proceed with an edit based on an incomplete definition. Keep the original contents, hashes, ETags, model ID and available query results for comparison. Leave unrelated definitions and supported metadata unchanged.

## 2. Understand the change

Preserve the existing file layout. Add or restore local metrics in the appropriate existing file; do not create a separate "restored metrics" file merely for convenience. For a new view, default to one definition file unless the user requests separation or shared definitions require it. If a split is useful, explain why and include the layout change in the proposed diff for approval. Never copy shared metrics locally to avoid following a shortcut.

Inspect the tables, columns, types, units, permissions and what each row represents. Check that relationship keys on the "one" side are unique. Look for null keys and fact rows without a matching dimension row. Use choices already specified in the request; ask only about unresolved business decisions. This does not replace approval: before publishing, deleting or making potentially breaking changes, explain the impact and obtain explicit approval for the exact changes.

| Change | Required analysis |
|---|---|
| New view | Use the requested model table names, joins, metrics and intended reports or agents. Ask about any missing business choices. Use existing data unless the user separately requested new resources. |
| Metric | Find metrics that depend on it. Keep other definitions and expression dialects unchanged. |
| Changed schema | Find every expression and relationship affected by changed columns or types. Do not edit the generated model to fix them. |
| Add table | Check that the table exists and inspect its rows, columns and relationships. Use its requested model name and ask about any unresolved naming or relationship choices. Add only the definitions it needs. |
| Rename/remove | Find references to the definition and anything that uses it. Do not change those dependencies without approval. |
| Split files | Only after layout approval, move definitions and remove the old copies from files that will be loaded. Keep required headers in every file. |
| Unsupported or unfamiliar feature | Explain known limitations and get approval before substituting an alternative. See **YAML definitions** (`kb/yaml-definitions.md`), section **Unsupported or unverified features**. |
| Shared source | Find views that use the definitions and report any you could not check. Obtain approval for changes to the shared source and intended views. Never edit through a shortcut. |

To validate calculations, calculate expected results separately from source data. Prepare queries that return different results for the old and new definitions. Regex alone cannot find every DAX dependency or prove there are no cycles.

## 3. Show and check the proposed changes

Show the target, file diff, expected model changes and planned checks. Review every proposed file as text, as described in **Validation checks** (`kb/validation.md`), section **1. Check all YAML together**: check all files together for repeated keys, name conflicts, missing references, cycles, descriptions and limits. If replacing a starter definition, include its removal in the diff so it is not loaded twice.

Stop if a repeated key is found, dependencies are unresolved, the write is unsupported or names conflict. For a draft-only request, return the proposed YAML or diff and check results. Do not save remotely.

## 4. Save only the approved change

Obtain approval for the exact file changes. One approval can explicitly cover saving and publishing, but permission to save alone is not permission to publish.

- **Create:** fail rather than overwrite if a folder or file already exists. Complete the upload and verify the saved contents.
- **Edit:** replace the file only if nobody has changed it since you read it. Verify the staged contents before replacement, then check the destination contents and confirm the staging file is gone.
- **Conflict:** on 409/412, stop without overwriting or publishing. Read the current files, compare changes and obtain approval again if the proposed diff changes.

Follow **Source and access** (`kb/source-and-access.md`), sections **Create files safely** and **Replace files safely**, for the required conditional headers, upload steps and byte/hash checks.

A multi-file save can leave some files updated and others unchanged. Report exactly what saved. Remove only staging files you created and have approval to remove. If automation is unsupported, explain why and offer the supported editor. Do not switch an API-only request to UI work without asking.

## 5. Check the saved files

Read every saved file back and compare its bytes with the intended contents. Check all YAML together again, including shortcut targets. Confirm that only the intended files changed and no duplicate definitions remain.

For save-only requests, stop and report **saved, not published**. If you offer to publish next or wait for publication approval, include these security implications in that same reply:

- Readers of `SystemContext` may see table and column metadata in generated TMDL even when object-level security (OLS) restricts that metadata in the model. Restricted data remains protected.
- `Context` does not support OneLake security.

Otherwise, follow **Publish** (`publish.md`) with the approved file hashes, previous model ID, previous query results and expected results. Changes to shared definitions reach each model only when the view that uses them is republished.

## 6. Report

Report which files changed, whether their saved contents matched, and any partial saves. For added or changed metrics, include each exact saved expression and source file, not just a paraphrase. Say whether publishing and calculation checks ran. Say the model ID stayed the same only if you checked it.
