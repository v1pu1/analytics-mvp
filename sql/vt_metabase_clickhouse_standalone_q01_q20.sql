-- VT Metabase ClickHouse Standalone Queries (Q01-Q20)
-- Required Metabase variables:
--   {{start_date}} (Date)
--   {{end_date}}   (Date)

/* =========================================================
Q01) Executive KPI Snapshot
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  [11080,11248,11401,10737,10758,11082,10540,11427,11388,11410,11441,10999,11428,11463,11294] AS priority_ids,

  base AS (
    SELECT
      alarmid,
      clientid,
      uniqueid,
      alerttype,
      status,
      toTimeZone(toDateTime(ts_latest), 'Asia/Kolkata') AS event_ts_ist,
      toDate(toTimeZone(toDateTime(ts_latest), 'Asia/Kolkata')) AS event_date_ist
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
    )
    WHERE toDate(toTimeZone(toDateTime(ts_latest), 'Asia/Kolkata')) BETWEEN start_date AND end_date
  ),

  val AS (
    SELECT
      toString(v.alarmid) AS alarmid,
      1 AS is_validated,
      max(if(ifNull(l.is_true_alert, 1) = 1, 1, 0)) AS is_validated_true
    FROM taabi_shared.ss_validated_vt_alerts v
    LEFT JOIN taabi_shared.ss_vt_alert_labels l ON l.id = v.label_id
    GROUP BY alarmid
  ),

  fs AS (
    SELECT
      toString(alarmid) AS alarmid,
      max(if(lowerUTF8(toString(reason)) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 1, 0)) AS is_reason59,
      max(if(lowerUTF8(toString(reason)) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 0, 1)) AS is_manual_false
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  )

SELECT
  count() AS generated_alerts,
  uniqExact(clientid) AS active_clients,
  uniqExactIf(uniqueid, uniqueid != '') AS active_vehicles,

  sum(if(ifNull(val.is_validated, 0)=1 OR ifNull(fs.is_reason59, 0)=1 OR ifNull(fs.is_manual_false, 0)=1, 1, 0)) AS reviewed_alerts,
  reviewed_alerts / nullIf(count(), 0) AS validation_rate_full,
  sum(ifNull(val.is_validated, 0)) / nullIf(count(), 0) AS validation_rate_label_only,

  sum(if(status = 1, 1, 0)) / nullIf(count(), 0) AS accuracy_status,

  (sum(ifNull(val.is_validated_true, 0)) + sum(ifNull(fs.is_reason59, 0)))
    / nullIf(sum(ifNull(val.is_validated_true, 0)) + sum(ifNull(fs.is_reason59, 0)) + sum(ifNull(fs.is_manual_false, 0)), 0) AS accuracy_ground_truth,

  (sum(ifNull(fs.is_manual_false, 0)) + sum(ifNull(fs.is_reason59, 0))) / nullIf(count(), 0) AS operational_false_rate,

  count()
    / nullIf(uniqExactIf(uniqueid, uniqueid != '') * (dateDiff('day', start_date, end_date) + 1), 0) AS alerts_per_vehicle_day,

  sum(if(has(priority_ids, clientid), 1, 0)) AS priority_alerts
FROM base b
LEFT JOIN val ON val.alarmid = b.alarmid
LEFT JOIN fs  ON fs.alarmid  = b.alarmid;


/* =========================================================
Q02) Active Clients Monthly
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date
SELECT
  toStartOfMonth(event_date_ist) AS month_start_ist,
  uniqExact(clientid) AS active_clients
FROM (
  SELECT
    argMax(clientid, ts) AS clientid,
    toDate(toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata')) AS event_date_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY alarmid
)
WHERE event_date_ist BETWEEN start_date AND end_date
GROUP BY month_start_ist
ORDER BY month_start_ist;


/* =========================================================
Q03) New Clients Onboarded (first seen)
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date
SELECT
  clientid,
  first_seen_ts_ist,
  toDate(first_seen_ts_ist) AS first_seen_date_ist
FROM (
  SELECT
    clientid,
    min(toTimeZone(toDateTime(ts), 'Asia/Kolkata')) AS first_seen_ts_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY clientid
)
WHERE toDate(first_seen_ts_ist) BETWEEN start_date AND end_date
ORDER BY first_seen_ts_ist;


/* =========================================================
Q04) Client Analytics Table
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  [11080,11248,11401,10737,10758,11082,10540,11427,11388,11410,11441,10999,11428,11463,11294] AS priority_ids,

  base AS (
    SELECT
      alarmid,
      clientid,
      uniqueid,
      alerttype,
      status,
      toDate(toTimeZone(toDateTime(ts_latest), 'Asia/Kolkata')) AS event_date_ist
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
    )
    WHERE toDate(toTimeZone(toDateTime(ts_latest), 'Asia/Kolkata')) BETWEEN start_date AND end_date
  ),

  val AS (
    SELECT
      toString(v.alarmid) AS alarmid,
      1 AS is_validated,
      max(if(ifNull(l.is_true_alert, 1) = 1, 1, 0)) AS is_validated_true
    FROM taabi_shared.ss_validated_vt_alerts v
    LEFT JOIN taabi_shared.ss_vt_alert_labels l ON l.id = v.label_id
    GROUP BY alarmid
  ),

  fs AS (
    SELECT
      toString(alarmid) AS alarmid,
      max(if(lowerUTF8(toString(reason)) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 1, 0)) AS is_reason59,
      max(if(lowerUTF8(toString(reason)) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 0, 1)) AS is_manual_false
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  )

SELECT
  b.clientid,
  if(has(priority_ids, b.clientid), 1, 0) AS is_priority,
  count() AS generated_alerts,
  uniqExactIf(b.uniqueid, b.uniqueid != '') AS active_vehicles,

  count() / nullIf(dateDiff('day', start_date, end_date) + 1, 0) AS alerts_per_day,
  count() / nullIf(uniqExactIf(b.uniqueid, b.uniqueid != '') * (dateDiff('day', start_date, end_date) + 1), 0) AS alerts_per_vehicle_day,

  sum(if(b.alerttype IN ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop'), 1, 0)) AS hardware_alerts,
  sum(if(b.alerttype IN ('longTimeWithoutLookingAhead','fatigueWarn','handheldPhoneCall','seatBelt','smoking','forwardCollisionWarning','laneShift','pedestrianBang','closeProximity'), 1, 0)) AS safety_alerts,

  sum(if(ifNull(val.is_validated, 0)=1 OR ifNull(fs.is_reason59, 0)=1 OR ifNull(fs.is_manual_false, 0)=1, 1, 0)) AS reviewed_alerts,
  sum(ifNull(val.is_validated, 0)) AS validated_alerts,

  sum(if(b.status = 1, 1, 0)) / nullIf(count(), 0) AS accuracy_status,
  (sum(ifNull(val.is_validated_true, 0)) + sum(ifNull(fs.is_reason59, 0)))
    / nullIf(sum(ifNull(val.is_validated_true, 0)) + sum(ifNull(fs.is_reason59, 0)) + sum(ifNull(fs.is_manual_false, 0)), 0) AS accuracy_ground_truth,

  reviewed_alerts / nullIf(count(), 0) AS validation_rate_full
FROM base b
LEFT JOIN val ON val.alarmid = b.alarmid
LEFT JOIN fs  ON fs.alarmid  = b.alarmid
GROUP BY b.clientid
ORDER BY generated_alerts DESC;


/* =========================================================
Q05) Validation Coverage Weekly (All vs Priority)
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  [11080,11248,11401,10737,10758,11082,10540,11427,11388,11410,11441,10999,11428,11463,11294] AS priority_ids,

  base AS (
    SELECT
      alarmid,
      clientid,
      toDate(toTimeZone(toDateTime(ts_latest), 'Asia/Kolkata')) AS event_date_ist
    FROM (
      SELECT
        toString(alarmid) AS alarmid,
        argMax(clientid, ts) AS clientid,
        max(ts) AS ts_latest
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    )
    WHERE toDate(toTimeZone(toDateTime(ts_latest), 'Asia/Kolkata')) BETWEEN start_date AND end_date
  ),

  val AS (
    SELECT toString(alarmid) AS alarmid, 1 AS is_validated
    FROM taabi_shared.ss_validated_vt_alerts
    GROUP BY alarmid
  ),

  fs AS (
    SELECT toString(alarmid) AS alarmid, 1 AS in_false
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  )

SELECT
  week_start_ist,
  scope,
  generated_alerts,
  reviewed_alerts,
  validated_alerts,
  reviewed_alerts / nullIf(generated_alerts, 0) AS validation_rate_full,
  validated_alerts / nullIf(generated_alerts, 0) AS validation_rate_label_only,
  generated_alerts - reviewed_alerts AS pending_validation_backlog
FROM
(
  SELECT
    toStartOfWeek(event_date_ist) AS week_start_ist,
    'all_clients' AS scope,
    count() AS generated_alerts,
    sum(if(ifNull(val.is_validated, 0)=1 OR ifNull(fs.in_false, 0)=1, 1, 0)) AS reviewed_alerts,
    sum(ifNull(val.is_validated, 0)) AS validated_alerts
  FROM base b
  LEFT JOIN val ON val.alarmid = b.alarmid
  LEFT JOIN fs  ON fs.alarmid  = b.alarmid
  GROUP BY week_start_ist

  UNION ALL

  SELECT
    toStartOfWeek(event_date_ist) AS week_start_ist,
    'priority_clients' AS scope,
    count() AS generated_alerts,
    sum(if(ifNull(val.is_validated, 0)=1 OR ifNull(fs.in_false, 0)=1, 1, 0)) AS reviewed_alerts,
    sum(ifNull(val.is_validated, 0)) AS validated_alerts
  FROM base b
  LEFT JOIN val ON val.alarmid = b.alarmid
  LEFT JOIN fs  ON fs.alarmid  = b.alarmid
  WHERE has(priority_ids, b.clientid)
  GROUP BY week_start_ist
)
ORDER BY week_start_ist, scope;


/* =========================================================
Q06) Accuracy Trend Daily (All vs Priority)
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  [11080,11248,11401,10737,10758,11082,10540,11427,11388,11410,11441,10999,11428,11463,11294] AS priority_ids,

  base AS (
    SELECT
      alarmid,
      clientid,
      status,
      toDate(toTimeZone(toDateTime(ts_latest), 'Asia/Kolkata')) AS event_date_ist
    FROM (
      SELECT
        toString(alarmid) AS alarmid,
        argMax(clientid, ts) AS clientid,
        argMax(status, ts) AS status,
        max(ts) AS ts_latest
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    )
    WHERE toDate(toTimeZone(toDateTime(ts_latest), 'Asia/Kolkata')) BETWEEN start_date AND end_date
  ),

  val AS (
    SELECT
      toString(v.alarmid) AS alarmid,
      max(if(ifNull(l.is_true_alert, 1)=1, 1, 0)) AS is_validated_true
    FROM taabi_shared.ss_validated_vt_alerts v
    LEFT JOIN taabi_shared.ss_vt_alert_labels l ON l.id = v.label_id
    GROUP BY alarmid
  ),

  fs AS (
    SELECT
      toString(alarmid) AS alarmid,
      max(if(lowerUTF8(toString(reason)) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 1, 0)) AS is_reason59,
      max(if(lowerUTF8(toString(reason)) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 0, 1)) AS is_manual_false
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  )

SELECT
  event_date_ist,
  scope,
  generated_alerts,
  reviewed_alerts,
  reviewed_alerts / nullIf(generated_alerts, 0) AS validation_rate_full,
  accuracy_status,
  accuracy_ground_truth
FROM
(
  SELECT
    b.event_date_ist,
    'all_clients' AS scope,
    count() AS generated_alerts,
    sum(if(ifNull(val.is_validated_true, 0)=1 OR ifNull(fs.is_reason59, 0)=1 OR ifNull(fs.is_manual_false, 0)=1, 1, 0)) AS reviewed_alerts,
    sum(if(b.status=1,1,0)) / nullIf(count(),0) AS accuracy_status,
    (sum(ifNull(val.is_validated_true,0)) + sum(ifNull(fs.is_reason59,0)))
      / nullIf(sum(ifNull(val.is_validated_true,0)) + sum(ifNull(fs.is_reason59,0)) + sum(ifNull(fs.is_manual_false,0)),0) AS accuracy_ground_truth
  FROM base b
  LEFT JOIN val ON val.alarmid = b.alarmid
  LEFT JOIN fs  ON fs.alarmid  = b.alarmid
  GROUP BY b.event_date_ist

  UNION ALL

  SELECT
    b.event_date_ist,
    'priority_clients' AS scope,
    count() AS generated_alerts,
    sum(if(ifNull(val.is_validated_true, 0)=1 OR ifNull(fs.is_reason59, 0)=1 OR ifNull(fs.is_manual_false, 0)=1, 1, 0)) AS reviewed_alerts,
    sum(if(b.status=1,1,0)) / nullIf(count(),0) AS accuracy_status,
    (sum(ifNull(val.is_validated_true,0)) + sum(ifNull(fs.is_reason59,0)))
      / nullIf(sum(ifNull(val.is_validated_true,0)) + sum(ifNull(fs.is_reason59,0)) + sum(ifNull(fs.is_manual_false,0)),0) AS accuracy_ground_truth
  FROM base b
  LEFT JOIN val ON val.alarmid = b.alarmid
  LEFT JOIN fs  ON fs.alarmid  = b.alarmid
  WHERE has(priority_ids, b.clientid)
  GROUP BY b.event_date_ist
)
ORDER BY event_date_ist, scope;


/* =========================================================
Q07) Per-Alert Accuracy Snapshot (All + Priority)
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  [11080,11248,11401,10737,10758,11082,10540,11427,11388,11410,11441,10999,11428,11463,11294] AS priority_ids,

  base AS (
    SELECT
      alarmid,
      clientid,
      alerttype,
      status
    FROM (
      SELECT
        toString(alarmid) AS alarmid,
        argMax(clientid, ts) AS clientid,
        argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
        argMax(status, ts) AS status,
        max(ts) AS ts_latest
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    )
    WHERE toDate(toTimeZone(toDateTime(ts_latest), 'Asia/Kolkata')) BETWEEN start_date AND end_date
  ),

  val AS (
    SELECT
      toString(v.alarmid) AS alarmid,
      max(if(ifNull(l.is_true_alert, 1)=1, 1, 0)) AS is_validated_true
    FROM taabi_shared.ss_validated_vt_alerts v
    LEFT JOIN taabi_shared.ss_vt_alert_labels l ON l.id = v.label_id
    GROUP BY alarmid
  ),

  fs AS (
    SELECT
      toString(alarmid) AS alarmid,
      max(if(lowerUTF8(toString(reason)) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 1, 0)) AS is_reason59,
      max(if(lowerUTF8(toString(reason)) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 0, 1)) AS is_manual_false
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  )

SELECT *
FROM
(
  SELECT
    'all_clients' AS scope,
    b.alerttype,
    count() AS generated_alerts,
    sum(if(ifNull(val.is_validated_true,0)=1 OR ifNull(fs.is_reason59,0)=1 OR ifNull(fs.is_manual_false,0)=1,1,0)) AS reviewed_alerts,
    sum(if(b.status=1,1,0)) AS status_true_alerts,
    sum(ifNull(val.is_validated_true,0)) AS validated_true_alerts,
    sum(ifNull(fs.is_reason59,0)) AS reason59_alerts,
    sum(ifNull(fs.is_manual_false,0)) AS manual_false_alerts,
    reviewed_alerts / nullIf(count(),0) AS validation_rate_full,
    sum(if(b.status=1,1,0)) / nullIf(count(),0) AS accuracy_status,
    (sum(ifNull(val.is_validated_true,0)) + sum(ifNull(fs.is_reason59,0)))
      / nullIf(sum(ifNull(val.is_validated_true,0)) + sum(ifNull(fs.is_reason59,0)) + sum(ifNull(fs.is_manual_false,0)),0) AS accuracy_ground_truth
  FROM base b
  LEFT JOIN val ON val.alarmid = b.alarmid
  LEFT JOIN fs  ON fs.alarmid  = b.alarmid
  GROUP BY b.alerttype

  UNION ALL

  SELECT
    'priority_clients' AS scope,
    b.alerttype,
    count() AS generated_alerts,
    sum(if(ifNull(val.is_validated_true,0)=1 OR ifNull(fs.is_reason59,0)=1 OR ifNull(fs.is_manual_false,0)=1,1,0)) AS reviewed_alerts,
    sum(if(b.status=1,1,0)) AS status_true_alerts,
    sum(ifNull(val.is_validated_true,0)) AS validated_true_alerts,
    sum(ifNull(fs.is_reason59,0)) AS reason59_alerts,
    sum(ifNull(fs.is_manual_false,0)) AS manual_false_alerts,
    reviewed_alerts / nullIf(count(),0) AS validation_rate_full,
    sum(if(b.status=1,1,0)) / nullIf(count(),0) AS accuracy_status,
    (sum(ifNull(val.is_validated_true,0)) + sum(ifNull(fs.is_reason59,0)))
      / nullIf(sum(ifNull(val.is_validated_true,0)) + sum(ifNull(fs.is_reason59,0)) + sum(ifNull(fs.is_manual_false,0)),0) AS accuracy_ground_truth
  FROM base b
  LEFT JOIN val ON val.alarmid = b.alarmid
  LEFT JOIN fs  ON fs.alarmid  = b.alarmid
  WHERE has(priority_ids, b.clientid)
  GROUP BY b.alerttype
)
ORDER BY scope, accuracy_ground_truth DESC;


/* =========================================================
Q08) Modified Alerts Weekly Transition Map
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date
SELECT
  toStartOfWeek(toDate(toTimeZone(mod_ts, 'Asia/Kolkata'))) AS week_start_ist,
  if(old_alert_type = '', '(unknown_old)', old_alert_type) AS old_alert_type,
  if(new_alert_type = '', '(unknown_new)', new_alert_type) AS new_alert_type,
  count() AS modified_alerts
FROM (
  SELECT
    toString(alarm_id) AS alarmid,
    argMax(ifNull(toString(old_alarm_type), ''), coalesce(modified_at, created_at, alarm_time)) AS old_alert_type,
    argMax(ifNull(toString(new_alarm_type), ''), coalesce(modified_at, created_at, alarm_time)) AS new_alert_type,
    max(coalesce(modified_at, created_at, alarm_time)) AS mod_ts
  FROM taabi_shared.ss_modified_vt_alerts_table
  WHERE alarm_id IS NOT NULL
  GROUP BY alarmid
)
WHERE toDate(toTimeZone(mod_ts, 'Asia/Kolkata')) BETWEEN start_date AND end_date
GROUP BY week_start_ist, old_alert_type, new_alert_type
ORDER BY week_start_ist DESC, modified_alerts DESC;


/* =========================================================
Q09) Hardware KPI Snapshot
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  hw AS ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop')
SELECT
  countIf(alerttype IN hw) AS hardware_alerts,
  uniqExactIf(uniqueid, alerttype IN hw AND uniqueid != '') AS vehicles_with_hw_alert,
  uniqExactIf(uniqueid, uniqueid != '') AS total_active_vehicles,
  uniqExactIf(uniqueid, alerttype IN hw AND uniqueid != '') / nullIf(uniqExactIf(uniqueid, uniqueid != ''), 0) AS pct_vehicles_with_hw_alert,
  countIf(alerttype IN hw) / nullIf(uniqExact(tuple(event_date_ist, uniqueid)), 0) * 100 AS hardware_alerts_per_100_vehicle_days
FROM (
  SELECT
    argMax(ifNull(toString(uniqueid), ''), ts) AS uniqueid,
    argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
    toDate(toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata')) AS event_date_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY alarmid
)
WHERE event_date_ist BETWEEN start_date AND end_date;


/* =========================================================
Q10) Top Hardware Alert Types
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  hw AS ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop')
SELECT
  alerttype,
  count() AS hardware_alerts,
  uniqExactIf(uniqueid, uniqueid != '') AS affected_vehicles,
  count() / nullIf(uniqExactIf(uniqueid, uniqueid != ''), 0) AS alerts_per_affected_vehicle
FROM (
  SELECT
    argMax(ifNull(toString(uniqueid), ''), ts) AS uniqueid,
    argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
    toDate(toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata')) AS event_date_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY alarmid
)
WHERE event_date_ist BETWEEN start_date AND end_date
  AND alerttype IN hw
GROUP BY alerttype
ORDER BY hardware_alerts DESC;


/* =========================================================
Q11) Persistent Hardware Issues
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  hw AS ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop')
SELECT
  clientid,
  uniqueid,
  alerttype,
  count() AS alert_count,
  uniqExact(event_date_ist) AS distinct_days,
  min(event_ts_ist) AS first_seen_ist,
  max(event_ts_ist) AS last_seen_ist,
  uniqExact(event_date_ist) * log(count() + 1) AS persistence_score
FROM (
  SELECT
    argMax(clientid, ts) AS clientid,
    argMax(ifNull(toString(uniqueid), ''), ts) AS uniqueid,
    argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
    toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata') AS event_ts_ist,
    toDate(toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata')) AS event_date_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY alarmid
)
WHERE event_date_ist BETWEEN start_date AND end_date
  AND alerttype IN hw
GROUP BY clientid, uniqueid, alerttype
HAVING distinct_days >= {{min_persistent_days}}
ORDER BY persistence_score DESC, alert_count DESC;


/* =========================================================
Q12) Alert Trend by Category (daily)
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  hw AS ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop'),
  dms AS ('longTimeWithoutLookingAhead','fatigueWarn','handheldPhoneCall','seatBelt','smoking'),
  adas AS ('forwardCollisionWarning','laneShift','pedestrianBang','closeProximity')
SELECT
  event_date_ist,
  multiIf(
    alerttype IN hw, 'hardware alerts',
    alerttype IN dms, 'dms',
    alerttype IN adas, 'adas',
    'misc'
  ) AS category,
  count() AS generated_alerts
FROM (
  SELECT
    argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
    toDate(toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata')) AS event_date_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY alarmid
)
WHERE event_date_ist BETWEEN start_date AND end_date
GROUP BY event_date_ist, category
ORDER BY event_date_ist, category;


/* =========================================================
Q13) False Pressure by Alert Type
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,

  base AS (
    SELECT
      alarmid,
      alerttype
    FROM (
      SELECT
        toString(alarmid) AS alarmid,
        argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
        toDate(toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata')) AS event_date_ist
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    )
    WHERE event_date_ist BETWEEN start_date AND end_date
  ),

  fs AS (
    SELECT
      toString(alarmid) AS alarmid,
      max(if(lowerUTF8(toString(reason)) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 1, 0)) AS reason59_alert,
      max(if(lowerUTF8(toString(reason)) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 0, 1)) AS manual_false_alert
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  )

SELECT
  b.alerttype,
  count() AS generated_alerts,
  sum(ifNull(fs.manual_false_alert, 0)) AS manual_false_alerts,
  sum(ifNull(fs.reason59_alert, 0)) AS reason59_alerts,
  (sum(ifNull(fs.manual_false_alert, 0)) + sum(ifNull(fs.reason59_alert, 0))) / nullIf(count(), 0) AS false_pressure_rate
FROM base b
LEFT JOIN fs ON fs.alarmid = b.alarmid
GROUP BY b.alerttype
ORDER BY false_pressure_rate DESC;


/* =========================================================
Q14) Correlation (Client-Day)
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  hw AS ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop'),
  dms AS ('longTimeWithoutLookingAhead','fatigueWarn','handheldPhoneCall','seatBelt','smoking'),
  adas AS ('forwardCollisionWarning','laneShift','pedestrianBang','closeProximity'),

  daily AS (
    SELECT
      event_date_ist,
      clientid,
      alerttype,
      multiIf(alerttype IN hw, 'hardware alerts', alerttype IN dms, 'dms', alerttype IN adas, 'adas', 'misc') AS category,
      count() AS alert_count
    FROM (
      SELECT
        argMax(clientid, ts) AS clientid,
        argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
        toDate(toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata')) AS event_date_ist
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    )
    WHERE event_date_ist BETWEEN start_date AND end_date
    GROUP BY event_date_ist, clientid, alerttype, category
  )

SELECT
  d1.clientid,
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
ORDER BY pearson_corr DESC;


/* =========================================================
Q15) Correlation (Global-Day)
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  hw AS ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop'),
  dms AS ('longTimeWithoutLookingAhead','fatigueWarn','handheldPhoneCall','seatBelt','smoking'),
  adas AS ('forwardCollisionWarning','laneShift','pedestrianBang','closeProximity'),

  daily AS (
    SELECT
      event_date_ist,
      alerttype,
      multiIf(alerttype IN hw, 'hardware alerts', alerttype IN dms, 'dms', alerttype IN adas, 'adas', 'misc') AS category,
      count() AS alert_count
    FROM (
      SELECT
        argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
        toDate(toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata')) AS event_date_ist
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    )
    WHERE event_date_ist BETWEEN start_date AND end_date
    GROUP BY event_date_ist, alerttype, category
  )

SELECT
  d1.alerttype AS hardware_alerttype,
  d2.alerttype AS safety_alerttype,
  corr(toFloat64(d1.alert_count), toFloat64(d2.alert_count)) AS pearson_corr,
  avg(if(d1.alert_count > 0 AND d2.alert_count > 0, 1, 0)) AS cooccurrence_rate_by_day,
  count() AS points
FROM daily d1
INNER JOIN daily d2
  ON d1.event_date_ist = d2.event_date_ist
WHERE d1.category = 'hardware alerts'
  AND d2.category IN ('dms', 'adas')
GROUP BY hardware_alerttype, safety_alerttype
HAVING points >= {{min_points}}
ORDER BY pearson_corr DESC;


/* =========================================================
Q16) Time-Window Co-occurrence (safety near hardware)
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  hw AS ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop'),
  dms AS ('longTimeWithoutLookingAhead','fatigueWarn','handheldPhoneCall','seatBelt','smoking'),
  adas AS ('forwardCollisionWarning','laneShift','pedestrianBang','closeProximity'),

  base AS (
    SELECT
      alarmid,
      uniqueid,
      alerttype,
      toTimeZone(toDateTime(ts_latest), 'Asia/Kolkata') AS event_ts_ist,
      multiIf(alerttype IN hw, 'hardware alerts', alerttype IN dms, 'dms', alerttype IN adas, 'adas', 'misc') AS category
    FROM (
      SELECT
        toString(alarmid) AS alarmid,
        argMax(ifNull(toString(uniqueid), ''), ts) AS uniqueid,
        argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
        max(ts) AS ts_latest
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    )
    WHERE toDate(toTimeZone(toDateTime(ts_latest), 'Asia/Kolkata')) BETWEEN start_date AND end_date
  ),

  safety AS (SELECT * FROM base WHERE category IN ('dms','adas')),
  hardware AS (SELECT * FROM base WHERE category = 'hardware alerts'),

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


/* =========================================================
Q17) Data Reliability Trend
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  hw AS ('occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone','gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle','mainMemoryFault','wrongTimezone','batteryVoltageDrop')
SELECT
  event_date_ist,
  count() AS generated_alerts,
  countIf(isNull(lat) OR isNull(lng)) AS missing_gps_alerts,
  countIf(isNull(speed)) AS missing_speed_alerts,
  countIf(alerttype IN hw) AS hardware_alerts,
  missing_gps_alerts / nullIf(count(), 0) AS missing_gps_rate,
  missing_speed_alerts / nullIf(count(), 0) AS missing_speed_rate,
  hardware_alerts / nullIf(count(), 0) AS hardware_alert_share
FROM (
  SELECT
    argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
    argMax(speed, ts) AS speed,
    argMax(lat, ts) AS lat,
    argMax(lng, ts) AS lng,
    toDate(toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata')) AS event_date_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY alarmid
)
WHERE event_date_ist BETWEEN start_date AND end_date
GROUP BY event_date_ist
ORDER BY event_date_ist;


/* =========================================================
Q18) Priority Deleted by Alert Type (manual + reason59)
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,
  [11080,11248,11401,10737,10758,11082,10540,11427,11388,11410,11441,10999,11428,11463,11294] AS priority_ids,

  base AS (
    SELECT
      alarmid,
      clientid,
      alerttype
    FROM (
      SELECT
        toString(alarmid) AS alarmid,
        argMax(clientid, ts) AS clientid,
        argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
        toDate(toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata')) AS event_date_ist
      FROM taabi_shared.vt_alerts
      WHERE alarmid IS NOT NULL AND ts > 0
      GROUP BY alarmid
    )
    WHERE event_date_ist BETWEEN start_date AND end_date
  ),

  fs AS (
    SELECT
      toString(alarmid) AS alarmid,
      max(if(lowerUTF8(toString(reason)) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 1, 0)) AS reason59,
      max(if(lowerUTF8(toString(reason)) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 0, 1)) AS manual_false
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  )

SELECT
  b.alerttype,
  sum(ifNull(fs.manual_false, 0)) AS deleted_alerts_manual,
  sum(ifNull(fs.reason59, 0)) AS deleted_alerts_reason59,
  count() AS total_alerts,
  deleted_alerts_manual / nullIf(count(), 0) AS manual_deleted_rate
FROM base b
LEFT JOIN fs ON fs.alarmid = b.alarmid
WHERE has(priority_ids, b.clientid)
GROUP BY b.alerttype
ORDER BY deleted_alerts_manual DESC;


/* =========================================================
Q19) Offline Episodes + Recovery Time (proxy)
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date,

  base AS (
    SELECT
      argMax(clientid, ts) AS clientid,
      argMax(ifNull(toString(uniqueid), ''), ts) AS uniqueid,
      argMax(ifNull(toString(alerttype), ''), ts) AS alerttype,
      toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata') AS event_ts_ist
    FROM taabi_shared.vt_alerts
    WHERE alarmid IS NOT NULL AND ts > 0
    GROUP BY alarmid
  ),

  offline AS (
    SELECT * FROM base
    WHERE toDate(event_ts_ist) BETWEEN start_date AND end_date
      AND alerttype IN ('outage','dashcamOffline')
  ),

  reconnect AS (
    SELECT * FROM base
    WHERE toDate(event_ts_ist) BETWEEN start_date AND end_date
      AND alerttype = 'deviceConnected'
  )

SELECT
  o.clientid,
  o.uniqueid,
  o.alerttype AS offline_alerttype,
  o.event_ts_ist AS offline_start_ist,
  min(r.event_ts_ist) AS reconnected_at_ist,
  dateDiff('minute', o.event_ts_ist, min(r.event_ts_ist)) AS recovery_minutes
FROM offline o
LEFT JOIN reconnect r
  ON r.uniqueid = o.uniqueid
 AND r.event_ts_ist > o.event_ts_ist
GROUP BY o.clientid, o.uniqueid, o.alerttype, o.event_ts_ist
ORDER BY offline_start_ist DESC;


/* =========================================================
Q20) Alerts by Hour (IST)
========================================================= */
WITH
  toDate({{start_date}}) AS start_date,
  toDate({{end_date}})   AS end_date
SELECT
  toHour(event_ts_ist) AS event_hour_ist,
  count() AS generated_alerts
FROM (
  SELECT
    toTimeZone(toDateTime(max(ts)), 'Asia/Kolkata') AS event_ts_ist
  FROM taabi_shared.vt_alerts
  WHERE alarmid IS NOT NULL AND ts > 0
  GROUP BY alarmid
)
WHERE toDate(event_ts_ist) BETWEEN start_date AND end_date
GROUP BY event_hour_ist
ORDER BY event_hour_ist;