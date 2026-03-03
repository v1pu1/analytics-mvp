-- Q14 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).
-- Also uses: min_points (Number)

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
  daily AS (
    SELECT
      event_date_ist,
      clientid,
      alerttype,
      category,
      count() AS alert_count
    FROM (
      SELECT
        argMax(clientid, ts) AS clientid,
        argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
        toDate(toTimeZone(max(ts), 'Asia/Kolkata')) AS event_date_ist,
        multiIf(
          argMax(ifNull(toString(alerttype), ''), ts) IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop'), 'hardware alerts',
          argMax(ifNull(toString(alerttype), ''), ts) IN ('longTimeWithoutLookingAhead','fatigueWarn','handheldPhoneCall','seatBelt','smoking'), 'dms',
          argMax(ifNull(toString(alerttype), ''), ts) IN ('forwardCollisionWarning','laneShift','pedestrianBang','closeProximity'), 'adas',
          'misc'
        ) AS category
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    ) x
    WHERE event_date_ist BETWEEN start_date AND end_date
    GROUP BY event_date_ist, clientid, alerttype, category
  )
SELECT
  c.clientid,
  ifNull(cm.client_name, toString(c.clientid)) AS client_name,
  c.hardware_alerttype,
  c.safety_alerttype,
  c.pearson_corr,
  c.cooccurrence_rate_by_day,
  c.points
FROM (
  SELECT
    d1.clientid AS clientid,
    d1.alerttype AS hardware_alerttype,
    d2.alerttype AS safety_alerttype,
    corr(toFloat64(d1.alert_count), toFloat64(d2.alert_count)) AS pearson_corr,
    avg(if(d1.alert_count > 0 AND d2.alert_count > 0, 1, 0)) AS cooccurrence_rate_by_day,
    count() AS points
  FROM daily d1
  INNER JOIN daily d2
    ON d1.clientid = d2.clientid
   AND d1.event_date_ist = d2.event_date_ist
  WHERE d1.category = 'hardware alerts'
    AND d2.category IN ('dms', 'adas')
  GROUP BY d1.clientid, hardware_alerttype, safety_alerttype
  HAVING points >= {{min_points}}
) c
LEFT JOIN client_map cm ON toString(c.clientid) = cm.client_login_id_key
ORDER BY c.pearson_corr DESC;
