# VT Safety Intelligence Dashboard

Production-oriented analytics dashboard focused on alert trustworthiness for VT safety systems.

## What it covers

- Accuracy by alert type (validated only)
- Validation coverage
- Alert reassignment rates (on generated + on validated)
- False alert rates (validated denominator + generated denominator)
- Manual false/invalid tracking (`reason='59'` surfaced separately)
- Priority-client view vs all-client view
- Reliability metrics (missing video/GPS/speed, VOD request success)

## Project structure

- `app.py`: Streamlit dashboard (visualization only)
- `src/metrics.py`: reusable metric computation layer (SQL + chunking)
- `src/revamp_analytics.py`: revamp analytics engine (accuracy methods A-E, spikes, correlations, persistence)
- `src/api_service.py`: API-ready service layer payload builders
- `src/alert_catalog.py`: canonical alert type catalog (name/source/category/description)
- `src/db.py`: DB engine
- `src/config.py`: defaults and constants
- `sql/materialized_views.sql`: optional pre-aggregate DDL
- `sql/vt_revamp_views.sql`: canonical dim/fact views + materialized views + indexes
- `sql/vt_revamp_example_queries.sql`: query examples (last7d, priority, per-alert accuracy)
- `sql/vt_data_quality_checks.sql`: data validation queries
- `docs/vt_api_spec.md`: API endpoint contract
- `docs/vt_metric_dictionary.md`: metric definitions + pitfalls
- `docs/vt_accuracy_interpretation.md`: ops guide for interpreting accuracy
- `docs/vt_frontend_plan.md`: frontend component/state plan
- `src/tests/test_accuracy_lab.py`: unit tests for accuracy methods

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
streamlit run app.py
```

## Optional environment overrides

```bash
export VT_DB_HOST=4.247.151.69
export VT_DB_PORT=5436
export VT_DB_NAME=postgres
export VT_DB_USER=ds_user
export VT_DB_PASSWORD='LiveDS@2025'
```

## Metric definitions implemented

- `accuracy_validated = validated_true_alerts / validated_alerts`
- `validation_rate = validated_alerts / generated_alerts`
- `reassign_rate_on_generated = reassigned_alerts / generated_alerts`
- `reassign_rate_on_validated = reassigned_alerts / validated_alerts`
- `false_rate_on_validated = validated_false_alerts / validated_alerts`
- `false_rate_on_generated = validated_false_alerts / generated_alerts`
- `manual_false_rate_on_generated = manual_false_alerts / generated_alerts`
- All time handling uses IST via `timezone('Asia/Kolkata', to_timestamp(ts))`

## Chunking strategy

- Queries run in day-sized IST windows for selected lookback (7/30/90)
- Each day window is fetched independently and concatenated in Python
- No all-time scans in dashboard path

## Notes

- `vt_alert_table.status` (1/0) is retained as a proxy metric (`status_true_rate`) and kept separate from validated accuracy.
- `false_safety_alerts_vt.reason='59'` is shown as a distinct manual invalidation lens.

## Accuracy Method Lab

The revamp includes methods `A-E` with configurable toggles:
- include manual deletes in FP
- treat invalidated as TN
- restrict to reviewed universe
- weighted (stratified) correction mode

Run tests:

```bash
python -m unittest src.tests.test_accuracy_lab -v
```
