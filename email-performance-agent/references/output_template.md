# Output template (use exactly this structure)

The executive summary sits between the markers and must be 350 words or fewer, tables included, as counted by scripts/verify_summary.py. Appendices go in a separate file.

<!-- EXEC_SUMMARY_START -->
**Oura Email Performance Summary**
Period: [current start - end] vs baseline [start - end] (or: full dataset [start - end], granularity [week/month]) | Data: [file name] | Prepared by: Claude agent, DRAFT pending human approval
Business objective: [user's stated objective] | Primary KPI: [KPI chosen in Step 0]

**Headline** (one sentence, must cite one Evidence number)

**Data health:** [Green / Amber / Red] - [one sentence: errors, warnings, exclusions approved by human]

**Key findings** (max 3, ranked by relevance to the objective)
1. [Finding] - [KPI: current vs baseline, rel. change, classification] - Label: Evidence/Inference
2. ...
3. ...

**What is NOT a finding** (noise, low sample, open-rate-only movements): [1-2 lines]

**Recommended actions** (max 3, prioritized; keep cells short)
| # | Action (phrased as the next step) | Rests on | Risk | Confidence |
|---|---|---|---|---|

**Assumptions and caveats:** [bullets, each labeled Assumption]

**Decisions needed from leadership:** [1-2 items]
<!-- EXEC_SUMMARY_END -->

---
# Separate appendix file
**Appendix A - KPI table** (from analysis digest, rounded: rates to 2 decimals in %, revenue to $0.01)
**Appendix B - Evidence log** (every claim in the summary -> label -> source number)
**Appendix C - QA checklist results** (Step 9, pass/fail per item, including the verify_summary.py output)
**Appendix D - Rationale and owners for each recommended action**
