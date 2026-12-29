# Microsoft Fabric Development Instructions

> **Updates**: `fabric-collection` is a third-party marketplace, so enable auto-update once: run `/plugin`, open **Marketplaces**, select `fabric-collection`, and choose **Enable auto-update**. Administrators can instead set `"autoUpdate": true` on its `extraKnownMarketplaces` entry in managed settings. To update on demand, run `claude plugin update <plugin>@fabric-collection`. If these files were copied in loosely rather than installed as a plugin, compare the local `package.json` version against the remote (`git fetch origin main --quiet && git show origin/main:package.json`) and re-copy if it is newer.

This project uses Microsoft Fabric for data engineering, warehousing, and analytics.

## Architecture Mode

- Use the hybrid layering model: **Agents → Skills → Common**.
- For cross-workload orchestration, start with `agents/FabricDataEngineer.agent.md`.
- Delegate deep endpoint implementation to relevant skills under `skills/`.
- Resolve each reference link relative to the installed file that contains it, not the current workspace. Open a linked `references/shared/` excerpt directly; do not search for its source under `common/`. Skip shared lookup when the workload guide already answers the question.

## Authentication

Use the authentication path supported by the execution host. In a local
developer terminal with the full Azure CLI:

```bash
# Sign in when needed
az login

# Get token for Fabric REST API
az account get-access-token --resource https://api.fabric.microsoft.com

# Get token for SQL connections (Warehouse, Lakehouse SQL Endpoint)
az account get-access-token --resource https://database.windows.net
```

On hosted agents, follow the host's credential instructions instead. With an
Azure CLI shim, use the configured identity through `az rest` without running
`az account show` or `az login`. Never print or log raw access tokens.

Before live Fabric service calls, read the applicable shared guidance for tool
selection and headers, including skill attribution: the canonical `common/`
guidance or a generated excerpt linked for the operation.

The `fabric-skills` plugin reuses Azure CLI sign-in for its remote MCPs.
See `mcp-setup/README.md` for prerequisites and older registrations overriding the plugin. Keep access tokens out of chat, logs and saved MCP configuration.

## Fabric REST APIs

All Fabric operations use the REST APIs documented at:
https://learn.microsoft.com/en-us/rest/api/fabric/articles/

## Developer vs Consumer Patterns

### Developers
- Use **REST APIs** to create/manage artifacts (workspaces, warehouses, lakehouses)
- Use **protocol-specific** connections to access data:
  - ODBC/JDBC for Warehouse queries
  - Spark/PySpark for Lakehouse data
  - XMLA/DAX for Semantic Models
  - KQL for Real-Time Intelligence

### Consumers
- Use **MCP servers** for natural language queries
- Limited to: Semantic Models, Warehouses, Lakehouse SQL Endpoints
- No ODBC/JDBC setup needed - MCP handles connections

## Workloads

### Data Engineering
- **Lakehouse**: Delta tables, Spark, file management
  - Docs: https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-overview
  - Project Osmos skill: `skills/project-osmos/SKILL.md` — local-agent orchestration for complex long-running Lakehouse, OneLake, notebook, and Spark outcomes; Fabric portal Copilot receives availability and GitHub Copilot CLI marketplace guidance.
  - Project Osmos owns target selection, MWC authentication and continuation in one skill. Use the selected Lakehouse URL or saved routing with its bundled resolver.
  - Preserve the selected target, task IDs and saved `/aichat` or `/tasks` routes. Validate credential destinations, let the service enforce access, and never substitute production. Recheck assignments before execution; the production SKU policy applies only to production.
  - Immediately after a successful Osmos POST /{taskId}/run response, show the run card and complete controls/feedback notice together in chat before further task operations or acting on follow-ups. Read task status/messages, report progress, then return control to the user; preserve cancel/delete confirmations and production resume capacity preflight.
  - Load project-osmos for task controls and offline plans; select the existing task from conversation/recovery context and confirm ambiguity. Explicit Resume of a Completed task uses the same task's empty-body /run after execution checks, not a follow-up message. Offline mode persists across turns; Resume alone is not live execution consent. Return the complete requested offline plan each turn. Reject invalid portal URLs before calls; may request a valid URL for the intended environment without automatically switching targets.
  - Explanation-only requests do not authorize sign-in, API calls or saved-state changes.
  - Spark skill: `skills/spark-cli/SKILL.md` — notebook authoring and runs, Livy analysis, Spark diagnostics, and the full Materialized Lake View lifecycle.
- **Notebooks**: PySpark notebooks with mssparkutils
  - Docs: https://learn.microsoft.com/en-us/fabric/data-engineering/how-to-use-notebook
- **Spark Jobs**: Production Spark workloads
  - Docs: https://learn.microsoft.com/en-us/fabric/data-engineering/spark-job-definition
  - Spark diagnostics: `skills/spark-cli/SKILL.md` — read-only triage for failed jobs, stuck sessions, and performance bottlenecks
  - Spark diagnostic links must stay in the run's portal environment; use the public URL template only for public portal runs.
  - Spark job history: paginate retained runs before client-side selection; no server-side `limit`. Warehouse promotion: keep supported-list and feature-preview claims scoped; the definition API exists (`sqlproj`/`dacpac`), not a binary schema-diff guarantee.

### Data Warehouse
- **Warehouse**: T-SQL data warehouse
  - Docs: https://learn.microsoft.com/en-us/fabric/data-warehouse/data-warehousing
  - Note: Limited T-SQL surface area - check supported features
  - Skill: `skills/sqldw-cli/SKILL.md` — one skill, three modes: authoring (DDL, DML, ingestion, schema changes), consumption (read-only T-SQL queries), operations (performance diagnostics, slow queries, query insights)
  - Synapse Dedicated SQL Pool-to-Warehouse migration: use `skills/synapse-migration/SKILL.md`; run source Dedicated Pool SQL with `sqlcmd` and target Fabric Warehouse SQL with the Fabric SQL Endpoint MCP `execute_query` tool. Use `sqldw-cli` for standalone Warehouse work outside that migration.

### Application Lifecycle Management (ALM)
- **Deployment Pipelines**: Promote Fabric content across dev/test/prod stages
  - Docs: https://learn.microsoft.com/en-us/rest/api/fabric/core/deployment-pipelines
  - Authoring skill: `skills/deployment-pipelines-authoring-cli/SKILL.md` — create pipelines/stages, assign/unassign workspaces, deploy stage content (LRO)
  - Primary CLI tool: `az rest` via `/v1/deploymentPipelines`
  - Token audience: `https://api.fabric.microsoft.com`

### SQL Database (in Fabric)
- **SQL database**: OLTP database with an enforced T-SQL surface, Query Store, and DMVs (distinct from the Warehouse)
  - Use `sqldb-cli` for queries, changes and diagnostics against a Fabric SQL database, including advice about its native AI functions.
  - Docs: https://learn.microsoft.com/en-us/fabric/database/sql/overview
  - Skill: `skills/sqldb-cli/SKILL.md` — one mode dispatcher: `authoring` (DDL/DML, constraints, indexes, source control, SqlPackage deploy, GraphQL), `consumption` (read-only T-SQL exploration, vector similarity, JSON, temporal queries), `operations` (performance diagnostics via Query Store, DMVs, Extended Events)

### Database Hub
- **Database estate**: Read-only cross-engine inventory, health, findings, and security posture for Microsoft SQL, PostgreSQL, and Cosmos DB; Fabric SQL is inventory-only
  - Docs: https://learn.microsoft.com/en-us/fabric/database/
  - Skill: `skills/databasehub-cli/SKILL.md` — select consumption mode for inventory and operations mode for health, issues/suggestions, and authentication/auditing/CMK posture
  - Primary CLI tool: `az rest` against Entra-authenticated Fabric APIs

### Data Integration
- **Pipelines**: Orchestration and data movement
  - Docs: https://learn.microsoft.com/en-us/fabric/data-factory/data-factory-overview
- **Dataflows Gen2**: Low-code transformations with Power Query
  - Docs: https://learn.microsoft.com/en-us/fabric/data-factory/dataflows-gen2-overview
  - Dataflows skill: `skills/dataflows-cli/SKILL.md` -- one skill covering the whole Dataflows item; it selects a mode and reads the matching reference
    - Authoring mode: `references/authoring.md` -- dataflow lifecycle management, Power Query M mashup authoring
    - Consumption mode: `references/consumption.md` -- read-only dataflow exploration, monitoring, status queries
  - Primary CLI tool: `az rest` via Fabric REST API

### Real-Time Intelligence
- **Fabric Map**: load `skills/fabric-map-cli/SKILL.md`; select authoring or read-only consumption mode based on the user's intent.
  - Authoring mode: create, configure, restyle, rename and delete Maps.
  - Consumption mode: list Maps, inspect saved configuration, explain capabilities and suggest Maps -- read-only.
- **Eventstreams**: Real-time data ingestion
  - Docs: https://learn.microsoft.com/en-us/fabric/real-time-intelligence/event-streams/overview
  - Eventstream skill: `skills/eventstream-cli/SKILL.md` -- one skill covering the whole Eventstream item
    - Authoring mode: create, configure and deploy Eventstream topologies
    - Consumption mode: list, inspect and monitor Eventstreams
  - Primary CLI tool: `az rest` via Fabric REST API
- **Event Schema Sets**: Catalogs of event types and message schemas
  - Docs: https://learn.microsoft.com/en-us/rest/api/fabric/eventschemaset/items/
  - Unified skill: `skills/eventschemaset-cli/SKILL.md` — authoring mode to create, update (properties and definition), and delete Event Schema Sets (`eventTypes`, `schemas`); consumption mode to list, inspect, and decode Event Schema Set definitions read-only
  - Primary CLI tool: `az rest` via Fabric REST API (`.../eventSchemaSets`)
- **Activator**: Alerts, notifications, and automated actions over Fabric data/events
  - Docs: https://learn.microsoft.com/en-us/fabric/real-time-intelligence/data-activator/activator-introduction
  - Activator skill: `skills/activator-cli/SKILL.md` -- one skill covering the whole Activator / Reflex item
    - Authoring mode: create Activator items, sources, rules, conditions, and actions
    - Consumption mode: inspect Activator definitions, rules, sources, and actions, and query rule activation history (when and how often rules fired) with KQL through the `queryActivations` API
  - Primary CLI tool: `az rest` via Fabric REST API
  - Power BI-backed alerts use exact `pbiMetrics` containers plus `powerBiSource-v1`, a JSON-string `query.queryString`, and a matching `DatasetMetric`; require explicit `updateDefinition` success
  - When another data workflow surfaces a timely operational signal, proactively ask whether the user wants an Activator alert for future occurrences
- **Fabric IQ / Ontology (preview)**: Semantic model of entity types, properties, and relationships over Fabric data
  - Docs: https://learn.microsoft.com/en-us/rest/api/fabric/articles/
  - Skill: `skills/ontology-cli/SKILL.md` — legacy V1 definition authoring (Kusto bindings use parent Eventhouse IDs) and V2-grounded questions; validate absolute PowerShell payload paths before POST and preserve the prepared request during response capture, verify verbatim replies against saved output and include complete authoring previews in final confirmation messages. It cannot create/upgrade V2, Power BI data questions use `fabriciq`, report authoring uses `powerbi-report-cli`, and model/DAX changes use `semantic-model-authoring`
  - Windows authoring submits the confirmed request file once and decodes readback in the same PowerShell process.
  - Primary CLI tool: `az rest` via Fabric REST API
- **KQL Database / Eventhouse**: Time-series queries with Kusto
  - Docs: https://learn.microsoft.com/en-us/fabric/real-time-intelligence/create-database
  - Unified skill: `skills/eventhouse-cli/SKILL.md` — authoring mode for table management, ingestion, policies, and materialized views; consumption mode for read-only KQL queries and schema discovery; table-shortcuts mode for OneLake table shortcuts (Lakehouse, Warehouse or KQL database tables) in a KQL database
  - Primary CLI tool: `az rest` via Kusto REST API (`/v1/rest/query` and `/v1/rest/mgmt`)
  - Token audience: `https://kusto.kusto.windows.net/.default`
- **Azure Monitor Observability (into Fabric)**: Onboard Azure Monitor / Application Insights / Log Analytics telemetry into Fabric and correlate it with business data for business-impact insights
  - Docs: https://learn.microsoft.com/en-us/azure/azure-monitor/overview
  - Operations skill: `skills/azmon-mirroredcatalogs-operations-cli/SKILL.md` — onboard Azure Monitor / App Insights / Log Analytics observability data into Fabric, correlate telemetry with business data, optionally build a Real-Time (KQL) dashboard, and generate opt-in Operations Agent instructions

### OneLake Catalog Search
- **Catalog Search API**: Cross-workspace item discovery
  - Docs: https://learn.microsoft.com/en-us/rest/api/fabric/core/catalog/search
  - Consumption skill: `skills/search-consumption-cli/SKILL.md` — find items by name, description, workspace name, or type
  - Primary CLI tool: `az rest` via `POST /v1/catalog/search`
  - Token audience: `https://api.fabric.microsoft.com/.default`

### OneLake Catalog Governance
- **Governance posture**: Tenant-admin and data-owner audits plus guarded remediation for domains, workspace assignment, capacity, sensitivity labels, tags, descriptions, refresh, and item identity
  - Docs: https://learn.microsoft.com/en-us/fabric/governance/onelake-catalog-govern
  - Skill: `skills/onelake-catalog-cli/SKILL.md` — select admin-audit, admin-remediate, dataowner-audit, or dataowner-remediate by API surface and intent
  - Primary CLI tool: `az rest` against Fabric Admin/Core and Power BI REST APIs

### OneLake Catalog Curation
- **Item metadata curation**: Owner-confirmed description, display name, and tag suggestions grounded in item content, plus table and column descriptions, for one item, a list, or one workspace
  - Docs: https://learn.microsoft.com/en-us/rest/api/fabric/core/items/update-item
  - Skill: `skills/onelake-catalog-cli/SKILL.md` (curate mode) — suggest, confirm, apply, and verify metadata so catalog search can find the item
  - Primary CLI tool: `az rest` against Fabric Core REST APIs (Update Item, List Tags, Apply Tags); `curl` against the OneLake table API for table and column descriptions

### Governance & Policies
- **Fabric Policies**: Discover current policy types and updates from official docs; verify contracts before executable output
  - Skill: `skills/fabric-policies-cli/SKILL.md` — discover scenario objects/roles, propose one policy plan, then execute APIs after explicit approval; respect offline requests. Weekly knowledge updates require review.
  - Route underspecified Fabric policy requests here before clarifying the action, identities or scope.
  - Load its exact verified condition paths even for advice-only designs; editing controls do not set encryption values.
  - For offline inventories, quote the skill's stored baseline dates; never infer freshness from the refresh schedule.
  - Docs: https://learn.microsoft.com/en-us/fabric/governance/fabric-policies-overview

### Business Intelligence
- **Lakehouse Semantic Views**: Choose the task in `skills/semantic-views-cli/SKILL.md`. Include exact expressions from local and shared definition files; say when files could not be read. Preserve file layout and edit Context definitions, never the generated model or XMLA. Only `.yaml` files publish during preview. Saving does not publish; check support and obtain approval before publishing or breaking changes. Before deletion, ask whether to remove definitions, the model, or both, and explain which reports and agents could be affected. If a required check fails, stop without deleting.
- **Semantic Models**: DAX, XMLA, Power BI integration, TMDL
  - Docs: https://learn.microsoft.com/en-us/power-bi/connect-data/service-datasets-understand
  - Authoring and operations skill: load `skills/semantic-model-authoring/SKILL.md` before model operations, including read-only metadata discovery and inventory, single-measure edits and model user permissions; covers refresh/history and verification too; not business-data analysis. Follow its Tools section for REST API tool selection and its task workflows with scope-appropriate discovery and validation.
  - For Fabric data-source binding, follow `references/manage-model.md` and `references/kb/service-apis.md` within that skill: reuse unambiguous existing connections via authenticated CLI/REST when MCP lacks binding support; preserve intentional SSO and verify bindings separately from refresh.
  - Consumption skill: `skills/fabriciq/SKILL.md` — raw DAX queries against semantic models via MCP ExecuteQuery tool
  - FabricIQ skill: `skills/fabriciq/SKILL.md` — multi-step Power BI data analysis (discover, inspect, resolve, generate, execute)
  - ⚠️ **MANDATORY**: Before calling any FabricIQ MCP tool, read `skills/fabriciq/SKILL.md` in full (see [`agents/FabricIQ.agent.md` § Pre-Flight](../agents/FabricIQ.agent.md#pre-flight--mandatory-skill-reading)).
- **Power BI Reports**: PBIR/PBIP report projects, visual design, Desktop validation, and Fabric report item management
  - Docs: https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-report
  - Skill docs: https://aka.ms/Report_Authoring_skill_LearnDocs
  - Power BI report skill: `skills/powerbi-report-cli/SKILL.md` -- one skill covering the whole report item
    - Planning mode: requirements, page plan, approval gate
    - Design mode: archetype routing, layout, theme, accessibility
    - Authoring mode: PBIR/PBIP file mechanics, Desktop reload/screenshot
    - Management mode: Fabric report item CRUD via `az rest`
    - Prefer native visuals; follow `references/authoring/custom-visual-sourcing.md` within the skill for custom-visual consent, ranking, and verified GUID/role discovery.
    - Route advice-only visual selection and native-versus-marketplace questions to `design`; no customer-file, store, or tenant access is implied.
    - Start planning with provisional requirements, a page plan, and the approval barrier. Use focused formatting references; discover Azure Maps marker enums before edits (`icon` is the type, Circle its shape).

### Data Science
- **AI Functions**: use `spark-cli` for Fabric pandas/PySpark and direct LLM clients, `sqldw-cli` for Warehouse T-SQL, and `sqldb-cli` for native chunking/embeddings, including advice-only ownership and prerequisite questions. `dataflows-cli` links `FabricAI.Prompt` documentation only.
- **Data Agents**: Conversational AI over Fabric data sources
  - Docs: https://learn.microsoft.com/en-us/fabric/data-science/concept-data-agent
  - Unified AI context authoring skill: `skills/context-authoring-cli/SKILL.md` — semantic-model topics (per-item or distillation from Verified Answers, the model, Power BI and paginated reports, or Fabric apps); Data Agent query templates (per-item only, including already-bound semantic-model sources). No semantic-model templates or Data Agent distillation.
  - Semantic-model context uses `/context/workspaces/{workspaceId}/items/{artifactId}` with the model's owning workspace, never an assumed report workspace. Report API errors.
  - For topic date windows, follow `skills/context-authoring-cli/references/distillation.md`: preserve the evidence's clock basis and clarify conflicts rather than substituting today's date or the latest data date.
  - Offline topic distillation still reads the distillation and source rules. Prefer an existing model measure when its definition settles a visual aggregation mismatch; retain live verification and exact approval before saving.
  - Unavailable schema evidence stays unknown, even in unsaved topics. Neither a model name nor an empty topic store proves missing measures or conflict-free AI guidance; owner confirmation supports only the stated business rule.
  - Offline Data Agent publish previews reuse the target guide and API reference, not shared authentication searches or shell polling; all commands remain unexecuted. With publish approval pending, ask "Publish, or Not now?" directly, not later.
  - Context authoring uses `references/targets/` for target guides and persistence, `references/types/` for authoring playbooks, and `references/sources/` for evidence, all under `skills/context-authoring-cli/`. Follow `references/approval-review.md` for batch presentation and per-item revisions; approval remains bound to exact content, action, target, stored version and required evidence.
  - Data Agent template reviews stop before creating an approved plan or composing a payload until exact user approval, including offline/local work. Local simulation approval never authorizes a Fabric save or publish.
  - For context-authoring efficiency, use linked shared-reference sections and documented script interfaces, batch independent reads, and retain full evidence in files. For model topics, scope named-model resolution to the supplied workspace, use the review command's returned topic_versions, and prefer guarded post-approval execution in one tool call. Check the current action every turn: require successful permission evidence before create/update/re-save approval and generate versions for each review, including deletion. Waiting for approval is not draft-only. Explicit draft-only replies stop at the unsaved draft and limitations, without a save invitation. Never batch across approval gates or omit drift and post-save checks.
  - Data Agent templates retain the original environment and cross-workspace source identity; enum values are strings, so use an integer or number parameter for numeric comparisons. Verify saves and publication with fresh reads, not cached inspection.
  - Offline context plans retain target safety boundaries; unsupported Data Agent configuration writes need a documented owner, not an inferred source-skill handoff.
  - Resolve context-authoring references from the installed skill directory, not the working directory. Data Agent workflow explanations batch-read the target guide, template playbook and API reference. Helpers are Python 3 standard-library scripts called through `az rest`, with no PowerShell dependency; use their documented commands or `--help`, never helper source.
  - Explicitly selected healthy semantic-model topics may be re-saved unchanged, with separate exact approval and all normal permission, evidence, drift, and verification gates.
  - The focused `fabric-iq` plugin includes only `fabriciq` and `context-authoring-cli`; the full `fabric-skills` plugin includes `fabriciq` but not `context-authoring-cli`. Use external skills by name only when available: `semantic-model-authoring` for model edits, optional `sqldw-cli` before existing SQL fallbacks, and required `eventhouse-cli` for KQL validation. Missing prerequisites block the affected workflow; never auto-install or guess cross-plugin file paths. Prep for AI selection changes remain user-configured in Power BI; inspecting available evidence does not guarantee selection verification.
- **Data Agent Evaluation**: Testing and validating Data Agent accuracy
  - Docs: https://learn.microsoft.com/en-us/fabric/data-science/fabric-data-agent-sdk

### Variable Library (CI/CD)
- **Variable Library**: parameterize workspaces across environments (dev/test/prod) via named variables and value sets
  - Authoring skill: `skills/variable-library-cli/SKILL.md` — definitions, value sets, active value set item state, and VL-side consumer wiring via the item-definition REST API
  - Docs: https://learn.microsoft.com/en-us/fabric/cicd/variable-library/variable-library-overview

### Microsoft Fabric Plan
- **Fabric Plan**: create, rename and delete Plan items; inspect saved definitions; and produce read-only narratives. Editor/selection changes, visual edits, model rebinding, and saving a narrative/visual/definition change are unsupported.
  - Skill: `skills/plan-cli/SKILL.md`
  - Authoring mode: Create/Update/Delete the Plan item (`references/authoring.md`). No `definition` in create, no `updateMetadata`; echo the resolved `displayName` + `id` before a destructive or renaming call, and ask first when the target or intent is ambiguous.
  - Apply Plan guidance before registered reads, including partial or failed results. For JSON-only requests, call tools silently and preserve raw JSON on errors and follow-ups; unavailable values are null, not a successful empty map.
  - Use supplied values or completed authorized read results without refetching. If current values are missing, use only an available registered host read capability with its actual schema, scope and pagination contract; otherwise report the missing capability or ask for data.
  - Never fall back to terminal REST, SQL, FabricIQ or independent semantic-model queries for narrative values. Use indexed guidance and the user's authorized inputs only.
  - Narratives start with plain text, followed by concise findings with bold key evidence. Honor requested formats; JSON-only answers are one raw object without fences or progress prose. Do not default to headings or tables. Before sending prose, check both each requested bold label and its complete formatted value, without another tool call.
  - Preserve per-visual attribution, units, signs, filters, aggregation levels and coverage. Shares and derived figures must be supplied or returned, not merely computable. Do not calculate new totals or ratios, invent causes, imply live retrieval of supplied data or treat missing/failed/empty results as zero business totals.
  - Definition reads use the public Fabric Get Definition API and shared authentication/LRO guidance, not narrative-data tools. Validate operation identity and completion on the initiating public host without credential redirects; strictly decode JSON and InlineBase64 parts. Saved configuration does not prove measured values or freshness. For supplied exports, reuse the supplied decoder's complete output; do not add extraction commands.
  - Docs: https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/plan-definition

### Git Integration (ALM / CI-CD)
- **Git Integration**: Bind a workspace to source control (Azure DevOps / GitHub) and sync items
  - Operations skill: `skills/git-integration-operations-cli/SKILL.md` — drive the Git lifecycle from CLI (connect, commit, update/pull, sync status, resolve conflicts, disconnect, service-principal sync) via `fab api` with `az rest` fallback

### Cost Estimation & Migration Planning
- **Fabric Cost Estimation**: E2E skill for capacity sizing, billing mode strategy, workload CU equivalence
  - Skill: `skills/e2e-fabric-cost-estimation/SKILL.md` — estimate Fabric capacity costs, SKU sizing, RI analysis
  - Uses Azure Retail Prices API (public) and Cost Management API (auth required)
- **Synapse Migration**: `skills/synapse-migration/SKILL.md` — migrate Synapse Spark, Lake Database/HMS, Dedicated SQL Pool schema and procedures, and explicitly approved dependent procedure callers to Fabric

## Best Practices

### Must
- Use Delta Lake format for Lakehouse tables
- Include time filters in KQL queries (`where Timestamp > ago(...)`)
- Use `has` over `contains` for indexed string search in KQL
- Use idempotent KQL commands (`.create-merge table`, `.create-or-alter function`)
- Handle credentials via environment variables or Key Vault
- Use parameterized notebooks and pipelines

### Prefer
- Medallion architecture (Bronze/Silver/Gold) for data organization
- REST APIs for programmatic management
- Incremental processing over full refreshes
- mssparkutils for Fabric-specific notebook operations

### Avoid
- Hardcoded workspace/item IDs
- SELECT * without LIMIT on large tables
- Long-running transactions in Warehouse
- Unbounded streaming queries
