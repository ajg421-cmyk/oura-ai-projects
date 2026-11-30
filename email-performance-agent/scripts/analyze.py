#!/usr/bin/env python3
"""
Oura Weekly Email Performance Agent - deterministic analysis engine.

Covers workflow steps 1-5 (inspect, validate, calculate KPIs, compare, flag
significance). Interpretation and recommendations are done by Claude, using
ONLY the numbers this script writes to disk.

Usage:
  python analyze.py --data FILE.csv --out OUTDIR
                    [--current-start YYYY-MM-DD --current-end YYYY-MM-DD]
                    [--baseline-weeks 4] [--map mapping.json]
                    [--min-delivered 1000] [--min-events 30]

If --current-start/--current-end are omitted, the current period is the last
full ISO week (Mon-Sun) in the data. Baseline = the N weeks immediately before.
"""
import argparse, json, math, os, re, sys
from datetime import timedelta

import numpy as np
import pandas as pd

# ---------------------------------------------------------------- field mapping
ALIASES = {
    "send_date": ["send_date", "date", "month", "send_month", "sent_date", "send_time", "campaign_date", "week", "week_start"],
    "campaign_name": ["campaign_name", "campaign", "name", "email_name", "subject_line", "subject"],
    "campaign_type": ["campaign_type", "type", "email_type", "category", "program", "campaign_category"],
    "segment": ["segment", "audience_segment", "lifecycle_segment", "lifecycle_stage", "audience", "stage", "customer_segment"],
    "sent": ["sent", "sends", "emails_sent", "recipients", "send_count"],
    "delivered": ["delivered", "deliveries", "emails_delivered", "delivered_count"],
    "bounces": ["bounces", "bounced", "bounce_count"],
    "opens": ["unique_opens", "opens", "opened", "open_count"],
    "clicks": ["unique_clicks", "clicks", "clicked", "click_count"],
    "conversions": ["conversions", "orders", "purchases", "conversion_count", "renewals"],
    "revenue": ["revenue", "attributed_revenue", "sales", "revenue_usd"],
    "unsubscribes": ["unsubscribes", "unsubs", "unsubscribed", "unsubscribe_count"],
    "complaints": ["spam_complaints", "complaints", "spam_reports"],
}
COUNT_FIELDS = ["sent", "delivered", "bounces", "opens", "clicks", "conversions", "unsubscribes", "complaints"]
NUMERIC_FIELDS = COUNT_FIELDS + ["revenue"]

# KPI: (numerator, denominator, testable_as_proportion, note)
KPIS = {
    "delivery_rate": ("delivered", "sent", True, "delivered / sent"),
    "bounce_rate": ("bounces", "sent", True, "bounces / sent"),
    "open_rate": ("opens", "delivered", True, "opens / delivered; inflated by Apple Mail Privacy Protection - weak evidence"),
    "ctr": ("clicks", "delivered", True, "clicks / delivered"),
    "ctor": ("clicks", "opens", True, "clicks / opens; inherits open-rate inflation"),
    "conversion_rate": ("conversions", "delivered", True, "conversions / delivered"),
    "click_to_conversion": ("conversions", "clicks", True, "conversions / clicks; only valid if conversions are click-attributed"),
    "unsubscribe_rate": ("unsubscribes", "delivered", True, "unsubscribes / delivered"),
    "complaint_rate": ("complaints", "delivered", True, "complaints / delivered"),
    "revenue_per_delivered": ("revenue", "delivered", False, "revenue / delivered; no variance data, directional only"),
    "revenue_per_conversion": ("revenue", "conversions", False, "revenue / conversions (AOV-like); directional only"),
}


def norm(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).strip().lower()).strip("_")


def map_columns(df, override):
    cols = {norm(c): c for c in df.columns}
    mapping = {}
    for field, names in ALIASES.items():
        if override and field in override:
            if override[field] in df.columns:
                mapping[field] = override[field]
            continue
        for n in names:
            if n in cols:
                mapping[field] = cols[n]
                break
    return mapping


def load(path, sheet=None, header_row=0):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xls"):
        return pd.read_excel(path, sheet_name=sheet if sheet is not None else 0, header=header_row)
    return pd.read_csv(path, header=header_row)


# ----------------------------------------------------------- campaign families
def load_family_map(path, sheet):
    """Read a campaign-mapping worksheet with an 'Original Campaign...' column and a
    'New Campaign...' column. Rows sharing an original campaign form one family.
    Family label = the shared name, or the common prefix before ' — ' / ' - ' of the new names."""
    raw = pd.read_excel(path, sheet_name=sheet, header=None)
    hdr = None
    for i, row in raw.iterrows():
        vals = [str(v).lower() for v in row.values]
        o = [j for j, v in enumerate(vals) if v.startswith("original campaign") and "type" not in v]
        n = [j for j, v in enumerate(vals) if v.startswith("new campaign") and "type" not in v]
        if o and n:
            hdr, oc, nc = i, o[0], n[0]
            break
    if hdr is None:
        raise ValueError(f"no 'Original Campaign' / 'New Campaign' header found in sheet '{sheet}'")
    pairs = []
    for i in range(hdr + 1, len(raw)):
        o, n = raw.iat[i, oc], raw.iat[i, nc]
        if pd.isna(o) or pd.isna(n):
            break                       # mapping table ends at the first blank row
        pairs.append((str(o).strip(), str(n).strip()))
    groups = {}
    for o, n in pairs:
        groups.setdefault(o, set()).add(n)
    fmap = {}
    for o, names in groups.items():
        if len(names) == 1:
            label = next(iter(names))
        else:
            heads = {re.split(r"\s+[—–-]\s+", x)[0] for x in names}
            label = heads.pop() if len(heads) == 1 else o
        for n in names:
            fmap[n] = label
    return fmap, {"mapping_rows": len(pairs), "families": sorted(set(fmap.values()))}


# -------------------------------------------------------------------- stats
def two_prop_z(x1, n1, x2, n2):
    """Two-proportion z-test. Returns (z, two-sided p) or (None, None)."""
    if min(n1, n2) <= 0:
        return None, None
    p1, p2 = x1 / n1, x2 / n2
    p = (x1 + x2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return None, None
    z = (p1 - p2) / se
    pval = math.erfc(abs(z) / math.sqrt(2))
    return round(z, 3), round(pval, 4)


def kpis_for(frame, m):
    """Pooled KPIs (sum numerator / sum denominator), never averages of rates."""
    out = {}
    for k, (num, den, _, _) in KPIS.items():
        if num in m and den in m:
            nn = pd.to_numeric(frame[m[num]], errors="coerce")
            dd = pd.to_numeric(frame[m[den]], errors="coerce")
            ok = nn.notna() & dd.notna()
            n, d = nn[ok].sum(), dd[ok].sum()
            out[k] = round(float(n / d), 6) if d > 0 else None
            if (~ok).any():
                out[k + "_rows_excluded_missing"] = int((~ok).sum())
    for f in NUMERIC_FIELDS:
        if f in m:
            out["total_" + f] = float(pd.to_numeric(frame[m[f]], errors="coerce").sum())
    out["campaign_rows"] = int(len(frame))
    return out


# --------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--current-start")
    ap.add_argument("--current-end")
    ap.add_argument("--baseline-weeks", type=int, default=4, help="baseline length in periods (weeks, or months with --granularity month)")
    ap.add_argument("--sheet", help="Excel sheet name (default: first sheet)")
    ap.add_argument("--mapping-sheet", help="worksheet holding the campaign mapping (Original Campaign -> New Campaign)")
    ap.add_argument("--primary-kpi", default="revenue_per_delivered", help="KPI used for the materiality guardrail")
    ap.add_argument("--materiality", type=float, default=5.0, help="percent change in the primary KPI that forces Checkpoint A")
    ap.add_argument("--keep-rows", default="", help="comma-separated flagged rows a human reviewed and chose to KEEP")
    ap.add_argument("--header-row", type=int, default=0, help="0-based row index of the column headers")
    ap.add_argument("--year", type=int, help="calendar year for month-name-only dates (must come from the source file)")
    ap.add_argument("--granularity", choices=["week", "month"], default="week")
    ap.add_argument("--map", help="JSON file mapping canonical field -> column name")
    ap.add_argument("--min-delivered", type=int, default=1000)
    ap.add_argument("--min-events", type=int, default=30)
    ap.add_argument("--drop-duplicates", action="store_true", help="exclude exact duplicate rows (only after human approval)")
    ap.add_argument("--exclude-rows", default="", help="comma-separated row indices to exclude (only after human approval)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    override = json.load(open(a.map)) if a.map else None
    raw = load(a.data, a.sheet, a.header_row).dropna(how="all").reset_index(drop=True)
    raw = raw.loc[:, [not str(c).startswith("Unnamed") or raw[c].notna().any() for c in raw.columns]]
    df = raw.copy()
    m = map_columns(df, override)

    # ---------------- STEP 1: INSPECT
    inspect = {
        "file": os.path.basename(a.data),
        "rows": int(len(df)),
        "columns": list(map(str, df.columns)),
        "dtypes": {str(c): str(t) for c, t in df.dtypes.items()},
        "mapped_fields": m,
        "unmapped_columns": [str(c) for c in df.columns if c not in m.values()],
        "missing_canonical_fields": [f for f in ALIASES if f not in m],
        "rate_like_columns": [str(c) for c in df.columns if re.search(r"rate|pct|percent|ctr|ctor", norm(c))],
    }
    if "send_date" in m:
        if pd.api.types.is_numeric_dtype(df[m["send_date"]]):
            df["_date"] = pd.NaT
            inspect["date_warning"] = (f"'{m['send_date']}' is numeric (e.g., a week number), not a calendar date; "
                                       "time comparisons disabled. Provide a real date column or a --map override.")
        else:
            vals = df[m["send_date"]].astype(str).str.strip().str[:3].str.title()
            months = {mn: i for i, mn in enumerate(["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"], 1)}
            if vals.isin(list(months)).all():
                if a.year:
                    df["_date"] = pd.to_datetime(pd.DataFrame({"year": a.year, "month": vals.map(months), "day": 1}))
                    inspect["date_note"] = (f"'{m['send_date']}' holds month names only; dated as the 1st of each month in {a.year} "
                                            "(year supplied via --year from the source file). Granularity is monthly.")
                else:
                    df["_date"] = pd.NaT
                    inspect["date_warning"] = (f"'{m['send_date']}' holds month names with no year; supply --year from the "
                                               "source file or time comparisons stay disabled.")
            else:
                df["_date"] = pd.to_datetime(df[m["send_date"]], errors="coerce")
        valid = df["_date"].dropna()
        inspect["date_range"] = [str(valid.min().date()), str(valid.max().date())] if len(valid) else None
        inspect["distinct_dates"] = int(valid.dt.normalize().nunique())
        inspect["distinct_iso_weeks"] = int(valid.dt.to_period("W-SUN").nunique())
        inspect["date_granularity_hint"] = (
            "monthly-or-coarser" if len(valid) and valid.dt.day.nunique() == 1 else "daily/weekly"
        )
    else:
        inspect["date_range"] = None
    inspect["kpis_calculable"] = [k for k, (n, d, _, _) in KPIS.items() if n in m and d in m]
    inspect["kpis_not_calculable"] = {
        k: f"missing {[x for x in (n, d) if x not in m]}" for k, (n, d, _, _) in KPIS.items() if not (n in m and d in m)
    }

    # ---------------- campaign families
    family_info = {"source": None}
    if "campaign_name" in m and a.mapping_sheet:
        fmap, family_info = load_family_map(a.data, a.mapping_sheet)
        family_info["source"] = f"worksheet '{a.mapping_sheet}'"
        names = df[m["campaign_name"]].astype(str).str.strip()
        fam = names.map(fmap).astype(object)
        unm = fam.isna()
        fam[unm] = "UNMAPPED: " + names[unm]
        df["_family"] = fam
        family_info["unmapped_campaigns"] = sorted(names[unm].unique().tolist())
    else:
        family_info = {"source": None, "note": "no --mapping-sheet supplied; campaign-family grouping not performed"}
    inspect["campaign_families"] = family_info

    # ---------------- STEP 2: VALIDATE
    issues = []

    def add(sev, check, detail, rows=None):
        allrows = [int(r) for r in rows] if rows is not None else []
        issues.append({"severity": sev, "check": check, "detail": detail,
                       "row_indices": allrows[:25], "_all_rows": allrows})

    for f in NUMERIC_FIELDS:
        if f in m:
            col = df[m[f]]
            coerced = pd.to_numeric(col, errors="coerce")
            bad = col.notna() & coerced.isna()
            if bad.any():
                add("error", "non_numeric", f"{m[f]} has non-numeric values", df.index[bad])
            df[m[f]] = coerced
            neg = coerced < 0
            if neg.any():
                add("error", "negative_value", f"{m[f]} has negative values", df.index[neg])
    for c in df.columns:
        if c == "_date":
            continue
        miss = df[c].isna()
        if miss.any():
            add("warning", "missing_values", f"{c}: {int(miss.sum())} missing", df.index[miss])
    if "_date" in df:
        bad = df["_date"].isna() & df[m["send_date"]].notna()
        if bad.any():
            add("error", "unparseable_date", "dates could not be parsed", df.index[bad])
    dup = raw.duplicated(keep="first")
    if dup.any():
        add("error", "duplicate_rows", f"{int(dup.sum())} exact duplicate rows (INCLUDED in KPIs unless human approves --drop-duplicates)", df.index[dup])
    key = [m[k] for k in ("send_date", "campaign_name") if k in m]
    if len(key) == 2:
        kd = df[~dup].duplicated(subset=key, keep=False).reindex(df.index, fill_value=False)
        if kd.any():
            add("warning", "duplicate_key", "same date + campaign appears more than once with different values", df.index[kd])

    def gt(a_, b_, sev, label):
        if a_ in m and b_ in m:
            r = df[m[a_]] > df[m[b_]]
            if r.any():
                add(sev, "logical_inconsistency", f"{label}: {int(r.sum())} rows", df.index[r])
    if a.mapping_sheet and "_family" in df and family_info.get("unmapped_campaigns"):
        u = df["_family"].str.startswith("UNMAPPED: ")
        add("warning", "unmapped_campaign", f"{u.sum()} rows have campaigns not in the mapping sheet; each kept as its own family", df.index[u])
    gt("delivered", "sent", "error", "delivered > sent")
    gt("opens", "delivered", "error", "opens > delivered (possible total vs unique opens)")
    gt("clicks", "delivered", "error", "clicks > delivered")
    gt("clicks", "opens", "warning", "clicks > opens (possible total clicks or MPP/image-blocking)")
    gt("conversions", "clicks", "warning", "conversions > clicks (conversions may not be click-attributed)")
    if "revenue" in m and "conversions" in m:
        r = (df[m["revenue"]] > 0) & (df[m["conversions"]] == 0)
        if r.any():
            add("warning", "logical_inconsistency", "revenue > 0 with zero conversions", df.index[r])
    if inspect["rate_like_columns"]:
        add("info", "precomputed_rates", f"file contains rate columns {inspect['rate_like_columns']}; "
            "script recalculates from counts and does not trust these. Compare definitions.")
    # revenue-ratio outliers, compared within campaign type (IQR x3), e.g. a mistyped revenue figure
    for k in ("revenue_per_conversion", "revenue_per_delivered"):
        n, d, _, _ = KPIS[k]
        if n in m and d in m:
            rr_all = df[m[n]] / df[m[d]].replace(0, np.nan)
            groups = df.groupby(m["campaign_type"]).groups if "campaign_type" in m else {"all": df.index}
            for g, idx in groups.items():
                rr = rr_all.loc[idx].dropna()
                if len(rr) < 4:
                    continue
                q1, q3 = rr.quantile(0.25), rr.quantile(0.75); iqr = q3 - q1
                if iqr > 0:
                    o = (rr > q3 + 3 * iqr) | (rr < q1 - 3 * iqr)
                    if o.any():
                        add("warning", "outlier", f"{k} within '{g}': {int(o.sum())} extreme rows (3x IQR); check for data-entry error", rr.index[o])
    # outliers on row-level rates (IQR x3)
    excluded = [int(x) for x in a.exclude_rows.split(",") if x.strip()]
    drop_mask = dup if a.drop_duplicates else pd.Series(False, index=df.index)
    clean = df[~drop_mask & ~df.index.isin(excluded)].copy()
    for k in ("open_rate", "ctr", "conversion_rate", "unsubscribe_rate"):
        n, d, _, _ = KPIS[k]
        if n in m and d in m:
            rr = clean[m[n]] / clean[m[d]].replace(0, np.nan)
            q1, q3 = rr.quantile(0.25), rr.quantile(0.75)
            iqr = q3 - q1
            if pd.notna(iqr) and iqr > 0:
                o = (rr > q3 + 3 * iqr) | (rr < q1 - 3 * iqr)
                if o.any():
                    add("warning", "outlier", f"{k}: {int(o.sum())} extreme rows (3x IQR)", rr.index[o])
            over = rr > 1
            if over.any():
                add("error", "rate_over_100pct", f"{k} > 100% in {int(over.sum())} rows", rr.index[over])

    # ---------------- STEP 3: KPIs (on de-duplicated data)
    overall = kpis_for(clean, m)
    breakdowns = {}
    for dim in ("campaign_type", "segment", "campaign_name"):
        if dim in m:
            breakdowns[dim] = {str(g): kpis_for(f, m) for g, f in clean.groupby(m[dim], dropna=False)}
    if "_family" in clean:
        breakdowns["campaign_family"] = {str(g): kpis_for(f, m) for g, f in clean.groupby("_family")}
    if "_date" in clean and clean["_date"].notna().any():
        cd = clean.dropna(subset=["_date"]).copy()
        cd["_week"] = cd["_date"].dt.to_period("W-SUN").dt.start_time.dt.date.astype(str)
        cd["_month"] = cd["_date"].dt.to_period("M").astype(str)
        breakdowns["week"] = {g: kpis_for(f, m) for g, f in cd.groupby("_week")}
        dmin, dmax = cd["_date"].min(), cd["_date"].max()
        partial = []
        if dmin.weekday() != 0: partial.append(str((dmin - timedelta(days=dmin.weekday())).date()))
        if dmax.weekday() != 6: partial.append(str((dmax - timedelta(days=dmax.weekday())).date()))
        inspect["partial_weeks"] = partial
        breakdowns["month"] = {g: kpis_for(f, m) for g, f in cd.groupby("_month")}

    # ---------------- STEP 4-5: COMPARE current vs baseline with significance
    comparison = {"performed": False}
    if "_date" in clean and clean["_date"].notna().any():
        cd = clean.dropna(subset=["_date"])
        if a.current_start and a.current_end:
            cs, ce = pd.Timestamp(a.current_start), pd.Timestamp(a.current_end)
        elif a.granularity == "month":
            lastp = cd["_date"].max().to_period("M")
            cs, ce = lastp.start_time, lastp.end_time.normalize()
        else:
            last = cd["_date"].max().normalize()
            ce = last - timedelta(days=(last.weekday() + 1) % 7) if last.weekday() != 6 else last
            cs = ce - timedelta(days=6)
        if a.granularity == "month":
            bs, be = (cs - pd.DateOffset(months=a.baseline_weeks)), cs - timedelta(days=1)
        else:
            bs, be = cs - timedelta(weeks=a.baseline_weeks), cs - timedelta(days=1)
        cur = cd[(cd["_date"] >= cs) & (cd["_date"] < ce + timedelta(days=1))]
        base = cd[(cd["_date"] >= bs) & (cd["_date"] < be + timedelta(days=1))]
        comparison = {"performed": len(cur) > 0 and len(base) > 0,
                      "current_period": [str(cs.date()), str(ce.date())],
                      "baseline_period": [str(bs.date()), str(be.date())],
                      "granularity": a.granularity,
                      "current_rows": int(len(cur)), "baseline_rows": int(len(base)),
                      "thresholds": {"min_delivered": a.min_delivered, "min_events": a.min_events, "alpha": 0.05}}
        if not comparison["performed"]:
            comparison["reason"] = "no rows in current or baseline window"

        def compare(c_frame, b_frame):
            res = {}
            for k, (num, den, testable, note) in KPIS.items():
                if num not in m or den not in m:
                    continue
                cok = c_frame[m[num]].notna() & c_frame[m[den]].notna()
                bok = b_frame[m[num]].notna() & b_frame[m[den]].notna()
                xn, xd = c_frame.loc[cok, m[num]].sum(), c_frame.loc[cok, m[den]].sum()
                yn, yd = b_frame.loc[bok, m[num]].sum(), b_frame.loc[bok, m[den]].sum()
                cv = xn / xd if xd > 0 else None
                bv = yn / yd if yd > 0 else None
                row = {"current": None if cv is None else round(float(cv), 6),
                       "baseline": None if bv is None else round(float(bv), 6),
                       "abs_change": None, "rel_change_pct": None, "z": None, "p_value": None,
                       "classification": "not_comparable", "definition": note}
                if cv is not None and bv is not None:
                    row["abs_change"] = round(float(cv - bv), 6)
                    row["rel_change_pct"] = round(float((cv - bv) / bv * 100), 2) if bv else None
                    small = min(xd, yd) < a.min_delivered or min(xn, yn) < a.min_events
                    if not testable:
                        row["classification"] = "directional_only"
                    elif small:
                        row["classification"] = "low_sample"
                    else:
                        z, p = two_prop_z(xn, xd, yn, yd)
                        row["z"], row["p_value"] = z, p
                        row["classification"] = "significant" if p is not None and p < 0.05 else "not_significant"
                    if k == "open_rate" and row["classification"] == "significant":
                        row["classification"] = "significant_but_weak_metric"
                res[k] = row
            return res

        if comparison["performed"]:
            comparison["overall"] = compare(cur, base)
            dims = [(d_, m[d_]) for d_ in ("campaign_type", "segment") if d_ in m]
            if "_family" in clean:
                dims.append(("campaign_family", "_family"))
            for dim, col in dims:
                if True:
                    comparison["by_" + dim] = {}
                    for g in sorted(set(cur[col].dropna()) | set(base[col].dropna()), key=str):
                        cf, bf = cur[cur[col] == g], base[base[col] == g]
                        if len(cf) and len(bf):
                            comparison["by_" + dim][str(g)] = compare(cf, bf)
                        else:
                            comparison["by_" + dim][str(g)] = {"note": "present in only one period - no fair comparison",
                                                               "current_rows": int(len(cf)), "baseline_rows": int(len(bf))}

    # ---------------- MATERIALITY GUARDRAIL (Checkpoint A trigger)
    # For each unresolved issue: recompute the primary KPI on the analysis set with and without
    # that issue's rows. impact % = (KPI_with - KPI_without) / KPI_without * 100. Done for the full
    # analysis set and for the current and baseline windows; the largest absolute impact counts.
    # Rows are never removed here; this only measures. An issue is resolved only if a human excluded
    # its rows (--exclude-rows / --drop-duplicates) or reviewed and kept them (--keep-rows).
    keep = [int(x) for x in a.keep_rows.split(",") if x.strip()]
    pk = a.primary_kpi
    windows = {"full_analysis_set": clean}
    if comparison.get("performed"):
        windows["current_period"], windows["baseline_period"] = cur, base
    def pkv(frame):
        n, d = KPIS[pk][0], KPIS[pk][1]
        if n not in m or d not in m:
            return None
        ok = frame[m[n]].notna() & frame[m[d]].notna()
        den = frame.loc[ok, m[d]].sum()
        return frame.loc[ok, m[n]].sum() / den if den > 0 else None
    for i in issues:
        rows = set(i["_all_rows"])
        if not rows:
            i["materiality"] = {"status": "not_row_level"}
            continue
        if rows <= set(excluded) or (i["check"] == "duplicate_rows" and a.drop_duplicates):
            i["materiality"] = {"status": "resolved_excluded_by_human"}
            continue
        if rows <= set(keep):
            i["materiality"] = {"status": "resolved_kept_by_human"}
            continue
        impacts = {}
        for wn, wf in windows.items():
            inw = wf.index.isin(list(rows))
            if not inw.any():
                continue
            w_with, w_without = pkv(wf), pkv(wf[~inw])
            if w_with is not None and w_without:
                impacts[wn] = round(float((w_with - w_without) / w_without * 100), 2)
        worst = max(impacts.values(), key=abs) if impacts else None
        i["materiality"] = {"status": "unresolved", "primary_kpi": pk, "impact_pct_by_window": impacts,
                            "max_abs_impact_pct": None if worst is None else abs(worst),
                            "exceeds_threshold": worst is not None and abs(worst) > a.materiality}
    blocking = [i for i in issues if i["severity"] == "error" and i["materiality"].get("status") == "unresolved"] + \
               [i for i in issues if i["severity"] != "error" and i["materiality"].get("exceeds_threshold")]
    checkpoint = {"required": bool(blocking), "primary_kpi": pk, "threshold_pct": a.materiality,
                  "reasons": [f"[{i['severity']}] {i['check']}: {i['detail']} rows={i['row_indices']}"
                              + (f" impact={i['materiality'].get('max_abs_impact_pct')}%" if i['materiality'].get('max_abs_impact_pct') is not None else "")
                              for i in blocking],
                  "rows_kept_by_human": keep}
    for i in issues:
        i.pop("_all_rows", None)

    result = {"inspect": inspect, "checkpoint_A": checkpoint, "validation": {
        "error_count": sum(i["severity"] == "error" for i in issues),
        "warning_count": sum(i["severity"] == "warning" for i in issues),
        "issues": issues, "rows_excluded_by_human": excluded, "duplicates_dropped_by_human": bool(a.drop_duplicates)}, "kpis_overall": overall, "breakdowns": breakdowns, "comparison": comparison}

    with open(os.path.join(a.out, "analysis.json"), "w") as fh:
        json.dump(result, fh, indent=2, default=str)

    # Human-readable digest
    L = [f"# Analysis digest: {inspect['file']}", "",
         f"Rows: {inspect['rows']} | Date range: {inspect.get('date_range')} | "
         f"ISO weeks: {inspect.get('distinct_iso_weeks')} | Granularity hint: {inspect.get('date_granularity_hint')}",
         f"Mapped fields: {m}", f"Missing fields: {inspect['missing_canonical_fields']}",
         f"KPIs not calculable: {inspect['kpis_not_calculable']}", "",
         f"## Validation: {result['validation']['error_count']} errors, {result['validation']['warning_count']} warnings"]
    for i in issues:
        mt = i.get("materiality", {})
        tag = mt.get("status", "")
        if tag == "unresolved":
            tag += f", primary-KPI impact {mt.get('max_abs_impact_pct')}%{' > threshold' if mt.get('exceeds_threshold') else ''}"
        L.append(f"- [{i['severity'].upper()}] {i['check']}: {i['detail']} rows={i['row_indices'][:10]} ({tag})")
    L += ["", f"## CHECKPOINT A: {'REQUIRED - stop for human decision' if checkpoint['required'] else 'not required'}"
          f" (primary KPI {pk}, threshold {a.materiality}%)"] + [f"- {r}" for r in checkpoint["reasons"]]
    L += ["", f"Campaign families: {family_info}"]
    L += [f"Rows excluded by human decision: {excluded} | duplicates dropped: {bool(a.drop_duplicates)}", "", "## Overall KPIs (pooled; see exclusions above)"]
    for k, v in overall.items():
        L.append(f"- {k}: {v}")
    if comparison.get("performed"):
        L += ["", f"## Current {comparison['current_period']} vs baseline {comparison['baseline_period']}",
              "| KPI | current | baseline | rel change % | p | class |", "|---|---|---|---|---|---|"]
        for k, r in comparison["overall"].items():
            L.append(f"| {k} | {r['current']} | {r['baseline']} | {r['rel_change_pct']} | {r['p_value']} | {r['classification']} |")
    else:
        L += ["", f"## Comparison not performed: {comparison.get('reason', 'no date field')}"]
    with open(os.path.join(a.out, "digest.md"), "w") as fh:
        fh.write("\n".join(L))
    print("\n".join(L))
    print(f"\nFull results: {os.path.join(a.out, 'analysis.json')}")


if __name__ == "__main__":
    main()
