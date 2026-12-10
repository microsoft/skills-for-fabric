# connection-management: Step 1 — List Supported Connection Types, Step 2 — Create Connection (Cloud), Credential Type Schemas

> **Read `references/authoring/connection-management.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Step 1 — List Supported Connection Types](#step-1--list-supported-connection-types)
- [Step 2 — Create Connection (Cloud)](#step-2--create-connection-cloud)
- [Cloud body — minimum fields](#cloud-body--minimum-fields)
- [Bash — create cloud SQL connection (Basic auth via Key Vault reference)](#bash--create-cloud-sql-connection-basic-auth-via-key-vault-reference)
- [Credential Type Schemas](#credential-type-schemas)
- [Key Vault reference shape (`KeyVaultSecretReference`)](#key-vault-reference-shape-keyvaultsecretreference)
- [Service principal example](#service-principal-example)
- [Workspace identity example (Lakehouse / Warehouse / Eventhouse common case)](#workspace-identity-example-lakehouse--warehouse--eventhouse-common-case)
- [KeyPair example (Snowflake-style)](#keypair-example-snowflake-style)
- [Connection Type Examples](#connection-type-examples)
- [Step 3 — Verify and Get the Connection ID](#step-3--verify-and-get-the-connection-id)
- [Inspect an existing connection — `GET /v1/connections/{id}`](#inspect-an-existing-connection--get-v1connectionsid)
- [Discover by name — `GET /v1/connections` + filter](#discover-by-name--get-v1connections--filter)
- [Step 3b — Test the Connection (optional)](#step-3b--test-the-connection-optional)

## Step 1 — List Supported Connection Types

`GET /v1/connections/supportedConnectionTypes` returns, per type:
- `creationMethods[].parameters[]` — the names + dataTypes + `required` flag for `connectionDetails.parameters`
- `supportedCredentialTypes[]` — which `credentialDetails.credentials.credentialType` values are valid
- `supportedConnectionEncryptionTypes[]` — which `connectionEncryption` values are valid
- `supportsSkipTestConnection`
- `supportedCredentialTypesForUsageInUserControlledCode` — subset usable from notebooks (`allowUsageInUserControlledCode`)

**Cloud (no gateway):**

```bash
RESOURCE="https://api.fabric.microsoft.com"
API="https://api.fabric.microsoft.com/v1"

az rest --method get \
  --resource "$RESOURCE" \
  --url "$API/connections/supportedConnectionTypes" \
  --query "value[?type=='SQL']"
```

**For a specific gateway (cloud + on-prem types may differ):**

```bash
GW_ID="<gatewayId>"
az rest --method get \
  --resource "$RESOURCE" \
  --url "$API/connections/supportedConnectionTypes?gatewayId=$GW_ID&showAllCreationMethods=true"
```

Pagination: response includes `continuationToken` + `continuationUri`; reuse the `continuationToken` query parameter to fetch the next page. Page until `continuationToken` is `null` — stopping early hides connector types that may only appear on later pages.

**`showAllCreationMethods=false` (default)** returns only the recommended creation methods for each type. Set to `true` if you need a less-common method.

> **⚠ Send `dataType` correctly per parameter.** Each parameter's `dataType` (`Text`, `Boolean`, `Number`, `Date`, `DateTime`, `DateTimeZone`, `Duration`, …) is part of the connector's contract. The Fabric `POST /v1/connections` endpoint is **lenient** about type coercion at create time — most connectors accept `dataType: "Text"` for a numeric / boolean param and the create returns `201`. **The failures surface later**: at refresh / `executeQuery` time the engine binds parameters by declared type, and a string passed where a Boolean / Number was expected produces silent NULL substitution or `EntityUserFailure`. Read `creationMethods[].parameters[].dataType` from this Step 1 response and pass it back exactly — that is the only forward-compatible behavior.

> **Casing matters.** REST `connectionDetails.type` is `SQL`. The corresponding M connector kind in `queryMetadata.json connections[].kind` is **`Sql`** (camel case). Do not assume 1-to-1 casing between the REST type and the dataflow definition.

## Step 2 — Create Connection (Cloud)

`POST /v1/connections` — body shape depends on the value of `connectivityType`:

| `connectivityType` | Routing | Credential schema |
|---|---|---|
| `ShareableCloud` | Cloud, can be shared | `CreateCredentialDetails` (this section) |
| `VirtualNetworkGateway` | Cloud via VNet data gateway | `CreateCredentialDetails` (same shape; requires `gatewayId`) |
| `OnPremisesGateway` | On-prem data gateway | **Different schema** — see Gateways (Appendix) (`connection-management.md` § gateways-appendix); requires RSA-encrypted credentials |

### Cloud body — minimum fields

```jsonc
{
  "connectivityType": "ShareableCloud",
  "displayName": "ContosoSqlConnection",
  "connectionDetails": {
    "type": "SQL",
    "creationMethod": "SQL",
    "parameters": [
      { "dataType": "Text", "name": "server",   "value": "contoso.database.windows.net" },
      { "dataType": "Text", "name": "database", "value": "sales" }
    ]
  },
  "privacyLevel": "Organizational",
  "credentialDetails": {
    "singleSignOnType": "None",
    "connectionEncryption": "Encrypted",
    "skipTestConnection": false,
    "credentials": {
      "credentialType": "Basic",
      "username": "admin",
      "passwordReference": {
        "connectionId": "<keyVaultConnectionId>",
        "secretName": "sql-admin-password"
      }
    }
  }
}
```

Important defaults and optional fields:

| Field | Default | Notes |
|---|---|---|
| `privacyLevel` | `Organizational` | Other values: `None`, `Public`, `Organizational`, `Private`. **Set explicitly** to make intent obvious. |
| `connectionEncryption` | not encrypted | Allowed: `NotEncrypted`, `Encrypted`, `Any`. |
| `skipTestConnection` | `false` | Test runs at create time; failure → `IncorrectCredentials`. |
| `singleSignOnType` | `None` | `Kerberos`, `MicrosoftEntraID`, `SecurityAssertionMarkupLanguage`, `KerberosDirectQueryAndRefresh`. |
| `allowUsageInUserControlledCode` | `false` | Set `true` only if the connection should be usable from Notebooks (and only when the credential type is in the supported subset for that). |
| `allowConnectionUsageInGateway` | unset | Allow this cloud connection to also be used through a gateway. |

### Bash — create cloud SQL connection (Basic auth via Key Vault reference)

```bash
#!/usr/bin/env bash
set -euo pipefail

RESOURCE="https://api.fabric.microsoft.com"
API="https://api.fabric.microsoft.com/v1"

DISPLAY_NAME="${DISPLAY_NAME:?Set DISPLAY_NAME}"
SQL_SERVER="${SQL_SERVER:?Set SQL_SERVER}"
SQL_DATABASE="${SQL_DATABASE:?Set SQL_DATABASE}"
SQL_USER="${SQL_USER:?Set SQL_USER}"
KV_CONN_ID="${KV_CONN_ID:?Set KV_CONN_ID — Fabric Key Vault connection ID}"
KV_SECRET_NAME="${KV_SECRET_NAME:?Set KV_SECRET_NAME}"

BODY=$(jq -n \
  --arg name "$DISPLAY_NAME" \
  --arg server "$SQL_SERVER" --arg db "$SQL_DATABASE" \
  --arg user "$SQL_USER" \
  --arg kvConn "$KV_CONN_ID" --arg secret "$KV_SECRET_NAME" \
  '{
    connectivityType: "ShareableCloud",
    displayName: $name,
    connectionDetails: {
      type: "SQL",
      creationMethod: "SQL",
      parameters: [
        { dataType: "Text", name: "server",   value: $server },
        { dataType: "Text", name: "database", value: $db }
      ]
    },
    privacyLevel: "Organizational",
    credentialDetails: {
      singleSignOnType: "None",
      connectionEncryption: "Encrypted",
      skipTestConnection: false,
      credentials: {
        credentialType: "Basic",
        username: $user,
        passwordReference: { connectionId: $kvConn, secretName: $secret }
      }
    }
  }')

az rest --method post \
  --resource "$RESOURCE" \
  --url "$API/connections" \
  --body "$BODY" \
  --query "{id:id, name:displayName, type:connectionDetails.type, path:connectionDetails.path}"
```

> **Secret-safe generation.** Use `passwordReference` in generated examples; do not render a plaintext credential field even as an unsafe or local-testing example. Never commit plaintext credentials, and never echo or log runtime secret values.

> **⚠ Unknown credential keys are silently dropped.** Fabric does **not** return `400` for unknown keys inside `credentialDetails.credentials` — it discards them and proceeds with the recognized fields that remain. A typo like `passWord` instead of `password` produces a `201 Created` with no usable credential, and the first refresh then fails with a generic `IncorrectCredentials`. **Validate your request body's credential keys against the discovered schema from Step 1 before POSTing.**

> **Caching guidance.** `supportedConnectionTypes` is stable per tenant — cache aggressively (24h+). `gatewayClusterDatasources` updates whenever a connection is created — cache ~5 min per process. The `/v1/connections` list changes whenever anyone with overlapping visibility creates a connection — cache short (<1m) or not at all if precision matters.

## Credential Type Schemas

The full union accepted by **`CreateCredentialDetails.credentials`** for `ShareableCloud` and `VirtualNetworkGateway` connections. Always check the type's `supportedCredentialTypes` from Step 1 first — not every type accepts every credential.

| Credential type | Required fields | KV reference variant |
|---|---|---|
| `Anonymous` | `credentialType` | — |
| `Basic` | `username`, `password` **OR** `passwordReference` | `passwordReference` |
| `Key` | `key` **OR** `keyReference` | `keyReference` |
| `KeyPair` | `identifier`, `privateKey` (PKCS #8), `passphrase` | — |
| `ServicePrincipal` | `tenantId`, `servicePrincipalClientId`, `servicePrincipalSecret` **OR** `servicePrincipalSecretReference` | `servicePrincipalSecretReference` |
| `SharedAccessSignature` | `token` **OR** `tokenReference` | `tokenReference` |
| `WorkspaceIdentity` | `credentialType` only (no other fields) | — |
| `Windows` / `WindowsWithoutImpersonation` | On-prem gateway only | — |

> **OAuth2 is not creatable via `POST /v1/connections`.** It can appear in `supportedCredentialTypes` for some connector types, but the Create Connection schema does not define an OAuth2 credentials body. Live-verified — the API rejects any `OAuth2` payload with:
>
> ```jsonc
> 400 InvalidInput
> {
>   "errorCode": "InvalidInput",
>   "message": "The request has an invalid input",
>   "moreDetails": [{
>     "errorCode": "InvalidParameter",
>     "message": "The CredentialType input is not supported for this API"
>   }],
>   "isRetriable": false
> }
> ```
>
> Use an existing OAuth2-backed connection that was authored interactively in the portal/UI, or pick a different credential type from the connector's `supportedCredentialTypes`.

### Key Vault reference shape (`KeyVaultSecretReference`)

```jsonc
{
  "connectionId": "<keyVaultConnectionIdAsUuid>",  // not a Key Vault URL — a Fabric KV connection ID
  "secretName": "<secret-name-in-vault>",
  "version": "<optional secret version>"
}
```

> **Chicken-and-egg.** A Key Vault reference points at *another Fabric connection* (a Key Vault connection) that already exists. If you do not have one, create the Key Vault connection first via this same API or pause and request that prerequisite; generated templates should not silently downgrade to plaintext credentials.

### Service principal example

```jsonc
"credentials": {
  "credentialType": "ServicePrincipal",
  "tenantId": "<tenantId>",
  "servicePrincipalClientId": "<appId>",
  "servicePrincipalSecretReference": {
    "connectionId": "<kvConnectionId>",
    "secretName": "sp-client-secret"
  }
}
```

### Workspace identity example (Lakehouse / Warehouse / Eventhouse common case)

```jsonc
"credentials": { "credentialType": "WorkspaceIdentity" }
```

### KeyPair example (Snowflake-style)

```jsonc
"credentials": {
  "credentialType": "KeyPair",
  "identifier": "admin",
  "privateKey": "-----BEGIN ENCRYPTED PRIVATE KEY-----\n...\n-----END ENCRYPTED PRIVATE KEY-----",
  "passphrase": "<passphrase>"
}
```

## Connection Type Examples

> **Examples only — always confirm via `supportedConnectionTypes`.** Connector parameters and supported credential types vary by tenant, gateway, and over time. Casing of `connectionDetails.type` may also differ from the M `kind` recorded in `queryMetadata.json`.

| `connectionDetails.type` | Common required parameters | Typical credentials | M `kind` (in queryMetadata) |
|---|---|---|---|
| `SQL` | `server`, `database` (optional) | `Basic`, `ServicePrincipal`, `WorkspaceIdentity` | `Sql` |
| `AzureBlobs` | `account`, `domain` | `Key`, `SharedAccessSignature`, `WorkspaceIdentity` | `AzureStorage` |
| `Web` | `url` | `Anonymous`, `Basic`, `Key` | `Web` |
| `Lakehouse` | `workspaceId`, `lakehouseId` | `WorkspaceIdentity`, `OAuth2` (not creatable here) | `Lakehouse` |
| `Warehouse` | `workspaceId`, `warehouseId` | `WorkspaceIdentity`, `ServicePrincipal` | `Sql` (DW SQL endpoint) |

For Fabric-source connections (`Lakehouse`, `Warehouse`, `Eventhouse`) the workspace ID is **mandatory** because artifact names are scoped to the parent workspace and would otherwise be ambiguous.

## Step 3 — Verify and Get the Connection ID

The `POST /v1/connections` `201 Created` response includes the new connection's `id`. Capture it directly:

```bash
NEW_CONN_ID=$(az rest --method post \
  --resource "$RESOURCE" \
  --url "$API/connections" \
  --body @body.json \
  --query "id" --output tsv)

echo "Created connection: $NEW_CONN_ID"
```

### Inspect an existing connection — `GET /v1/connections/{id}`

When the caller already knows the connection's GUID (e.g., captured at create time, copied from another script, or extracted from `queryMetadata.json connections[].connectionId`'s `DatasourceId`), prefer `GET /v1/connections/{id}` over `GET /v1/connections` + filter. It is a direct lookup, returns the full `connectivityType` / `connectionDetails` / `credentialDetails` shape, and surfaces `EntityNotFound` clearly:

```bash
az rest --method get \
  --resource "$RESOURCE" \
  --url "$API/connections/$NEW_CONN_ID" \
  --query "{id:id, name:displayName, connectivity:connectivityType, type:connectionDetails.type, path:connectionDetails.path, credType:credentialDetails.credentialType, gw:gatewayId}"
```

Use this to:
- Confirm the connection still exists and is reachable for this caller (`403`/`404` ⇒ no access or deleted).
- Check `connectivityType` before binding — prefer `ShareableCloud` / `PersonalCloud` for cloud-reachable sources over `OnPremisesGateway` / `VirtualNetworkGateway` to avoid an unnecessary gateway-online failure surface (see Picking between PersonalCloud and OnPremisesGateway when both exist (`connection-management-connection-id-format-cheat-sheet.md` § picking-between-personalcloud-and-onpremisesgateway-when-both-exist)).
- Verify `credentialDetails.credentialType` matches the M `kind` recorded in `queryMetadata.json`.

### Discover by name — `GET /v1/connections` + filter

When the GUID is unknown (e.g., from another shell, or after `POST` without capturing the response), list-and-filter via the standard recipe in authoring-cli-quickref.md § Connection Discovery and Validation (`authoring-cli-quickref.md#connection-discovery-and-validation`):

```bash
az rest --method get \
  --resource "$RESOURCE" \
  --url "$API/connections" \
  --query "value[?displayName=='ContosoSqlConnection'].id" --output tsv
```

> **Per-caller visibility.** `GET /v1/connections` only returns connections the caller has at least read permission on; an empty result is **not** proof the connection is absent from the tenant. Request access from the connection owner if expected results are missing.

## Step 3b — Test the Connection (optional)

After create (or before binding a connection whose credentials may have rotated), call `POST /v1/connections/{id}/testConnection` as a pre-bind sanity check. This catches `IncorrectCredentials`, offline gateways, and network-path issues *before* they surface as a generic `EntityUserFailure` on the next refresh.

This endpoint is **LRO** — a successful test may return either `200 OK` (synchronous, with `ConnectionStatusResponse`) or `202 Accepted` with the following headers (live-verified):

| Header | Purpose |
|---|---|
| `Location` | Absolute URL of the LRO operation resource; `GET` it to poll `status`. |
| `Retry-After` | Server-recommended polling interval (seconds; typically `5`). |
| `x-ms-operation-id` | Operation GUID — also the suffix of the `Location` URL. Use this to correlate logs across the request and any retries. |

Body of the `202` is `null`; all state lives on the LRO resource at `Location`. Final `ConnectionStatusResponse` payload is at `${Location}/result` once `status` is terminal.

```bash
# az rest cannot capture response headers — use curl for the initial call so we can read Location.
TOKEN=$(az account get-access-token --resource "$RESOURCE" --query accessToken -o tsv)
HDR=$(mktemp); BODY=$(mktemp)
CODE=$(curl -sS -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Length: 0" \
  "$API/connections/$NEW_CONN_ID/testConnection" \
  -D "$HDR" -o "$BODY" -w "%{http_code}")

if [ "$CODE" = "200" ]; then
  jq '.' "$BODY"
elif [ "$CODE" = "202" ]; then
  LOC=$(tr -d '\r' < "$HDR" | grep -i "^location:" | awk '{print $2}')
  RETRY=$(tr -d '\r' < "$HDR" | grep -i "^retry-after:" | awk '{print $2}'); RETRY=${RETRY:-5}
  # Poll the LRO until terminal status, then GET /result for the ConnectionStatusResponse payload.
  # Full polling helper: authoring-cli-quickref.md § LRO Polling Helper.
  while :; do
    sleep "$RETRY"
    OP=$(az rest --method get --resource "$RESOURCE" --url "$LOC")
    case "$(echo "$OP" | jq -r '.status // empty')" in
      Succeeded) az rest --method get --resource "$RESOURCE" --url "${LOC%/}/result"; break ;;
      Failed|Cancelled) echo "ERROR: testConnection $(echo "$OP" | jq -r '.status')" >&2; exit 1 ;;
    esac
  done
else
  echo "ERROR: testConnection HTTP $CODE" >&2; cat "$BODY" >&2; exit 1
fi
rm -f "$HDR" "$BODY"
```

**Skip Step 3b when:**
- The connection was created with `skipTestConnection: true` and the connector advertises `supportsSkipTestConnection: false` for the chosen credential type (call will return `400`).
- The source is rate-limited and a probe call is unsafe.
- The agent records an explicit skip reason (e.g., test traffic billed per call).

**Common failures:** `IncorrectCredentials` (rotate or re-create), `EntityNotFound` (connection deleted or no access), gateway-offline (the response will surface the gateway error).
