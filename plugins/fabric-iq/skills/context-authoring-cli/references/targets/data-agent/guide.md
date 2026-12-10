# Data Agent target guide

The Data Agent owns the save steps and its staging settings, which hold its templates. Agent instructions, data source instructions and descriptions, and example queries are evidence, read but not authored here. The Data Agent API reference holds call details.

For unsupported description/instruction writes, do not infer a handoff from the source technology: model-editing or SQL execution support does not cover Data Agent configuration. Descriptions on the agent's selected tables and columns are agent configuration, not the Warehouse or OneLake item's own metadata; source-item curation is a separate target and task, not a substitute. Name another owner only when its documented scope covers the requested target and operation.

## Resolve

1. From the supplied `https://{portal_host}/groups/{workspace_id}/aiskills/{data_agent_id}` link, take the workspace and agent IDs. `app.fabric.microsoft.com`, `www.fabric.microsoft.com`, `app.powerbi.com` and `www.powerbi.com` map to `api.fabric.microsoft.com`; a named `{name}.fabric.microsoft.com` or `{name}.powerbi.com` environment maps to `{name}api.fabric.microsoft.com`. Pass a verified `--api-host` to both helpers for any environment outside their built-in names. Keep that API host for staging reads, save, publish, published reads and runtime calls; never guess hosts, switch environments, or fall back to production after a failure.
2. Identities: agent workspace, ID, and name; each data source's ID, kind, item GUID, source workspace, readiness, and execution identity. Never substitute the agent's workspace for a cross-workspace source. `data_sources[].artifact_id` is the bound item GUID; a Lakehouse's SQL endpoint ID is the execution identity, not `artifact_id`. When the data source lacks it, read the Lakehouse in its own workspace for `properties.sqlEndpointProperties` (`id`, `connectionString`, `provisioningStatus`); a non-success status blocks live execution and saving, so keep a static draft.

## Inspect

1. Run the inspection script into the work folder; it reads staging settings and data sources once and reuses a snapshot younger than 15 minutes:

```bash
python3 "<skill-dir>/scripts/inspect_context.py" --data-agent-url "<agent link>" [--api-host "<resolved API host>"] [--elements]
```

`--elements` also reads each SQL data source's selected tables and columns, only when a template needs that selection metadata. `--refresh` forces a new read. After a save or publish, verify with a fresh service read, not this cached snapshot.
2. The snapshot holds `aiInstructions`, `experimental.blueprints`, legacy `experimental.templates`, unrelated `experimental` siblings, data sources with instructions and descriptions, and example queries, which count as existing coverage. Empty instructions, descriptions, or example lists are valid; don't probe again. The element tree is selection metadata, not live schema. An absent `blueprints` collection within an existing `experimental` object permits a first create. A missing `experimental` object, including a fresh agent returning only `{"aiInstructions":null}`, is an availability prerequisite that source readiness and save approval do not remove: retain an unsaved draft and report the blocker to the service owner. Never initialize `experimental`, enable undocumented feature flags, send a validate-only PATCH, or publish to work around it.
3. An inspect request reports this and stops.

## Save steps

The composer writes approved templates with one atomic `PATCH staging/settings`, which always saves, even with `?validateOnly=true`: never send it as a probe or before approval. A failed request saves no passing sibling; read before retrying an ambiguous response. Send the composer's exact UTF-8 bytes (`az rest --body @payload.json`), never re-serialized text. Workflow explanations distinguish agent/source identities and local replay receipts from fresh service receipts (`sourceHash`, `parameterRouteHash`), and include `If-Match` when an ETag is available.

**Stop at review until approval, including offline/local work.** A review request authorizes the candidates and review, not an approved plan or composed payload: wait for exact approval before creating `approved.json` or invoking `compose_data_agent_settings.py`. Synthetic fixtures, local examples and omitting `--save` do not supply consent, and approval of a local simulation authorizes only that local composition, never a Fabric save or publish.

1. A changed or deleted record whose `source`, as read, doesn't parse is unsupported: stop before review and report its ID; don't run code to check. Review with the approval review and the template playbook's Review section. Run `review_units.py --candidates <candidate files or folder> --snapshot <inspect snapshot.json> --output-path <review folder>` to produce `review.md` and `units.json`. Candidates are `templates.json` (an array of complete blueprints) or one `<id>.template.json` per item; `--help` lists every input. Its `--snapshot` takes the full inspection envelope, `{"target":"data-agent","settings":<reviewed settings object>,"datasources":[...]}`: `target` is the literal discriminator string, not an object of IDs, and raw settings alone are not a review snapshot. After exact approval, build `approved.json` from the [approved-plan contract](#approved-plan-file) and the resolved target, never including unapproved, held, or revised items.
2. Immediately before writing, re-read staging settings. Drift inside an approved item voids its approval; the composer merges and reports changes elsewhere. A 412 or changed ETag stops the write for a fresh read and merge, with fresh approval if an approved item changed. Persistent drift on an unchanged draft: re-read, merge the other change into it, then review again. Do not promise server-enforced ETag protection without a returned ETag and demonstrated conditional-write enforcement; the immediate read, per-item checks and post-save verification still apply.
3. The composer merges every approved template change into the fresh read and makes one write. It preserves every unrelated `experimental` sibling, every unrelated blueprint, legacy `experimental.templates`, and the agent instructions unchanged; each changed record's `source` is the complete `query_blueprint` as a JSON string (an array of raw blueprints is rejected); an updated record keeps its `id` and drops that record's old service fields (`sourceHash`, `parameterRouteHash`, compiler, grammar, AST, validation, timestamps) so the service restamps them; untouched records go back exactly as read; deletions filter approved IDs out of the collection. It writes UTF-8 bytes without BOM and their hash:

```bash
python3 "<skill-dir>/scripts/compose_data_agent_settings.py" --settings <fresh settings.json> --approved <operation folder>/approved.json --review-settings <review-settings.json> --output-path <operation folder>/payload.json [--save --data-agent-url "<agent link>" --api-host "<resolved API host>"]
```

   `--review-settings` is a JSON file holding the review snapshot's **settings object** (`snapshot.settings`), not the full snapshot; `--settings` is a fresh staging-settings read; `--output-path` is a **payload file**, not a directory, in a new operation folder so unrelated saves don't share receipts. Without `--save` it only composes locally; add `--save --data-agent-url` only after exact approval. Then it re-reads settings right before writing once, sends the read's ETag as `If-Match` when present, stops on 412 as in step 2, and keeps a receipt only after clean post-save verification.
   Both helpers print one compact JSON object (`status`: `ok`, `warnings`, or `stopped`) and exit 0, 3, or 1; a stopped compose writes no payload, and a stopped save's payload never authorizes a retry. These commands and contracts are the complete interface: don't open helper source.
   A receipt binds the resolved target, exact approved plan and original payload. Repeating that save verifies fresh state against the pre-write snapshot, then returns `already (receipt)` without another PATCH, warning (exit 3) about templates or `experimental` keys added since. A receipt never overrides drift. Older receipts without the target and approved-plan fields cannot establish replay safety; inspect current state and obtain update or re-save approval instead of repeating a create.
4. Run post-save verification: preserved siblings and records, approved additions, replacements, and deletions, exact source strings, `id`, `toolName`, `sourceHash`, `parameterRouteHash`, receipts, and timestamps. Added or replaced templates must reach `state: valid` (the composer waits while `validating`); otherwise report the `validationError` as a failed save. Lost or drifted content is restored from the pre-write snapshot only after separate approval, and nothing is published.

### Approved plan file

The composer accepts `blueprints.upsert` for creates/updates and `blueprints.delete` for removals, not a raw blueprint or top-level `upserts`/`deletes`. Each upsert is `{ "base": "<actual units[].base>", "blueprint": <exact approved full blueprint object> }`; each deletion is `{ "id": "<approved blueprint id>", "base": "<actual units[].base>" }`. Omit unused collections; include only explicitly approved current per-item versions.

Match each item to exactly one `units.json` row by `type: template` and exact `id`; its `action`, `hash` (draft version), `base` (stored version), evidence and review revision must match the approval. Use `base: "new"` only for an approved `create`; an `update`, `delete`, or explicitly approved `unchanged-from-stored` re-save copies its actual stored `base`. Unchanged content does not authorize a re-save: it needs exact approval and the same drift checks before the record is replaced and fresh service receipts requested. Never fabricate a base, substitute the draft `hash` for it, or refresh versions to bypass drift; changed content or evidence needs a rebuilt review and new approval.

Minimal Python example, **only after the matching current item is explicitly approved**. `approved.template.json` holds that exact complete blueprint, unchanged from the reviewed candidate; for an approved deletion, set `approved_id` instead and leave `blueprint` as `None`:

```python
import json, pathlib
units = json.loads(pathlib.Path("review/units.json").read_text(encoding="utf-8"))["units"]
blueprint = json.loads(pathlib.Path("approved.template.json").read_text(encoding="utf-8"))  # None for a deletion
approved_id = blueprint["id"] if blueprint else "<exact approved blueprint id>"
unit = [u for u in units if u["type"] == "template" and u["id"] == approved_id]
if blueprint:
    if len(unit) != 1 or unit[0]["action"] not in ("create", "update", "unchanged-from-stored"):
        raise SystemExit("No matching reviewed create/update/re-save.")
    plan = {"blueprints": {"upsert": [{"base": unit[0]["base"], "blueprint": blueprint}]}}
else:
    if len(unit) != 1 or unit[0]["action"] != "delete":
        raise SystemExit("No matching reviewed deletion.")
    plan = {"blueprints": {"delete": [{"id": approved_id, "base": unit[0]["base"]}]}}
pathlib.Path("operation-01/approved.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
```

Create each new operation folder before writing its plan. These local examples neither grant approval nor mutate the target; the exact approved `--data-agent-url` binds the reviewed target when saving.

## Publish and runtime

Publish and runtime verification are separate approvals, proposed last, after post-save verification; the publish and runtime file owns them.

## Failures

The template playbook's Failures section applies; auth or permission denials are reported blockers with drafts unsaved.
