# dbt project authoring and operational patterns

Use this alongside the adapter-specific configuration and the complete
definition workflow. Do not convert an unfamiliar source project by merely
changing its adapter name.

## Author or port a project

1. Inspect `dbt_project.yml`, sources, model SQL, macros, packages, tests,
   snapshots and selectors. Confirm the requested grain, target schema and
   selected adapter/runtime.
2. Use `source()` for landed data and `ref()` for model dependencies. Prefer
   staging models for cleaning/types and marts for business entities/aggregates.
   Match the project name with its configuration keys. A `profile:` name in
   project YAML is not a credential or the Fabric connection itself.
3. Validate the SQL dialect and materializations. Warehouse uses restricted
   T-SQL; Lakehouse uses Spark SQL. PostgreSQL, Azure SQL and Snowflake have
   their own type/function rules. Verify package compatibility with the managed
   runtime, rather than installing a new adapter into Fabric or assuming all
   strategies work everywhere.
4. Add focused tests for required keys, uniqueness, accepted values and
   relationships. Use singular SQL tests for business constraints; a test
   returns violating rows, so zero rows means that particular assertion passed.
5. Compile/validate in an authorized environment where supported, then build
   the intended selection. Report actual warnings/errors/skips and verify
   persisted outputs. Do not claim a compile-only run changed tables.

### Minimal model tests

```yaml
version: 2
models:
  - name: fct_transactions
    columns:
      - name: transaction_id
        data_tests:
          - not_null
          - unique
      - name: customer_id
        data_tests:
          - relationships:
              arguments:
                to: ref('dim_customers')
                field: customer_id
```

This `arguments` shape matches current dbt Core conventions; confirm it against
the actual runtime before applying it to older projects. Never copy observed
demo row counts or identifiers into reusable model tests.

## Incremental correctness

Incremental behavior is an **adapter-specific contract**, not an automatic
performance upgrade. Verify strategy support for the adapter version before
choosing `merge`, `delete+insert`, `insert_overwrite`, or `microbatch`.

- Define and test a non-null unique key at the model's grain. Deduplicate the
  incoming batch deterministically before upsert; configuration is not an
  enforced uniqueness constraint.
- Filter on the change/ingestion timestamp appropriate to the source, not
  necessarily the business event date. Retain that timestamp in the target if
  the incremental predicate reads `max(timestamp)` from `this`.
- Handle an existing **empty** target with a type-compatible `coalesce` bound.
  Include timestamp ties (`>=`) when the selected strategy safely updates or
  replaces keys; append-only plus an overlap window creates duplicates.
- Agree on late-arrival/backfill and source-deletion behavior. A strict
  `timestamp > max(timestamp)` misses ties and late records; bounded lookback
  only handles lateness within that window.
- Verify initial/full-refresh, an empty-target rerun, a repeated batch, updated
  rows, tied timestamps and late arrivals. Ask before a full refresh that
  rebuilds production data; do not silently enable it as a fallback.
- Treat schema evolution and snapshots separately. Confirm adapter support,
  invalidation policy, history retention and downstream effects before use.

References: [Incremental models](https://docs.getdbt.com/docs/build/incremental-models),
[incremental strategies](https://docs.getdbt.com/docs/build/incremental-strategy),
[Warehouse adapter](https://docs.getdbt.com/docs/local/connect-data-platform/fabric-setup),
[Lakehouse adapter](https://docs.getdbt.com/docs/local/connect-data-platform/fabricspark-setup).

## Source control and deployment

For in-item projects, preserve all existing definition parts and overlay only
approved files. Exclude generated `target/`, logs, downloaded dependencies,
local credential profiles and secrets. Preview environment-specific connection
and schema changes; read back after deployment before triggering a run.

For GitHub-sourced jobs, edit models in the source repository rather than
uploading `Code/dbt/*` as a second competing source. Current Fabric limitations
require `dbt_project.yml` at the repository root and support a classic PAT for
GitHub authentication. Keep that PAT in the authorized Fabric connection,
never the definition, project or command line logs. Preserve a configured
job's actual project/source fields; do not invent `GitHubSourceControl`
payloads from a UI label or an unmerged skill.

Fabric currently limits project imports to 5,000 files and does not provide
build caching across runs. For larger projects, use the documented GitHub
execution route or split by an intentional ownership/dependency boundary.
Do not assume previous `target/` artifacts are available for state selection.

## Schedules, artifacts and recovery

Use the native **dbt job → Schedule → Add schedule** flow for standalone
recurrence. Confirm interval, start/end dates, time zone, enabled state, target
and overlap/retry policy before saving. For ingestion → dbt → validation →
semantic-model refresh dependencies, use orchestration rather than unrelated
schedules. The Airflow pattern is in [lakehouse-airflow.md](lakehouse-airflow.md).
Do not invent a dbt-specific schedule API or parameters from notebook examples.

Inspect per-model run output and downloaded logs where authorized.
`run_results.json` provides resource statuses/timing and `manifest.json`
provides resource/dependency metadata when those artifacts are present. Cite
the actual run and artifacts, distinguish errors from warnings/skips, and
never interpret missing artifacts as a clean build.

The Fabric UI supports `dbt docs generate` and stores its artifacts in the
run's OneLake `target` folder; it currently does not render them in Fabric.
Download/view with standard dbt documentation tooling as needed. The REST
definition's documented command enum does not include a `docs` operation:
do not invent a REST value for that UI command.

After failure, identify whether compilation, authentication, SQL execution,
tests or orchestration failed. Fix the root cause and confirm the scope of a
rerun. Compilation or a successful trigger alone is not proof of data quality;
do not automatically retry a non-idempotent model or rerun an already active job.

Sources: [Fabric overview and limitations](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-overview),
[commands, schedules and monitoring](https://learn.microsoft.com/en-us/fabric/data-factory/dbt-job-how-to),
[definition contract](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/dbtjob-definition).
