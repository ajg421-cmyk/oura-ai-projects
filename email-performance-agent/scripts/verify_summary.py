#!/usr/bin/env python3
"""
Step 9 verifier for the Oura Email Performance Agent.

Checks the executive summary (text between <!-- EXEC_SUMMARY_START --> and
<!-- EXEC_SUMMARY_END -->) for:
  1. Word count <= --max-words (default 350).
  2. Every number in the summary is covered by a ledger entry, and every
     metric entry matches the analysis output at the precision shown.

Usage:
  python verify_summary.py --summary summary.md --ledger ledger.json \
         --analysis main=/home/claude/run/analysis.json [--analysis pre=...] [--max-words 350]

Ledger format (JSON list). One entry per number occurrence:
  {"text": "$1.53", "file": "main", "path": ["breakdowns","month","2026-03","revenue_per_delivered"]}
  {"text": "2.00%", "file": "main", "path": [...,"ctr"], "scale": 100}
  {"text": "70.9", "file": "main", "expr": "a/b", "vars": {"a": [...], "b": [...]}}
  {"text": "-9.5%", "file": "main", "path": [...,"rel_change_pct"], "abs": false}
  {"text": "2026", "label": "year of the dataset"}        # non-metric numbers: dates, names, thresholds
Ordinals at the start of a line ("1.") or alone in a table cell ("| 1 |") are auto-labeled.
Exit code 0 = PASS, 1 = FAIL.
"""
import argparse, json, re, sys
from decimal import Decimal, ROUND_HALF_UP

START, END = "<!-- EXEC_SUMMARY_START -->", "<!-- EXEC_SUMMARY_END -->"
NUM_RE = re.compile(r"(?<![A-Za-z_\d.])([+\-−~≈]?\$?\d(?:[\d,]*\d)?(?:\.\d+)?(?:%|[MK](?![A-Za-z]))?)")


def summary_block(text):
    if START not in text or END not in text:
        sys.exit(f"FAIL: summary markers {START} / {END} not found")
    return text.split(START, 1)[1].split(END, 1)[0]


def word_count(block):
    clean = re.sub(r"<!--.*?-->", " ", block)
    clean = re.sub(r"^\s*\|?[\s:\-|]+\|?\s*$", " ", clean, flags=re.M)   # table separator rows
    clean = re.sub(r"[|*#_`>]", " ", clean)
    return len([t for t in clean.split() if re.search(r"[A-Za-z0-9]", t)])


def parse_display(s):
    """'$1,552,400' -> (Decimal('1552400'), decimals=0, pct=False, sign)"""
    t = s.replace("−", "-").replace("~", "").replace("≈", "").replace("$", "").replace(",", "")
    mult = Decimal(1)
    if t.endswith("M"): mult, t = Decimal(10**6), t[:-1]
    if t.endswith("K"): mult, t = Decimal(10**3), t[:-1]
    pct = t.endswith("%")
    t = t.rstrip("%")
    dec = len(t.split(".")[1]) if "." in t else 0
    return Decimal(t), dec, pct, mult


def get_path(obj, path):
    for k in path:
        obj = obj[k]
    return obj


def evaluate(entry, files):
    data = files[entry.get("file", "main")]
    if "path" in entry:
        v = get_path(data, entry["path"])
    else:
        env = {k: get_path(data, p) for k, p in entry["vars"].items()}
        if not re.fullmatch(r"[\w\s+\-*/().]+", entry["expr"]):
            raise ValueError("unsafe expression")
        v = eval(entry["expr"], {"__builtins__": {}}, env)
    if v is None:
        raise ValueError("source value is null")
    return float(v) * entry.get("scale", 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", required=True)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--analysis", action="append", required=True, help="name=path")
    ap.add_argument("--max-words", type=int, default=350)
    a = ap.parse_args()

    files = {}
    for spec in a.analysis:
        name, path = spec.split("=", 1)
        files[name] = json.load(open(path))
    block = summary_block(open(a.summary, encoding="utf-8").read())
    ledger = json.load(open(a.ledger))

    fails, report = [], []
    wc = word_count(block)
    report.append(f"WORDS: {wc} / {a.max_words} -> {'PASS' if wc <= a.max_words else 'FAIL'}")
    if wc > a.max_words:
        fails.append(f"word count {wc} exceeds {a.max_words}")

    # collect numbers in order, auto-labeling ordinals
    found = []
    for line in block.splitlines():
        ordinal_line = re.match(r"^\s*(\d+)\.\s", line)
        for mt in NUM_RE.finditer(line):
            tok = mt.group(1)
            if ordinal_line and mt.start(1) == ordinal_line.start(1):
                report.append(f"  auto-label (list ordinal): {tok}"); continue
            if re.fullmatch(r"\d", tok) and re.match(r"\s*\|", line[:mt.start(1)][::-1]) and re.match(r"\s*\|", line[mt.end(1):]) \
                    and line[:mt.start(1)].count("|") == 1:   # alone in the FIRST table cell only
                report.append(f"  auto-label (table row number): {tok}"); continue
            found.append(tok)

    pool = list(ledger)
    for tok in found:
        norm = tok.replace("−", "-")
        idx = next((i for i, e in enumerate(pool) if e["text"].replace("−", "-") == norm), None)
        if idx is None:
            fails.append(f"UNVERIFIED (no ledger entry): {tok}")
            report.append(f"  FAIL  {tok}: no ledger entry"); continue
        e = pool.pop(idx)
        if "label" in e:
            report.append(f"  LABEL {tok}: {e['label']}"); continue
        try:
            src = evaluate(e, files)
        except Exception as ex:
            fails.append(f"{tok}: source error {ex}")
            report.append(f"  FAIL  {tok}: source error {ex}"); continue
        shown, dec, pct, mult = parse_display(tok)
        target = Decimal(repr(abs(src) if e.get("abs") else src)) / mult
        rounded = target.quantize(Decimal(1).scaleb(-dec), rounding=ROUND_HALF_UP)
        ok = rounded == shown
        report.append(f"  {'PASS ' if ok else 'FAIL '} {tok}: source {src:.6g}{' (abs)' if e.get('abs') else ''} -> {rounded}")
        if not ok:
            fails.append(f"MISMATCH {tok}: source rounds to {rounded}")
    for e in pool:
        report.append(f"  NOTE unused ledger entry: {e['text']}")

    report.append(f"NUMBERS: {len(found)} found, {sum(1 for r in report if r.strip().startswith(('PASS','LABEL')))} verified/labeled")
    report.append("RESULT: " + ("PASS" if not fails else "FAIL"))
    print("\n".join(report))
    for f in fails:
        print("  -", f)
    sys.exit(0 if not fails else 1)


if __name__ == "__main__":
    main()
