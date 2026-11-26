# Native Lakehouse dbt and Airflow orchestration

## Select the execution engine, not just the project location

| Target | Adapter | SQL dialect | Materialized output |
|---|---|---|---|
| Fabric Warehouse | `dbt-fabric` | T-SQL | Warehouse tables |
| Fabric Lakehouse | `dbt-fabricspark` | Spark SQL via Fabric Livy | Delta tables in OneLake |

`project.projectType` describes where the **project files** live; it does not
select the transformation engine. A project stored in a Lakehouse can still
target a Warehouse. The Lakehouse SQL analytics endpoint is read-only for table
data and cannot execute dbt writes.

As of 2026-11-26, the documented managed runtime V1.0 includes dbt Core 1.11,
Python 3.12, `dbt-fabric` 1.10.0 and `dbt-fabricspark` 1.12.2. Consult the
[runtime matrix](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-overview#supported-adapters-and-runtime)
before pinning assumptions; these are managed-runtime versions, not a request
to install adapters locally.

For a Lakehouse target, select **Fabric Lakehouse** in the dbt job's adapter
settings and choose the target Lakehouse. Retrieve its saved definition using
[definition-workflow.md](definition-workflow.md), preserve the profile and
connection fields, and overlay the project. Do not invent a Lakehouse
`profileType` or reuse the Warehouse `properties.typeProperties` template:
the public definition article does not establish that Lakehouse profile shape.
For fully automated creation without a verified template, state the blocker and
request an existing configured definition or finish adapter setup in the UI.

## Layered SQL project

Use a project name that matches the key under `models` and `seeds`. Confirm
adapter schema behavior instead of assuming that folder names become schemas.

```yaml
name: analytics_project
version: 1.0.0
config-version: 2
profile: analytics_project
model-paths: ["models"]
seed-paths: ["seeds"]
models:
  analytics_project:
    staging:
      +schema: silver
      +materialized: view
    marts:
      +schema: gold
      +materialized: table
seeds:
  analytics_project:
    +schema: bronze
```

Use small seeds only for static reference data or demonstrations, not bulk
production ingestion. Use `ref()` between models; add `not_null`, `unique`, and
relationship tests on the relevant keys. Confirm that Spark staging views are
visible on the intended consumption surface; Direct Lake consumes curated
physical Delta tables, not Spark views.

## Orchestrate the existing native job

Use the Fabric Airflow provider to trigger the **native dbt job**, not a local
dbt CLI subprocess. Attach an authorized Fabric connection to the Airflow item.
For Fabric-managed connections, use its connection **GUID**, not its display
name; ordinary Airflow UI connection IDs are a different resolution path.
Enable triggers in the Airflow environment before using `deferrable=True`.

```python
from datetime import datetime, timedelta

from airflow import DAG
from airflow.providers.microsoft.fabric.operators.run_item import MSFabricRunJobOperator

with DAG(
    dag_id="orchestrate_native_dbt",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
) as dag:
    run_dbt_build = MSFabricRunJobOperator(
        task_id="run_dbt_build",
        fabric_conn_id="<fabric-connection-guid>",
        workspace_id="<workspace-guid>",
        item_id="<dbt-job-guid>",
        job_type="DataBuildToolJob",
        wait_for_termination=True,
        deferrable=True,
    )
```

The provider's `job_type="DataBuildToolJob"` is the working native-job pattern;
do not reject it based on the older REST `jobType=Execute` example. These values
are version/surface-specific: inspect the deployed provider and job definition
when troubleshooting a mismatch. Do not silently try multiple run requests,
which can duplicate execution.

The DAG above runs dbt only. It **does not refresh a semantic model**.
If requested, hand off Direct Lake model creation, framing/refresh, and DAX
verification to `semantic-model-authoring`. Make downstream refresh depend on
successful dbt termination, not just an accepted trigger.

## Verify the actual outputs

Check the dbt job's terminal status, failed/skipped models, and tests; then
validate target row counts, key uniqueness, nulls, orphan foreign keys, and
business aggregates. For a Lakehouse, verify that curated tables are Delta.
For Airflow, confirm the task links to the expected dbt job instance and the DAG
finished successfully. For Direct Lake, separately verify relationships,
measures, framing/refresh and DAX results against the curated tables. Do not
substitute counts from a demonstration or claim live execution from saved logs.

Sources:
- [Common dbt job patterns](https://learn.microsoft.com/en-us/fabric/data-factory/common-dbt-job-patterns)
- [Configure a dbt job](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-configure)
- [Run Fabric items with Airflow](https://learn.microsoft.com/en-us/fabric/data-factory/apache-airflow-jobs-run-fabric-item-job)
- [Fabric Airflow provider: job types and GUID secrets backend](https://pypi.org/project/apache-airflow-providers-microsoft-fabric/)
