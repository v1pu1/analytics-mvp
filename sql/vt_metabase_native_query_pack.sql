-- VT Metabase Native Query Pack (NO analytics.* dependencies)
-- Uses only native tables:
--   vt_alerts
--   ss_validated_vt_alerts
--   ss_vt_alert_labels
--   ss_false_safety_alerts_vt
--   ss_modified_vt_alerts_table
--
-- HOW TO USE (important):
-- 1) Copy block [BASE_NATIVE_ENRICHED_CTE]
-- 2) Paste one SELECT block below it (Q01, Q02, ...)
-- 3) Run in Metabase SQL editor
--
-- Required Metabase variables:
--   {{start_date}}  (Date)
--   {{end_date}}    (Date)
-- Optional:
--   {{window_minutes}} (Number, default 10)
--   {{min_persistent_days}} (Number, default 3)
--   {{min_points}} (Number, default 7)
--
-- Accuracy logic used in this pack:
--   accuracy_ground_truth = (validated_true + reason59) / (validated_true + reason59 + manual_false)
--   where reason59 is treated as TN, manual_false is reason != 59


/* ============================================================================
[BASE_NATIVE_ENRICHED_CTE]
Copy this CTE first for every query card.
============================================================================ */
with
params as (
  select
    toDate(parseDateTimeBestEffort(toString({{start_date}}))) as start_date_ist,
    toDate(parseDateTimeBestEffort(toString({{end_date}}))) as end_date_ist
),
bounds as (
  select
    extract(epoch from start_date_ist::timestamp)::bigint as start_epoch,
    extract(epoch from (end_date_ist + 1)::timestamp)::bigint as end_epoch
  from params
),
priority_clients(clientid) as (
  values
    (11080),(11248),(11401),(10737),(10758),(11082),(10540),(11427),
    (11388),(11410),(11441),(10999),(11428),(11463),(11294)
),
base_alerts as (
  select distinct on (a.alarmid)
    a.alarmid::text as alarmid,
    a.clientid::bigint as clientid,
    coalesce(a.uniqueid::text, a.imei::text, a.vehiclenumber::text, a.vehicleid::text) as vehicle_key,
    a.uniqueid::text as uniqueid,
    a.vehiclenumber::text as vehiclenumber,
    a.vehicleid::text as vehicleid,
    a.channel::text as channel,
    a.alerttype::text as alerttype,
    case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end as ts_sec,
    timezone(
      'Asia/Kolkata',
      to_timestamp(case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end)
    ) as event_ts_ist,
    date_trunc(
      'day',
      timezone('Asia/Kolkata', to_timestamp(case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end))
    )::date as event_date_ist,
    extract(
      hour from timezone('Asia/Kolkata', to_timestamp(case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end))
    )::int as event_hour_ist,
    case when a.status = 1 then 1 else 0 end as is_status_true,
    case when a.status = 0 then 1 else 0 end as is_status_false,
    case when a.speed is null then 1 else 0 end as is_missing_speed,
    case when a.lat is null or a.lng is null then 1 else 0 end as is_missing_gps,
    case when coalesce(array_length(a.file_urls, 1), 0) = 0 then 1 else 0 end as is_missing_video
  from vt_alerts a
  join bounds b on true
  where a.alarmid is not null
    and a.ts > 0
    and (
      (a.ts < 1000000000000 and a.ts >= b.start_epoch and a.ts < b.end_epoch)
      or
      (a.ts >= 1000000000000 and a.ts >= (b.start_epoch * 1000) and a.ts < (b.end_epoch * 1000))
    )
  order by a.alarmid, a.ts desc
),
validation as (
  select
    v.alarmid::text as alarmid,
    bool_or(coalesce(l.is_true_alert, true)) as is_validated_true,
    bool_or(coalesce(l.is_true_alert, true) = false) as is_validated_false
  from ss_validated_vt_alerts v
  left join ss_vt_alert_labels l on l.id = v.label_id
  group by v.alarmid
),
false_bucket as (
  select
    f.alarmid::text as alarmid,
    bool_or(lower(trim(coalesce(f.reason::text, ''))) in ('59','invalidated','invalidate','model_invalidated','model deleted')) as is_reason59,
    bool_or(not (lower(trim(coalesce(f.reason::text, ''))) in ('59','invalidated','invalidate','model_invalidated','model deleted'))) as is_manual_false
  from ss_false_safety_alerts_vt f
  group by f.alarmid
),
modified as (
  select distinct on (m.alarm_id)
    m.alarm_id::text as alarmid,
    coalesce(m.old_alarm_type, '')::text as old_alert_type,
    coalesce(m.new_alarm_type, '')::text as new_alert_type,
    timezone('Asia/Kolkata', coalesce(m.modified_at, m.created_at, m.alarm_time) at time zone 'UTC') as modified_ts_ist
  from ss_modified_vt_alerts_table m
  where m.alarm_id is not null
  order by m.alarm_id, coalesce(m.modified_at, m.created_at, m.alarm_time) desc
),
enriched as (
  select
    b.*,
    b.clientid::text as client_name,
    case when p.clientid is not null then true else false end as is_priority,
    case
      when b.alerttype in (
        'occlusion','dashcamOffline','deviceConnected','outage','gpsBlindZone',
        'gpsPositionStuck','videoSignalLost','memoryCardFailure','badCameraAngle',
        'mainMemoryFault','wrongTimezone','batteryVoltageDrop'
      ) then 'hardware alerts'
      when b.alerttype in ('longTimeWithoutLookingAhead','fatigueWarn','handheldPhoneCall','seatBelt','smoking') then 'dms'
      when b.alerttype in ('forwardCollisionWarning','laneShift','pedestrianBang','closeProximity') then 'adas'
      else 'misc'
    end as category,
    case
      when b.alerttype in ('cabinOccupancy','dashcamOffline','gpsPositionStuck','memoryCardFailure','badCameraAngle','inactiveVTAlert','wrongTimezone','batteryVoltageDrop') then 'Taabi'
      when b.alerttype is null then 'Unknown'
      else 'Mettax'
    end as source,
    case when v.alarmid is not null then 1 else 0 end as is_validated,
    case when coalesce(v.is_validated_true, false) then 1 else 0 end as is_validated_true,
    case when coalesce(v.is_validated_false, false) then 1 else 0 end as is_validated_false,
    case when coalesce(f.is_reason59, false) then 1 else 0 end as is_reason59,
    case when coalesce(f.is_manual_false, false) then 1 else 0 end as is_manual_false,
    case when (v.alarmid is not null or f.alarmid is not null) then 1 else 0 end as review_universe_flag,
    case when m.alarmid is not null then 1 else 0 end as is_reassigned,
    m.old_alert_type,
    m.new_alert_type,
    m.modified_ts_ist
  from base_alerts b
  left join validation v on v.alarmid = b.alarmid
  left join false_bucket f on f.alarmid = b.alarmid
  left join modified m on m.alarmid = b.alarmid
  left join priority_clients p on p.clientid = b.clientid
)


/* ============================================================================
Q01) Executive KPI Snapshot
Visualization: number cards (one row)
============================================================================ */
select
  count(*)::bigint as generated_alerts,
  count(distinct clientid)::bigint as active_clients,
  count(distinct uniqueid)::bigint as active_vehicles,
  sum(review_universe_flag)::bigint as reviewed_alerts,
  (sum(review_universe_flag)::numeric / nullif(count(*), 0)) as validation_rate_full,
  (sum(is_validated)::numeric / nullif(count(*), 0)) as validation_rate_label_only,
  (sum(is_status_true)::numeric / nullif(count(*), 0)) as accuracy_status,
  (
    (sum(is_validated_true) + sum(is_reason59))::numeric
    / nullif(sum(is_validated_true) + sum(is_reason59) + sum(is_manual_false), 0)
  ) as accuracy_ground_truth,
  ((sum(is_manual_false) + sum(is_reason59))::numeric / nullif(count(*), 0)) as operational_false_rate,
  (
    count(*)::numeric /
    nullif(count(distinct uniqueid)::numeric * greatest((select end_date_ist - start_date_ist + 1 from params), 1), 0)
  ) as alerts_per_vehicle_day
from enriched;


/* ============================================================================
Q02) Active Clients Monthly
Visualization: line chart
============================================================================ */
select
  date_trunc('month', event_date_ist)::date as month_start_ist,
  count(distinct clientid)::bigint as active_clients
from enriched
group by 1
order by 1;


/* ============================================================================
Q03) New Clients Onboarded (first seen in selected range)
Visualization: table
============================================================================ */
with first_seen_all_time as (
  select
    a.clientid::bigint as clientid,
    min(
      timezone(
        'Asia/Kolkata',
        to_timestamp(case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end)
      )
    ) as first_seen_ts_ist
  from vt_alerts a
  where a.alarmid is not null and a.ts > 0
  group by a.clientid
)
select
  f.clientid,
  f.clientid::text as client_name,
  f.first_seen_ts_ist
from first_seen_all_time f
where f.first_seen_ts_ist::date between (select start_date_ist from params) and (select end_date_ist from params)
order by f.first_seen_ts_ist;


/* ============================================================================
Q04) Client Analytics Table
Visualization: table
============================================================================ */
select
  clientid,
  max(client_name) as client_name,
  max(is_priority::int)::int as is_priority,
  count(*)::bigint as generated_alerts,
  count(distinct uniqueid)::bigint as active_vehicles,
  (count(*)::numeric / greatest((select end_date_ist - start_date_ist + 1 from params), 1)) as alerts_per_day,
  (
    count(*)::numeric /
    nullif(count(distinct uniqueid)::numeric * greatest((select end_date_ist - start_date_ist + 1 from params), 1), 0)
  ) as alerts_per_vehicle_day,
  sum((category = 'hardware alerts')::int)::bigint as hardware_alerts,
  sum((category in ('dms','adas'))::int)::bigint as safety_alerts,
  (sum((category = 'hardware alerts')::int)::numeric / nullif(count(*), 0)) as hardware_share,
  sum(review_universe_flag)::bigint as reviewed_alerts,
  sum(is_validated)::bigint as validated_alerts,
  (sum(review_universe_flag)::numeric / nullif(count(*), 0)) as validation_rate_full,
  (sum(is_validated)::numeric / nullif(count(*), 0)) as validation_rate_label_only,
  sum(is_status_true)::bigint as status_true_alerts,
  sum(is_validated_true)::bigint as validated_true_alerts,
  sum(is_reason59)::bigint as reason59_alerts,
  sum(is_manual_false)::bigint as manual_false_alerts,
  (sum(is_status_true)::numeric / nullif(count(*), 0)) as accuracy_status,
  (
    (sum(is_validated_true) + sum(is_reason59))::numeric
    / nullif(sum(is_validated_true) + sum(is_reason59) + sum(is_manual_false), 0)
  ) as accuracy_ground_truth
from enriched
group by clientid
order by generated_alerts desc;


/* ============================================================================
Q05) Weekly Movement (WoW ready)
Visualization: line/table
============================================================================ */
with weekly as (
  select
    date_trunc('week', event_date_ist)::date as week_start_ist,
    count(*)::bigint as generated_alerts,
    count(distinct clientid)::bigint as active_clients,
    count(distinct uniqueid)::bigint as active_vehicles,
    sum(review_universe_flag)::bigint as reviewed_alerts,
    (sum(review_universe_flag)::numeric / nullif(count(*), 0)) as validation_rate_full,
    (
      (sum(is_validated_true) + sum(is_reason59))::numeric
      / nullif(sum(is_validated_true) + sum(is_reason59) + sum(is_manual_false), 0)
    ) as accuracy_ground_truth
  from enriched
  group by 1
)
select
  w.*,
  (w.generated_alerts - lag(w.generated_alerts) over (order by w.week_start_ist)) as generated_alerts_wow_delta,
  ((w.generated_alerts - lag(w.generated_alerts) over (order by w.week_start_ist))::numeric
   / nullif(lag(w.generated_alerts) over (order by w.week_start_ist), 0)) as generated_alerts_wow_pct
from weekly w
order by w.week_start_ist;


/* ============================================================================
Q06) Monthly Movement (MoM ready)
Visualization: line/table
============================================================================ */
with monthly as (
  select
    date_trunc('month', event_date_ist)::date as month_start_ist,
    count(*)::bigint as generated_alerts,
    count(distinct clientid)::bigint as active_clients,
    count(distinct uniqueid)::bigint as active_vehicles,
    sum(review_universe_flag)::bigint as reviewed_alerts,
    (sum(review_universe_flag)::numeric / nullif(count(*), 0)) as validation_rate_full,
    (
      (sum(is_validated_true) + sum(is_reason59))::numeric
      / nullif(sum(is_validated_true) + sum(is_reason59) + sum(is_manual_false), 0)
    ) as accuracy_ground_truth
  from enriched
  group by 1
)
select
  m.*,
  (m.generated_alerts - lag(m.generated_alerts) over (order by m.month_start_ist)) as generated_alerts_mom_delta,
  ((m.generated_alerts - lag(m.generated_alerts) over (order by m.month_start_ist))::numeric
   / nullif(lag(m.generated_alerts) over (order by m.month_start_ist), 0)) as generated_alerts_mom_pct
from monthly m
order by m.month_start_ist;


/* ============================================================================
Q07) Modified Alerts Weekly + Transition Map
Visualization: table
============================================================================ */
select
  date_trunc('week', coalesce(modified_ts_ist, event_ts_ist))::date as week_start_ist,
  coalesce(nullif(old_alert_type, ''), '(unknown_old)') as old_alert_type,
  coalesce(nullif(new_alert_type, ''), '(unknown_new)') as new_alert_type,
  count(distinct alarmid)::bigint as modified_alerts
from enriched
where is_reassigned = 1
group by 1,2,3
order by week_start_ist desc, modified_alerts desc;


/* ============================================================================
Q08) Validation Coverage Weekly (All vs Priority)
Visualization: line chart
============================================================================ */
with agg as (
  select
    date_trunc('week', event_date_ist)::date as week_start_ist,
    'all_clients'::text as scope,
    count(*)::bigint as generated_alerts,
    sum(review_universe_flag)::bigint as reviewed_alerts,
    sum(is_validated)::bigint as validated_alerts
  from enriched
  group by 1
  union all
  select
    date_trunc('week', event_date_ist)::date as week_start_ist,
    'priority_clients'::text as scope,
    count(*)::bigint as generated_alerts,
    sum(review_universe_flag)::bigint as reviewed_alerts,
    sum(is_validated)::bigint as validated_alerts
  from enriched
  where is_priority = true
  group by 1
)
select
  week_start_ist,
  scope,
  generated_alerts,
  reviewed_alerts,
  validated_alerts,
  (reviewed_alerts::numeric / nullif(generated_alerts, 0)) as validation_rate_full,
  (validated_alerts::numeric / nullif(generated_alerts, 0)) as validation_rate_label_only,
  (generated_alerts - reviewed_alerts) as pending_validation_backlog
from agg
order by week_start_ist, scope;


/* ============================================================================
Q09) Priority Clients: Deleted by Alert Type (manual vs reason59)
Visualization: horizontal bar/table
============================================================================ */
select
  alerttype,
  sum(is_manual_false)::bigint as deleted_alerts_manual,
  sum(is_reason59)::bigint as deleted_alerts_reason59,
  count(*)::bigint as total_alerts,
  (sum(is_manual_false)::numeric / nullif(count(*), 0)) as manual_deleted_rate,
  (sum(is_reason59)::numeric / nullif(count(*), 0)) as reason59_rate
from enriched
where is_priority = true
group by alerttype
order by deleted_alerts_manual desc;


/* ============================================================================
Q10) Accuracy Trend Daily (All vs Priority)
Visualization: line chart
============================================================================ */
with agg as (
  select
    event_date_ist,
    'all_clients'::text as scope,
    count(*)::bigint as generated_alerts,
    sum(is_status_true)::bigint as status_true_alerts,
    sum(is_validated_true)::bigint as validated_true_alerts,
    sum(is_reason59)::bigint as reason59_alerts,
    sum(is_manual_false)::bigint as manual_false_alerts,
    sum(review_universe_flag)::bigint as reviewed_alerts
  from enriched
  group by 1
  union all
  select
    event_date_ist,
    'priority_clients'::text as scope,
    count(*)::bigint as generated_alerts,
    sum(is_status_true)::bigint as status_true_alerts,
    sum(is_validated_true)::bigint as validated_true_alerts,
    sum(is_reason59)::bigint as reason59_alerts,
    sum(is_manual_false)::bigint as manual_false_alerts,
    sum(review_universe_flag)::bigint as reviewed_alerts
  from enriched
  where is_priority = true
  group by 1
)
select
  event_date_ist,
  scope,
  generated_alerts,
  reviewed_alerts,
  (reviewed_alerts::numeric / nullif(generated_alerts, 0)) as validation_rate_full,
  (status_true_alerts::numeric / nullif(generated_alerts, 0)) as accuracy_status,
  (
    (validated_true_alerts + reason59_alerts)::numeric
    / nullif(validated_true_alerts + reason59_alerts + manual_false_alerts, 0)
  ) as accuracy_ground_truth
from agg
order by event_date_ist, scope;


/* ============================================================================
Q11) Per-Alert Accuracy Snapshot (All + Priority)
Visualization: table / bar
============================================================================ */
with scoped as (
  select
    'all_clients'::text as scope,
    alerttype,
    count(*)::bigint as generated_alerts,
    sum(review_universe_flag)::bigint as reviewed_alerts,
    sum(is_status_true)::bigint as status_true_alerts,
    sum(is_validated_true)::bigint as validated_true_alerts,
    sum(is_reason59)::bigint as reason59_alerts,
    sum(is_manual_false)::bigint as manual_false_alerts
  from enriched
  group by alerttype
  union all
  select
    'priority_clients'::text as scope,
    alerttype,
    count(*)::bigint as generated_alerts,
    sum(review_universe_flag)::bigint as reviewed_alerts,
    sum(is_status_true)::bigint as status_true_alerts,
    sum(is_validated_true)::bigint as validated_true_alerts,
    sum(is_reason59)::bigint as reason59_alerts,
    sum(is_manual_false)::bigint as manual_false_alerts
  from enriched
  where is_priority = true
  group by alerttype
)
select
  s.scope,
  s.alerttype,
  s.generated_alerts,
  s.reviewed_alerts,
  s.status_true_alerts,
  s.validated_true_alerts,
  s.reason59_alerts,
  s.manual_false_alerts,
  (s.generated_alerts::numeric / nullif(sum(s.generated_alerts) over (partition by s.scope), 0)) as share_of_alerts,
  (s.reviewed_alerts::numeric / nullif(s.generated_alerts, 0)) as validation_rate_full,
  (s.status_true_alerts::numeric / nullif(s.generated_alerts, 0)) as accuracy_status,
  (
    (s.validated_true_alerts + s.reason59_alerts)::numeric
    / nullif(s.validated_true_alerts + s.reason59_alerts + s.manual_false_alerts, 0)
  ) as accuracy_ground_truth
from scoped s
order by s.scope, accuracy_ground_truth desc nulls last;


/* ============================================================================
Q12) Hardware KPI Snapshot
Visualization: number cards
============================================================================ */
with vehicle_days as (
  select count(*)::numeric as vehicle_days
  from (select distinct event_date_ist, uniqueid from enriched) x
)
select
  count(*) filter (where category = 'hardware alerts')::bigint as hardware_alerts,
  count(distinct uniqueid) filter (where category = 'hardware alerts')::bigint as vehicles_with_hw_alert,
  count(distinct uniqueid)::bigint as total_active_vehicles,
  (
    count(distinct uniqueid) filter (where category = 'hardware alerts')::numeric
    / nullif(count(distinct uniqueid), 0)
  ) as pct_vehicles_with_hw_alert,
  (
    (count(*) filter (where category = 'hardware alerts'))::numeric
    / nullif((select vehicle_days from vehicle_days), 0)
  ) * 100 as hardware_alerts_per_100_vehicle_days
from enriched;


/* ============================================================================
Q13) Top Hardware Alert Types
Visualization: horizontal bar
============================================================================ */
select
  alerttype,
  count(*)::bigint as hardware_alerts,
  count(distinct uniqueid)::bigint as affected_vehicles,
  (count(*)::numeric / nullif(count(distinct uniqueid), 0)) as alerts_per_affected_vehicle
from enriched
where category = 'hardware alerts'
group by alerttype
order by hardware_alerts desc;


/* ============================================================================
Q14) Persistent Hardware Issues (Ops list)
Visualization: table
============================================================================ */
select
  clientid,
  max(client_name) as client_name,
  uniqueid,
  alerttype,
  count(*)::bigint as alert_count,
  count(distinct event_date_ist)::bigint as distinct_days,
  min(event_ts_ist) as first_seen_ist,
  max(event_ts_ist) as last_seen_ist,
  (count(distinct event_date_ist)::numeric * ln(count(*) + 1)) as persistence_score
from enriched
where category = 'hardware alerts'
group by clientid, uniqueid, alerttype
having count(distinct event_date_ist) >= {{min_persistent_days}}
order by persistence_score desc, alert_count desc;


/* ============================================================================
Q15) Alert Trend by Category (daily)
Visualization: line
============================================================================ */
select
  event_date_ist,
  category,
  count(*)::bigint as generated_alerts
from enriched
group by event_date_ist, category
order by event_date_ist, category;


/* ============================================================================
Q16) Correlation (Client-Day scope)
Visualization: table
============================================================================ */
with daily as (
  select
    event_date_ist,
    clientid,
    alerttype,
    category,
    count(*)::numeric as alert_count
  from enriched
  group by 1,2,3,4
),
pairs as (
  select
    d1.clientid,
    d1.alerttype as hardware_alerttype,
    d2.alerttype as safety_alerttype,
    d1.event_date_ist,
    d1.alert_count as hardware_count,
    d2.alert_count as safety_count
  from daily d1
  join daily d2
    on d1.clientid = d2.clientid
   and d1.event_date_ist = d2.event_date_ist
  where d1.category = 'hardware alerts'
    and d2.category in ('dms','adas')
)
select
  clientid,
  hardware_alerttype,
  safety_alerttype,
  corr(hardware_count, safety_count) as pearson_corr,
  avg((hardware_count > 0 and safety_count > 0)::int)::numeric as cooccurrence_rate_by_day,
  count(*)::bigint as points
from pairs
group by clientid, hardware_alerttype, safety_alerttype
having count(*) >= {{min_points}}
order by pearson_corr desc nulls last;


/* ============================================================================
Q17) Correlation (Global-Day scope)
Visualization: table
============================================================================ */
with daily as (
  select
    event_date_ist,
    alerttype,
    category,
    count(*)::numeric as alert_count
  from enriched
  group by 1,2,3
),
pairs as (
  select
    d1.alerttype as hardware_alerttype,
    d2.alerttype as safety_alerttype,
    d1.event_date_ist,
    d1.alert_count as hardware_count,
    d2.alert_count as safety_count
  from daily d1
  join daily d2 on d1.event_date_ist = d2.event_date_ist
  where d1.category = 'hardware alerts'
    and d2.category in ('dms','adas')
)
select
  hardware_alerttype,
  safety_alerttype,
  corr(hardware_count, safety_count) as pearson_corr,
  avg((hardware_count > 0 and safety_count > 0)::int)::numeric as cooccurrence_rate_by_day,
  count(*)::bigint as points
from pairs
group by hardware_alerttype, safety_alerttype
having count(*) >= {{min_points}}
order by pearson_corr desc nulls last;


/* ============================================================================
Q18) Time-Window Co-occurrence (same vehicle, +/- minutes)
Visualization: table
============================================================================ */
with safety as (
  select *
  from enriched
  where category in ('dms','adas')
),
hardware as (
  select *
  from enriched
  where category = 'hardware alerts'
),
matched as (
  select
    s.alarmid,
    s.alerttype as safety_alerttype,
    exists (
      select 1
      from hardware h
      where h.uniqueid = s.uniqueid
        and h.event_ts_ist between s.event_ts_ist - make_interval(mins => {{window_minutes}})
                               and s.event_ts_ist + make_interval(mins => {{window_minutes}})
    ) as has_hardware_nearby
  from safety s
)
select
  safety_alerttype,
  count(*)::bigint as safety_alerts,
  sum(has_hardware_nearby::int)::bigint as matched_alerts,
  (sum(has_hardware_nearby::int)::numeric / nullif(count(*), 0)) as cooccurrence_rate
from matched
group by safety_alerttype
order by cooccurrence_rate desc nulls last;


/* ============================================================================
Q19) False Pressure by Alert Type
Visualization: bar/table
============================================================================ */
select
  alerttype,
  count(*)::bigint as generated_alerts,
  sum(is_manual_false)::bigint as manual_false_alerts,
  sum(is_reason59)::bigint as reason59_alerts,
  ((sum(is_manual_false) + sum(is_reason59))::numeric / nullif(count(*), 0)) as false_pressure_rate,
  (sum(is_manual_false)::numeric / nullif(count(*), 0)) as manual_false_rate,
  (sum(is_reason59)::numeric / nullif(count(*), 0)) as reason59_rate
from enriched
group by alerttype
order by false_pressure_rate desc nulls last;


/* ============================================================================
Q20) Data Reliability Trend
Visualization: line chart
============================================================================ */
select
  event_date_ist,
  count(*)::bigint as generated_alerts,
  sum(is_missing_video)::bigint as missing_video_alerts,
  sum(is_missing_gps)::bigint as missing_gps_alerts,
  sum(is_missing_speed)::bigint as missing_speed_alerts,
  sum((category = 'hardware alerts')::int)::bigint as hardware_alerts,
  (sum(is_missing_video)::numeric / nullif(count(*), 0)) as missing_video_rate,
  (sum(is_missing_gps)::numeric / nullif(count(*), 0)) as missing_gps_rate,
  (sum(is_missing_speed)::numeric / nullif(count(*), 0)) as missing_speed_rate,
  (sum((category = 'hardware alerts')::numeric / nullif(count(*), 0))) as hardware_alert_share
from enriched
group by event_date_ist
order by event_date_ist;
