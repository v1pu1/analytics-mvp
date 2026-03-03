import logging
import os
import pickle
import hashlib
import json
import shutil
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Optional

import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy.exc import DBAPIError

from src.alert_catalog import alert_catalog_df
from src.config import DEFAULT_ALERT_TYPES, PRIORITY_CLIENT_IDS
from src.db import get_engine
from src.metrics import (
    fetch_dashboard_data,
    fetch_modified_alert_mapping,
    fetch_modified_alert_transitions,
    fetch_modified_alerts_weekly,
)
from src.revamp_analytics import (
    AccuracyMethodConfig,
    add_period_deltas,
    build_daily_aggregates,
    compute_accuracy_breakdown,
    compute_accuracy_metrics,
    compute_client_health,
    compute_hardware_clusters,
    compute_hw_safety_correlations,
    compute_new_clients,
    compute_persistent_hardware_issues,
    compute_time_window_cooccurrence,
    detect_spikes,
    prepare_enriched_facts,
)

st.set_page_config(page_title="VT Safety Intelligence Dashboard", layout="wide")
st.title("VT Safety Intelligence Dashboard")
st.caption("Product reliability and alert trustworthiness monitoring")

st.markdown(
    """
<style>
:root {
  color-scheme: light !important;
  --text-color: #0f172a;
  --background-color: #f8fafc;
  --secondary-background-color: #ffffff;
}
html, body, [data-testid="stAppViewContainer"], .stApp {
  background-color: #f8fafc !important;
  color: #0f172a !important;
}
[data-testid="stHeader"] {
  background: #f8fafc !important;
}
[data-testid="stSidebar"] {
  background-color: #ffffff !important;
}
[data-testid="stSidebar"] * {
  color: #0f172a !important;
}
[data-testid="stAppViewContainer"] h1,
[data-testid="stAppViewContainer"] h2,
[data-testid="stAppViewContainer"] h3,
[data-testid="stAppViewContainer"] h4,
[data-testid="stAppViewContainer"] h5,
[data-testid="stAppViewContainer"] h6,
[data-testid="stAppViewContainer"] p,
[data-testid="stAppViewContainer"] label,
[data-testid="stAppViewContainer"] li {
  color: #0f172a !important;
}
[data-testid="stMetric"] {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 8px;
}
[data-testid="stMetricLabel"], [data-testid="stMetricValue"] {
  color: #0f172a !important;
}
.stTabs [role="tab"] {
  color: #0f172a !important;
}
[data-baseweb="input"] > div,
[data-baseweb="select"] > div,
[data-baseweb="textarea"] > div {
  background: #ffffff !important;
  border: 1px solid #cbd5e1 !important;
}
[data-baseweb="input"] input,
[data-baseweb="textarea"] textarea,
[data-baseweb="select"] input {
  color: #0f172a !important;
  -webkit-text-fill-color: #0f172a !important;
  background: #ffffff !important;
}
[data-baseweb="select"] div,
[data-baseweb="select"] span {
  color: #0f172a !important;
}
[data-baseweb="tag"] {
  background: #dbeafe !important;
}
[data-baseweb="tag"] span {
  color: #1e3a8a !important;
}
.stButton > button,
[data-testid="stDownloadButton"] > button {
  background: #e2e8f0 !important;
  color: #0f172a !important;
  border: 1px solid #cbd5e1 !important;
}
[data-testid="stAlertContainer"] * {
  color: #0f172a !important;
}
</style>
""",
    unsafe_allow_html=True,
)
px.defaults.template = "plotly_white"
px.defaults.color_discrete_sequence = [
    "#60a5fa",
    "#93c5fd",
    "#7dd3fc",
    "#86efac",
    "#fde68a",
    "#fdba74",
    "#f9a8d4",
    "#c4b5fd",
]

ALERT_CATALOG_DF = alert_catalog_df()
ALERT_NAME_MAP = dict(zip(ALERT_CATALOG_DF["alerttype"], ALERT_CATALOG_DF["alert_name"]))

ACTIVE_CLIENT_SCOPE_MAP = {
    8638: "SIDDAGANGA TRAVELS AND LOGISTICS",
    10138: "KEMPEGOWDA BUILD MART",
    10271: "SAI TRANSPORT",
    10279: "ABHISHEK PATTJOSHI",
    10319: "RAJU PRAJAPAT",
    10540: "KM TRANS LOGISTICS PVT LTD",
    10555: "MAHADEV RATH",
    10582: "Kanpur Edibles Pvt Ltd",
    10626: "S R TOURS AND TRAVELS",
    10637: "SRI VENKATRAMANA TRANSPORTS",
    10735: "Jai Malhaar Transport",
    10737: "Delhi Vapi Roadlines",
    10747: "WHEELS ON RENT",
    10758: "Hari Ram Godra",
    10798: "Shinde Transport",
    10803: "DELIVERHAWK LOGISTICS PRIVATE LIMITED",
    10809: "GCKC PROJECT AND WORKS",
    10810: "Sahil khanna",
    10835: "Salim Shaikh",
    10928: "Vitthal Salunke",
    10934: "Poonam Bakery",
    10937: "DP world",
    10988: "AdarshaSchool",
    10999: "RELAY EXPRESS PRIVATE LIMTED",
    11030: "Anand Enterprises",
    11035: "Shree Dharma Road Carrier",
    11068: "Sai land Developers",
    11080: "Adison Logistics",
    11082: "INDIA CARRIERS PVT LTD",
    11085: "Reyansh enterprises",
    11096: "GENERAL TECHNOLOGICAL ENTERPRI",
    11132: "JMJ SCHOOL",
    11167: "Multi TV Tech Solution Pvt. Ltd.",
    11178: "Jindal Steel & Power Ltd",
    11222: "KARVEER LOGISTICS PRIVATE LIMITED",
    11248: "AIM INC",
    11252: "Shri Krishna School",
    11259: "Blue Dart",
    11294: "SMP INFRA",
    11306: "Teknologikol Logistics Private Limited",
    11353: "BALAJI TRANSPORT",
    11357: "SREE TRAVELS",
    11368: "SRI MALE MAHADESHWARA ROAD LINES",
    11388: "MYHOME CONSTRUCTIONS PRIVATE LIMITED",
    11399: "MANSONS INTERNATIONAL PVT LTD",
    11401: "Apollo Hospitals Enterprise Ltd. Pune",
    11410: "Naresh Enterprise",
    11427: "Mahalaxmi_Travels",
    11428: "S N Mining",
    11430: "Baladevji trader",
    11437: "R A Kapoor Transporters Ltd",
    11439: "Shri Ganpati Traders",
    11441: "Nootan RMC INFRA LLP",
    11463: "SKYLAND RMC INFRA",
    11488: "Apollo Hospitals Chennai",
    11489: "EXIM LOGISTICKS PRIVATE LIMITED",
}


def alert_label(alerttype: str) -> str:
    name = ALERT_NAME_MAP.get(alerttype, alerttype)
    return f"{name} ({alerttype})"


CACHE_DIR = Path(".cache/vt_dashboard")
CACHE_VERSION = "v4"

def configure_logging() -> None:
    base_logger = logging.getLogger("vt_dashboard")
    if not base_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(levelname)s | pid=%(process)d | %(name)s | %(message)s"
            )
        )
        base_logger.addHandler(handler)
    base_logger.setLevel(logging.INFO)
    base_logger.propagate = False


configure_logging()

LOGGER = logging.getLogger("vt_dashboard.app")
LOGGER.setLevel(logging.INFO)


def log_step(section: str, event: str, **kwargs) -> None:
    details = " ".join(f"{k}={v}" for k, v in kwargs.items())
    LOGGER.info("section=%s event=%s %s", section, event, details)


def _cache_key(name: str, payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"{CACHE_VERSION}_{name}_{digest}"


def _disk_cache_path(key: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / f"{key}.pkl"


def _update_last_db_query_ts(ts: Optional[float]) -> None:
    if ts is None:
        return
    current = st.session_state.get("_last_db_query_ts")
    if current is None or ts > current:
        st.session_state["_last_db_query_ts"] = ts


def _format_last_db_query_ts() -> str:
    ts = st.session_state.get("_last_db_query_ts")
    if ts is None:
        return "No DB query yet in this session (cached data may be used)."
    dt_ist = pd.to_datetime(ts, unit="s", utc=True).tz_convert("Asia/Kolkata")
    return dt_ist.strftime("%Y-%m-%d %H:%M:%S IST")


def _load_disk_cache(key: str) -> Optional[dict[str, Any]]:
    path = _disk_cache_path(key)
    if not path.exists():
        return None
    try:
        with path.open("rb") as f:
            obj = pickle.load(f)
        if isinstance(obj, dict) and "value" in obj:
            return obj
        # Backward compatibility with older raw cache payloads.
        return {"value": obj, "queried_at": None}
    except Exception:
        return None


def _save_disk_cache(key: str, value: Any, queried_at: float) -> None:
    path = _disk_cache_path(key)
    payload = {"value": value, "queried_at": queried_at}
    with path.open("wb") as f:
        pickle.dump(payload, f, protocol=pickle.HIGHEST_PROTOCOL)


def clear_local_cache() -> None:
    if CACHE_DIR.exists():
        shutil.rmtree(CACHE_DIR, ignore_errors=True)
    st.session_state.pop("_runtime_cache", None)
    st.session_state.pop("_last_db_query_ts", None)
    st.cache_data.clear()


def _fetch_with_cache(
    cache_name: str,
    payload: dict[str, Any],
    use_local_snapshot: bool,
    force_db_query: bool,
    fetcher: Callable[[], Any],
) -> Any:
    runtime_cache = st.session_state.setdefault("_runtime_cache", {})
    key = _cache_key(cache_name, payload)

    if not force_db_query and key in runtime_cache:
        item = runtime_cache[key]
        _update_last_db_query_ts(item.get("queried_at"))
        log_step(cache_name, "cache_hit_runtime")
        return item["value"]

    if use_local_snapshot and not force_db_query:
        disk_entry = _load_disk_cache(key)
        if disk_entry is not None:
            runtime_cache[key] = disk_entry
            _update_last_db_query_ts(disk_entry.get("queried_at"))
            log_step(cache_name, "cache_hit_disk")
            return disk_entry["value"]

    log_step(cache_name, "cache_miss_db_query")
    queried_at = time.time()
    value = fetcher()
    runtime_cache[key] = {"value": value, "queried_at": queried_at}
    _update_last_db_query_ts(queried_at)
    if use_local_snapshot:
        _save_disk_cache(key, value, queried_at)
    return value

with st.expander("Metric Logic (Simple)", expanded=False):
    st.markdown(
        """
1. `Active Vehicles (Today)`: Unique vehicles that sent at least one alert today (IST).
2. `Vehicles Reporting (24h)`: Unique vehicles that sent at least one alert in the last 24 hours (IST).
3. `Vehicles Generating Alerts`: Unique vehicles that generated alerts in the selected date range.
4. `Active Clients`: Unique clients that generated alerts in the selected date range.
5. `Alerts Generated Today`: Number of alerts generated today (IST).
6. `Alerts / Vehicle/day avg`: For each day = alerts that day / active vehicles that day; then average across days in range.
7. `Active Clients (Monthly Number)`: Distinct active clients per month in selected range.
8. `Model Accuracy (Ground Truth)`: validated_true / (validated_true + manual_false where reason != 59).
9. `Status Accuracy (Proxy)`: alerts with `status=1` / total alerts.
10. `Validation Rate`: validated alerts / generated alerts.
11. `Pending Backlog`: generated alerts - validated alerts.
12. `Deleted basis`: either deleted alerts with `reason != 59` or `reason = 59` only.
13. `Operational False Rate`: (manual_false + reason59_false) / generated alerts.
14. `Reliability`: availability/missing rates from video/GPS/speed presence in alert records.
        """
    )


def safe_ratio(numerator, denominator):
    num = pd.to_numeric(numerator, errors="coerce")
    den = pd.to_numeric(denominator, errors="coerce")
    if isinstance(num, pd.Series) or isinstance(den, pd.Series):
        if not isinstance(num, pd.Series):
            if isinstance(den, pd.Series):
                num = pd.Series([num] * len(den), index=den.index)
            else:
                num = pd.Series([num])
        if not isinstance(den, pd.Series):
            den = pd.Series([den] * len(num), index=num.index)
        return num / den.mask(den == 0)
    if den in (0, None) or pd.isna(den):
        return float("nan")
    return float(num) / float(den)


def as_light_fig(fig):
    fig.update_layout(
        template="plotly_white",
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        font=dict(color="#0f172a"),
        title=dict(font=dict(color="#0f172a")),
        legend=dict(
            bgcolor="rgba(255,255,255,0.92)",
            bordercolor="#cbd5e1",
            borderwidth=1,
            font=dict(color="#0f172a"),
            title=dict(font=dict(color="#0f172a")),
        ),
        hoverlabel=dict(font=dict(color="#0f172a"), bgcolor="#ffffff", bordercolor="#94a3b8"),
    )
    fig.update_xaxes(
        title_font=dict(color="#0f172a"),
        tickfont=dict(color="#0f172a"),
        gridcolor="#e2e8f0",
        zerolinecolor="#cbd5e1",
        linecolor="#94a3b8",
    )
    fig.update_yaxes(
        title_font=dict(color="#0f172a"),
        tickfont=dict(color="#0f172a"),
        gridcolor="#e2e8f0",
        zerolinecolor="#cbd5e1",
        linecolor="#94a3b8",
    )
    return fig


def show_plotly(fig, use_container_width: bool = True) -> None:
    st.plotly_chart(as_light_fig(fig), use_container_width=use_container_width, theme=None)


def is_transient_db_error(exc: Exception) -> bool:
    if isinstance(exc, DBAPIError) and getattr(exc, "connection_invalidated", False):
        return True
    msg = str(exc).lower()
    patterns = [
        "server closed the connection unexpectedly",
        "conflict with recovery",
        "serializationfailure",
        "connection reset by peer",
        "ssl connection has been closed unexpectedly",
        "terminating connection due to administrator command",
    ]
    return any(p in msg for p in patterns)


def apply_date_filter(df: pd.DataFrame, date_col: str, key_prefix: str, label: str) -> pd.DataFrame:
    if df.empty or date_col not in df.columns:
        return df

    out = df.copy()
    out[date_col] = pd.to_datetime(out[date_col], errors="coerce")
    out = out.dropna(subset=[date_col])
    if out.empty:
        return out

    min_date = out[date_col].min().date()
    max_date = out[date_col].max().date()

    c1, c2 = st.columns(2)
    start_date = c1.date_input(
        f"{label} Start Date",
        value=min_date,
        min_value=min_date,
        max_value=max_date,
        key=f"{key_prefix}_start",
    )
    end_date = c2.date_input(
        f"{label} End Date",
        value=max_date,
        min_value=min_date,
        max_value=max_date,
        key=f"{key_prefix}_end",
    )

    if start_date > end_date:
        st.warning(f"{label}: Start date is after end date.")
        return out.iloc[0:0]

    mask = (out[date_col].dt.date >= start_date) & (out[date_col].dt.date <= end_date)
    return out.loc[mask].copy()


def date_range_text(df: pd.DataFrame, date_col: str) -> str:
    if df.empty or date_col not in df.columns:
        return "No data"
    out = df.copy()
    out[date_col] = pd.to_datetime(out[date_col], errors="coerce")
    out = out.dropna(subset=[date_col])
    if out.empty:
        return "No data"
    return f"{out[date_col].min().date()} to {out[date_col].max().date()}"


def pct_text(v: Optional[float]) -> str:
    if v is None or pd.isna(v):
        return "NA"
    return f"{float(v) * 100:.2f}%"


def latest_days(df: pd.DataFrame, date_col: str, days: int) -> pd.DataFrame:
    if df.empty or date_col not in df.columns:
        return df
    out = df.copy()
    out[date_col] = pd.to_datetime(out[date_col], errors="coerce")
    out = out.dropna(subset=[date_col])
    if out.empty:
        return out
    max_date = out[date_col].max().normalize()
    cutoff = max_date - pd.Timedelta(days=max(days - 1, 0))
    return out[out[date_col] >= cutoff].copy()


def download_df(df: pd.DataFrame, label: str, filename: str, key: str) -> None:
    if df is None or df.empty:
        return
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        label=label,
        data=csv_bytes,
        file_name=filename,
        mime="text/csv",
        key=key,
    )


def load_priority_client_map(csv_path: str) -> pd.DataFrame:
    if not csv_path or not os.path.exists(csv_path):
        return pd.DataFrame(columns=["clientid", "client_name"])

    try:
        raw = pd.read_csv(csv_path)
    except Exception:
        return pd.DataFrame(columns=["clientid", "client_name"])

    col_map = {str(c).strip().lower(): c for c in raw.columns}
    login_col = next(
        (col_map[k] for k in ["loginid", "login_id", "clientid", "client_id"] if k in col_map),
        None,
    )
    name_col = next(
        (col_map[k] for k in ["clientname", "client_name", "name"] if k in col_map),
        None,
    )

    if login_col is None:
        return pd.DataFrame(columns=["clientid", "client_name"])

    raw[login_col] = pd.to_numeric(raw[login_col], errors="coerce")
    raw = raw.dropna(subset=[login_col]).copy()
    raw["clientid"] = raw[login_col].astype(int)
    raw["client_name"] = (
        raw[name_col].astype(str).fillna("Unknown")
        if name_col is not None
        else raw["clientid"].astype(str)
    )
    raw["client_name"] = raw["client_name"].replace({"nan": "Unknown", "None": "Unknown"})
    return raw[["clientid", "client_name"]].drop_duplicates(subset=["clientid"])


def resolve_client_mapping_path(csv_path: str) -> str:
    if csv_path and os.path.exists(csv_path):
        return csv_path

    candidates = [
        "/Users/wet_bed/Downloads/clientalerts(Sheet1) (1).csv",
        "/Users/wet_bed/Downloads/clientalerts(Sheet1).csv",
        "/Users/wet_bed/Downloads/CT clients(in).csv",
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return csv_path


def attach_client_names(df: pd.DataFrame, client_map_df: pd.DataFrame, id_col: str = "clientid") -> pd.DataFrame:
    if df is None or df.empty or id_col not in df.columns:
        return df
    out = df.copy()
    if client_map_df is None or client_map_df.empty:
        out["client_name"] = out[id_col].astype(str)
    else:
        out = out.merge(
            client_map_df[["clientid", "client_name"]],
            left_on=id_col,
            right_on="clientid",
            how="left",
        )
        out = out.drop(columns=["clientid_y"], errors="ignore").rename(columns={"clientid_x": id_col})
        out["client_name"] = out["client_name"].fillna(out[id_col].astype(str))
    out["client_display"] = out["client_name"].astype(str) + " (" + out[id_col].astype(str) + ")"
    return out


def _mapped_client_ids(client_map_df: pd.DataFrame) -> set[int]:
    if client_map_df is None or client_map_df.empty or "clientid" not in client_map_df.columns:
        return set()
    ids = pd.to_numeric(client_map_df["clientid"], errors="coerce")
    ids = ids.dropna()
    if ids.empty:
        return set()
    return set(ids.astype(int).tolist())


def filter_to_mapped_clients(
    df: pd.DataFrame,
    client_map_df: pd.DataFrame,
    id_col: str = "clientid",
    allowed_client_ids: Optional[set[int]] = None,
) -> pd.DataFrame:
    if df is None or df.empty or id_col not in df.columns:
        return df
    mapped_ids = _mapped_client_ids(client_map_df)
    if not mapped_ids and not allowed_client_ids:
        return df
    out = df.copy()
    client_ids = pd.to_numeric(out[id_col], errors="coerce")
    mask = client_ids.notna()
    if mapped_ids:
        mask = mask & client_ids.isin(mapped_ids)
    if allowed_client_ids:
        mask = mask & client_ids.isin(list(allowed_client_ids))
    return out.loc[mask].copy()


def count_distinct_clients(
    df: pd.DataFrame,
    client_map_df: pd.DataFrame,
    id_col: str = "clientid",
    allowed_client_ids: Optional[set[int]] = None,
) -> int:
    if df is None or df.empty or id_col not in df.columns:
        return 0
    scoped = filter_to_mapped_clients(
        df,
        client_map_df,
        id_col=id_col,
        allowed_client_ids=allowed_client_ids,
    )
    if scoped is None or scoped.empty:
        return 0
    ids = pd.to_numeric(scoped[id_col], errors="coerce").dropna()
    return int(ids.astype(int).nunique()) if not ids.empty else 0


def init_section_flags() -> None:
    defaults = {
        "run_fleet": False,
        "run_algo": False,
        "run_modified": False,
        "run_validation": False,
        "run_reliability": False,
        "run_ops": False,
        "run_report": False,
        "run_revamp": False,
        "save_all_snapshots": False,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


with st.sidebar:
    st.header("Filters")
    today = date.today()
    default_start = date(today.year, 1, 1)
    c_date_1, c_date_2 = st.columns(2)
    start_date = c_date_1.date_input(
        "Start Date",
        value=default_start,
        max_value=today,
    )
    end_date = c_date_2.date_input(
        "End Date",
        value=today,
        min_value=default_start,
        max_value=today,
    )
    if start_date > end_date:
        st.warning("Start Date cannot be after End Date.")
        st.stop()
    days = max((end_date - start_date).days + 1, 1)

    alert_types = st.multiselect(
        "Alert Types",
        DEFAULT_ALERT_TYPES,
        default=DEFAULT_ALERT_TYPES,
        format_func=alert_label,
    )
    csv_path = st.text_input(
        "Client Mapping CSV Path (loginId -> clientname)",
        value="/Users/wet_bed/Downloads/clientalerts(Sheet1) (1).csv",
    )

    if not alert_types:
        st.warning("Select at least one alert type.")
        st.stop()

    dashboard_layout = st.radio(
        "Dashboard Layout",
        ["Report Flow", "Metrics Panels"],
        index=0,
        help="Switch quickly between report narrative and panel-based analytics.",
    )

    st.header("Data Controls")
    data_mode = st.radio(
        "Query Mode",
        ["Use Cached Snapshot", "Query Database Now"],
        index=0,
        help="Cached mode uses runtime + local disk snapshot cache until refreshed.",
    )
    use_local_snapshot = st.checkbox("Persist snapshot on disk", value=True)
    if st.button("Refresh Latest Data", use_container_width=True):
        clear_local_cache()
        st.success("Cache cleared. Next run will query latest data.")

    visible_panel_options = [
        "All Panels",
        "Fleet",
        "Algorithm",
        "Modified",
        "Validation",
        "Reliability",
        "Ops Analytics",
        "Report",
        "Revamp Lab",
    ]
    default_visible = "Report" if dashboard_layout == "Report Flow" else "All Panels"

    visible_panel = st.selectbox(
        "Visible Panel",
        visible_panel_options,
        index=visible_panel_options.index(default_visible),
    )

    st.header("Run Sections")
    init_section_flags()
    if st.button("Run Visible Panel", use_container_width=True):
        if visible_panel == "Fleet":
            st.session_state["run_fleet"] = True
        elif visible_panel == "Algorithm":
            st.session_state["run_algo"] = True
        elif visible_panel == "Modified":
            st.session_state["run_modified"] = True
        elif visible_panel == "Validation":
            st.session_state["run_validation"] = True
        elif visible_panel == "Reliability":
            st.session_state["run_reliability"] = True
        elif visible_panel == "Ops Analytics":
            st.session_state["run_ops"] = True
        elif visible_panel == "Report":
            st.session_state["run_report"] = True
        elif visible_panel == "Revamp Lab":
            st.session_state["run_revamp"] = True
        else:
            st.session_state["run_fleet"] = True
            st.session_state["run_algo"] = True
            st.session_state["run_modified"] = True
            st.session_state["run_validation"] = True
            st.session_state["run_reliability"] = True
            st.session_state["run_ops"] = True
            st.session_state["run_report"] = True
            st.session_state["run_revamp"] = True

    if st.button("Run Fleet", use_container_width=True):
        st.session_state["run_fleet"] = True
    if st.button("Run Algorithm", use_container_width=True):
        st.session_state["run_algo"] = True
    if st.button("Run Modified", use_container_width=True):
        st.session_state["run_modified"] = True
    if st.button("Run Validation", use_container_width=True):
        st.session_state["run_validation"] = True
    if st.button("Run Reliability", use_container_width=True):
        st.session_state["run_reliability"] = True
    if st.button("Run Ops Analytics", use_container_width=True):
        st.session_state["run_ops"] = True
    if st.button("Run Report", use_container_width=True):
        st.session_state["run_report"] = True
    if st.button("Run Revamp Lab", use_container_width=True):
        st.session_state["run_revamp"] = True

    c1, c2 = st.columns(2)
    if c1.button("Run All", use_container_width=True):
        st.session_state["run_fleet"] = True
        st.session_state["run_algo"] = True
        st.session_state["run_modified"] = True
        st.session_state["run_validation"] = True
        st.session_state["run_reliability"] = True
        st.session_state["run_ops"] = True
        st.session_state["run_report"] = True
        st.session_state["run_revamp"] = True
    if c2.button("Reset", use_container_width=True):
        st.session_state["run_fleet"] = False
        st.session_state["run_algo"] = False
        st.session_state["run_modified"] = False
        st.session_state["run_validation"] = False
        st.session_state["run_reliability"] = False
        st.session_state["run_ops"] = False
        st.session_state["run_report"] = False
        st.session_state["run_revamp"] = False
    if st.button("Save Snapshot (All Panels)", use_container_width=True):
        st.session_state["save_all_snapshots"] = True


resolved_csv_path = resolve_client_mapping_path(csv_path)
priority_map = load_priority_client_map(resolved_csv_path)
if priority_map.empty:
    priority_ids = list(PRIORITY_CLIENT_IDS)
    st.warning("Client mapping CSV could not be loaded. Falling back to built-in priority IDs.")
else:
    overlap = sorted(set(PRIORITY_CLIENT_IDS).intersection(set(priority_map["clientid"].tolist())))
    priority_ids = overlap if overlap else list(PRIORITY_CLIENT_IDS)
    if resolved_csv_path != csv_path:
        st.info(f"Using client mapping file: {resolved_csv_path}")
    st.caption(f"Client name mappings loaded: {len(priority_map)}")

client_map_df = priority_map[["clientid", "client_name"]].drop_duplicates() if not priority_map.empty else pd.DataFrame(
    columns=["clientid", "client_name"]
)
active_scope_df = pd.DataFrame(
    {
        "clientid": list(ACTIVE_CLIENT_SCOPE_MAP.keys()),
        "client_name": list(ACTIVE_CLIENT_SCOPE_MAP.values()),
    }
)
if client_map_df.empty:
    client_map_df = active_scope_df.copy()
else:
    client_map_df = (
        pd.concat([active_scope_df, client_map_df], ignore_index=True)
        .drop_duplicates(subset=["clientid"], keep="first")
        .reset_index(drop=True)
    )
active_client_scope_ids = set(ACTIVE_CLIENT_SCOPE_MAP.keys())
st.caption(f"Active Client Scope IDs loaded: {len(active_client_scope_ids)}")

force_db_query = data_mode == "Query Database Now"


def panel_visible(name: str) -> bool:
    return visible_panel == "All Panels" or visible_panel == name

log_step(
    "startup",
    "filters_ready",
    start_date=start_date,
    end_date=end_date,
    days=days,
    alert_types=len(alert_types),
    priority_ids=len(priority_ids),
    query_mode=data_mode,
    panel=visible_panel,
    layout=dashboard_layout,
)
st.caption(
    f"Layout: {dashboard_layout} | Global Date Range: {start_date} to {end_date} | Data Mode: {data_mode} | "
    f"Disk Snapshot: {'On' if use_local_snapshot else 'Off'} | Last DB Query: {_format_last_db_query_ts()}"
)


def load_core_data(
    start_date: date,
    end_date: date,
    alert_types: tuple[str, ...],
    priority_ids: tuple[int, ...],
    use_local_snapshot: bool,
    force_db_query: bool,
):
    engine = get_engine()
    requested_days = max((end_date - start_date).days + 1, 1)
    t0 = time.perf_counter()
    log_step(
        "core_loader",
        "start",
        start_date=start_date,
        end_date=end_date,
        days=requested_days,
        alert_types=len(alert_types),
        priority_ids=len(priority_ids),
    )

    def run_bundle(run_start: date, run_end: date):
        return fetch_dashboard_data(
            engine=engine,
            days=max((run_end - run_start).days + 1, 1),
            alert_types=list(alert_types),
            priority_only=False,
            priority_client_ids=list(priority_ids),
            start_date_ist=run_start,
            end_date_ist=run_end,
        )

    payload = {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "days": requested_days,
        "alert_types": list(alert_types),
        "priority_ids": list(priority_ids),
    }

    try:
        out = _fetch_with_cache(
            cache_name="core_loader",
            payload=payload,
            use_local_snapshot=use_local_snapshot,
            force_db_query=force_db_query,
            fetcher=lambda: run_bundle(start_date, end_date),
        )
        log_step(
            "core_loader",
            "done",
            start_date=start_date,
            end_date=end_date,
            days=requested_days,
            duration_sec=f"{time.perf_counter() - t0:.2f}",
        )
        return out, requested_days
    except Exception as exc:
        if requested_days > 2 and is_transient_db_error(exc):
            fallback_end = end_date
            fallback_start = max(start_date, end_date - timedelta(days=1))
            fallback_days = max((fallback_end - fallback_start).days + 1, 1)
            log_step(
                "core_loader",
                "fallback",
                from_start=start_date,
                from_end=end_date,
                to_start=fallback_start,
                to_end=fallback_end,
                reason="transient_db_error",
            )
            fallback_payload = dict(payload)
            fallback_payload["start_date"] = fallback_start.isoformat()
            fallback_payload["end_date"] = fallback_end.isoformat()
            fallback_payload["days"] = fallback_days
            out = _fetch_with_cache(
                cache_name="core_loader_fallback",
                payload=fallback_payload,
                use_local_snapshot=use_local_snapshot,
                force_db_query=force_db_query,
                fetcher=lambda: run_bundle(fallback_start, fallback_end),
            )
            log_step(
                "core_loader",
                "done",
                start_date=fallback_start,
                end_date=fallback_end,
                days=fallback_days,
                duration_sec=f"{time.perf_counter() - t0:.2f}",
            )
            return out, fallback_days
        raise


def load_modified_data(
    start_date: date,
    end_date: date,
    alert_types: tuple[str, ...],
    priority_ids: tuple[int, ...],
    use_local_snapshot: bool,
    force_db_query: bool,
):
    engine = get_engine()
    requested_days = max((end_date - start_date).days + 1, 1)
    t0 = time.perf_counter()
    log_step(
        "modified_loader",
        "start",
        start_date=start_date,
        end_date=end_date,
        days=requested_days,
        alert_types=len(alert_types),
        priority_ids=len(priority_ids),
    )

    def run_bundle(run_start: date, run_end: date):
        modified_weekly = fetch_modified_alerts_weekly(
            engine=engine,
            days=max((run_end - run_start).days + 1, 1),
            alert_types=list(alert_types),
            priority_client_ids=list(priority_ids),
            start_date_ist=run_start,
            end_date_ist=run_end,
        )
        modified_transitions = fetch_modified_alert_transitions(
            engine=engine,
            days=max((run_end - run_start).days + 1, 1),
            alert_types=list(alert_types),
            priority_client_ids=list(priority_ids),
            start_date_ist=run_start,
            end_date_ist=run_end,
        )
        return modified_weekly, modified_transitions

    payload = {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "days": requested_days,
        "alert_types": list(alert_types),
        "priority_ids": list(priority_ids),
    }

    try:
        out = _fetch_with_cache(
            cache_name="modified_loader",
            payload=payload,
            use_local_snapshot=use_local_snapshot,
            force_db_query=force_db_query,
            fetcher=lambda: run_bundle(start_date, end_date),
        )
        log_step(
            "modified_loader",
            "done",
            start_date=start_date,
            end_date=end_date,
            days=requested_days,
            duration_sec=f"{time.perf_counter() - t0:.2f}",
        )
        return (*out, requested_days)
    except Exception as exc:
        if requested_days > 2 and is_transient_db_error(exc):
            fallback_end = end_date
            fallback_start = max(start_date, end_date - timedelta(days=1))
            fallback_days = max((fallback_end - fallback_start).days + 1, 1)
            log_step(
                "modified_loader",
                "fallback",
                from_start=start_date,
                from_end=end_date,
                to_start=fallback_start,
                to_end=fallback_end,
                reason="transient_db_error",
            )
            fallback_payload = dict(payload)
            fallback_payload["start_date"] = fallback_start.isoformat()
            fallback_payload["end_date"] = fallback_end.isoformat()
            fallback_payload["days"] = fallback_days
            out = _fetch_with_cache(
                cache_name="modified_loader_fallback",
                payload=fallback_payload,
                use_local_snapshot=use_local_snapshot,
                force_db_query=force_db_query,
                fetcher=lambda: run_bundle(fallback_start, fallback_end),
            )
            log_step(
                "modified_loader",
                "done",
                start_date=fallback_start,
                end_date=fallback_end,
                days=fallback_days,
                duration_sec=f"{time.perf_counter() - t0:.2f}",
            )
            return (*out, fallback_days)
        raise


def load_modified_mapping_data(
    start_date: date,
    end_date: date,
    alert_types: tuple[str, ...],
    use_local_snapshot: bool,
    force_db_query: bool,
) -> pd.DataFrame:
    engine = get_engine()
    requested_days = max((end_date - start_date).days + 1, 1)
    payload = {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "days": requested_days,
        "alert_types": list(alert_types),
    }

    return _fetch_with_cache(
        cache_name="modified_mapping_loader",
        payload=payload,
        use_local_snapshot=use_local_snapshot,
        force_db_query=force_db_query,
        fetcher=lambda: fetch_modified_alert_mapping(
            engine=engine,
            days=requested_days,
            alert_types=list(alert_types),
            start_date_ist=start_date,
            end_date_ist=end_date,
        ),
    )


if st.session_state.get("save_all_snapshots", False):
    with st.spinner("Saving snapshots for all panels..."):
        load_core_data(
            start_date,
            end_date,
            tuple(alert_types),
            tuple(priority_ids),
            use_local_snapshot=True,
            force_db_query=True,
        )
        load_modified_data(
            start_date,
            end_date,
            tuple(alert_types),
            tuple(priority_ids),
            use_local_snapshot=True,
            force_db_query=True,
        )
        load_modified_mapping_data(
            start_date,
            end_date,
            tuple(alert_types),
            use_local_snapshot=True,
            force_db_query=True,
        )
    st.session_state["save_all_snapshots"] = False
    st.success(f"Snapshots saved for all panels. Last DB Query: {_format_last_db_query_ts()}")


# ---------------------------------
# 1) Fleet Overview
# ---------------------------------
if panel_visible("Fleet"):
    st.subheader("1) Fleet Overview (Adoption & Scale)")
    if not st.session_state["run_fleet"]:
        st.info("Click `Run Fleet` in sidebar to load this section.")
    else:
        log_step("fleet", "run_start", days=days)
        data, core_days = load_core_data(
            start_date,
            end_date,
            tuple(alert_types),
            tuple(priority_ids),
            use_local_snapshot=use_local_snapshot,
            force_db_query=force_db_query,
        )
        if core_days < days:
            st.warning(f"Fleet loaded with fallback window {core_days}d due to transient DB issue.")

        daily = data.daily_alerttype.copy()
        client_daily = data.daily_client.copy()
        overview = data.overview.copy()

        for frame in [daily, client_daily]:
            if "event_date_ist" in frame.columns:
                frame["event_date_ist"] = pd.to_datetime(frame["event_date_ist"], errors="coerce")

        if daily.empty:
            st.warning("No data for selected filters.")
        else:
            window_range = date_range_text(daily, "event_date_ist")
            st.caption(
                "Logic: Active Vehicles (Today)=distinct uniqueid seen today IST; "
                "Vehicles Reporting (24h)=distinct uniqueid with latest alert in last 24h IST; "
                "Active Clients=distinct mapped clientid in selected window "
                "(falls back to raw distinct clientid if mapping not available); "
                "Alerts/Vehicle/day avg=average over days of (generated_alerts_day / active_vehicles_day)."
            )
            st.caption(f"Date range used for window metrics: {window_range}")

            if not overview.empty:
                ov = overview.iloc[0]
                active_clients_window = count_distinct_clients(
                    client_daily,
                    client_map_df,
                    id_col="clientid",
                    allowed_client_ids=active_client_scope_ids,
                )
                if active_clients_window == 0:
                    active_clients_window = int(ov["clients_onboarded"] or 0)
                c1, c2, c3, c4, c5, c6 = st.columns(6)
                c1.metric("Active Vehicles (Today)", int(ov["active_vehicles_today"] or 0))
                c2.metric("Vehicles Reporting (24h)", int(ov["vehicles_reporting_24h"] or 0))
                c3.metric("Vehicles Generating Alerts", int(ov["vehicles_generating_alerts"] or 0))
                c4.metric("Active Clients", active_clients_window)
                c5.metric("Alerts Generated Today", int(ov["alerts_generated_today"] or 0))
                c6.metric(
                    "Alerts / Vehicle/day avg",
                    float(ov.get("alerts_per_vehicle_day_avg", ov.get("alerts_per_vehicle", 0.0)) or 0.0),
                )

            st.markdown("**Active Clients (Monthly Number)**")
            st.caption(
                "Logic: Distinct mapped active clients in each month within selected range "
                "(falls back to raw distinct clients if mapping not available)."
            )
            monthly_active_clients = filter_to_mapped_clients(
                client_daily.copy(),
                client_map_df,
                id_col="clientid",
                allowed_client_ids=active_client_scope_ids,
            )
            if monthly_active_clients.empty and not client_daily.empty:
                monthly_active_clients = client_daily.copy()
            if not monthly_active_clients.empty:
                monthly_active_clients["month_start_ist"] = monthly_active_clients["event_date_ist"].dt.to_period("M").dt.start_time
                monthly_active_clients = (
                    monthly_active_clients.groupby("month_start_ist", as_index=False)["clientid"].nunique()
                    .rename(columns={"clientid": "active_clients"})
                    .sort_values("month_start_ist")
                )
                monthly_active_clients = apply_date_filter(
                    monthly_active_clients,
                    "month_start_ist",
                    "active_clients_monthly",
                    "Active Clients Monthly",
                )
                st.caption(f"Date range: {date_range_text(monthly_active_clients, 'month_start_ist')}")
                if not monthly_active_clients.empty:
                    cols = st.columns(min(4, len(monthly_active_clients)))
                    for i, row in monthly_active_clients.reset_index(drop=True).iterrows():
                        cols[i % len(cols)].metric(
                            row["month_start_ist"].strftime("%b %Y"),
                            int(row["active_clients"]),
                        )
        log_step("fleet", "run_done", days=core_days, rows_daily=len(daily), rows_client=len(client_daily))


# ---------------------------------
# 2) Algorithm Performance
# ---------------------------------
if panel_visible("Algorithm"):
    st.subheader("2) Algorithm Performance")
    if not st.session_state["run_algo"]:
        st.info("Click `Run Algorithm` in sidebar to load this section.")
    else:
        log_step("algorithm", "run_start", days=days)
        data, core_days = load_core_data(
            start_date,
            end_date,
            tuple(alert_types),
            tuple(priority_ids),
            use_local_snapshot=use_local_snapshot,
            force_db_query=force_db_query,
        )
        if core_days < days:
            st.warning(f"Algorithm section loaded with fallback window {core_days}d due to transient DB issue.")

        daily = data.daily_alerttype.copy()
        daily_priority = data.daily_alerttype_priority.copy()

        for frame in [daily, daily_priority]:
            if "event_date_ist" in frame.columns:
                frame["event_date_ist"] = pd.to_datetime(frame["event_date_ist"], errors="coerce")
            if "manual_invalid_reason59_alerts" not in frame.columns:
                frame["manual_invalid_reason59_alerts"] = 0
            if "manual_false_alerts" not in frame.columns:
                frame["manual_false_alerts"] = 0

        if daily.empty:
            st.warning("No data for selected filters.")
        else:
            accuracy_metric_mode = st.radio(
                "Accuracy Basis",
                ["Ground Truth Accuracy (recommended, includes TN reason=59)", "Status Accuracy (proxy)"],
                horizontal=True,
                help="Ground truth uses TP+TN over TP+TN+FP, where TN is reason=59.",
            )
            show_accuracy_labels = st.checkbox(
                "Show accuracy values on trend charts",
                value=True,
                key="show_accuracy_labels",
            )
            st.caption(
                "Ground Truth Accuracy = (validated_true_alerts + reason59_alerts [TN]) / "
                "(validated_true_alerts + reason59_alerts + manual_false_alerts where reason != 59). "
                "Status Accuracy (proxy) = status_true_alerts / generated_alerts."
            )

            accuracy_view = st.selectbox(
                "View Type",
                ["Total Accuracy", "Alert/Algo-wise Accuracy"],
                index=0,
                key="accuracy_view_selector",
            )
            accuracy_algo_options = ["All selected alert types"] + sorted(
                daily["alerttype"].dropna().astype(str).unique().tolist()
            )
            accuracy_algo_filter = st.selectbox(
                "Alert/Algo Filter",
                accuracy_algo_options,
                index=0,
                key="accuracy_algo_filter",
            )

            def filter_accuracy_algo(df: pd.DataFrame) -> pd.DataFrame:
                if (
                    df.empty
                    or "alerttype" not in df.columns
                    or accuracy_algo_filter == "All selected alert types"
                ):
                    return df
                return df[df["alerttype"] == accuracy_algo_filter].copy()

            def compute_total_accuracy(df: pd.DataFrame) -> pd.DataFrame:
                if df.empty:
                    return pd.DataFrame()
                out = df.groupby("event_date_ist", as_index=False)[
                    [
                        "validated_true_alerts",
                        "manual_false_alerts",
                        "manual_invalid_reason59_alerts",
                        "status_true_alerts",
                        "generated_alerts",
                    ]
                ].sum()
                out["model_evaluable_alerts"] = (
                    out["validated_true_alerts"]
                    + out["manual_false_alerts"]
                    + out["manual_invalid_reason59_alerts"]
                )
                out["accuracy_ground_truth"] = safe_ratio(
                    out["validated_true_alerts"] + out["manual_invalid_reason59_alerts"],
                    out["model_evaluable_alerts"],
                )
                out["accuracy_status"] = safe_ratio(out["status_true_alerts"], out["generated_alerts"])
                out["model_evaluable_coverage"] = safe_ratio(out["model_evaluable_alerts"], out["generated_alerts"])
                return out

            def current_accuracy_col() -> tuple[str, str]:
                if accuracy_metric_mode == "Ground Truth Accuracy (recommended, includes TN reason=59)":
                    return "accuracy_ground_truth", "Ground Truth Accuracy (TP+TN)"
                return "accuracy_status", "Status Accuracy (Proxy)"

            tab_trend, tab_snapshot, tab_table = st.tabs(["Trend", "Snapshot", "Table"])

            with tab_trend:
                if accuracy_view == "Total Accuracy":
                    all_acc_input = apply_date_filter(daily, "event_date_ist", "acc_total_all", "Total Accuracy - All")
                    pr_acc_input = apply_date_filter(
                        daily_priority,
                        "event_date_ist",
                        "acc_total_pr",
                        "Total Accuracy - Priority",
                    )
                    all_acc_input = filter_accuracy_algo(all_acc_input)
                    pr_acc_input = filter_accuracy_algo(pr_acc_input)

                    all_acc = compute_total_accuracy(all_acc_input)
                    pr_acc = compute_total_accuracy(pr_acc_input)
                    accuracy_col, accuracy_label = current_accuracy_col()

                    c1, c2 = st.columns(2)
                    with c1:
                        st.caption(f"Date range: {date_range_text(all_acc_input, 'event_date_ist')}")
                        if all_acc.empty:
                            st.info("No all-client points in selected range.")
                        else:
                            all_plot = all_acc.copy()
                            if show_accuracy_labels:
                                all_plot["accuracy_label"] = (all_plot[accuracy_col] * 100).map(lambda v: f"{v:.1f}%")
                            all_fig = px.line(
                                all_plot,
                                x="event_date_ist",
                                y=accuracy_col,
                                title=f"Total {accuracy_label} - All Clients",
                                markers=True,
                                text="accuracy_label" if show_accuracy_labels else None,
                            ).update_yaxes(range=[0, 1])
                            if show_accuracy_labels:
                                all_fig.update_traces(textposition="top center")
                            show_plotly(
                                all_fig,
                                use_container_width=True,
                            )
                    with c2:
                        st.caption(f"Date range: {date_range_text(pr_acc_input, 'event_date_ist')}")
                        if pr_acc.empty:
                            st.info("No priority-client points in selected range.")
                        else:
                            pr_plot = pr_acc.copy()
                            if show_accuracy_labels:
                                pr_plot["accuracy_label"] = (pr_plot[accuracy_col] * 100).map(lambda v: f"{v:.1f}%")
                            pr_fig = px.line(
                                pr_plot,
                                x="event_date_ist",
                                y=accuracy_col,
                                title=f"Total {accuracy_label} - Priority Clients",
                                markers=True,
                                text="accuracy_label" if show_accuracy_labels else None,
                            ).update_yaxes(range=[0, 1])
                            if show_accuracy_labels:
                                pr_fig.update_traces(textposition="top center")
                            show_plotly(
                                pr_fig,
                                use_container_width=True,
                            )
                    if accuracy_metric_mode == "Ground Truth Accuracy (recommended, includes TN reason=59)":
                        show_plotly(
                            px.line(
                                all_acc,
                                x="event_date_ist",
                                y="model_evaluable_coverage",
                                title="Model Evaluable Coverage (All Clients)",
                                markers=True,
                            ).update_yaxes(range=[0, 1]),
                            use_container_width=True,
                        )
                else:
                    all_by_type_input = apply_date_filter(
                        daily,
                        "event_date_ist",
                        "acc_type_all",
                        "Alert-wise Accuracy - All",
                    )
                    pr_by_type_input = apply_date_filter(
                        daily_priority,
                        "event_date_ist",
                        "acc_type_pr",
                        "Alert-wise Accuracy - Priority",
                    )
                    all_by_type_input = filter_accuracy_algo(all_by_type_input)
                    pr_by_type_input = filter_accuracy_algo(pr_by_type_input)
                    accuracy_col, accuracy_label = current_accuracy_col()
                    if accuracy_metric_mode == "Ground Truth Accuracy (recommended, includes TN reason=59)":
                        all_by_type_input = all_by_type_input.copy()
                        pr_by_type_input = pr_by_type_input.copy()
                        all_by_type_input["accuracy_ground_truth"] = safe_ratio(
                            all_by_type_input["validated_true_alerts"] + all_by_type_input["manual_invalid_reason59_alerts"],
                            all_by_type_input["validated_true_alerts"]
                            + all_by_type_input["manual_invalid_reason59_alerts"]
                            + all_by_type_input["manual_false_alerts"],
                        )
                        pr_by_type_input["accuracy_ground_truth"] = safe_ratio(
                            pr_by_type_input["validated_true_alerts"] + pr_by_type_input["manual_invalid_reason59_alerts"],
                            pr_by_type_input["validated_true_alerts"]
                            + pr_by_type_input["manual_invalid_reason59_alerts"]
                            + pr_by_type_input["manual_false_alerts"],
                        )
                    else:
                        all_by_type_input = all_by_type_input.copy()
                        pr_by_type_input = pr_by_type_input.copy()
                        if "accuracy_status" not in all_by_type_input.columns:
                            if "status_true_rate" in all_by_type_input.columns:
                                all_by_type_input["accuracy_status"] = all_by_type_input["status_true_rate"]
                            else:
                                all_by_type_input["accuracy_status"] = safe_ratio(
                                    all_by_type_input.get("status_true_alerts", 0),
                                    all_by_type_input.get("generated_alerts", 0),
                                )
                        if "accuracy_status" not in pr_by_type_input.columns:
                            if "status_true_rate" in pr_by_type_input.columns:
                                pr_by_type_input["accuracy_status"] = pr_by_type_input["status_true_rate"]
                            else:
                                pr_by_type_input["accuracy_status"] = safe_ratio(
                                    pr_by_type_input.get("status_true_alerts", 0),
                                    pr_by_type_input.get("generated_alerts", 0),
                                )
                    st.caption(
                        f"All date range: {date_range_text(all_by_type_input, 'event_date_ist')} | "
                        f"Priority date range: {date_range_text(pr_by_type_input, 'event_date_ist')}"
                    )
                    algo_list = [
                        a
                        for a in sorted(
                            set(all_by_type_input.get("alerttype", pd.Series(dtype=str)).dropna().tolist())
                            | set(pr_by_type_input.get("alerttype", pd.Series(dtype=str)).dropna().tolist())
                        )
                    ]
                    if not algo_list:
                        st.info("No alert-wise points for selected filters.")
                    else:
                        for algo in algo_list:
                            st.markdown(f"**{algo}**")
                            c1, c2 = st.columns(2)
                            with c1:
                                all_algo = all_by_type_input[all_by_type_input["alerttype"] == algo].copy()
                                if all_algo.empty:
                                    st.info("No all-client points.")
                                else:
                                    if show_accuracy_labels:
                                        all_algo["accuracy_label"] = (all_algo[accuracy_col] * 100).map(lambda v: f"{v:.1f}%")
                                    fig_all_algo = px.line(
                                        all_algo,
                                        x="event_date_ist",
                                        y=accuracy_col,
                                        title=f"{algo} - All Clients",
                                        markers=True,
                                        text="accuracy_label" if show_accuracy_labels else None,
                                    ).update_yaxes(range=[0, 1])
                                    if show_accuracy_labels:
                                        fig_all_algo.update_traces(textposition="top center")
                                    show_plotly(fig_all_algo, use_container_width=True)
                            with c2:
                                pr_algo = pr_by_type_input[pr_by_type_input["alerttype"] == algo].copy()
                                if pr_algo.empty:
                                    st.info("No priority-client points.")
                                else:
                                    if show_accuracy_labels:
                                        pr_algo["accuracy_label"] = (pr_algo[accuracy_col] * 100).map(lambda v: f"{v:.1f}%")
                                    fig_pr_algo = px.line(
                                        pr_algo,
                                        x="event_date_ist",
                                        y=accuracy_col,
                                        title=f"{algo} - Priority Clients",
                                        markers=True,
                                        text="accuracy_label" if show_accuracy_labels else None,
                                    ).update_yaxes(range=[0, 1])
                                    if show_accuracy_labels:
                                        fig_pr_algo.update_traces(textposition="top center")
                                    show_plotly(fig_pr_algo, use_container_width=True)

            with tab_snapshot:
                snapshot_window = st.selectbox(
                    "Snapshot Horizon",
                    ["7d", "14d"],
                    index=0,
                    key="snapshot_horizon",
                )
                snapshot_days = int(snapshot_window.replace("d", ""))

                all_snapshot_src = latest_days(daily, "event_date_ist", snapshot_days)
                priority_snapshot_src = latest_days(daily_priority, "event_date_ist", snapshot_days)

                def build_snapshot(df: pd.DataFrame) -> pd.DataFrame:
                    if df.empty:
                        return pd.DataFrame()
                    out = df.groupby("alerttype", as_index=False)[
                        [
                            "validated_true_alerts",
                            "manual_false_alerts",
                            "manual_invalid_reason59_alerts",
                            "status_true_alerts",
                            "generated_alerts",
                        ]
                    ].sum()
                    out["accuracy_ground_truth"] = safe_ratio(
                        out["validated_true_alerts"] + out["manual_invalid_reason59_alerts"],
                        out["validated_true_alerts"]
                        + out["manual_invalid_reason59_alerts"]
                        + out["manual_false_alerts"],
                    )
                    out["accuracy_status"] = safe_ratio(out["status_true_alerts"], out["generated_alerts"])
                    accuracy_col, _ = current_accuracy_col()
                    out = out.dropna(subset=[accuracy_col])
                    out["accuracy_text"] = out.apply(
                        lambda r: (
                            f"{r['alerttype']}: {(r[accuracy_col] * 100):.2f}% "
                            f"({int(r['validated_true_alerts'] + r['manual_invalid_reason59_alerts'])}/"
                            f"{int(r['validated_true_alerts'] + r['manual_invalid_reason59_alerts'] + r['manual_false_alerts'])})"
                            if accuracy_metric_mode == "Ground Truth Accuracy (recommended, includes TN reason=59)"
                            else f"{r['alerttype']}: {(r[accuracy_col] * 100):.2f}% ({int(r['status_true_alerts'])}/{int(r['generated_alerts'])})"
                        ),
                        axis=1,
                    )
                    return out

                def align_snapshot_order(
                    all_df: pd.DataFrame,
                    priority_df: pd.DataFrame,
                    preferred_order: list[str],
                ) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
                    union_alerts = list(
                        pd.Index(all_df.get("alerttype", pd.Series(dtype=str))).union(
                            pd.Index(priority_df.get("alerttype", pd.Series(dtype=str)))
                        )
                    )
                    ordered = [a for a in preferred_order if a in union_alerts]
                    ordered += [a for a in union_alerts if a not in ordered]

                    def _order(df: pd.DataFrame) -> pd.DataFrame:
                        if df.empty:
                            return df
                        out = df.copy()
                        out["alerttype"] = pd.Categorical(out["alerttype"], categories=ordered, ordered=True)
                        return out.sort_values("alerttype")

                    return _order(all_df), _order(priority_df), ordered

                all_snapshot = build_snapshot(all_snapshot_src)
                priority_snapshot = build_snapshot(priority_snapshot_src)
                all_snapshot, priority_snapshot, snapshot_order = align_snapshot_order(
                    all_snapshot,
                    priority_snapshot,
                    list(alert_types),
                )
                accuracy_col, accuracy_label = current_accuracy_col()

                c1, c2 = st.columns(2)
                with c1:
                    st.caption(f"All Clients | Date range: {date_range_text(all_snapshot_src, 'event_date_ist')}")
                    if all_snapshot.empty:
                        st.info("No snapshot data for all clients.")
                    else:
                        all_fig = px.bar(
                            all_snapshot,
                            x=accuracy_col,
                            y="alerttype",
                            orientation="h",
                            text="accuracy_text",
                            title=f"All Clients: Per-Alert {accuracy_label} Snapshot",
                            category_orders={"alerttype": snapshot_order},
                        ).update_xaxes(range=[0, 1])
                        all_fig.update_yaxes(categoryorder="array", categoryarray=snapshot_order)
                        show_plotly(all_fig, use_container_width=True)
                with c2:
                    st.caption(
                        f"Priority Clients | Date range: {date_range_text(priority_snapshot_src, 'event_date_ist')}"
                    )
                    if priority_snapshot.empty:
                        st.info("No snapshot data for priority clients.")
                    else:
                        priority_fig = px.bar(
                            priority_snapshot,
                            x=accuracy_col,
                            y="alerttype",
                            orientation="h",
                            text="accuracy_text",
                            title=f"Priority Clients: Per-Alert {accuracy_label} Snapshot",
                            category_orders={"alerttype": snapshot_order},
                        ).update_xaxes(range=[0, 1])
                        priority_fig.update_yaxes(categoryorder="array", categoryarray=snapshot_order)
                        show_plotly(priority_fig, use_container_width=True)

            with tab_table:
                accuracy_col, accuracy_label = current_accuracy_col()
                def build_table(src: pd.DataFrame) -> pd.DataFrame:
                    out = src.groupby("alerttype", as_index=False)[
                        [
                            "validated_true_alerts",
                            "manual_false_alerts",
                            "manual_invalid_reason59_alerts",
                            "status_true_alerts",
                            "generated_alerts",
                        ]
                    ].sum()
                    out["accuracy_ground_truth"] = safe_ratio(
                        out["validated_true_alerts"] + out["manual_invalid_reason59_alerts"],
                        out["validated_true_alerts"] + out["manual_invalid_reason59_alerts"] + out["manual_false_alerts"],
                    )
                    out["accuracy_status"] = safe_ratio(out["status_true_alerts"], out["generated_alerts"])
                    return out.sort_values("alerttype")

                tbl_all = build_table(daily)
                tbl_priority = build_table(daily_priority)
                st.caption(f"Table metric: {accuracy_label}")
                c1, c2 = st.columns(2)
                with c1:
                    st.markdown("**All Clients**")
                    st.dataframe(
                        tbl_all[
                            [
                                "alerttype",
                                "generated_alerts",
                                "validated_true_alerts",
                                "manual_false_alerts",
                                "manual_invalid_reason59_alerts",
                                "accuracy_ground_truth",
                                "accuracy_status",
                            ]
                        ],
                        use_container_width=True,
                    )
                with c2:
                    st.markdown("**Priority Clients**")
                    st.dataframe(
                        tbl_priority[
                            [
                                "alerttype",
                                "generated_alerts",
                                "validated_true_alerts",
                                "manual_false_alerts",
                                "manual_invalid_reason59_alerts",
                                "accuracy_ground_truth",
                                "accuracy_status",
                            ]
                        ],
                        use_container_width=True,
                    )

        log_step(
            "algorithm",
            "run_done",
            days=core_days,
            rows_all=len(daily),
            rows_priority=len(daily_priority),
        )


# ---------------------------------
# 3) Modified Alerts
# ---------------------------------
if panel_visible("Modified"):
    st.subheader("3) Modified Alerts")
    if not st.session_state["run_modified"]:
        st.info("Click `Run Modified` in sidebar to load this section.")
    else:
        log_step("modified", "run_start", days=days)
        modified_weekly, modified_transitions, modified_days = load_modified_data(
            start_date,
            end_date,
            tuple(alert_types),
            tuple(priority_ids),
            use_local_snapshot=use_local_snapshot,
            force_db_query=force_db_query,
        )
        if modified_days < days:
            st.warning(f"Modified section loaded with fallback window {modified_days}d due to transient DB issue.")

        st.caption(
            "Logic: Weekly modified count comes from modified_vt_alerts_table using modified_at/created_at/alarm_time; "
            "transition count groups old_alert_type -> new_alert_type."
        )

        if not modified_weekly.empty:
            modified_weekly["week_start_ist"] = pd.to_datetime(modified_weekly["week_start_ist"], errors="coerce")
            modified_input = apply_date_filter(
                modified_weekly,
                "week_start_ist",
                "modified_weekly",
                "Modified Alerts Weekly",
            )
            st.caption(f"Date range: {date_range_text(modified_input, 'week_start_ist')}")
            if not modified_input.empty:
                show_plotly(
                    px.line(
                        modified_input,
                        x="week_start_ist",
                        y=["modified_alerts", "modified_alerts_priority"],
                        title="Alerts Modified Weekly (All vs Priority)",
                        markers=True,
                    ),
                    use_container_width=True,
                )

        if not modified_transitions.empty:
            modified_transitions["week_start_ist"] = pd.to_datetime(
                modified_transitions["week_start_ist"], errors="coerce"
            )
            trans_input = apply_date_filter(
                modified_transitions,
                "week_start_ist",
                "modified_transitions",
                "Modified Transitions",
            )
            st.caption(f"Date range: {date_range_text(trans_input, 'week_start_ist')}")
            if not trans_input.empty:
                trans_agg = (
                    trans_input.groupby(["old_alert_type", "new_alert_type"], as_index=False)[
                        ["transition_count", "transition_count_priority"]
                    ]
                    .sum()
                    .sort_values("transition_count", ascending=False)
                )
                trans_top = trans_agg.head(20).copy()
                trans_top["transition_label"] = (
                    trans_top["old_alert_type"] + " -> " + trans_top["new_alert_type"]
                )
                show_plotly(
                    px.bar(
                        trans_top.sort_values("transition_count", ascending=True),
                        x="transition_count",
                        y="transition_label",
                        orientation="h",
                        title="Top Old Alert Type -> New Alert Type Transitions",
                    ),
                    use_container_width=True,
                )
                st.dataframe(
                    trans_agg.rename(
                        columns={
                            "transition_count": "count_all",
                            "transition_count_priority": "count_priority",
                        }
                    ),
                    use_container_width=True,
                )
        log_step(
            "modified",
            "run_done",
            days=modified_days,
            rows_weekly=len(modified_weekly),
            rows_transitions=len(modified_transitions),
        )


# ---------------------------------
# 4) Validation Coverage
# ---------------------------------
if panel_visible("Validation"):
    st.subheader("4) Validation Coverage")
    if not st.session_state["run_validation"]:
        st.info("Click `Run Validation` in sidebar to load this section.")
    else:
        log_step("validation", "run_start", days=days)
        data, core_days = load_core_data(
            start_date,
            end_date,
            tuple(alert_types),
            tuple(priority_ids),
            use_local_snapshot=use_local_snapshot,
            force_db_query=force_db_query,
        )
        if core_days < days:
            st.warning(f"Validation section loaded with fallback window {core_days}d due to transient DB issue.")

        daily = data.daily_alerttype.copy()
        daily_priority = data.daily_alerttype_priority.copy()
        facts_all = data.facts.copy()
        for frame in [daily, daily_priority]:
            if "event_date_ist" in frame.columns:
                frame["event_date_ist"] = pd.to_datetime(frame["event_date_ist"], errors="coerce")
        if "event_date_ist" in facts_all.columns:
            facts_all["event_date_ist"] = pd.to_datetime(facts_all["event_date_ist"], errors="coerce")
        for col in ["is_validated", "is_manual_false", "is_reason59"]:
            if col in facts_all.columns:
                facts_all[col] = pd.to_numeric(facts_all[col], errors="coerce").fillna(0).astype(int)
            else:
                facts_all[col] = 0
        if "clientid" in facts_all.columns:
            facts_priority = facts_all[facts_all["clientid"].isin(priority_ids)].copy()
        else:
            facts_priority = facts_all.iloc[0:0].copy()
        facts_all["reviewed_any"] = (
            (facts_all["is_validated"] + facts_all["is_manual_false"] + facts_all["is_reason59"]) > 0
        ).astype(int)
        facts_priority["reviewed_any"] = (
            (facts_priority["is_validated"] + facts_priority["is_manual_false"] + facts_priority["is_reason59"]) > 0
        ).astype(int)

        st.caption(
            "Logic: weekly validation rate (full) = reviewed alerts / generated alerts, where reviewed alerts are "
            "union of validated_vt_alerts and false_safety_alerts_vt at alarm level. "
            "Also shown: label-only validation rate = validated_vt_alerts / generated_alerts. "
            "Priority summary = deleted alerts per alert_type out of generated alerts, "
            "where deleted means false_safety_alerts_vt reason != 59."
        )

        val_input = apply_date_filter(facts_all, "event_date_ist", "val_weekly", "Validation Weekly")
        if not val_input.empty:
            val_input = val_input.copy()
            val_input["week_start_ist"] = val_input["event_date_ist"].dt.to_period("W").dt.start_time
            val_week = (
                val_input.groupby("week_start_ist", as_index=False)
                .agg(
                    generated_alerts=("alarmid", "count"),
                    validated_alerts_label_only=("is_validated", "sum"),
                    validated_alerts_full=("reviewed_any", "sum"),
                )
                .sort_values("week_start_ist")
            )
            val_week["validation_rate_label_only"] = safe_ratio(
                val_week["validated_alerts_label_only"], val_week["generated_alerts"]
            )
            val_week["validation_rate_full"] = safe_ratio(
                val_week["validated_alerts_full"], val_week["generated_alerts"]
            )

            st.caption(f"Date range: {date_range_text(val_input, 'event_date_ist')}")
            show_plotly(
                px.line(
                    val_week,
                    x="week_start_ist",
                    y=["validation_rate_full", "validation_rate_label_only"],
                    title="Validation Rate by Week (Full vs Label-only)",
                    markers=True,
                ).update_yaxes(range=[0, 1]),
                use_container_width=True,
            )

            all_backlog = int(val_week["generated_alerts"].sum() - val_week["validated_alerts_full"].sum())

            pr_daily_for_range = apply_date_filter(
                facts_priority,
                "event_date_ist",
                "val_pr_backlog",
                "Priority Backlog Date Range",
            )
            priority_backlog = int(
                int(pr_daily_for_range["alarmid"].count()) - int(pr_daily_for_range["reviewed_any"].sum())
            ) if not pr_daily_for_range.empty else 0

            avg_validations_per_day_priority = (
                float(
                    pr_daily_for_range.groupby("event_date_ist", as_index=False)["reviewed_any"]
                    .sum()["reviewed_any"]
                    .mean()
                )
                if not pr_daily_for_range.empty
                else 0.0
            )

            c1, c2, c3 = st.columns(3)
            c1.metric("Pending Backlog - All Clients", all_backlog)
            c2.metric("Pending Backlog - Priority Clients", priority_backlog)
            c3.metric("Avg Reviewed Alerts/Day - Priority", round(avg_validations_per_day_priority, 2))
            st.caption(
                "Date ranges: "
                f"All backlog (full reviewed) = {date_range_text(val_input, 'event_date_ist')} | "
                f"Priority backlog + avg reviewed/day = {date_range_text(pr_daily_for_range, 'event_date_ist')}"
            )

        deleted_basis = st.selectbox(
            "Deleted Alert Basis (Priority Summary)",
            ["Deleted (reason != 59)", "Reason 59 only"],
            index=0,
        )

        priority_algo_input = apply_date_filter(
            daily_priority,
            "event_date_ist",
            "priority_algo_val",
            "Priority Validation by Alert Type",
        )
        if not priority_algo_input.empty:
            pr_algo = priority_algo_input.groupby("alerttype", as_index=False)[
                ["manual_false_alerts", "manual_invalid_reason59_alerts", "generated_alerts"]
            ].sum()

            deleted_col = (
                "manual_invalid_reason59_alerts"
                if deleted_basis == "Reason 59 only"
                else "manual_false_alerts"
            )
            deleted_label = (
                "Reason 59 deleted"
                if deleted_basis == "Reason 59 only"
                else "Manual deleted"
            )

            pr_algo["deleted_rate"] = safe_ratio(pr_algo[deleted_col], pr_algo["generated_alerts"])
            pr_algo["summary"] = pr_algo.apply(
                lambda r: f"{int(r[deleted_col])} deleted out of {int(r['generated_alerts'])} ({(r['deleted_rate'] * 100):.2f}%)",
                axis=1,
            )

            st.caption(f"Date range: {date_range_text(priority_algo_input, 'event_date_ist')}")
            show_plotly(
                px.bar(
                    pr_algo.sort_values("deleted_rate", ascending=True),
                    x="deleted_rate",
                    y="alerttype",
                    orientation="h",
                    text="summary",
                    title=f"Priority Clients: {deleted_label} by Alert Type",
                ).update_xaxes(range=[0, 1]),
                use_container_width=True,
            )

            st.dataframe(
                pr_algo[["alerttype", deleted_col, "generated_alerts", "deleted_rate", "summary"]]
                .rename(columns={deleted_col: "deleted_alerts"})
                .sort_values("deleted_rate", ascending=False),
                use_container_width=True,
            )
        log_step(
            "validation",
            "run_done",
            days=core_days,
            rows_all=len(daily),
            rows_priority=len(daily_priority),
        )


# ---------------------------------
# 5) Data Reliability
# ---------------------------------
if panel_visible("Reliability"):
    st.subheader("5) Data Reliability (System Health)")
    if not st.session_state["run_reliability"]:
        st.info("Click `Run Reliability` in sidebar to load this section.")
    else:
        log_step("reliability", "run_start", days=days)
        data, core_days = load_core_data(
            start_date,
            end_date,
            tuple(alert_types),
            tuple(priority_ids),
            use_local_snapshot=use_local_snapshot,
            force_db_query=force_db_query,
        )
        if core_days < days:
            st.warning(
                f"Reliability section loaded with fallback window {core_days}d due to transient DB issue."
            )

        reliability = data.reliability_daily.copy()
        if "event_date_ist" in reliability.columns:
            reliability["event_date_ist"] = pd.to_datetime(reliability["event_date_ist"], errors="coerce")

        st.caption(
            "Logic: vod_availability_rate=alerts_with_video/generated_alerts; "
            "missing_video_rate=1-vod_availability_rate; "
            "alerts_without_gps_rate=alerts_without_gps/generated_alerts; "
            "alerts_without_speed_rate=alerts_without_speed/generated_alerts."
        )

        reliability_input = apply_date_filter(reliability, "event_date_ist", "reliability_rates", "Reliability Rates")
        if not reliability_input.empty:
            st.caption(f"Date range: {date_range_text(reliability_input, 'event_date_ist')}")
            show_plotly(
                px.line(
                    reliability_input,
                    x="event_date_ist",
                    y=[
                        "vod_availability_rate",
                        "missing_video_rate",
                        "alerts_without_gps_rate",
                        "alerts_without_speed_rate",
                    ],
                    title="Reliability Rates Trend",
                    markers=True,
                ).update_yaxes(range=[0, 1]),
                use_container_width=True,
            )

        log_step(
            "reliability",
            "run_done",
            core_days=core_days,
            rows_reliability=len(reliability),
        )


# ---------------------------------
# 6) Ops Analytics
# ---------------------------------
if panel_visible("Ops Analytics"):
    st.subheader("6) Client / Hardware / Alert Analytics")
    if not st.session_state["run_ops"]:
        st.info("Click `Run Ops Analytics` in sidebar to load this section.")
    else:
        log_step("ops_analytics", "run_start", days=days)
        data, core_days = load_core_data(
            start_date,
            end_date,
            tuple(alert_types),
            tuple(priority_ids),
            use_local_snapshot=use_local_snapshot,
            force_db_query=force_db_query,
        )
        if core_days < days:
            st.warning(f"Ops analytics loaded with fallback window {core_days}d due to transient DB issue.")

        facts = data.facts.copy()
        if facts.empty:
            st.warning("No data for selected filters.")
        else:
            facts["event_date_ist"] = pd.to_datetime(facts["event_date_ist"], errors="coerce")
            facts = facts.dropna(subset=["event_date_ist"]).copy()
            facts["reviewed_any"] = (
                (
                    pd.to_numeric(facts["is_validated"], errors="coerce").fillna(0).astype(int)
                    + pd.to_numeric(facts["is_manual_false"], errors="coerce").fillna(0).astype(int)
                    + pd.to_numeric(facts["is_reason59"], errors="coerce").fillna(0).astype(int)
                )
                > 0
            ).astype(int)
            facts["hardware_issue_any"] = (
                (
                    pd.to_numeric(facts["is_missing_video"], errors="coerce").fillna(0).astype(int)
                    + pd.to_numeric(facts["is_missing_gps"], errors="coerce").fillna(0).astype(int)
                    + pd.to_numeric(facts["is_missing_speed"], errors="coerce").fillna(0).astype(int)
                )
                > 0
            ).astype(int)

            tab_client, tab_hardware, tab_alert = st.tabs(
                ["Client Level", "Hardware Level", "Alert Level"]
            )

            with tab_client:
                st.caption(
                    "Logic: client counts and vehicles are distinct IDs in selected date range. "
                    "Validation rate (full) = reviewed_any/generated where reviewed_any includes validated_vt_alerts + false_safety flags."
                )
                client_input = apply_date_filter(
                    facts,
                    "event_date_ist",
                    "ops_client",
                    "Client Analytics",
                )
                st.caption(f"Date range: {date_range_text(client_input, 'event_date_ist')}")
                if not client_input.empty:
                    client_count = count_distinct_clients(
                        client_input,
                        client_map_df,
                        id_col="clientid",
                        allowed_client_ids=active_client_scope_ids,
                    )
                    if client_count == 0:
                        client_count = int(client_input["clientid"].nunique())
                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("Clients", client_count)
                    c2.metric("Active Vehicles", int(client_input["uniqueid"].nunique()))
                    c3.metric("Generated Alerts", int(len(client_input)))
                    c4.metric(
                        "Avg Active Vehicles / Client",
                        round(
                            client_input["uniqueid"].nunique()
                            / max(client_count, 1),
                            2,
                        ),
                    )

                    client_summary = (
                        client_input.groupby("clientid", as_index=False)
                        .agg(
                            active_vehicles=("uniqueid", "nunique"),
                            generated_alerts=("alarmid", "count"),
                            validated_alerts=("is_validated", "sum"),
                            validated_true_alerts=("is_validated_true", "sum"),
                            validated_false_alerts=("is_validated_false", "sum"),
                            manual_false_alerts=("is_manual_false", "sum"),
                            reason59_alerts=("is_reason59", "sum"),
                            reviewed_alerts=("reviewed_any", "sum"),
                        )
                        .sort_values("generated_alerts", ascending=False)
                    )
                    client_summary["validation_rate_label_only"] = safe_ratio(
                        client_summary["validated_alerts"], client_summary["generated_alerts"]
                    )
                    client_summary["validation_rate_full"] = safe_ratio(
                        client_summary["reviewed_alerts"], client_summary["generated_alerts"]
                    )
                    client_summary["accuracy_ground_truth"] = safe_ratio(
                        client_summary["validated_true_alerts"] + client_summary["reason59_alerts"],
                        client_summary["validated_true_alerts"]
                        + client_summary["reason59_alerts"]
                        + client_summary["manual_false_alerts"],
                    )
                    client_summary["alerts_per_active_vehicle"] = safe_ratio(
                        client_summary["generated_alerts"],
                        client_summary["active_vehicles"],
                    )
                    client_summary = attach_client_names(client_summary, client_map_df, id_col="clientid")

                    top_clients = client_summary.head(20).copy()
                    fig_clients = px.bar(
                        top_clients.sort_values("generated_alerts", ascending=True),
                        x="generated_alerts",
                        y="client_display",
                        orientation="h",
                        title="Top Clients by Generated Alerts",
                    )
                    show_plotly(fig_clients, use_container_width=True)
                    st.dataframe(client_summary, use_container_width=True)
                    download_df(
                        client_summary,
                        "Download Client Analytics CSV",
                        "client_level_analytics.csv",
                        "download_client_analytics_csv",
                    )

            with tab_hardware:
                st.caption(
                    "Logic: dash-cam hardware issue alert (proxy) = missing video OR missing GPS OR missing speed. "
                    "Dash-cam health score = 1 - (hardware_issue_alerts/generated_alerts)."
                )
                hw_input = apply_date_filter(
                    facts,
                    "event_date_ist",
                    "ops_hardware",
                    "Hardware Analytics",
                )
                st.caption(f"Date range: {date_range_text(hw_input, 'event_date_ist')}")
                if not hw_input.empty:
                    daily_hw = (
                        hw_input.groupby("event_date_ist", as_index=False)
                        .agg(
                            generated_alerts=("alarmid", "count"),
                            hardware_issue_alerts=("hardware_issue_any", "sum"),
                            missing_video_alerts=("is_missing_video", "sum"),
                            missing_gps_alerts=("is_missing_gps", "sum"),
                            missing_speed_alerts=("is_missing_speed", "sum"),
                        )
                        .sort_values("event_date_ist")
                    )
                    daily_hw["hardware_issue_rate"] = safe_ratio(
                        daily_hw["hardware_issue_alerts"], daily_hw["generated_alerts"]
                    )
                    daily_hw["missing_video_rate"] = safe_ratio(
                        daily_hw["missing_video_alerts"], daily_hw["generated_alerts"]
                    )
                    daily_hw["missing_gps_rate"] = safe_ratio(
                        daily_hw["missing_gps_alerts"], daily_hw["generated_alerts"]
                    )
                    daily_hw["missing_speed_rate"] = safe_ratio(
                        daily_hw["missing_speed_alerts"], daily_hw["generated_alerts"]
                    )
                    daily_hw["dashcam_health_score"] = 1 - daily_hw["hardware_issue_rate"]

                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("Hardware Issue Alerts", int(daily_hw["hardware_issue_alerts"].sum()))
                    c2.metric(
                        "Hardware Issue Rate",
                        f"{(safe_ratio(pd.Series([daily_hw['hardware_issue_alerts'].sum()]), pd.Series([daily_hw['generated_alerts'].sum()])).iloc[0] * 100):.2f}%",
                    )
                    c3.metric(
                        "Missing Video Rate",
                        f"{(safe_ratio(pd.Series([daily_hw['missing_video_alerts'].sum()]), pd.Series([daily_hw['generated_alerts'].sum()])).iloc[0] * 100):.2f}%",
                    )
                    c4.metric(
                        "Dashcam Health Score",
                        f"{((1 - safe_ratio(pd.Series([daily_hw['hardware_issue_alerts'].sum()]), pd.Series([daily_hw['generated_alerts'].sum()])).iloc[0]) * 100):.2f}%",
                    )

                    hw_fig = px.line(
                        daily_hw,
                        x="event_date_ist",
                        y=[
                            "hardware_issue_rate",
                            "missing_video_rate",
                            "missing_gps_rate",
                            "missing_speed_rate",
                        ],
                        title="Hardware Issue Rates Trend",
                        markers=True,
                    ).update_yaxes(range=[0, 1])
                    show_plotly(hw_fig, use_container_width=True)

                    client_hw = (
                        hw_input.groupby("clientid", as_index=False)
                        .agg(
                            generated_alerts=("alarmid", "count"),
                            hardware_issue_alerts=("hardware_issue_any", "sum"),
                            missing_video_alerts=("is_missing_video", "sum"),
                            missing_gps_alerts=("is_missing_gps", "sum"),
                            missing_speed_alerts=("is_missing_speed", "sum"),
                        )
                        .sort_values("generated_alerts", ascending=False)
                    )
                    client_hw["hardware_issue_rate"] = safe_ratio(
                        client_hw["hardware_issue_alerts"], client_hw["generated_alerts"]
                    )
                    client_hw["dashcam_health_score"] = 1 - client_hw["hardware_issue_rate"]
                    client_hw = attach_client_names(client_hw, client_map_df, id_col="clientid")
                    st.dataframe(client_hw, use_container_width=True)
                    download_df(
                        daily_hw,
                        "Download Hardware Trend CSV",
                        "hardware_daily_trend.csv",
                        "download_hardware_daily_csv",
                    )
                    download_df(
                        client_hw,
                        "Download Client Hardware CSV",
                        "hardware_client_analytics.csv",
                        "download_hardware_client_csv",
                    )

            with tab_alert:
                st.caption(
                    "Logic: validation_rate_full includes validated_vt_alerts and false_safety flags. "
                    "Ground-truth accuracy uses TP+TN over TP+TN+FP where TN is reason=59."
                )
                alert_input = apply_date_filter(
                    facts,
                    "event_date_ist",
                    "ops_alert",
                    "Alert Analytics",
                )
                st.caption(f"Date range: {date_range_text(alert_input, 'event_date_ist')}")
                if not alert_input.empty:
                    alert_summary = (
                        alert_input.groupby("alerttype", as_index=False)
                        .agg(
                            generated_alerts=("alarmid", "count"),
                            validated_alerts=("is_validated", "sum"),
                            validated_true_alerts=("is_validated_true", "sum"),
                            validated_false_alerts=("is_validated_false", "sum"),
                            manual_false_alerts=("is_manual_false", "sum"),
                            reason59_alerts=("is_reason59", "sum"),
                            reviewed_alerts=("reviewed_any", "sum"),
                            status_true_alerts=("is_status_true", "sum"),
                        )
                        .sort_values("generated_alerts", ascending=False)
                    )
                    alert_summary["validation_rate_label_only"] = safe_ratio(
                        alert_summary["validated_alerts"], alert_summary["generated_alerts"]
                    )
                    alert_summary["validation_rate_full"] = safe_ratio(
                        alert_summary["reviewed_alerts"], alert_summary["generated_alerts"]
                    )
                    alert_summary["accuracy_ground_truth"] = safe_ratio(
                        alert_summary["validated_true_alerts"] + alert_summary["reason59_alerts"],
                        alert_summary["validated_true_alerts"]
                        + alert_summary["reason59_alerts"]
                        + alert_summary["manual_false_alerts"],
                    )
                    alert_summary["status_accuracy_proxy"] = safe_ratio(
                        alert_summary["status_true_alerts"], alert_summary["generated_alerts"]
                    )

                    fig_alerts = px.bar(
                        alert_summary.sort_values("generated_alerts", ascending=True),
                        x="generated_alerts",
                        y="alerttype",
                        orientation="h",
                        title="Generated Alerts by Category",
                    )
                    show_plotly(fig_alerts, use_container_width=True)

                    fig_validation = px.bar(
                        alert_summary.sort_values("validation_rate_full", ascending=True),
                        x="validation_rate_full",
                        y="alerttype",
                        orientation="h",
                        title="Validation Rate (Full) by Alert Category",
                    ).update_xaxes(range=[0, 1])
                    show_plotly(fig_validation, use_container_width=True)

                    st.dataframe(alert_summary, use_container_width=True)
                    download_df(
                        alert_summary,
                        "Download Alert Analytics CSV",
                        "alert_level_analytics.csv",
                        "download_alert_analytics_csv",
                    )

        log_step("ops_analytics", "run_done", days=core_days, rows_facts=len(facts))


# ---------------------------------
# 7) Growth/Product Report
# ---------------------------------
if panel_visible("Report"):
    st.subheader("VT Growth & Product Report")
    if not st.session_state["run_report"]:
        st.info("Click `Run Report` in sidebar to generate this section.")
    else:
        log_step("report", "run_start", days=days)
        data, core_days = load_core_data(
            start_date,
            end_date,
            tuple(alert_types),
            tuple(priority_ids),
            use_local_snapshot=use_local_snapshot,
            force_db_query=force_db_query,
        )
        if core_days < days:
            st.warning(f"Report loaded with fallback window {core_days}d due to transient DB issue.")

        facts = data.facts.copy()
        if facts.empty:
            st.warning("No data for selected filters.")
        else:
            facts["event_date_ist"] = pd.to_datetime(facts["event_date_ist"], errors="coerce")
            facts = facts.dropna(subset=["event_date_ist"]).copy()
            facts["is_validated"] = pd.to_numeric(facts["is_validated"], errors="coerce").fillna(0).astype(int)
            facts["is_validated_true"] = pd.to_numeric(facts["is_validated_true"], errors="coerce").fillna(0).astype(int)
            facts["is_manual_false"] = pd.to_numeric(facts["is_manual_false"], errors="coerce").fillna(0).astype(int)
            facts["is_reason59"] = pd.to_numeric(facts["is_reason59"], errors="coerce").fillna(0).astype(int)
            facts["is_missing_video"] = pd.to_numeric(facts["is_missing_video"], errors="coerce").fillna(0).astype(int)
            facts["is_missing_gps"] = pd.to_numeric(facts["is_missing_gps"], errors="coerce").fillna(0).astype(int)
            facts["is_missing_speed"] = pd.to_numeric(facts["is_missing_speed"], errors="coerce").fillna(0).astype(int)
            facts["reviewed_any"] = (
                (facts["is_validated"] + facts["is_manual_false"] + facts["is_reason59"]) > 0
            ).astype(int)

            st.caption(
                "Logic: report combines growth (clients, vehicles, volume trends) and product quality "
                "(accuracy, validation, false/noise, reliability) for selected date range."
            )
            report_input = apply_date_filter(
                facts,
                "event_date_ist",
                "report_window",
                "Report Window",
            )
            st.caption(f"Date range: {date_range_text(report_input, 'event_date_ist')}")

            if not report_input.empty:
                comparison_mode = st.selectbox(
                    "Comparisons",
                    ["None", "WoW", "MoM", "WoW + MoM"],
                    index=3,
                    key="report_comparison_mode",
                    help=(
                        "WoW compares latest 7 IST days vs previous 7 IST days. "
                        "MoM compares latest calendar month vs previous calendar month."
                    ),
                )

                report_input["is_status_true"] = (
                    pd.to_numeric(report_input["is_status_true"], errors="coerce").fillna(0).astype(int)
                )

                def compute_metrics(df: pd.DataFrame) -> dict[str, Optional[float]]:
                    if df.empty:
                        return {}

                    total_alerts_local = int(df["alarmid"].count())
                    total_clients_local = count_distinct_clients(
                        df,
                        client_map_df,
                        id_col="clientid",
                        allowed_client_ids=active_client_scope_ids,
                    )
                    if total_clients_local == 0:
                        total_clients_local = int(df["clientid"].nunique())
                    total_vehicles_local = int(df["uniqueid"].nunique())
                    reviewed_alerts_local = int(df["reviewed_any"].sum())
                    validated_label_only_local = int(df["is_validated"].sum())
                    true_alerts_local = int(df["is_validated_true"].sum())
                    manual_false_local = int(df["is_manual_false"].sum())
                    reason59_local = int(df["is_reason59"].sum())
                    status_true_local = int(df["is_status_true"].sum())
                    missing_video_alerts_local = int(df["is_missing_video"].sum())
                    missing_gps_alerts_local = int(df["is_missing_gps"].sum())
                    missing_speed_alerts_local = int(df["is_missing_speed"].sum())
                    hardware_issue_alerts_local = int(
                        (
                            (df["is_missing_video"] + df["is_missing_gps"] + df["is_missing_speed"]) > 0
                        ).sum()
                    )
                    model_eval_local = true_alerts_local + reason59_local + manual_false_local

                    daily_local = (
                        df.groupby("event_date_ist", as_index=False)
                        .agg(alerts=("alarmid", "count"), active_vehicles=("uniqueid", "nunique"))
                        .sort_values("event_date_ist")
                    )
                    daily_local["alerts_per_vehicle_day"] = safe_ratio(
                        daily_local["alerts"], daily_local["active_vehicles"]
                    )
                    avg_alerts_vehicle_day_local = (
                        float(daily_local["alerts_per_vehicle_day"].mean())
                        if not daily_local.empty
                        else None
                    )

                    return {
                        "active_clients": float(total_clients_local),
                        "active_vehicles": float(total_vehicles_local),
                        "generated_alerts": float(total_alerts_local),
                        "avg_alerts_vehicle_day": avg_alerts_vehicle_day_local,
                        "hardware_issue_alerts": float(hardware_issue_alerts_local),
                        "hardware_issue_rate": (
                            hardware_issue_alerts_local / total_alerts_local if total_alerts_local else None
                        ),
                        "missing_video_alerts": float(missing_video_alerts_local),
                        "missing_video_rate": (
                            missing_video_alerts_local / total_alerts_local if total_alerts_local else None
                        ),
                        "missing_gps_alerts": float(missing_gps_alerts_local),
                        "missing_gps_rate": (
                            missing_gps_alerts_local / total_alerts_local if total_alerts_local else None
                        ),
                        "missing_speed_alerts": float(missing_speed_alerts_local),
                        "missing_speed_rate": (
                            missing_speed_alerts_local / total_alerts_local if total_alerts_local else None
                        ),
                        "validation_rate_full": (
                            reviewed_alerts_local / total_alerts_local if total_alerts_local else None
                        ),
                        "validation_rate_label": (
                            validated_label_only_local / total_alerts_local if total_alerts_local else None
                        ),
                        "accuracy_status": (
                            status_true_local / total_alerts_local if total_alerts_local else None
                        ),
                        "accuracy_ground_truth": (
                            (true_alerts_local + reason59_local) / model_eval_local if model_eval_local else None
                        ),
                        "operational_false_rate": (
                            (manual_false_local + reason59_local) / total_alerts_local
                            if total_alerts_local
                            else None
                        ),
                    }

                def pct_change(curr: Optional[float], prev: Optional[float]) -> Optional[float]:
                    if curr is None or prev is None or pd.isna(curr) or pd.isna(prev) or float(prev) == 0.0:
                        return None
                    return (float(curr) - float(prev)) / abs(float(prev))

                def build_change(
                    curr_map: dict[str, Optional[float]],
                    prev_map: dict[str, Optional[float]],
                ) -> dict[str, Optional[float]]:
                    if not curr_map or not prev_map:
                        return {}
                    return {k: pct_change(curr_map.get(k), prev_map.get(k)) for k in curr_map.keys()}

                def fmt_value(val: Optional[float], value_type: str) -> str:
                    if val is None or pd.isna(val):
                        return "NA"
                    if value_type == "rate":
                        return pct_text(val)
                    if value_type == "float":
                        return f"{float(val):.2f}"
                    return f"{int(round(float(val))):,}"

                def fmt_delta(val: Optional[float]) -> str:
                    if val is None or pd.isna(val):
                        return "NA"
                    return f"{float(val) * 100:+.2f}%"

                current_metrics = compute_metrics(report_input)
                total_alerts = int(current_metrics.get("generated_alerts", 0) or 0)
                total_clients = int(current_metrics.get("active_clients", 0) or 0)
                total_vehicles = int(current_metrics.get("active_vehicles", 0) or 0)
                validation_rate_full = current_metrics.get("validation_rate_full")
                validation_rate_label = current_metrics.get("validation_rate_label")
                accuracy_ground_truth = current_metrics.get("accuracy_ground_truth")
                accuracy_status = current_metrics.get("accuracy_status")
                operational_false_rate = current_metrics.get("operational_false_rate")
                avg_alerts_vehicle_day = current_metrics.get("avg_alerts_vehicle_day") or 0.0

                wow_changes: dict[str, Optional[float]] = {}
                mom_changes: dict[str, Optional[float]] = {}
                wow_window_text = "Unavailable"
                mom_window_text = "Unavailable"

                report_input["event_day_ist"] = report_input["event_date_ist"].dt.normalize()
                if comparison_mode in ("WoW", "WoW + MoM"):
                    max_day = report_input["event_day_ist"].max()
                    curr_week_start = max_day - pd.Timedelta(days=6)
                    prev_week_start = max_day - pd.Timedelta(days=13)
                    prev_week_end = max_day - pd.Timedelta(days=7)
                    curr_week_df = report_input[
                        (report_input["event_day_ist"] >= curr_week_start)
                        & (report_input["event_day_ist"] <= max_day)
                    ].copy()
                    prev_week_df = report_input[
                        (report_input["event_day_ist"] >= prev_week_start)
                        & (report_input["event_day_ist"] <= prev_week_end)
                    ].copy()
                    wow_window_text = (
                        f"current={curr_week_start.date()} to {max_day.date()} vs "
                        f"previous={prev_week_start.date()} to {prev_week_end.date()}"
                    )
                    wow_changes = build_change(
                        compute_metrics(curr_week_df),
                        compute_metrics(prev_week_df),
                    )

                if comparison_mode in ("MoM", "WoW + MoM"):
                    report_input["month_start_ist"] = report_input["event_date_ist"].dt.to_period("M").dt.start_time
                    months = sorted(report_input["month_start_ist"].dropna().unique().tolist())
                    if len(months) >= 2:
                        curr_month = months[-1]
                        prev_month = months[-2]
                        curr_month_df = report_input[report_input["month_start_ist"] == curr_month].copy()
                        prev_month_df = report_input[report_input["month_start_ist"] == prev_month].copy()
                        mom_window_text = (
                            f"current={pd.to_datetime(curr_month).strftime('%b %Y')} vs "
                            f"previous={pd.to_datetime(prev_month).strftime('%b %Y')}"
                        )
                        mom_changes = build_change(
                            compute_metrics(curr_month_df),
                            compute_metrics(prev_month_df),
                        )

                report_monthly_input = filter_to_mapped_clients(
                    report_input,
                    client_map_df,
                    id_col="clientid",
                    allowed_client_ids=active_client_scope_ids,
                )
                if report_monthly_input.empty:
                    report_monthly_input = report_input.copy()
                report_monthly = (
                    report_monthly_input.assign(
                        month_start_ist=report_monthly_input["event_date_ist"].dt.to_period("M").dt.start_time
                    )
                    .groupby("month_start_ist", as_index=False)
                    .agg(
                        active_clients=("clientid", "nunique"),
                        active_vehicles=("uniqueid", "nunique"),
                        generated_alerts=("alarmid", "count"),
                    )
                    .sort_values("month_start_ist")
                )
                monthly_growth_text = "Insufficient monthly points for growth delta."
                if len(report_monthly) >= 2:
                    m0 = report_monthly.iloc[0]
                    m1 = report_monthly.iloc[-1]
                    clients_delta = m1["active_clients"] - m0["active_clients"]
                    vehicles_delta = m1["active_vehicles"] - m0["active_vehicles"]
                    alerts_delta = m1["generated_alerts"] - m0["generated_alerts"]
                    monthly_growth_text = (
                        f"From {pd.to_datetime(m0['month_start_ist']).strftime('%b %Y')} to "
                        f"{pd.to_datetime(m1['month_start_ist']).strftime('%b %Y')}: "
                        f"active clients {clients_delta:+}, active vehicles {vehicles_delta:+}, "
                        f"generated alerts {alerts_delta:+}."
                    )

                client_mom = pd.DataFrame()
                client_mom_window_text = "Insufficient monthly points for client MoM changes."
                if len(report_monthly) >= 2:
                    report_input_clients = filter_to_mapped_clients(
                        report_input,
                        client_map_df,
                        id_col="clientid",
                        allowed_client_ids=active_client_scope_ids,
                    )
                    if report_input_clients.empty:
                        report_input_clients = report_input.copy()
                    report_input_clients["month_start_ist"] = report_input_clients["event_date_ist"].dt.to_period("M").dt.start_time
                    months_for_client = sorted(report_input_clients["month_start_ist"].dropna().unique().tolist())
                    if len(months_for_client) >= 2:
                        curr_month = months_for_client[-1]
                        prev_month = months_for_client[-2]
                        curr_client = (
                            report_input_clients[report_input_clients["month_start_ist"] == curr_month]
                            .groupby("clientid", as_index=False)
                            .agg(
                                curr_alerts=("alarmid", "count"),
                                curr_active_vehicles=("uniqueid", "nunique"),
                            )
                        )
                        prev_client = (
                            report_input_clients[report_input_clients["month_start_ist"] == prev_month]
                            .groupby("clientid", as_index=False)
                            .agg(
                                prev_alerts=("alarmid", "count"),
                                prev_active_vehicles=("uniqueid", "nunique"),
                            )
                        )
                        client_mom = curr_client.merge(prev_client, on="clientid", how="outer").fillna(0)
                        for c in ["curr_alerts", "curr_active_vehicles", "prev_alerts", "prev_active_vehicles"]:
                            client_mom[c] = pd.to_numeric(client_mom[c], errors="coerce").fillna(0).astype(int)
                        client_mom["alerts_delta"] = client_mom["curr_alerts"] - client_mom["prev_alerts"]
                        client_mom["vehicles_delta"] = (
                            client_mom["curr_active_vehicles"] - client_mom["prev_active_vehicles"]
                        )
                        client_mom["alerts_change_pct"] = safe_ratio(
                            client_mom["alerts_delta"], client_mom["prev_alerts"]
                        )
                        client_mom["vehicles_change_pct"] = safe_ratio(
                            client_mom["vehicles_delta"], client_mom["prev_active_vehicles"]
                        )
                        client_mom = attach_client_names(client_mom, client_map_df, id_col="clientid")
                        client_mom = client_mom.sort_values(
                            by=["alerts_delta", "curr_alerts"], ascending=[False, False]
                        ).reset_index(drop=True)
                        client_mom_window_text = (
                            f"MoM comparison: {pd.to_datetime(prev_month).strftime('%b %Y')} -> "
                            f"{pd.to_datetime(curr_month).strftime('%b %Y')}"
                        )

                alert_report = (
                    report_input.groupby("alerttype", as_index=False)
                    .agg(
                        generated_alerts=("alarmid", "count"),
                        validated_true_alerts=("is_validated_true", "sum"),
                        manual_false_alerts=("is_manual_false", "sum"),
                        reason59_alerts=("is_reason59", "sum"),
                        reviewed_alerts=("reviewed_any", "sum"),
                        status_true_alerts=("is_status_true", "sum"),
                    )
                    .sort_values("generated_alerts", ascending=False)
                )
                alert_report["share_of_alerts"] = safe_ratio(
                    alert_report["generated_alerts"], pd.Series([total_alerts] * len(alert_report))
                )
                alert_report["validation_rate_full"] = safe_ratio(
                    alert_report["reviewed_alerts"], alert_report["generated_alerts"]
                )
                alert_report["accuracy_ground_truth"] = safe_ratio(
                    alert_report["validated_true_alerts"] + alert_report["reason59_alerts"],
                    alert_report["validated_true_alerts"]
                    + alert_report["reason59_alerts"]
                    + alert_report["manual_false_alerts"],
                )
                alert_report["accuracy_status"] = safe_ratio(
                    alert_report["status_true_alerts"], alert_report["generated_alerts"]
                )

                low_acc = alert_report.dropna(subset=["accuracy_ground_truth"]).copy()
                low_acc = low_acc[low_acc["generated_alerts"] >= 50].sort_values("accuracy_ground_truth").head(3)
                top_volume = alert_report.head(5)

                metric_defs = [
                    (
                        "Flow",
                        "1) Active Clients",
                        "active_clients",
                        "count",
                        "Distinct mapped clientid in date range (fallback: distinct clientid if mapping unavailable)",
                    ),
                    ("Flow", "2) Active Vehicles", "active_vehicles", "count", "Distinct uniqueid in date range"),
                    ("Flow", "3) Generated Alerts", "generated_alerts", "count", "Count of deduped alarmid rows"),
                    (
                        "Flow",
                        "4) Alerts / Vehicle / Day Avg",
                        "avg_alerts_vehicle_day",
                        "float",
                        "Daily alerts / daily active vehicles, then averaged",
                    ),
                    (
                        "Flow",
                        "5) Hardware Alerts (Any Proxy)",
                        "hardware_issue_alerts",
                        "count",
                        "Alerts with any hardware issue proxy: missing video OR missing GPS OR missing speed",
                    ),
                    (
                        "Flow",
                        "6) Hardware Alert Rate (Any Proxy)",
                        "hardware_issue_rate",
                        "rate",
                        "Hardware issue alerts / generated alerts",
                    ),
                    (
                        "Flow",
                        "7) Missing Video Alerts",
                        "missing_video_alerts",
                        "count",
                        "Count where file_urls missing",
                    ),
                    (
                        "Flow",
                        "8) Missing GPS Alerts",
                        "missing_gps_alerts",
                        "count",
                        "Count where lat/lng is null",
                    ),
                    (
                        "Flow",
                        "9) Missing Speed Alerts",
                        "missing_speed_alerts",
                        "count",
                        "Count where speed is null",
                    ),
                    (
                        "Flow",
                        "10) Validation Rate (Full)",
                        "validation_rate_full",
                        "rate",
                        "(validated + manual_false + reason59) / generated",
                    ),
                    (
                        "Flow",
                        "11) Validation Rate (Label-only)",
                        "validation_rate_label",
                        "rate",
                        "validated_vt_alerts / generated",
                    ),
                    (
                        "Flow",
                        "12) Accuracy (Status Proxy)",
                        "accuracy_status",
                        "rate",
                        "status=1 alerts / generated alerts",
                    ),
                    (
                        "Flow",
                        "13) Accuracy (Ground Truth)",
                        "accuracy_ground_truth",
                        "rate",
                        "(validated_true + reason59) / (validated_true + reason59 + manual_false)",
                    ),
                    (
                        "Flow",
                        "14) Operational False Rate",
                        "operational_false_rate",
                        "rate",
                        "(manual_false + reason59) / generated",
                    ),
                ]
                kpi_rows = []
                for perspective, metric_name, key, value_type, logic_text in metric_defs:
                    value_raw = current_metrics.get(key)
                    row = {
                        "perspective": perspective,
                        "metric": metric_name,
                        "value": value_raw,
                        "value_display": fmt_value(value_raw, value_type),
                        "logic": logic_text,
                    }
                    if comparison_mode in ("WoW", "WoW + MoM"):
                        wow_raw = wow_changes.get(key)
                        row["wow_change_pct"] = wow_raw
                        row["wow_change_display"] = fmt_delta(wow_raw)
                    if comparison_mode in ("MoM", "WoW + MoM"):
                        mom_raw = mom_changes.get(key)
                        row["mom_change_pct"] = mom_raw
                        row["mom_change_display"] = fmt_delta(mom_raw)
                    kpi_rows.append(row)
                report_kpis = pd.DataFrame(kpi_rows)

                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Active Clients", total_clients)
                c2.metric("Active Vehicles", total_vehicles)
                c3.metric("Validation Rate (Full)", pct_text(validation_rate_full))
                c4.metric("GT Accuracy / Status Accuracy", f"{pct_text(accuracy_ground_truth)} / {pct_text(accuracy_status)}")

                st.markdown("**Flow KPI Table (with WoW/MoM where selected)**")
                st.dataframe(report_kpis, use_container_width=True)
                if comparison_mode != "None":
                    cmp_frames = []
                    if "wow_change_pct" in report_kpis.columns:
                        wow_df = report_kpis[["metric", "wow_change_pct"]].copy()
                        wow_df = wow_df.rename(columns={"wow_change_pct": "change_pct"})
                        wow_df["comparison"] = "WoW"
                        cmp_frames.append(wow_df)
                    if "mom_change_pct" in report_kpis.columns:
                        mom_df = report_kpis[["metric", "mom_change_pct"]].copy()
                        mom_df = mom_df.rename(columns={"mom_change_pct": "change_pct"})
                        mom_df["comparison"] = "MoM"
                        cmp_frames.append(mom_df)
                    if cmp_frames:
                        cmp_plot = pd.concat(cmp_frames, ignore_index=True).dropna(subset=["change_pct"])
                        if not cmp_plot.empty:
                            cmp_plot["change_label"] = (cmp_plot["change_pct"] * 100).map(lambda v: f"{v:+.1f}%")
                            show_plotly(
                                px.bar(
                                    cmp_plot,
                                    x="change_pct",
                                    y="metric",
                                    color="comparison",
                                    barmode="group",
                                    orientation="h",
                                    text="change_label",
                                    title="VT Growth & Product Report - Comparative Movement",
                                ).update_xaxes(tickformat=".0%"),
                                use_container_width=True,
                            )

                st.markdown("**Alert Mix (What kind of alerts are generated)**")
                if not alert_report.empty:
                    show_plotly(
                        px.bar(
                            alert_report.sort_values("generated_alerts", ascending=True),
                            x="generated_alerts",
                            y="alerttype",
                            orientation="h",
                            title="Alert Type Mix by Volume",
                        ),
                        use_container_width=True,
                    )
                st.dataframe(
                    alert_report[
                        [
                            "alerttype",
                            "generated_alerts",
                            "share_of_alerts",
                            "validation_rate_full",
                            "accuracy_status",
                            "accuracy_ground_truth",
                        ]
                    ],
                    use_container_width=True,
                )

                st.markdown("**Client MoM Changes**")
                st.caption(f"Date range: {date_range_text(report_input, 'event_date_ist')} | {client_mom_window_text}")
                if client_mom.empty:
                    st.info("Not enough monthly data points to compute client-level MoM changes.")
                else:
                    mom_plot = client_mom.head(20).copy()
                    mom_plot["delta_label"] = mom_plot["alerts_delta"].map(lambda v: f"{v:+,}")
                    show_plotly(
                        px.bar(
                            mom_plot.sort_values("alerts_delta", ascending=True),
                            x="alerts_delta",
                            y="client_display",
                            orientation="h",
                            text="delta_label",
                            title="Client Alert Volume Change MoM (Top 20 by Delta)",
                        ),
                        use_container_width=True,
                    )
                    st.dataframe(
                        client_mom[
                            [
                                "clientid",
                                "client_name",
                                "curr_alerts",
                                "prev_alerts",
                                "alerts_delta",
                                "alerts_change_pct",
                                "curr_active_vehicles",
                                "prev_active_vehicles",
                                "vehicles_delta",
                                "vehicles_change_pct",
                            ]
                        ],
                        use_container_width=True,
                    )

                report_lines = [
                    "# VT Growth & Product Report",
                    f"- Date range: {date_range_text(report_input, 'event_date_ist')}",
                    "",
                    "## Flow Summary",
                    f"- Active clients = {total_clients}",
                    f"- Active vehicles = {total_vehicles}",
                    f"- Generated alerts = {total_alerts}",
                    f"- Avg alerts/vehicle/day = {avg_alerts_vehicle_day:.2f}",
                    f"- Hardware alerts (any proxy) = {fmt_value(current_metrics.get('hardware_issue_alerts'), 'count')} "
                    f"[proxy = Missing Video OR Missing GPS OR Missing Speed]",
                    f"- Validation rate (full) = {pct_text(validation_rate_full)}",
                    f"- Accuracy status proxy = {pct_text(accuracy_status)}",
                    f"- Accuracy ground truth = {pct_text(accuracy_ground_truth)}",
                    f"- Monthly trend insight = {monthly_growth_text}",
                    "",
                    "## Comparative Movement",
                ]
                if comparison_mode in ("WoW", "WoW + MoM"):
                    report_lines.append(f"- WoW window: {wow_window_text}")
                if comparison_mode in ("MoM", "WoW + MoM"):
                    report_lines.append(f"- MoM window: {mom_window_text}")
                if comparison_mode == "None":
                    report_lines.append("- Comparison mode disabled.")
                else:
                    for _, row in report_kpis.iterrows():
                        comparison_bits = []
                        if "wow_change_display" in row and pd.notna(row.get("wow_change_display")):
                            comparison_bits.append(f"WoW={row.get('wow_change_display')}")
                        if "mom_change_display" in row and pd.notna(row.get("mom_change_display")):
                            comparison_bits.append(f"MoM={row.get('mom_change_display')}")
                        if not comparison_bits:
                            comparison_bits = ["WoW=NA", "MoM=NA"]
                        report_lines.append(f"- {row['metric']}: {', '.join(comparison_bits)}")
                report_lines.extend(
                    [
                        "",
                        "## Hardware Alert Definitions",
                        "- Missing Video Alerts: file_urls missing",
                        "- Missing GPS Alerts: lat or lng null",
                        "- Missing Speed Alerts: speed null",
                        "- Hardware Alerts (Any Proxy): Missing Video OR Missing GPS OR Missing Speed",
                        "",
                        "## Highest Volume Alert Types",
                    ]
                )
                if not client_mom.empty:
                    top_mom = client_mom.head(3)
                    report_lines.append("")
                    report_lines.append("## Top Client MoM Alert Changes")
                    for _, row in top_mom.iterrows():
                        report_lines.append(
                            f"- {row['client_name']} ({int(row['clientid'])}): "
                            f"alerts {int(row['prev_alerts'])} -> {int(row['curr_alerts'])} "
                            f"({int(row['alerts_delta']):+d}, {pct_text(row['alerts_change_pct'])})"
                        )
                if top_volume.empty:
                    report_lines.append("- No alert type volume data in selected range.")
                else:
                    for _, row in top_volume.iterrows():
                        report_lines.append(
                            f"- {row['alerttype']}: {int(row['generated_alerts'])} alerts "
                            f"({pct_text(row['share_of_alerts'])} of total), "
                            f"validation(full)={pct_text(row['validation_rate_full'])}, "
                            f"accuracy(status)={pct_text(row['accuracy_status'])}, "
                            f"accuracy(gt)={pct_text(row['accuracy_ground_truth'])}"
                        )
                report_lines.append("")
                report_lines.append("## Lowest Accuracy Alert Types (min 50 alerts)")
                if low_acc.empty:
                    report_lines.append("- No qualifying alert types for accuracy ranking.")
                else:
                    for _, row in low_acc.iterrows():
                        report_lines.append(
                            f"- {row['alerttype']}: accuracy(gt)={pct_text(row['accuracy_ground_truth'])}, "
                            f"volume={int(row['generated_alerts'])}"
                        )

                report_text = "\n".join(report_lines)
                st.markdown(report_text)
                download_df(
                    report_kpis,
                    "Download Report KPI CSV",
                    "vt_growth_product_report_kpis.csv",
                    "download_report_kpis_csv",
                )
                download_df(
                    alert_report,
                    "Download Report Alert Summary CSV",
                    "vt_growth_product_alert_summary.csv",
                    "download_report_alert_summary_csv",
                )
                download_df(
                    client_mom,
                    "Download Client MoM Changes CSV",
                    "vt_client_mom_changes.csv",
                    "download_client_mom_changes_csv",
                )
                flow_export = report_kpis[["metric", "value_display", "logic"]].copy()
                flow_export = flow_export.rename(columns={"value_display": "current_value"})
                flow_export["wow_change"] = (
                    report_kpis["wow_change_display"]
                    if "wow_change_display" in report_kpis.columns
                    else "NA"
                )
                flow_export["mom_change"] = (
                    report_kpis["mom_change_display"]
                    if "mom_change_display" in report_kpis.columns
                    else "NA"
                )
                download_df(
                    flow_export[["metric", "current_value", "wow_change", "mom_change", "logic"]],
                    "Download Flow Summary CSV",
                    "vt_growth_product_flow_summary.csv",
                    "download_report_flow_summary_csv",
                )
                st.download_button(
                    "Download Narrative Report (.md)",
                    data=report_text.encode("utf-8"),
                    file_name="vt_growth_product_report.md",
                    mime="text/markdown",
                    key="download_report_markdown",
                )

        log_step("report", "run_done", days=core_days, rows_facts=len(facts))


# ---------------------------------
# 8) Revamp Lab
# ---------------------------------
if panel_visible("Revamp Lab"):
    st.subheader("8) VT Analytics Revamp Lab")
    if not st.session_state["run_revamp"]:
        st.info("Click `Run Revamp Lab` in sidebar to load this section.")
    else:
        log_step("revamp", "run_start", days=days)
        data, core_days = load_core_data(
            start_date,
            end_date,
            tuple(alert_types),
            tuple(priority_ids),
            use_local_snapshot=use_local_snapshot,
            force_db_query=force_db_query,
        )
        modified_map = load_modified_mapping_data(
            start_date,
            end_date,
            tuple(alert_types),
            use_local_snapshot=use_local_snapshot,
            force_db_query=force_db_query,
        )
        if core_days < days:
            st.warning(f"Revamp lab loaded with fallback window {core_days}d due to transient DB issue.")

        facts = data.facts.copy()
        if facts.empty:
            st.warning("No data for selected filters.")
        else:
            facts["event_date_ist"] = pd.to_datetime(facts["event_date_ist"], errors="coerce")
            facts["event_ts_ist"] = pd.to_datetime(facts.get("event_ts_ist"), errors="coerce")
            facts = facts.dropna(subset=["event_date_ist"]).copy()
            with st.expander("Revamp Controls", expanded=True):
                c1, c2, c3, c4 = st.columns(4)
                modification_mode = c1.selectbox(
                    "Modified Alert Handling",
                    ["keep_original", "exclude_reassigned", "reattribute_if_available"],
                    index=0,
                    help="Use original type, exclude modified rows, or re-attribute to new type where mapping exists.",
                )
                compare_mode = c2.selectbox(
                    "Compare Mode",
                    ["none", "previous_period", "wow", "mom"],
                    index=0,
                )
                priority_focus = c3.selectbox(
                    "Client Scope",
                    ["all", "priority_only", "non_priority_only"],
                    index=0,
                )
                channel_filter_on = c4.checkbox("Enable Channel Filter", value=False)

                enriched = prepare_enriched_facts(
                    facts=facts,
                    client_map_df=client_map_df,
                    priority_client_ids=priority_ids,
                    modified_map_df=modified_map,
                    modification_mode=modification_mode,
                )
                if enriched.empty:
                    st.warning("No enriched rows after modification mode.")

                category_options = sorted(enriched["effective_category"].dropna().astype(str).unique().tolist())
                source_options = sorted(enriched["effective_source"].dropna().astype(str).unique().tolist())
                channel_options = sorted(enriched["channel"].dropna().astype(str).unique().tolist()) if "channel" in enriched.columns else []

                f1, f2, f3 = st.columns(3)
                category_filter = f1.multiselect(
                    "Categories",
                    category_options,
                    default=category_options,
                )
                source_filter = f2.multiselect(
                    "Sources",
                    source_options,
                    default=source_options,
                )
                selected_channels = (
                    f3.multiselect("Channels", channel_options, default=channel_options) if channel_filter_on else channel_options
                )

                client_options = (
                    enriched[["clientid", "client_name"]]
                    .drop_duplicates()
                    .sort_values("client_name")
                )
                client_display_values = (
                    client_options["client_name"].astype(str) + " (" + client_options["clientid"].astype(str) + ")"
                ).tolist()
                selected_client_display = st.multiselect(
                    "Client Filter (optional)",
                    client_display_values,
                    default=[],
                )
                selected_client_ids = []
                if selected_client_display:
                    lookup = dict(zip(client_display_values, client_options["clientid"].tolist()))
                    selected_client_ids = [lookup[v] for v in selected_client_display if v in lookup]

                if category_filter:
                    enriched = enriched[enriched["effective_category"].isin(category_filter)].copy()
                if source_filter:
                    enriched = enriched[enriched["effective_source"].isin(source_filter)].copy()
                if selected_channels:
                    enriched = enriched[enriched["channel"].astype(str).isin([str(x) for x in selected_channels])].copy()
                if selected_client_ids:
                    enriched = enriched[enriched["clientid"].isin(selected_client_ids)].copy()
                if priority_focus == "priority_only":
                    enriched = enriched[enriched["is_priority_client"] == 1].copy()
                elif priority_focus == "non_priority_only":
                    enriched = enriched[enriched["is_priority_client"] == 0].copy()

                enriched = apply_date_filter(enriched, "event_date_ist", "revamp_global", "Revamp Global Date")
                st.caption(
                    "Logic: all revamp metrics are computed from `fact_alerts_enriched` style rows: "
                    "alert catalog metadata + client name + priority flag + reviewed-universe flags."
                )
                st.caption(f"Date range: {date_range_text(enriched, 'event_date_ist')}")

            if enriched.empty:
                st.warning("No rows remain after filters.")
            else:
                # Optional comparison dataset
                prev_enriched = pd.DataFrame()
                if compare_mode == "previous_period":
                    current_start = enriched["event_date_ist"].min().date()
                    current_end = enriched["event_date_ist"].max().date()
                    period_days = (current_end - current_start).days + 1
                    prev_end = current_start - timedelta(days=1)
                    prev_start = prev_end - timedelta(days=max(period_days - 1, 0))
                    prev_data, _ = load_core_data(
                        prev_start,
                        prev_end,
                        tuple(alert_types),
                        tuple(priority_ids),
                        use_local_snapshot=use_local_snapshot,
                        force_db_query=force_db_query,
                    )
                    prev_facts = prev_data.facts.copy()
                    if not prev_facts.empty:
                        prev_facts["event_date_ist"] = pd.to_datetime(prev_facts["event_date_ist"], errors="coerce")
                        prev_facts["event_ts_ist"] = pd.to_datetime(prev_facts.get("event_ts_ist"), errors="coerce")
                        prev_facts = prev_facts.dropna(subset=["event_date_ist"]).copy()
                        prev_enriched = prepare_enriched_facts(
                            facts=prev_facts,
                            client_map_df=client_map_df,
                            priority_client_ids=priority_ids,
                            modified_map_df=modified_map,
                            modification_mode=modification_mode,
                        )
                        if category_filter:
                            prev_enriched = prev_enriched[prev_enriched["effective_category"].isin(category_filter)].copy()
                        if source_filter:
                            prev_enriched = prev_enriched[prev_enriched["effective_source"].isin(source_filter)].copy()
                        if selected_channels:
                            prev_enriched = prev_enriched[
                                prev_enriched["channel"].astype(str).isin([str(x) for x in selected_channels])
                            ].copy()
                        if selected_client_ids:
                            prev_enriched = prev_enriched[prev_enriched["clientid"].isin(selected_client_ids)].copy()
                        if priority_focus == "priority_only":
                            prev_enriched = prev_enriched[prev_enriched["is_priority_client"] == 1].copy()
                        elif priority_focus == "non_priority_only":
                            prev_enriched = prev_enriched[prev_enriched["is_priority_client"] == 0].copy()

                vehicle_daily, client_daily, alert_daily = build_daily_aggregates(enriched)
                rev_tabs = st.tabs(
                    [
                        "Executive Overview",
                        "Client Analytics",
                        "Hardware Analytics",
                        "Alert Analytics",
                        "Model Accuracy Lab",
                    ]
                )

                with rev_tabs[0]:
                    total_clients = count_distinct_clients(
                        enriched,
                        client_map_df,
                        id_col="clientid",
                        allowed_client_ids=active_client_scope_ids,
                    )
                    if total_clients == 0:
                        total_clients = int(enriched["clientid"].nunique())
                    total_vehicles = int(enriched["uniqueid"].nunique())
                    total_alerts = int(len(enriched))
                    period_days = max(enriched["event_date_ist"].dt.date.nunique(), 1)
                    alerts_per_vehicle_day = (
                        total_alerts / max(total_vehicles * period_days, 1)
                    )

                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("Active Clients", total_clients)
                    c2.metric("Active Vehicles", total_vehicles)
                    c3.metric("Generated Alerts", total_alerts)
                    c4.metric("Alerts/Vehicle/Day", round(alerts_per_vehicle_day, 4))

                    pr = enriched[enriched["is_priority_client"] == 1].copy()
                    npr = enriched[enriched["is_priority_client"] == 0].copy()
                    pr_val = safe_ratio(pr["is_reviewed_universe"].sum(), len(pr)) if len(pr) else float("nan")
                    npr_val = safe_ratio(npr["is_reviewed_universe"].sum(), len(npr)) if len(npr) else float("nan")
                    pr_gt = safe_ratio(
                        pr["is_validated_true"].sum() + pr["is_reason59"].sum(),
                        pr["is_validated_true"].sum() + pr["is_reason59"].sum() + pr["is_manual_false"].sum(),
                    ) if len(pr) else float("nan")
                    npr_gt = safe_ratio(
                        npr["is_validated_true"].sum() + npr["is_reason59"].sum(),
                        npr["is_validated_true"].sum() + npr["is_reason59"].sum() + npr["is_manual_false"].sum(),
                    ) if len(npr) else float("nan")
                    p1, p2 = st.columns(2)
                    p1.metric(
                        "Priority Clients: Validation / GT Accuracy",
                        f"{pct_text(pr_val)} / {pct_text(pr_gt)}",
                    )
                    p2.metric(
                        "Non-Priority: Validation / GT Accuracy",
                        f"{pct_text(npr_val)} / {pct_text(npr_gt)}",
                    )

                    compare_label = None
                    curr_slice = enriched.copy()
                    prev_slice = pd.DataFrame()
                    if compare_mode == "previous_period" and not prev_enriched.empty:
                        compare_label = "Previous Equal-Length Period"
                        prev_slice = prev_enriched.copy()
                    elif compare_mode == "wow":
                        compare_label = "WoW (last 7d vs prior 7d)"
                        max_day = enriched["event_date_ist"].max()
                        curr_start = max_day - pd.Timedelta(days=6)
                        prev_start = max_day - pd.Timedelta(days=13)
                        prev_end = max_day - pd.Timedelta(days=7)
                        curr_slice = enriched[
                            (enriched["event_date_ist"] >= curr_start)
                            & (enriched["event_date_ist"] <= max_day)
                        ].copy()
                        prev_slice = enriched[
                            (enriched["event_date_ist"] >= prev_start)
                            & (enriched["event_date_ist"] <= prev_end)
                        ].copy()
                    elif compare_mode == "mom":
                        compare_label = "MoM (latest month vs previous month)"
                        tmp_month = enriched.copy()
                        tmp_month["month_start_ist"] = tmp_month["event_date_ist"].dt.to_period("M").dt.start_time
                        months = sorted(tmp_month["month_start_ist"].dropna().unique().tolist())
                        if len(months) >= 2:
                            curr_month = months[-1]
                            prev_month = months[-2]
                            curr_slice = tmp_month[tmp_month["month_start_ist"] == curr_month].copy()
                            prev_slice = tmp_month[tmp_month["month_start_ist"] == prev_month].copy()
                        else:
                            prev_slice = pd.DataFrame()

                    if compare_label and not prev_slice.empty and not curr_slice.empty:
                        curr_tot = pd.DataFrame(
                            [
                                {
                                    "scope": "all",
                                    "generated_alerts": len(curr_slice),
                                    "active_vehicles": curr_slice["uniqueid"].nunique(),
                                    "reviewed_alerts": curr_slice["is_reviewed_universe"].sum(),
                                }
                            ]
                        )
                        prev_tot = pd.DataFrame(
                            [
                                {
                                    "scope": "all",
                                    "generated_alerts": len(prev_slice),
                                    "active_vehicles": prev_slice["uniqueid"].nunique(),
                                    "reviewed_alerts": prev_slice["is_reviewed_universe"].sum(),
                                }
                            ]
                        )
                        deltas = add_period_deltas(
                            curr_tot,
                            prev_tot,
                            key_cols=["scope"],
                            value_cols=["generated_alerts", "active_vehicles", "reviewed_alerts"],
                        )
                        st.markdown(f"**Comparison Delta: {compare_label}**")
                        st.dataframe(
                            deltas[
                                [
                                    "generated_alerts",
                                    "generated_alerts_delta",
                                    "generated_alerts_delta_pct",
                                    "active_vehicles",
                                    "active_vehicles_delta",
                                    "active_vehicles_delta_pct",
                                    "reviewed_alerts",
                                    "reviewed_alerts_delta",
                                    "reviewed_alerts_delta_pct",
                                ]
                            ],
                            use_container_width=True,
                        )

                    window_start = enriched["event_ts_ist"].min()
                    window_end = enriched["event_ts_ist"].max()
                    new_clients = compute_new_clients(enriched, window_start, window_end)
                    st.markdown("**New Clients Onboarded**")
                    st.caption(
                        "Definition: clients whose first-seen alert timestamp falls in the selected window."
                    )
                    st.metric("New Clients", int(new_clients["clientid"].nunique()) if not new_clients.empty else 0)
                    if not new_clients.empty:
                        new_clients_named = attach_client_names(new_clients, client_map_df, id_col="clientid")
                        st.dataframe(new_clients_named, use_container_width=True)
                        download_df(
                            new_clients_named,
                            "Download New Clients CSV",
                            "revamp_new_clients.csv",
                            "download_revamp_new_clients_csv",
                        )

                    spikes = detect_spikes(
                        alert_daily.rename(columns={"effective_alerttype": "alerttype"}),
                        group_col="alerttype",
                    )
                    st.markdown("**Top Spikes**")
                    if spikes.empty:
                        st.info("No spike detected with current z-score threshold.")
                    else:
                        st.dataframe(
                            spikes[["event_date_ist", "alerttype", "generated_alerts", "z_score"]].head(20),
                            use_container_width=True,
                        )

                    persistent = compute_persistent_hardware_issues(enriched)
                    st.markdown("**Top Persistent Hardware Issues**")
                    if persistent.empty:
                        st.info("No persistent issues for current thresholds.")
                    else:
                        st.dataframe(persistent.head(20), use_container_width=True)

                with rev_tabs[1]:
                    st.caption(
                        "Client-level analytics includes per-client volume, validation, category mix, deltas and health score."
                    )
                    client_summary = (
                        enriched.groupby(["clientid", "client_name", "is_priority_client"], as_index=False)
                        .agg(
                            generated_alerts=("alarmid", "count"),
                            active_vehicles=("uniqueid", "nunique"),
                            hardware_alerts=("is_hardware_alert", "sum"),
                            safety_alerts=("is_safety_alert", "sum"),
                            reviewed_alerts=("is_reviewed_universe", "sum"),
                            validated_alerts=("is_validated", "sum"),
                        )
                        .sort_values("generated_alerts", ascending=False)
                    )
                    client_summary["alerts_per_day"] = safe_ratio(
                        client_summary["generated_alerts"], period_days
                    )
                    client_summary["alerts_per_vehicle_day"] = safe_ratio(
                        client_summary["generated_alerts"],
                        client_summary["active_vehicles"] * period_days,
                    )
                    client_summary["hardware_share"] = safe_ratio(
                        client_summary["hardware_alerts"], client_summary["generated_alerts"]
                    )
                    client_summary["validation_rate_full"] = safe_ratio(
                        client_summary["reviewed_alerts"], client_summary["generated_alerts"]
                    )
                    client_summary["validation_rate_label_only"] = safe_ratio(
                        client_summary["validated_alerts"], client_summary["generated_alerts"]
                    )
                    client_summary["client_display"] = (
                        client_summary["client_name"].astype(str)
                        + " ("
                        + client_summary["clientid"].astype(str)
                        + ")"
                    )
                    show_plotly(
                        px.bar(
                            client_summary.head(20).sort_values("generated_alerts", ascending=True),
                            x="generated_alerts",
                            y="client_display",
                            orientation="h",
                            title="Top Clients by Alert Volume",
                        ),
                        use_container_width=True,
                    )
                    st.dataframe(client_summary, use_container_width=True)
                    download_df(
                        client_summary,
                        "Download Client Analytics (Revamp) CSV",
                        "revamp_client_analytics.csv",
                        "download_revamp_client_analytics_csv",
                    )

                    health = compute_client_health(enriched)
                    st.markdown("**Client Health Score (Needs Attention)**")
                    st.caption(
                        "Score combines hardware_issue_rate, offline_rate, camera_blocked_rate, missing_video_rate, and validation_rate_full."
                    )
                    if health.empty:
                        st.info("No client health data.")
                    else:
                        st.dataframe(health.head(10), use_container_width=True)
                        download_df(
                            health,
                            "Download Client Health CSV",
                            "revamp_client_health.csv",
                            "download_revamp_client_health_csv",
                        )

                with rev_tabs[2]:
                    st.caption(
                        "Hardware analytics highlights affected vehicles, persistence, integrity issues, and root-cause clusters."
                    )
                    sd_codes = {"mainMemoryFault", "memoryCardFailure"}
                    selected_sd_codes = sorted(sd_codes.intersection(set(alert_types)))
                    if selected_sd_codes:
                        st.caption(
                            "SD-card related alert codes in current filter: "
                            + ", ".join(alert_label(c) for c in selected_sd_codes)
                        )
                    else:
                        st.warning(
                            "SD-card related alerts are currently filtered out. "
                            "Include `mainMemoryFault` and/or `memoryCardFailure` in Alert Types."
                        )
                    hw = enriched[enriched["is_hardware_alert"] == 1].copy()
                    vehicles_with_hw = hw["uniqueid"].nunique()
                    total_vehicles_scope = max(enriched["uniqueid"].nunique(), 1)
                    pct_vehicle_hw = vehicles_with_hw / total_vehicles_scope
                    vehicle_days = max(
                        enriched.groupby(["event_date_ist", "uniqueid"]).ngroups,
                        1,
                    )
                    hw_per_100_vehicle_days = (len(hw) / vehicle_days) * 100
                    c1, c2, c3 = st.columns(3)
                    c1.metric("% Vehicles With >=1 Hardware Alert", f"{pct_vehicle_hw*100:.2f}%")
                    c2.metric("Hardware Alerts / 100 Vehicle-Days", round(hw_per_100_vehicle_days, 2))
                    c3.metric("Hardware Alerts", int(len(hw)))

                    if not hw.empty:
                        hw_types = (
                            hw.groupby("effective_alerttype", as_index=False)
                            .agg(
                                alerts=("alarmid", "count"),
                                affected_vehicles=("uniqueid", "nunique"),
                            )
                            .sort_values("alerts", ascending=False)
                        )
                        hw_types["hardware_alert"] = hw_types["effective_alerttype"].map(alert_label)
                        show_plotly(
                            px.bar(
                                hw_types.head(15).sort_values("alerts", ascending=True),
                                x="alerts",
                                y="hardware_alert",
                                orientation="h",
                                title="Top Hardware Alert Types",
                            ),
                            use_container_width=True,
                        )
                        st.dataframe(hw_types, use_container_width=True)
                    persistent_hw = compute_persistent_hardware_issues(enriched, min_distinct_days=3, lookback_days=30)
                    if persistent_hw.empty:
                        st.info("No persistent hardware issues for configured threshold.")
                    else:
                        st.markdown("**Persistent Hardware Issues (Ops Action List)**")
                        st.dataframe(persistent_hw.head(50), use_container_width=True)
                        download_df(
                            persistent_hw,
                            "Download Ops Action List CSV",
                            "revamp_ops_action_list.csv",
                            "download_revamp_ops_action_csv",
                        )
                    clusters = compute_hardware_clusters(enriched)
                    if not clusters.empty:
                        st.markdown("**Root-Cause Clusters (Vehicle-Level)**")
                        st.dataframe(clusters.head(100), use_container_width=True)

                    # Outage/offline recovery proxy
                    offline_types = {"outage", "dashcamOffline"}
                    reconnect_type = {"deviceConnected"}
                    hw_events = enriched[
                        enriched["effective_alerttype"].isin(offline_types | reconnect_type)
                    ].copy()
                    if not hw_events.empty:
                        hw_events = hw_events.sort_values(["uniqueid", "event_ts_ist"])
                        episodes = []
                        for uid, g in hw_events.groupby("uniqueid"):
                            g = g.sort_values("event_ts_ist")
                            pending_offline = None
                            for _, row in g.iterrows():
                                at = row["effective_alerttype"]
                                ts = row["event_ts_ist"]
                                if at in offline_types:
                                    pending_offline = ts
                                elif at in reconnect_type and pending_offline is not None:
                                    recovery_min = (ts - pending_offline).total_seconds() / 60.0
                                    episodes.append(
                                        {
                                            "uniqueid": uid,
                                            "offline_start": pending_offline,
                                            "reconnected_at": ts,
                                            "recovery_minutes": recovery_min,
                                        }
                                    )
                                    pending_offline = None
                        if episodes:
                            episodes_df = pd.DataFrame(episodes)
                            summary = (
                                episodes_df.groupby("uniqueid", as_index=False)
                                .agg(
                                    offline_episodes=("recovery_minutes", "count"),
                                    avg_recovery_minutes=("recovery_minutes", "mean"),
                                )
                                .sort_values("offline_episodes", ascending=False)
                            )
                            st.markdown("**Offline Episodes & Time-To-Recovery (Proxy)**")
                            st.dataframe(summary.head(100), use_container_width=True)

                with rev_tabs[3]:
                    st.caption(
                        "Alert analytics includes trend spikes, category distribution, hardware-safety correlation and false alert pressure."
                    )
                    trend_by_cat = (
                        enriched.groupby(["event_date_ist", "effective_category"], as_index=False)
                        .agg(generated_alerts=("alarmid", "count"))
                    )
                    show_plotly(
                        px.line(
                            trend_by_cat,
                            x="event_date_ist",
                            y="generated_alerts",
                            color="effective_category",
                            markers=True,
                            title="Alert Trend by Category",
                        ),
                        use_container_width=True,
                    )
                    spikes = detect_spikes(
                        alert_daily.rename(columns={"effective_alerttype": "alerttype"}),
                        group_col="alerttype",
                    )
                    st.markdown("**Spike Alerts (Z-score)**")
                    if spikes.empty:
                        st.info("No spikes found.")
                    else:
                        st.dataframe(spikes[["event_date_ist", "alerttype", "generated_alerts", "z_score"]], use_container_width=True)

                    corr_scope = st.selectbox(
                        "Correlation Scope",
                        ["client-day", "global-day"],
                        index=0,
                        key="revamp_corr_scope",
                    )
                    corr = compute_hw_safety_correlations(
                        enriched,
                        group_by_client=(corr_scope == "client-day"),
                    )
                    st.markdown("**Hardware vs Safety Correlations**")
                    if corr.empty:
                        st.info("Insufficient data for correlation.")
                    else:
                        st.dataframe(corr.head(100), use_container_width=True)

                    window_min = st.slider(
                        "Time-Window Co-occurrence (minutes)",
                        min_value=1,
                        max_value=60,
                        value=10,
                        key="revamp_co_window",
                    )
                    coocc = compute_time_window_cooccurrence(enriched, window_minutes=window_min)
                    st.markdown("**Safety Alerts near Hardware Alerts**")
                    if coocc.empty:
                        st.info("No co-occurrence result for current filters.")
                    else:
                        st.dataframe(coocc, use_container_width=True)

                    false_pressure = (
                        enriched.groupby("effective_alerttype", as_index=False)
                        .agg(
                            generated_alerts=("alarmid", "count"),
                            manual_false_alerts=("is_manual_false", "sum"),
                            invalidated_alerts=("is_reason59", "sum"),
                        )
                        .sort_values("generated_alerts", ascending=False)
                    )
                    false_pressure["false_pressure_rate"] = safe_ratio(
                        false_pressure["manual_false_alerts"] + false_pressure["invalidated_alerts"],
                        false_pressure["generated_alerts"],
                    )
                    st.markdown("**False Alert Pressure by Alert Type**")
                    st.dataframe(false_pressure, use_container_width=True)

                    inactive = enriched[enriched["effective_alerttype"] == "inactiveVTAlert"].copy()
                    st.metric("InactiveVTAlert Count", int(len(inactive)))

                with rev_tabs[4]:
                    st.caption(
                        "Model Accuracy Lab compares methods A-E with configurable formula behavior and coverage."
                    )
                    m1, m2, m3 = st.columns(3)
                    method = m1.selectbox("Accuracy Method", ["A", "B", "C", "D", "E"], index=0)
                    include_manual = m2.checkbox("Include manual deletes in FP", value=True)
                    treat_invalidated_tn = m3.checkbox("Treat invalidated as TN", value=True)
                    m4, m5 = st.columns(2)
                    restrict_reviewed = m4.checkbox("Restrict to reviewed universe", value=True)
                    unknown_negative = m5.checkbox("Unknown as negative (if unrestricted)", value=True)
                    cfg = AccuracyMethodConfig(
                        method=method,
                        include_manual_deletes_in_fp=include_manual,
                        treat_invalidated_as_tn=treat_invalidated_tn,
                        restrict_to_reviewed_universe=restrict_reviewed,
                        unknown_as_negative_when_unrestricted=unknown_negative,
                    )
                    summary = compute_accuracy_metrics(enriched, cfg)
                    summary_df = pd.DataFrame([summary])
                    st.markdown("**Selected Method Summary**")
                    st.dataframe(summary_df, use_container_width=True)

                    compare_rows = []
                    for m in ["A", "B", "C", "D", "E"]:
                        m_cfg = AccuracyMethodConfig(
                            method=m,
                            include_manual_deletes_in_fp=include_manual,
                            treat_invalidated_as_tn=treat_invalidated_tn,
                            restrict_to_reviewed_universe=restrict_reviewed,
                            unknown_as_negative_when_unrestricted=unknown_negative,
                        )
                        r = compute_accuracy_metrics(enriched, m_cfg)
                        r["method"] = m
                        compare_rows.append(r)
                    compare_df = pd.DataFrame(compare_rows)
                    st.markdown("**Method Comparison (A-E)**")
                    st.dataframe(compare_df, use_container_width=True)

                    group_option = st.selectbox(
                        "Breakdown By",
                        ["effective_alerttype", "effective_category", "client_display", "is_priority_client", "channel", "effective_source"],
                        index=0,
                    )
                    breakdown_input = enriched.copy()
                    if group_option == "client_display":
                        breakdown_input["client_display"] = (
                            breakdown_input["client_name"].astype(str)
                            + " ("
                            + breakdown_input["clientid"].astype(str)
                            + ")"
                        )
                    breakdown = compute_accuracy_breakdown(
                        breakdown_input,
                        cfg,
                        group_cols=[group_option],
                    )
                    st.markdown("**Breakdown Table**")
                    st.dataframe(breakdown, use_container_width=True)

                    download_df(
                        compare_df,
                        "Download Accuracy Method Comparison CSV",
                        "revamp_accuracy_method_comparison.csv",
                        "download_revamp_accuracy_compare_csv",
                    )
                    download_df(
                        breakdown,
                        "Download Accuracy Breakdown CSV",
                        "revamp_accuracy_breakdown.csv",
                        "download_revamp_accuracy_breakdown_csv",
                    )

        log_step("revamp", "run_done", days=core_days, rows=len(facts))


# ---------------------------------
# Raw Table (only when core is requested)
# ---------------------------------
if (
    visible_panel == "All Panels"
    and (
        st.session_state["run_fleet"]
        or st.session_state["run_algo"]
        or st.session_state["run_validation"]
        or st.session_state["run_reliability"]
        or st.session_state["run_ops"]
        or st.session_state["run_report"]
        or st.session_state["run_revamp"]
    )
):
    log_step("raw_tables", "run_start", days=days)
    data, _ = load_core_data(
        start_date,
        end_date,
        tuple(alert_types),
        tuple(priority_ids),
        use_local_snapshot=use_local_snapshot,
        force_db_query=force_db_query,
    )
    daily = data.daily_alerttype.copy()
    if "event_date_ist" in daily.columns:
        daily["event_date_ist"] = pd.to_datetime(daily["event_date_ist"], errors="coerce")
    st.subheader("Raw Tables")
    st.dataframe(
        daily.sort_values(["event_date_ist", "alerttype"], ascending=[False, True]),
        use_container_width=True,
    )
    log_step("raw_tables", "run_done", rows=len(daily))
