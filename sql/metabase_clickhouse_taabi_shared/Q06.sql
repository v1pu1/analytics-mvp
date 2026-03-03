-- Q06 standalone query for Metabase (ClickHouse)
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
      status,
      toDate(toTimeZone(ts_latest, 'Asia/Kolkata')) AS event_date_ist
    FROM (
      SELECT
        toString(alarmid) AS alarmid,
        argMax(clientid, ts) AS clientid,
        argMax(status, ts) AS status,
        max(ts) AS ts_latest
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    ) d
    WHERE toDate(toTimeZone(ts_latest, 'Asia/Kolkata')) BETWEEN start_date AND end_date
  ),
  val AS (
    SELECT toString(v.alarmid) AS alarmid,
           max(if(ifNull(l.is_true_alert, 1) = 1, 1, 0)) AS is_validated_true
    FROM taabi_shared.ss_validated_vt_alerts v
    LEFT JOIN taabi_shared.ss_vt_alert_labels l ON l.id = v.label_id
    GROUP BY alarmid
  ),
  fs AS (
    SELECT
      toString(alarmid) AS alarmid,
      max(if(lowerUTF8(replaceRegexpAll(toString(reason), '^\\s+|\\s+$', '')) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 1, 0)) AS is_reason59,
      max(if(lowerUTF8(replaceRegexpAll(toString(reason), '^\\s+|\\s+$', '')) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 0, 1)) AS is_manual_false
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  )
SELECT
  event_date_ist,
  scope,
  generated_alerts,
  reviewed_alerts,
  validation_rate_full,
  accuracy_status,
  accuracy_ground_truth
FROM (
  SELECT
    b.event_date_ist,
    'all_clients' AS scope,
    count() AS generated_alerts,
    sum(if(ifNull(val.is_validated_true, 0) = 1 OR ifNull(fs.is_reason59, 0) = 1 OR ifNull(fs.is_manual_false, 0) = 1, 1, 0)) AS reviewed_alerts,
    sum(if(ifNull(val.is_validated_true, 0) = 1 OR ifNull(fs.is_reason59, 0) = 1 OR ifNull(fs.is_manual_false, 0) = 1, 1, 0)) / nullIf(count(), 0) AS validation_rate_full,
    sum(if(b.status = 1, 1, 0)) / nullIf(count(), 0) AS accuracy_status,
    (sum(ifNull(val.is_validated_true, 0)) + sum(ifNull(fs.is_reason59, 0)))
      / nullIf(sum(ifNull(val.is_validated_true, 0)) + sum(ifNull(fs.is_reason59, 0)) + sum(ifNull(fs.is_manual_false, 0)), 0) AS accuracy_ground_truth
  FROM base b
  LEFT JOIN val ON val.alarmid = b.alarmid
  LEFT JOIN fs ON fs.alarmid = b.alarmid
  GROUP BY b.event_date_ist

  UNION ALL

  SELECT
    b.event_date_ist,
    'priority_clients' AS scope,
    count() AS generated_alerts,
    sum(if(ifNull(val.is_validated_true, 0) = 1 OR ifNull(fs.is_reason59, 0) = 1 OR ifNull(fs.is_manual_false, 0) = 1, 1, 0)) AS reviewed_alerts,
    sum(if(ifNull(val.is_validated_true, 0) = 1 OR ifNull(fs.is_reason59, 0) = 1 OR ifNull(fs.is_manual_false, 0) = 1, 1, 0)) / nullIf(count(), 0) AS validation_rate_full,
    sum(if(b.status = 1, 1, 0)) / nullIf(count(), 0) AS accuracy_status,
    (sum(ifNull(val.is_validated_true, 0)) + sum(ifNull(fs.is_reason59, 0)))
      / nullIf(sum(ifNull(val.is_validated_true, 0)) + sum(ifNull(fs.is_reason59, 0)) + sum(ifNull(fs.is_manual_false, 0)), 0) AS accuracy_ground_truth
  FROM base b
  LEFT JOIN val ON val.alarmid = b.alarmid
  LEFT JOIN fs ON fs.alarmid = b.alarmid
  WHERE has(priority_ids, b.clientid)
  GROUP BY b.event_date_ist
)
ORDER BY event_date_ist, scope;
