from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

import numpy as np
import pandas as pd

from src.alert_catalog import alert_catalog_df


INVALIDATED_REASONS = {"59", "invalidated", "invalidate", "model_invalidated", "model deleted"}
HARDWARE_CATEGORY = "hardware alerts"
SAFETY_CATEGORIES = {"dms", "adas"}


def _safe_ratio(numerator: pd.Series | float, denominator: pd.Series | float) -> pd.Series | float:
    if isinstance(numerator, pd.Series) or isinstance(denominator, pd.Series):
        num = pd.to_numeric(numerator, errors="coerce")
        den = pd.to_numeric(denominator, errors="coerce")
        return num / den.mask(den == 0)
    if denominator in (0, None) or pd.isna(denominator):
        return np.nan
    return float(numerator) / float(denominator)


def normalize_false_reason(reason: object) -> str:
    if reason is None or (isinstance(reason, float) and pd.isna(reason)):
        return "unknown"
    r = str(reason).strip().lower()
    if r in INVALIDATED_REASONS:
        return "invalidated"
    return "manual_delete"


def join_client_names(df: pd.DataFrame, client_map_df: Optional[pd.DataFrame]) -> pd.DataFrame:
    if df.empty or "clientid" not in df.columns:
        return df
    out = df.copy()
    if client_map_df is None or client_map_df.empty:
        out["client_name"] = out["clientid"].astype(str)
    else:
        cmap = client_map_df.copy()
        cmap["clientid"] = pd.to_numeric(cmap["clientid"], errors="coerce").astype("Int64")
        cmap = cmap.dropna(subset=["clientid"]).copy()
        cmap["clientid"] = cmap["clientid"].astype(int)
        out = out.merge(cmap[["clientid", "client_name"]], on="clientid", how="left")
        out["client_name"] = out["client_name"].fillna(out["clientid"].astype(str))
    out["client_display"] = out["client_name"].astype(str) + " (" + out["clientid"].astype(str) + ")"
    return out


def prepare_enriched_facts(
    facts: pd.DataFrame,
    client_map_df: Optional[pd.DataFrame],
    priority_client_ids: Sequence[int],
    modified_map_df: Optional[pd.DataFrame] = None,
    modification_mode: str = "keep_original",
) -> pd.DataFrame:
    """
    Build canonical enriched facts used by analytics sections.
    modification_mode:
      - keep_original
      - exclude_reassigned
      - reattribute_if_available
    """
    if facts.empty:
        return facts.copy()

    out = facts.copy()
    out["event_date_ist"] = pd.to_datetime(out["event_date_ist"], errors="coerce")
    if "event_ts_ist" in out.columns:
        out["event_ts_ist"] = pd.to_datetime(out["event_ts_ist"], errors="coerce")

    required_numeric = [
        "is_validated",
        "is_validated_true",
        "is_validated_false",
        "is_manual_false",
        "is_reason59",
        "is_reassigned",
        "is_status_true",
        "is_status_false",
        "is_missing_video",
        "is_missing_gps",
        "is_missing_speed",
    ]
    for c in required_numeric:
        if c in out.columns:
            out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0).astype(int)
        else:
            out[c] = 0

    out["is_in_false_table"] = ((out["is_manual_false"] + out["is_reason59"]) > 0).astype(int)
    out["false_reason_group"] = np.select(
        [out["is_reason59"] == 1, out["is_manual_false"] == 1],
        ["invalidated", "manual_delete"],
        default="none",
    )
    out["is_reviewed_universe"] = ((out["is_validated"] + out["is_in_false_table"]) > 0).astype(int)
    out["is_priority_client"] = out["clientid"].isin(list(priority_client_ids)).astype(int)

    catalog = alert_catalog_df().rename(columns={"alerttype": "alerttype_catalog"})
    out = out.merge(
        catalog.rename(columns={"alerttype_catalog": "alerttype"}),
        on="alerttype",
        how="left",
    )
    out["alert_name"] = out["alert_name"].fillna(out["alerttype"])
    out["source"] = out["source"].fillna("Unknown")
    out["category"] = out["category"].fillna("uncategorized")

    out = join_client_names(out, client_map_df)

    out["effective_alerttype"] = out["alerttype"]
    if modification_mode == "exclude_reassigned":
        out = out[out["is_reassigned"] == 0].copy()
    elif modification_mode == "reattribute_if_available" and modified_map_df is not None and not modified_map_df.empty:
        mm = modified_map_df.copy()
        mm = mm.rename(columns={"new_alert_type": "modified_new_alert_type"})
        mm["alarmid"] = mm["alarmid"].astype(str)
        out["alarmid"] = out["alarmid"].astype(str)
        out = out.merge(mm[["alarmid", "modified_new_alert_type"]], on="alarmid", how="left")
        out["effective_alerttype"] = out["modified_new_alert_type"].fillna(out["alerttype"])
        out = out.drop(columns=["modified_new_alert_type"], errors="ignore")

    out = out.merge(
        catalog.rename(
            columns={
                "alerttype_catalog": "effective_alerttype",
                "alert_name": "effective_alert_name",
                "description": "effective_description",
                "source": "effective_source",
                "category": "effective_category",
            }
        ),
        on="effective_alerttype",
        how="left",
    )
    out["effective_alert_name"] = out["effective_alert_name"].fillna(out["alert_name"])
    out["effective_source"] = out["effective_source"].fillna(out["source"])
    out["effective_category"] = out["effective_category"].fillna(out["category"])

    out["is_hardware_alert"] = (out["effective_category"].str.lower() == HARDWARE_CATEGORY).astype(int)
    out["is_safety_alert"] = out["effective_category"].str.lower().isin(SAFETY_CATEGORIES).astype(int)
    out["is_misc_alert"] = (out["effective_category"].str.lower() == "misc").astype(int)

    return out


@dataclass(frozen=True)
class AccuracyMethodConfig:
    method: str
    include_manual_deletes_in_fp: bool = True
    treat_invalidated_as_tn: bool = True
    restrict_to_reviewed_universe: bool = True
    unknown_as_negative_when_unrestricted: bool = True
    stratify_cols: tuple[str, ...] = ("clientid", "effective_alerttype")


def _metric_payload(
    tp: float,
    fp: float,
    tn: float,
    fn: float,
    evaluated: float,
    total: float,
    notes: str,
) -> dict[str, float | str]:
    precision = _safe_ratio(tp, tp + fp)
    recall = _safe_ratio(tp, tp + fn)
    f1 = _safe_ratio(2 * precision * recall, precision + recall) if not pd.isna(precision) and not pd.isna(recall) else np.nan
    accuracy = _safe_ratio(tp + tn, evaluated)
    coverage = _safe_ratio(evaluated, total)
    return {
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "evaluated_alerts": evaluated,
        "total_alerts": total,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "accuracy": accuracy,
        "coverage": coverage,
        "notes": notes,
    }


def _evaluate_counts(df: pd.DataFrame, cfg: AccuracyMethodConfig, weights: Optional[pd.Series] = None) -> dict[str, float | str]:
    if df.empty:
        return _metric_payload(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, "No data")

    pred_pos = df["is_status_true"] == 1
    pred_neg = ~pred_pos
    gt_pos = df["is_validated_true"] == 1
    gt_validated_false = df["is_validated_false"] == 1
    gt_invalidated = df["is_reason59"] == 1
    gt_manual = df["is_manual_false"] == 1
    reviewed = df["is_reviewed_universe"] == 1
    total = float(len(df))

    universe = pd.Series(True, index=df.index)
    notes = ""

    if cfg.method == "A":
        universe = reviewed
        include_manual = cfg.include_manual_deletes_in_fp
        include_invalidated_as_negative = cfg.treat_invalidated_as_tn
        gt_negative = gt_validated_false | (gt_manual if include_manual else False) | (
            gt_invalidated if include_invalidated_as_negative else False
        )
        tp_mask = universe & pred_pos & gt_pos
        fn_mask = universe & pred_neg & gt_pos
        fp_mask = universe & pred_pos & (
            gt_validated_false
            | (gt_manual if include_manual else False)
            | (gt_invalidated if not include_invalidated_as_negative else False)
        )
        tn_mask = universe & pred_neg & gt_negative
        notes = "Method A: strict reviewed universe; manual/invalidated behavior configurable."

    elif cfg.method == "B":
        universe = reviewed & ~gt_manual
        if not cfg.treat_invalidated_as_tn:
            universe = universe & ~gt_invalidated
        gt_negative = gt_validated_false | (gt_invalidated if cfg.treat_invalidated_as_tn else False)
        tp_mask = universe & pred_pos & gt_pos
        fn_mask = universe & pred_neg & gt_pos
        fp_mask = universe & pred_pos & gt_negative
        tn_mask = universe & pred_neg & gt_negative
        notes = "Method B: operational reviewed universe; manual deletes excluded by design."

    elif cfg.method == "C":
        predicted_positive_rate = _safe_ratio(pred_pos.sum(), len(df))
        validated_positive_rate = _safe_ratio(gt_pos.sum(), reviewed.sum())
        coverage = _safe_ratio(reviewed.sum(), len(df))
        return {
            "tp": np.nan,
            "fp": np.nan,
            "tn": np.nan,
            "fn": np.nan,
            "evaluated_alerts": float(reviewed.sum()),
            "total_alerts": total,
            "precision": np.nan,
            "recall": np.nan,
            "f1": np.nan,
            "accuracy": np.nan,
            "coverage": coverage,
            "predicted_positive_rate": predicted_positive_rate,
            "validated_positive_rate": validated_positive_rate,
            "notes": "Method C baseline only; rates are diagnostics, not true accuracy.",
        }

    elif cfg.method == "D":
        universe = reviewed
        include_manual = cfg.include_manual_deletes_in_fp
        gt_negative = gt_validated_false | (gt_manual if include_manual else False) | (
            gt_invalidated if cfg.treat_invalidated_as_tn else False
        )
        tp_mask = universe & pred_pos & gt_pos
        fn_mask = universe & pred_neg & gt_pos
        fp_mask = universe & pred_pos & (
            gt_validated_false
            | (gt_manual if include_manual else False)
            | (gt_invalidated if not cfg.treat_invalidated_as_tn else False)
        )
        tn_mask = universe & pred_neg & gt_negative
        notes = "Method D: weighted reviewed universe (stratified correction)."

    else:
        # Method E (custom formula builder)
        universe = reviewed if cfg.restrict_to_reviewed_universe else pd.Series(True, index=df.index)
        gt_negative = gt_validated_false | (gt_manual if cfg.include_manual_deletes_in_fp else False) | (
            gt_invalidated if cfg.treat_invalidated_as_tn else False
        )
        if not cfg.restrict_to_reviewed_universe and cfg.unknown_as_negative_when_unrestricted:
            unknown = ~(gt_pos | gt_validated_false | gt_manual | gt_invalidated)
            gt_negative = gt_negative | unknown
        tp_mask = universe & pred_pos & gt_pos
        fn_mask = universe & pred_neg & gt_pos
        fp_mask = universe & pred_pos & gt_negative
        tn_mask = universe & pred_neg & gt_negative
        notes = "Method E: custom toggles applied; unknowns treated as configured."

    if weights is not None:
        w = weights.reindex(df.index).fillna(0.0)
        tp = float(w[tp_mask].sum())
        fp = float(w[fp_mask].sum())
        tn = float(w[tn_mask].sum())
        fn = float(w[fn_mask].sum())
        evaluated = float(w[universe].sum())
    else:
        tp = float(tp_mask.sum())
        fp = float(fp_mask.sum())
        tn = float(tn_mask.sum())
        fn = float(fn_mask.sum())
        evaluated = float(universe.sum())

    return _metric_payload(tp, fp, tn, fn, evaluated, total, notes)


def compute_accuracy_metrics(df: pd.DataFrame, cfg: AccuracyMethodConfig) -> dict[str, float | str]:
    if cfg.method != "D":
        return _evaluate_counts(df, cfg)

    # Method D: stratified weighting based on reviewed sample coverage.
    reviewed = df["is_reviewed_universe"] == 1
    generated_counts = df.groupby(list(cfg.stratify_cols), dropna=False).size().rename("generated_count")
    reviewed_counts = df[reviewed].groupby(list(cfg.stratify_cols), dropna=False).size().rename("reviewed_count")
    strata = generated_counts.to_frame().join(reviewed_counts, how="left").fillna(0.0)
    strata["weight"] = _safe_ratio(strata["generated_count"], strata["reviewed_count"]).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    weighted_df = df.merge(
        strata[["weight"]].reset_index(),
        on=list(cfg.stratify_cols),
        how="left",
    )
    weighted_df["weight"] = weighted_df["weight"].fillna(0.0)
    result = _evaluate_counts(weighted_df, cfg, weights=weighted_df["weight"])

    # Approximate 95% CI on weighted accuracy using reviewed sample size.
    reviewed_n = float(reviewed.sum())
    if reviewed_n > 0 and not pd.isna(result["accuracy"]):
        p = float(result["accuracy"])
        se = np.sqrt(max(p * (1 - p), 0.0) / reviewed_n)
        result["accuracy_ci_low"] = max(p - 1.96 * se, 0.0)
        result["accuracy_ci_high"] = min(p + 1.96 * se, 1.0)
    else:
        result["accuracy_ci_low"] = np.nan
        result["accuracy_ci_high"] = np.nan
    return result


def compute_accuracy_breakdown(
    df: pd.DataFrame,
    cfg: AccuracyMethodConfig,
    group_cols: Sequence[str],
) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()

    rows: list[dict] = []
    for keys, chunk in df.groupby(list(group_cols), dropna=False):
        key_vals = keys if isinstance(keys, tuple) else (keys,)
        key_map = {group_cols[i]: key_vals[i] for i in range(len(group_cols))}
        metrics = compute_accuracy_metrics(chunk, cfg)
        rows.append({**key_map, **metrics})
    out = pd.DataFrame(rows)
    sort_cols = [c for c in group_cols if c in out.columns]
    if sort_cols:
        out = out.sort_values(sort_cols).reset_index(drop=True)
    return out


def build_daily_aggregates(enriched: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    if enriched.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    vehicle_daily = (
        enriched.groupby(["event_date_ist", "clientid", "uniqueid"], as_index=False)
        .agg(
            generated_alerts=("alarmid", "count"),
            hardware_alerts=("is_hardware_alert", "sum"),
            safety_alerts=("is_safety_alert", "sum"),
            reviewed_alerts=("is_reviewed_universe", "sum"),
        )
        .sort_values(["event_date_ist", "clientid", "uniqueid"])
    )
    vehicle_daily["hardware_share"] = _safe_ratio(
        vehicle_daily["hardware_alerts"], vehicle_daily["generated_alerts"]
    )
    vehicle_daily["alerts_per_vehicle_day"] = vehicle_daily["generated_alerts"]

    client_daily = (
        enriched.groupby(["event_date_ist", "clientid"], as_index=False)
        .agg(
            generated_alerts=("alarmid", "count"),
            active_vehicles=("uniqueid", "nunique"),
            hardware_alerts=("is_hardware_alert", "sum"),
            safety_alerts=("is_safety_alert", "sum"),
            reviewed_alerts=("is_reviewed_universe", "sum"),
            validated_true_alerts=("is_validated_true", "sum"),
            invalidated_alerts=("is_reason59", "sum"),
            manual_false_alerts=("is_manual_false", "sum"),
            status_true_alerts=("is_status_true", "sum"),
        )
        .sort_values(["event_date_ist", "clientid"])
    )
    client_daily["alerts_per_vehicle_day"] = _safe_ratio(
        client_daily["generated_alerts"], client_daily["active_vehicles"]
    )
    client_daily["hardware_share"] = _safe_ratio(
        client_daily["hardware_alerts"], client_daily["generated_alerts"]
    )
    client_daily["validation_rate_full"] = _safe_ratio(
        client_daily["reviewed_alerts"], client_daily["generated_alerts"]
    )
    client_daily["accuracy_status"] = _safe_ratio(
        client_daily["status_true_alerts"], client_daily["generated_alerts"]
    )
    client_daily["accuracy_ground_truth"] = _safe_ratio(
        client_daily["validated_true_alerts"] + client_daily["invalidated_alerts"],
        client_daily["validated_true_alerts"] + client_daily["invalidated_alerts"] + client_daily["manual_false_alerts"],
    )

    alert_daily = (
        enriched.groupby(["event_date_ist", "effective_alerttype", "effective_category"], as_index=False)
        .agg(
            generated_alerts=("alarmid", "count"),
            reviewed_alerts=("is_reviewed_universe", "sum"),
            status_true_alerts=("is_status_true", "sum"),
            validated_true_alerts=("is_validated_true", "sum"),
            invalidated_alerts=("is_reason59", "sum"),
            manual_false_alerts=("is_manual_false", "sum"),
        )
        .sort_values(["event_date_ist", "effective_alerttype"])
    )
    alert_daily["validation_rate_full"] = _safe_ratio(
        alert_daily["reviewed_alerts"], alert_daily["generated_alerts"]
    )
    alert_daily["accuracy_status"] = _safe_ratio(
        alert_daily["status_true_alerts"], alert_daily["generated_alerts"]
    )
    alert_daily["accuracy_ground_truth"] = _safe_ratio(
        alert_daily["validated_true_alerts"] + alert_daily["invalidated_alerts"],
        alert_daily["validated_true_alerts"] + alert_daily["invalidated_alerts"] + alert_daily["manual_false_alerts"],
    )

    return vehicle_daily, client_daily, alert_daily


def compute_new_clients(enriched: pd.DataFrame, window_start: pd.Timestamp, window_end: pd.Timestamp) -> pd.DataFrame:
    if enriched.empty:
        return pd.DataFrame()
    first_seen = (
        enriched.groupby("clientid", as_index=False)
        .agg(first_seen_ts=("event_ts_ist", "min"))
        .sort_values("first_seen_ts")
    )
    first_seen["first_seen_ts"] = pd.to_datetime(first_seen["first_seen_ts"], errors="coerce")
    mask = (first_seen["first_seen_ts"] >= window_start) & (first_seen["first_seen_ts"] <= window_end)
    out = first_seen[mask].copy()
    if out.empty:
        return out
    first_vehicle = (
        enriched.sort_values("event_ts_ist")
        .groupby("clientid", as_index=False)
        .agg(vehicles_at_first_seen=("uniqueid", "nunique"))
    )
    out = out.merge(first_vehicle, on="clientid", how="left")
    return out


def add_period_deltas(
    current_df: pd.DataFrame,
    previous_df: pd.DataFrame,
    key_cols: Sequence[str],
    value_cols: Sequence[str],
) -> pd.DataFrame:
    if current_df.empty:
        return current_df.copy()
    prev = previous_df.copy()
    curr = current_df.copy()
    rename_prev = {c: f"{c}_prev" for c in value_cols}
    prev = prev.rename(columns=rename_prev)
    out = curr.merge(prev[list(key_cols) + list(rename_prev.values())], on=list(key_cols), how="left")
    for c in value_cols:
        out[f"{c}_delta"] = pd.to_numeric(out[c], errors="coerce") - pd.to_numeric(out[f"{c}_prev"], errors="coerce")
        out[f"{c}_delta_pct"] = _safe_ratio(out[f"{c}_delta"], out[f"{c}_prev"])
    return out


def compute_client_health(enriched: pd.DataFrame) -> pd.DataFrame:
    if enriched.empty:
        return pd.DataFrame()

    camera_issue_types = {"occlusion", "badCameraAngle", "videoSignalLost"}
    offline_types = {"dashcamOffline", "outage"}

    tmp = enriched.copy()
    tmp["is_offline_alert"] = tmp["effective_alerttype"].isin(offline_types).astype(int)
    tmp["is_camera_issue"] = tmp["effective_alerttype"].isin(camera_issue_types).astype(int)

    client = (
        tmp.groupby(["clientid", "client_name"], as_index=False)
        .agg(
            generated_alerts=("alarmid", "count"),
            active_vehicles=("uniqueid", "nunique"),
            hardware_alerts=("is_hardware_alert", "sum"),
            offline_alerts=("is_offline_alert", "sum"),
            camera_issue_alerts=("is_camera_issue", "sum"),
            missing_video_alerts=("is_missing_video", "sum"),
            reviewed_alerts=("is_reviewed_universe", "sum"),
        )
        .sort_values("generated_alerts", ascending=False)
    )
    client["hardware_issue_rate"] = _safe_ratio(client["hardware_alerts"], client["generated_alerts"])
    client["offline_rate"] = _safe_ratio(client["offline_alerts"], client["generated_alerts"])
    client["camera_blocked_rate"] = _safe_ratio(client["camera_issue_alerts"], client["generated_alerts"])
    client["missing_video_rate"] = _safe_ratio(client["missing_video_alerts"], client["generated_alerts"])
    client["validation_rate_full"] = _safe_ratio(client["reviewed_alerts"], client["generated_alerts"])

    # Higher score means higher operational risk.
    client["health_risk_score"] = (
        100
        * (
            0.30 * client["hardware_issue_rate"].fillna(0.0)
            + 0.20 * client["offline_rate"].fillna(0.0)
            + 0.20 * client["camera_blocked_rate"].fillna(0.0)
            + 0.20 * client["missing_video_rate"].fillna(0.0)
            + 0.10 * (1 - client["validation_rate_full"].fillna(0.0))
        )
    )

    def _reason(r: pd.Series) -> str:
        reasons = []
        if r["offline_rate"] >= 0.05:
            reasons.append("offline spikes")
        if r["camera_blocked_rate"] >= 0.05:
            reasons.append("camera blockage trend")
        if r["missing_video_rate"] >= 0.10:
            reasons.append("missing video high")
        if r["validation_rate_full"] < 0.25:
            reasons.append("low review coverage")
        if not reasons:
            reasons.append("monitor")
        return ", ".join(reasons)

    client["recommended_focus"] = client.apply(_reason, axis=1)
    return client.sort_values("health_risk_score", ascending=False).reset_index(drop=True)


def compute_persistent_hardware_issues(
    enriched: pd.DataFrame,
    min_distinct_days: int = 3,
    lookback_days: int = 30,
) -> pd.DataFrame:
    if enriched.empty:
        return pd.DataFrame()

    max_day = enriched["event_date_ist"].max()
    cutoff = max_day - pd.Timedelta(days=max(lookback_days - 1, 0))
    tmp = enriched[
        (enriched["event_date_ist"] >= cutoff)
        & (enriched["is_hardware_alert"] == 1)
    ].copy()
    if tmp.empty:
        return pd.DataFrame()

    out = (
        tmp.groupby(["clientid", "client_name", "uniqueid", "effective_alerttype"], as_index=False)
        .agg(
            distinct_days=("event_date_ist", lambda s: s.dt.date.nunique()),
            alert_count=("alarmid", "count"),
            first_seen=("event_ts_ist", "min"),
            last_seen=("event_ts_ist", "max"),
        )
        .sort_values(["distinct_days", "alert_count"], ascending=[False, False])
    )
    out = out[out["distinct_days"] >= min_distinct_days].copy()
    if out.empty:
        return out

    # Simple persistence score prioritizes repeated multi-day failures.
    out["persistence_score"] = out["distinct_days"] * np.log1p(out["alert_count"])
    return out.sort_values("persistence_score", ascending=False).reset_index(drop=True)


def compute_hardware_clusters(enriched: pd.DataFrame) -> pd.DataFrame:
    if enriched.empty:
        return pd.DataFrame()

    hw = enriched[enriched["is_hardware_alert"] == 1].copy()
    if hw.empty:
        return pd.DataFrame()

    power_alerts = {"outage", "dashcamOffline", "batteryVoltageDrop", "deviceConnected"}
    storage_alerts = {"memoryCardFailure", "mainMemoryFault"}
    camera_alerts = {"occlusion", "badCameraAngle", "videoSignalLost"}
    gps_alerts = {"gpsBlindZone", "gpsPositionStuck", "wrongTimezone"}

    by_vehicle_type = (
        hw.groupby(["clientid", "client_name", "uniqueid", "effective_alerttype"], as_index=False)
        .size()
        .rename(columns={"size": "alert_count"})
    )
    top_type = by_vehicle_type.sort_values("alert_count", ascending=False).drop_duplicates(
        subset=["clientid", "uniqueid"]
    )

    def cluster_of(alerttype: str) -> str:
        if alerttype in power_alerts:
            return "power"
        if alerttype in storage_alerts:
            return "storage"
        if alerttype in camera_alerts:
            return "camera"
        if alerttype in gps_alerts:
            return "gps"
        return "other"

    action_map = {
        "power": "Check wiring, voltage stability, connector health",
        "storage": "Replace SD/storage and verify write cycles",
        "camera": "Re-align camera, clean lens, check mount integrity",
        "gps": "Check GPS antenna placement/timezone firmware config",
        "other": "Run full device diagnostics",
    }

    top_type["cluster"] = top_type["effective_alerttype"].map(cluster_of)
    top_type["recommended_action"] = top_type["cluster"].map(action_map)
    return top_type.rename(columns={"effective_alerttype": "dominant_hardware_alerttype"}).reset_index(drop=True)


def detect_spikes(
    daily_counts: pd.DataFrame,
    value_col: str = "generated_alerts",
    group_col: str = "effective_alerttype",
    rolling_window: int = 7,
    z_threshold: float = 2.5,
    min_history: int = 5,
) -> pd.DataFrame:
    if daily_counts.empty:
        return pd.DataFrame()

    out = daily_counts.copy()
    out["event_date_ist"] = pd.to_datetime(out["event_date_ist"], errors="coerce")
    out = out.dropna(subset=["event_date_ist"]).sort_values([group_col, "event_date_ist"])
    rows = []
    for key, g in out.groupby(group_col, dropna=False):
        g = g.copy()
        g["rolling_mean"] = g[value_col].rolling(rolling_window, min_periods=min_history).mean()
        g["rolling_std"] = g[value_col].rolling(rolling_window, min_periods=min_history).std()
        g["z_score"] = (g[value_col] - g["rolling_mean"]) / g["rolling_std"].replace(0, np.nan)
        g["is_spike"] = (g["z_score"] >= z_threshold).astype(int)
        g[group_col] = key
        rows.append(g)
    spikes = pd.concat(rows, ignore_index=True)
    return spikes[spikes["is_spike"] == 1].sort_values("z_score", ascending=False).reset_index(drop=True)


def compute_hw_safety_correlations(
    enriched: pd.DataFrame,
    group_by_client: bool = True,
    min_points: int = 7,
) -> pd.DataFrame:
    if enriched.empty:
        return pd.DataFrame()

    base = enriched.copy()
    base["event_date_ist"] = pd.to_datetime(base["event_date_ist"], errors="coerce")
    base = base.dropna(subset=["event_date_ist"])
    base["date"] = base["event_date_ist"].dt.date

    dims = ["date"] + (["clientid"] if group_by_client else [])
    daily = (
        base.groupby(dims + ["effective_alerttype", "is_hardware_alert", "is_safety_alert"], as_index=False)
        .agg(alert_count=("alarmid", "count"))
    )

    hardware_types = sorted(
        base.loc[base["is_hardware_alert"] == 1, "effective_alerttype"].dropna().unique().tolist()
    )
    safety_types = sorted(
        base.loc[base["is_safety_alert"] == 1, "effective_alerttype"].dropna().unique().tolist()
    )
    if not hardware_types or not safety_types:
        return pd.DataFrame()

    pivot = daily.pivot_table(
        index=dims,
        columns="effective_alerttype",
        values="alert_count",
        aggfunc="sum",
        fill_value=0,
    )
    rows = []
    for h in hardware_types:
        if h not in pivot.columns:
            continue
        for s in safety_types:
            if s not in pivot.columns:
                continue
            x = pivot[h]
            y = pivot[s]
            valid = (x.notna() & y.notna())
            if valid.sum() < min_points:
                continue
            corr = x.corr(y)
            safety_days = (y > 0).sum()
            co_days = ((x > 0) & (y > 0)).sum()
            co_rate = _safe_ratio(co_days, safety_days)
            rows.append(
                {
                    "hardware_alerttype": h,
                    "safety_alerttype": s,
                    "pearson_corr": corr,
                    "cooccurrence_rate_by_day": co_rate,
                    "points": int(valid.sum()),
                    "group_scope": "client-day" if group_by_client else "global-day",
                }
            )
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values(
        ["pearson_corr", "cooccurrence_rate_by_day"], ascending=[False, False]
    ).reset_index(drop=True)


def compute_time_window_cooccurrence(
    enriched: pd.DataFrame,
    window_minutes: int = 10,
) -> pd.DataFrame:
    if enriched.empty or "event_ts_ist" not in enriched.columns:
        return pd.DataFrame()

    tmp = enriched.copy()
    tmp["event_ts_ist"] = pd.to_datetime(tmp["event_ts_ist"], errors="coerce")
    tmp = tmp.dropna(subset=["event_ts_ist", "uniqueid"])
    tmp["uniqueid"] = tmp["uniqueid"].astype(str)
    safety = tmp[tmp["is_safety_alert"] == 1].copy()
    hardware = tmp[tmp["is_hardware_alert"] == 1].copy()
    if safety.empty or hardware.empty:
        return pd.DataFrame()

    tolerance = pd.Timedelta(minutes=max(window_minutes, 0))
    right_cols = ["event_ts_ist", "effective_alerttype"]
    hardware_groups = {uid: g.copy() for uid, g in hardware.groupby("uniqueid", sort=False)}
    merged_parts: list[pd.DataFrame] = []

    # Per-device asof join is more robust than one global by-merge when source rows are heterogeneous.
    for uid, s_grp in safety.groupby("uniqueid", sort=False):
        s_grp = s_grp.sort_values("event_ts_ist").reset_index(drop=True)
        h_grp = hardware_groups.get(uid)
        if h_grp is None or h_grp.empty:
            s_out = s_grp.copy()
            s_out["nearest_hardware_alerttype"] = pd.NA
            merged_parts.append(s_out)
            continue

        h_grp = h_grp[right_cols].sort_values("event_ts_ist").reset_index(drop=True)
        s_out = pd.merge_asof(
            s_grp,
            h_grp.rename(columns={"effective_alerttype": "nearest_hardware_alerttype"}),
            on="event_ts_ist",
            direction="nearest",
            tolerance=tolerance,
        )
        merged_parts.append(s_out)

    if not merged_parts:
        return pd.DataFrame()
    merged = pd.concat(merged_parts, ignore_index=True)
    merged["has_hardware_nearby"] = merged["nearest_hardware_alerttype"].notna().astype(int)
    overall = pd.DataFrame(
        [
            {
                "scope": "overall",
                "cooccurrence_rate": _safe_ratio(
                    merged["has_hardware_nearby"].sum(), len(merged)
                ),
                "safety_alerts": int(len(merged)),
            }
        ]
    )
    by_type = (
        merged.groupby("effective_alerttype", as_index=False)
        .agg(
            safety_alerts=("alarmid", "count"),
            matched_alerts=("has_hardware_nearby", "sum"),
        )
        .rename(columns={"effective_alerttype": "safety_alerttype"})
    )
    by_type["cooccurrence_rate"] = _safe_ratio(by_type["matched_alerts"], by_type["safety_alerts"])
    out = pd.concat([overall, by_type], ignore_index=True, sort=False)
    return out
