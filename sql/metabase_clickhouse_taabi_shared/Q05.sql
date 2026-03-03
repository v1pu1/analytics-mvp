-- Q05 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).

WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date,
  [11080,11248,11401,10737,10758,11082,10540,11427,11388,11410,11441,10999,11428,11463,11294] AS priority_ids,
  base AS (
    SELECT
      alarmid,
      clientid,
      toDate(toTimeZone(ts_latest, 'Asia/Kolkata')) AS event_date_ist
    FROM (
      SELECT
        toString(alarmid) AS alarmid,
        argMax(clientid, ts) AS clientid,
        max(ts) AS ts_latest
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    ) d
    WHERE toDate(toTimeZone(ts_latest, 'Asia/Kolkata')) BETWEEN start_date AND end_date
  ),
  val AS (
    SELECT toString(alarmid) AS alarmid, 1 AS is_validated
    FROM taabi_shared.ss_validated_vt_alerts
    GROUP BY alarmid
  ),
  fs AS (
    SELECT
      toString(alarmid) AS alarmid,
      1 AS in_false
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  ),
  all_week AS (
    SELECT
      toStartOfWeek(event_date_ist) AS week_start_ist,
      'all_clients' AS scope,
      count() AS generated_alerts,
      sum(if(ifNull(val.is_validated, 0) = 1 OR ifNull(fs.in_false, 0) = 1, 1, 0)) AS reviewed_alerts,
      sum(ifNull(val.is_validated, 0)) AS validated_alerts
    FROM base b
    LEFT JOIN val ON val.alarmid = b.alarmid
    LEFT JOIN fs ON fs.alarmid = b.alarmid
    GROUP BY week_start_ist
  ),
  pr_week AS (
    SELECT
      toStartOfWeek(event_date_ist) AS week_start_ist,
      'priority_clients' AS scope,
      count() AS generated_alerts,
      sum(if(ifNull(val.is_validated, 0) = 1 OR ifNull(fs.in_false, 0) = 1, 1, 0)) AS reviewed_alerts,
      sum(ifNull(val.is_validated, 0)) AS validated_alerts
    FROM base b
    LEFT JOIN val ON val.alarmid = b.alarmid
    LEFT JOIN fs ON fs.alarmid = b.alarmid
    WHERE has(priority_ids, b.clientid)
    GROUP BY week_start_ist
  )
SELECT
  week_start_ist,
  scope,
  generated_alerts,
  reviewed_alerts,
  validated_alerts,
  reviewed_alerts / nullIf(generated_alerts, 0) AS validation_rate_full,
  validated_alerts / nullIf(generated_alerts, 0) AS validation_rate_label_only,
  generated_alerts - reviewed_alerts AS pending_validation_backlog
FROM all_week
UNION ALL
SELECT
  week_start_ist,
  scope,
  generated_alerts,
  reviewed_alerts,
  validated_alerts,
  reviewed_alerts / nullIf(generated_alerts, 0) AS validation_rate_full,
  validated_alerts / nullIf(generated_alerts, 0) AS validation_rate_label_only,
  generated_alerts - reviewed_alerts AS pending_validation_backlog
FROM pr_week
ORDER BY week_start_ist, scope;
