-- Q19 standalone query for Metabase (ClickHouse)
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
  ),
  base AS (
    SELECT
      argMax(clientid, ts) AS clientid,
      argMax(ifNull(toString(uniqueid), ''), ts) AS uniqueid,
      argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
      toTimeZone(max(ts), 'Asia/Kolkata') AS event_ts_ist
    FROM taabi_shared.vt_alerts
    WHERE alarmid IS NOT NULL AND ts > 0
    GROUP BY alarmid
  ),
  offline AS (
    SELECT *
    FROM base
    WHERE toDate(event_ts_ist) BETWEEN start_date AND end_date
      AND alerttype IN ('outage', 'dashcamOffline')
  ),
  reconnect AS (
    SELECT *
    FROM base
    WHERE toDate(event_ts_ist) BETWEEN start_date AND end_date
      AND alerttype = 'deviceConnected'
  )
SELECT
  o.clientid,
  ifNull(cm.client_name, toString(o.clientid)) AS client_name,
  o.uniqueid,
  o.alerttype AS offline_alerttype,
  o.event_ts_ist AS offline_start_ist,
  min(r.event_ts_ist) AS reconnected_at_ist,
  dateDiff('minute', o.event_ts_ist, min(r.event_ts_ist)) AS recovery_minutes
FROM offline o
LEFT JOIN reconnect r
  ON r.uniqueid = o.uniqueid
 AND r.event_ts_ist > o.event_ts_ist
LEFT JOIN client_map cm ON toString(o.clientid) = cm.client_login_id_key
GROUP BY o.clientid, cm.client_name, o.uniqueid, o.alerttype, o.event_ts_ist
ORDER BY offline_start_ist DESC;
