# VT Metric Dictionary (Revamp)

## Canonical Terms
- **Generated Alert**: deduped `alarmid` from `vt_alert_table`.
- **Reviewed Alert (full universe)**: alert appears in either `validated_vt_alerts` or `false_safety_alerts_vt`.
- **Manual Delete**: `false_safety_alerts_vt.reason` not in invalidated set.
- **Invalidated**: `reason` in (`59`, `invalidated`, `invalidate`, `model_invalidated`, `model deleted`).
- **Priority Client**: client in configured priority list.

## Time and Timezone
- All dashboard date logic is IST (`Asia/Kolkata`).
- `ts` auto-normalized:
  - if `ts >= 1e12`, interpret as milliseconds
  - else seconds

## Client-Level Metrics
- `active_clients`: distinct `clientid` in range.
- `new_clients_onboarded`: clients whose first seen alert timestamp is in range.
- `active_vehicles`: distinct `uniqueid` in range.
- `alerts_per_day`: `generated_alerts / number_of_days`.
- `alerts_per_vehicle_day`: daily `(alerts / active_vehicles)` averaged over period.
- `validation_rate_full`: `reviewed_alerts / generated_alerts`.
- `validation_rate_label_only`: `validated_alerts / generated_alerts`.
- `hardware_share`: `hardware_alerts / generated_alerts`.

## Hardware Metrics
- `% vehicles with >=1 hardware alert`: vehicles with hardware alerts / active vehicles.
- `hardware alerts per 100 vehicle-days`: `(hardware_alerts / vehicle_days) * 100`.
- `persistent issue`: same `uniqueid + alerttype` on at least `N` distinct days in lookback window.
- `hardware integrity score` (per vehicle): `100 * (1 - hardware_issue_rate)` where issue is any hardware alert.

## Alert Metrics
- `share_of_alerts`: alerttype generated / total generated.
- `spike_z_score`: `(count - rolling_mean) / rolling_std` per alerttype.
- `cooccurrence_rate_by_day`: days with both hardware and safety alert / safety alert days.
- `time_window_cooccurrence_rate`: share of safety alerts with a hardware alert within ±T minutes on same vehicle.

## Accuracy Methods

### Method A: Strict reviewed-universe precision/recall
- Universe: reviewed alerts only.
- Configurable:
  - include manual deletes as FP-negative labels
  - treat invalidated as TN labels

### Method B: Operational (exclude manual deletes)
- Universe: reviewed alerts excluding manual deletes.
- Invalidated handling configurable.

### Method C: Status baseline (not true accuracy)
- `predicted_positive_rate = status_true / total`
- `validated_positive_rate = validated_true / reviewed`

### Method D: Weighted hybrid
- Method A style reviewed universe with stratified weighting.
- Weight per stratum = `generated_in_stratum / reviewed_in_stratum`.
- Includes approximate CI for accuracy.

### Method E: Custom formula builder
- Toggles:
  - include manual deletes in FP
  - treat invalidated as TN
  - restrict to reviewed universe
  - when unrestricted, unknown-label rows can be treated as negative

## Core Classification Flags
- `is_status_true`: model predicted positive (`status=1`).
- `is_validated_true`: CT validated true positive event.
- `is_validated_false`: CT-reviewed false via label table.
- `is_reason59`: false table invalidated bucket.
- `is_manual_false`: false table manual delete bucket.
- `review_universe_flag`: alert in validated table or false table.

## Known Pitfalls
- Accuracy without coverage is misleading. Always read with `validation_rate_full`.
- Method C is a baseline sanity signal, not an accuracy score.
- If reviewed sampling is skewed by client/alerttype, prefer Method D.
- Reassigned alerts can distort alerttype-level metrics; use re-attribution mode where available.

