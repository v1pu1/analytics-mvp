-- Q09 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).

WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date,
  base AS (
    SELECT
      argMax(clientid, ts) AS clientid,
      argMax(ifNull(toString(uniqueid), ''), ts) AS uniqueid,
      argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
      toDate(toTimeZone(max(ts), 'Asia/Kolkata')) AS event_date_ist
    FROM taabi_shared.vt_alerts
    WHERE alarmid IS NOT NULL AND ts > 0
    GROUP BY alarmid
  )
SELECT
  countIf(alerttype IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop')) AS hardware_alerts,
  uniqExactIf(uniqueid, alerttype IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop') AND uniqueid != '') AS vehicles_with_hw_alert,
  uniqExactIf(uniqueid, uniqueid != '') AS total_active_vehicles,
  uniqExactIf(uniqueid, alerttype IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop') AND uniqueid != '') / nullIf(uniqExactIf(uniqueid, uniqueid != ''), 0) AS pct_vehicles_with_hw_alert,
  countIf(alerttype IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop'))
   / nullIf(uniqExact(tuple(event_date_ist, uniqueid)), 0) * 100 AS hardware_alerts_per_100_vehicle_days
FROM base
WHERE event_date_ist BETWEEN start_date AND end_date;
