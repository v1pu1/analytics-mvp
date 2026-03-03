-- VT Metabase Query Pack
-- Prerequisite (run once): /Users/wet_bed/Documents/New project/sql/vt_revamp_views.sql
-- Required Metabase variables in every query:
--   {{start_date}}  (type: Date)
--   {{end_date}}    (type: Date)
-- Optional variables used in some queries:
--   {{window_minutes}} (type: Number, default 10)
--   {{min_persistent_days}} (type: Number, default 3)
--   {{min_points}} (type: Number, default 7)
--
-- NOTE:
-- 1) Timezone is IST because fact table is pre-normalized to IST.
-- 2) Ground-truth accuracy logic matches dashboard:
--      accuracy_ground_truth = (validated_true + reason59) / (validated_true + reason59 + manual_false)
--    where reason59 is treated as TN and manual_false is reason != 59.


/* ============================================================
Q01) Executive KPI Snapshot (selected date range)
Visualization: Number cards (one row)
============================================================ */
with params as (
  select {{start_date}}::date as start_date, {{end_date}}::date as end_date
),
base as (
  select f.*
  from analytics.fact_alerts_enriched f
  join params p on f.event_date_ist between p.start_date and p.end_date
),
range_days as (
  select greatest((select end_date - start_date + 1 from params), 1)::numeric as days_in_range
)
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
  (
    (sum(is_manual_false) + sum(is_reason59))::numeric
    / nullif(count(*), 0)
  ) as operational_false_rate,
  (
    count(*)::numeric
    / nullif((count(distinct uniqueid)::numeric * (select days_in_range from range_days)), 0)
  ) as alerts_per_vehicle_day
from base;


/* ============================================================
Q02) Active Clients (Monthly Number)
Visualization: Line chart (x=month_start_ist, y=active_clients)
============================================================ */
with params as (
  select {{start_date}}::date as start_date, {{end_date}}::date as end_date
)
select
  date_trunc('month', event_date_ist)::date as month_start_ist,
  count(distinct clientid)::bigint as active_clients
from analytics.fact_alerts_enriched f
join params p on f.event_date_ist between p.start_date and p.end_date
group by 1
order by 1;


/* ============================================================
Q03) New Clients Onboarded (first-seen in selected range)
Visualization: Table
============================================================ */
with params as (
  select {{start_date}}::date as start_date, {{end_date}}::date as end_date
),
first_seen as (
  select
    clientid,
    min(event_ts_ist) as first_seen_ts_ist
  from analytics.fact_alerts_enriched
  group by clientid
),
in_window as (
  select f.clientid, f.first_seen_ts_ist
  from first_seen f
  join params p on f.first_seen_ts_ist::date between p.start_date and p.end_date
)
select
  w.clientid,
  coalesce(max(e.client_name), w.clientid::text) as client_name,
  w.first_seen_ts_ist,
  count(distinct e.vehicle_key) filter (where e.event_date_ist = w.first_seen_ts_ist::date) as vehicles_on_first_seen_day
from in_window w
left join analytics.fact_alerts_enriched e on e.clientid = w.clientid
group by w.clientid, w.first_seen_ts_ist
order by w.first_seen_ts_ist;


/* ============================================================
Q04) Client-Level Analytics Table
Visualization: Table
============================================================ */
with params as (
  select {{start_date}}::date as start_date, {{end_date}}::date as end_date
),
base as (
  select f.*
  from analytics.fact_alerts_enriched f
  join params p on f.event_date_ist between p.start_date and p.end_date
),
range_days as (
  select greatest((select end_date - start_date + 1 from params), 1)::numeric as days_in_range
)
select
  clientid,
  max(client_name) as client_name,
  max(is_priority::int)::int as is_priority,
  count(*)::bigint as generated_alerts,
  count(distinct uniqueid)::bigint as active_vehicles,
  (count(*)::numeric / (select days_in_range from range_days)) as alerts_per_day,
  (
    count(*)::numeric
    / nullif(count(distinct uniqueid)::numeric * (select days_in_range from range_days), 0)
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
  ) as accuracy_ground_truth,
  (
    (sum(is_manual_false) + sum(is_reason59))::numeric
    / nullif(count(*), 0)
  ) as operational_false_rate
from base
group by clientid
order by generated_alerts desc;


/* ============================================================
Q05) Weekly Movement (WoW-ready core metrics)
Visualization: Multi-line or Table
============================================================ */
with base as (
  select *
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
),
weekly as (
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
    ) as accuracy_ground_truth,
    (sum(is_status_true)::numeric / nullif(count(*), 0)) as accuracy_status
  from base
  group by 1
)
select
  w.*,
  (w.generated_alerts - lag(w.generated_alerts) over (order by w.week_start_ist)) as generated_alerts_wow_delta,
  (
    (w.generated_alerts - lag(w.generated_alerts) over (order by w.week_start_ist))::numeric
    / nullif(lag(w.generated_alerts) over (order by w.week_start_ist), 0)
  ) as generated_alerts_wow_pct,
  (w.validation_rate_full - lag(w.validation_rate_full) over (order by w.week_start_ist)) as validation_rate_wow_delta,
  (w.accuracy_ground_truth - lag(w.accuracy_ground_truth) over (order by w.week_start_ist)) as gt_accuracy_wow_delta
from weekly w
order by w.week_start_ist;


/* ============================================================
Q06) Monthly Movement (MoM-ready core metrics)
Visualization: Multi-line or Table
============================================================ */
with base as (
  select *
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
),
monthly as (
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
    ) as accuracy_ground_truth,
    (sum(is_status_true)::numeric / nullif(count(*), 0)) as accuracy_status
  from base
  group by 1
)
select
  m.*,
  (m.generated_alerts - lag(m.generated_alerts) over (order by m.month_start_ist)) as generated_alerts_mom_delta,
  (
    (m.generated_alerts - lag(m.generated_alerts) over (order by m.month_start_ist))::numeric
    / nullif(lag(m.generated_alerts) over (order by m.month_start_ist), 0)
  ) as generated_alerts_mom_pct,
  (m.validation_rate_full - lag(m.validation_rate_full) over (order by m.month_start_ist)) as validation_rate_mom_delta,
  (m.accuracy_ground_truth - lag(m.accuracy_ground_truth) over (order by m.month_start_ist)) as gt_accuracy_mom_delta
from monthly m
order by m.month_start_ist;


/* ============================================================
Q07) Modified Alerts Weekly + Transition Map (old -> new)
Visualization: Table + Sankey-style (if plugin) / stacked bar by old_alert_type
============================================================ */
select
  date_trunc('week', coalesce(modified_ts_ist, event_ts_ist))::date as week_start_ist,
  coalesce(nullif(old_alert_type, ''), '(unknown_old)') as old_alert_type,
  coalesce(nullif(new_alert_type, ''), '(unknown_new)') as new_alert_type,
  count(distinct alarmid)::bigint as modified_alerts
from analytics.fact_alerts_enriched
where is_reassigned = 1
  and event_date_ist between {{start_date}}::date and {{end_date}}::date
group by 1,2,3
order by week_start_ist desc, modified_alerts desc;


/* ============================================================
Q08) Validation Coverage Weekly (All vs Priority)
reviewed_alerts = validated + false_table(reason59 + manual)
Visualization: Line chart (scope as series)
============================================================ */
with base as (
  select *
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
),
agg as (
  select
    date_trunc('week', event_date_ist)::date as week_start_ist,
    'all_clients'::text as scope,
    count(*)::bigint as generated_alerts,
    sum(review_universe_flag)::bigint as reviewed_alerts,
    sum(is_validated)::bigint as validated_alerts
  from base
  group by 1

  union all

  select
    date_trunc('week', event_date_ist)::date as week_start_ist,
    'priority_clients'::text as scope,
    count(*)::bigint as generated_alerts,
    sum(review_universe_flag)::bigint as reviewed_alerts,
    sum(is_validated)::bigint as validated_alerts
  from base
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


/* ============================================================
Q09) Priority Clients: Deleted (manual false) by Alert Type
manual deleted = reason != 59 bucket
Visualization: Horizontal bar or table
============================================================ */
with base as (
  select
    f.*,
    coalesce(cat.alert_name, f.alert_name) as metric_alert_name,
    coalesce(cat.alerttype, f.alerttype) as metric_alerttype
  from analytics.fact_alerts_enriched f
  left join analytics.dim_alert_type cat on cat.alerttype = f.alerttype
  where f.event_date_ist between {{start_date}}::date and {{end_date}}::date
    and f.is_priority = true
)
select
  metric_alerttype as alerttype,
  max(metric_alert_name) as alert_name,
  sum(is_manual_false)::bigint as deleted_alerts_manual,
  sum(is_reason59)::bigint as deleted_alerts_reason59,
  count(*)::bigint as total_alerts,
  (sum(is_manual_false)::numeric / nullif(count(*), 0)) as manual_deleted_rate,
  (sum(is_reason59)::numeric / nullif(count(*), 0)) as reason59_rate,
  (
    sum(is_manual_false)::text
    || ' deleted out of '
    || count(*)::text
    || ' ('
    || to_char((sum(is_manual_false)::numeric / nullif(count(*), 0)) * 100, 'FM999990.00')
    || '%)'
  ) as summary_text
from base
group by metric_alerttype
order by deleted_alerts_manual desc;


/* ============================================================
Q10) Accuracy Trend Daily (All vs Priority)
Ground truth includes TN=reason59
Visualization: Line chart (two lines for each metric by scope)
============================================================ */
with base as (
  select *
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
),
agg as (
  select
    event_date_ist,
    'all_clients'::text as scope,
    count(*)::bigint as generated_alerts,
    sum(is_status_true)::bigint as status_true_alerts,
    sum(is_validated_true)::bigint as validated_true_alerts,
    sum(is_reason59)::bigint as reason59_alerts,
    sum(is_manual_false)::bigint as manual_false_alerts,
    sum(review_universe_flag)::bigint as reviewed_alerts
  from base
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
  from base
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


/* ============================================================
Q11) Per-Alert Accuracy Snapshot (All + Priority)
Columns requested:
generated_alerts, reviewed_alerts, status_true_alerts, validated_true_alerts,
reason59_alerts, manual_false_alerts, share_of_alerts, validation_rate_full,
accuracy_status, accuracy_ground_truth
Visualization: Horizontal bar (accuracy_ground_truth) + table
============================================================ */
with base as (
  select
    f.*,
    coalesce(cat.alert_name, f.alert_name) as metric_alert_name,
    coalesce(cat.alerttype, f.alerttype) as metric_alerttype
  from analytics.fact_alerts_enriched f
  left join analytics.dim_alert_type cat on cat.alerttype = f.alerttype
  where f.event_date_ist between {{start_date}}::date and {{end_date}}::date
),
scoped as (
  select
    'all_clients'::text as scope,
    metric_alerttype,
    max(metric_alert_name) as alert_name,
    count(*)::bigint as generated_alerts,
    sum(review_universe_flag)::bigint as reviewed_alerts,
    sum(is_status_true)::bigint as status_true_alerts,
    sum(is_validated_true)::bigint as validated_true_alerts,
    sum(is_reason59)::bigint as reason59_alerts,
    sum(is_manual_false)::bigint as manual_false_alerts
  from base
  group by metric_alerttype

  union all

  select
    'priority_clients'::text as scope,
    metric_alerttype,
    max(metric_alert_name) as alert_name,
    count(*)::bigint as generated_alerts,
    sum(review_universe_flag)::bigint as reviewed_alerts,
    sum(is_status_true)::bigint as status_true_alerts,
    sum(is_validated_true)::bigint as validated_true_alerts,
    sum(is_reason59)::bigint as reason59_alerts,
    sum(is_manual_false)::bigint as manual_false_alerts
  from base
  where is_priority = true
  group by metric_alerttype
)
select
  s.scope,
  s.metric_alerttype as alerttype,
  s.alert_name,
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


/* ============================================================
Q12) Accuracy Method Comparison (A/B/C summary)
Method A: reviewed universe; reason59 as TN; manual as FP bucket
Method B: reviewed universe minus manual deletes
Method C: status baseline (not true accuracy)
Visualization: Table
============================================================ */
with base as (
  select *
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
),
method_a as (
  select
    'A_strict_reviewed'::text as method,
    sum(case when is_status_true = 1 and is_validated_true = 1 then 1 else 0 end)::bigint as tp,
    sum(case when is_status_true = 1 and (is_manual_false = 1 or is_validated_false = 1) then 1 else 0 end)::bigint as fp,
    sum(case when is_status_true = 0 and is_reason59 = 1 then 1 else 0 end)::bigint as tn,
    sum(case when is_status_true = 0 and is_validated_true = 1 then 1 else 0 end)::bigint as fn,
    sum(review_universe_flag)::bigint as evaluated_alerts,
    count(*)::bigint as total_alerts
  from base
  where review_universe_flag = 1
),
method_b as (
  select
    'B_operational_exclude_manual'::text as method,
    sum(case when is_status_true = 1 and is_validated_true = 1 then 1 else 0 end)::bigint as tp,
    sum(case when is_status_true = 1 and (is_validated_false = 1 or is_reason59 = 1) then 1 else 0 end)::bigint as fp,
    sum(case when is_status_true = 0 and is_reason59 = 1 then 1 else 0 end)::bigint as tn,
    sum(case when is_status_true = 0 and is_validated_true = 1 then 1 else 0 end)::bigint as fn,
    count(*)::bigint as evaluated_alerts,
    count(*)::bigint as total_alerts
  from base
  where review_universe_flag = 1
    and is_manual_false = 0
),
method_c as (
  select
    'C_status_baseline'::text as method,
    null::bigint as tp,
    null::bigint as fp,
    null::bigint as tn,
    null::bigint as fn,
    count(*)::bigint as evaluated_alerts,
    count(*)::bigint as total_alerts,
    (sum(is_status_true)::numeric / nullif(count(*), 0)) as predicted_positive_rate,
    (sum(is_validated_true)::numeric / nullif(sum(review_universe_flag), 0)) as validated_positive_rate
  from base
)
select
  x.method,
  x.tp,
  x.fp,
  x.tn,
  x.fn,
  x.evaluated_alerts,
  x.total_alerts,
  (x.tp::numeric / nullif(x.tp + x.fp, 0)) as precision,
  (x.tp::numeric / nullif(x.tp + x.fn, 0)) as recall,
  (
    (2 * (x.tp::numeric / nullif(x.tp + x.fp, 0)) * (x.tp::numeric / nullif(x.tp + x.fn, 0)))
    / nullif((x.tp::numeric / nullif(x.tp + x.fp, 0)) + (x.tp::numeric / nullif(x.tp + x.fn, 0)), 0)
  ) as f1,
  ((x.tp + x.tn)::numeric / nullif(x.tp + x.fp + x.tn + x.fn, 0)) as accuracy,
  (x.evaluated_alerts::numeric / nullif(x.total_alerts, 0)) as coverage,
  null::numeric as predicted_positive_rate,
  null::numeric as validated_positive_rate
from (
  select * from method_a
  union all
  select * from method_b
) x

union all

select
  c.method,
  c.tp,
  c.fp,
  c.tn,
  c.fn,
  c.evaluated_alerts,
  c.total_alerts,
  null::numeric as precision,
  null::numeric as recall,
  null::numeric as f1,
  null::numeric as accuracy,
  (c.evaluated_alerts::numeric / nullif(c.total_alerts, 0)) as coverage,
  c.predicted_positive_rate,
  c.validated_positive_rate
from method_c c;


/* ============================================================
Q13) Hardware KPI Snapshot
Visualization: Number cards (single row)
============================================================ */
with base as (
  select *
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
),
hw as (
  select * from base where category = 'hardware alerts'
),
vehicle_days as (
  select count(*)::numeric as vehicle_days
  from (
    select distinct event_date_ist, uniqueid
    from base
  ) x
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
from base;


/* ============================================================
Q14) Top Hardware Alert Types (volume + affected vehicles)
Visualization: Horizontal bar
============================================================ */
with base as (
  select *
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
    and category = 'hardware alerts'
)
select
  alerttype,
  max(alert_name) as alert_name,
  count(*)::bigint as hardware_alerts,
  count(distinct uniqueid)::bigint as affected_vehicles,
  (count(*)::numeric / nullif(count(distinct uniqueid), 0)) as alerts_per_affected_vehicle
from base
group by alerttype
order by hardware_alerts desc;


/* ============================================================
Q15) Persistent Hardware Issues (Ops action list)
Definition: same vehicle + hardware alerttype on >= min_persistent_days distinct days
Visualization: Table
============================================================ */
with hw as (
  select *
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
    and category = 'hardware alerts'
)
select
  clientid,
  max(client_name) as client_name,
  uniqueid,
  alerttype,
  max(alert_name) as alert_name,
  count(*)::bigint as alert_count,
  count(distinct event_date_ist)::bigint as distinct_days,
  min(event_ts_ist) as first_seen_ist,
  max(event_ts_ist) as last_seen_ist,
  (count(distinct event_date_ist)::numeric * ln(count(*) + 1)) as persistence_score
from hw
group by clientid, uniqueid, alerttype
having count(distinct event_date_ist) >= {{min_persistent_days}}
order by persistence_score desc, alert_count desc;


/* ============================================================
Q16) Offline Episodes + Time to Recovery (proxy)
offline alerts: outage, dashcamOffline
recovery alert: deviceConnected
Visualization: Table
============================================================ */
with events as (
  select
    clientid,
    client_name,
    uniqueid,
    event_ts_ist,
    alerttype
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
    and alerttype in ('outage', 'dashcamOffline', 'deviceConnected')
),
offline as (
  select *
  from events
  where alerttype in ('outage', 'dashcamOffline')
),
recovery as (
  select *
  from events
  where alerttype = 'deviceConnected'
)
select
  o.clientid,
  o.client_name,
  o.uniqueid,
  o.alerttype as offline_alerttype,
  o.event_ts_ist as offline_start_ist,
  min(r.event_ts_ist) as reconnected_at_ist,
  extract(epoch from (min(r.event_ts_ist) - o.event_ts_ist)) / 60.0 as recovery_minutes
from offline o
left join recovery r
  on r.uniqueid = o.uniqueid
 and r.event_ts_ist > o.event_ts_ist
group by o.clientid, o.client_name, o.uniqueid, o.alerttype, o.event_ts_ist
order by o.event_ts_ist desc;


/* ============================================================
Q17) Alert Trend by Category (daily)
Visualization: Line chart (series=category)
============================================================ */
select
  event_date_ist,
  category,
  count(*)::bigint as generated_alerts
from analytics.fact_alerts_enriched
where event_date_ist between {{start_date}}::date and {{end_date}}::date
group by event_date_ist, category
order by event_date_ist, category;


/* ============================================================
Q18) Alert Spike Detection (Z-score by alerttype)
Visualization: Table / scatter
============================================================ */
with daily as (
  select
    event_date_ist,
    alerttype,
    max(alert_name) as alert_name,
    count(*)::numeric as generated_alerts
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
  group by event_date_ist, alerttype
),
stats as (
  select
    d.*,
    row_number() over (partition by d.alerttype order by d.event_date_ist) as rn,
    avg(d.generated_alerts) over (
      partition by d.alerttype
      order by d.event_date_ist
      rows between 6 preceding and current row
    ) as rolling_mean,
    stddev_samp(d.generated_alerts) over (
      partition by d.alerttype
      order by d.event_date_ist
      rows between 6 preceding and current row
    ) as rolling_std
  from daily d
)
select
  event_date_ist,
  alerttype,
  alert_name,
  generated_alerts,
  rolling_mean,
  rolling_std,
  ((generated_alerts - rolling_mean) / nullif(rolling_std, 0)) as z_score
from stats
where rn >= 5
  and ((generated_alerts - rolling_mean) / nullif(rolling_std, 0)) >= 2.5
order by z_score desc nulls last;


/* ============================================================
Q19) Correlation: Hardware vs Safety (client-day scope)
Visualization: Table (heatmap in BI tool if available)
============================================================ */
with daily as (
  select
    event_date_ist,
    clientid,
    alerttype,
    category,
    count(*)::numeric as alert_count
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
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


/* ============================================================
Q20) Correlation: Hardware vs Safety (global-day scope)
Visualization: Table
============================================================ */
with daily as (
  select
    event_date_ist,
    alerttype,
    category,
    count(*)::numeric as alert_count
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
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
  join daily d2
    on d1.event_date_ist = d2.event_date_ist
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


/* ============================================================
Q21) Time-Window Co-occurrence (same vehicle, +/- window_minutes)
Visualization: Table
============================================================ */
with base as (
  select
    alarmid,
    uniqueid,
    event_ts_ist,
    alerttype,
    alert_name,
    category
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
),
safety as (
  select * from base where category in ('dms', 'adas')
),
hardware as (
  select * from base where category = 'hardware alerts'
),
matched as (
  select
    s.alarmid,
    s.alerttype as safety_alerttype,
    s.alert_name as safety_alert_name,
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
  max(safety_alert_name) as safety_alert_name,
  count(*)::bigint as safety_alerts,
  sum(has_hardware_nearby::int)::bigint as matched_alerts,
  (sum(has_hardware_nearby::int)::numeric / nullif(count(*), 0)) as cooccurrence_rate
from matched
group by safety_alerttype
order by cooccurrence_rate desc nulls last;


/* ============================================================
Q22) False Alert Pressure by Alert Type
false_pressure = (manual_false + reason59) / generated
Visualization: Horizontal bar
============================================================ */
select
  alerttype,
  max(alert_name) as alert_name,
  count(*)::bigint as generated_alerts,
  sum(is_manual_false)::bigint as manual_false_alerts,
  sum(is_reason59)::bigint as reason59_alerts,
  (
    (sum(is_manual_false) + sum(is_reason59))::numeric
    / nullif(count(*), 0)
  ) as false_pressure_rate,
  (sum(is_manual_false)::numeric / nullif(count(*), 0)) as manual_false_rate,
  (sum(is_reason59)::numeric / nullif(count(*), 0)) as reason59_rate
from analytics.fact_alerts_enriched
where event_date_ist between {{start_date}}::date and {{end_date}}::date
group by alerttype
order by false_pressure_rate desc nulls last;


/* ============================================================
Q23) Data Reliability Trend (daily)
Visualization: Multi-line (% rates)
============================================================ */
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
  (sum((category = 'hardware alerts')::int)::numeric / nullif(count(*), 0)) as hardware_alert_share
from analytics.fact_alerts_enriched
where event_date_ist between {{start_date}}::date and {{end_date}}::date
group by event_date_ist
order by event_date_ist;


/* ============================================================
Q24) Alert-Type Reattribution Impact (original vs reattributed)
Visualization: Table
============================================================ */
with base as (
  select
    alerttype as original_alerttype,
    coalesce(nullif(new_alert_type, ''), alerttype) as reattributed_alerttype,
    count(*)::bigint as generated_alerts
  from analytics.fact_alerts_enriched
  where event_date_ist between {{start_date}}::date and {{end_date}}::date
  group by 1,2
)
select
  original_alerttype,
  reattributed_alerttype,
  generated_alerts
from base
where original_alerttype <> reattributed_alerttype
order by generated_alerts desc;


/* ============================================================
Q25) Priority Client Validation by Alert Type (presentation-ready)
Example format:
Camera Blocked: 604 deleted out of 1166 total alerts (51.80%)
Visualization: Table
============================================================ */
with base as (
  select
    f.alerttype,
    max(f.alert_name) as alert_name,
    count(*)::bigint as total_alerts,
    sum(f.is_manual_false)::bigint as deleted_alerts_manual,
    sum(f.review_universe_flag)::bigint as reviewed_alerts
  from analytics.fact_alerts_enriched f
  where f.event_date_ist between {{start_date}}::date and {{end_date}}::date
    and f.is_priority = true
  group by f.alerttype
)
select
  alerttype,
  alert_name,
  deleted_alerts_manual,
  total_alerts,
  reviewed_alerts,
  (deleted_alerts_manual::numeric / nullif(total_alerts, 0)) as deleted_rate,
  (
    alert_name || ': '
    || deleted_alerts_manual::text
    || ' deleted out of '
    || total_alerts::text
    || ' total alerts ('
    || to_char((deleted_alerts_manual::numeric / nullif(total_alerts,0))*100, 'FM999990.00')
    || '%)'
  ) as presentation_text
from base
order by deleted_rate desc nulls last;
