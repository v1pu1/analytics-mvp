-- VT Analytics Revamp: Canonical Data Model
-- This script is additive and does not replace existing dashboard artifacts.
-- Assumptions:
-- 1) vt_alert_table.ts can be seconds or milliseconds. We auto-detect with threshold >= 1e12.
-- 2) validated_vt_alerts contains CT-reviewed positives (with optional validated false from label table).
-- 3) false_safety_alerts_vt.reason values are normalized case-insensitively:
--      invalidated bucket: reason in ('59','invalidated','invalidate','model_invalidated','model deleted')
--      manual_delete bucket: everything else
-- 4) modified_vt_alerts_table indicates reassignment lineage; both original and re-attributed options are preserved.

create schema if not exists analytics;

-- Base-table indexes for dashboard workload
create index if not exists idx_vt_alert_table_alarmid on public.vt_alert_table(alarmid);
create index if not exists idx_vt_alert_table_ts on public.vt_alert_table(ts);
create index if not exists idx_vt_alert_table_client_ts on public.vt_alert_table(clientid, ts);
create index if not exists idx_vt_alert_table_alerttype_ts on public.vt_alert_table(alerttype, ts);
create index if not exists idx_validated_vt_alerts_alarmid on public.validated_vt_alerts(alarmid);
create index if not exists idx_false_safety_alerts_vt_alarmid on public.false_safety_alerts_vt(alarmid);
create index if not exists idx_modified_vt_alerts_alarmid on public.modified_vt_alerts_table(alarm_id);

-- ============================================================
-- 1) Alert catalog dimension
-- ============================================================
create table if not exists analytics.dim_alert_type (
  alerttype text primary key,
  alert_name text not null,
  description text not null,
  source text not null,
  category text not null
);

insert into analytics.dim_alert_type(alerttype, alert_name, description, source, category)
values
('cabinOccupancy','Cabin Occupancy','Number of people in cabin exceeds configured threshold','Taabi','misc'),
('occlusion','Camera Blocked','Camera view is blocked by some object','Mettax','hardware alerts'),
('dashcamOffline','Dashcam Offline','Check if dashcam went offline','Taabi','hardware alerts'),
('deviceConnected','Device Connected','Device connected after outage','Mettax','hardware alerts'),
('outage','Device Disconnected','Device disconnected due to voltage issue','Mettax','hardware alerts'),
('longTimeWithoutLookingAhead','Distracted Driving','Driver distracted / not looking ahead','Mettax','dms'),
('fatigueWarn','Fatigue Warning','Driver fatigued / drowsy detected','Mettax','dms'),
('forwardCollisionWarning','Forward Collision Warning','Risk of collision with vehicle ahead','Mettax','adas'),
('gpsBlindZone','GPS Blind Zone','GPS signal unavailable (e.g., tunnel)','Mettax','hardware alerts'),
('gpsPositionStuck','GPS Position Stuck','Data coming but device stuck at same GPS position','Taabi','hardware alerts'),
('accOff','Ignition Off','Ignition turned OFF','Mettax','misc'),
('accOn','Ignition On','Ignition turned ON','Mettax','misc'),
('laneShift','Lane Departure Warning','Unintentional lane departure detected','Mettax','adas'),
('videoSignalLost','Loss of Video','Video signal interrupted or not received','Mettax','hardware alerts'),
('memoryCardFailure','Memory Card Failure','Failure to store videos even though vehicle running','Taabi','hardware alerts'),
('badCameraAngle','Misaligned Camera','Camera not aligned properly','Taabi','hardware alerts'),
('handheldPhoneCall','Mobile Distraction','Driver detected using mobile phone','Mettax','dms'),
('sos','Panic Pressed','Manual emergency button pressed','Mettax','misc'),
('pedestrianBang','Pedestrian & 2W Warning','Two-wheeler or pedestrian detected indicating collision risk','Mettax','adas'),
('bang','Possible Collision','Impact or collision detected','Mettax','misc'),
('hardBraking','Rollover Detection','Sudden braking / rollover-type event detected','Mettax','misc'),
('mainMemoryFault','SD Card Failure','Internal memory/storage failure detected','Mettax','hardware alerts'),
('seatBelt','Seatbelt Violation','Driver not wearing seatbelt','Mettax','dms'),
('smoking','Smoking Detection','Driver detected smoking','Mettax','dms'),
('overspeedWarning','Speed Limit Violation','Vehicle exceeding configured speed threshold','Mettax','misc'),
('closeProximity','Too Close','Vehicle dangerously close to object/vehicle ahead','Mettax','adas'),
('inactiveVTAlert','Vehicle Inactive','Vehicle traveled significant distance/time but no alerts present','Taabi','misc'),
('wrongTimezone','Wrong Timezone','Device timezone configuration incorrect','Taabi','hardware alerts'),
('batteryVoltageDrop','Battery Voltage Drop','External vehicle battery voltage below configured threshold','Taabi','hardware alerts')
on conflict (alerttype) do update set
  alert_name = excluded.alert_name,
  description = excluded.description,
  source = excluded.source,
  category = excluded.category;

-- ============================================================
-- 2) Client dimension (assumes canonical client table exists)
-- NOTE: Replace public.users/loginid/name columns if your instance differs.
-- ============================================================
drop view if exists analytics.dim_client cascade;
create view analytics.dim_client as
with base_client as (
  select
    u.loginid::bigint as clientid,
    coalesce(nullif(trim(u.name), ''), nullif(trim(u.username), ''), u.loginid::text) as client_name
  from public.users u
  where u.loginid is not null
),
priority_clients(clientid) as (
  values
    (11080),(11248),(11401),(10737),(10758),(11082),(10540),(11427),
    (11388),(11410),(11441),(10999),(11428),(11463),(11294)
)
select
  b.clientid,
  b.client_name,
  case when p.clientid is not null then true else false end as is_priority
from base_client b
left join priority_clients p on p.clientid = b.clientid;

-- ============================================================
-- 3) Base + enriched fact view
-- ============================================================
drop view if exists analytics.fact_alerts_enriched cascade;
create view analytics.fact_alerts_enriched as
with vt_norm as (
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
    case when coalesce(array_length(a.file_urls, 1), 0) = 0 then 1 else 0 end as is_missing_video,
    a.ts
  from public.vt_alert_table a
  where a.alarmid is not null
    and a.ts > 0
  order by a.alarmid, a.ts desc
),
val as (
  select
    v.alarmid::text as alarmid,
    bool_or(coalesce(l.is_true_alert, false)) as is_validated_true,
    bool_or(coalesce(l.is_true_alert, false) = false) as is_validated_false
  from public.validated_vt_alerts v
  left join public.vt_alert_labels l on l.id = v.label_id
  group by v.alarmid
),
fsav as (
  select
    f.alarmid::text as alarmid,
    bool_or(lower(trim(coalesce(f.reason::text,''))) in ('59','invalidated','invalidate','model_invalidated','model deleted')) as is_invalidated,
    bool_or(not (lower(trim(coalesce(f.reason::text,''))) in ('59','invalidated','invalidate','model_invalidated','model deleted'))) as is_manual_delete,
    max(lower(trim(coalesce(f.reason::text,'')))) as any_false_reason
  from public.false_safety_alerts_vt f
  group by f.alarmid
),
mod as (
  select distinct on (m.alarm_id)
    m.alarm_id::text as alarmid,
    coalesce(m.old_alarm_type, '')::text as old_alert_type,
    coalesce(m.new_alarm_type, '')::text as new_alert_type,
    timezone('Asia/Kolkata', coalesce(m.modified_at, m.created_at, m.alarm_time) at time zone 'UTC') as modified_ts_ist
  from public.modified_vt_alerts_table m
  where m.alarm_id is not null
  order by m.alarm_id, coalesce(m.modified_at, m.created_at, m.alarm_time) desc
)
select
  vt.*,
  coalesce(dc.client_name, vt.clientid::text) as client_name,
  coalesce(dc.is_priority, false) as is_priority,
  coalesce(cat.alert_name, vt.alerttype) as alert_name,
  coalesce(cat.description, '') as alert_description,
  coalesce(cat.source, 'Unknown') as source,
  coalesce(cat.category, 'uncategorized') as category,
  case when val.alarmid is not null then 1 else 0 end as is_validated,
  case when coalesce(val.is_validated_true, false) then 1 else 0 end as is_validated_true,
  case when coalesce(val.is_validated_false, false) then 1 else 0 end as is_validated_false,
  case when coalesce(fsav.is_manual_delete, false) then 1 else 0 end as is_manual_false,
  case when coalesce(fsav.is_invalidated, false) then 1 else 0 end as is_reason59,
  case when fsav.alarmid is not null then 1 else 0 end as is_in_false_table,
  case
    when coalesce(fsav.is_invalidated, false) then 'invalidated'
    when coalesce(fsav.is_manual_delete, false) then 'manual_delete'
    when fsav.alarmid is not null then 'unknown'
    else 'none'
  end as false_reason_group,
  case when mod.alarmid is not null then 1 else 0 end as is_reassigned,
  mod.old_alert_type,
  mod.new_alert_type,
  mod.modified_ts_ist,
  case
    when (val.alarmid is not null or fsav.alarmid is not null) then 1
    else 0
  end as review_universe_flag
from vt_norm vt
left join analytics.dim_alert_type cat on cat.alerttype = vt.alerttype
left join analytics.dim_client dc on dc.clientid = vt.clientid
left join val on val.alarmid = vt.alarmid
left join fsav on fsav.alarmid = vt.alarmid
left join mod on mod.alarmid = vt.alarmid;

-- ============================================================
-- 4) Aggregates
-- ============================================================
create materialized view if not exists analytics.fact_vehicle_daily as
select
  event_date_ist,
  clientid,
  client_name,
  is_priority,
  vehicle_key,
  uniqueid,
  count(*) as generated_alerts,
  sum(is_hardware_alert::int) as hardware_alerts,
  sum((category in ('dms','adas'))::int) as safety_alerts,
  sum(review_universe_flag) as reviewed_alerts,
  sum(is_status_true) as status_true_alerts,
  sum(is_validated_true) as validated_true_alerts,
  sum(is_reason59) as invalidated_alerts,
  sum(is_manual_false) as manual_false_alerts
from (
  select
    f.*,
    (f.category = 'hardware alerts') as is_hardware_alert
  from analytics.fact_alerts_enriched f
) z
group by event_date_ist, clientid, client_name, is_priority, vehicle_key, uniqueid;

create index if not exists idx_fvd_date_client on analytics.fact_vehicle_daily(event_date_ist, clientid);
create index if not exists idx_fvd_vehicle_date on analytics.fact_vehicle_daily(uniqueid, event_date_ist);

create materialized view if not exists analytics.fact_client_daily as
select
  event_date_ist,
  clientid,
  client_name,
  is_priority,
  count(*) as generated_alerts,
  count(distinct vehicle_key) as active_vehicles,
  sum((category = 'hardware alerts')::int) as hardware_alerts,
  sum((category in ('dms','adas'))::int) as safety_alerts,
  sum(review_universe_flag) as reviewed_alerts,
  sum(is_status_true) as status_true_alerts,
  sum(is_validated_true) as validated_true_alerts,
  sum(is_reason59) as invalidated_alerts,
  sum(is_manual_false) as manual_false_alerts
from analytics.fact_alerts_enriched
group by event_date_ist, clientid, client_name, is_priority;

create index if not exists idx_fcd_date_client on analytics.fact_client_daily(event_date_ist, clientid);
create index if not exists idx_fcd_priority_date on analytics.fact_client_daily(is_priority, event_date_ist);

-- Optional co-occurrence cache (daily)
create materialized view if not exists analytics.fact_correlations as
with daily as (
  select
    event_date_ist,
    clientid,
    alerttype,
    category,
    count(*) as alert_count
  from analytics.fact_alerts_enriched
  group by 1,2,3,4
),
pivot as (
  select
    d1.event_date_ist,
    d1.clientid,
    d1.alerttype as hardware_alerttype,
    d2.alerttype as safety_alerttype,
    d1.alert_count as hardware_count,
    d2.alert_count as safety_count
  from daily d1
  join daily d2
    on d1.event_date_ist = d2.event_date_ist
   and d1.clientid = d2.clientid
  where d1.category = 'hardware alerts'
    and d2.category in ('dms','adas')
)
select
  clientid,
  hardware_alerttype,
  safety_alerttype,
  corr(hardware_count::double precision, safety_count::double precision) as pearson_corr,
  avg((hardware_count > 0 and safety_count > 0)::int)::double precision as cooccurrence_rate_by_day,
  count(*) as points
from pivot
group by clientid, hardware_alerttype, safety_alerttype;

create index if not exists idx_fact_corr_client on analytics.fact_correlations(clientid);

-- Refresh examples:
-- refresh materialized view concurrently analytics.fact_vehicle_daily;
-- refresh materialized view concurrently analytics.fact_client_daily;
-- refresh materialized view concurrently analytics.fact_correlations;
