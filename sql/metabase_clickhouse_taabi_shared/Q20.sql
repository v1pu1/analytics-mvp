-- Q20 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).

WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date
SELECT
  toHour(event_ts_ist) AS event_hour_ist,
  count() AS generated_alerts
FROM (
  SELECT
    toTimeZone(max(ts), 'Asia/Kolkata') AS event_ts_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY alarmid
)
WHERE toDate(event_ts_ist) BETWEEN start_date AND end_date
GROUP BY event_hour_ist
ORDER BY event_hour_ist;
