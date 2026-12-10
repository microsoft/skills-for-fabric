# Semantic-model target guide

The semantic model owns resolution, inspection, and persistence for topics only; the semantic-model API reference holds calls, fields, errors, and the Write probe's body, timing, and failure handling.

An offline create-workflow explanation walks Resolve, Write probe, Inspect, and Save steps 1-4 in order without executing them; the step 2 recheck after approval stays separate from approval.

## Contents

Resolve · Write probe · Inspect · Prepare each approval review · Save steps · Failures

## Resolve

1. Resolve the model's owning workspace GUID, environment, model GUID and name, and the report or app binding when one is supplied. Given names, filter that workspace's semantic models by exact name, never tenant-wide, and stop on missing or ambiguous matches. A report resolves to its model (`ResolveFabricItem`, then `GetReportMetadata`'s `SemanticModel.Id`) and that model's workspace, not necessarily the report's; paginated reports and apps bind through their source files. Use the owning workspace as `{workspaceId}` and the model as `{artifactId}` in the API reference's workspace-qualified context base; report, app, and RDL IDs are evidence.
2. Use the environment the link names. Never guess a host, switch environments, or fall back to production.

## Write probe

For create or update, including distillation, start the API reference's fixed non-writing Write probe as soon as the model and environment are resolved, alongside inspection. Keep proposal and selection gates intact; do not launch another probe when distillation reaches the topic playbook. Unchanged re-save runs it before its review.

**Check the current action on every turn, including later turns.** A create, update, or unchanged re-save review needs a successful probe for this model/environment before approval is requested; reuse an applicable recorded success, and a missing result means **Needs your input**, not readiness. "Do not save yet" or "wait for my approval" on a save review is not draft-only: it withholds persistence consent, not readiness checks. Skip the probe only for an explicitly unsaved draft or another read-only outcome.

Draft-only work ends with complete drafts, evidence, limitations, and an explicit unsaved status. Stop there: no save-approval question, "say the word" invitation, or proposed next save action. Only a later request to save starts the probe.

## Inspect

1. Run the inspection script into the work folder instead of ad hoc topic reads. It reads authored topics in full, all pages, with ETags, `usage` limits, and invalid files, and reuses a snapshot younger than 15 minutes. Do not inventory model templates:

```bash
python3 "<skill-dir>/scripts/inspect_context.py" --model-url "<model or report link>"
```

Reports without a model workspace need `--workspace-id`. Without a link, replace `--model-url` with `--workspace-id "<workspace GUID>" --semantic-model-id "<model GUID>"`. Use `--api-host` for another environment and `--refresh` to force a read. It prints counts, flags, and the snapshot path; open it only as needed. A snapshot is evidence, not current state; saves re-read.
2. Read `GetSemanticModelSchema(artifactId=<model GUID>)` once for the overview with its Custom Instructions and Verified Answers list, then up to five focused JMESPath queries. Custom Instructions or Verified Answers it doesn't return are a review warning, not a blocker. Count valid and invalid stored files in both file counts and byte usage against the returned limits, and check effective IDs and any returned `fileId` collisions; an occupied create ID blocks creation. Per-item authoring does not expand into a model survey or artifact discovery.
3. An inspect request reports authored items, invalid files, usage, and, when asked, served items (`scope=system`), then stops. Report missing or empty stores, missing IDs, invalid documents, served-only entries, denied or unavailable reads, and incomplete pagination separately. A 401/403, route failure, or incomplete read never proves absence, and an empty topic inventory does not establish model contents or the absence of Custom Instructions and Verified Answers. Do not infer feature-switch settings from missing content. Served availability proves neither the active runtime root, selection, nor answer impact.

## Prepare each approval review

Before presenting any action for approval, including deletion and unchanged re-save, read the approval review and generate versions for the current candidates and snapshot; a prior action's review or the current ETag cannot replace them. Write the exact selected candidates and evidence files. For deletion, `deletes.json` is an array of objects, `[{"type":"topic","id":"<selected topic ID>"}]`, not an array of ID strings; the current snapshot supplies the stored content. Then generate their versions:

```bash
python3 "<skill-dir>/scripts/review_units.py" --candidates "<work-folder>/candidates" --snapshot "<snapshot-path>" --evidence "<work-folder>/evidence" --output-path "<work-folder>/review"
```

Use its returned `topic_versions` entries (`id`, `action`, `hash` = draft version, `base` = stored version) directly in the complete review, without a second call to read `units.json`. `new` describes only a create's absent stored item, never its draft version. A manual review is a fallback only after an actual script failure: disclose the missing versions and never use stale files.

## Save steps

| Context type | Review item | Create | Update | Delete | Post-save verification |
|---|---|---|---|---|---|
| Topic | One topic | `POST /topics` | `PATCH /topics/{id}` with `If-Match` | `DELETE /topics/{id}` with `If-Match` | Authored, then `scope=system` |

1. Approval binds each topic's exact content, action, target, draft and stored versions, and applicable selection evidence or warning acknowledgment. Retain the reviewed ETag separately for `If-Match`; it is not the stored version.
2. Immediately before writing, freshly re-read each approved item, the inventory, and capacity, and for creation and updates the Prep for AI selection basis as the topic playbook says; approval never skips this. Drift inside an item, material selection-evidence or warning changes, a newly occupied ID, or changed capacity stops that item for reconciliation and fresh approval; other items continue.
3. Write one item at a time with the API reference's raw contracts; a create sends no `If-Match` and needs HTTP 201, `Location`, and `ETag`, not an MCP `created` flag. Record a receipt (item, draft version, status, ETag) in the work folder so a resumed save skips saved items. A 409 stops; never overwrite or automatically PATCH/DELETE. A 412 means re-read, reconcile, and reapprove; never use a wildcard, force, or omit the precondition.
4. Verify each item authored first (`isValid: true`, no diagnostics, approved fields, binding to the target model, ETag, valid `sizeBytes` and `usage`), then served (`scope=system`). Report authored persistence, `replicated`, and served observation separately; a mismatch or missing served copy is divergence to report, never permission for replay, automatic correction, a direct served write, or a clean-success claim. Deletion needs HTTP 200 with the deleted `id`, authored 404 `ContextDocumentNotFound`, inventory absence, then served absence; a served copy left behind is projection divergence, not a failed delete. Neither persistence nor projection proves runtime selection.

There is no publish step: the service projects authored context.

**Batch tool execution, not approvals.** After exact approval, prefer one bounded tool invocation running steps 2-4, with comparisons and stop conditions encoded locally so a failed gate stops that item before writing; never substitute a newly read ETag for the reviewed `If-Match`. Return to the assistant only when a failure, ambiguity, or client limitation needs reconciliation. Never batch across a pending approval or omit a verification.

## Failures

The API reference's Errors section applies, including reading state after an ambiguous write before any retry. A 403 `InsufficientPrivileges` stops and is reported; 404 `ContextDocumentNotFound` differs from a route failure. Keep status, `errorCode`, diagnostics, and safe correlation IDs. Never fall back to context-authoring MCP, direct OneLake, or another environment. Model-object edits are a separate handoff in the topic playbook; this target writes topics only.
