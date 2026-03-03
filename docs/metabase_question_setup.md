# VT Metabase Setup (Beginner-Friendly)

This guide tells you exactly:
1. What to name each Metabase question (card)
2. Which SQL block to paste
3. How to set variables
4. Which chart type to use
5. How to build the final dashboard

## Files you need
- SQL pack: `/Users/wet_bed/Documents/New project/sql/vt_metabase_query_pack.sql`
- Base views (run once first): `/Users/wet_bed/Documents/New project/sql/vt_revamp_views.sql`

---

## Step 0: Run base SQL once (important)
Before creating Metabase cards, run:
- `/Users/wet_bed/Documents/New project/sql/vt_revamp_views.sql`

This creates:
- `analytics.dim_alert_type`
- `analytics.dim_client`
- `analytics.fact_alerts_enriched`
- aggregate MVs

Without this, dashboard queries will fail.

---

## Step 1: How to create one Metabase SQL question
For every query below:
1. Open Metabase → **New** → **SQL query**
2. Select your Postgres database
3. Open `/Users/wet_bed/Documents/New project/sql/vt_metabase_query_pack.sql`
4. Copy one query block (`Q01`, `Q02`, etc.)
5. Paste into Metabase SQL editor
6. Click **Run**
7. Metabase will detect variables (like `{{start_date}}`, `{{end_date}}`)
8. Set variable types exactly (see section below)
9. Choose visualization type
10. Save question with exact heading name from this guide

---

## Step 2: Variable types (same for almost all queries)
Required:
- `start_date` → **Date**
- `end_date` → **Date**

Optional (only in specific queries):
- `window_minutes` → **Number** (default `10`)
- `min_persistent_days` → **Number** (default `3`)
- `min_points` → **Number** (default `7`)

---

## Step 3: Exact question headings + chart type + SQL block

## A) Executive + Growth

1. **VT | Executive KPI Snapshot**
- SQL block: `Q01`
- Viz: **Number** (or table with one row)
- Use for cards: generated alerts, active clients, active vehicles, validation, GT accuracy

2. **VT | Active Clients Monthly**
- SQL block: `Q02`
- Viz: **Line chart**
- X-axis: `month_start_ist`
- Y-axis: `active_clients`

3. **VT | New Clients Onboarded (List)**
- SQL block: `Q03`
- Viz: **Table**
- Sort by: `first_seen_ts_ist` ascending

4. **VT | Client Analytics Table**
- SQL block: `Q04`
- Viz: **Table**
- Good columns to keep visible: `generated_alerts`, `active_vehicles`, `alerts_per_vehicle_day`, `validation_rate_full`, `accuracy_ground_truth`

5. **VT | Weekly Movement (WoW)**
- SQL block: `Q05`
- Viz: **Line chart** or **Table**
- For chart: use `week_start_ist` vs `generated_alerts`
- For deltas: table view with `*_wow_*` columns

6. **VT | Monthly Movement (MoM)**
- SQL block: `Q06`
- Viz: **Line chart** or **Table**
- For chart: use `month_start_ist` vs `generated_alerts`
- For deltas: table view with `*_mom_*` columns

---

## B) Modified / Validation

7. **VT | Modified Alerts Weekly Transition Map**
- SQL block: `Q07`
- Viz: **Table** (or stacked bar by week)
- Key fields: `old_alert_type`, `new_alert_type`, `modified_alerts`

8. **VT | Validation Coverage Weekly (All vs Priority)**
- SQL block: `Q08`
- Viz: **Line chart**
- X-axis: `week_start_ist`
- Series: `scope`
- Y-axis: `validation_rate_full`

9. **VT | Priority Deleted by Alert Type**
- SQL block: `Q09`
- Viz: **Horizontal bar**
- X-axis: `manual_deleted_rate`
- Y-axis: `alert_name`

---

## C) Accuracy

10. **VT | Accuracy Trend Daily (All vs Priority)**
- SQL block: `Q10`
- Viz: **Line chart**
- X-axis: `event_date_ist`
- Series: `scope`
- Y-axis: `accuracy_ground_truth`

11. **VT | Per-Alert Accuracy Snapshot**
- SQL block: `Q11`
- Viz: **Table** + optional **Bar chart**
- Recommended sort: `scope`, then `accuracy_ground_truth desc`

12. **VT | Accuracy Method Comparison (A/B/C)**
- SQL block: `Q12`
- Viz: **Table**
- Show: `precision`, `recall`, `f1`, `accuracy`, `coverage`

---

## D) Hardware Analytics

13. **VT | Hardware KPI Snapshot**
- SQL block: `Q13`
- Viz: **Number** / one-row table
- Includes: `% vehicles with hardware`, `hardware alerts / 100 vehicle-days`

14. **VT | Top Hardware Alert Types**
- SQL block: `Q14`
- Viz: **Horizontal bar**
- X-axis: `hardware_alerts`
- Y-axis: `alert_name`

15. **VT | Persistent Hardware Issues (Ops List)**
- SQL block: `Q15`
- Viz: **Table**
- Variable: `min_persistent_days`

16. **VT | Offline Episodes & Recovery Time**
- SQL block: `Q16`
- Viz: **Table**
- Sort by `offline_start_ist desc`

---

## E) Alert Analytics

17. **VT | Alert Trend by Category**
- SQL block: `Q17`
- Viz: **Line chart**
- X-axis: `event_date_ist`
- Series: `category`

18. **VT | Spike Detection (Z-score)**
- SQL block: `Q18`
- Viz: **Table**
- Sort by `z_score desc`

19. **VT | Correlation (Client-Day Scope)**
- SQL block: `Q19`
- Viz: **Table**
- Variable: `min_points`

20. **VT | Correlation (Global-Day Scope)**
- SQL block: `Q20`
- Viz: **Table**
- Variable: `min_points`

21. **VT | Time-Window Co-occurrence (Safety near Hardware)**
- SQL block: `Q21`
- Viz: **Table**
- Variable: `window_minutes`

22. **VT | False Pressure by Alert Type**
- SQL block: `Q22`
- Viz: **Horizontal bar**
- X-axis: `false_pressure_rate`
- Y-axis: `alert_name`

23. **VT | Data Reliability Trend**
- SQL block: `Q23`
- Viz: **Line chart**
- Plot these series: `missing_video_rate`, `missing_gps_rate`, `missing_speed_rate`, `hardware_alert_share`

24. **VT | Reattribution Impact (Original vs New Type)**
- SQL block: `Q24`
- Viz: **Table**

25. **VT | Priority Validation by Alert Type (Presentation Text)**
- SQL block: `Q25`
- Viz: **Table**
- Includes pre-formatted sentence in `presentation_text`

---

## Step 4: Build one dashboard from these 25 cards
1. Metabase → **New dashboard**
2. Name: `VT Safety Intelligence Dashboard (SQL)`
3. Add cards section-by-section in this order:
   - Executive + Growth
   - Validation + Modified
   - Accuracy
   - Hardware
   - Alert Analytics
4. Add dashboard filters (top):
   - `Start Date`
   - `End Date`
   - optional `Window Minutes`
   - optional `Min Persistent Days`
   - optional `Min Points`
5. Connect filters to all relevant cards

---

## Step 5: Formatting tips (important)
For all percentage fields in Metabase:
- Set display format to **Percent**
- Decimals: `2`

For rates per 100:
- Keep as number (2 decimals)

For large counts:
- Use compact format (`1.2K`, `2.3M`) if preferred

---

## Step 6: Download/export
For any card/table:
- Click card menu → **Download results**
- Choose CSV/XLSX

For full dashboard exports:
- Use dashboard subscriptions or export each table card

---

## Common mistakes to avoid
1. Not running `vt_revamp_views.sql` first.
2. Wrong variable type (`start_date`/`end_date` must be Date).
3. Forgetting percent formatting (numbers look wrong).
4. Interpreting status proxy as real accuracy.
5. Looking at accuracy without validation coverage.

---

## Accuracy interpretation shortcut
- `accuracy_ground_truth` is your primary model quality metric.
- Always read it together with `validation_rate_full`.
- If validation is low, accuracy is less trustworthy.
