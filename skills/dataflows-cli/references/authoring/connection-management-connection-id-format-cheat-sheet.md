# connection-management: Connection ID Format Cheat Sheet, Gateways (Appendix), Troubleshooting

> **Read `references/authoring/connection-management.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Connection ID Format Cheat Sheet](#connection-id-format-cheat-sheet)
- [Resolving ClusterId (Power BI v2)](#resolving-clusterid-power-bi-v2)
- [Picking between PersonalCloud and OnPremisesGateway when both exist](#picking-between-personalcloud-and-onpremisesgateway-when-both-exist)
- [Gateways (Appendix)](#gateways-appendix)
- [List gateways](#list-gateways)
- [VNet gateway connection](#vnet-gateway-connection)
- [On-premises gateway connection — different credential flow](#on-premises-gateway-connection--different-credential-flow)
- [Troubleshooting](#troubleshooting)

## Connection ID Format Cheat Sheet

Three different ID forms appear in this flow. Confusing them is the most common cause of "connection not found" at refresh.

| Where | Field | Format |
|---|---|---|
| `POST /v1/connections` response | `id` | Plain GUID, e.g. `eeec9a3a-6ef5-4e2b-bb6a-0060bd2f0172` |
| `GET /v1/connections` response | `value[].id` | Plain GUID |
| `GET /v1/connections/{id}` response | `id` | Plain GUID |
| `queryMetadata.json connections[].connectionId` (dataflow definition) | `connectionId` | **Stringified composite JSON**, e.g. `"{\"ClusterId\":\"<guid>\",\"DatasourceId\":\"<guid>\"}"` |
| Power BI v2 `gatewayClusterDatasources` response | `clusterId` (camelCase) | Plain GUID — the **ClusterId** to embed in the composite above. See [Resolving ClusterId](#resolving-clusterid-power-bi-v2) below. |

Rule of thumb:
- **REST `POST` / `GET` / `PATCH` / `DELETE` operations on `/v1/connections/...`** want the **plain GUID** (the `.id` from any of the above responses).
- **Dataflow definition `queryMetadata.json connections[].connectionId`** wants the **stringified composite** `{"ClusterId":"…","DatasourceId":"…"}`.

### Resolving ClusterId (Power BI v2)

The `ClusterId` value embedded in the composite comes from the **Power BI v2 control-plane endpoint** `myorg/me/gatewayClusterDatasources`. Use the **list-and-filter** pattern — list the user's gateway-cluster datasources, then filter the response by the connection's plain GUID (`value[?id=='{connId}'].clusterId`):

| URL | Returns | Notes |
|---|---|---|
| `GET https://api.powerbi.com/v2.0/myorg/me/gatewayClusterDatasources` | `{ value: [...] }` — flat, paginated array of cluster + datasource records, each with `clusterId`, `id`, `datasourceReference`, … | Canonical pattern. Filter by `id == <connectionId>` to obtain `clusterId`. Newly-created connections may take a few seconds to surface here — retry the list call if the filter returns empty. |

> **Don't use the per-id route.** `GET .../gatewayClusterDatasources/{datasourceId}` returns `PowerBIEntityNotFound` for cloud connections (verified live against `connectivityType: ShareableCloud` + Web). Use list+filter only.

> **Token audience.** The list endpoint accepts the Power BI audience (`https://analysis.windows.net/powerbi/api` — **no** trailing slash; the slashed form fails AADSTS500011). The Fabric token (`https://api.fabric.microsoft.com/`) is also accepted in current tenants — for scripts that already hold a Fabric token, no separate token acquisition is needed.

```bash
PBI_RESOURCE="https://analysis.windows.net/powerbi/api"
CONN_ID="<datasourceId>"

CLUSTER_ID=$(az rest --method get \
  --resource "$PBI_RESOURCE" \
  --url "https://api.powerbi.com/v2.0/myorg/me/gatewayClusterDatasources" \
  --query "value[?id=='$CONN_ID'] | [0].clusterId" --output tsv)
```

> **Empty result after retries.** If the filter still returns empty after ~30s of retries, the connection is not visible to PBI v2 — that's a connection-lifecycle problem (e.g., orphaned record after a failed create), not a ClusterId-lookup problem. Verify the connection exists via `GET /v1/connections/{id}`; if Fabric shows it but PBI v2 doesn't, recreate the connection.

### Picking between PersonalCloud and OnPremisesGateway when both exist

When multiple connections target the same source (e.g., a public OData feed registered both as `connectivityType: PersonalCloud` and `connectivityType: OnPremisesGateway`), prefer the **PersonalCloud** connection for cloud-only / publicly reachable sources:

| `connectivityType` | When to use | Failure surface |
|---|---|---|
| `PersonalCloud` | Source is reachable from the Fabric cloud (public REST/OData/Web endpoints, Azure-hosted sources) | None beyond the cloud → source path. |
| `OnPremisesGateway` (or `VirtualNetwork`) | Source sits behind a firewall / on-prem network and a gateway hop is mandatory | Adds gateway-online and gateway-permission as additional failure modes. `executeQuery` and refresh both fail (often with the same generic "Credentials required" / `EntityUserFailure` error) when the gateway is offline or misconfigured. |

If a cloud-reachable source happens to be registered against a gateway connection, picking that connection forces an unnecessary gateway hop and an unnecessary failure surface — the preview and refresh will fail in non-obvious ways if the gateway is cold or the cluster is unhealthy. Inspect each candidate connection with `GET /v1/connections/{id}` (see Step 3 — Inspect an existing connection (`connection-management-create-connection.md` § inspect-an-existing-connection--get-v1connectionsid)) and check `connectivityType` before binding.

## Gateways (Appendix)

### List gateways

```bash
az rest --method get \
  --resource "$RESOURCE" \
  --url "$API/gateways" \
  --query "value[].{id:id, name:displayName, type:type}"
```

### VNet gateway connection

VNet gateway connections use the same `CreateCredentialDetails` schema as `ShareableCloud`, plus a top-level `gatewayId`:

```jsonc
{
  "connectivityType": "VirtualNetworkGateway",
  "gatewayId": "<vnetGatewayId>",
  "displayName": "ContosoVnetSqlConnection",
  "connectionDetails": { /* same as cloud */ },
  "privacyLevel": "Organizational",
  "credentialDetails": {
    "singleSignOnType": "None",
    "connectionEncryption": "Encrypted",
    "skipTestConnection": false,
    "credentials": { /* Basic / ServicePrincipal / WorkspaceIdentity / etc. */ }
  }
}
```

> Creating the **VNet gateway itself** (`POST /v1/gateways`) requires a Fabric capacity, an Azure subscription, resource group, VNet, subnet, and subnet delegation — that's gateway provisioning, outside the dataflows authoring scope. Treat the VNet gateway as a prerequisite that exists before you author the connection.

### On-premises gateway connection — different credential flow

`OnPremisesGateway` connections use `CreateOnPremisesCredentialDetails`, where credentials are not plaintext but **RSA-encrypted with each gateway member's public key**:

```jsonc
"credentialDetails": {
  "singleSignOnType": "None",
  "connectionEncryption": "NotEncrypted",
  "skipTestConnection": false,
  "credentials": {
    "credentialType": "Windows",
    "values": [
      { "gatewayId": "<gatewayMember1>", "encryptedCredentials": "<RSA-encrypted-blob>" },
      { "gatewayId": "<gatewayMember2>", "encryptedCredentials": "<RSA-encrypted-blob>" }
    ]
  }
}
```

> **Out of scope for ready-to-run templates.** Generating `encryptedCredentials` requires fetching the gateway member's RSA public key and serializing the credential payload according to Microsoft's encryption format. See [*Configure credentials programmatically*](https://learn.microsoft.com/en-us/power-bi/developer/embedded/configure-credentials) for the algorithm. **Plaintext templates do not work for on-prem.**

For Dataflow Gen2 use, prefer either `ShareableCloud` (when the source is reachable from the cloud) or `VirtualNetworkGateway` over on-prem when feasible.

## Troubleshooting

| Error / Symptom | Root cause | Fix |
|---|---|---|
| `409 DuplicateConnectionName` | A connection with that `displayName` already exists in the tenant. | List existing → reuse `id` **or** rename. |
| `400 InvalidConnectionDetails` | Wrong `type`, missing/extra `parameters`, or wrong `creationMethod`. | Re-run `GET /v1/connections/supportedConnectionTypes`; copy parameter names exactly. |
| `400 InvalidCredentialDetails` | `credentialType` not in `supportedCredentialTypes` for that connection type, or required fields missing (e.g., SP without `tenantId`). | Verify schema in Credential Type Schemas (`connection-management.md` § credential-type-schemas); re-check `supportedConnectionTypes`. |
| `400 InvalidInput` — *"The CredentialType input is not supported for this API"* | Tried to create with `credentialType: OAuth2` (or another non-API-creatable type) via `POST /v1/connections`. | OAuth2 connections must be authored interactively in the portal — see Out of Scope (`connection-management.md` § out-of-scope). Pick a different credential type from the source's `supportedCredentialTypes`. |
| `400 IncorrectCredentials` | Test connection failed at create time. | Verify credentials by hand against the source; **or** set `skipTestConnection: true` if the type supports it. |
| `400 CreateGatewayConnectionFailed` | `connectivityType` is gateway-bound but `gatewayId` is wrong, the caller lacks gateway permission, or (on-prem) `encryptedCredentials` is malformed. | Confirm `gatewayId` exists; check caller's gateway role; for on-prem, regenerate RSA-encrypted credentials. |
| `403 Forbidden` on `POST` | Caller lacks `Connection.ReadWrite.All`, or service principal not enabled by tenant admin. | Check delegated scope or grant admin enablement. |
| `429 Too Many Requests` | Tenant connection-create rate limit. | Honor `Retry-After`; back off. |
| Refresh after create reports "connection not found" | The dataflow was bound using the wrong ID format (e.g., plain GUID where composite is required, or vice versa). | See [Connection ID Format Cheat Sheet](#connection-id-format-cheat-sheet). |
| `connections[]` missing after `updateDefinition` | Read-modify-write rebuilt `queryMetadata.json` from a snapshot that did not include bindings. | Re-bind, `updateDefinition` again, **verify** before refresh. |
