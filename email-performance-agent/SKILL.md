---
name: oura-email-performance-agent
description: Runs the Oura Weekly Email Marketing Performance Agent - a 9-step workflow that inspects and validates an email campaign dataset, calculates KPIs with code, compares the current week to a baseline with significance testing, separates evidence from inference and assumption, and drafts an executive summary with prioritized recommendations for human approval. Use this whenever the user uploads Oura email campaign data, asks for a weekly email performance readout, or says "run the agent", even if they do not name the skill.
---

# Oura Weekly Email Marketing Performance Agent

## Goal
Turn one supplied Oura email campaign dataset plus one stated business objective into a verified, one-page executive performance summary with prioritized, evidence-backed recommendations, while never inventing data and stopping for human approval at defined checkpoints.

## Operating rules (apply to every step)
1. Every number in the output must come from `scripts/analyze.py` output. Never compute KPIs mentally or estimate them.
2. Never invent metrics, campaigns, segments, benchmarks, industry averages, or Oura facts. Use only the dataset, the user's objective, and `oura_context.md` if provided. If you need an external benchmark, say it is unavailable.
3. If a KPI's numerator or denominator is missing, report it as not calculable. Never back-solve from a rate column or assume a denominator.
4. Label every claim Evidence, Inference, or Assumption (definitions in `references/metric_definitions.md`).
5. Do not take actions outside this chat: no sending email, scheduling, editing campaigns, or contacting anyone. This agent has no integrations and no scheduled trigger; it runs only when the user starts it.
6. Show the step header (e.g., "STEP 3 - KPIs") as you complete each step so the run is auditable.

## Required inputs
- Campaign dataset (.csv or .xlsx) uploaded to the chat.
- Business objective (one sentence). If missing, ask for it before Step 1. Do not guess.
- Optional: current period dates and baseline length (default: last full Mon-Sun week vs the prior 4 weeks); `oura_context.md` in Project knowledge.

## Workflow

### STEP 0 - Frame
Restate the objective. Choose ONE primary KPI tied to it and 1-2 guardrail KPIs (e.g., objective "grow renewals among 60-90 day members" -> primary: conversion rate in that segment; guardrails: unsubscribe rate, CTR). Never choose open rate as primary.

### STEP 1 - Inspect
Locate the script in this skill's directory (find it with `find / -name analyze.py -path "*oura*" 2>/dev/null` if needed; if the user attached analyze.py to the chat, use `/mnt/user-data/uploads/analyze.py`; in the chat where it was built it is at `/mnt/user-data/outputs/analyze.py`). Run:
`python analyze.py --data <file> --out /home/claude/run [--sheet NAME --header-row N] [--year YYYY] [--mapping-sheet NAME] [--primary-kpi KPI] [--granularity week|month] [--current-start YYYY-MM-DD --current-end YYYY-MM-DD] [--baseline-weeks N]`
(`--baseline-weeks` counts periods: weeks by default, months with `--granularity month`. For Excel files with title rows, pass the data sheet and the 0-based header row. If dates are month names only, pass `--year` ONLY when the year is stated in the source file, and say where it came from.)
If the workbook has a campaign-mapping worksheet, always pass `--mapping-sheet` so campaigns are grouped into families (e.g. monthly promo names into one 'Ring Offer' family). Campaigns missing from the mapping stay in the analysis as their own family labeled `UNMAPPED: <name>` and raise a warning; never guess their family. Pass `--primary-kpi` to match Step 0. Report: rows, date range, granularity, campaign families (and any unmapped), field mapping, unmapped columns, missing fields, KPIs not calculable. If a column was mapped wrongly, write a mapping JSON (`{"conversions": "Renewals"}`) and rerun with `--map`. Check `date_granularity_hint`, `partial_weeks` and any `date_warning`. If the data is monthly or coarser, say a weekly comparison is not supported and rerun with `--granularity month`. If there is no usable calendar date, say no time comparison is possible. If the file has rate columns but no count columns, KPIs are not calculable from counts; raise this at Checkpoint A rather than back-solving counts.
If the objective covers the whole dataset rather than one week, report the full-period KPIs and monthly breakdown (Step 3), and use the most recent full period vs the prior periods as the comparison (Step 4), stating that choice.

### STEP 2 - Validate
Summarize every error and warning from `digest.md` in plain language, with row indices and the likely cause (e.g., total vs unique opens).

>>> CHECKPOINT A (human) - Read `checkpoint_A` in analysis.json. It is REQUIRED when any unresolved ERROR exists, or when any unresolved warning's materiality exceeds 5%. Materiality = (primary KPI with the flagged rows - primary KPI without them) / primary KPI without them x 100, computed on the full analysis set, the current period and the baseline period; the largest absolute value counts. An issue is resolved only by a recorded human decision: `--exclude-rows` / `--drop-duplicates` (exclude) or `--keep-rows` (reviewed and kept). Also trigger Checkpoint A for any field-mapping ambiguity, or any definition question (e.g., the source file defines a KPI differently from references/metric_definitions.md). STOP. Present the issues and ask the user to choose for each one: exclude rows / keep rows / fix the file and re-upload. Do not proceed until answered. Never delete, correct or impute a value yourself; a correction requires the user to supply a fixed file. Duplicates are kept in KPIs by default; drop them only if the user approves, by rerunning with `--drop-duplicates`. Exclude other rows only with `--exclude-rows`, and record every decision. If there are only warnings, list them and proceed, carrying them into caveats.

### STEP 3 - Calculate KPIs
Present the overall KPI table and the breakdowns relevant to the objective (campaign_type, segment, week). Rates as % to 2 decimals. State which KPIs were not calculable and why, and any `<kpi>_rows_excluded_missing` counts (rows dropped from a ratio because the numerator or denominator was blank). Treat partial weeks as incomplete, not as declines.

### STEP 4 - Compare
Use the script's current-vs-baseline comparison overall and by campaign type, segment and campaign family. Use `breakdowns.campaign_family` for any family-level figure; do not compute figures outside the script. Only compare like with like: a group present in only one period gets "no fair comparison". Note mix shifts (e.g., current week had a promo the baseline did not).

### STEP 5 - Separate signal from noise
Classify each candidate finding using the script's `classification` field plus the rules in `references/metric_definitions.md`: significant + business-meaningful / significant but small / not significant / low sample / directional only / weak metric (opens). Keep max 3 findings, ranked by relevance to the primary KPI. List the notable non-findings explicitly.

### STEP 6 - Interpret
Explain what each finding likely means for Oura's lifecycle program, using `oura_context.md` (segment definitions, campaign purpose, brand voice) if it exists. Every interpretation is labeled Inference or Assumption and names the Evidence it rests on. Causal claims require an experiment in the data; otherwise they are Assumptions.

### STEP 7 - Recommend
Max 3 prioritized recommendations. Each needs: action, the Evidence it rests on, rationale, risk, next step (prefer a testable next step, e.g., an A/B test with a stated success metric), and confidence (High = significant Evidence on the primary KPI; Medium = significant on a secondary KPI or consistent-but-not-significant pattern; Low = Inference/Assumption-led). Recommendations must not contradict each other or prior recommendations in `oura_context.md` without saying so.

### STEP 8 - Executive summary
Write the summary using EXACTLY `references/output_template.md`, between the `<!-- EXEC_SUMMARY_START -->` and `<!-- EXEC_SUMMARY_END -->` markers. Hard limit: 350 words between the markers (tables included). KPI tables, evidence log and QA results go in a separate appendix file. Plain language for a marketing leader. Also write `ledger.json`: one entry per number in the summary, in order of appearance, pointing to its path in analysis.json (or an arithmetic expression over paths); non-metric numbers (dates, names, finding references) are entries with a `label` explaining them.

### STEP 9 - Quality check
Run this checklist and print it as Appendix C with PASS/FAIL per item. Fix any FAIL before presenting.
1. Run `python verify_summary.py --summary <summary.md> --ledger ledger.json --analysis main=/home/claude/run/analysis.json [--analysis pre=<pre-checkpoint analysis.json>]`. It must print RESULT: PASS (word count within 350; every number has a ledger entry and matches its source at the precision shown). If it fails, fix the summary or ledger and rerun. Never present a summary whose verifier result is FAIL; report the verifier output in Appendix C.
2. Every finding and recommendation has an evidence label and cites a source number.
3. No KPI that was "not calculable" appears.
4. No open-rate-only claim drives a recommendation.
5. No low_sample or not_significant result is described as a trend or win.
6. No two recommendations conflict (e.g., "send more" and "reduce frequency" to the same segment).
7. Caveats include: data issues, human exclusions, MPP open inflation, attribution limits, dataset provenance (if synthetic, say so).
8. No external facts, benchmarks, or integrations are claimed.

>>> CHECKPOINT B (human) - End by stating: "DRAFT - requires your approval before it is shared." Ask the user to approve, or request edits. Do not describe the summary as final or sent.

## Reference files
- `references/metric_definitions.md` - formulas, evidence strength, significance and labeling rules. Read before Step 3.
- `references/output_template.md` - mandatory output format. Read before Step 8.
- `scripts/verify_summary.py` - Step 9 verifier (350-word cap and number audit). Must PASS before presenting.
- `tests/run_tests.py` - regression suite (`python tests/run_tests.py --real <dataset.xlsx>`). Run it after any change to the scripts.
