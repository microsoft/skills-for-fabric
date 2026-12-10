# SQL Database in Fabric — Operations Query Reference

Diagnostic T-SQL queries for performance investigation, blocking analysis, Query Store inspection, and resource pressure diagnosis on SQL database in Fabric. All queries are **read-only** (the XE session creation in the blocking section creates a session on the database — see notes there).

> **Engine notes**:
> - Query Store is **always enabled** by default.
> - Auto-tuning (automatic index management) is **on by default** — check `sys.dm_db_tuning_recommendations` before manually creating indexes.
> - Optimized locking is **on by default** — reduces lock memory and eliminates lock escalation.
> - `sys.dm_db_resource_stats` is available (Engine Edition 11) — 15-second granularity, 1-hour retention.
> - Server-scoped DMVs (`sys.dm_os_ring_buffers`, `sys.dm_os_schedulers`, `sys.configurations`) are **not** available.
> - Extended Events are partially supported — use `CREATE EVENT SESSION ... ON DATABASE` (not `ON SERVER`); `ring_buffer` target is reliably available; file targets may have limitations.

The examples assume you have a reusable `$SQLCMD` shell variable for invoking `sqlcmd` against the target SQL database in Fabric.

---

## Query Store

See `query-reference-query-store.md`: Top Resource-Consuming Queries — By Duration (Last Hour); Top Resource-Consuming Queries — By Logical IO (Last Hour); Top Resource-Consuming Queries.

## Volatile Query Detection (Coefficient of Variation)

Identifies queries with inconsistent performance — the first diagnostic step when users report intermittent slowness. CV% > 100 indicates extreme variability.

```bash
# Adjust DATEADD minutes for lookback window (default: 60 minutes)
$SQLCMD -Q "
SELECT TOP 20
    q.query_id,
    LEFT(qt.query_sql_text, 200) AS sql_text,
    COUNT(DISTINCT p.plan_id) AS plan_count,
    COUNT(rs.runtime_stats_id) AS execution_intervals,
    CAST(MIN(rs.avg_duration / 1000.0) AS NUMERIC(18,1)) AS min_avg_dur_ms,
    CAST(MAX(rs.avg_duration / 1000.0) AS NUMERIC(18,1)) AS max_avg_dur_ms,
    CAST(AVG(rs.avg_duration / 1000.0) AS NUMERIC(18,1)) AS overall_avg_dur_ms,
    CAST(STDEV(rs.avg_duration / 1000.0) AS NUMERIC(18,1)) AS stddev_dur_ms,
    CAST(
        CASE WHEN AVG(rs.avg_duration) > 0
             THEN (STDEV(rs.avg_duration) / AVG(rs.avg_duration)) * 100
             ELSE 0
        END AS NUMERIC(18,1)
    ) AS cv_pct,
    SUM(rs.count_executions) AS total_executions,
    CAST(AVG(rs.avg_logical_io_reads) AS NUMERIC(18,1)) AS avg_logical_reads,
    CAST(AVG(rs.avg_cpu_time / 1000.0) AS NUMERIC(18,1)) AS avg_cpu_ms
FROM sys.query_store_query q
JOIN sys.query_store_query_text qt ON q.query_text_id = qt.query_text_id
JOIN sys.query_store_plan p ON q.query_id = p.query_id
JOIN sys.query_store_runtime_stats rs ON p.plan_id = rs.plan_id
JOIN sys.query_store_runtime_stats_interval rsi ON rs.runtime_stats_interval_id = rsi.runtime_stats_interval_id
WHERE rsi.start_time >= DATEADD(MINUTE, -60, GETUTCDATE())
    AND q.is_internal_query = 0
GROUP BY q.query_id, qt.query_sql_text
HAVING COUNT(rs.runtime_stats_id) >= 2
ORDER BY cv_pct DESC
" -W
```

### Interpreting CV%

| CV% Range | Interpretation | Likely Causes |
|-----------|---------------|---------------|
| < 50% | Moderate variability | Normal fluctuation, minor contention |
| 50–100% | High variability | Blocking, plan changes, resource pressure |
| > 100% | Extreme variability | Severe blocking, plan regression, parameter sniffing |

**Plan Count > 1**: Multiple execution plans detected — strong indicator of plan regression or parameter sniffing.

---

## Wait Category Analysis

Determines WHY queries are slow. Run after volatile query detection to identify the root cause category.

```bash
$SQLCMD -Q "
SELECT TOP 20
    q.query_id,
    LEFT(qt.query_sql_text, 200) AS sql_text,
    ws.wait_category_desc AS wait_category,
    SUM(ws.total_query_wait_time_ms) AS total_wait_ms,
    SUM(ws.total_query_wait_time_ms) * 100.0
        / NULLIF(SUM(SUM(ws.total_query_wait_time_ms)) OVER (PARTITION BY q.query_id), 0)
        AS wait_pct_of_query_total,
    COUNT(DISTINCT p.plan_id) AS plan_count
FROM sys.query_store_query q
JOIN sys.query_store_query_text qt ON q.query_text_id = qt.query_text_id
JOIN sys.query_store_plan p ON q.query_id = p.query_id
JOIN sys.query_store_wait_stats ws ON p.plan_id = ws.plan_id
JOIN sys.query_store_runtime_stats_interval rsi ON ws.runtime_stats_interval_id = rsi.runtime_stats_interval_id
WHERE rsi.start_time >= DATEADD(MINUTE, -60, GETUTCDATE())
    AND q.is_internal_query = 0
GROUP BY q.query_id, qt.query_sql_text, ws.wait_category_desc
ORDER BY total_wait_ms DESC
" -W
```

### Root Cause Decision Tree

| Dominant Wait Category | Root Cause | Next Steps |
|---|---|---|
| **Lock** | Blocking — queries waiting for locks held by other sessions | Run [Live Blocking](#live-blocking) queries below |
| **CPU** | CPU contention — plan regressions, parameter sniffing, expensive queries | Check plan count > 1; consider `sp_query_store_force_plan` |
| **IO** | IO contention — missing indexes, table scans, large reads | Check missing index DMVs; review logical reads |
| **Memory** | Memory grant issues — bad cardinality estimates, sort/hash spills | Update statistics; check execution plans for warnings |
| **Network** | Network latency — large result sets | Reduce result set sizes; add pagination |

---

## Recently Regressed Queries

Compares last hour vs prior 24 hours to find queries whose performance has degraded.

```bash
$SQLCMD -Q "
;WITH Last24Hours AS (
    SELECT qsq.query_id,
        LEFT(qst.query_sql_text, 200) AS query_text,
        AVG(rs.avg_duration) AS avg_duration,
        AVG(rs.avg_logical_io_reads) AS avg_io,
        SUM(rs.count_executions) AS total_executions
    FROM sys.query_store_query qsq
    JOIN sys.query_store_query_text qst ON qsq.query_text_id = qst.query_text_id
    JOIN sys.query_store_plan qsp ON qsq.query_id = qsp.query_id
    JOIN sys.query_store_runtime_stats rs ON qsp.plan_id = rs.plan_id
    WHERE rs.last_execution_time BETWEEN DATEADD(HOUR, -25, GETUTCDATE()) AND DATEADD(HOUR, -1, GETUTCDATE())
    GROUP BY qsq.query_id, qst.query_sql_text
),
LastHour AS (
    SELECT qsq.query_id,
        AVG(rs.avg_duration) AS avg_duration,
        AVG(rs.avg_logical_io_reads) AS avg_io,
        SUM(rs.count_executions) AS total_executions
    FROM sys.query_store_query qsq
    JOIN sys.query_store_query_text qst ON qsq.query_text_id = qst.query_text_id
    JOIN sys.query_store_plan qsp ON qsq.query_id = qsp.query_id
    JOIN sys.query_store_runtime_stats rs ON qsp.plan_id = rs.plan_id
    WHERE rs.last_execution_time > DATEADD(HOUR, -1, GETUTCDATE())
    GROUP BY qsq.query_id, qst.query_sql_text
)
SELECT TOP 20
    h.query_id, h.query_text,
    CAST(h.avg_duration / 1000.0 AS NUMERIC(18,1)) AS baseline_avg_dur_ms,
    CAST(l.avg_duration / 1000.0 AS NUMERIC(18,1)) AS recent_avg_dur_ms,
    CAST(CASE WHEN h.avg_duration = 0 THEN 0
         ELSE ((l.avg_duration - h.avg_duration) / h.avg_duration) * 100
    END AS NUMERIC(18,1)) AS duration_change_pct,
    CAST(CASE WHEN h.avg_io = 0 THEN 0
         ELSE ((l.avg_io - h.avg_io) / h.avg_io) * 100
    END AS NUMERIC(18,1)) AS io_change_pct
FROM Last24Hours h
JOIN LastHour l ON h.query_id = l.query_id
WHERE CASE WHEN h.avg_duration = 0 THEN 0
           ELSE ((l.avg_duration - h.avg_duration) / h.avg_duration) * 100 END > 10
ORDER BY duration_change_pct DESC
" -W
```

---

## Multi-Plan Queries (Plan Instability)

Identifies queries with multiple execution plans — indicates parameter sniffing or plan regression.

```bash
$SQLCMD -Q "
SELECT q.query_id,
    LEFT(qt.query_sql_text, 200) AS sql_text,
    COUNT(DISTINCT p.plan_id) AS plan_count,
    MIN(p.plan_id) AS min_plan_id,
    MAX(p.plan_id) AS max_plan_id,
    SUM(rs.count_executions) AS total_executions
FROM sys.query_store_query q
JOIN sys.query_store_query_text qt ON q.query_text_id = qt.query_text_id
JOIN sys.query_store_plan p ON q.query_id = p.query_id
JOIN sys.query_store_runtime_stats rs ON p.plan_id = rs.plan_id
WHERE rs.last_execution_time > DATEADD(DAY, -7, GETUTCDATE())
    AND q.is_internal_query = 0
GROUP BY q.query_id, qt.query_sql_text
HAVING COUNT(DISTINCT p.plan_id) > 1
ORDER BY plan_count DESC
" -W
```

---

## Query Store Configuration Check

```bash
$SQLCMD -Q "
SELECT actual_state_desc, desired_state_desc,
    query_capture_mode_desc, size_based_cleanup_mode_desc,
    current_storage_size_mb, max_storage_size_mb,
    stale_query_threshold_days, max_plans_per_query
FROM sys.database_query_store_options
" -W
```

---

## CPU Pressure Investigation

### Step 1: Confirm CPU Pressure

```bash
$SQLCMD -Q "
;WITH CteCPULast AS (
    SELECT
        MIN(end_time) AS window_start_utc,
        MAX(end_time) AS window_end_utc,
        AVG(avg_cpu_percent) AS avg_cpu_percent,
        MAX(avg_cpu_percent) AS max_cpu_percent,
        CASE WHEN AVG(avg_cpu_percent) >= 80 THEN 'CPU pressure likely'
             ELSE 'No strong sustained pressure in last 10m'
        END AS sustained_cpu_assessment
    FROM sys.dm_db_resource_stats
    WHERE end_time >= DATEADD(MINUTE, -10, SYSUTCDATETIME())
)
SELECT * FROM CteCPULast WHERE avg_cpu_percent > 80
" -W
```

No rows = no sustained CPU pressure. Expand the lookback or proceed to Query Store historical analysis.

### Step 2: Real-Time CPU Consumers

```bash
$SQLCMD -Q "
SELECT TOP 10
    req.session_id,
    req.status,
    req.cpu_time AS cpu_time_ms,
    req.total_elapsed_time AS elapsed_time_ms,
    (req.total_elapsed_time - req.cpu_time) AS non_cpu_time_ms,
    CAST((req.total_elapsed_time - req.cpu_time) * 1.0
        / NULLIF(req.cpu_time, 0) AS DECIMAL(10,2)) AS non_cpu_to_cpu_ratio,
    req.dop,
    req.wait_type,
    req.wait_time AS wait_time_ms
FROM sys.dm_exec_requests req
JOIN sys.dm_exec_sessions s ON req.session_id = s.session_id
WHERE req.session_id <> @@SPID
    AND s.is_user_process = 1
    AND req.cpu_time > 1000
ORDER BY req.cpu_time DESC
" -W
```

### Step 3: CPU Consumers with SQL Text

```bash
$SQLCMD -Q "
SELECT TOP 10
    req.session_id,
    req.cpu_time AS cpu_time_ms,
    req.total_elapsed_time AS elapsed_time_ms,
    req.logical_reads,
    req.dop,
    req.wait_type,
    REPLACE(REPLACE(
        SUBSTRING(st.text,
            (req.statement_start_offset / 2) + 1,
            ((CASE req.statement_end_offset WHEN -1 THEN DATALENGTH(st.text)
              ELSE req.statement_end_offset END - req.statement_start_offset) / 2) + 1),
        CHAR(10), ' '), CHAR(13), ' ') AS statement_text
FROM sys.dm_exec_requests req
JOIN sys.dm_exec_sessions s ON req.session_id = s.session_id
CROSS APPLY sys.dm_exec_sql_text(req.sql_handle) st
WHERE req.session_id <> @@SPID
    AND s.is_user_process = 1
    AND req.cpu_time > 1000
ORDER BY req.cpu_time DESC
" -W
```

### Step 4: CPU Usage Trend (Last Hour)

```bash
$SQLCMD -Q "
SELECT end_time,
    avg_cpu_percent,
    avg_data_io_percent,
    avg_log_write_percent,
    avg_memory_usage_percent
FROM sys.dm_db_resource_stats
WHERE end_time >= DATEADD(HOUR, -1, SYSUTCDATETIME())
ORDER BY end_time
" -W
```

---

## IO Pressure Investigation

### Step 1: Confirm IO Pressure

```bash
$SQLCMD -Q "
;WITH CteIOLast AS (
    SELECT
        MIN(end_time) AS window_start_utc,
        MAX(end_time) AS window_end_utc,
        AVG(avg_data_io_percent) AS avg_data_io_percent,
        MAX(avg_data_io_percent) AS max_data_io_percent,
        AVG(avg_log_write_percent) AS avg_log_write_percent,
        MAX(avg_log_write_percent) AS max_log_write_percent,
        CASE
            WHEN AVG(avg_data_io_percent) >= 80 THEN 'Data IO pressure likely'
            WHEN AVG(avg_log_write_percent) >= 80 THEN 'Log IO pressure likely'
            ELSE 'No strong sustained IO pressure in last 10m'
        END AS sustained_io_assessment
    FROM sys.dm_db_resource_stats
    WHERE end_time >= DATEADD(MINUTE, -10, SYSUTCDATETIME())
)
SELECT * FROM CteIOLast
" -W
```

### Step 2: Real-Time IO Consumers

```bash
$SQLCMD -Q "
SELECT TOP 10
    req.session_id,
    req.status,
    req.logical_reads,
    req.reads AS physical_reads,
    req.writes AS physical_writes,
    CAST(req.logical_reads * 1.0
        / NULLIF(DATEDIFF(SECOND, req.start_time, GETDATE()), 0)
        AS DECIMAL(18,2)) AS logical_reads_per_sec,
    req.wait_type,
    req.wait_time AS wait_time_ms,
    req.wait_resource
FROM sys.dm_exec_requests req
JOIN sys.dm_exec_sessions s ON req.session_id = s.session_id
WHERE req.session_id <> @@SPID
    AND s.is_user_process = 1
    AND req.logical_reads > 10000
ORDER BY req.logical_reads DESC
" -W
```

### Step 3: IO Consumers with SQL Text

```bash
$SQLCMD -Q "
SELECT TOP 10
    req.session_id,
    req.logical_reads,
    req.reads AS physical_reads,
    req.writes AS physical_writes,
    req.wait_type,
    REPLACE(REPLACE(
        SUBSTRING(st.text,
            (req.statement_start_offset / 2) + 1,
            ((CASE req.statement_end_offset WHEN -1 THEN DATALENGTH(st.text)
              ELSE req.statement_end_offset END - req.statement_start_offset) / 2) + 1),
        CHAR(10), ' '), CHAR(13), ' ') AS statement_text
FROM sys.dm_exec_requests req
JOIN sys.dm_exec_sessions s ON req.session_id = s.session_id
CROSS APPLY sys.dm_exec_sql_text(req.sql_handle) st
WHERE req.session_id <> @@SPID
    AND s.is_user_process = 1
    AND req.logical_reads > 10000
ORDER BY req.logical_reads DESC
" -W
```

---

## Missing Index Analysis

> **Always check auto-tuning recommendations first.** Auto-tuning automatically creates and drops indexes — manually creating an index that auto-tuning would create wastes effort.

### Auto-Tuning Recommendations (Check First)

```bash
$SQLCMD -Q "
SELECT name, reason, score,
    JSON_VALUE(state, '$.currentValue') AS state,
    JSON_VALUE(details, '$.indexName') AS suggested_index,
    JSON_VALUE(details, '$.schema') AS schema_name,
    JSON_VALUE(details, '$.table') AS table_name
FROM sys.dm_db_tuning_recommendations
WHERE JSON_VALUE(state, '$.currentValue') = 'Active'
ORDER BY score DESC
" -W
```

### DMV Missing Index Recommendations

```bash
$SQLCMD -Q "
SELECT TOP 20
    CONVERT(DECIMAL(18,2), migs.user_seeks * migs.avg_total_user_cost * (migs.avg_user_impact * 0.01)) AS index_advantage,
    migs.last_user_seek,
    mid.[statement] AS [table],
    mid.equality_columns,
    mid.inequality_columns,
    mid.included_columns,
    migs.user_seeks,
    migs.avg_total_user_cost
FROM sys.dm_db_missing_index_group_stats migs
JOIN sys.dm_db_missing_index_groups mig ON migs.group_handle = mig.index_group_handle
JOIN sys.dm_db_missing_index_details mid ON mig.index_handle = mid.index_handle
WHERE mid.database_id = DB_ID()
ORDER BY index_advantage DESC
" -W
```

### Missing Indexes for a Specific Table

```bash
# Replace 'dbo.Orders' with target table
$SQLCMD -Q "
SELECT TOP 10
    CONVERT(DECIMAL(18,2), migs.user_seeks * migs.avg_total_user_cost * (migs.avg_user_impact * 0.01)) AS index_advantage,
    mid.equality_columns,
    mid.inequality_columns,
    mid.included_columns,
    migs.user_seeks
FROM sys.dm_db_missing_index_group_stats migs
JOIN sys.dm_db_missing_index_groups mig ON migs.group_handle = mig.index_group_handle
JOIN sys.dm_db_missing_index_details mid ON mig.index_handle = mid.index_handle
WHERE mid.database_id = DB_ID()
    AND mid.[statement] LIKE '%Orders%'
ORDER BY index_advantage DESC
" -W
```

---

## Statistics Staleness Check

Identifies statistics that may need updating based on modification percentage.

```bash
# Adjust thresholds: @min_rows (100000), @pct_threshold (10.00)
$SQLCMD -Q "
SELECT
    SCHEMA_NAME(so.schema_id) AS [schema],
    so.name AS [table],
    ss.name AS statistic_name,
    sp.last_updated,
    sp.rows AS rows_in_table,
    sp.rows_sampled,
    CAST(100 * sp.rows_sampled / sp.rows AS DECIMAL(18,2)) AS pct_sampled,
    sp.modification_counter AS row_modifications,
    CAST(100.0 * sp.modification_counter / sp.rows AS DECIMAL(18,2)) AS pct_changed
FROM sys.objects so
JOIN sys.stats ss ON so.object_id = ss.object_id
JOIN sys.schemas sch ON so.schema_id = sch.schema_id
OUTER APPLY sys.dm_db_stats_properties(so.object_id, ss.stats_id) sp
WHERE so.type IN ('U','V')
    AND sp.rows >= 100000
    AND (CAST(100.0 * sp.modification_counter / sp.rows AS DECIMAL(18,2))) >= 10.00
ORDER BY pct_changed DESC
" -W
```

---

## Resource Usage Overview

```bash
# Last 30 minutes of resource usage
$SQLCMD -Q "
SELECT end_time,
    avg_cpu_percent,
    avg_data_io_percent,
    avg_log_write_percent,
    avg_memory_usage_percent,
    max_worker_percent,
    max_session_percent
FROM sys.dm_db_resource_stats
WHERE end_time >= DATEADD(MINUTE, -30, SYSUTCDATETIME())
ORDER BY end_time
" -W
```

---

## Table Access Patterns

See `query-reference-query-store.md`.

## Live Blocking

See `query-reference-query-store.md`: Blocked Sessions; Head Blocker Details; Blocking Chain Hierarchy.

## Blocking — Setup Extended Events Session

See `query-reference-query-store.md`: Create Session to Capture a Suspect Query; Read XE Session Data; Clean Up XE Session.
