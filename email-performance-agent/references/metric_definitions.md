# Metric definitions and evidence rules

All KPIs are pooled: sum(numerator) / sum(denominator) across rows. Never average row-level rates.

| KPI | Formula | Evidence strength | Notes |
|---|---|---|---|
| Delivery rate | delivered / sent | Strong | List hygiene signal |
| Bounce rate | bounces / sent | Strong | Only if bounces column exists |
| Open rate | unique opens / delivered | **Weak** | Apple Mail Privacy Protection auto-opens inflate this. Never base a recommendation on open rate alone. |
| CTR | unique clicks / delivered | Strong | Primary engagement metric |
| CTOR | unique clicks / unique opens | Moderate | Inherits open inflation; use for content comparison only |
| Conversion rate | conversions / delivered | Strong | Confirm what "conversion" means in the file (ring purchase, membership start, renewal) |
| Click-to-conversion | conversions / clicks | Moderate | Valid only if conversions are click-attributed |
| Unsubscribe rate | unsubscribes / delivered | Strong | Fatigue/relevance signal |
| Complaint rate | complaints / delivered | Strong | Only if column exists |
| Revenue per delivered | revenue / delivered | Directional | No per-recipient variance, so no significance test |
| Revenue per conversion | revenue / conversions | Directional | Mix-sensitive (ring vs membership) |

## Unavailable metrics
If a numerator or denominator column is missing, the KPI is **not calculable**. State this. Do not estimate it, back-solve it from a rate column, or substitute a proxy without labeling it an Assumption and getting human approval.

## Significance rules (applied by scripts/analyze.py)
- Two-proportion z-test, alpha = 0.05, current period vs baseline.
- `low_sample`: fewer than 1,000 delivered or fewer than 30 events in either period. Report as "insufficient sample", never as a trend.
- `significant_but_weak_metric`: statistically significant open-rate change. Mention only as context.
- `directional_only`: revenue ratios. Describe, do not claim significance.
- Statistical significance is not business significance. A change is business-significant only if it is significant AND moves the KPI tied to the stated objective by a meaningful amount (default: at least 10% relative change, or a threshold the user states).
- With many segment-level tests, some "significant" results are expected by chance. Prioritize findings that are also significant at the overall level or consistent across weeks.

## Evidence labels
- **Evidence**: a number produced by analyze.py (cite the KPI, period, and value).
- **Inference**: a reasoned interpretation of evidence (e.g., "the retention offer likely drove the CTR lift"). Must name the evidence it rests on.
- **Assumption**: anything not testable with the supplied data (e.g., causal attribution without a holdout, customer motivation, brand impact). Must be stated, never hidden.

## Materiality guardrail (Checkpoint A)
For each unresolved data-quality issue, `analyze.py` computes:
  impact % = (primary KPI with the flagged rows - primary KPI without them) / primary KPI without them x 100
on the full analysis set, the current period and the baseline period. The largest absolute impact counts. Any unresolved error, or any warning with impact above 5%, forces Checkpoint A. Flagged rows are never removed, corrected or imputed by the agent; only a recorded human decision resolves an issue.
Example from Run 1: April Ring Offer row: +40.1% on the full set and +77.0% on the Mar–May baseline, so it stopped the run. The Win-Back rows, at 5.96%, also stopped the run until reviewed.

## Campaign families
Families come from the dataset's mapping worksheet: campaigns sharing an original campaign form one family, labeled by their shared name or common prefix (e.g., "Ring Offer"). Campaigns missing from the mapping stay in the analysis as `UNMAPPED: <name>` with a warning.
