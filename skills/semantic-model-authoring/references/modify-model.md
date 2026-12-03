# Modify a model

Change what was asked, fit it into the model as if it had always been there, and prove that nothing else moved. Anything high-impact waits for the user's agreement.

**Uses:** `kb/modeling-standards.md`, only the sections for the objects you touch; `kb/dax.md`, Standards for DAX edits, Context for context-sensitive logic and DAX Queries for validation queries; `kb/tmdl.md` when editing TMDL; `test-model.md` for the affected objects and dependencies.

## Checklist

```
- [ ] 1. Locate the target
- [ ] 2. Learn the neighborhood
- [ ] 3. Check for existing work
- [ ] 4. Capture a baseline
- [ ] 5. Plan the change set
- [ ] 6. Apply
- [ ] 7. Test
```

## 1. Locate the target

Use the authoring mode selected in SKILL.md: connect to the right model, open the right PBIP folder, or retrieve the published Fabric model's definition through the definition update flow in `kb/service-apis.md`. A Desktop model with neither suitable modeling tools nor a PBIP/TMDL folder must stop here. If several models or tables could match, confirm before writing. If the model is a PBIP folder, edit the folder even when Desktop has it open; Desktop only sees the changes after a reload (see the "Edit a project open in Desktop" section in `kb/pbip.md`).

## 2. Learn the neighborhood

Look at the objects you'll touch, what they reference and what references them, the storage mode and compatibility level, and the conventions around them: naming, measure placement, folders, format strings and description style. For a measure edit, inspect the target measure, its home table and relevant dependencies, not every object in the model. Reuse this evidence when it is already available. Expand the inspection when dependencies or risk warrant it, even for a single object.

## 3. Check for existing work

Look for a measure, column or field parameter that already does this. Reuse or extend it instead of adding a near-duplicate.

## 4. Capture a baseline

For changes that can affect results, run the affected existing measures at the total and by a relevant dimension, and keep the results (see `test-model.md`). A new measure has no previous result: select an independent reference instead, and baseline existing measures only if the change can affect them. For description or display-folder edits, capture the original metadata and expression; numerical baselines are unnecessary when calculation behavior is unchanged. Without a live model, preserve the original definitions and prepare baseline queries for later execution against the original version.

## 5. Plan the change set

Order the changes by dependency: partitions and columns, relationships, measures, then metadata. Check the plan against the [Gotchas](#gotchas). Performance-motivated rewrites go through `optimize-performance.md` instead, so speed and equivalence are measured, not assumed.

For naming-only work, build one inventory of the in-scope names and an old-to-new mapping. Check collisions and dependencies before writing; put container renames before calls that address their children using the new names. Reuse this inventory throughout the change.

**Stop for approval** on the changes listed under "Confirm irreversible or far-reaching changes" in SKILL.md, and on any business definition the model doesn't have yet.

## 6. Apply

Apply only the requested change set in one batch where the tools allow it, sending complete definitions for operations that replace the whole object. Preserve a measure's home table and unrelated metadata; apply the requested format and an accurate description following the model's conventions. Read back the saved definition, including expression, format and available error state for measures. A successful write alone is not verification.

For naming-only work, wait for each rename to succeed before issuing calls that depend on its new name; do not run dependent renames in parallel. Batch independent renames when supported. Preserve non-name properties, including calculation logic, formats, descriptions, lineage tags and source definitions; change references only as required by the renames. Read back the affected objects to verify the mapping, dependency references and preserved properties.

## 7. Test

Use the applicable layers in `test-model.md` to test the new behavior, then rerun the relevant baseline to show that unrelated results didn't change. A live measure edit needs bounded queries with an independent expected result, not just a successful save; report the actual values. Rerun the baseline even when you only touched a relationship: a different filter path can silently change totals. For offline edits, perform the available structural and metadata checks and report runtime checks as not run; do not deploy merely to claim validation. If anything differs that the request doesn't explain, find the cause, fix it and return to the start of this step.

## Gotchas

- **Renames and deletes.** Inside the model, find every dependent measure, calculated column, calculation item, relationship, sort-by column, hierarchy, role filter, field parameter and perspective, and update or report them. Outside the model you usually can't see what uses the name: say so, and in a PBIP project search the report folders for the old name.
- **Storage mode.** Check the source supports the target mode first (DirectQuery needs a foldable source: not files, web sources or non-foldable steps) and explain the impact. If it can't be done, leave the model unchanged and list the alternatives: scheduled or incremental refresh, moving the data to a DirectQuery-capable source, or Direct Lake on Fabric.
- **Data types.** Changing a type can change results (rounding, truncation) and break relationships. Check the source precision and every relationship and measure that uses the column.
- **Calculation groups.** A new item or a precedence change affects every measure in scope. Test a representative set of measures, including ones that shouldn't be transformed, and check format strings.
- **Field parameters.** An edit rewrites the whole field list, so build the complete new ordered set and keep the parameter's columns and metadata unchanged (see the "Reusable logic" section in `kb/modeling-standards.md`). A renamed parameter breaks report slicers bound to it.
- **Security roles.** Changing a filter changes who sees what. Test each affected role with impersonation, including a user who should see nothing. Assigning members is done in the Power BI service, not in the model.
