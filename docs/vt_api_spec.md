# VT Analytics API Spec (Revamp)

This is the contract for a cached analytics API layer over `analytics.fact_alerts_enriched` and related aggregates.

## Common Query Parameters
- `start_date` (`YYYY-MM-DD`, IST, required)
- `end_date` (`YYYY-MM-DD`, IST, required)
- `client_ids` (comma separated, optional)
- `priority_only` (`true|false`, default `false`)
- `categories` (comma separated from `dms,adas,hardware alerts,misc`, optional)
- `alert_types` (comma separated, optional)
- `source` (`Mettax|Taabi|Unknown`, optional)
- `channel` (optional)
- `tz` (default `Asia/Kolkata`)
- `compare` (`none|previous_period|wow|mom`, default `none`)

## Response Envelope
```json
{
  "meta": {
    "start_date": "2026-01-01",
    "end_date": "2026-01-31",
    "tz": "Asia/Kolkata",
    "compare": "mom",
    "cache_hit": true,
    "generated_at": "2026-02-24T12:34:56+05:30"
  },
  "data": {}
}
```

## Endpoints

### `GET /v1/vt/overview`
Executive KPI block.
- Returns:
  - active clients
  - new clients onboarded
  - active vehicles
  - generated alerts
  - alerts/vehicle/day
  - priority client KPI subset

### `GET /v1/vt/clients`
Client table + deltas + score.
- Returns per client:
  - `clientid`, `client_name`, `is_priority`
  - `generated_alerts`, `alerts_per_day`, `alerts_per_vehicle_day`
  - `hardware_share`, `safety_share`
  - `validation_rate_full`
  - `health_risk_score`, `recommended_focus`
  - compare deltas (`_delta`, `_delta_pct`)

### `GET /v1/vt/clients/new`
New client onboarding list in selected window.
- Returns:
  - `clientid`, `client_name`, `first_seen_ts_ist`, `vehicles_at_first_seen`

### `GET /v1/vt/hardware`
Hardware ops metrics + persistence.
- Returns:
  - `% vehicles with >=1 hardware alert`
  - `hardware alerts per 100 vehicle-days`
  - top hardware alerttypes by volume / affected vehicles
  - integrity score distribution

### `GET /v1/vt/hardware/persistent`
Persistent hardware issue action list.
- Params:
  - `min_days` (default `3`)
  - `lookback_days` (default `30`)
- Returns:
  - `clientid`, `client_name`, `uniqueid`, `alerttype`, `distinct_days`, `alert_count`, `persistence_score`, `last_seen`

### `GET /v1/vt/alerts/trends`
Alert trends and spikes.
- Returns:
  - daily counts by `alerttype` and `category`
  - spike flags (`z_score`, `is_spike`)

### `GET /v1/vt/alerts/correlation`
Hardware vs safety correlation.
- Params:
  - `scope` (`global|client`, default `client`)
  - `time_window_min` (default `10`)
- Returns:
  - pairwise correlations
  - day-level co-occurrence rate
  - time-window co-occurrence rate

### `GET /v1/vt/accuracy`
Accuracy method output (A-E).
- Params:
  - `method` (`A|B|C|D|E`, required)
  - `include_manual_deletes_in_fp` (`true|false`)
  - `treat_invalidated_as_tn` (`true|false`)
  - `restrict_to_reviewed_universe` (`true|false`)
  - `unknown_as_negative_when_unrestricted` (`true|false`)
  - `stratify_cols` (for method D, default `clientid,effective_alerttype`)
- Returns:
  - confusion matrix counts
  - precision/recall/F1/accuracy
  - coverage
  - optional CI (method D)

### `GET /v1/vt/accuracy/breakdown`
Breakdowns by dimensions.
- Params:
  - `group_by` (`client|priority|alerttype|category|channel|source`)
  - plus all `/accuracy` method params

### `GET /v1/vt/exports/ops-action-list`
CSV-oriented action list export.
- Returns rows:
  - `clientid`, `client_name`, `uniqueid`, `issue_type`, `persistence_score`, `last_seen`, `suggested_action`

## Caching Policy
- Redis key pattern:
  - `vt:{endpoint}:{hash(filters)}`
- TTL:
  - `overview/clients/hardware/alerts`: 10 min
  - `accuracy`: 5 min
  - `exports`: 15 min
- Invalidation:
  - scheduled refresh after materialized view refresh.

