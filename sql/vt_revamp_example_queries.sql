-- Example queries against analytics.fact_alerts_enriched

-- ============================================
-- 1) Last 7d executive summary
-- ============================================
with w as (
  select
    (timezone('Asia/Kolkata', now())::date - interval '6 day')::date as start_date_ist,
    timezone('Asia/Kolkata', now())::date as end_date_ist
)
select
  count(*) as generated_alerts,
  count(distinct clientid) as active_clients,
  count(distinct uniqueid) as active_vehicles,
  sum(review_universe_flag)::numeric / nullif(count(*),0) as validation_rate_full
from analytics.fact_alerts_enriched f
join w on true
where f.event_date_ist between w.start_date_ist and w.end_date_ist;

-- ============================================
-- 2) Priority clients only
-- ============================================
select
  f.clientid,
  f.client_name,
  count(*) as generated_alerts,
  sum(f.review_universe_flag) as reviewed_alerts,
  sum(f.review_universe_flag)::numeric / nullif(count(*),0) as validation_rate_full
from analytics.fact_alerts_enriched f
where f.is_priority = true
  and f.event_date_ist between :start_date_ist and :end_date_ist
group by f.clientid, f.client_name
order by generated_alerts desc;

-- ============================================
-- 3) Per alerttype ground-truth accuracy (Method B flavor)
--   Excludes manual deletes, includes invalidated as TN
-- ============================================
with base as (
  select *
  from analytics.fact_alerts_enriched
  where event_date_ist between :start_date_ist and :end_date_ist
    and is_manual_false = 0
)
select
  effective_alerttype,
  sum(is_status_true) filter (where is_validated_true = 1) as tp,
  sum(case when is_status_true = 1 and (is_validated_false = 1 or is_reason59 = 1) then 1 else 0 end) as fp,
  sum(case when is_status_true = 0 and is_reason59 = 1 then 1 else 0 end) as tn,
  sum(case when is_status_true = 0 and is_validated_true = 1 then 1 else 0 end) as fn,
  (
    (sum(case when is_status_true = 1 and is_validated_true = 1 then 1 else 0 end)
    + sum(case when is_status_true = 0 and is_reason59 = 1 then 1 else 0 end))::numeric
    /
    nullif(
      sum(case when is_status_true = 1 and is_validated_true = 1 then 1 else 0 end)
      + sum(case when is_status_true = 1 and (is_validated_false = 1 or is_reason59 = 1) then 1 else 0 end)
      + sum(case when is_status_true = 0 and is_reason59 = 1 then 1 else 0 end)
      + sum(case when is_status_true = 0 and is_validated_true = 1 then 1 else 0 end),
      0
    )
  ) as accuracy_method_b
from base
group by effective_alerttype
order by accuracy_method_b desc nulls last;

