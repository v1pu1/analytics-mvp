-- Q03 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).

WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date,
  client_map AS (
    SELECT
      toString(`Client LoginId`) AS client_login_id_key,
      any(toString(`Client Name`)) AS client_name
    FROM taabi_shared.`Client Profile Ss`
    GROUP BY client_login_id_key
  )
SELECT
  f.clientid,
  ifNull(cm.client_name, toString(f.clientid)) AS client_name,
  f.first_seen_ts_ist,
  toDate(f.first_seen_ts_ist) AS first_seen_date_ist
FROM (
  SELECT
    clientid AS clientid,
    min(toTimeZone(ts, 'Asia/Kolkata')) AS first_seen_ts_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY clientid
) f
LEFT JOIN client_map cm ON toString(f.clientid) = cm.client_login_id_key
WHERE toDate(f.first_seen_ts_ist) BETWEEN start_date AND end_date
ORDER BY f.first_seen_ts_ist;
