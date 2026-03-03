-- Q10 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).

WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date
SELECT
  alerttype,
  count() AS hardware_alerts,
  uniqExactIf(uniqueid, uniqueid != '') AS affected_vehicles,
  count() / nullIf(uniqExactIf(uniqueid, uniqueid != ''), 0) AS alerts_per_affected_vehicle
FROM (
  SELECT
    argMax(ifNull(toString(uniqueid), ''), ts) AS uniqueid,
    argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
    toDate(toTimeZone(max(ts), 'Asia/Kolkata')) AS event_date_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY alarmid
)
WHERE event_date_ist BETWEEN start_date AND end_date
  AND alerttype IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop')
GROUP BY alerttype
ORDER BY hardware_alerts DESC;
