-- Q12 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).

WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date
SELECT
  event_date_ist,
  multiIf(
    alerttype IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop'), 'hardware alerts',
    alerttype IN ('longTimeWithoutLookingAhead','fatigueWarn','handheldPhoneCall','seatBelt','smoking'), 'dms',
    alerttype IN ('forwardCollisionWarning','laneShift','pedestrianBang','closeProximity'), 'adas',
    'misc'
  ) AS category,
  count() AS generated_alerts
FROM (
  SELECT
    argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
    toDate(toTimeZone(max(ts), 'Asia/Kolkata')) AS event_date_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY alarmid
)
WHERE event_date_ist BETWEEN start_date AND end_date
GROUP BY event_date_ist, category
ORDER BY event_date_ist, category;
