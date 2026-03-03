# How To Interpret Accuracy (Ops Guide)

## 1) Always check coverage first
- If `validation_rate_full` is low, any accuracy number is fragile.
- Rule of thumb:
  - `<20%` coverage: directional only
  - `20-40%`: use with caution, look at breakdowns
  - `>40%`: more reliable, still check sampling skew

## 2) Pick the method intentionally
- **Method A**: strict reviewed universe; good default for CT-reviewed quality.
- **Method B**: operational with manual deletes excluded; useful for model-only operational tracking.
- **Method C**: status baseline; not true accuracy.
- **Method D**: weighted correction when reviewed sample is biased.
- **Method E**: custom experiments and what-if analysis.

## 3) Compare at multiple levels
- Global accuracy can hide failures.
- Always inspect by:
  - alerttype
  - category (dms/adas)
  - client (especially priority)
  - source/vendor (Mettax/Taabi)

## 4) Read confusion matrix with business context
- High precision + low recall: fewer false alarms but missed events risk.
- High recall + low precision: more noise, customer trust risk.
- Use both `operational_false_rate` and `accuracy_ground_truth`.

## 5) Use trends, not one-day snapshots
- Compare current period vs previous period and MoM.
- Watch for:
  - coverage drops
  - hardware alert spikes preceding accuracy drops
  - client-specific drifts

