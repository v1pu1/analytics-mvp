-- Q17 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).

WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date
SELECT
  event_date_ist,
  count() AS generated_alerts,
  countIf(isNull(lat) OR isNull(lng)) AS missing_gps_alerts,
  countIf(isNull(speed)) AS missing_speed_alerts,
  countIf(alerttype IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop')) AS hardware_alerts,
  countIf(isNull(lat) OR isNull(lng)) / nullIf(count(), 0) AS missing_gps_rate,
  countIf(isNull(speed)) / nullIf(count(), 0) AS missing_speed_rate,
  countIf(alerttype IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop')) / nullIf(count(), 0) AS hardware_alert_share
FROM (
  SELECT
    argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
    argMax(speed, ts) AS speed,
    argMax(lat, ts) AS lat,
    argMax(lng, ts) AS lng,
    toDate(toTimeZone(max(ts), 'Asia/Kolkata')) AS event_date_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY alarmid
)
WHERE event_date_ist BETWEEN start_date AND end_date
GROUP BY event_date_ist
ORDER BY event_date_ist;
