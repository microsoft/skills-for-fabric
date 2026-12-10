# query-reference: Query Store, Table Access Patterns, Live Blocking

> **Read `references/operations/query-reference.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Query Store](#query-store)
- [Top Resource-Consuming Queries — By Duration (Last Hour)](#top-resource-consuming-queries--by-duration-last-hour)
- [Top Resource-Consuming Queries — By Logical IO (Last Hour)](#top-resource-consuming-queries--by-logical-io-last-hour)
- [Top Resource-Consuming Queries — By CPU (Last 24 Hours)](#top-resource-consuming-queries--by-cpu-last-24-hours)
- [Table Access Patterns](#table-access-patterns)
- [Live Blocking](#live-blocking)
- [Blocked Sessions](#blocked-sessions)
- [Head Blocker Details](#head-blocker-details)
- [Blocking Chain Hierarchy](#blocking-chain-hierarchy)
- [Blocking — Setup Extended Events Session](#blocking--setup-extended-events-session)
- [Create Session to Capture a Suspect Query](#create-session-to-capture-a-suspect-query)
- [Read XE Session Data](#read-xe-session-data)
- [Clean Up XE Session](#clean-up-xe-session)

## Query Store

### Top Resource-Consuming Queries — By Duration (Last Hour)

```bash
$SQLCMD -Q "
SELECT TOP 20
    qsq.query_id,
    LEFT(qst.query_sql_text, 200) AS query_text,
    CASE WHEN qsq.object_id = 0 THEN N'Ad-hoc' ELSE OBJECT_NAME(qsq.object_id) END AS object_name,
    CAST(rs.avg_duration / 1000.0 AS NUMERIC(18,1)) AS avg_duration_ms,
    CAST(rs.max_duration / 1000.0 AS NUMERIC(18,1)) AS max_duration_ms,
    CAST(rs.avg_cpu_time / 1000.0 AS NUMERIC(18,1)) AS avg_cpu_time_ms,
    rs.avg_logical_io_reads,
    rs.avg_physical_io_reads,
    SUM(rs.count_executions) AS total_executions,
    CASE
        WHEN rs.max_duration > rs.avg_duration * 5 THEN 'HIGH VARIANCE'
        ELSE 'Consistent'
    END AS performance_pattern,
    CASE
        WHEN rs.avg_cpu_time > rs.avg_duration * 0.8 THEN 'CPU BOUND'
        WHEN rs.avg_cpu_time < rs.avg_duration * 0.2 THEN 'IO/WAIT BOUND'
        ELSE 'Balanced'
    END AS bottleneck_type
FROM sys.query_store_query qsq
JOIN sys.query_store_query_text qst ON qsq.query_text_id = qst.query_text_id
JOIN sys.query_store_plan qsp ON qsq.query_id = qsp.query_id
JOIN sys.query_store_runtime_stats rs ON qsp.plan_id = rs.plan_id
WHERE rs.last_execution_time > DATEADD(HOUR, -1, GETUTCDATE())
    AND rs.execution_type = 0
GROUP BY qsq.query_id, qst.query_sql_text, qsq.object_id,
    rs.avg_duration, rs.max_duration, rs.avg_cpu_time,
    rs.avg_logical_io_reads, rs.avg_physical_io_reads
ORDER BY rs.avg_duration DESC
" -W
```

### Top Resource-Consuming Queries — By Logical IO (Last Hour)

```bash
$SQLCMD -Q "
SELECT TOP 20
    qsq.query_id,
    LEFT(qst.query_sql_text, 200) AS query_text,
    CASE WHEN qsq.object_id = 0 THEN N'Ad-hoc' ELSE OBJECT_NAME(qsq.object_id) END AS object_name,
    rs.avg_logical_io_reads AS avg_logical_io,
    SUM(rs.count_executions) AS total_executions,
    CAST(rs.avg_cpu_time / 1000.0 AS NUMERIC(18,1)) AS avg_cpu_ms
FROM sys.query_store_query qsq
JOIN sys.query_store_query_text qst ON qsq.query_text_id = qst.query_text_id
JOIN sys.query_store_plan qsp ON qsq.query_id = qsp.query_id
JOIN sys.query_store_runtime_stats rs ON qsp.plan_id = rs.plan_id
WHERE rs.last_execution_time > DATEADD(HOUR, -1, GETUTCDATE())
GROUP BY qsq.query_id, qst.query_sql_text, qsq.object_id,
    rs.avg_logical_io_reads, rs.avg_cpu_time
ORDER BY rs.avg_logical_io_reads DESC
" -W
```

### Top Resource-Consuming Queries — By CPU (Last 24 Hours)

```bash
$SQLCMD -Q "
SELECT TOP 20
    q.query_id, qt.query_sql_text,
    SUM(rs.avg_cpu_time * rs.count_executions) AS total_cpu,
    SUM(rs.count_executions) AS total_executions
FROM sys.query_store_query q
JOIN sys.query_store_query_text qt ON q.query_text_id = qt.query_text_id
JOIN sys.query_store_plan p ON q.query_id = p.query_id
JOIN sys.query_store_runtime_stats rs ON p.plan_id = rs.plan_id
JOIN sys.query_store_runtime_stats_interval rsi ON rs.runtime_stats_interval_id = rsi.runtime_stats_interval_id
WHERE rsi.start_time > DATEADD(HOUR, -24, GETUTCDATE())
GROUP BY q.query_id, qt.query_sql_text
ORDER BY total_cpu DESC
" -W
```

---

## Table Access Patterns

Identifies the most accessed tables by reads or writes.

```bash
$SQLCMD -Q "
SELECT TOP 20
    OBJECT_SCHEMA_NAME(ius.object_id) AS [schema],
    OBJECT_NAME(ius.object_id) AS [table],
    (ius.user_seeks + ius.user_scans + ius.user_lookups) AS total_reads,
    ius.user_updates AS total_writes,
    ius.last_user_seek,
    ius.last_user_scan,
    ius.last_user_update
FROM sys.dm_db_index_usage_stats ius
WHERE ius.database_id = DB_ID()
    AND OBJECTPROPERTY(ius.object_id, 'IsUserTable') = 1
ORDER BY total_reads DESC
" -W
```

---

## Live Blocking

### Blocked Sessions

```bash
$SQLCMD -Q "
SELECT
    r.session_id,
    r.blocking_session_id,
    s.program_name,
    s.host_name,
    s.login_name,
    r.status AS request_status,
    r.command,
    r.wait_type,
    r.wait_time AS wait_time_ms,
    r.wait_resource,
    DATEDIFF(SECOND, r.start_time, GETDATE()) AS elapsed_seconds,
    r.open_transaction_count,
    t.text AS sql_text
FROM sys.dm_exec_sessions s
JOIN sys.dm_exec_connections c ON s.session_id = c.session_id
JOIN sys.dm_exec_requests r ON s.session_id = r.session_id
OUTER APPLY sys.dm_exec_sql_text(r.sql_handle) t
WHERE s.is_user_process = 1
    AND r.blocking_session_id <> 0
" -W
```

No rows = no blocking at the time of check. If blocking is intermittent, set up an XE session (below).

### Head Blocker Details

```bash
$SQLCMD -Q "
SELECT
    s.session_id,
    s.program_name,
    s.host_name,
    s.login_name,
    s.status AS session_status,
    s.cpu_time AS cpu_time_ms,
    s.memory_usage * 8 AS memory_usage_kb,
    s.last_request_start_time,
    s.last_request_end_time,
    s.open_transaction_count,
    r.command AS current_command,
    r.wait_type,
    r.status AS request_status,
    COALESCE(t.text, '-- No active request (idle with open transaction)') AS sql_text,
    blocked_counts.blocked_session_count
FROM sys.dm_exec_sessions s
JOIN sys.dm_exec_connections c ON s.session_id = c.session_id
LEFT JOIN sys.dm_exec_requests r ON s.session_id = r.session_id
OUTER APPLY sys.dm_exec_sql_text(COALESCE(r.sql_handle, c.most_recent_sql_handle)) t
JOIN (
    SELECT blocking_session_id, COUNT(*) AS blocked_session_count
    FROM sys.dm_exec_requests
    WHERE blocking_session_id <> 0
    GROUP BY blocking_session_id
) blocked_counts ON s.session_id = blocked_counts.blocking_session_id
WHERE NOT EXISTS (
    SELECT 1 FROM sys.dm_exec_requests r2
    WHERE r2.session_id = s.session_id AND r2.blocking_session_id <> 0
)
" -W
```

### Blocking Chain Hierarchy

```bash
$SQLCMD -Q "
;WITH BlockingChain AS (
    SELECT r.session_id, r.blocking_session_id, 0 AS chain_level,
        CAST(CAST(r.blocking_session_id AS VARCHAR(10)) + ' -> ' + CAST(r.session_id AS VARCHAR(10)) AS VARCHAR(4000)) AS blocking_chain
    FROM sys.dm_exec_requests r
    WHERE r.blocking_session_id <> 0
        AND NOT EXISTS (
            SELECT 1 FROM sys.dm_exec_requests r2
            WHERE r2.session_id = r.blocking_session_id AND r2.blocking_session_id <> 0
        )
    UNION ALL
    SELECT r.session_id, r.blocking_session_id, bc.chain_level + 1,
        CAST(bc.blocking_chain + ' -> ' + CAST(r.session_id AS VARCHAR(10)) AS VARCHAR(4000))
    FROM sys.dm_exec_requests r
    JOIN BlockingChain bc ON r.blocking_session_id = bc.session_id
    WHERE r.blocking_session_id <> 0
)
SELECT bc.blocking_chain, bc.chain_level,
    bc.session_id AS blocked_session_id,
    bc.blocking_session_id AS blocked_by,
    s.program_name,
    r.command, r.wait_type,
    r.wait_time AS wait_time_ms,
    t.text AS sql_text
FROM BlockingChain bc
JOIN sys.dm_exec_sessions s ON bc.session_id = s.session_id
JOIN sys.dm_exec_requests r ON bc.session_id = r.session_id
OUTER APPLY sys.dm_exec_sql_text(r.sql_handle) t
ORDER BY bc.blocking_chain, bc.chain_level
" -W
```

---

## Blocking — Setup Extended Events Session

For intermittent blocking that cannot be caught live. Creates an Extended Events session to passively capture the blocker.

> **Caveat**: Use `ON DATABASE` (not `ON SERVER`). Only `ring_buffer` target is reliably available. The session is dropped at the end — see Clean Up XE Session.

### Create Session to Capture a Suspect Query

Write the batch to a `.sql` file and run it with `$SQLCMD -i` — piping a here-doc
directly into `sqlcmd` has portability quirks across shells and platforms.

```bash
# Replace 'SELECT%FROM dbo.Orders%' with a LIKE pattern matching the blocked query.
cat > create_xe_session.sql <<'SQL'
SET NOCOUNT ON;

-- Drop existing session if present
IF EXISTS (SELECT 1 FROM sys.dm_xe_database_sessions WHERE name = 'CaptureBlockingQuery')
    ALTER EVENT SESSION CaptureBlockingQuery ON DATABASE STATE = STOP;
IF EXISTS (SELECT 1 FROM sys.database_event_sessions WHERE name = 'CaptureBlockingQuery')
    DROP EVENT SESSION CaptureBlockingQuery ON DATABASE;

CREATE EVENT SESSION CaptureBlockingQuery ON DATABASE
ADD EVENT sqlserver.sql_statement_completed
(
    ACTION (sqlserver.sql_text, sqlserver.session_id, sqlserver.client_app_name,
            sqlserver.client_hostname, sqlserver.username)
    WHERE sqlserver.sql_text LIKE N'SELECT%FROM dbo.Orders%'
)
ADD TARGET package0.ring_buffer (SET max_memory = 4096);

ALTER EVENT SESSION CaptureBlockingQuery ON DATABASE STATE = START;
PRINT 'XE session CaptureBlockingQuery started.';
SQL

$SQLCMD -i create_xe_session.sql
```

PowerShell equivalent (write the file, then run it with `-i`):

```powershell
# Replace 'SELECT%FROM dbo.Orders%' with a LIKE pattern matching the blocked query.
@'
SET NOCOUNT ON;

-- Drop existing session if present
IF EXISTS (SELECT 1 FROM sys.dm_xe_database_sessions WHERE name = 'CaptureBlockingQuery')
    ALTER EVENT SESSION CaptureBlockingQuery ON DATABASE STATE = STOP;
IF EXISTS (SELECT 1 FROM sys.database_event_sessions WHERE name = 'CaptureBlockingQuery')
    DROP EVENT SESSION CaptureBlockingQuery ON DATABASE;

CREATE EVENT SESSION CaptureBlockingQuery ON DATABASE
ADD EVENT sqlserver.sql_statement_completed
(
    ACTION (sqlserver.sql_text, sqlserver.session_id, sqlserver.client_app_name,
            sqlserver.client_hostname, sqlserver.username)
    WHERE sqlserver.sql_text LIKE N'SELECT%FROM dbo.Orders%'
)
ADD TARGET package0.ring_buffer (SET max_memory = 4096);

ALTER EVENT SESSION CaptureBlockingQuery ON DATABASE STATE = START;
PRINT 'XE session CaptureBlockingQuery started.';
'@ | Set-Content -Path create_xe_session.sql -Encoding UTF8

& $SQLCMD -i create_xe_session.sql
```

### Read XE Session Data

```bash
$SQLCMD -Q "
SELECT
    event_data.value('(event/@timestamp)[1]', 'DATETIME2') AS event_time,
    event_data.value('(event/action[@name=\"session_id\"]/value)[1]', 'INT') AS session_id,
    event_data.value('(event/action[@name=\"username\"]/value)[1]', 'NVARCHAR(256)') AS username,
    event_data.value('(event/action[@name=\"client_app_name\"]/value)[1]', 'NVARCHAR(256)') AS app_name,
    event_data.value('(event/action[@name=\"client_hostname\"]/value)[1]', 'NVARCHAR(256)') AS hostname,
    event_data.value('(event/data[@name=\"duration\"]/value)[1]', 'BIGINT') / 1000 AS duration_ms,
    event_data.value('(event/action[@name=\"sql_text\"]/value)[1]', 'NVARCHAR(MAX)') AS sql_text
FROM (
    SELECT CAST(target_data AS XML) AS target_xml
    FROM sys.dm_xe_database_session_targets dst
    JOIN sys.dm_xe_database_sessions ds ON dst.event_session_address = ds.address
    WHERE ds.name = 'CaptureBlockingQuery'
        AND dst.target_name = 'ring_buffer'
) AS xdata
CROSS APPLY target_xml.nodes('RingBufferTarget/event') AS xevents(event_data)
ORDER BY event_time DESC
" -W
```

### Clean Up XE Session

```bash
$SQLCMD -Q "
ALTER EVENT SESSION CaptureBlockingQuery ON DATABASE STATE = STOP;
DROP EVENT SESSION CaptureBlockingQuery ON DATABASE;
PRINT 'XE session CaptureBlockingQuery dropped.';
" -W
```
