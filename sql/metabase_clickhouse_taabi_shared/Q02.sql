-- Q02 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).

WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date,
  client_map AS (
    SELECT
      toString(`Client LoginId`) AS client_login_id_key
    FROM taabi_shared.`Client Profile Ss`
    GROUP BY client_login_id_key
  )
SELECT
  toStartOfMonth(event_date_ist) AS month_start_ist,
  uniqExactIf(v.clientid, v.clientid > 0 AND ifNull(cm.client_login_id_key, '') != '') AS active_clients
FROM (
  SELECT
    argMax(clientid, ts) AS clientid,
    toDate(toTimeZone(max(ts), 'Asia/Kolkata')) AS event_date_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY alarmid
) v
LEFT JOIN client_map cm ON toString(v.clientid) = cm.client_login_id_key
WHERE v.event_date_ist BETWEEN start_date AND end_date
GROUP BY month_start_ist
ORDER BY month_start_ist;
