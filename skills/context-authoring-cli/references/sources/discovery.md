# Artifact discovery

Use when a distillation on a semantic model names no report or app. Artifact discovery is optional; the user decides whether it runs and which items are used.

- Model only: the proposal asks once, "Look for reports built on this model?", unless the request already asks for sources. With Verified Answers, use them as topic evidence and list artifact discovery as a follow-up in the review; without them, the recommended selection is to look. Neither path authorizes template conversion.
- A supplied report, paginated report, or Fabric app is the source: no search; at most one line may say other reports use the model.
- Skipped, or nothing found: continue with the model alone.

## Reports

```bash
python3 "<skill-dir>/scripts/discover_related_artifacts.py" --workspace-id <ws> --item-id <model> [--api-host "<resolved API host>"]
```

The API host defaults to `api.fabric.microsoft.com`; for any other environment, pass the verified resolved Fabric API host to both discovery commands, never a production fallback. One Get Downstream Relations (beta) call covers every workspace the user can read. `status: fallback` searched only the model's workspace (`scope`); on `error`, relay it: a 401/403 is a gap.

Show each `recommended` report with its `binding`, `workspace`, and `evidence`; `others` in a line each with their reason; `not_visible` as a count of related items the user can't see, never named; and one line saying usage data isn't available without admin rights, so the order rests on lineage and report content. Dashboards, org apps, and composite models are evidence, not sources.

With more than three candidates, check up to ten reports with `GetReportMetadata(reportObjectId=<id>, queries=["{pages: length(ReportMetadata.Pages), visuals: length(ReportMetadata.Pages[].Visuals[]), fields: length(ReportMetadata.Pages[].Visuals[].Bindings.*[][])}"])` and prefer more visuals and fields. To choose between close candidates, read up to five field lists, `ReportMetadata.Pages[].Visuals[].Bindings.*[][].Name` (about 10 KB for a large report), and add greedily the reports that cover model fields the others miss. The user accepts, selects, or stops.

## Fabric apps

Code-first Fabric apps (`AppBackend`) are usually missing from lineage, unlike Power BI org apps (`OrgApp`). In `fabric_apps`, `in_lineage` apps are proven; `candidates` are likely, never proof: apps in the model's or its reports' workspaces first, then name-only matches, whose reason starts "name match only". `status: unavailable` leaves only apps the user names. After the report shortlist, ask once, with N = `by_workspace` and M = `by_name_only`: "Also check Fabric apps? N are in the model's and its reports' workspaces and M match by name only; each check exports one app's code, takes about 40 seconds, needs Contributor, and is often blocked." Only on yes, with comma-separated refs and no spaces:

```bash
python3 "<skill-dir>/scripts/discover_related_artifacts.py" --item-id <model> --check-apps <ref>,<ref> [--api-host "<resolved API host>"]
```

At most ten refs; downloads are deleted. `uses-model` apps go to the Fabric app source; `inconclusive` means the ID appears in the code but no binding was found, or the code could not be analyzed, so open that app's code before relying on it. Report `blocked` and `error` as counts with reasons. Check other apps only when the user names them.

## Rules

- Artifact discovery is not a read: an item becomes evidence only when its source file acquires it.
- Never guess a model from a name: bindings come from relations, a report's `datasetId`, or an app's code.
