-- VT Data Quality Checks

-- 1) alarmid uniqueness in dedup source
select
  count(*) as raw_rows,
  count(distinct alarmid) as distinct_alarmids,
  count(*) - count(distinct alarmid) as duplicate_rows
from public.vt_alert_table
where alarmid is not null
  and ts > 0;

-- 2) timestamp unit distribution (seconds vs milliseconds heuristic)
select
  count(*) filter (where ts >= 1000000000000) as rows_likely_ms,
  count(*) filter (where ts < 1000000000000) as rows_likely_sec
from public.vt_alert_table
where ts > 0;

-- 3) join completeness: vt -> validated
select
  count(distinct vt.alarmid) as vt_alarmids,
  count(distinct val.alarmid) as validated_alarmids,
  count(distinct vt.alarmid) filter (where val.alarmid is not null) as vt_with_validation
from public.vt_alert_table vt
left join public.validated_vt_alerts val on val.alarmid = vt.alarmid
where vt.alarmid is not null
  and vt.ts > 0;

-- 4) join completeness: vt -> false_safety
select
  count(distinct vt.alarmid) as vt_alarmids,
  count(distinct fs.alarmid) as false_alarmids,
  count(distinct vt.alarmid) filter (where fs.alarmid is not null) as vt_in_false_table
from public.vt_alert_table vt
left join public.false_safety_alerts_vt fs on fs.alarmid = vt.alarmid
where vt.alarmid is not null
  and vt.ts > 0;

-- 5) client mapping completeness (users/loginid -> clientid)
select
  count(distinct f.clientid) as clients_in_facts,
  count(distinct d.clientid) as clients_with_name,
  count(distinct f.clientid) - count(distinct d.clientid) as clients_missing_name
from analytics.fact_alerts_enriched f
left join analytics.dim_client d on d.clientid = f.clientid;

-- 6) category coverage check
select
  category,
  count(*) as row_count
from analytics.fact_alerts_enriched
group by category
order by row_count desc;

