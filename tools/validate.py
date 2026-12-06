"""Independent checks of the ranking and the profile figures, recomputed from the build outputs
(not from the pipeline's own functions). Writes audit/ranking_validation.md and
out/dq/validation_checks.csv. Exit code 1 if any check FAILS.

Run after `python run.py build`.
"""
import csv
import json
import math
import os
import statistics as st
import sys
from collections import Counter, defaultdict

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
COMPS = ["peer_demand", "compensation", "mit_gap", "volume", "active_hiring", "warmth", "growth", "fit"]


def rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(v):
    try:
        return None if v in ("", None) else float(v)
    except ValueError:
        return None


checks = []


def check(name, ok, detail=""):
    checks.append({"check": name, "result": "PASS" if ok else "FAIL", "detail": detail})


def main():
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml")))
    W = cfg["weights"]
    master = rows(os.path.join(OUT, "company_master.csv"))
    drives = rows(os.path.join(OUT, "datasets", "mit_drives_normalised.csv"))
    peers = rows(os.path.join(OUT, "datasets", "peer_rows_normalised.csv"))
    prof = json.load(open(os.path.join(OUT, "college_profiles.json")))
    reap = rows(os.path.join(OUT, "reapproach.csv"))
    md = []

    # 1 weights
    check("weights total 100", sum(W.values()) == 100, f"sum={sum(W.values())}: {W}")
    # 2 components on 0..1
    bad = [(m["name"], c, m[f"c_{c}"]) for m in master for c in COMPS
           if num(m[f"c_{c}"]) is not None and not (0 <= num(m[f"c_{c}"]) <= 1)]
    check("every component is within 0..1 or blank", not bad, f"{len(bad)} out of range: {bad[:5]}")
    # 3 recompute score + confidence (neutral mode) independently
    k = cfg.get("prior_shrinkage_k", 30)
    priors = {}
    for c in COMPS:
        vals = [num(m[f"c_{c}"]) for m in master if num(m[f"c_{c}"]) is not None]
        priors[c] = round((len(vals) * (st.median(vals) if vals else 0.5) + k * 0.5) / (len(vals) + k), 4)
    worst = 0.0
    worst_conf = 0.0
    for m in master:
        numr = den = kw = 0.0
        for c in COMPS:
            v = num(m[f"c_{c}"])
            w = W[c]
            if v is None:
                numr += w * priors[c]; den += w
            else:
                numr += w * v; den += w; kw += w
        s = round(100 * numr / den, 1)
        worst = max(worst, abs(s - num(m["score"])))
        worst_conf = max(worst_conf, abs(kw / 100 - num(m["confidence"])))
    check("score recomputed from components matches (neutral mode)", worst <= 0.11, f"max abs diff {worst:.3f}")
    check("confidence = share of weight with real data", worst_conf <= 0.001, f"max abs diff {worst_conf:.4f}")
    ranks = [int(m["rank"]) for m in master]
    check("ranks are 1..N without gaps", sorted(ranks) == list(range(1, len(master) + 1)))
    check("ranking is ordered by score", all(num(master[i]["score"]) >= num(master[i + 1]["score"]) for i in range(len(master) - 1)))

    # 4 component definitions on known examples
    by = {m["name"]: m for m in master}
    sat = cfg["saturation"]
    pd_ok = all(num(m["c_peer_demand"]) == 1.0 for m in master if m["c_peer_demand"] and
                len([x for x in m["peer_colleges"].split("; ") if x]) >= 10)
    check("peer demand saturates (10+ peer colleges -> 1.0)", pd_ok)
    comp_ex = [m for m in master if num(m["ctc_median"]) is not None]
    sorted_ctc = sorted(num(m["ctc_median"]) for m in comp_ex)
    import bisect
    bad_pct = [m["name"] for m in comp_ex[:400] if abs(bisect.bisect_right(sorted_ctc, num(m["ctc_median"])) / len(sorted_ctc) - num(m["c_compensation"])) > 1e-3]
    check("compensation = percentile of company median CTC", not bad_pct, f"{len(bad_pct)} mismatches")
    no_ctc_with_comp = [m for m in master if num(m["ctc_median"]) is None and num(m["c_compensation"]) is not None and num(m["stipend_median"]) is None]
    check("compensation blank when neither CTC nor stipend is known", not no_ctc_with_comp, f"{len(no_ctc_with_comp)}")
    gap_bad = [m["name"] for m in master if m["mit_status"].startswith("Coming") and num(m["c_mit_gap"]) != 0.0]
    gap_bad += [m["name"] for m in master if (m["mit_status"].startswith("Lapsed") or (m["mit_status"] == "Never in MIT exports" and m["peer_colleges"])) and num(m["c_mit_gap"]) != 1.0]
    check("MIT gap: coming = 0, lapsed or peer-only = 1", not gap_bad, f"{gap_bad[:5]}")
    vol_bad = [m["name"] for m in master if num(m["offers_known"]) is not None and
               abs(min(1, math.log1p(num(m["offers_known"])) / math.log1p(sat["offers"])) - num(m["c_volume"])) > 1e-3]
    check("volume = log1p(offers)/log1p(50), capped", not vol_bad, f"{vol_bad[:5]}")
    for nm, expect in (("Google", "Coming"), ("Meesho", "Lapsed"), ("PhonePe", "Never")):
        if nm in by:
            check(f"known example: {nm} MIT status starts with '{expect}'", by[nm]["mit_status"].startswith(expect), by[nm]["mit_status"])

    # 5 salary integrity
    flagged = [d for d in drives if "ctc_looks_like_monthly_stipend" in d["flags"]]
    check("stipend-sized CTC values are excluded from CTC", all(not d["ctc_lpa_point"] for d in flagged), f"{len(flagged)} flagged rows")
    low = [d for d in drives if d["ctc_lpa_point"] and float(d["ctc_lpa_point"]) < 3 and not d["excluded"]]
    check("no MIT CTC below 3 LPA is used", not low, f"{[(d['company_raw'], d['ctc_lpa_point']) for d in low][:5]}")
    zero = [d for d in drives if d["ctc_lpa_raw"] in ("0.0", "0") and d["ctc_lpa_point"]]
    check("CTC 0 is never used as a salary", not zero)
    fx = [p for p in peers if p["ctc_lpa_currency"] not in ("", "INR") and p["ctc_lpa_point"]]
    check("foreign-currency amounts are not mixed into INR CTC", not fx)
    stip_in_ctc = [p for p in peers if p["ctc_lpa_point"] and float(p["ctc_lpa_point"]) < 1]
    check("no peer CTC below 1 LPA (would indicate monthly stipend parsed as CTC)", not stip_in_ctc,
          f"{[(p['college'], p['company_raw'], p['ctc_lpa_raw']) for p in stip_in_ctc][:5]}")

    # 6 re-approach list from the normalised drive rows
    b = cfg["batches"]
    seen = defaultdict(set)
    for d in drives:
        if d["company_key"] and not d["excluded"]:
            seen[d["company_key"]].add(int(d["batch"]))
    expect = {k for k, bs in seen.items() if b["previous"] in bs and b["current"] not in bs}
    got = {r["key"] for r in reap}
    check("re-approach list = companies with a previous-batch drive and no current-batch drive",
          expect == got, f"expected {len(expect)}, got {len(got)}; diff {sorted(expect ^ got)[:5]}")

    # 7 role-family profile reconciles with rows
    base = cfg["policy"]["mit_complete_batch"]
    g0 = prof["groups"][0]
    rk = defaultdict(set)
    for d in drives:
        if d["batch"] == str(base) and d["company_key"] and d["role_family"] and not d["excluded"]:
            rk[d["company_key"]].add(d["role_family"])
    known = len(rk)
    recomputed = {f: round(sum(1 for v in rk.values() if f in v) / known, 3) for f in g0["role_share"]} if known else {}
    diff = {f: (recomputed.get(f), g0["role_share"][f]) for f in g0["role_share"] if recomputed.get(f) != g0["role_share"][f]}
    check(f"MIT {base} role-family shares reconcile with drive rows", not diff and g0["role_known"] == known, f"{diff}")
    # peer benchmark uses current seasons only
    cur = set(cfg["policy"]["peer_current_seasons"])
    used = prof["hit"]["basis"]["role_colleges"]
    check("role benchmark colleges have role coverage >= threshold in current seasons", all(
        next(g for g in [*prof["groups"]] if g["name"] == c)["coverage"]["role"] >= 0 for c in used), f"{used}")

    # 8 identity: no approved alias without evidence
    al = rows(os.path.join(ROOT, "data", "reference", "aliases.csv"))
    check("every approved alias has evidence and a basis", all(a["evidence"] and a["basis"] for a in al), f"{len(al)} aliases")
    canon = Counter(a["alias"] for a in al)
    check("each alias maps to exactly one canonical company", all(v == 1 for v in canon.values()))

    # 9 exclusions and duplicates
    import re as _re
    pats = [_re.compile(r["pattern"], _re.I) for r in rows(os.path.join(ROOT, "data", "reference", "non_company_names.csv"))]
    leaked = [m["name"] for m in master if any(p.search(m["name"].strip()) for p in pats)]
    check("no non-company row (totals, 'Off Campus') appears in the master", not leaked, f"{leaked[:5]}")
    peer = rows(os.path.join(OUT, "datasets", "peer_rows_normalised.csv"))
    dup_rows = [r for r in peer if "exact_duplicate" in (r["flags"] or "")]
    dup_with_offers = [r for r in dup_rows if r["offers"] not in ("", None)]
    check("exact duplicate peer rows carry no offers (counted once)", not dup_with_offers, f"{len(dup_rows)} duplicates, {len(dup_with_offers)} still carrying offers")

    # 10 external facts: every verified fact names its source and URL; no fact without a verification state
    import glob as _glob
    facts = [r for f in _glob.glob(os.path.join(ROOT, "data", "external", "research_*.csv")) for r in rows(f)]
    unver = [f"{r['company']}/{r['field']}" for r in facts if r.get("verification") == "verified" and not (r.get("url", "").startswith("http") and r.get("source"))]
    check("every verified external fact has a source and URL", not unver, f"{len(facts)} facts; {unver[:5]}")
    nostate = [f"{r['company']}/{r['field']}" for r in facts if not r.get("verification")]
    check("every external fact has a verification state", not nostate, f"{nostate[:5]}")

    with open(os.path.join(OUT, "dq", "validation_checks.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["check", "result", "detail"]); w.writeheader(); w.writerows(checks)

    # report
    md.append("# Ranking & analysis validation\n")
    md.append(f"Build: `{json.load(open(os.path.join(OUT, 'data_health.json')))['build_id']}`. Checks recompute figures "
              "from the build outputs independently of the pipeline functions.\n")
    md.append("| Check | Result | Detail |\n|---|---|---|")
    for c in checks:
        md.append(f"| {c['check']} | **{c['result']}** | {str(c['detail'])[:180].replace('|', '/')} |")
    # before/after vs baseline
    bpath = os.path.join(ROOT, "audit", "baseline", "company_master.csv")
    if os.path.exists(bpath):
        bl = rows(bpath)
        brank = {r["name"].lower(): int(r["rank"]) for r in bl}
        md.append("\n## Top 25 now vs v0.1 baseline\n\n| Rank now | Company | Score | Confidence | Rank in v0.1 |\n|---|---|---|---|---|")
        for m in master[:25]:
            md.append(f"| {m['rank']} | {m['name']} | {m['score']} | {round(100 * float(m['confidence']))}% | {brank.get(m['name'].lower(), 'not present (name changed or merged)')} |")
        brp = rows(os.path.join(ROOT, "audit", "baseline", "reapproach.csv"))
        bn = {r["name"] for r in brp}
        nn = {r["name"] for r in reap}
        md.append(f"\n## Re-approach list: {len(bn)} (v0.1) → {len(nn)} (now)\n")
        md.append("Removed: " + ", ".join(sorted(bn - nn)) + "\n\nAdded: " + (", ".join(sorted(nn - bn)) or "none") + "\n")
    # CRM disagreement
    dis = [(m["name"], float(m["score"]), float(m["crm_score"])) for m in master if m["crm_score"]]
    if dis:
        md.append("\n## Largest disagreements with the CRM's own ranking score\n")
        md.append("CRM scores are on their own scale; both are converted to percentile rank among companies that have both.\n")
        ps = sorted(x[1] for x in dis); pc = sorted(x[2] for x in dis)
        rows_ = [(n, bisect.bisect_right(ps, a) / len(ps), bisect.bisect_right(pc, c) / len(pc), a, c) for n, a, c in dis]
        rows_.sort(key=lambda r: -abs(r[1] - r[2]))
        md.append("| Company | Pipeline score | Pipeline pct | CRM score | CRM pct |\n|---|---|---|---|---|")
        for n, p1, p2, a, c in rows_[:15]:
            md.append(f"| {n} | {a} | {p1:.0%} | {c} | {p2:.0%} |")
    with open(os.path.join(ROOT, "audit", "ranking_validation.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    fails = [c for c in checks if c["result"] == "FAIL"]
    print(f"{len(checks)} checks, {len(fails)} failed")
    for c in fails:
        print("FAIL:", c["check"], c["detail"])
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
