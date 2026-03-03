# VT Metabase Setup (Native Tables Only)

You asked for native SQL only (no `analytics.fact_alerts_enriched`).
This guide uses:
- `/Users/wet_bed/Documents/New project/sql/vt_metabase_native_query_pack.sql`

Table names in this pack are already mapped to your latest naming:
- `vt_alerts` (base alerts; earlier `vt_alert_table`)
- `ss_validated_vt_alerts`
- `ss_vt_alert_labels`
- `ss_false_safety_alerts_vt`
- `ss_modified_vt_alerts_table`

If Metabase is connected to a different default schema/database, prefix table names manually:
- Example: `aimm.vt_alerts` or `taabi_shared.vt_alerts`

## Very Important (how this pack works)
Each question has 2 parts:
1. `BASE_NATIVE_ENRICHED_CTE`
2. One query block (`Q01`, `Q02`, ...)

In Metabase SQL editor:
- Paste `BASE_NATIVE_ENRICHED_CTE`
- Immediately paste one `Qxx` block below it
- Run

You must do this for every card.

---

## Variables to configure in Metabase
Required:
- `start_date` = Date
- `end_date` = Date

Date input accepted (all work now):
- `2026-01-01`
- `01-01-2026`
- `2026/01/01`

Optional:
- `window_minutes` = Number (default 10)
- `min_persistent_days` = Number (default 3)
- `min_points` = Number (default 7)

---

## Exact Question Headings + Query Block + Visualization

1. **VT | Executive KPI Snapshot (Native)**
- Query: `Q01`
- Viz: Number cards / one-row table

2. **VT | Active Clients Monthly (Native)**
- Query: `Q02`
- Viz: Line chart (`month_start_ist` vs `active_clients`)

3. **VT | New Clients Onboarded (Native)**
- Query: `Q03`
- Viz: Table

4. **VT | Client Analytics Table (Native)**
- Query: `Q04`
- Viz: Table

5. **VT | Weekly Movement WoW (Native)**
- Query: `Q05`
- Viz: Line or Table

6. **VT | Monthly Movement MoM (Native)**
- Query: `Q06`
- Viz: Line or Table

7. **VT | Modified Alerts Transition Weekly (Native)**
- Query: `Q07`
- Viz: Table

8. **VT | Validation Coverage Weekly All vs Priority (Native)**
- Query: `Q08`
- Viz: Line (`week_start_ist`, series=`scope`, value=`validation_rate_full`)

9. **VT | Priority Deleted by Alert Type (Native)**
- Query: `Q09`
- Viz: Horizontal bar (`manual_deleted_rate`)

10. **VT | Accuracy Trend Daily All vs Priority (Native)**
- Query: `Q10`
- Viz: Line (`event_date_ist`, series=`scope`, value=`accuracy_ground_truth`)

11. **VT | Per-Alert Accuracy Snapshot (Native)**
- Query: `Q11`
- Viz: Table / Horizontal bar

12. **VT | Hardware KPI Snapshot (Native)**
- Query: `Q12`
- Viz: Number cards

13. **VT | Top Hardware Alert Types (Native)**
- Query: `Q13`
- Viz: Horizontal bar (`hardware_alerts`)

14. **VT | Persistent Hardware Issues Ops List (Native)**
- Query: `Q14`
- Viz: Table

15. **VT | Alert Trend by Category (Native)**
- Query: `Q15`
- Viz: Line (`event_date_ist`, series=`category`)

16. **VT | Correlation Client-Day Scope (Native)**
- Query: `Q16`
- Viz: Table

17. **VT | Correlation Global-Day Scope (Native)**
- Query: `Q17`
- Viz: Table

18. **VT | Time Window Co-occurrence (Native)**
- Query: `Q18`
- Viz: Table

19. **VT | False Pressure by Alert Type (Native)**
- Query: `Q19`
- Viz: Horizontal bar (`false_pressure_rate`)

20. **VT | Data Reliability Trend (Native)**
- Query: `Q20`
- Viz: Line (`missing_video_rate`, `missing_gps_rate`, `missing_speed_rate`)

---

## Dashboard build order (recommended)
1. Executive + Growth: Q01, Q02, Q03, Q04, Q05, Q06
2. Validation + Accuracy: Q08, Q10, Q11
3. Modified + Hardware: Q07, Q12, Q13, Q14
4. Alert + Reliability: Q15, Q16, Q17, Q18, Q19, Q20

---

## Formatting rules in Metabase
- For rates (`*_rate`, `accuracy_*`, `validation_*`): set format = Percent (2 decimals)
- For counts: integer / compact display
- For long tables: sort descending by key metric

---

## If query feels slow
- Use smaller date range first (7d/30d)
- Then expand
- Keep `Q03` (new clients) and correlations for narrower windows when needed
