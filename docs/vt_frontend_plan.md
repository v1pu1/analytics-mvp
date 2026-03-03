# VT Dashboard Frontend Structure + State Plan

## Global State
- `filters`:
  - `start_date`, `end_date`, `client_ids`, `priority_only`, `categories`, `alert_types`, `channel`, `source`
- `accuracy_config`:
  - `method`, toggles (`include_manual_deletes_in_fp`, `treat_invalidated_as_tn`, `restrict_to_reviewed_universe`, `unknown_as_negative_when_unrestricted`)
- `display`:
  - `mode` (`Report Flow` or `Section-wise`)
  - `compare` (`none|previous_period|wow|mom`)
  - `modification_mode` (`keep_original|exclude_reassigned|reattribute_if_available`)

## Pages / Sections
1. **Executive Overview**
2. **Client Analytics**
3. **Hardware Analytics**
4. **Alert Analytics**
5. **Model Accuracy Lab**

## Data Loading Strategy
- One canonical facts fetch per filter set.
- Derived datasets computed in memory:
  - enriched facts
  - daily aggregates
  - spikes, correlations, persistence
  - accuracy summaries + breakdowns
- Optional pre-aggregates from MVs for speed.

## Interaction Rules
- Global filters trigger cache-key change.
- Accuracy method toggles recompute metrics client-side from enriched facts.
- Table drilldowns keep same global filters and add local filters.
- CSV exports always include:
  - date range
  - method config (for accuracy exports)
  - compare mode

## Performance Defaults
- default date range: last 7 days
- initial view uses cached snapshot
- long windows (`>90d`) require explicit user action

## Error/Quality UX
- Show “coverage warning” badge when validation coverage low.
- Show “data quality warning” when join completeness drops:
  - missing client name map
  - high unknown alerttype/category share
  - duplicate alarmid rates above threshold

