# Diagnose

Find which step failed before proposing a fix. Diagnosis is read-only; obtain approval before making any repair.

**Before you start:**

- Find the symptom in **Run queries and troubleshoot errors** (`kb/query-and-diagnostics.md`). Then read **Find the model and check publishing** (`kb/state.md`) to determine what completed.
- Read the guide for the failed step: **Source and access** (`kb/source-and-access.md`), **List and publish APIs** (`kb/publication.md`), **YAML definitions** (`kb/yaml-definitions.md`) or **Sharing definitions with shortcuts** (`kb/shortcuts.md`).
- Before proposing a fix, read the relevant **Validation checks** (`kb/validation.md`).

## Checklist

```text
- [ ] 1. Capture the actual failure and exact target
- [ ] 2. Check saved files, generated output, the model and publish status
- [ ] 3. Run the relevant read-only diagnostic checks
- [ ] 4. Propose the smallest fix and obtain approval before changing anything
- [ ] 5. Check the fix, if approved, and report the result
```

## 1. Capture the failure

Identify the exact view and authorized account. Keep the HTTP status, service error code and message, request ID, operation response and a copy of the source files privately. Check whether the failure came from shell quoting, the connection or the service. Keep authentication tokens out of all output.

For a failed list or definition read, first check the constructed URL using **Source and access** (`kb/source-and-access.md`), section **Build listing and file URLs correctly**. A missing path, an encoded folder in the wrong URL component, or `FriendlyNameSupportDisabled` can indicate malformed routing rather than a permission problem. Verify the GUIDs and URL structure before drawing conclusions. Correct only the read request, then return to the original task; do not expand a listing problem into publish/model diagnostics unless evidence requires it.

## 2. Check what completed

Check saved definitions, generated files, model metadata, the model and any publish operation separately. Use the table in **Find the model and check publishing** (`kb/state.md`) to explain what exists and what is unknown. Do not invent status or log APIs.

After a timeout or lost connection, publishing may still be running. Check the original operation before considering another POST. After compilation fails, verify that the prior model still works. After a model-update failure, newer TMDL does not prove that the live model changed.

## 3. Run read-only checks

Follow the troubleshooting tables:

- **401:** check the token audience and expiry.
- **403:** check the account, scopes and resource permissions separately.
- **404:** check the escaped path and resource IDs, then successfully list the parent to check whether the resource exists.

Do not switch identities or change settings to bypass a denial.

For wrong results, inspect table schemas, numeric types, what each row represents, keys, dependencies and how filters affect related tables. Use **Query / validate** (`query-validate.md`) when the model ID and query access are verified.

If table listing does not support schema-enabled lakehouses, use supported SQL or Delta tools. A storage listing alone does not establish table structure or behavior. Do not disable schemas or reload data as a default fix.

On 409/412 or concurrent file changes, stop writes. Check the current files, their owner and ETags. For transient read failures, honor Retry-After and limit retries. Do not retry a publish this way when its outcome is unknown.

## 4. Propose the smallest fix

Explain which step failed, what stayed unchanged, what is still unknown and the exact proposed action:

- YAML correction: **Create / edit** (`create-edit.md`).
- Necessary publish retry: **Publish** (`publish.md`), with renewed approval.
- Shortcut repair: **Share definitions with shortcuts** (`compose-shortcuts.md`), leaving shared targets unchanged.
- Requested cleanup: **Delete** (`delete.md`), with separate approval for each deletion.

Stop if the cause or supported fix is unclear. Do not edit generated files or models, recreate resources or switch to UI without asking. Restoring old definition files does not roll back the live model; saving them and republishing also need approval.

## 5. Verify and report

If an approved fix ran, repeat the failed check and check metrics that should remain unchanged. Verify the model ID and protected resources. Otherwise report only the diagnosis and proposed fix. Clearly distinguish what still works, what was repaired and what remains unknown.
