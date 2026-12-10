<!-- Mode reference for the `spark-cli` skill. Loaded on demand from `skills/spark-cli/SKILL.md` when the request matches the `authoring` mode. -->

# Spark Authoring — CLI Skill

This skill covers two complementary areas: (1) **managing Fabric Spark artifacts via REST APIs** (workspaces, lakehouses, notebooks, jobs, pipelines) and (2) **writing code inside Fabric Notebook cells** (PySpark, Scala, SparkR, SQL with correct lakehouse access, notebookutils, and Spark configuration). For notebook code authoring fundamentals and shared modules, MUST see [SPARK-NOTEBOOK-AUTHORING-CORE.md](../../../common/SPARK-NOTEBOOK-AUTHORING-CORE.md).

## Contents

- [Notebook Codegen Invariants](#notebook-codegen-invariants)
- [Where to Look](#where-to-look)
- [Must/Prefer/Avoid](#mustpreferavoid)
- [RULES — Read these first, follow them always](#rules--read-these-first-follow-them-always)
- [Notebook Codegen Quick Rules](#notebook-codegen-quick-rules)

## Notebook Codegen Invariants

Apply these before following any deeper link; the shared `common/` modules might not be present in a packaged skill runtime.

- **Offline notebook code generation:** read bundled resources once, then return code. State undocumented-API limits; do not search for alternatives. AI Functions alone may read [linked official setup/model docs](ai-functions.md), without authentication, discovery or execution.
- **Pipeline detection:** use `context = notebookutils.runtime.context`, then read `context["isForPipeline"]` and `context["currentWorkspaceId"]`. Do not parse the context as JSON or infer pipeline execution from `currentJobType`.
- **Built-in resources:** use `notebookutils.nbResPath` with `/builtin/`; Spark paths require the `file:` prefix, for example `f"file:{notebookutils.nbResPath}/builtin/config.json"`. Do not invent `notebookutils.resources.getPath`.
- **Variable Libraries:** use `library = notebookutils.variableLibrary.getLibrary("AppConfig")`, then read variables through dot notation such as `library.lakehouse_name` and `library.enable_feature`.
- **Default lakehouse in `%%configure`:** for session-scoped attachment, use the documented `defaultLakehouse` object in the first `%%configure` cell, for example `"defaultLakehouse": {"name": "LakehouseName"}`. Notebook `metadata.dependencies.lakehouse` is the persistent definition binding; do not claim `%%configure` lacks a lakehouse option.
- **Session memory and native execution:** put `%%configure` in the first cell, keep `driverMemory` and `executorMemory` at the JSON top level, and set `"spark.native.enabled": "true"` under `conf`. Native execution must be enabled before the Spark session starts.
- **Cross-workspace Spark SQL:** use the four-part backtick-qualified name `` `workspace`.`lakehouse`.`schema`.`table` ``.
- **Non-default ABFSS paths:** obtain the endpoint with `notebookutils.conf.get("trident.onelake.endpoint")` and keep the identifier order exact: `abfss://{workspaceId}@{endpoint}/{lakehouseId}/Tables/...`. The workspace ID is the authority before `@`; the lakehouse ID is the first path segment after the endpoint. Do not reverse them or hardcode `onelake.dfs.fabric.microsoft.com`.
- **Fabric connections:** copy the exact API spelling `credential = notebookutils.connections.getCredential("{connectionId}")` for PostgreSQL, Azure SQL, S3, and other Fabric-managed connections. Do not rename `notebookutils`, substitute `credentials.getConnectionString`, or hardcode credentials.
- **Large cross-lakehouse copies:** use `notebookutils.fs.fastcp(...)`, not `fs.cp(...)`.
- **ABFSS identifiers:** never mix a workspace ID with a lakehouse name. When notebook code receives a workspace ID plus lakehouse name, it MUST acquire a Fabric token with `notebookutils.credentials.getToken("pbi")`, list `/v1/workspaces/{workspaceId}/lakehouses`, select the exact `displayName`, fail if it is missing or ambiguous, and use the returned lakehouse ID in the ABFSS path. Do not send the user to the portal, leave an ID placeholder, ask for an ID the API can resolve, or switch to all-name syntax.

## Where to Look

Open only the row you need, once, end to end. Workspace and item IDs need no extra file: use the CRITICAL NOTES recipe in SKILL.md.

| Need | Read |
|---|---|
| Any notebook cell code | [SPARK-NOTEBOOK-AUTHORING-CORE.md](../../../common/SPARK-NOTEBOOK-AUTHORING-CORE.md) (Rule 4) plus the Codegen Invariants and Quick Rules in this file |
| Remote notebook edits: getDefinition / updateDefinition, default lakehouse binding, `runMultiple` DAG, public URL ingestion | [notebook-api-operations.md](authoring/resources/notebook-api-operations.md) |
| Data engineering patterns, Delta best practices, Runtime 2.0 features | [data-engineering-patterns.md](authoring/resources/data-engineering-patterns.md) |
| Parameterization, Variable Library, local testing, debugging | [development-workflow.md](authoring/resources/development-workflow.md) |
| Workspace and lakehouse provisioning, pipeline design, CI/CD | [infrastructure-orchestration.md](authoring/resources/infrastructure-orchestration.md) |
| MLV design / incremental-refresh readiness | [materialized-lake-view-patterns.md](authoring/resources/materialized-lake-view-patterns.md), [mlv-incremental-refresh-patterns.md](authoring/resources/mlv-incremental-refresh-patterns.md) |
| Schedule, trigger, monitor or cancel MLV refreshes | [the `mlv` mode](mlv.md) |
| Copy-paste starters: workspace + lakehouse, schemas, MLV create/refresh, Lakehouse Livy session, Spark performance configs | [authoring/quick-start-examples.md](authoring/quick-start-examples.md) |
| Lakehouse / notebook management, CI/CD, IaC, performance tuning, authoring gotchas | [SPARK-AUTHORING-CORE.md](../../../common/SPARK-AUTHORING-CORE.md) |
| Definition envelope, per-item-type definitions, Variable Library definition | [ITEM-DEFINITIONS-CORE.md](../../../common/ITEM-DEFINITIONS-CORE.md) |
| Topology, environment URLs, auth, pagination, LRO, throttling, OneLake, jobs, capacity | [COMMON-CORE.md](../../../common/COMMON-CORE.md), [COMMON-CLI.md](../../../common/COMMON-CLI.md) |

**Shared-doc facts you usually need (no file to open):**

- `az rest` against Fabric: always pass `--resource https://api.fabric.microsoft.com`; a wrong token audience returns 401.
- OneLake data access needs a `storage.azure.com` token and `curl`, not `az rest`.
- Job schedules live at `/jobs/{jobType}/schedules` and require `endDateTime`.
- `getDefinition` needs an empty body (`--body '{}'`) and `?format=ipynb`; a `Succeeded` LRO from `updateDefinition` is sufficient proof of the write.
- Variable Library in notebooks: `getLibrary()` plus dot notation; in pipelines, `libraryVariables`.

## Must/Prefer/Avoid

### MUST DO
- **Check for recent jobs BEFORE creating new notebook runs** — Query job instances from last 5 minutes; if recent job exists, monitor it instead of creating duplicate
- **Capture job instance ID immediately after POST** — Store job ID before any other operations to enable proper monitoring
- **Verify workspace capacity assignment** before operations — Workspace must have capacity assigned and active
- **When user provides a public data URL, follow the Public URL Data Ingestion policy** — keep detailed behavior in the linked resource section to avoid drift/duplication
- **Format notebook cells correctly** — Each line in cell source array MUST end with `\n` to prevent code merging
- **Use correct Lakehouse Livy session body format** — Send a FLAT JSON with `name`, `driverMemory`, `driverCores`, `executorMemory`, `executorCores`. Do NOT wrap in `{"payload": ...}` or send only `{"kind": "pyspark"}` — that causes HTTP 500. Use valid memory values (28g, 56g, 112g, 224g). See the Create Lakehouse Livy Session example in [authoring/quick-start-examples.md](authoring/quick-start-examples.md) and SPARK-CONSUMPTION-CORE.md.
- **Bound live MLV Livy execution end to end** — Use one elapsed-time deadline of at most 12 minutes across session readiness and all create/readback statements. Use short one-shot requests with fixed sleeps; stop on terminal states or the deadline and report the last state. Never leave a background job or foreground watcher running.

### PREFER
- **Poll notebook job status with proper intervals** — 10-30 seconds between polls; timeout after reasonable duration (e.g., 30 minutes)
- **Check job history when POST response is unreadable** — If POST returns "No Content" or unreadable response, query recent jobs (last 1 minute) before retrying
- **Use Starter Pool for development** — Development/testing workloads should use `useStarterPool: true`
- **Use Workspace Pool for production** — Production workloads need consistent performance with `useWorkspacePool: true`
- **Enable lakehouse schemas** during creation — Set `creationPayload.enableSchemas: true` for better table organization
- **Implement idempotency checks** — Prevent duplicate operations by checking existing state first

### AVOID
- **Never retry POST with same parameters** — If you have a job ID, only use GET to check status; don't create duplicate job instances
- **Don't skip capacity verification** — Operations will fail if workspace capacity is paused or unassigned
- **Avoid immediate POST retries on failures** — Check for existing/active jobs first to prevent duplicates
- **Don't create new runs if monitoring existing job** — One job at a time; wait for completion before submitting new runs
- **Don't hardcode workspace/lakehouse IDs** — Discover dynamically via item listing or catalog search APIs
- **Own `%%sql` notebook cells here, do not defer to `sqldw-cli`** — a request to "write a %%sql cell" (or any notebook magic cell) is notebook-cell authoring even when the cell queries a lakehouse table. Only route to `sqldw-cli` when the user wants a plain T-SQL query executed against a SQL endpoint, not a notebook cell.
- **Own "run/execute the notebook named X" here** — running a Fabric notebook by name is notebook execution via `POST .../items/{notebookId}/jobs/instances?jobType=RunNotebook`; never invent a `/jobs/RunNotebook/instances` path. This belongs to authoring mode; do not defer to `consumption`, which is only for ad-hoc Livy session code execution.
- **Do NOT use Lakehouse Livy sessions to run a Fabric notebook** — Lakehouse Livy sessions (the public Livy API) are for ad-hoc interactive Spark code execution. To run a notebook as a job, use the Jobs API (`RunNotebook`) which creates a Notebook Spark session internally. See SPARK-AUTHORING-CORE.md § Notebook Execution & Job Management
- **Do NOT schedule MLV refreshes from notebooks** — If the user asks to "schedule MLV refresh", route to [the `mlv` mode](mlv.md) which uses the REST API. Notebook-based `REFRESH MATERIALIZED LAKE VIEW ... FULL` is for one-time manual refresh only, not recurring schedules.

---


## RULES — Read these first, follow them always

> **Rule 1 — Validate prerequisites before operations.**
> Verify workspace has capacity assigned (see COMMON-CORE.md Create Workspace and Capacity Management) and resource IDs exist before attempting operations.
>
> **Rule 2 — Trust updateDefinition success.**
> A `Succeeded` poll result from `updateDefinition` is sufficient confirmation that content and lakehouse bindings persisted. Do NOT call `getDefinition` after every upload — it is an async LRO that adds significant latency. Only use `getDefinition` for its intended purpose: reading current notebook content before making modifications.
>
> **Rule 3 — Prevent duplicate jobs and monitor execution properly.**
> Before submitting new notebook run, ALWAYS check for recent job instances first (last 5 minutes). If recent job exists, monitor it instead of creating duplicate. After submission, capture job instance ID immediately and poll status - never retry POST. See SPARK-AUTHORING-CORE.md Job Monitoring for patterns.
>
> **Rule 4 — For notebook code authoring, MUST follow SPARK-NOTEBOOK-AUTHORING-CORE.md.**
> When writing code inside notebook cells, MUST read [SPARK-NOTEBOOK-AUTHORING-CORE.md](../../../common/SPARK-NOTEBOOK-AUTHORING-CORE.md) first — it defines the code generation approach, rules, and a Module Index linking to detailed guides (lakehouse paths, connections, context, orchestration, etc.). Use the Spark-specific resources in this skill ([data-engineering-patterns.md](authoring/resources/data-engineering-patterns.md), [development-workflow.md](authoring/resources/development-workflow.md)) for Spark-only implementation details. When the task is about Materialized Lake Views, read [materialized-lake-view-patterns.md](authoring/resources/materialized-lake-view-patterns.md) for authoring/design guidance and [mlv-incremental-refresh-patterns.md](authoring/resources/mlv-incremental-refresh-patterns.md) for refresh-readiness analysis.

---

## Notebook Codegen Quick Rules

Quick reference for common notebook-authoring tasks. The shared `common/notebook-authoring/` core (see Rule 4 / [SPARK-NOTEBOOK-AUTHORING-CORE.md](../../../common/SPARK-NOTEBOOK-AUTHORING-CORE.md)) is authoritative; if these ever differ, follow the common core.

| User asks for | Required output pattern |
|---|---|
| `%%sql` / cross-workspace lakehouse query cell | Return a Fabric notebook `%%sql` cell with the four-part backtick-qualified name `` `workspace`.`lakehouse`.`schema`.`table` ``. The workspace belongs in the SQL identifier, not only in an attachment note. This is notebook authoring, not interactive Spark consumption. |
| Non-default lakehouse ABFSS path | Build `abfss://{workspaceId}@{endpoint}/{lakehouseId}/Tables/{schema}/{table}` with `notebookutils.conf.get("trident.onelake.endpoint")`; do not hardcode `onelake.dfs.fabric.microsoft.com`. |
| Large cross-lakehouse file copy | Use `notebookutils.fs.fastcp(...)` with ABFSS source and destination paths. `fs.cp(...)` is not the fastest available method for this request. |
| Workspace ID plus lakehouse name | Generate notebook code that calls `/v1/workspaces/{workspaceId}/lakehouses` with `notebookutils.credentials.getToken("pbi")`, matches the exact `displayName`, rejects zero or multiple matches, and builds the ABFSS URI from the returned ID. Never return a portal lookup, unresolved placeholder, or mixed ID/name path. |
| Pipeline context detection | Use `notebookutils.runtime.context`; include `isForPipeline = context["isForPipeline"]` and read `context["currentWorkspaceId"]`. |
| Built-in notebook resource files with Spark | Use `notebookutils.nbResPath`, `builtin/`, and the `file:` prefix: `spark.read.json(f"file:{notebookutils.nbResPath}/builtin/config.json")`. Spark and `notebookutils.fs` require `file:` for resource-folder local paths. |
| Fabric connections | Use `notebookutils.connections.getCredential("{connectionId}")` directly and show a compact code sample. Do not web-search; keep the answer under the tool/turn budget. |

### Minimal snippets

```python
# Pipeline context
context = notebookutils.runtime.context
isForPipeline = context["isForPipeline"]
workspace_id = context["currentWorkspaceId"]
print(f"isForPipeline={isForPipeline}, workspace_id={workspace_id}")
```

```python
# Spark read from notebook built-in resources
config_df = spark.read.option("multiline", "true").json(
    f"file:{notebookutils.nbResPath}/builtin/config.json"
)
display(config_df)
```

```python
# PostgreSQL through a Fabric connection (fill in connectionId and host/db)
import psycopg2

credential = notebookutils.connections.getCredential("{connectionId}")
conn = psycopg2.connect(
    host="<postgres-host>",
    database="<database>",
    user=credential["username"],
    password=credential["password"],
)
```

---
