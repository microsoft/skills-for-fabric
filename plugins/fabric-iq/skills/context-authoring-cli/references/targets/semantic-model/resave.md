# Semantic-model topic re-save

The re-save unchanged content action. The semantic-model target guide's Write probe, review preparation, and save steps still apply.

**Select.** Inventory authored and served topics only; distinguish valid authored topics whose served copy matches from those missing a served copy or with observed served divergence, and report invalid, unreadable, and served-only entries separately. A user may explicitly select a healthy topic for unchanged re-save even when its authored and served copies match; missing or divergent projection is not a prerequisite. Do not invent a repair need or automatically re-save healthy topics. Get an exact selection of topic IDs (never all silently).

**Review.** Run the Write probe before the review, capture full valid authored definitions and ETags, preserve every authored field including historical omissions, and complete the topic playbook's normal evidence gates: re-save is not a validation bypass. Review with action **Re-save unchanged; no intended content changes**, the actual reason (explicit user request, migration, or observed repair need), the stored version basis, the selected scope, and projection limits; inventory acceptance or an earlier create/update approval is not re-save approval.

**Save.** Require separate exact approval, then `PATCH` with the reviewed `If-Match` and run post-save verification. If any content change is needed, switch to the update path with new evidence and approval. A topic whose returned `fileId` differs from its effective ID blocks this path. If projection is known disabled, or a write omits `replicated` in a projection-only migration, stop blind migration until the capability is established and the remaining scope is reapproved.
