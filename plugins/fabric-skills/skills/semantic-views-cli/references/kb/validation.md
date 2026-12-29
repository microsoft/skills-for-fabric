# Validation checks

## Contents

- [1. Check all YAML together](#1-check-all-yaml-together)
- [2. Check actual query responses](#2-check-actual-query-responses)
- [3. Replace files without overwriting other edits](#3-replace-files-without-overwriting-other-edits)
- [4. Check dependencies before deleting](#4-check-dependencies-before-deleting)
- [5. Report what completed](#5-report-what-completed)
- [Small failure-path tests (local mocks only)](#small-failure-path-tests-local-mocks-only)


Choose checks for the task: check YAML and saved files before saving or publishing, query responses when querying, and expected values when validating correctness. For a read-only list of saved metrics, use the lightweight inspection and parsing policy in **Inspect** (`../inspect.md`); do not run the authoring checklist just to quote definitions. All checks below remain required for the operations they cover.

Read the relevant section before making changes or reporting success. Do not weaken required checks. If one fails, report it without secrets, stop the affected operation and keep any partial work until recovery is approved.

## 1. Check all YAML together

1. Read every contributing proposed `.yaml` file as text, including shortcut targets. Do not install, download, vendor or hand-write a YAML parser. A YAML parser that the host already provides and that rejects duplicate keys is an optional extra check, not a requirement.
2. Review the text of all files together: the root structure, version and name; **repeated keys within the same mapping** and names that repeat within or across files; consistent descriptions; actual tables and columns; relationship cycles; metric dependencies and size limits. Quote the lines behind each finding.
3. Read saved files and shortcut targets back. Compare their bytes with the checked contents. Check all files together before publishing and repeat if any file changes. Stop on unresolved files, targets or dependencies.
4. Publishing compiles the definitions and is the authoritative syntax check. Treat compile errors, `UnsupportedSemanticViewContent` and skipped-definition warnings as validation failures. After save-only work, report that the YAML has not been validated by the service.

Block saving or publication if a file is unreadable, a repeated key or name was found, or dependency checks are incomplete. Report which check is missing.

## 2. Check actual query responses

For every Execute Queries call:

- Require **`serializerSettings.includeNulls: true`** in the serialized request, not only its template. Reject unknown or misspelled settings before sending.
- Parse the HTTP response directly, or keep its raw bytes and hash privately for later checks. Record the model ID, query and request ID. Do not manually copy rows, invent results or reuse old results as if they were current.
- Check HTTP status and top-level, result and table errors. Require one result, one table and a rows array. Reject partial data or an unexpected response shape. Preserve null, zero and missing values as distinct; reject nonfinite numbers.

For correctness validation, also:

- Before comparing, define expected fields, groups, row count, metric types and allowed numeric differences. Require unique group keys and exactly the expected groups and fields. Reject extra or missing rows/columns and duplicate groups. Match aliases and keys, not row order. For an expected null, require the property to be present with a null value.
- Keep SQL/Delta results separate from model results and compare them in code. SQL expectations must come from actual read-only source queries in this run. User-supplied expected data is valid for tests, but label it as test data rather than independently calculated source results.
- For a deliberately absent measure, verify the exact model/query and a service error naming that measure. An arbitrary HTTP 400, authentication failure or syntax error does not prove expected absence.

An ordinary query does not need predetermined expected groups or source comparisons. Do not label its returned results independently validated.

## 3. Replace files without overwriting other edits

Follow **Source and access** (`source-and-access.md`), section **Replace files safely**. Check the staged bytes before renaming, always rename with the original ETag, and check the destination before publishing. On 409/412, obtain approval for any changed diff. Remove only staging files you created and have approval to remove.

## 4. Check dependencies before deleting

Require explicit scope approval for the folder, generated model, or both after explaining downstream impact. Generic view deletion is not approval for both. A failed current target/content/shortcut read blocks DELETE; correcting a read-only request and completing it is required, not optional. Earlier identity checks and accepted external dependency uncertainty cannot override this gate.

Before deletion, report where you searched: workspaces, lakehouses, reports, agents, shortcuts and list pages. Name anything inaccessible or not discoverable through the available APIs.

A lakehouse shortcut listing finds only its own links. Listing workspace reports does not prove there are no reports or agents elsewhere. No global reverse-dependency API is established here; do not invent one or request broad access as a workaround.

- If approval requires proving that nothing else uses a shared target and you cannot do that, stop and keep it.
- A general cleanup request does not accept an undisclosed risk. Explain any specific gap and obtain separate acceptance. Record the risk and resources to keep; do not claim you checked every dependency.
- Remove approved shortcuts before deleting their parent; never delete through shortcuts. Obtain separate approval for deleting the consuming view/model and shared targets. Report anything kept after partial cleanup and why.
- Creating a test resource yourself does not prove nothing else uses it.

## 5. Report what completed

For read-only work, return the requested results and search/query limits. For changes, report the relevant outcomes separately: saved files, completed publishing, verified model ID, calculation comparisons and each deletion. Say **not published** after drafting or saving only.

Name checks that passed, failed, were skipped or were blocked during this task. Do not report an overall pass with required checks incomplete. State what was approved and which dependencies you could not check. Explain relevant limits of the current validation, such as edge cases absent from the data; do not present them as product restrictions.

Keep API responses, hashes, SQL/DAX and resource IDs privately outside this package. For review, share the whole linked skill package, not just its entry page.

## Small failure-path tests (local mocks only)

Label fixtures as mocks; never send them to live mutation endpoints.

| Test input | Expected result |
|---|---|
| Repeated YAML key or name found in the text review | Report the lines; do not save or publish until the user approves a correction. |
| DAX 200 containing errors or partial data | Fail the response check; never manufacture a passing result. |
| Correctness comparison with duplicate/extra/missing groups or fields | Fail validation even if HTTP succeeded. |
| Returned numeric mismatch, null vs zero, missing vs null | Failed comparison with exact discrepancy. |
| Serialized setting misspelled as `incudeNulls` | Fail before HTTP request. |
| Staged length/hash differs from intended bytes | Do not rename or publish. Keep the original file and report the staging file. |
| Rename returns 412 for changed destination ETag | Stop without overwrite, retry or publication; compare the current files. |
| Dependencies checked only locally; external uses unknown | Keep shared targets and report unchecked dependencies. A general cleanup request does not override this. |

These are expected test results, not a record of tests already passed.
