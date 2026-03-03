-- Q08 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).

WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date
SELECT
  toStartOfWeek(toDate(toTimeZone(mod_ts, 'Asia/Kolkata'))) AS week_start_ist,
  if(old_alert_type = '', '(unknown_old)', old_alert_type) AS old_alert_type,
  if(new_alert_type = '', '(unknown_new)', new_alert_type) AS new_alert_type,
  count() AS modified_alerts
FROM (
  SELECT
    toString(alarm_id) AS alarmid,
    argMax(ifNull(toString(old_alarm_type), ''), coalesce(modified_at, created_at, alarm_time)) AS old_alert_type,
    argMax(ifNull(toString(new_alarm_type), ''), coalesce(modified_at, created_at, alarm_time)) AS new_alert_type,
    max(coalesce(modified_at, created_at, alarm_time)) AS mod_ts
  FROM taabi_shared.ss_modified_vt_alerts_table
  WHERE alarm_id IS NOT NULL
  GROUP BY alarmid
)
WHERE toDate(toTimeZone(mod_ts, 'Asia/Kolkata')) BETWEEN start_date AND end_date
GROUP BY week_start_ist, old_alert_type, new_alert_type
ORDER BY week_start_ist DESC, modified_alerts DESC;
