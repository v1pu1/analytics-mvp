-- Q18 standalone query for Metabase (ClickHouse)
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
      alerttype
    FROM (
      SELECT
        toString(alarmid) AS alarmid,
        argMax(clientid, ts) AS clientid,
        argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
        toDate(toTimeZone(max(ts), 'Asia/Kolkata')) AS event_date_ist
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    ) d
    WHERE event_date_ist BETWEEN start_date AND end_date
  ),
  fs AS (
    SELECT
      toString(alarmid) AS alarmid,
      max(if(lowerUTF8(replaceRegexpAll(toString(reason), '^\\s+|\\s+$', '')) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 1, 0)) AS reason59,
      max(if(lowerUTF8(replaceRegexpAll(toString(reason), '^\\s+|\\s+$', '')) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 0, 1)) AS manual_false
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  )
SELECT
  b.alerttype,
  sum(ifNull(fs.manual_false, 0)) AS deleted_alerts_manual,
  sum(ifNull(fs.reason59, 0)) AS deleted_alerts_reason59,
  count() AS total_alerts,
  sum(ifNull(fs.manual_false, 0)) / nullIf(count(), 0) AS manual_deleted_rate
FROM base b
LEFT JOIN fs ON fs.alarmid = b.alarmid
WHERE has(priority_ids, b.clientid)
GROUP BY b.alerttype
ORDER BY deleted_alerts_manual DESC;
