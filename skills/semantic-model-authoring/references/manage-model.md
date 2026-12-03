# Manage a model

These operations act on shared resources and might not be possible to undo. Each operation below follows the same pattern: check first, do it once, verify the result.

**Uses:** `kb/pbip.md` for project files; `kb/service-apis.md`, API endpoints and audiences plus the relevant API catalog, for service operations not exposed by modeling tools. Tool selection is defined in the Tools section of SKILL.md.

## Checklist

```
- [ ] 1. Check first
- [ ] 2. Do
- [ ] 3. Verify
- [ ] 4. Report
```

## Deploy to a Fabric workspace

**Check first.** If a model with that name already exists and the user asked for a new one, stop and ask whether to update it or use another name, unless the user explicitly instructed you to replace or delete that exact model in that workspace. Never delete a model merely to work around an error. If nothing can deploy, stop and tell the user (for example: publish from Power BI Desktop).

**Do.** Create or deploy the model once using the selected tool and agreed creation approach. For a PBIP project, publish its `<Name>.SemanticModel` folder as a semantic model item. Wait for the operation to complete before verification. On a timeout or an unclear result, check the workspace and operation status before retrying; do not create another model merely to check whether the first deployment succeeded.

If a new model must be built completely before a single deployment, prepare its complete definition offline first. Don't create throwaway probe models or treat live incremental edits as offline authoring.

**Create through the API.** The Create Semantic Model API supports a supplied TMDL/TMSL definition, a Direct Lake model generated from OneLake tables, or an empty model without a definition. Choose the approach that fits the requested outcome; use `kb/service-apis.md` (Create semantic model) for payloads, permissions and completion handling. An intentional empty starting model is valid; a throwaway model for workspace discovery is not.

**Verify.** Resolve the deployed service item by ID and confirm its workspace and requested display name. If the requested deliverable is an empty model, confirm its empty state and mark binding/data checks not applicable. Otherwise, inspect its source bindings and, where required within the agreed deployment scope, follow [Bind existing Fabric connections](#bind-existing-fabric-connections) before refreshing. Preserve intentional SSO bindings. Connect to that exact model and check its tables and measures, refresh or frame it and run a query. An item appearing in the workspace list alone does not prove a populated model is ready for use.

After a delete/recreate, the modeling connector can temporarily report duplicate names even when the service inventory confirms one exact item ID. Don't recreate the item or repeatedly reconnect to clear that cache. For bounded verification, use that item's ID with the supported [refresh API](https://learn.microsoft.com/rest/api/power-bi/datasets/refresh-dataset-in-group) and [Execute Queries API](https://learn.microsoft.com/rest/api/power-bi/datasets/execute-queries-in-group), if authorized. The latter supports ordinary DAX data checks, not INFO/DMV metadata queries; inspect persisted metadata through the definition API instead. Check response errors even on HTTP 200. Report the connector limitation or any blocked checks; permission and credential errors still require stopping.

## Refresh

**Check first.** Refresh needs a live model in Desktop or Fabric. For local PBIP/TMDL files, load or reload them in Desktop; deploy to Fabric only when requested. Metadata-only changes (measures, descriptions, formats) don't need a data refresh; a new or changed column, table or partition does. Respect existing incremental refresh policies and schedules.

**Do.** Import refresh reloads data from the source. Direct Lake refresh is framing: it points to the latest Delta versions, and a new Direct Lake model needs it before it returns data. In Fabric, reuse the resolved workspace and model IDs, and capture the refresh request or operation ID for polling; do not resolve the same names again.

**Verify.** An accepted refresh request is not a completed refresh. Poll the returned request or operation ID before querying refreshed tables. Match the requested refresh by ID and display its actual status and timestamps. For a completed refresh with an `endTime`, calculate its duration using the captured start and end time. On credential or gateway errors, stop the refresh and report the error. A missing binding can be resolved through the connection workflow below when authorized. Don't blindly retry, create credentials, or change identity to work around an error.

Once the requested refresh and history checks succeed, report from the collected evidence; do not rediscover the target or reread unchanged references.

## Bind existing Fabric connections

**Check first.** Binding, automatic/SSO selection and unbinding are service operations on a deployed Fabric semantic model, not local PBIP edits. Resolve the exact workspace, model and requested mode. Explain any disconnection or identity/access change before proceeding within the approved scope. Select tools using the Tools section of SKILL.md, including its Service API calls prerequisites for REST. Read the "Connection binding" section of `kb/service-apis.md`.

**Do.**

1. List the model's item connections to identify the exact source references and current bindings.
2. For explicit binding, list accessible connections. Prefer exact type/path matches; otherwise allow only a single trailing URL-path slash difference. Preserve correct bindings unless a change was requested. Reuse one eligible match; for multiple matches, ask using names and IDs. Report missing matches; do not create connections or match by similar names. Skip connection lookup for automatic binding and unbinding.
3. Execute one bind request per approved source reference, using its exact details and the fields required by the chosen mode in the contract. Do not change the model definition to perform a service binding.

**Verify.** Re-list item connections after each write and confirm the requested mode and connection ID where applicable. For unbinding, verify the source is disconnected (`None`); do not refresh or require a successful data query as proof. For explicit or automatic binding, run the authorized refresh/framing or live query check. Report binding verification separately from credential/data validation, including partial success or checks not run. If no suitable tool or authenticated CLI is available, direct the user to the semantic model's **Settings > Gateway and cloud connections** and identify the source and requested binding action.

## Inspect model access

This is read-only. Distinguish the dataset's user-access list and permission levels from RLS/OLS role definitions and memberships. Use the supported Power BI service user-access operation, through a tool or authenticated REST call; DAX INFO functions and model security-role metadata cannot substitute for the service access list. Resolve the requested workspace and model once, return the actual principals and permission levels, and do not add, remove or change access.

## Export to a PBIP project

**Check first.** Use the folder and name the user gave. Otherwise pick a new folder, say which, and never overwrite an existing project.

**Do.**

1. Save the model's TMDL to `<Name>.SemanticModel/definition/` with the tools' export or save operation.
2. Create the missing project files. A TMDL folder alone doesn't open in Desktop: it needs a report that points to it. Copy the files from an existing project when there is one; otherwise use the "Empty report for a model" section in `kb/pbip.md`. If the report tools or report skills are available, they can create the report instead.

**Verify.** Run the checks listed in the "Empty report for a model" section in `kb/pbip.md`.

## Change data sources

**Check first.** Read the current state before changing it. Match connections on type, server and database, not a partial name. Explain access implications before changing permissions or switching between single sign-on and fixed identities: access to the model doesn't grant access to its sources, and vice versa.

**Do.**

- **In the model** (through `modify-model.md`): source parameters, shared expressions, partition queries.
- **Connection binding in Fabric:** follow [Bind existing Fabric connections](#bind-existing-fabric-connections). Changing source parameters or expressions is a separate model change; rediscover the effective source references afterward rather than binding a stale path.
- **Other service settings:** credentials, workspace and model permissions, role membership, refresh schedules, endorsement and sensitivity labels. Use supported tools or the documented REST operation in `kb/service-apis.md`; if unavailable, tell the user where to configure it. Reusing a connection does not authorize creating credentials or changing its access permissions.

**Verify.** After a source change, refresh and compare row counts with the previous refresh. After an access change, confirm with the user that the intended people can, and others can't, reach the model.

## Report

Use the report template in the Definition of done in SKILL.md. Its Persisted check and "Where it lives" line matter most here; report only the checks you actually ran.
