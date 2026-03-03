-- VT Safety Intelligence Dashboard: Metric Query Pack
-- Parameter conventions
-- :start_epoch bigint (UTC epoch seconds)
-- :end_epoch bigint   (UTC epoch seconds)
-- :alert_types text[]
-- :priority_client_ids bigint[]

-- =====================================================
-- 0) Build one base dataset once per request window
-- =====================================================
-- Run this once, then run metrics against tmp_vt_facts in the same session.

drop table if exists tmp_vt_facts;

create temp table tmp_vt_facts as
with base_alerts as (
  select distinct on (a.alarmid)
    a.alarmid,
    a.clientid,
    a.uniqueid,
    a.alerttype,
    timezone('Asia/Kolkata', to_timestamp(a.ts)) as event_ts_ist,
    date_trunc('day', timezone('Asia/Kolkata', to_timestamp(a.ts)))::date as event_date_ist,
    extract(hour from timezone('Asia/Kolkata', to_timestamp(a.ts)))::int as event_hour_ist,
    case when a.status = 1 then 1 else 0 end as is_status_true,
    case when a.status = 0 then 1 else 0 end as is_status_false,
    case when a.speed is null then 1 else 0 end as is_missing_speed,
    case when a.lat is null or a.lng is null then 1 else 0 end as is_missing_gps,
    case when coalesce(array_length(a.file_urls, 1), 0) = 0 then 1 else 0 end as is_missing_video
  from public.vt_alert_table a
  where a.ts > 0
    and a.alarmid is not null
    and a.ts >= :start_epoch
    and a.ts < :end_epoch
    and a.alerttype = any(:alert_types)
  order by a.alarmid, a.ts desc
),
validation as (
  select v.alarmid, bool_or(l.is_true_alert) as is_true_alert
  from public.validated_vt_alerts v
  join public.vt_alert_labels l on l.id = v.label_id
  join base_alerts b on b.alarmid = v.alarmid
  group by v.alarmid
),
reassign as (
  select distinct m.alarm_id as alarmid
  from public.modified_vt_alerts_table m
  join base_alerts b on b.alarmid = m.alarm_id
),
manual_false as (
  select
    f.alarmid,
    bool_or(f.reason <> '59') as is_manual_false,
    bool_or(f.reason = '59') as is_reason59
  from public.false_safety_alerts_vt f
  join base_alerts b on b.alarmid = f.alarmid
  group by f.alarmid
)
select
  b.*,
  case when v.alarmid is not null then 1 else 0 end as is_validated,
  case when v.is_true_alert then 1 else 0 end as is_validated_true,
  case when v.alarmid is not null and coalesce(v.is_true_alert, false) = false then 1 else 0 end as is_validated_false,
  case when r.alarmid is not null then 1 else 0 end as is_reassigned,
  case when mf.is_manual_false then 1 else 0 end as is_manual_false,
  case when mf.is_reason59 then 1 else 0 end as is_reason59
from base_alerts b
left join validation v on v.alarmid = b.alarmid
left join reassign r on r.alarmid = b.alarmid
left join manual_false mf on mf.alarmid = b.alarmid;

create index on tmp_vt_facts(event_date_ist, alerttype);
create index on tmp_vt_facts(clientid, event_date_ist);

-- =====================================================
-- 1) Fleet Overview metrics
-- =====================================================
with latest_vehicle as (
  select distinct on (uniqueid) uniqueid, clientid, event_ts_ist, event_date_ist
  from tmp_vt_facts
  order by uniqueid, event_ts_ist desc
),
daily as (
  select event_date_ist, count(*) as generated_alerts, count(distinct uniqueid) as active_vehicles
  from tmp_vt_facts
  group by 1
)
select
  (select count(*) from latest_vehicle where event_date_ist = timezone('Asia/Kolkata', now())::date) as active_vehicles_today,
  (select count(*) from latest_vehicle where event_ts_ist >= timezone('Asia/Kolkata', now()) - interval '24 hour') as vehicles_reporting_24h,
  (select count(distinct uniqueid) from tmp_vt_facts) as vehicles_generating_alerts,
  (select count(distinct clientid) from tmp_vt_facts) as clients_onboarded,
  (select count(*) from tmp_vt_facts where event_date_ist = timezone('Asia/Kolkata', now())::date) as alerts_generated_today,
  (select avg(generated_alerts::numeric / nullif(active_vehicles,0)) from daily) as alerts_per_vehicle_day_avg;

-- =====================================================
-- 2) Clients onboarded monthly (current quarter)
-- =====================================================
with q as (
  select
    extract(epoch from (date_trunc('quarter', timezone('Asia/Kolkata', now())) at time zone 'Asia/Kolkata'))::bigint as q_start_epoch,
    extract(epoch from (timezone('Asia/Kolkata', now()) at time zone 'Asia/Kolkata'))::bigint as q_end_epoch
),
first_seen as (
  select a.clientid, min(a.ts) as first_ts
  from public.vt_alert_table a, q
  where a.ts > 0
    and a.alarmid is not null
    and a.ts >= q.q_start_epoch
    and a.ts < q.q_end_epoch
  group by a.clientid
)
select
  date_trunc('month', timezone('Asia/Kolkata', to_timestamp(first_ts)))::date as month_start_ist,
  count(*) as onboarded_clients
from first_seen
group by 1
order by 1;

-- =====================================================
-- 3) Algorithm performance (ground-truth recommended)
-- =====================================================

-- 3.1 Total ground-truth accuracy trend (all)
select
  event_date_ist,
  sum(is_validated_true)::numeric / nullif(sum(is_validated_true) + sum(is_manual_false),0) as accuracy_model_ground_truth
from tmp_vt_facts
group by 1
order by 1;

-- 3.2 Total ground-truth accuracy trend (priority)
select
  event_date_ist,
  sum(is_validated_true)::numeric / nullif(sum(is_validated_true) + sum(is_manual_false),0) as accuracy_model_ground_truth
from tmp_vt_facts
where clientid = any(:priority_client_ids)
group by 1
order by 1;

-- 3.3 Alert-wise ground-truth accuracy trend (all)
select
  event_date_ist,
  alerttype,
  sum(is_validated_true)::numeric / nullif(sum(is_validated_true) + sum(is_manual_false),0) as accuracy_model_ground_truth
from tmp_vt_facts
group by 1,2
order by 1,2;

-- 3.4 Alert-wise ground-truth accuracy trend (priority)
select
  event_date_ist,
  alerttype,
  sum(is_validated_true)::numeric / nullif(sum(is_validated_true) + sum(is_manual_false),0) as accuracy_model_ground_truth
from tmp_vt_facts
where clientid = any(:priority_client_ids)
group by 1,2
order by 1,2;

-- 3.5 Per-alert snapshot (last 7 days, all, ground-truth)
with max_day as (select max(event_date_ist) as d from tmp_vt_facts)
select
  alerttype,
  sum(is_validated_true) as validated_true_alerts,
  sum(is_manual_false) as manual_false_alerts,
  count(*) as generated_alerts,
  sum(is_validated_true)::numeric / nullif(sum(is_validated_true) + sum(is_manual_false),0) as accuracy_model_ground_truth
from tmp_vt_facts, max_day
where event_date_ist >= (max_day.d - interval '6 day')
group by 1
order by accuracy_model_ground_truth desc;

-- 3.6 Status proxy accuracy (optional operational view)
select
  event_date_ist,
  sum(is_status_true)::numeric / nullif(count(*),0) as accuracy_status_proxy
from tmp_vt_facts
group by 1
order by 1;

-- =====================================================
-- 4) Modified alerts
-- =====================================================

-- 4.1 Weekly modified count (all + priority)
select
  date_trunc(
    'week',
    timezone('Asia/Kolkata', coalesce(m.modified_at, m.created_at, m.alarm_time) at time zone 'UTC')
  )::date as week_start_ist,
  count(*) as modified_alerts,
  count(*) filter (where m.client_login_id = any(:priority_client_ids)) as modified_alerts_priority
from public.modified_vt_alerts_table m
where coalesce(m.modified_at, m.created_at, m.alarm_time) >= (to_timestamp(:start_epoch) at time zone 'UTC')
  and coalesce(m.modified_at, m.created_at, m.alarm_time) < (to_timestamp(:end_epoch) at time zone 'UTC')
  and coalesce(m.new_alarm_type, m.old_alarm_type) = any(:alert_types)
group by 1
order by 1;

-- 4.2 Old -> new transitions
select
  coalesce(m.old_alarm_type, 'UNKNOWN') as old_alert_type,
  coalesce(m.new_alarm_type, 'UNKNOWN') as new_alert_type,
  count(*) as transition_count,
  count(*) filter (where m.client_login_id = any(:priority_client_ids)) as transition_count_priority
from public.modified_vt_alerts_table m
where coalesce(m.modified_at, m.created_at, m.alarm_time) >= (to_timestamp(:start_epoch) at time zone 'UTC')
  and coalesce(m.modified_at, m.created_at, m.alarm_time) < (to_timestamp(:end_epoch) at time zone 'UTC')
  and (
    coalesce(m.old_alarm_type, '') = any(:alert_types)
    or coalesce(m.new_alarm_type, '') = any(:alert_types)
  )
group by 1,2
order by transition_count desc;

-- =====================================================
-- 5) Validation coverage
-- =====================================================

-- 5.1 Weekly validation rate
select
  date_trunc('week', event_ts_ist)::date as week_start_ist,
  sum(is_validated) as validated_alerts,
  count(*) as generated_alerts,
  sum(is_validated)::numeric / nullif(count(*),0) as validation_rate
from tmp_vt_facts
group by 1
order by 1;

-- 5.2 Backlog (all + priority)
select
  (count(*) - sum(is_validated)) as backlog_all,
  (
    count(*) filter (where clientid = any(:priority_client_ids))
    - sum(is_validated) filter (where clientid = any(:priority_client_ids))
  ) as backlog_priority
from tmp_vt_facts;

-- 5.3 Average validations/day (priority)
with d as (
  select event_date_ist, sum(is_validated) as validated_alerts
  from tmp_vt_facts
  where clientid = any(:priority_client_ids)
  group by 1
)
select avg(validated_alerts::numeric) as avg_validations_per_day_priority
from d;

-- 5.4 Priority deleted summary by alert type (all manual deleted)
select
  alerttype,
  sum(is_manual_false) as deleted_alerts,
  count(*) as generated_alerts,
  sum(is_manual_false)::numeric / nullif(count(*),0) as deleted_rate
from tmp_vt_facts
where clientid = any(:priority_client_ids)
group by 1
order by deleted_rate desc;

-- 5.5 Priority deleted summary by alert type (reason 59 only)
select
  alerttype,
  sum(is_reason59) as deleted_alerts,
  count(*) as generated_alerts,
  sum(is_reason59)::numeric / nullif(count(*),0) as deleted_rate
from tmp_vt_facts
where clientid = any(:priority_client_ids)
group by 1
order by deleted_rate desc;

-- =====================================================
-- 6) Data reliability
-- =====================================================

-- 6.1 Daily reliability rates + camera proxy
with d as (
  select
    event_date_ist,
    count(*) as generated_alerts,
    sum(case when is_missing_video = 0 then 1 else 0 end) as alerts_with_video,
    sum(is_missing_video) as alerts_without_video,
    sum(is_missing_gps) as alerts_without_gps,
    sum(is_missing_speed) as alerts_without_speed,
    count(distinct uniqueid) as active_vehicles
  from tmp_vt_facts
  group by 1
)
select
  event_date_ist,
  alerts_with_video::numeric / nullif(generated_alerts,0) as vod_availability_rate,
  alerts_without_video::numeric / nullif(generated_alerts,0) as missing_video_rate,
  alerts_without_gps::numeric / nullif(generated_alerts,0) as alerts_without_gps_rate,
  alerts_without_speed::numeric / nullif(generated_alerts,0) as alerts_without_speed_rate,
  generated_alerts::numeric / nullif(active_vehicles,0) as camera_uptime_proxy
from d
order by 1;

-- 6.2 VOD request success rate
select
  date_trunc('day', timezone('Asia/Kolkata', to_timestamp(v.requesttime)))::date as req_date_ist,
  count(*) as vod_requests,
  count(*) filter (where coalesce(v.fileurl,'') <> '') as vod_successes,
  count(*) filter (where coalesce(v.fileurl,'') = '') as vod_failures,
  count(*) filter (where coalesce(v.fileurl,'') <> '')::numeric / nullif(count(*),0) as vod_request_success_rate
from public.vt_snapshot_requests v
where v.requesttime >= :start_epoch
  and v.requesttime < :end_epoch
group by 1
order by 1;
