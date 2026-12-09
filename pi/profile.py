"""College-wise profiling, 'where MIT takes a hit', and the re-approach list."""
from __future__ import annotations

import statistics as st
from collections import Counter, defaultdict

ROLE_FAMS = ["Software / SDE", "Data / AI / ML", "Hardware / VLSI / Embedded", "Quant / Trading / Finance",
             "Core / Manufacturing", "Analyst / Consulting / Business"]
BRANCH_FAMS = ["CS_IT", "ELECTRONICS", "ELECTRICAL", "MECHANICAL_ALLIED", "CIVIL", "CHEMICAL", "BIO"]
CTC_BANDS = [("< 6", 0, 6), ("6–10", 6, 10), ("10–15", 10, 15), ("15–25", 15, 25), ("25+", 25, 1e9)]


def _band(x):
    for name, lo, hi in CTC_BANDS:
        if lo <= x < hi:
            return name
    return None


def _group_profile(name, recs, mit_cur_keys, mit_any_keys, companies, kind):
    by_company = defaultdict(list)
    for r in recs:
        by_company[r["key"]].append(r)
    n = len(by_company)
    fam_cnt, fam_known = Counter(), 0
    br_cnt, br_known = Counter(), 0
    band_cnt = Counter()
    ctcs, stips = [], []
    kind_cnt = Counter()
    seasons = Counter()
    industries = Counter()
    for k, rs in by_company.items():
        fams = {r["role_family"] for r in rs if r.get("role_family")}
        if fams:
            fam_known += 1
            fam_cnt.update(fams)
        bf = {f for r in rs for f in r.get("branch_fams", [])}
        if bf:
            br_known += 1
            br_cnt.update(BRANCH_FAMS if "ALL" in bf else bf)
        cs = [r["ctc"]["point"] for r in rs if r.get("ctc")]
        if cs:
            m = st.median(cs); ctcs.append(m); band_cnt[_band(m)] += 1
        ss = [r["stipend"]["point"] for r in rs if r.get("stipend")]
        if ss:
            stips.append(st.median(ss))
        kind_cnt.update({kd for r in rs for kd in r.get("offer_kinds", [])})
        seasons.update({r.get("season") for r in rs if r.get("season")})
        ind = companies.get(k, {}).get("industry")
        industries[ind or "Unknown"] += 1
    missing = []
    if kind == "peer":
        for k in by_company:
            if k not in mit_any_keys:
                c = companies.get(k, {})
                missing.append({"key": k, "name": c.get("name", k), "ctc": c.get("ctc_median"),
                                "stipend": c.get("stipend_median"), "peers": len(c.get("peer_colleges", [])),
                                "score": c.get("score"), "rank": c.get("rank")})
        missing.sort(key=lambda m: (-(m["ctc"] or 0), -(m["stipend"] or 0), -m["peers"], m["key"]))
    pct = lambda d, base: {f: round(d[f] / base, 3) if base else None for f in d}
    return {
        "name": name, "kind": kind, "companies": n, "records": len(recs),
        "seasons": sorted(s for s in seasons if s), "season_counts": {str(k): v for k, v in sorted(seasons.items())},
        "newest_season": max([s for s in seasons if s] or [None]) if any(seasons) else None,
        "rows_without_season": sum(1 for r in recs if not r.get("season")),
        "sources": sorted({r.get("segment") or r["source"] for r in recs}),
        "role_share": {f: (round(fam_cnt[f] / fam_known, 3) if fam_known else None) for f in ROLE_FAMS},
        "role_known": fam_known,
        "branch_share": {f: (round(br_cnt[f] / br_known, 3) if br_known else None) for f in BRANCH_FAMS},
        "branch_known": br_known,
        "ctc_known": len(ctcs), "ctc_median": round(st.median(ctcs), 2) if ctcs else None,
        "ctc_p75": round(sorted(ctcs)[int(0.75 * (len(ctcs) - 1))], 2) if ctcs else None,
        "ctc_max": round(max(ctcs), 2) if ctcs else None,
        "ctc_bands": {b[0]: band_cnt.get(b[0], 0) for b in CTC_BANDS},
        "stipend_known": len(stips), "stipend_median": round(st.median(stips)) if stips else None,
        "offer_kinds": dict(kind_cnt.most_common()),
        "industries": dict(industries.most_common(8)),
        "overlap_mit_current": sum(1 for k in by_company if k in mit_cur_keys) if kind == "peer" else None,
        "overlap_mit_any": sum(1 for k in by_company if k in mit_any_keys) if kind == "peer" else None,
        "not_at_mit": missing[:150], "not_at_mit_total": len(missing),
        "coverage": {
            "role": round(fam_known / n, 3) if n else 0, "branches": round(br_known / n, 3) if n else 0,
            "ctc": round(len(ctcs) / n, 3) if n else 0, "stipend": round(len(stips) / n, 3) if n else 0,
            "offers": round(sum(1 for rs in by_company.values() if any(r.get("offers") for r in rs)) / n, 3) if n else 0,
        },
    }


def build_profiles(cfg, mit, mit_int, peers, companies):
    cur, prev, ib = cfg["batches"]["current"], cfg["batches"]["previous"], cfg["batches"]["internship"]
    mit_cur = [r for r in mit if r["batch"] == cur]
    mit_any_keys = {r["key"] for r in mit} | {r["key"] for r in mit_int}
    mit_cur_keys = {r["key"] for r in mit_cur}
    groups = [
        _group_profile(f"MIT Manipal {cur}", mit_cur, mit_cur_keys, mit_any_keys, companies, "mit"),
        _group_profile(f"MIT Manipal {prev}", [r for r in mit if r["batch"] == prev], mit_cur_keys, mit_any_keys, companies, "mit"),
        _group_profile(f"MIT Manipal {ib}", [r for r in mit if r["batch"] == ib], mit_cur_keys, mit_any_keys, companies, "mit"),
    ]
    by_col = defaultdict(list)
    for r in peers:
        by_col[r["college"]].append(r)
    for col in sorted(by_col, key=lambda c: -len({r["key"] for r in by_col[c]})):
        groups.append(_group_profile(col, by_col[col], mit_cur_keys, mit_any_keys, companies, "peer"))

    # ---- like-for-like comparison -------------------------------------------------
    # MIT side: the last COMPLETE season (policy.mit_complete_batch), not the one in progress.
    # Peer side: only rows from current seasons (policy.peer_current_seasons), compared college
    # by college; the benchmark is the MEDIAN of per-college shares over colleges whose field
    # coverage is good enough. Pooling all colleges would let the biggest sheets (SRM, Thapar)
    # decide the benchmark, and old seasons would count as current.
    pol = cfg.get("policy", {})
    base_b = pol.get("mit_complete_batch", prev)
    cur_seasons = set(pol.get("peer_current_seasons", []))
    min_cov = cfg.get("comparison_min_coverage", 0.6)
    mit_base_rows = [r for r in mit if r["batch"] == base_b]
    mit_base = _group_profile(f"MIT Manipal {base_b} (complete season)", mit_base_rows, mit_cur_keys, mit_any_keys, companies, "mit")
    cur_rows = [r for r in peers if (r.get("season") in cur_seasons) or not cur_seasons]
    by_col_cur = defaultdict(list)
    for r in cur_rows:
        by_col_cur[r["college"]].append(r)
    cur_profiles = {c: _group_profile(c, rs, mit_cur_keys, mit_any_keys, companies, "peer") for c, rs in by_col_cur.items()}

    def bench(field, cov_field, keys):
        cols = [p for p in cur_profiles.values() if p["coverage"][cov_field] >= min_cov and p[f"{field}_known"] >= 20]
        out = {}
        for k in keys:
            vals = [p[f"{field}_share"][k] for p in cols if p[f"{field}_share"].get(k) is not None]
            out[k] = round(st.median(vals), 3) if vals else None
        return out, sorted(p["name"] for p in cols)

    role_bench, role_cols = bench("role", "role", ROLE_FAMS)
    hit_role = {}
    for f in ROLE_FAMS:
        p, m = role_bench.get(f), mit_base["role_share"].get(f)
        if p is None or m is None:
            continue
        denom = max(p, m) or 1
        hit_role[f] = {"peer_share": p, "mit_share": m, "gap": round(p - m, 3),
                       "score": round(((p - m) / denom + 1) / 2, 4),
                       "peer_colleges_used": len(role_cols),
                       "per_college": {c: cur_profiles[c]["role_share"].get(f) for c in role_cols},
                       "mit_count": round((m or 0) * mit_base["role_known"]), "mit_role_known": mit_base["role_known"]}
    # CTC bands: annual CTC only, MIT base season vs per-college median share
    def band_shares(pf):
        tot = sum(pf["ctc_bands"].values())
        return {b: (pf["ctc_bands"][b] / tot if tot else None) for b in pf["ctc_bands"]}
    band_cols = [p for p in cur_profiles.values() if p["ctc_known"] >= 20]
    mb = band_shares(mit_base)
    hit_band = {}
    for bname in mit_base["ctc_bands"]:
        vals = [band_shares(p)[bname] for p in band_cols if band_shares(p)[bname] is not None]
        hit_band[bname] = {"peer_share": round(st.median(vals), 3) if vals else None,
                           "mit_share": round(mb[bname], 3) if mb[bname] is not None else None,
                           "peer_colleges_used": len(band_cols)}
    branch_bench, branch_cols = bench("branch", "branches", BRANCH_FAMS)
    hit_branch = {f: {"peer_share": branch_bench.get(f), "mit_share": mit_base["branch_share"].get(f),
                      "peer_colleges_used": len(branch_cols)} for f in BRANCH_FAMS}

    # companies recruiting at 2+ peers in CURRENT seasons and never in MIT exports
    def cur_peers(c):
        return c.get("peer_colleges_current", [])
    multi_missing = sorted(
        [c for c in companies.values() if len(cur_peers(c)) >= 2 and not c["mit_batches"] and c["mit_status"] == "Never in MIT exports"],
        key=lambda c: (-len(cur_peers(c)), -(c["ctc_median"] or 0), c["key"]))  # key breaks ties: same order on every machine
    multi_missing_any = [c for c in companies.values() if len(c["peer_colleges"]) >= 2 and not c["mit_batches"]
                         and c["mit_status"] == "Never in MIT exports"]
    hit = {
        "basis": {"mit": f"MIT {base_b} (complete season), {mit_base['companies']} companies",
                  "peers": f"seasons {sorted(cur_seasons)}; median of per-college shares; colleges need >= {int(min_cov * 100)}% "
                           f"coverage of the field and >= 20 companies with it",
                  "role_colleges": role_cols, "branch_colleges": branch_cols,
                  "ctc_colleges": sorted(p["name"] for p in band_cols),
                  "branch_caveat": "MIT records eligibility (portal lists, '*' = all branches); most peer sheets record "
                                   "branches of placed students or a short list. Treat the branch comparison as indicative only."},
        "role": hit_role, "ctc_band": hit_band, "branch": hit_branch,
        "pooled": {"companies": len({r['key'] for r in cur_rows}), "records": len(cur_rows),
                   "ctc_known": sum(p["ctc_known"] for p in cur_profiles.values()),
                   "ctc_median": round(st.median([p["ctc_median"] for p in band_cols if p["ctc_median"]]), 2) if band_cols else None,
                   "mit_base_ctc_median": mit_base["ctc_median"], "mit_base_ctc_known": mit_base["ctc_known"]},
        "missing_multi_peer": [{"key": c["key"], "name": c["name"], "peers": cur_peers(c), "peers_all": c["peer_colleges"],
                                "ctc": c["ctc_median"], "stipend": c["stipend_median"], "rank": c.get("rank"), "score": c.get("score")}
                               for c in multi_missing[:200]],
        "missing_multi_peer_total": len(multi_missing),
        "missing_multi_peer_total_any_season": len(multi_missing_any),
    }
    groups = [g for g in groups if g["name"] != f"MIT Manipal {base_b}"]
    groups.insert(0, mit_base)
    return groups, hit


def build_reapproach(cfg, companies, mit, older, newer, odb):
    """Companies with drives for batch `older` and none for batch `newer`."""
    by = defaultdict(lambda: defaultdict(list))
    for r in mit:
        if r["batch"] in (older, newer):
            by[r["key"]][r["batch"]].append(r)
    rows = []
    for k, b in by.items():
        if b.get(older) and not b.get(newer):
            c = companies[k]
            ds = b[older]
            crm_new = [x for x in c["_crm"] if x["batch"] == newer]
            rows.append({
                "key": k, "name": c["name"], "rank": c.get("rank"), "score": c.get("score"),
                "drives": len(ds),
                "roles": sorted({d["role"] for d in ds if d.get("role")}),
                "offer_codes": sorted({d.get("offer_code") for d in ds if d.get("offer_code")}),
                "ctc": max([d["ctc"]["point"] for d in ds if d.get("ctc")] or [None], key=lambda x: x or 0),
                "stipend": max([d["stipend"]["point"] for d in ds if d.get("stipend")] or [None], key=lambda x: x or 0),
                "branches": sorted({f for d in ds for f in d.get("branch_fams", [])}),
                "last_date": max([d["date"] for d in ds if d.get("date")] or [None], key=lambda x: x or ""),
                "statuses": sorted({d.get("status") for d in ds if d.get("status")}),
                "other_batches": [x for x in c["mit_batches"] if x not in (older, newer)],
                "crm_status_new": crm_new[-1]["status"] if crm_new else None,
                "crm_owner": c.get("crm_owner"),
                "call_attempts": c["call_attempts"], "last_call": c["last_call"], "last_outcome": c["last_outcome"],
                "peer_count": len(c["peer_colleges"]),
                "hires_known": sum((x.get("hires") or 0) for x in c["_crm"] if x["batch"] == older) or None,
                "pay_bar": c.get("pay_bar"), "mass_recruiter": c.get("mass_recruiter"),
            })
    rows.sort(key=lambda r: (r["rank"] or 1e9))
    return rows


def build_reactivate(cfg, companies, mit, batch):
    """Companies whose only drives for `batch` are archived or competitions: they count as visits,
    but the company has not actually come yet, so they are listed for reactivation."""
    by = defaultdict(list)
    for r in mit:
        if r["batch"] == batch:
            by[r["key"]].append(r)
    rows = []
    for k, ds in by.items():
        arch = all(d.get("archived") for d in ds)
        comp = all("possible_competition" in d.get("flags", []) for d in ds)
        if not (arch or comp):
            continue
        if any((d.get("status") or "").lower() == "completed" for d in ds):
            continue  # a completed drive means the company did come
        c = companies[k]
        rows.append({
            "key": k, "name": c["name"], "rank": c.get("rank"), "score": c.get("score"),
            "reason": "only archived drive(s)" if arch and not comp else "only competition(s)" if comp and not arch else "archived competition",
            "drives": len(ds), "roles": sorted({d["role"] for d in ds if d.get("role")}),
            "offer_codes": sorted({d.get("offer_code") for d in ds if d.get("offer_code")}),
            "statuses": sorted({d.get("status") for d in ds if d.get("status")}),
            "last_date": max([d["date"] for d in ds if d.get("date")] or [None], key=lambda x: x or ""),
            "ctc": c["ctc_median"], "stipend": c["stipend_median"], "pay_bar": c.get("pay_bar"),
            "crm_status_new": c["crm_status_cur"], "crm_owner": c.get("crm_owner"),
            "call_attempts": c["call_attempts"], "last_call": c["last_call"], "last_outcome": c["last_outcome"],
            "peer_count": len(c["peer_colleges"]), "other_batches": [x for x in c["mit_batches"] if x != batch],
        })
    rows.sort(key=lambda r: (r["rank"] or 1e9))
    return rows
