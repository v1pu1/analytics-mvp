-- Q04 standalone query for Metabase (ClickHouse)
-- Schema prefix: taabi_shared
-- Variables: start_date, end_date (Text variable).

WITH
  toDate(parseDateTimeBestEffort(toString({{start_date}}))) AS start_date,
  toDate(parseDateTimeBestEffort(toString({{end_date}}))) AS end_date,
  [11080,11248,11401,10737,10758,11082,10540,11427,11388,11410,11441,10999,11428,11463,11294] AS priority_ids,
  client_map AS (
    SELECT
      toString(`Client LoginId`) AS client_login_id_key,
      any(toString(`Client Name`)) AS client_name
    FROM taabi_shared.`Client Profile Ss`
    GROUP BY client_login_id_key
  ),
  base AS (
    SELECT
      alarmid,
      clientid,
      uniqueid,
      alerttype,
      status,
      toDate(toTimeZone(ts_latest, 'Asia/Kolkata')) AS event_date_ist
    FROM (
      SELECT
        toString(alarmid) AS alarmid,
        argMax(clientid, ts) AS clientid,
        argMax(ifNull(toString(uniqueid), ''), ts) AS uniqueid,
        argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
        argMax(status, ts) AS status,
        max(ts) AS ts_latest
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    ) d
    WHERE toDate(toTimeZone(ts_latest, 'Asia/Kolkata')) BETWEEN start_date AND end_date
  ),
  val AS (
    SELECT toString(v.alarmid) AS alarmid,
           1 AS is_validated,
           max(if(ifNull(l.is_true_alert, 1) = 1, 1, 0)) AS is_validated_true
    FROM taabi_shared.ss_validated_vt_alerts v
    LEFT JOIN taabi_shared.ss_vt_alert_labels l ON l.id = v.label_id
    GROUP BY alarmid
  ),
  fs AS (
    SELECT
      toString(alarmid) AS alarmid,
      max(if(lowerUTF8(replaceRegexpAll(toString(reason), '^\\s+|\\s+$', '')) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 1, 0)) AS is_reason59,
      max(if(lowerUTF8(replaceRegexpAll(toString(reason), '^\\s+|\\s+$', '')) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 0, 1)) AS is_manual_false
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  )
SELECT
  b.clientid,
  ifNull(any(cm.client_name), toString(b.clientid)) AS client_name,
  if(has(priority_ids, b.clientid), 1, 0) AS is_priority,
  count() AS generated_alerts,
  uniqExactIf(b.uniqueid, b.uniqueid != '') AS active_vehicles,
  count() / nullIf(dateDiff('day', start_date, end_date) + 1, 0) AS alerts_per_day,
  count() / nullIf(uniqExactIf(b.uniqueid, b.uniqueid != '') * (dateDiff('day', start_date, end_date) + 1), 0) AS alerts_per_vehicle_day,
  sum(if(b.alerttype IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop'), 1, 0)) AS hardware_alerts,
  sum(if(b.alerttype IN ('longTimeWithoutLookingAhead','fatigueWarn','handheldPhoneCall','seatBelt','smoking','forwardCollisionWarning','laneShift','pedestrianBang','closeProximity'), 1, 0)) AS safety_alerts,
  sum(if(ifNull(val.is_validated, 0) = 1 OR ifNull(fs.is_reason59, 0) = 1 OR ifNull(fs.is_manual_false, 0) = 1, 1, 0)) AS reviewed_alerts,
  sum(ifNull(val.is_validated, 0)) AS validated_alerts,
  sum(if(status = 1, 1, 0)) / nullIf(count(), 0) AS accuracy_status,
  (sum(ifNull(val.is_validated_true, 0)) + sum(ifNull(fs.is_reason59, 0)))
   / nullIf(sum(ifNull(val.is_validated_true, 0)) + sum(ifNull(fs.is_reason59, 0)) + sum(ifNull(fs.is_manual_false, 0)), 0) AS accuracy_ground_truth,
  sum(if(ifNull(val.is_validated, 0) = 1 OR ifNull(fs.is_reason59, 0) = 1 OR ifNull(fs.is_manual_false, 0) = 1, 1, 0)) / nullIf(count(), 0) AS validation_rate_full
FROM base b
LEFT JOIN client_map cm ON toString(b.clientid) = cm.client_login_id_key
LEFT JOIN val ON val.alarmid = b.alarmid
LEFT JOIN fs ON fs.alarmid = b.alarmid
WHERE b.clientid > 0
GROUP BY b.clientid
ORDER BY generated_alerts DESC;
