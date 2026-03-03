# Metabase ClickHouse Queries (taabi_shared)

All queries are standalone and copy-paste ready.

- `Q01.sql` Executive KPI Snapshot
- `Q02.sql` Active Clients Monthly
- `Q03.sql` New Clients Onboarded
- `Q04.sql` Client Analytics Table
- `Q05.sql` Validation Coverage Weekly (All vs Priority)
- `Q06.sql` Accuracy Trend Daily (All vs Priority)
- `Q07.sql` Per-Alert Accuracy Snapshot (All + Priority)
- `Q08.sql` Modified Alerts Weekly Transition Map
- `Q09.sql` Hardware KPI Snapshot
- `Q10.sql` Top Hardware Alert Types
- `Q11.sql` Persistent Hardware Issues
- `Q12.sql` Alert Trend by Category
- `Q13.sql` False Pressure by Alert Type
- `Q14.sql` Correlation (Client-Day)
- `Q15.sql` Correlation (Global-Day)
- `Q16.sql` Time-Window Co-occurrence
- `Q17.sql` Data Reliability Trend
- `Q18.sql` Priority Deleted by Alert Type
- `Q19.sql` Offline Episodes + Recovery Time
- `Q20.sql` Alerts by Hour (IST)

## Metabase variable setup (important)
- `start_date`: Text variable (example: `2026-01-01`)
- `end_date`: Text variable (example: `2026-02-01`)
- `window_minutes`: Number (for `Q16.sql`)
- `min_persistent_days`: Number (for `Q11.sql`)
- `min_points`: Number (for `Q14.sql`/`Q15.sql`)

Do NOT use Field Filter type for these variables.

## Active clients definition used now
- `active_clients` is counted only when `clientid` matches `taabi_shared.\`Client Profile Ss\`.\`Client LoginId\`` and `clientid > 0`.

## Quick sanity check (raw vs mapped active clients)
```sql
WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date,
  base AS (
    SELECT
      argMax(clientid, ts) AS clientid,
      toDate(toTimeZone(max(ts), 'Asia/Kolkata')) AS event_date_ist
    FROM taabi_shared.vt_alerts
    WHERE alarmid IS NOT NULL AND ts > 0
    GROUP BY alarmid
  ),
  client_map AS (
    SELECT toString(`Client LoginId`) AS client_login_id_key
    FROM taabi_shared.`Client Profile Ss`
    GROUP BY client_login_id_key
  )
SELECT
  uniqExactIf(b.clientid, b.clientid > 0) AS active_clients_raw,
  uniqExactIf(b.clientid, b.clientid > 0 AND ifNull(cm.client_login_id_key, '') != '') AS active_clients_mapped
FROM base b
LEFT JOIN client_map cm ON toString(b.clientid) = cm.client_login_id_key
WHERE b.event_date_ist BETWEEN start_date AND end_date;
```
