# Approval review

Owns the review format, items, and versions for every target and context type; playbooks add their Review tables.

Requests that start at review or approval still read the selected target guide before explaining or performing drift checks and save steps; supplied review evidence and offline simulation do not replace it.

## Readiness labels

Separate ready and held items into batches. Start every review, including each batch, with exactly one label.

- **Ready to save:** every pre-approval gate is complete and consent is the only gate left; the drift check, save, and post-save verification come later and never block. Complete supplied or offline fixture evidence allows a simulated Ready review: say the evidence was supplied, and never claim live validation or writes.
- **Needs your input:** a required pre-approval gate is missing. Never fill the gap with invented results or drafts of unselected candidates, even when asked. Show a short blocker table with the gate order (Find, Read, Choose, Verify names, Draft, Validate, Test-run, Review), mark each missing or blocked item, name the exact missing checks or cases, keep any known draft, ask only for the missing evidence or business decision, and don't propose Save.

The only exceptions, review warnings rather than blockers, are the topic playbook's warning-aware approval for incomplete selection evidence and Custom Instructions or Verified Answers that no route returns. Known exclusions, ungrounded claims, conflicts with guidance actually read, and failed or pending authoring permissions still require **Needs your input**.

## Review items and versions

A review item is what one approval covers; each playbook declares its own. Keep separate candidate folders, snapshots, and review outputs per resolved target; never combine targets in one approval. Before the review, write the candidates to that target's folder (`templates.json` or `topics.json` arrays, or one file per item named `<id>.template.json` or `<id>.topic.json`) and run the review script on it and the snapshot:

```bash
python3 "<skill-dir>/scripts/review_units.py" --candidates <work folder>/candidates --snapshot <snapshot path> --output-path <work folder>/review
```

Keep the documented filenames per revision folder; batch file writes, the review command, and `units.json` extraction in one call where possible.

The script gives each item a draft version (a hash of its canonical JSON) and a stored version (the stored item's hash, or `new`), writes per-item sections to `review.md` and versions to `units.json`, and prints counts and the review version; it stops when it finds no item. Put deletions in `deletes.json` (`[{type, id}]`; the stored item comes from the snapshot), and each item's validation outcomes, result samples, claim evidence, and applicable selection basis/warnings in `--evidence <folder>` as `<type>_<id>.md`, appended to that item's section. Evidence-only changes refresh the affected review and review version, not the draft or stored version. A script failure is not a review blocker: render the review yourself, bind approval to the exact content shown, and say the versions are missing.

Approval binds the exact reviewed content, each item's draft and stored versions, its action, its resolved target, and, for topics, the reviewed selection basis and any acknowledged warning. Any authored-field, action, query, parameter, output, or stored-version change inside an item voids its approval; semantics-preserving server canonicalization, such as whitespace or key order, doesn't. A review version identifies the batch, never replacing per-item versions or exact content. `units.json` records versions, not consent: record which items and versions the user actually approved, including required warning acknowledgments.

On a revision the script rewrites only items whose draft, stored version, or evidence changed; unchanged items keep their versions and any still-valid approval for the same target and action, whatever the aggregate review version. Changed or added items need their own approval; removed and held items are outside the save scope. An unchanged draft version never carries approval across a changed action, target, stored version, or required evidence, and an invalidated approval does not revive when an item returns to an earlier draft version.

The target's composer merges and reports, never silently, changes made outside approved items since your review; preserving such a record as freshly read neither authorizes editing it nor requires reapproving unchanged items because payload bytes changed. Recheck collisions, capacity, and other affected gates; a change inside an approved item still needs reconciliation and fresh approval.

## In chat

- **One to three candidates:** the complete review, with each playbook's table and exact queries or bodies.
- **Four or more:** list every candidate in chat, one line each (ID, the question it answers or rule it states in plain words, parameters and defaults, action, validation outcome), separating ready from held items; then updated items' diffs, the exceptions (warnings, held items, questions for the model owner), and the review version. Complete tables, queries, bodies, and result samples go to `review.md`, linked once confirmed written, kept local (never committed, published, or packaged) and free of credentials and extra raw model data; otherwise show complete inline batches. Bind the list to those exact per-item contents and versions; never regenerate approved content from summaries, summarize only by category, or ask for approval from the file alone. File edits are not consent and need a new reviewed revision.
- **A revision:** show exactly what changed (not only a business summary), which items and approvals are unchanged, and the new review version; complete current items stay in the review file, or inline when asked or when no file is available.
- **Transport details** (calls, retries, status codes) stay internal unless they affect a decision, evidence, or blocker.

One explicit batch approval can cover the unambiguous listed ready items for that target and review version, binding each item's action, versions, and required warning acknowledgments. State the included IDs and held exclusions before asking; an ambiguous response needs clarification. It never includes held items, later revisions, newly added items, or another target.

End every ready review with **Save | Request changes | Show technical details | Not now**, and ask for approval of the listed review items with their versions, the action, the target, and any publish or runtime choice. Render the review before any decision form. Forms are short plain text: never tables, queries, bodies, payloads, or JSON. Never preselect Save. A selection, viewing details, opening the review file, business confirmation, or a dismissed or unanswered form is not approval. An explicit no-save instruction stops persistence even when the review is ready.

## Technical details and drafts

Show technical details shows what was retained: raw JSON, rendered case queries and results, diagnostics, the gate ledger, claim evidence, capacity accounting, ETags, the hashes behind the draft, stored, and review versions (shown only here and in the review file), and payload bytes or paths. It is not a new revision, execution, or approval. **Not now** keeps the snapshot and evidence unsaved and stops save prompting for that turn.
