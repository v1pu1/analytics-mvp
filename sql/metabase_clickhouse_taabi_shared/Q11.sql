-- Q11 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).
-- Also uses: min_persistent_days (Number)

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
  dedup AS (
    SELECT
      argMax(clientid, ts) AS clientid,
      argMax(ifNull(toString(uniqueid), ''), ts) AS uniqueid,
      argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
      toTimeZone(max(ts), 'Asia/Kolkata') AS event_ts_ist,
      toDate(toTimeZone(max(ts), 'Asia/Kolkata')) AS event_date_ist
    FROM taabi_shared.vt_alerts
    WHERE alarmid IS NOT NULL AND ts > 0
    GROUP BY alarmid
  ),
  agg AS (
    SELECT
      clientid,
      uniqueid,
      alerttype,
      count() AS alert_count,
      uniqExact(event_date_ist) AS distinct_days,
      min(event_ts_ist) AS first_seen_ist,
      max(event_ts_ist) AS last_seen_ist,
      uniqExact(event_date_ist) * log(count() + 1) AS persistence_score
    FROM dedup
    WHERE event_date_ist BETWEEN start_date AND end_date
      AND alerttype IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop')
    GROUP BY clientid, uniqueid, alerttype
    HAVING distinct_days >= {{min_persistent_days}}
  )
SELECT
  a.clientid,
  ifNull(cm.client_name, toString(a.clientid)) AS client_name,
  a.uniqueid,
  a.alerttype,
  a.alert_count,
  a.distinct_days,
  a.first_seen_ist,
  a.last_seen_ist,
  a.persistence_score
FROM agg a
LEFT JOIN client_map cm ON toString(a.clientid) = cm.client_login_id_key
ORDER BY a.persistence_score DESC, a.alert_count DESC;
