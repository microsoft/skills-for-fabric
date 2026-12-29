# Inspect

Find semantic views and explain their saved definitions. This workflow is read-only.

## List views and their metrics

Follow these four steps. Read the referenced sections as needed, rather than loading every guide before starting.

### 1. Find the lakehouse

Use the current authorized account. Extract any workspace or lakehouse ID exactly from the user's link and verify the returned resource. Resolve missing names by listing resources and reading every page. Ask the user to choose if several results match. A semantic view is a lakehouse folder, not a standalone Fabric item.

For sign-in and discovery, see **Source and access** (`kb/source-and-access.md`), sections **Authentication and API routing** and **Discovery and source contracts**.

### 2. List its views

Use the List API in **List and publish APIs** (`kb/publication.md`), section **List**. Read every page, check the service origin before following a continuation URL, and include `beta=true` exactly once per feature request. The result gives view names, not model IDs or publication status.

If the API is unavailable, try the supported read-only folder listing in **Source and access** (`kb/source-and-access.md`). Report access errors rather than an empty list. For a names-only request, return the names and where you searched, then stop.

### 3. Read local and shared definitions

Read every contributing `.yaml` file in each requested view, including subfolders and shared files reached through shortcuts. List shortcuts once per lakehouse and follow **Sharing definitions with shortcuts** (`kb/shortcuts.md`), section **Find and read all contributing definitions**. A directory entry does not prove a shortcut is empty.

Use **Source and access** (`kb/source-and-access.md`), section **Build listing and file URLs correctly**, for the listing request and its expected result. Keep the verified IDs and returned DFS endpoints. Batch independent reads, reuse retrieved content, and keep tokens only in memory. Separate shell calls may not retain variables. Re-read files only after an error, a known change or a request for fresh data.

Use an existing YAML parser that rejects duplicate keys if available. Otherwise, quote the relevant source blocks and say structured YAML validation was not performed. Do not install a parser or configure an environment just to describe saved definitions. For syntax questions, see **YAML definitions** (`kb/yaml-definitions.md`). Parsing does not prove calculations are correct.

If a read fails, check the request before retrying. Report the specific blocker if it still fails. If any contributing file or shortcut target remains unreadable, report an incomplete definition—not an empty folder or a missing metric. Do not repair, copy or publish definitions to complete inspection.

### 4. Return what the user asked for

For each view, show each metric's name, short explanation, exact saved expression and language. Preserve identifiers, filters and calculation logic; do not reconstruct formulas from descriptions. Show every declared dialect, using code blocks for multiline expressions. If an expression is missing, say so rather than inventing one.

Name the file each expression comes from. For shared files, show both their location inside the view and their target source. Separate local and shared metrics when useful. For a full definition request, also explain dataset names and physical sources, relationship endpoints, join columns and declared properties.

Confirm that all required files and listing pages were read before calling the answer complete. Say what could not be checked. These are saved definitions, not verified published measures; non-DAX definitions may be skipped during publication.

Stop here unless the user requested publication checks or query results. A follow-up about a missing metric still needs all local and shared definitions: absence from one file does not justify copying a shared metric into it.

## Check publication only when requested

Follow **Find the model and check publishing** (`kb/state.md`). Check saved definitions, generated files and the model separately. Prefer a checked publish response to identify the model; otherwise verify the ID from generated metadata or a feature-provided link against the actual SemanticModel item.

Never select a model by display name alone. Metadata and compiled TMDL do not prove the model works or includes the latest changes. A denied read does not mean unpublished.

For requested model queries, continue with **Query / validate** (`query-validate.md`) using the verified model ID. For reported failures, use **Diagnose** (`diagnose.md`). Do not scan table data, assess publication eligibility or perform authoring checks merely to list saved metrics. None of these read-only tasks authorizes changes.
