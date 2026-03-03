-- Run during low-traffic windows.
-- These pre-aggregates reduce repeated scanning for the dashboard.

create schema if not exists analytics;

create materialized view if not exists analytics.mv_vt_alert_daily as
with base_alerts as (
  select distinct on (a.alarmid)
    a.alarmid,
    a.clientid,
    a.uniqueid,
    a.alerttype,
    a.status,
    a.speed,
    a.lat,
    a.lng,
    a.file_urls,
    timezone('Asia/Kolkata', to_timestamp(a.ts)) as event_ts_ist,
    date_trunc('day', timezone('Asia/Kolkata', to_timestamp(a.ts)))::date as event_date_ist
  from public.vt_alert_table a
  where a.ts > 0
    and a.alarmid is not null
  order by a.alarmid, a.ts desc
),
validation as (
  select v.alarmid, l.is_true_alert
  from public.validated_vt_alerts v
  join public.vt_alert_labels l on l.id = v.label_id
),
reassign as (
  select distinct alarm_id as alarmid
  from public.modified_vt_alerts_table
),
manual_false as (
  select alarmid, bool_or(reason = '59') as is_reason_59, true as is_manual_false
  from public.false_safety_alerts_vt
  group by alarmid
)
select
  b.event_date_ist,
  b.clientid,
  b.alerttype,
  count(*) as generated_alerts,
  count(*) filter (where v.alarmid is not null) as validated_alerts,
  count(*) filter (where v.is_true_alert = true) as validated_true_alerts,
  count(*) filter (where v.is_true_alert = false) as validated_false_alerts,
  count(*) filter (where r.alarmid is not null) as reassigned_alerts,
  count(*) filter (where mf.is_manual_false) as manual_false_alerts,
  count(*) filter (where mf.is_reason_59) as manual_invalid_reason59_alerts,
  count(*) filter (where b.status = 1) as status_true_alerts,
  count(*) filter (where b.status = 0) as status_false_alerts,
  count(*) filter (where b.speed is null) as alerts_without_speed,
  count(*) filter (where b.lat is null or b.lng is null) as alerts_without_gps,
  count(*) filter (where coalesce(array_length(b.file_urls,1),0)=0) as alerts_without_video,
  count(distinct b.uniqueid) as active_vehicles
from base_alerts b
left join validation v on v.alarmid = b.alarmid
left join reassign r on r.alarmid = b.alarmid
left join manual_false mf on mf.alarmid = b.alarmid
group by 1,2,3;

create index if not exists idx_mv_vt_alert_daily_date on analytics.mv_vt_alert_daily(event_date_ist);
create index if not exists idx_mv_vt_alert_daily_client_date on analytics.mv_vt_alert_daily(clientid, event_date_ist);
create index if not exists idx_mv_vt_alert_daily_type_date on analytics.mv_vt_alert_daily(alerttype, event_date_ist);

-- Refresh cadence: every 15 minutes for latest day, nightly full refresh.
-- refresh materialized view concurrently analytics.mv_vt_alert_daily;
