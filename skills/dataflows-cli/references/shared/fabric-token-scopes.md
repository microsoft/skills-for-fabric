<!-- Generated from common/COMMON-CORE.md; do not edit. -->

### Core Principle

**All** Fabric REST API calls require a **Microsoft Entra ID OAuth 2.0 bearer token**. Fabric does not support API keys, SAS tokens, or SQL authentication for REST APIs.

### Token Audiences / Scopes per Workload

Using the wrong audience is the most common cause of `401 Unauthorized`.

| Access Target | Token Audience / Scope |
|---|---|
| **Fabric REST API** | `https://api.fabric.microsoft.com/.default` |
| **OneLake** (DFS / Blob) | `https://storage.azure.com/.default` |
