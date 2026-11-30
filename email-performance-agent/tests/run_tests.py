#!/usr/bin/env python3
"""Regression tests for the Oura Email Performance Agent scripts.
Usage: python tests/run_tests.py [--real /path/Oura_Email_Campaigns_JanJun2026.xlsx]
Fixtures in tests/fixtures are SYNTHETIC test files, not Oura data."""
import argparse, json, os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
AN = os.path.join(ROOT, "scripts", "analyze.py"); VF = os.path.join(ROOT, "scripts", "verify_summary.py")
FX = lambda n: os.path.join(HERE, "fixtures", n)
TMP = tempfile.mkdtemp(); results = []

def run(args, name):
    out = os.path.join(TMP, name)
    p = subprocess.run([sys.executable, AN, "--out", out] + args, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr[-400:])
    return json.load(open(os.path.join(out, "analysis.json")))

def test(name, fn):
    try:
        fn(); results.append((name, "PASS", ""))
    except Exception as e:
        results.append((name, "FAIL", repr(e)[:300]))

def close(a, b, tol=1e-6): assert abs(a - b) <= tol, f"{a} != {b}"

# ---------- carried over from v2/v3 (dummy data)
def t_dup_kept():
    j = run(["--data", FX("dummy_planted_errors_SYNTHETIC.csv")], "a")
    assert j["kpis_overall"]["campaign_rows"] == 178, "duplicates must be kept by default"
    assert any(i["check"] == "duplicate_rows" for i in j["validation"]["issues"])
    assert j["checkpoint_A"]["required"], "errors must force Checkpoint A"
def t_human_drop():
    j = run(["--data", FX("dummy_planted_errors_SYNTHETIC.csv"), "--drop-duplicates", "--exclude-rows", "5"], "a2")
    assert j["kpis_overall"]["campaign_rows"] == 176; close(j["kpis_overall"]["ctr"], 0.029964)
def t_missing_coverage():
    j = run(["--data", FX("dummy_planted_errors_SYNTHETIC.csv")], "b")
    close(j["kpis_overall"]["revenue_per_delivered"], 0.886437)
    assert j["kpis_overall"]["revenue_per_delivered_rows_excluded_missing"] == 1
def t_weeknum():
    j = run(["--data", FX("dummy_weeknum_SYNTHETIC.csv")], "c")
    assert "numeric" in j["inspect"]["date_warning"] and not j["comparison"]["performed"]
def t_monthly():
    j = run(["--data", FX("dummy_monthly_SYNTHETIC.csv"), "--granularity", "month", "--baseline-weeks", "3"], "d")
    assert j["comparison"]["current_period"] == ["2026-06-01", "2026-06-30"]
    close(j["comparison"]["overall"]["ctr"]["current"], 0.029966)
def t_clean_no_checkpoint():
    j = run(["--data", FX("dummy_clean_monthly_SYNTHETIC.csv"), "--granularity", "month"], "e")
    assert not j["checkpoint_A"]["required"], j["checkpoint_A"]
for n, f in [("v2 duplicates kept + flagged", t_dup_kept), ("v2 human-approved drop/exclude", t_human_drop),
             ("v2 ratio coverage with blank revenue", t_missing_coverage), ("v2 numeric week guard", t_weeknum),
             ("v2 monthly granularity", t_monthly), ("v4 clean file -> no checkpoint", t_clean_no_checkpoint)]:
    test(n, f)

# ---------- real dataset
ap = argparse.ArgumentParser(); ap.add_argument("--real"); a = ap.parse_args()
if a.real:
    C = ["--data", a.real, "--sheet", "Email Campaign Data", "--header-row", "3", "--year", "2026",
         "--granularity", "month", "--baseline-weeks", "3", "--mapping-sheet", "Mapping"]
    def t_real_checkpoint():
        j = run(C, "r0"); iss = j["validation"]["issues"]
        assert j["checkpoint_A"]["required"]
        apr = [i for i in iss if i["row_indices"] == [18]]
        assert apr and all(i["materiality"]["exceeds_threshold"] for i in apr)
        close(apr[0]["materiality"]["impact_pct_by_window"]["full_analysis_set"], 40.08, 0.01)
        assert j["kpis_overall"]["campaign_rows"] == 39, "flagged rows must not be deleted"
    def t_real_run1_repro():
        j = run(C + ["--exclude-rows", "18", "--keep-rows", "5,11,17,24,31,38"], "r1")
        assert not j["checkpoint_A"]["required"]
        close(j["kpis_overall"]["revenue_per_delivered"], 1.380484); assert j["kpis_overall"]["total_revenue"] == 54346100
        fam = j["breakdowns"]["campaign_family"]
        assert len(fam) == 7 and j["inspect"]["campaign_families"]["unmapped_campaigns"] == []
        close(fam["Ring Offer"]["revenue_per_delivered"], 1.171534, 1e-5); close(fam["Flash Sale"]["revenue_per_delivered"], 0.686716, 1e-5)
        assert fam["Ring Offer"]["campaign_rows"] == 5 and fam["Flash Sale"]["campaign_rows"] == 3
    def t_unmapped():
        import openpyxl
        p = os.path.join(TMP, "unmapped_TEST.xlsx"); shutil.copy(a.real, p)
        wb = openpyxl.load_workbook(p); ws = wb["Email Campaign Data"]; ws["B5"] = "Mystery Campaign"; wb.save(p)
        j = run(["--data", p] + C[2:] + ["--exclude-rows", "18", "--keep-rows", "5,11,17,24,31,38"], "r2")
        assert j["inspect"]["campaign_families"]["unmapped_campaigns"] == ["Mystery Campaign"]
        assert "UNMAPPED: Mystery Campaign" in j["breakdowns"]["campaign_family"]
        assert any(i["check"] == "unmapped_campaign" for i in j["validation"]["issues"])
    def t_partial_resolution():
        j = run(C + ["--exclude-rows", "18"], "r3")          # win-back not yet reviewed
        assert j["checkpoint_A"]["required"] and "unsubscribe_rate" in j["checkpoint_A"]["reasons"][0]
    for n, f in [("v4 real: April row forces Checkpoint A, nothing deleted", t_real_checkpoint),
                 ("v4 real: Run 1 decisions reproduce Run 1 KPIs + families", t_real_run1_repro),
                 ("v4 real: unmapped campaign kept as own family + warning", t_unmapped),
                 ("v4 real: unreviewed win-back (5.96%) still blocks", t_partial_resolution)]:
        test(n, f)

# ---------- verifier negative tests (use the Run 1 v4 summary if present)
SUM = os.path.join(ROOT, "tests", "fixtures", "run1_executive_summary_v4.md"); LED = SUM.replace("executive_summary", "ledger").replace(".md", ".json")
if a.real and os.path.exists(SUM):
    A = ["--analysis", f"main={TMP}/r1/analysis.json", "--analysis", f"pre={TMP}/r0/analysis.json"]
    def vf(text, ledger=LED):
        s = os.path.join(TMP, "s.md"); open(s, "w").write(text)
        return subprocess.run([sys.executable, VF, "--summary", s, "--ledger", ledger] + A, capture_output=True, text=True)
    base = open(SUM).read()
    def t_vf_pass(): r = vf(base); assert r.returncode == 0, r.stdout[-300:]
    def t_vf_changed(): r = vf(base.replace("$1.53", "$1.55")); assert r.returncode == 1 and "UNVERIFIED (no ledger entry): $1.55" in r.stdout
    def t_vf_wrong():
        led = json.load(open(LED)); [e.update(text="$1.55") for e in led if e["text"] == "$1.53"]
        lp = os.path.join(TMP, "bad_ledger.json"); json.dump(led, open(lp, "w"))
        r = vf(base.replace("$1.53", "$1.55"), lp); assert r.returncode == 1 and "MISMATCH $1.55" in r.stdout
    def t_vf_unlisted(): r = vf(base.replace("(Evidence)\n\n**Data", "Revenue grew 12%. (Evidence)\n\n**Data")); assert r.returncode == 1 and "UNVERIFIED (no ledger entry): 12%" in r.stdout
    def t_vf_long(): r = vf(base.replace("<!-- EXEC_SUMMARY_END -->", "word " * 60 + "\n<!-- EXEC_SUMMARY_END -->")); assert r.returncode == 1 and "exceeds 350" in r.stdout
    def t_vf_markers(): r = vf(base.replace("<!-- EXEC_SUMMARY_START -->", "")); assert r.returncode != 0
    def t_vf_cell():
        txt = "<!-- EXEC_SUMMARY_START -->\n| # | A | B |\n|---|---|---|\n| 3 | Act | Finding 3 |\n<!-- EXEC_SUMMARY_END -->\n"
        lp = os.path.join(TMP, "empty.json"); json.dump([], open(lp, "w"))
        r = vf(txt, lp); assert r.returncode == 1 and "UNVERIFIED (no ledger entry): 3" in r.stdout and "auto-label (table row number): 3" in r.stdout
    for n, f in [("v4.1 verifier: number in later table cell not auto-labeled", t_vf_cell), ("v4 verifier: revised Run 1 summary passes", t_vf_pass), ("v4 verifier: changed number w/o ledger caught", t_vf_changed), ("v4 verifier: wrong value in ledger caught", t_vf_wrong),
                 ("v4 verifier: unlisted number caught", t_vf_unlisted), ("v4 verifier: >350 words caught", t_vf_long),
                 ("v4 verifier: missing markers caught", t_vf_markers)]:
        test(n, f)

for n, s, e in results: print(f"{s}  {n}{'  -> ' + e if e else ''}")
print(f"\n{sum(s == 'PASS' for _, s, _ in results)}/{len(results)} passed")
sys.exit(0 if all(s == "PASS" for _, s, _ in results) else 1)
