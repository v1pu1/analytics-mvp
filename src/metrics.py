from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import logging
import time
from typing import Iterable, List, Sequence, Tuple

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError

IST_OFFSET_SECONDS = 5 * 3600 + 30 * 60
LOGGER = logging.getLogger("vt_dashboard.metrics")


@dataclass
class DashboardData:
    facts: pd.DataFrame
    daily_alerttype: pd.DataFrame
    daily_alerttype_priority: pd.DataFrame
    daily_client: pd.DataFrame
    hourly_distribution: pd.DataFrame
    reliability_daily: pd.DataFrame
    overview: pd.DataFrame


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _ist_day_bounds_for_date_range(start_date_ist: date, end_date_ist: date) -> List[Tuple[int, int]]:
    """Return UTC epoch second windows aligned to IST day boundaries for an inclusive IST date range."""
    if start_date_ist > end_date_ist:
        return []

    cursor_ist = datetime(
        start_date_ist.year, start_date_ist.month, start_date_ist.day, tzinfo=timezone.utc
    )
    end_exclusive_ist = datetime(
        end_date_ist.year, end_date_ist.month, end_date_ist.day, tzinfo=timezone.utc
    ) + timedelta(days=1)

    bounds: List[Tuple[int, int]] = []
    while cursor_ist < end_exclusive_ist:
        day_end_ist = cursor_ist + timedelta(days=1)
        day_start_utc = cursor_ist - timedelta(seconds=IST_OFFSET_SECONDS)
        day_end_utc = day_end_ist - timedelta(seconds=IST_OFFSET_SECONDS)
        bounds.append((int(day_start_utc.timestamp()), int(day_end_utc.timestamp())))
        cursor_ist = day_end_ist
    return bounds


def _ist_day_bounds(days: int) -> List[Tuple[int, int]]:
    """Return UTC epoch second windows aligned to IST day boundaries."""
    now_utc = _now_utc()
    now_ist = now_utc + timedelta(seconds=IST_OFFSET_SECONDS)
    end_date_ist = date(now_ist.year, now_ist.month, now_ist.day)
    start_date_ist = end_date_ist - timedelta(days=max(days - 1, 0))
    return _ist_day_bounds_for_date_range(start_date_ist, end_date_ist)


def _params(
    start_epoch: int,
    end_epoch: int,
    alert_types: Sequence[str],
    priority_only: bool,
    priority_client_ids: Sequence[int],
) -> dict:
    return {
        "start_epoch": start_epoch,
        "end_epoch": end_epoch,
        "alert_types": list(alert_types),
        "priority_only": priority_only,
        "priority_client_ids": list(priority_client_ids),
    }


BASE_CTE = """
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
    timezone(
      'Asia/Kolkata',
      to_timestamp(case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end)
    ) as event_ts_ist,
    date_trunc(
      'day',
      timezone(
        'Asia/Kolkata',
        to_timestamp(case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end)
      )
    )::date as event_date_ist,
    extract(
      hour from timezone(
        'Asia/Kolkata',
        to_timestamp(case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end)
      )
    )::int as event_hour_ist
  from public.vt_alert_table a
  where a.ts > 0
    and a.alarmid is not null
    and (case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end) >= :start_epoch
    and (case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end) < :end_epoch
    and a.alerttype = any(:alert_types)
    and (
      :priority_only = false
      or a.clientid = any(:priority_client_ids)
    )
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
    bool_or(f.reason = '59') as is_reason_59
  from public.false_safety_alerts_vt f
  join base_alerts b on b.alarmid = f.alarmid
  group by f.alarmid
)
"""


DAILY_ALERTTYPE_SQL = (
    BASE_CTE
    + """
select
  b.event_date_ist,
  b.alerttype,
  count(*) as generated_alerts,
  count(*) filter (where v.alarmid is not null) as validated_alerts,
  count(*) filter (where v.is_true_alert = true) as validated_true_alerts,
  count(*) filter (where v.is_true_alert = false) as validated_false_alerts,
  count(*) filter (where b.status = 1) as status_true_alerts,
  count(*) filter (where b.status = 0) as status_false_alerts,
  count(*) filter (where r.alarmid is not null) as reassigned_alerts,
  count(*) filter (where mf.is_manual_false) as manual_false_alerts,
  count(*) filter (where mf.is_reason_59) as manual_invalid_reason59_alerts,
  count(*) filter (where b.speed is null) as alerts_without_speed,
  count(*) filter (where b.lat is null or b.lng is null) as alerts_without_gps,
  count(*) filter (where coalesce(array_length(b.file_urls, 1), 0) = 0) as alerts_without_video,
  count(distinct b.uniqueid) as active_vehicles
from base_alerts b
left join validation v on v.alarmid = b.alarmid
left join reassign r on r.alarmid = b.alarmid
left join manual_false mf on mf.alarmid = b.alarmid
group by 1,2
order by 1,2
"""
)


DAILY_CLIENT_SQL = (
    BASE_CTE
    + """
select
  b.event_date_ist,
  b.clientid,
  count(*) as generated_alerts,
  count(*) filter (where v.alarmid is not null) as validated_alerts,
  count(*) filter (where v.is_true_alert = true) as validated_true_alerts,
  count(*) filter (where v.is_true_alert = false) as validated_false_alerts,
  count(*) filter (where b.status = 1) as status_true_alerts,
  count(*) filter (where b.status = 0) as status_false_alerts,
  count(*) filter (where r.alarmid is not null) as reassigned_alerts,
  count(*) filter (where mf.is_manual_false) as manual_false_alerts,
  count(distinct b.uniqueid) as active_vehicles
from base_alerts b
left join validation v on v.alarmid = b.alarmid
left join reassign r on r.alarmid = b.alarmid
left join manual_false mf on mf.alarmid = b.alarmid
group by 1,2
order by 1,2
"""
)


HOURLY_SQL = (
    BASE_CTE
    + """
select
  b.event_date_ist,
  b.event_hour_ist,
  b.alerttype,
  count(*) as generated_alerts,
  count(*) filter (where v.is_true_alert = false) as validated_false_alerts
from base_alerts b
left join validation v on v.alarmid = b.alarmid
group by 1,2,3
order by 1,2,3
"""
)


RELIABILITY_SQL = (
    BASE_CTE
    + """
select
  b.event_date_ist,
  count(*) as generated_alerts,
  count(*) filter (where coalesce(array_length(b.file_urls, 1), 0) > 0) as alerts_with_video,
  count(*) filter (where b.lat is null or b.lng is null) as alerts_without_gps,
  count(*) filter (where b.speed is null) as alerts_without_speed,
  count(distinct b.uniqueid) as active_vehicles
from base_alerts b
group by 1
order by 1
"""
)


OVERVIEW_BASE_SQL = """
with base_alerts as (
  select distinct on (a.alarmid)
    a.alarmid,
    a.clientid,
    a.uniqueid,
    a.alerttype,
    timezone(
      'Asia/Kolkata',
      to_timestamp(case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end)
    ) as event_ts_ist,
    date_trunc(
      'day',
      timezone(
        'Asia/Kolkata',
        to_timestamp(case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end)
      )
    )::date as event_date_ist
  from public.vt_alert_table a
  where a.ts > 0
    and a.alarmid is not null
    and (case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end) >= :start_epoch
    and (case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end) < :end_epoch
    and a.alerttype = any(:alert_types)
    and (
      :priority_only = false
      or a.clientid = any(:priority_client_ids)
    )
  order by a.alarmid, a.ts desc
)
select
  b.clientid,
  b.uniqueid,
  max(b.event_ts_ist) as last_event_ts_ist,
  max(b.event_date_ist) as last_event_date_ist
from base_alerts b
group by 1,2
"""


BASE_FACT_SQL = """
with base_alerts as (
  select distinct on (a.alarmid)
    a.alarmid,
    a.clientid,
    a.uniqueid,
    a.alerttype,
    timezone(
      'Asia/Kolkata',
      to_timestamp(case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end)
    ) as event_ts_ist,
    date_trunc(
      'day',
      timezone(
        'Asia/Kolkata',
        to_timestamp(case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end)
      )
    )::date as event_date_ist,
    extract(
      hour from timezone(
        'Asia/Kolkata',
        to_timestamp(case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end)
      )
    )::int as event_hour_ist,
    case when a.status = 1 then 1 else 0 end as is_status_true,
    case when a.status = 0 then 1 else 0 end as is_status_false,
    case when a.speed is null then 1 else 0 end as is_missing_speed,
    case when a.lat is null or a.lng is null then 1 else 0 end as is_missing_gps,
    case when coalesce(array_length(a.file_urls, 1), 0) = 0 then 1 else 0 end as is_missing_video
  from public.vt_alert_table a
  where a.ts > 0
    and a.alarmid is not null
    and (case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end) >= :start_epoch
    and (case when a.ts >= 1000000000000 then (a.ts / 1000.0) else a.ts::double precision end) < :end_epoch
    and a.alerttype = any(:alert_types)
    and (
      :priority_only = false
      or a.clientid = any(:priority_client_ids)
    )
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
    bool_or(f.reason = '59') as is_reason_59
  from public.false_safety_alerts_vt f
  join base_alerts b on b.alarmid = f.alarmid
  group by f.alarmid
)
select
  b.alarmid,
  b.clientid,
  b.uniqueid,
  b.alerttype,
  b.event_ts_ist,
  b.event_date_ist,
  b.event_hour_ist,
  b.is_status_true,
  b.is_status_false,
  b.is_missing_speed,
  b.is_missing_gps,
  b.is_missing_video,
  case when v.alarmid is not null then 1 else 0 end as is_validated,
  case when v.is_true_alert then 1 else 0 end as is_validated_true,
  case when v.alarmid is not null and coalesce(v.is_true_alert, false) = false then 1 else 0 end as is_validated_false,
  case when r.alarmid is not null then 1 else 0 end as is_reassigned,
  case when mf.is_manual_false then 1 else 0 end as is_manual_false,
  case when mf.is_reason_59 then 1 else 0 end as is_reason59
from base_alerts b
left join validation v on v.alarmid = b.alarmid
left join reassign r on r.alarmid = b.alarmid
left join manual_false mf on mf.alarmid = b.alarmid
"""


def _is_recovery_conflict_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "conflict with recovery" in msg or "serializationfailure" in msg


def _is_disconnect_error(exc: Exception) -> bool:
    if isinstance(exc, DBAPIError) and getattr(exc, "connection_invalidated", False):
        return True
    msg = str(exc).lower()
    patterns = [
        "server closed the connection unexpectedly",
        "connection not open",
        "ssl connection has been closed unexpectedly",
        "could not receive data from server",
        "terminating connection due to administrator command",
        "broken pipe",
        "connection reset by peer",
    ]
    return any(p in msg for p in patterns)


def _run_query(engine: Engine, sql_query: str, params: dict, query_name: str) -> pd.DataFrame:
    LOGGER.info(
        "query_start name=%s start_epoch=%s end_epoch=%s",
        query_name,
        params.get("start_epoch"),
        params.get("end_epoch"),
    )
    with engine.connect() as conn:
        out = pd.read_sql_query(text(sql_query), conn, params=params)
    LOGGER.info(
        "query_done name=%s rows=%s start_epoch=%s end_epoch=%s",
        query_name,
        len(out),
        params.get("start_epoch"),
        params.get("end_epoch"),
    )
    return out


def _split_interval(start_epoch: int, end_epoch: int) -> List[Tuple[int, int]]:
    mid = start_epoch + (end_epoch - start_epoch) // 2
    if mid <= start_epoch or mid >= end_epoch:
        return [(start_epoch, end_epoch)]
    return [(start_epoch, mid), (mid, end_epoch)]


def _query_with_recovery_retry(
    engine: Engine,
    sql_query: str,
    params: dict,
    query_name: str,
    min_interval_seconds: int = 3600,
    max_retries_per_chunk: int = 4,
) -> pd.DataFrame:
    intervals: List[Tuple[int, int]] = [(params["start_epoch"], params["end_epoch"])]
    frames: List[pd.DataFrame] = []

    while intervals:
        start_epoch, end_epoch = intervals.pop(0)
        interval_params = dict(params)
        interval_params["start_epoch"] = start_epoch
        interval_params["end_epoch"] = end_epoch

        attempt = 0
        while True:
            try:
                chunk_df = _run_query(engine, sql_query, interval_params, query_name=query_name)
                if not chunk_df.empty:
                    frames.append(chunk_df)
                break
            except Exception as exc:
                is_recovery = _is_recovery_conflict_error(exc)
                is_disconnect = _is_disconnect_error(exc)
                if not is_recovery and not is_disconnect:
                    LOGGER.exception(
                        "query_fail name=%s start_epoch=%s end_epoch=%s",
                        query_name,
                        start_epoch,
                        end_epoch,
                    )
                    raise
                if is_recovery:
                    interval_size = end_epoch - start_epoch
                    if interval_size > min_interval_seconds:
                        LOGGER.warning(
                            "query_split name=%s reason=recovery_conflict start_epoch=%s end_epoch=%s",
                            query_name,
                            start_epoch,
                            end_epoch,
                        )
                        intervals = _split_interval(start_epoch, end_epoch) + intervals
                        break
                if attempt >= max_retries_per_chunk:
                    LOGGER.exception(
                        "query_retry_exhausted name=%s attempts=%s start_epoch=%s end_epoch=%s",
                        query_name,
                        max_retries_per_chunk,
                        start_epoch,
                        end_epoch,
                    )
                    raise
                if is_disconnect:
                    LOGGER.warning(
                        "query_retry name=%s reason=disconnect attempt=%s start_epoch=%s end_epoch=%s",
                        query_name,
                        attempt + 1,
                        start_epoch,
                        end_epoch,
                    )
                    engine.dispose()
                else:
                    LOGGER.warning(
                        "query_retry name=%s reason=recovery_conflict attempt=%s start_epoch=%s end_epoch=%s",
                        query_name,
                        attempt + 1,
                        start_epoch,
                        end_epoch,
                    )
                time.sleep(0.5 * (2 ** attempt))
                attempt += 1

    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def _fetch_chunks(
    engine: Engine,
    sql_query: str,
    day_bounds: Iterable[Tuple[int, int]],
    alert_types: Sequence[str],
    priority_only: bool,
    priority_client_ids: Sequence[int],
    group_columns: Sequence[str] | None = None,
    query_name: str = "unnamed_query",
) -> pd.DataFrame:
    frames: List[pd.DataFrame] = []
    for start_epoch, end_epoch in day_bounds:
        LOGGER.info(
            "chunk_start name=%s start_epoch=%s end_epoch=%s",
            query_name,
            start_epoch,
            end_epoch,
        )
        params = _params(
            start_epoch,
            end_epoch,
            alert_types,
            priority_only,
            priority_client_ids,
        )
        chunk_df = _query_with_recovery_retry(
            engine,
            sql_query,
            params,
            query_name=query_name,
        )
        if not chunk_df.empty:
            frames.append(chunk_df)
        LOGGER.info(
            "chunk_done name=%s rows=%s start_epoch=%s end_epoch=%s",
            query_name,
            len(chunk_df),
            start_epoch,
            end_epoch,
        )

    if not frames:
        return pd.DataFrame()

    out = pd.concat(frames, ignore_index=True)
    if not group_columns:
        return out

    numeric_cols = [
        c for c in out.columns if c not in group_columns and pd.api.types.is_numeric_dtype(out[c])
    ]
    if not numeric_cols:
        return out.drop_duplicates(subset=list(group_columns)).reset_index(drop=True)

    return (
        out.groupby(list(group_columns), as_index=False)[numeric_cols]
        .sum()
        .sort_values(list(group_columns))
        .reset_index(drop=True)
    )


def _fetch_alert_facts(
    engine: Engine,
    day_bounds: Iterable[Tuple[int, int]],
    alert_types: Sequence[str],
    priority_only: bool,
    priority_client_ids: Sequence[int],
) -> pd.DataFrame:
    return _fetch_chunks(
        engine=engine,
        sql_query=BASE_FACT_SQL,
        day_bounds=day_bounds,
        alert_types=alert_types,
        priority_only=priority_only,
        priority_client_ids=priority_client_ids,
        group_columns=None,
        query_name="core_facts",
    )


def _aggregate_daily_alerttype(facts: pd.DataFrame) -> pd.DataFrame:
    if facts.empty:
        return pd.DataFrame()
    return (
        facts.groupby(["event_date_ist", "alerttype"], as_index=False)
        .agg(
            generated_alerts=("alarmid", "count"),
            validated_alerts=("is_validated", "sum"),
            validated_true_alerts=("is_validated_true", "sum"),
            validated_false_alerts=("is_validated_false", "sum"),
            status_true_alerts=("is_status_true", "sum"),
            status_false_alerts=("is_status_false", "sum"),
            reassigned_alerts=("is_reassigned", "sum"),
            manual_false_alerts=("is_manual_false", "sum"),
            manual_invalid_reason59_alerts=("is_reason59", "sum"),
            alerts_without_speed=("is_missing_speed", "sum"),
            alerts_without_gps=("is_missing_gps", "sum"),
            alerts_without_video=("is_missing_video", "sum"),
            active_vehicles=("uniqueid", "nunique"),
        )
        .sort_values(["event_date_ist", "alerttype"])
        .reset_index(drop=True)
    )


def _aggregate_daily_client(facts: pd.DataFrame) -> pd.DataFrame:
    if facts.empty:
        return pd.DataFrame()
    return (
        facts.groupby(["event_date_ist", "clientid"], as_index=False)
        .agg(
            generated_alerts=("alarmid", "count"),
            validated_alerts=("is_validated", "sum"),
            validated_true_alerts=("is_validated_true", "sum"),
            validated_false_alerts=("is_validated_false", "sum"),
            status_true_alerts=("is_status_true", "sum"),
            status_false_alerts=("is_status_false", "sum"),
            reassigned_alerts=("is_reassigned", "sum"),
            manual_false_alerts=("is_manual_false", "sum"),
            manual_invalid_reason59_alerts=("is_reason59", "sum"),
            active_vehicles=("uniqueid", "nunique"),
        )
        .sort_values(["event_date_ist", "clientid"])
        .reset_index(drop=True)
    )


def _aggregate_hourly_distribution(facts: pd.DataFrame) -> pd.DataFrame:
    if facts.empty:
        return pd.DataFrame()
    return (
        facts.groupby(["event_date_ist", "event_hour_ist", "alerttype"], as_index=False)
        .agg(
            generated_alerts=("alarmid", "count"),
            validated_false_alerts=("is_validated_false", "sum"),
        )
        .sort_values(["event_date_ist", "event_hour_ist", "alerttype"])
        .reset_index(drop=True)
    )


def _aggregate_reliability_daily(facts: pd.DataFrame) -> pd.DataFrame:
    if facts.empty:
        return pd.DataFrame()
    out = (
        facts.groupby(["event_date_ist"], as_index=False)
        .agg(
            generated_alerts=("alarmid", "count"),
            alerts_without_video=("is_missing_video", "sum"),
            alerts_without_gps=("is_missing_gps", "sum"),
            alerts_without_speed=("is_missing_speed", "sum"),
            active_vehicles=("uniqueid", "nunique"),
        )
        .sort_values(["event_date_ist"])
        .reset_index(drop=True)
    )
    out["alerts_with_video"] = out["generated_alerts"] - out["alerts_without_video"]
    return out


def _aggregate_overview(facts: pd.DataFrame) -> pd.DataFrame:
    if facts.empty:
        return pd.DataFrame(
            [
                {
                    "active_vehicles_today": 0,
                    "vehicles_reporting_24h": 0,
                    "vehicles_generating_alerts": 0,
                    "clients_onboarded": 0,
                    "alerts_generated_today": 0,
                    "alerts_per_vehicle_day_avg": 0.0,
                    "alerts_per_vehicle": 0.0,
                    "validated_alerts_window": 0,
                    "generated_alerts_window": 0,
                }
            ]
        )

    tmp = facts.copy()
    tmp["event_ts_ist"] = pd.to_datetime(tmp["event_ts_ist"], errors="coerce")
    tmp["event_date_ist"] = pd.to_datetime(tmp["event_date_ist"], errors="coerce").dt.date

    now_ist = (_now_utc() + timedelta(seconds=IST_OFFSET_SECONDS)).replace(tzinfo=None)
    today_ist = now_ist.date()
    last_24h_cutoff = now_ist - timedelta(hours=24)

    by_vehicle = (
        tmp.sort_values("event_ts_ist")
        .groupby("uniqueid", as_index=False)
        .tail(1)
    )

    generated_alerts_window = int(tmp["alarmid"].count())
    validated_alerts_window = int(pd.to_numeric(tmp["is_validated"], errors="coerce").sum())
    alerts_generated_today = int((tmp["event_date_ist"] == today_ist).sum())

    vehicles_generating_alerts = int(by_vehicle["uniqueid"].nunique())
    active_vehicles_today = int(
        by_vehicle.loc[by_vehicle["event_date_ist"] == today_ist, "uniqueid"].nunique()
    )
    vehicles_reporting_24h = int(
        by_vehicle.loc[by_vehicle["event_ts_ist"] >= last_24h_cutoff, "uniqueid"].nunique()
    )
    clients_onboarded = int(by_vehicle["clientid"].nunique())
    daily_stats = (
        tmp.groupby("event_date_ist", as_index=False)
        .agg(
            generated_alerts=("alarmid", "count"),
            active_vehicles=("uniqueid", "nunique"),
        )
        .sort_values("event_date_ist")
    )
    daily_ratio = (
        pd.to_numeric(daily_stats["generated_alerts"], errors="coerce")
        / pd.to_numeric(daily_stats["active_vehicles"], errors="coerce").mask(
            pd.to_numeric(daily_stats["active_vehicles"], errors="coerce") == 0
        )
    )
    alerts_per_vehicle_day_avg = round(float(daily_ratio.mean()), 2) if not daily_ratio.empty else 0.0

    return pd.DataFrame(
        [
            {
                "active_vehicles_today": active_vehicles_today,
                "vehicles_reporting_24h": vehicles_reporting_24h,
                "vehicles_generating_alerts": vehicles_generating_alerts,
                "clients_onboarded": clients_onboarded,
                "alerts_generated_today": alerts_generated_today,
                "alerts_per_vehicle_day_avg": alerts_per_vehicle_day_avg,
                "alerts_per_vehicle": alerts_per_vehicle_day_avg,
                "validated_alerts_window": validated_alerts_window,
                "generated_alerts_window": generated_alerts_window,
            }
        ]
    )


def _finalize_rates(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df

    out = df.copy()
    for col in [
        "manual_false_alerts",
        "manual_invalid_reason59_alerts",
        "validated_true_alerts",
        "generated_alerts",
    ]:
        if col not in out.columns:
            out[col] = 0

    def ratio(num: str, den: str, target: str) -> None:
        denominator = pd.to_numeric(out[den], errors="coerce").mask(
            pd.to_numeric(out[den], errors="coerce") == 0
        )
        numerator = pd.to_numeric(out[num], errors="coerce")
        out[target] = numerator / denominator

    ratio("validated_true_alerts", "validated_alerts", "accuracy_validated")
    ratio("validated_alerts", "generated_alerts", "validation_rate")
    ratio("reassigned_alerts", "generated_alerts", "reassign_rate_on_generated")
    ratio("reassigned_alerts", "validated_alerts", "reassign_rate_on_validated")
    ratio("validated_false_alerts", "validated_alerts", "false_rate_on_validated")
    ratio("validated_false_alerts", "generated_alerts", "false_rate_on_generated")
    ratio("manual_false_alerts", "generated_alerts", "manual_false_rate_on_generated")
    ratio("manual_invalid_reason59_alerts", "generated_alerts", "reason59_rate_on_generated")
    out["model_evaluable_alerts"] = (
        pd.to_numeric(out["validated_true_alerts"], errors="coerce")
        + pd.to_numeric(out["manual_false_alerts"], errors="coerce")
        + pd.to_numeric(out["manual_invalid_reason59_alerts"], errors="coerce")
    )
    out["accuracy_model_ground_truth"] = (
        pd.to_numeric(out["validated_true_alerts"], errors="coerce")
        + pd.to_numeric(out["manual_invalid_reason59_alerts"], errors="coerce")
    ) / pd.to_numeric(out["model_evaluable_alerts"], errors="coerce").mask(
        pd.to_numeric(out["model_evaluable_alerts"], errors="coerce") == 0
    )
    out["accuracy_model_ground_truth_excluding_tn"] = pd.to_numeric(
        out["validated_true_alerts"], errors="coerce"
    ) / (
        pd.to_numeric(out["validated_true_alerts"], errors="coerce")
        + pd.to_numeric(out["manual_false_alerts"], errors="coerce")
    ).mask(
        (
            pd.to_numeric(out["validated_true_alerts"], errors="coerce")
            + pd.to_numeric(out["manual_false_alerts"], errors="coerce")
        )
        == 0
    )
    out["model_evaluable_coverage"] = pd.to_numeric(
        out["model_evaluable_alerts"], errors="coerce"
    ) / pd.to_numeric(out["generated_alerts"], errors="coerce").mask(
        pd.to_numeric(out["generated_alerts"], errors="coerce") == 0
    )
    out["operational_false_rate_on_generated"] = (
        pd.to_numeric(out["manual_false_alerts"], errors="coerce")
        + pd.to_numeric(out["manual_invalid_reason59_alerts"], errors="coerce")
    ) / pd.to_numeric(out["generated_alerts"], errors="coerce").mask(
        pd.to_numeric(out["generated_alerts"], errors="coerce") == 0
    )
    ratio("status_true_alerts", "generated_alerts", "status_true_rate")
    ratio("alerts_without_speed", "generated_alerts", "missing_speed_rate")
    ratio("alerts_without_gps", "generated_alerts", "missing_gps_rate")
    ratio("alerts_without_video", "generated_alerts", "missing_video_rate")

    out["camera_uptime_proxy"] = pd.to_numeric(
        out["generated_alerts"], errors="coerce"
    ) / pd.to_numeric(out["active_vehicles"], errors="coerce").mask(
        pd.to_numeric(out["active_vehicles"], errors="coerce") == 0
    )

    return out


def _finalize_client_rates(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    if "manual_invalid_reason59_alerts" not in out.columns:
        out["manual_invalid_reason59_alerts"] = 0
    validated = pd.to_numeric(out["validated_alerts"], errors="coerce")
    generated = pd.to_numeric(out["generated_alerts"], errors="coerce")
    active_vehicles = pd.to_numeric(out["active_vehicles"], errors="coerce")
    out["accuracy_validated"] = pd.to_numeric(
        out["validated_true_alerts"], errors="coerce"
    ) / validated.mask(validated == 0)
    out["validation_rate"] = validated / generated.mask(generated == 0)
    out["false_rate_on_generated"] = pd.to_numeric(
        out["validated_false_alerts"], errors="coerce"
    ) / generated.mask(generated == 0)
    out["reassign_rate_on_generated"] = pd.to_numeric(
        out["reassigned_alerts"], errors="coerce"
    ) / generated.mask(generated == 0)
    out["false_rate_manual_generated"] = pd.to_numeric(
        out["manual_false_alerts"], errors="coerce"
    ) / generated.mask(generated == 0)
    out["model_evaluable_alerts"] = (
        pd.to_numeric(out["validated_true_alerts"], errors="coerce")
        + pd.to_numeric(out["manual_false_alerts"], errors="coerce")
        + pd.to_numeric(out["manual_invalid_reason59_alerts"], errors="coerce")
    )
    out["accuracy_model_ground_truth"] = (
        pd.to_numeric(out["validated_true_alerts"], errors="coerce")
        + pd.to_numeric(out["manual_invalid_reason59_alerts"], errors="coerce")
    ) / pd.to_numeric(out["model_evaluable_alerts"], errors="coerce").mask(
        pd.to_numeric(out["model_evaluable_alerts"], errors="coerce") == 0
    )
    out["model_evaluable_coverage"] = pd.to_numeric(
        out["model_evaluable_alerts"], errors="coerce"
    ) / generated.mask(generated == 0)
    out["false_alerts_per_vehicle_day"] = pd.to_numeric(
        out["validated_false_alerts"], errors="coerce"
    ) / active_vehicles.mask(active_vehicles == 0)
    out["status_true_rate"] = pd.to_numeric(
        out["status_true_alerts"], errors="coerce"
    ) / generated.mask(generated == 0)
    return out


def _finalize_reliability(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    generated = pd.to_numeric(out["generated_alerts"], errors="coerce")
    out["vod_availability_rate"] = pd.to_numeric(
        out["alerts_with_video"], errors="coerce"
    ) / generated.mask(generated == 0)
    out["missing_video_rate"] = 1 - out["vod_availability_rate"]
    out["alerts_without_gps_rate"] = pd.to_numeric(
        out["alerts_without_gps"], errors="coerce"
    ) / generated.mask(generated == 0)
    out["alerts_without_speed_rate"] = pd.to_numeric(
        out["alerts_without_speed"], errors="coerce"
    ) / generated.mask(generated == 0)
    active = pd.to_numeric(out["active_vehicles"], errors="coerce")
    out["camera_uptime_proxy"] = generated / active.mask(active == 0)
    return out


def fetch_dashboard_data(
    engine: Engine,
    days: int,
    alert_types: Sequence[str],
    priority_only: bool,
    priority_client_ids: Sequence[int],
    start_date_ist: date | None = None,
    end_date_ist: date | None = None,
) -> DashboardData:
    t0 = time.perf_counter()
    if start_date_ist is not None and end_date_ist is not None:
        day_bounds = _ist_day_bounds_for_date_range(start_date_ist, end_date_ist)
        effective_days = max((end_date_ist - start_date_ist).days + 1, 1)
    else:
        day_bounds = _ist_day_bounds(days)
        effective_days = days
    LOGGER.info(
        "dashboard_data_start days=%s alert_types=%s priority_only=%s start_date_ist=%s end_date_ist=%s",
        effective_days,
        len(alert_types),
        priority_only,
        start_date_ist,
        end_date_ist,
    )
    facts = _fetch_alert_facts(
        engine,
        day_bounds,
        alert_types,
        priority_only,
        priority_client_ids,
    )

    daily_alerttype = _aggregate_daily_alerttype(facts)
    priority_facts = facts[facts["clientid"].isin(priority_client_ids)].copy()
    daily_alerttype_priority = _aggregate_daily_alerttype(priority_facts)
    daily_client = _aggregate_daily_client(facts)
    hourly = _aggregate_hourly_distribution(facts)
    reliability = _aggregate_reliability_daily(facts)
    overview = _aggregate_overview(facts)

    daily_alerttype = _finalize_rates(daily_alerttype)
    daily_alerttype_priority = _finalize_rates(daily_alerttype_priority)
    daily_client = _finalize_client_rates(daily_client)
    reliability = _finalize_reliability(reliability)

    out = DashboardData(
        facts=facts,
        daily_alerttype=daily_alerttype,
        daily_alerttype_priority=daily_alerttype_priority,
        daily_client=daily_client,
        hourly_distribution=hourly,
        reliability_daily=reliability,
        overview=overview,
    )
    LOGGER.info(
        "dashboard_data_done days=%s rows_daily=%s rows_priority_daily=%s rows_client=%s rows_reliability=%s duration_sec=%.2f",
        effective_days,
        len(out.daily_alerttype),
        len(out.daily_alerttype_priority),
        len(out.daily_client),
        len(out.reliability_daily),
        time.perf_counter() - t0,
    )
    return out


def fetch_accuracy_daily(
    engine: Engine,
    days: int,
    alert_types: Sequence[str],
    priority_only: bool,
    priority_client_ids: Sequence[int],
    start_date_ist: date | None = None,
    end_date_ist: date | None = None,
) -> pd.DataFrame:
    t0 = time.perf_counter()
    if start_date_ist is not None and end_date_ist is not None:
        day_bounds = _ist_day_bounds_for_date_range(start_date_ist, end_date_ist)
        effective_days = max((end_date_ist - start_date_ist).days + 1, 1)
    else:
        day_bounds = _ist_day_bounds(days)
        effective_days = days
    LOGGER.info(
        "accuracy_daily_start days=%s alert_types=%s start_date_ist=%s end_date_ist=%s",
        effective_days,
        len(alert_types),
        start_date_ist,
        end_date_ist,
    )
    daily_alerttype = _fetch_chunks(
        engine,
        DAILY_ALERTTYPE_SQL,
        day_bounds,
        alert_types,
        priority_only,
        priority_client_ids,
        group_columns=["event_date_ist", "alerttype"],
        query_name="accuracy_daily",
    )
    out = _finalize_rates(daily_alerttype)
    LOGGER.info(
        "accuracy_daily_done days=%s rows=%s duration_sec=%.2f",
        effective_days,
        len(out),
        time.perf_counter() - t0,
    )
    return out


def fetch_modified_alerts_weekly(
    engine: Engine,
    days: int,
    alert_types: Sequence[str],
    priority_client_ids: Sequence[int],
    start_date_ist: date | None = None,
    end_date_ist: date | None = None,
) -> pd.DataFrame:
    t0 = time.perf_counter()
    if start_date_ist is not None and end_date_ist is not None:
        day_bounds = _ist_day_bounds_for_date_range(start_date_ist, end_date_ist)
        effective_days = max((end_date_ist - start_date_ist).days + 1, 1)
    else:
        day_bounds = _ist_day_bounds(days)
        effective_days = days
    LOGGER.info(
        "modified_weekly_start days=%s alert_types=%s start_date_ist=%s end_date_ist=%s",
        effective_days,
        len(alert_types),
        start_date_ist,
        end_date_ist,
    )
    sql_query = """
    select
      date_trunc(
        'week',
        timezone(
          'Asia/Kolkata',
          coalesce(m.modified_at, m.created_at, m.alarm_time) at time zone 'UTC'
        )
      )::date as week_start_ist,
      count(*) as modified_alerts,
      count(*) filter (where m.client_login_id = any(:priority_client_ids)) as modified_alerts_priority
    from public.modified_vt_alerts_table m
    where coalesce(m.modified_at, m.created_at, m.alarm_time) >= (to_timestamp(:start_epoch) at time zone 'UTC')
      and coalesce(m.modified_at, m.created_at, m.alarm_time) < (to_timestamp(:end_epoch) at time zone 'UTC')
      and coalesce(m.new_alarm_type, m.old_alarm_type) = any(:alert_types)
    group by 1
    order by 1
    """
    out = _fetch_chunks(
        engine=engine,
        sql_query=sql_query,
        day_bounds=day_bounds,
        alert_types=alert_types,
        priority_only=False,
        priority_client_ids=priority_client_ids,
        group_columns=["week_start_ist"],
        query_name="modified_weekly",
    )
    LOGGER.info(
        "modified_weekly_done days=%s rows=%s duration_sec=%.2f",
        effective_days,
        len(out),
        time.perf_counter() - t0,
    )
    return out


def fetch_modified_alert_transitions(
    engine: Engine,
    days: int,
    alert_types: Sequence[str],
    priority_client_ids: Sequence[int],
    start_date_ist: date | None = None,
    end_date_ist: date | None = None,
) -> pd.DataFrame:
    t0 = time.perf_counter()
    if start_date_ist is not None and end_date_ist is not None:
        day_bounds = _ist_day_bounds_for_date_range(start_date_ist, end_date_ist)
        effective_days = max((end_date_ist - start_date_ist).days + 1, 1)
    else:
        day_bounds = _ist_day_bounds(days)
        effective_days = days
    LOGGER.info(
        "modified_transitions_start days=%s alert_types=%s start_date_ist=%s end_date_ist=%s",
        effective_days,
        len(alert_types),
        start_date_ist,
        end_date_ist,
    )
    sql_query = """
    select
      date_trunc(
        'week',
        timezone(
          'Asia/Kolkata',
          coalesce(m.modified_at, m.created_at, m.alarm_time) at time zone 'UTC'
        )
      )::date as week_start_ist,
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
    group by 1,2,3
    order by 1, transition_count desc
    """
    out = _fetch_chunks(
        engine=engine,
        sql_query=sql_query,
        day_bounds=day_bounds,
        alert_types=alert_types,
        priority_only=False,
        priority_client_ids=priority_client_ids,
        group_columns=["week_start_ist", "old_alert_type", "new_alert_type"],
        query_name="modified_transitions",
    )
    out = out.sort_values(["week_start_ist", "transition_count"], ascending=[True, False])
    LOGGER.info(
        "modified_transitions_done days=%s rows=%s duration_sec=%.2f",
        effective_days,
        len(out),
        time.perf_counter() - t0,
    )
    return out


def fetch_modified_alert_mapping(
    engine: Engine,
    days: int,
    alert_types: Sequence[str],
    start_date_ist: date | None = None,
    end_date_ist: date | None = None,
) -> pd.DataFrame:
    """
    Latest alarm-level reattribution map used for optional 're-attribute' analytics mode.
    """
    t0 = time.perf_counter()
    if start_date_ist is not None and end_date_ist is not None:
        day_bounds = _ist_day_bounds_for_date_range(start_date_ist, end_date_ist)
        effective_days = max((end_date_ist - start_date_ist).days + 1, 1)
    else:
        day_bounds = _ist_day_bounds(days)
        effective_days = days
    LOGGER.info(
        "modified_mapping_start days=%s alert_types=%s start_date_ist=%s end_date_ist=%s",
        effective_days,
        len(alert_types),
        start_date_ist,
        end_date_ist,
    )
    sql_query = """
    select
      m.alarm_id::text as alarmid,
      coalesce(m.old_alarm_type, '')::text as old_alert_type,
      coalesce(m.new_alarm_type, '')::text as new_alert_type,
      timezone(
        'Asia/Kolkata',
        coalesce(m.modified_at, m.created_at, m.alarm_time) at time zone 'UTC'
      ) as modified_ts_ist
    from public.modified_vt_alerts_table m
    where coalesce(m.modified_at, m.created_at, m.alarm_time) >= (to_timestamp(:start_epoch) at time zone 'UTC')
      and coalesce(m.modified_at, m.created_at, m.alarm_time) < (to_timestamp(:end_epoch) at time zone 'UTC')
      and (
        coalesce(m.old_alarm_type, '') = any(:alert_types)
        or coalesce(m.new_alarm_type, '') = any(:alert_types)
      )
      and m.alarm_id is not null
    """
    out = _fetch_chunks(
        engine=engine,
        sql_query=sql_query,
        day_bounds=day_bounds,
        alert_types=alert_types,
        priority_only=False,
        priority_client_ids=[],
        group_columns=None,
        query_name="modified_mapping",
    )
    if out.empty:
        LOGGER.info(
            "modified_mapping_done days=%s rows=0 duration_sec=%.2f",
            effective_days,
            time.perf_counter() - t0,
        )
        return out
    out["modified_ts_ist"] = pd.to_datetime(out["modified_ts_ist"], errors="coerce")
    out = (
        out.sort_values(["alarmid", "modified_ts_ist"], ascending=[True, False])
        .drop_duplicates(subset=["alarmid"], keep="first")
        .reset_index(drop=True)
    )
    LOGGER.info(
        "modified_mapping_done days=%s rows=%s duration_sec=%.2f",
        effective_days,
        len(out),
        time.perf_counter() - t0,
    )
    return out


def _current_quarter_ist_bounds() -> Tuple[int, int]:
    now_utc = _now_utc()
    now_ist = now_utc + timedelta(seconds=IST_OFFSET_SECONDS)
    quarter_month = ((now_ist.month - 1) // 3) * 3 + 1
    quarter_start_ist = datetime(now_ist.year, quarter_month, 1, tzinfo=timezone.utc)
    quarter_start_utc = quarter_start_ist - timedelta(seconds=IST_OFFSET_SECONDS)
    return int(quarter_start_utc.timestamp()), int(now_utc.timestamp())


def _epoch_day_windows(start_epoch: int, end_epoch: int) -> List[Tuple[int, int]]:
    windows: List[Tuple[int, int]] = []
    cursor = start_epoch
    while cursor < end_epoch:
        nxt = min(cursor + 86400, end_epoch)
        windows.append((cursor, nxt))
        cursor = nxt
    return windows


def fetch_clients_onboarded_this_quarter(engine: Engine) -> pd.DataFrame:
    t0 = time.perf_counter()
    LOGGER.info("clients_onboarded_quarter_start")
    start_epoch, end_epoch = _current_quarter_ist_bounds()
    sql_query = """
    select
      a.clientid,
      min(a.ts) as first_ts_in_chunk
    from public.vt_alert_table a
    where a.ts > 0
      and a.alarmid is not null
      and a.ts >= :start_epoch
      and a.ts < :end_epoch
    group by a.clientid
    """
    windows = _epoch_day_windows(start_epoch, end_epoch)
    frames: List[pd.DataFrame] = []
    for w_start, w_end in windows:
        LOGGER.info(
            "chunk_start name=clients_onboarded_quarter start_epoch=%s end_epoch=%s",
            w_start,
            w_end,
        )
        params = {
            "start_epoch": w_start,
            "end_epoch": w_end,
            "alert_types": [],
            "priority_only": False,
            "priority_client_ids": [],
        }
        chunk_df = _query_with_recovery_retry(
            engine,
            sql_query,
            params,
            query_name="clients_onboarded_quarter",
        )
        if not chunk_df.empty:
            frames.append(chunk_df)
        LOGGER.info(
            "chunk_done name=clients_onboarded_quarter rows=%s start_epoch=%s end_epoch=%s",
            len(chunk_df),
            w_start,
            w_end,
        )

    if not frames:
        LOGGER.info("clients_onboarded_quarter_done rows=0 duration_sec=%.2f", time.perf_counter() - t0)
        return pd.DataFrame(
            columns=["clientid", "first_seen_date_ist", "week_start_ist", "month_start_ist"]
        )

    out = pd.concat(frames, ignore_index=True)
    out = out.groupby("clientid", as_index=False)["first_ts_in_chunk"].min()
    first_seen = pd.to_datetime(out["first_ts_in_chunk"], unit="s", utc=True).dt.tz_convert(
        "Asia/Kolkata"
    )
    out["first_seen_date_ist"] = first_seen.dt.date
    out["week_start_ist"] = first_seen.dt.to_period("W").dt.start_time.dt.date
    out["month_start_ist"] = first_seen.dt.to_period("M").dt.start_time.dt.date
    LOGGER.info(
        "clients_onboarded_quarter_done rows=%s duration_sec=%.2f",
        len(out),
        time.perf_counter() - t0,
    )
    return out[["clientid", "first_seen_date_ist", "week_start_ist", "month_start_ist"]]


def fetch_vod_request_success(
    engine: Engine,
    days: int,
    start_date_ist: date | None = None,
    end_date_ist: date | None = None,
) -> pd.DataFrame:
    t0 = time.perf_counter()
    if start_date_ist is not None and end_date_ist is not None:
        day_bounds = _ist_day_bounds_for_date_range(start_date_ist, end_date_ist)
        effective_days = max((end_date_ist - start_date_ist).days + 1, 1)
    else:
        day_bounds = _ist_day_bounds(days)
        effective_days = days
    LOGGER.info(
        "vod_request_success_start days=%s start_date_ist=%s end_date_ist=%s",
        effective_days,
        start_date_ist,
        end_date_ist,
    )
    start_epoch = day_bounds[0][0]
    end_epoch = day_bounds[-1][1]
    sql_query = text(
        """
        select
          date_trunc('day', timezone('Asia/Kolkata', to_timestamp(v.requesttime)))::date as req_date_ist,
          count(*) as vod_requests,
          count(*) filter (where coalesce(v.fileurl, '') <> '') as vod_successes,
          count(*) filter (where coalesce(v.fileurl, '') = '') as vod_failures,
          round(
            (count(*) filter (where coalesce(v.fileurl, '') <> ''))::numeric / nullif(count(*),0),
            4
          ) as vod_request_success_rate
        from public.vt_snapshot_requests v
        where v.requesttime >= :start_epoch
          and v.requesttime < :end_epoch
        group by 1
        order by 1
        """
    )

    out = _query_with_recovery_retry(
        engine=engine,
        sql_query=str(sql_query),
        params={"start_epoch": start_epoch, "end_epoch": end_epoch},
        query_name="vod_request_success",
    )
    LOGGER.info(
        "vod_request_success_done days=%s rows=%s duration_sec=%.2f",
        effective_days,
        len(out),
        time.perf_counter() - t0,
    )
    return out
