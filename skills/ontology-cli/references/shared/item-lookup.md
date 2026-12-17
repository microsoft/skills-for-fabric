<!-- Generated from common/COMMON-CLI-skill-essentials.md; do not edit. -->

## Finding Workspaces and Items

- Already have a workspace or item ID (from the user, a create response, or an earlier list)? Use it directly, e.g. `GET /v1/workspaces/{id}`. No listing needed.
- Workspace by name: `az rest --method get --resource "https://api.fabric.microsoft.com" --url "https://api.fabric.microsoft.com/v1/workspaces" --query "value[?displayName=='<name>'] | [0].id" -o tsv`. Filter on **`displayName`**: the object has no `name` field, so a `name` filter returns nothing and looks like "not found".
- Item by name in a known workspace: `GET /v1/workspaces/{wsId}/items?type=<ItemType>`, then filter `value[?displayName=='<name>']`.
- Several matches: show display name, type and workspace, and ask the user which one they mean.
- List calls return one page. If the name is not found, follow `continuationToken` / `continuationUri` before concluding it does not exist.
