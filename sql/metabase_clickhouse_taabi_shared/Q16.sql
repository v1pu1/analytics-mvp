-- Q16 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).
-- Also uses: window_minutes (Number)

WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date,
  base AS (
    SELECT
      alarmid,
      uniqueid,
      alerttype,
      toTimeZone(ts_latest, 'Asia/Kolkata') AS event_ts_ist,
      multiIf(
        alerttype IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop'), 'hardware alerts',
        alerttype IN ('longTimeWithoutLookingAhead','fatigueWarn','handheldPhoneCall','seatBelt','smoking'), 'dms',
        alerttype IN ('forwardCollisionWarning','laneShift','pedestrianBang','closeProximity'), 'adas',
        'misc'
      ) AS category
    FROM (
      SELECT
        toString(alarmid) AS alarmid,
        argMax(ifNull(toString(uniqueid), ''), ts) AS uniqueid,
        argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
        max(ts) AS ts_latest
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    ) d
    WHERE toDate(toTimeZone(ts_latest, 'Asia/Kolkata')) BETWEEN start_date AND end_date
  ),
  safety AS (
    SELECT * FROM base WHERE category IN ('dms', 'adas')
  ),
  hardware AS (
    SELECT * FROM base WHERE category = 'hardware alerts'
  ),
  match_per_alert AS (
    SELECT
      s.alarmid,
      s.alerttype AS safety_alerttype,
      max(if(h.alarmid != '', 1, 0)) AS has_hardware_nearby
    FROM safety s
    LEFT JOIN hardware h
      ON s.uniqueid = h.uniqueid
     AND h.event_ts_ist BETWEEN s.event_ts_ist - toIntervalMinute({{window_minutes}})
                           AND s.event_ts_ist + toIntervalMinute({{window_minutes}})
    GROUP BY s.alarmid, s.alerttype
  )
SELECT
  safety_alerttype,
  count() AS safety_alerts,
  sum(has_hardware_nearby) AS matched_alerts,
  sum(has_hardware_nearby) / nullIf(count(), 0) AS cooccurrence_rate
FROM match_per_alert
GROUP BY safety_alerttype
ORDER BY cooccurrence_rate DESC;
