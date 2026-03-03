-- Q01 standalone query for Metabase (ClickHouse)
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
      toTimeZone(ts_latest, 'Asia/Kolkata') AS event_ts_ist,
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
      max(if(lowerUTF8(replaceRegexpAll(toString(reason), '^\\s+|\\s+$', '')) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 1, 0)) AS is_reason59,
      max(if(lowerUTF8(replaceRegexpAll(toString(reason), '^\\s+|\\s+$', '')) IN ('59','invalidated','invalidate','model_invalidated','model deleted'), 0, 1)) AS is_manual_false
    FROM taabi_shared.ss_false_safety_alerts_vt
    GROUP BY alarmid
  )
SELECT
  count() AS generated_alerts,
  uniqExactIf(b.clientid, b.clientid > 0 AND ifNull(cm.client_login_id_key, '') != '') AS active_clients,
  uniqExactIf(uniqueid, uniqueid != '') AS active_vehicles,
  sum(if(ifNull(v.is_validated, 0) = 1 OR ifNull(fs.is_reason59, 0) = 1 OR ifNull(fs.is_manual_false, 0) = 1, 1, 0)) AS reviewed_alerts,
  sum(if(ifNull(v.is_validated, 0) = 1 OR ifNull(fs.is_reason59, 0) = 1 OR ifNull(fs.is_manual_false, 0) = 1, 1, 0)) / nullIf(count(), 0) AS validation_rate_full,
  sum(ifNull(v.is_validated, 0)) / nullIf(count(), 0) AS validation_rate_label_only,
  sum(if(status = 1, 1, 0)) / nullIf(count(), 0) AS accuracy_status,
  (sum(ifNull(v.is_validated_true, 0)) + sum(ifNull(fs.is_reason59, 0)))
    / nullIf(sum(ifNull(v.is_validated_true, 0)) + sum(ifNull(fs.is_reason59, 0)) + sum(ifNull(fs.is_manual_false, 0)), 0) AS accuracy_ground_truth,
  (sum(ifNull(fs.is_manual_false, 0)) + sum(ifNull(fs.is_reason59, 0))) / nullIf(count(), 0) AS operational_false_rate,
  count() / nullIf(uniqExactIf(uniqueid, uniqueid != '') * (dateDiff('day', start_date, end_date) + 1), 0) AS alerts_per_vehicle_day,
  sum(if(has(priority_ids, clientid), 1, 0)) AS priority_alerts
FROM base b
LEFT JOIN client_map cm ON toString(b.clientid) = cm.client_login_id_key
LEFT JOIN val v ON v.alarmid = b.alarmid
LEFT JOIN fs ON fs.alarmid = b.alarmid;
