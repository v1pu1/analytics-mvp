from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional, Sequence

import pandas as pd

from src.revamp_analytics import (
    AccuracyMethodConfig,
    build_daily_aggregates,
    compute_accuracy_metrics,
    compute_client_health,
    compute_hw_safety_correlations,
    compute_persistent_hardware_issues,
    detect_spikes,
    prepare_enriched_facts,
)


@dataclass(frozen=True)
class RevampQueryParams:
    start_date: date
    end_date: date
    categories: tuple[str, ...] = ()
    alert_types: tuple[str, ...] = ()
    source: tuple[str, ...] = ()
    channel: tuple[str, ...] = ()
    priority_only: bool = False
    client_ids: tuple[int, ...] = ()
    modification_mode: str = "keep_original"


def _apply_filters(enriched: pd.DataFrame, params: RevampQueryParams) -> pd.DataFrame:
    out = enriched.copy()
    out = out[
        (out["event_date_ist"].dt.date >= params.start_date)
        & (out["event_date_ist"].dt.date <= params.end_date)
    ].copy()
    if params.categories:
        out = out[out["effective_category"].isin(params.categories)].copy()
    if params.alert_types:
        out = out[out["effective_alerttype"].isin(params.alert_types)].copy()
    if params.source:
        out = out[out["effective_source"].isin(params.source)].copy()
    if params.channel:
        out = out[out["channel"].astype(str).isin([str(c) for c in params.channel])].copy()
    if params.priority_only:
        out = out[out["is_priority_client"] == 1].copy()
    if params.client_ids:
        out = out[out["clientid"].isin(list(params.client_ids))].copy()
    return out


def build_revamp_payload(
    facts: pd.DataFrame,
    client_map_df: Optional[pd.DataFrame],
    priority_client_ids: Sequence[int],
    params: RevampQueryParams,
    modified_map_df: Optional[pd.DataFrame] = None,
) -> dict:
    enriched = prepare_enriched_facts(
        facts=facts,
        client_map_df=client_map_df,
        priority_client_ids=priority_client_ids,
        modified_map_df=modified_map_df,
        modification_mode=params.modification_mode,
    )
    enriched = _apply_filters(enriched, params)
    if enriched.empty:
        return {"meta": {"empty": True}, "data": {}}

    _, client_daily, alert_daily = build_daily_aggregates(enriched)
    health = compute_client_health(enriched)
    persistent = compute_persistent_hardware_issues(enriched)
    spikes = detect_spikes(
        alert_daily.rename(columns={"effective_alerttype": "alerttype"}),
        group_col="alerttype",
    )
    corr = compute_hw_safety_correlations(enriched, group_by_client=True)
    accuracy = compute_accuracy_metrics(
        enriched,
        AccuracyMethodConfig(method="A"),
    )

    overview = {
        "active_clients": int(enriched["clientid"].nunique()),
        "active_vehicles": int(enriched["uniqueid"].nunique()),
        "generated_alerts": int(len(enriched)),
        "validation_rate_full": float(
            (enriched["is_reviewed_universe"].sum() / len(enriched)) if len(enriched) else 0.0
        ),
    }

    return {
        "meta": {
            "empty": False,
            "start_date": str(params.start_date),
            "end_date": str(params.end_date),
        },
        "data": {
            "overview": overview,
            "accuracy_method_a": accuracy,
            "client_daily": client_daily.to_dict(orient="records"),
            "client_health_top10": health.head(10).to_dict(orient="records"),
            "persistent_hardware_top50": persistent.head(50).to_dict(orient="records"),
            "spikes_top50": spikes.head(50).to_dict(orient="records"),
            "correlations_top50": corr.head(50).to_dict(orient="records"),
        },
    }

