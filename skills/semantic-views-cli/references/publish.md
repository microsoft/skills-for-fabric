# Publish

Publish the approved saved definitions once, then check the generated model and its results. Republishing must keep the existing model ID.

**Before you start, read how to:**

- Check publish requirements and send the request: see **List and publish APIs** (`kb/publication.md`).
- Check permissions: see **Source and access** (`kb/source-and-access.md`).
- Check YAML syntax and all files together: see **YAML definitions** (`kb/yaml-definitions.md`) and **Validation checks** (`kb/validation.md`).
- Verify the existing model ID: see **Find the model and check publishing** (`kb/state.md`).
- If the view uses shortcuts, check shared definitions: see **Sharing definitions with shortcuts** (`kb/shortcuts.md`).

## Checklist

```text
- [ ] 1. Check saved definitions and record the current model
- [ ] 2. Explain security implications and confirm approval
- [ ] 3. Publish once and check completion and warnings
- [ ] 4. Check the model ID and source version
- [ ] 5. Test changed and unchanged calculations
- [ ] 6. Report publication and calculation results separately
```

## 1. Check the source and current model

Find the exact view. Read every saved definition file, including shortcut targets. Record their contents, hashes and ETags. For republish, also record the current model ID and query results. For first publication, check every page of workspace items for a conflicting name, across all item types. Do not recreate saved files.

Check all YAML together against the actual tables, columns, keys and dependencies. Define expected results calculated separately from source data, and confirm unresolved business rules with the user. If the YAML needs edits, first use **Create / edit** (`create-edit.md`) to prepare and obtain approval for them.

## 2. Explain the impact and confirm approval

Check the permissions and workspace restrictions in **List and publish APIs** (`kb/publication.md`). Uncertainty about the preview restriction on third-party tokens is not a reason to stop: after approval, send the request once with the current signed-in identity. If the service rejects the client or identity, stop, report the error and offer the documented UI path. Do not switch identities, and do not use UI without asking when the user requested API-only work.

Before asking for approval, explain the security implications:

- Readers of `SystemContext` may see table and column metadata in generated TMDL even when object-level security (OLS) restricts that metadata in the model. Restricted data remains protected.
- `Context` does not support OneLake security.
- Deleting the YAML or model may leave generated files behind.

Confirm that this access is acceptable. Show the view, saved files to publish, model changes and affected reports, agents or views. Ask for publication approval unless earlier explicit approval covers the same changes.

Recheck name conflicts. Coordinate with other editors so nobody changes files or publishes during this operation. Publishing does not lock files or guarantee it reads one consistent version of all files. If publishes overlap, the last write wins.

Publish only the requested view. Definition sharing never requires publishing its source views.

## 3. Submit once and await completion

Send the beta POST in **List and publish APIs** (`kb/publication.md`) once, with **no body**, exactly one `beta=true`, the view name escaped as one path segment and mandatory Fabric telemetry. Use any Fabric REST client the host supports that returns the status, headers and body and does not retry a POST automatically.

- **200:** parse the response and apply the reference-type rules in **List and publish APIs** (`kb/publication.md`). Require a warnings array. A `ById` reference needs valid, nonempty model and workspace GUIDs (`itemId` or `id`; if both are present, they must match). A `ByVariable` or other reference means publication succeeded but the model is not yet identified; do not treat it as malformed or submit again.
- **202:** keep Location, operation ID and Retry-After. Check the polling URL's origin, poll until the chosen deadline, then retrieve and check the final result.
- **Error, malformed response or timeout:** keep the response and request IDs. Do not retry automatically; publishing may still be running. Use **Diagnose** (`diagnose.md`).

Review every warning, including skipped definitions and OLS metadata exposure. If a warning reveals unacceptable exposure, stop further changes and report it. Do not resubmit just because `itemId` is missing when a valid `id` is present.

## 4. Check the model ID and published files

If the response did not identify the model by ID, identify it first with **Find the model and check publishing** (`kb/state.md`); until then, report the model, republish-identity and calculation checks as blocked. GET the identified item. Check that its type is SemanticModel and its workspace and ID match. On republish, compare with the previous model ID. If it changed, investigate without deleting either model.

Compare current file bytes and hashes with the approved files. If they changed during publication, report that you cannot confirm which version was published. Generated files may be newer than the live model after an update failure; they do not prove the model was updated.

## 5. Check the calculations

Confirm with user if they want to do further validations and proceed with this step. If no, go to step #6 and start the report.

Follow **Query / validate** (`query-validate.md`) with the publish response, file hashes, model ID, expected results calculated from source data, and previous query results. Check changed measures, their dependents and measures that should stay unchanged. If queries or source comparisons are blocked, report whether publishing completed but leave calculation correctness unverified.

The supported UI alternative is **Context > Semantic Views > view > Publish**, then model view/DQV for inspection. Use it only when acceptable; never silently replace an API-only requirement.

## 6. Report

Start the report with the view name, lakehouse and workspace. Then report whether publishing completed, the verified model ID, source version, warnings and query checks. Explain partial or unknown outcomes. HTTP 200 alone does not prove that the correct model was updated or that its calculations are correct.
