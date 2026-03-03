-- Q13 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).

WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date,
  base AS (
    SELECT
      alarmid,
      alerttype
    FROM (
      SELECT
        toString(alarmid) AS alarmid,
        argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
        toDate(toTimeZone(max(ts), 'Asia/Kolkata')) AS event_date_ist
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    ) d
    WHERE d.event_date_ist BETWEEN start_date AND end_date
  ),
  fs AS (
    SELECT
      toString(alarmid) AS alarmid,
      max(if(lowerUTF8(replaceRegexpAll(toString(reason), '^\\s+|\\s+$', '')) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 1, 0)) AS reason59_alert,
      max(if(lowerUTF8(replaceRegexpAll(toString(reason), '^\\s+|\\s+$', '')) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 0, 1)) AS manual_false_alert
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  )
SELECT
  b.alerttype,
  count() AS generated_alerts,
  sum(ifNull(fs.manual_false_alert, 0)) AS manual_false_alerts,
  sum(ifNull(fs.reason59_alert, 0)) AS reason59_alerts,
  (sum(ifNull(fs.manual_false_alert, 0)) + sum(ifNull(fs.reason59_alert, 0))) / nullIf(count(), 0) AS false_pressure_rate
FROM base b
LEFT JOIN fs ON fs.alarmid = b.alarmid
GROUP BY b.alerttype
ORDER BY false_pressure_rate DESC;
