<!-- Generated from common/COMMON-CLI-skill-essentials.md; do not edit. -->

## Sign-in and REST

- Use the credential path supported by the execution host. An `az` binary on `PATH` does not mean full Azure CLI sign-in is available.
- **Local terminal with full Azure CLI:** when the task needs live access, check the session with `az account show`. If not signed in and interactive sign-in is allowed, use `az login` (add `--allow-no-subscriptions --tenant <tenantId>` when the account has no Azure subscription).
- **Managed host with an Azure CLI shim:** use the host-provided identity and call `az rest` directly. Do not run `az account show` or `az login`. If authentication fails, report it rather than starting an interactive flow. If the host is unknown, do not assume interactive sign-in is available.
- Every Fabric REST call: `az rest --method <get|post|patch|delete> --resource "https://api.fabric.microsoft.com" --url "https://api.fabric.microsoft.com/v1/<path>" --headers "x-ms-fabric-skill=<this skill's name>"`, plus `--body "@<file>.json"` (write JSON bodies to a file) and `--query "<JMESPath>"` as needed. Never omit `--resource`.
- Use `az account get-access-token` only when a supported client needs it and the host supports token acquisition (including the managed Azure CLI shim). Select the destination audience: Fabric `https://api.fabric.microsoft.com`, OneLake `https://storage.azure.com`, or SQL `https://database.windows.net`. A managed HTTP host may return a placeholder usable only through its proxy. Never print, log, persist, or pass raw token values as command-line arguments.
