# Topic playbook

A topic is Markdown guidance for a family of questions, stored on a semantic model. The target owns resolution and every write; this playbook owns the contract, grounding, drafting, and review.

## Contents

1. Needs from inspection · 2. Target rules · 3. Author · 4. From distillation · 5. Review · 6. Update and delete · 7. Failures

## 1. Needs from inspection

The target guide's topic inventory, plus descriptions, Custom Instructions, and Verified Answers, so topics neither duplicate nor contradict them.

## 2. Target rules

| Target | Storage | Limits | Validation route |
|---|---|---|---|
| Semantic model | One Markdown document per topic through the context REST | The service's returned `usage` limits; never assume limits measured in another environment | None: topics have no validation-only mode. Check the contract, claims, capacity, and duplication yourself; estimated size is not server acceptance |

Topics on a Data Agent are unsupported; its rules go in instructions.

**Dependency answer, including offline plans.** Lead with all three boundaries: no modeling skill is needed for topics or inspecting available selection evidence; schema access and successful DAX do not prove the actual saved Prep for AI selection, and unavailable evidence stays unknown; selection changes are the user's to make in Power BI, not this skill's. Then outline the workflow, never as an unqualified promise that the plugin can verify selection.

**Model-edit handoff.** A request to rename, describe, relate, change, add, replace, or delete a measure or other model object, even mid-flow, stops for a separate `semantic-model-authoring` handoff naming the target model, exact object and write scope, and the downstream impact on report visuals, dependent measures, and other consumers, under its own approval, separate from any context save. If that skill is unavailable, explain the prerequisite without loading or installing it; it is never a prerequisite for topic authoring. After a model change, the user restarts context authoring, which re-grounds and re-validates every candidate.

## 3. Author

**Contract** for create and update:

| Field | Rule |
|---|---|
| `id` | Required for create; `^[a-z0-9][a-z0-9-]*$`, at most 64 characters, the file-name stem; an update can't rename it |
| `body` | Required, nonempty Markdown guidance |
| `title` | Optional short title |
| `summary` | Required by this skill for new topics; a one-line retrieval cue |
| `keywords` | Optional retrieval terms; blank entries are removed |

Never send `artifactId`, `ifMatch`, `force`, `delete`, wrappers, raw front matter, `rawContent`, `eTag`, validity, or size fields. For create, stop if any valid or invalid file occupies the candidate ID or a valid file claims the effective ID.

**Subjects.** Durable, non-obvious rules: choosing measures, business terms, date, filter, and grain choices, exclusions, caveats, preferred analysis methods, and common mistakes. Leave out schema restatement, report layout, volatile numbers, unverified claims, unrelated subjects, and one-question answers better served by a user-configured Verified Answer in Power BI. An exact subject in the request counts; otherwise propose focused subjects (a selection is not save approval).

**Writing.** One subject per topic: if a title needs "and", split it and cross-reference by ID. The summary names the rule or ambiguity in the words people ask with, says when the topic matters, distinguishes it from its neighbors, and doesn't repeat the title. The body gives the primary decision, rules, exceptions, and one common mistake. Include user vocabulary as keywords without stuffing.

**Claim evidence.**

| Claim type | Evidence |
|---|---|
| Model object exists, is absent, or its description | FabricIQ schema grounding; absence requires a complete relevant read |
| Data behavior or completeness | Exact DAX through FabricIQ `ExecuteQuery` |
| Business or organizational rule | Explicit owner confirmation |
| Existing AI behavior | Custom Instructions and Verified Answers inspection |

Remove, qualify, or block unsupported claims; metadata or owner-confirmed definitions need no manufactured DAX. Data-dependent evidence keeps the exact DAX, filters, columns, representative rows, grain, and interpretation. When sources disagree on a rule the model's definitions don't settle (for example Custom Instructions against a report label), ask the owner which is authoritative; only the topic that states that rule waits in a **Needs your input** review, and the rest continue.

**Unavailable evidence stays unknown, including in drafts.** A denied, failed, or incomplete schema read cannot establish that a measure, table, or business concept is present or absent; neither can the model's name or domain. Owner confirmation supports only the stated business rule, so keep such a draft free of unsupported model assertions. Report unavailable schema, Custom Instructions, and Verified Answers checks as limitations.

### Prep for AI selected-object check

Apply to topic creation and updates, including distilled topics, on the complete resulting topic (body, title, summary, and keywords, including unchanged fields in a merged update); not to inspection, deletion, or unchanged re-save.

Ground object identities from the existing `GetSemanticModelSchema` overview and focused queries' actual fields. Schema grounding is not selection evidence: inspect selection entries only when an available response (the schema or another existing supported read API) is verified to identify the user's actual saved Prep for AI selection for this target; otherwise report selection as unknown and use the incomplete-evidence outcome below. Gather it once per resolved model and reuse it across candidates. Never invent endpoints, selection properties, or exclusion semantics, reverse-engineer opaque metadata, add backend work, or bypass a denied read through another route.

Retain the evidence source, model/workspace/environment, read time, completeness and currentness basis, and any source version. Resolve every referenced table, column, and measure to its grounded identity. Full-model existence, hidden flags, successful queries, and omitted summary entries do not by themselves prove inclusion or exclusion.

| Selection evidence for referenced objects | Result |
|---|---|
| Current verified evidence covers all references as selected | Continue remaining checks; this is not save approval |
| At least one reference is confirmed outside the selection | **Needs your input** for that topic; name the object and conflict, and do not present Save |
| No confirmed exclusion, but evidence is unavailable, incomplete, or freshness-unknown | Retain a draft, or use the warning-aware approval below; state the cause and known remedy, or that either is unknown |
| No model-object references | Record **Not applicable: no referenced objects**; claim and quality checks still apply |

Confirmed exclusions take precedence over incomplete evidence for other references; generic approval cannot waive a known conflict. Never silently substitute objects, rewrite the topic, or change Prep for AI state. The user revises the topic or resolves the AI Data Schema selection in Power BI's Prep data for AI experience, then fresh evidence and review follow; AI instructions, AI Data Schema configuration and synonyms, and Verified Answers are user-configured there, not edited by this skill.

**Warning-aware approval.** Incomplete selection evidence alone does not prevent drafting, and can reach **Ready to save** only when every other required gate passes and no referenced object is confirmed excluded; it never covers ungrounded claims, unresolved guidance conflicts, failed or pending authoring permissions, or any other missing gate. Approval must name the exact topic, action, target, and versions and acknowledge the warning; generic Save approval is insufficient. Such a review means the warned-save option is available, not that compatibility was verified or consent granted. Keep held topics separate from ready ones, including warning-bearing ones, so batch approval cannot include a blocked item.

**Selection drift.** Approval binds the reviewed selection basis and any acknowledged warning, which the topic ETag does not version; recheck it before saving through the verified read route when available. Changed references or material evidence or warning changes invalidate only that topic's approval, even with unchanged content versions and ETag: refresh its evidence and review, repeat affected checks, and obtain fresh approval. A newly confirmed exclusion blocks; newly incomplete evidence needs a new warning-aware review; selection still unavailable on the same reviewed basis keeps its warning, without an invented read route or verification claim.

## 4. From distillation

The distillation rules own it; distilled topics pass every gate here.

## 5. Review

The review item is one topic, presented with the approval review's batch and revision rules. Each complete review uses these rows, then one fenced block with the complete resulting or stored body:

| Field | Review content |
|---|---|
| Target and action | Model name and GUID, workspace, environment, action |
| Topic | Exact ID and draft version |
| Title | Exact title or omitted |
| Summary | Exact summary or omitted |
| Keywords | Complete list or omitted |
| Evidence and checks | Claim, quality, capacity, and applicable Prep for AI selected-object outcome; for deletion, stored identity, content, version, and removal impact |
| Changes and preservation | Purpose, the diff for an update, deletion impact or re-save reason; preserved fields and other topics |
| Warnings | Material uncertainty or None; incomplete selection-check cause and known remedy, if applicable; there is no server dry run for topics |
| Save scope | Exact target, ID, action, and draft and stored versions; approval pending, including explicit acknowledgment of an incomplete selection check when applicable |

For an invalid-file deletion, show the available raw content and diagnostics without reconstructing unknown fields.

## 6. Update and delete

- **Update:** read the full valid topic and its ETag. An ambiguous effective ID, a missing or unparseable source, or an unsupported claim blocks; a returned `fileId` that differs from the effective `id` is never PATCHed, deleted, or recreated: ask the owner to reconcile it. Without `fileId`, the effective `id` is the storage identity. The payload is a merge: omitted or null fields keep their values; approved empty strings or `keywords: []` clear optional metadata (warn that removing a summary or keywords weakens retrieval). Review the complete merged topic with its diff and stored version. An update replaces the topic: the count doesn't grow, bytes change by the difference, and the topic is excluded from its own duplicate check.
- **Delete:** read the authored ID, full content or invalid `rawContent` and diagnostics, storage identity (`fileId` if returned, else `id`), removal impact, and ETag. Don't repair invalid content first; a differing returned `fileId` blocks it. Claim checks and execution are Not applicable: deletion. Ordinary save approval never authorizes deletion.

## 7. Failures

Missing required evidence, a confirmed selection exclusion, an occupied ID, capacity, or duplication holds that topic alone in **Needs your input**.
