# Connection Management via CLI

Operational guide for the **full Fabric data source connection lifecycle** — discover, create, list, find, inspect, test, and bind to dataflows — using `az rest` against the Fabric REST API. Pairs with the existing **bind connection to dataflow** workflows under [authoring-cli-quickref.md § Connection Binding Quick Patterns](authoring-cli-quickref.md#connection-binding-quick-patterns) and connection discovery/validation under [authoring-cli-quickref.md § Connection Discovery and Validation](authoring-cli-quickref.md#connection-discovery-and-validation).

> **Scope.** This reference covers `GET /v1/connections`, `GET /v1/connections/{id}`, `GET /v1/connections/supportedConnectionTypes`, `POST /v1/connections`, `POST /v1/connections/{id}/testConnection`, and the discover → inspect → create → bind → test → refresh flow needed when a Dataflow Gen2 references a connection that does not yet exist. Sharing, role assignments, `PATCH`, and `DELETE` of connections are related lifecycle tasks but are **out of scope** here.
>
> **API-only.** Every step uses `az rest` against the Fabric REST API. Portal/UI-driven connection creation (Fabric portal "New connection" dialog, OAuth2 browser consent flows) is out of scope — this reference targets headless, scriptable, CI-friendly automation.

> **Authoritative API spec.** All schemas, field names, defaults, and credential shapes in this document are taken from Microsoft Learn:
> - [List Connections](https://learn.microsoft.com/en-us/rest/api/fabric/core/connections/list-connections)
> - [Get Connection](https://learn.microsoft.com/en-us/rest/api/fabric/core/connections/get-connection)
> - [List Supported Connection Types](https://learn.microsoft.com/en-us/rest/api/fabric/core/connections/list-supported-connection-types)
> - [Create Connection](https://learn.microsoft.com/en-us/rest/api/fabric/core/connections/create-connection)
> - [Test Connection](https://learn.microsoft.com/en-us/rest/api/fabric/core/connections/test-connection)

## Table of Contents

| Section | Why |
|---|---|
| [Decision Tree](#decision-tree) | When to call which API in what order |
| [Required Permissions](#required-permissions) | Scopes for read / create / gateway operations |
| [Concept Model](#concept-model) | The type system underlying every connection: `connectivityType`, `credentialType`, encryption, privacy |
| [Step 1 — List Supported Connection Types](#step-1--list-supported-connection-types) | Always call this **before** create, never guess parameters |
| [Step 2 — Create Connection (Cloud)](#step-2--create-connection-cloud) | `POST /v1/connections` for `ShareableCloud` |
| [Credential Type Schemas](#credential-type-schemas) | Schema-accurate body shapes per credential type |
| [Connection Type Examples](#connection-type-examples) | SQL, AzureBlobs, Web, Lakehouse, Warehouse — examples only |
| [Step 3 — Verify and Get the Connection ID](#step-3--verify-and-get-the-connection-id) | `GET /v1/connections/{id}` to inspect; list+filter for discovery |
| [Step 3b — Test the Connection (optional)](#step-3b--test-the-connection-optional) | `POST /v1/connections/{id}/testConnection` LRO pre-bind sanity check |
| [Step 4 — Bind to Dataflow and Refresh](#step-4--bind-to-dataflow-and-refresh) | Hand-off to existing bind workflow + post-save verification |
| [Connection ID Format Cheat Sheet](#connection-id-format-cheat-sheet) | REST `id` vs `queryMetadata` composite vs plain `DatasourceId` |
| [Operational Pitfalls](#operational-pitfalls) | Re-bind-after-save; multi-source; AllowCombine; Lakehouse consolidation |
| [Gateways (Appendix)](#gateways-appendix) | List gateways; VNet create; on-prem caveat |
| [Troubleshooting](#troubleshooting) | DuplicateConnectionName, Invalid*, IncorrectCredentials |
| [Out of Scope](#out-of-scope) | Sharing, PATCH, DELETE, OAuth2 create, on-prem encrypted credentials |

## Decision Tree

```
Need a connection for a dataflow?
│
├─► (1) GET /v1/connections — list and filter by displayName / path / connectionDetails.type
│       │
│       ├─ FOUND → (1a) GET /v1/connections/{id}
│       │           Inspect connectivityType, connectionDetails.type, credentialDetails, gatewayId.
│       │           │
│       │           ├─ Matches required source + network path → reuse. Take `id`, skip to (4).
│       │           └─ Wrong type / wrong network path / wrong credentials → create a new one.
│       │
│       └─ NOT FOUND → continue.
│
├─► (2) GET /v1/connections/supportedConnectionTypes
│       (filter to the type you need; capture parameter names + supported credential types)
│
├─► (3) POST /v1/connections
│       (use a `connectivityType` matching the network path: ShareableCloud / OnPremisesGateway / VirtualNetworkGateway)
│       Capture `id` from the 201 response.
│
├─► (3b) POST /v1/connections/{id}/testConnection   (optional)
│       LRO. Sanity-check credentials/network before binding. Skip for connection types where
│       `skipTestConnection` was used at create time or `supportsSkipTestConnection: false`.
│
├─► (4) Bind it to the dataflow definition (`queryMetadata.json connections[]`) + `updateDefinition`,
│
└─► (5) Verify `connections[]` survived the save and trigger refresh.
```

> **Why list-types-before-create?** Each connection type (`SQL`, `AzureBlobs`, `Lakehouse`, `Warehouse`, `Web`, `Dataverse`, …) has a different set of required parameters and supports a different set of credential types. The same connection type may also expose multiple `creationMethod` variants (e.g., several for `Web`). Step 2 below covers the exact endpoint.

## Required Permissions

Delegated scopes (or service-principal equivalents):

| Scope | Needed for |
|---|---|
| `Connection.Read.All` | `GET /v1/connections`, `GET /v1/connections/supportedConnectionTypes` |
| `Connection.ReadWrite.All` | `POST /v1/connections` (create) |
| `Gateway.Read.All` | `GET /v1/gateways` |
| `Gateway.ReadWrite.All` | `POST /v1/gateways` (VNet gateway only — see [appendix](#gateways-appendix)) |

Additional caller requirements:
- **Service principals creating connections** require Fabric tenant admin enablement: see [*Service principals can create workspaces, connections, and deployment pipelines*](https://learn.microsoft.com/en-us/fabric/admin/service-admin-portal-developer#service-principals-can-create-workspaces-connections-and-deployment-pipelines).
- **Gateway connections** require the caller to have permission on the target gateway.

**Connections API returns `401` with a OneLake token:** `/v1/connections` is on the Fabric control plane. Request `https://api.fabric.microsoft.com/.default` for this API and `https://storage.azure.com/.default` for OneLake DFS. The tokens have different audiences and are not interchangeable. The Fabric token also needs the connection permissions above.

For `az login` recipes, see **Authentication Recipes** in the skill's shared reference index.

## Concept Model

A Fabric connection is a credential-bearing object that data sources reference for authenticated access. Every connection is defined along the following dimensions — getting any of them wrong is the most common cause of `InvalidInput` on `POST`:

| Dimension | Values | Notes |
|---|---|---|
| `connectivityType` | `ShareableCloud` · `PersonalCloud` · `OnPremisesGateway` · `OnPremisesGatewayPersonal` · `VirtualNetworkGateway` | Drives routing and which credential-details schema applies. `ShareableCloud` / `PersonalCloud` are cloud-only (no `gatewayId`). The three gateway variants require `gatewayId`. |
| `connectionDetails.type` | `SQL`, `AzureBlobs`, `Lakehouse`, `Web`, `Dataverse`, … | The connector kind. Discover the full set via [Step 1](#step-1--list-supported-connection-types). The M `kind` recorded in `queryMetadata.json` may differ in casing — see [Connection Type Examples](#connection-type-examples). |
| `connectionDetails.creationMethod` | per-type; often equal to `type` | Some types expose multiple creation methods (`Web` has several). Read each method's `parameters[]` from Step 1 — never guess. |
| `credentialType` | `Anonymous`, `Basic`, `Key`, `KeyPair`, `ServicePrincipal`, `SharedAccessSignature`, `WorkspaceIdentity`, `Windows`, `WindowsWithoutImpersonation` | `OAuth2` may appear in a connector's `supportedCredentialTypes` but **cannot be created via this API** — see [Credential Type Schemas](#credential-type-schemas). |
| `privacyLevel` | `None`, `Public`, `Organizational`, `Private` | Default: `Organizational`. Affects multi-source folding (whether queries from different sources can be combined). |
| `connectionEncryption` | `NotEncrypted`, `Encrypted`, `Any` | Per-connector support varies — confirm via Step 1's `supportedConnectionEncryptionTypes`. |
| `skipTestConnection` | `bool` | `false` (default) runs a test at create time; failure surfaces as `IncorrectCredentials`. Set `true` to defer validation to first use (rare). |

A cloud connection identity has **two IDs**: the plain Fabric GUID (`.id` from the POST/GET response) and a Power BI gateway `ClusterId`. They're embedded differently depending on context — see [Connection ID Format Cheat Sheet](#connection-id-format-cheat-sheet).

## Step 1 — List Supported Connection Types

See [connection-management-create-connection.md](connection-management-create-connection.md).

## Step 2 — Create Connection (Cloud)

See [connection-management-create-connection.md](connection-management-create-connection.md): Cloud body — minimum fields; Bash — create cloud SQL connection (Basic auth via Key Vault reference).

## Credential Type Schemas

See [connection-management-create-connection.md](connection-management-create-connection.md): Key Vault reference shape (`KeyVaultSecretReference`); Service principal example; Workspace identity example (Lakehouse / Warehouse / Eventhouse common case).

## Connection Type Examples

See [connection-management-create-connection.md](connection-management-create-connection.md).

## Step 3 — Verify and Get the Connection ID

See [connection-management-create-connection.md](connection-management-create-connection.md): Inspect an existing connection — `GET /v1/connections/{id}`; Discover by name — `GET /v1/connections` + filter.

## Step 3b — Test the Connection (optional)

See [connection-management-create-connection.md](connection-management-create-connection.md).

## Step 4 — Bind to Dataflow and Refresh

Once you have the connection's `id` GUID, bind it into `queryMetadata.json` and update the dataflow definition. The bind mechanics already live in this skill — do not reinvent:

- [authoring-cli-quickref.md § Connection Binding Quick Patterns](authoring-cli-quickref.md#connection-binding-quick-patterns) — `az rest` snippets to fetch ClusterId, edit `queryMetadata.json`, and `updateDefinition`.
- [authoring-script-templates.md § Connection Binding Templates](authoring-script-templates.md#connection-binding-templates) — full end-to-end Bash/PowerShell flow.

After `updateDefinition`, **always verify** that `queryMetadata.json connections[]` still contains your binding (see [Operational Pitfalls](#operational-pitfalls) below). Then trigger refresh and poll using the existing helpers.

## Connection ID Format Cheat Sheet

See [connection-management-connection-id-format-cheat-sheet.md](connection-management-connection-id-format-cheat-sheet.md): Resolving ClusterId (Power BI v2); Picking between PersonalCloud and OnPremisesGateway when both exist.

## Operational Pitfalls

These are observed pitfalls, not formal API guarantees — verify each one in your environment before treating it as load-bearing.

### Verify connections survived `updateDefinition`

`updateDefinition` is a full replacement: any 3-part payload that omits or scrubs `queryMetadata.json connections[]` will leave the dataflow with no bindings. If a workflow modifies `mashup.pq` and re-builds `queryMetadata.json` from a stale snapshot, bindings get silently dropped.

**Mandatory step after every `updateDefinition`:**

> **⚠ LRO caveat:** the `getDefinition` call below assumes a synchronous 200 response. For production code, handle **202 + Location** with the LRO-aware curl pattern (see [authoring-cli-quickref.md § Validate All Connections in a Dataflow](authoring-cli-quickref.md#validate-all-connections-in-a-dataflow-pre-refresh-check) or [authoring-script-templates-bash-templates.md § Bash — Read-Modify-Write Dataflow Definition](authoring-script-templates-bash-templates.md#bash--read-modify-write-dataflow-definition)).

```bash
# Re-fetch and confirm bindings survived (happy-path 200 only — see caveat)
RESULT=$(az rest --method post \
  --resource "$RESOURCE" \
  --url "$API/workspaces/$WS_ID/dataflows/$DF_ID/getDefinition" \
  --headers "Content-Length=0")

echo "$RESULT" \
  | jq -r '.definition.parts[] | select(.path=="queryMetadata.json") | .payload' \
  | base64 -d \
  | jq '.connections // []'
```

If `connections[]` is empty or missing the entry you expected, **re-bind and updateDefinition again** before triggering refresh.

### Multi-source dataflows

If a dataflow reads from multiple distinct sources, each source needs its own connection bound. The M section also needs to opt in to combining queries:

```m
[AllowCombine = true]
section Section1;
```

Without `[AllowCombine = true]`, the engine refuses to fold queries that touch multiple sources and refresh fails with privacy-level errors.

For multiple Lakehouse reads in the same workspace, **consolidate into one `Lakehouse.Contents([...])` call** rather than calling it once per table — the engine treats each call as a separate source for combine-rule purposes.

### Don't convert published single-source dataflows to multi-source in place

Editing a published single-source dataflow to add a second source frequently leaves the dataflow in an inconsistent binding state. **Create a fresh dataflow** that is multi-source from the start, then retire the old one.

### Duplicate connection names

`POST /v1/connections` with a `displayName` that already exists returns `409 DuplicateConnectionName`. Recovery:

```bash
# 1. List existing connections with the same name
az rest --method get --resource "$RESOURCE" --url "$API/connections" \
  --query "value[?displayName=='ContosoSqlConnection']"

# 2. Either reuse the existing id, or pick a unique name (e.g. add an environment suffix)
DISPLAY_NAME="ContosoSqlConnection-$(date +%Y%m%d-%H%M)"
```

## Gateways (Appendix)

See [connection-management-connection-id-format-cheat-sheet.md](connection-management-connection-id-format-cheat-sheet.md): List gateways; VNet gateway connection; On-premises gateway connection — different credential flow.

## Troubleshooting

See [connection-management-connection-id-format-cheat-sheet.md](connection-management-connection-id-format-cheat-sheet.md).

## Out of Scope

The following endpoints and flows are **live-confirmed to exist** at the API level, but their lifecycle, governance, and integration surfaces differ from the discover → create → bind path covered here:

- **Update a connection** (`PATCH /v1/connections/{id}`) — rotate credentials, change `displayName`, adjust `privacyLevel`. Endpoint exists (returns typed `InvalidInput` on bad payload, not `405`).
- **Delete a connection** (`DELETE /v1/connections/{id}`) — destructive; not idempotent across active bindings. Endpoint exists (returns `EntityNotFound` on missing id, not `405`).
- **Connection sharing / role assignments** — granting other principals access to use the connection.
- **OAuth2 connection authoring** — interactive only (portal / UI); the API rejects `OAuth2` in `POST /v1/connections` with `InvalidInput` (see [Troubleshooting](#troubleshooting)).
- **On-premises gateway credential encryption** — see Microsoft's [*Configure credentials programmatically*](https://learn.microsoft.com/en-us/power-bi/developer/embedded/configure-credentials) for the RSA encryption format.
- **Creating gateways** — VNet/on-prem gateway provisioning is an admin/network task, not a dataflows authoring task.

For dataflow → connection **binding** (where you already have a connection ID), see:
- [authoring-cli-quickref.md § Connection Binding Quick Patterns](authoring-cli-quickref.md#connection-binding-quick-patterns)
- [authoring-script-templates.md § Connection Binding Templates](authoring-script-templates.md#connection-binding-templates)
