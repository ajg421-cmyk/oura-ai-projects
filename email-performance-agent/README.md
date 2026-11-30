# 📊 Oura Email Performance Agent

**Raw campaign data in. A checked executive summary out.**

An AI agent (a Claude skill) that takes a week or month of email campaign data plus one business objective, and produces a one-page executive summary with up to three prioritized, evidence-backed recommendations. It never invents a number and it stops for human approval at defined checkpoints.

**Slides:** [view online](https://ajg421-cmyk.github.io/oura-ai-projects/email-performance-agent/slides/) · [PDF](slides/email-performance-agent-deck.pdf)

## Why it exists

My first version reported **$26 million in revenue that didn't exist**: one extra digit in a practice dataset, and my first check let it through. So I rebuilt the design around one rule: *the model writes, code calculates, and a person decides.*

## How it works

A 9-step workflow ([SKILL.md](SKILL.md)):

1. **Frame:** pick one primary KPI tied to the objective (never open rate) plus guardrail KPIs
2. **Inspect:** `scripts/analyze.py` maps the columns, detects the date granularity and flags anything missing
3. **Validate:** errors and warnings are explained in plain language with row numbers
   - **Checkpoint A (human):** if a flagged row would move the primary KPI by more than 5%, the agent **stops** and asks: exclude, keep, or fix the file. It never deletes or "corrects" data itself.
4. **Calculate KPIs** in code, never in the model's head
5. **Compare** the current period with a baseline, like for like only
6. **Separate signal from noise** with significance testing; low-sample results are never called trends
7. **Interpret**, labeling every claim *Evidence*, *Inference* or *Assumption*
8. **Recommend** up to 3 actions, each with evidence, risk, next step and confidence
9. **Quality check:** `scripts/verify_summary.py` checks every number in the summary against the analysis output through a ledger, and enforces the 350-word cap. If it fails, the summary isn't shown.
   - **Checkpoint B (human):** the summary is a draft until a person approves it

## Results

- On the full course workbook, the agent stopped twice before writing a word: once for an April row whose revenue implied $3,524 per order against about $352 for its peers, and once for a new flag that surfaced after an exclusion.
- Final draft: **342 of 350 words, 22 of 22 numbers verified.**
- Regression suite: `python tests/run_tests.py` passes **6/6**: duplicates, human-approved exclusions, blank revenue, numeric week columns, monthly data and a clean file.

Sample output: [tests/fixtures/run1_executive_summary_v4.md](tests/fixtures/run1_executive_summary_v4.md)

## Files

```
SKILL.md                  the agent's instructions (9 steps, 2 human checkpoints)
scripts/analyze.py        KPIs, baselines, significance tests, data-quality flags
scripts/verify_summary.py number-by-number audit of the summary + word cap
references/               metric definitions, output template, brand-context template
tests/                    regression suite and synthetic fixture files
slides/                   presentation (HTML + PDF)
```

## Run it

```bash
pip install pandas numpy openpyxl
python scripts/analyze.py --data tests/fixtures/dummy_clean_monthly_SYNTHETIC.csv --out run --granularity month
python tests/run_tests.py
```

*All data is synthetic course data, not real Oura results. Student project; not affiliated with Oura.*
