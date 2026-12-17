# COMMON-CLI: Skill Essentials

Short shared answers most Fabric skill tasks need. For full detail see [COMMON-CLI.md](COMMON-CLI.md).

## Contents

- [Finding Workspaces and Items](#finding-workspaces-and-items)
- [Sign-in and REST](#sign-in-and-rest)
- [SQL Database Connection](#sql-database-connection)

## Finding Workspaces and Items

- Already have a workspace or item ID (from the user, a create response, or an earlier list)? Use it directly, e.g. `GET /v1/workspaces/{id}`. No listing needed.
- Workspace by name: `az rest --method get --resource "https://api.fabric.microsoft.com" --url "https://api.fabric.microsoft.com/v1/workspaces" --query "value[?displayName=='<name>'] | [0].id" -o tsv`. Filter on **`displayName`**: the object has no `name` field, so a `name` filter returns nothing and looks like "not found".
- Item by name in a known workspace: `GET /v1/workspaces/{wsId}/items?type=<ItemType>`, then filter `value[?displayName=='<name>']`.
- Workspace not given: `POST /v1/catalog/search` with body `{"search": "<name>", "filter": "Type eq '<ItemType>'"}`. It returns the item `id` and `hierarchy.workspace.id` in one call (new items can take up to 24 h to appear).
- Several matches: show display name, type and workspace, and ask the user which one they mean.
- List calls return one page. If the name is not found, follow `continuationToken` / `continuationUri` before concluding it does not exist.

## Sign-in and REST

- Use the credential path supported by the execution host. An `az` binary on `PATH` does not mean full Azure CLI sign-in is available.
- **Local terminal with full Azure CLI:** when the task needs live access, check the session with `az account show`. If not signed in and interactive sign-in is allowed, use `az login` (add `--allow-no-subscriptions --tenant <tenantId>` when the account has no Azure subscription).
- **Managed host with an Azure CLI shim:** use the host-provided identity and call `az rest` directly. Do not run `az account show` or `az login`. If authentication fails, report it rather than starting an interactive flow. If the host is unknown, do not assume interactive sign-in is available.
- Every Fabric REST call: `az rest --method <get|post|patch|delete> --resource "https://api.fabric.microsoft.com" --url "https://api.fabric.microsoft.com/v1/<path>" --headers "x-ms-fabric-skill=<this skill's name>"`, plus `--body "@<file>.json"` (write JSON bodies to a file) and `--query "<JMESPath>"` as needed. Never omit `--resource`.
- Use `az account get-access-token` only when a supported client needs it and the host supports token acquisition (including the managed Azure CLI shim). Select the destination audience: Fabric `https://api.fabric.microsoft.com`, OneLake `https://storage.azure.com`, or SQL `https://database.windows.net`. A managed HTTP host may return a placeholder usable only through its proxy. Never print, log, persist, or pass raw token values as command-line arguments.

## SQL Database Connection

Get the server and database with `az rest --method get --resource "https://api.fabric.microsoft.com" --url "https://api.fabric.microsoft.com/v1/workspaces/$WS_ID/sqlDatabases/$ITEM_ID" --query "properties.{server:serverFqdn, database:databaseName}"`, then run `sqlcmd -S <server> -d "<database>" -G -Q "<T-SQL>"` (`-G` uses the `az login` identity; `-i <file>.sql` for a script; `-s "," -W -h -1` for CSV output).
