"""Company master + ranking components.

Every component is a number in 0..1 or None (= no data). None never removes a
company: the score fills it with a neutral prior (or skips it, per config),
and a separate `confidence` says how much of the score rests on real data.
"""
from __future__ import annotations

import bisect
import math
import statistics as st
from collections import Counter, defaultdict

from .external import KNOWN_FIELDS, as_bool, as_num

COMPONENTS = ["peer_demand", "compensation", "mit_gap", "volume", "active_hiring", "warmth", "growth", "fit"]
ALL_FAMS = ["CS_IT", "ELECTRONICS", "ELECTRICAL", "MECHANICAL_ALLIED", "CIVIL", "CHEMICAL", "BIO"]

CALL_SIGNAL = {"interested": 1.0, "referred to another person": 0.7, "call later long": 0.6,
               "retry": 0.5, "invalid number": 0.4, "not interested": 0.15}
CRM_SIGNAL = {"confirmed": 1.0, "jaf sent": 0.9, "follow up (call/mail)": 0.6, "mail sent": 0.5,
              "contacted (via phone)": 0.5, "on hold": 0.3, "declined": 0.1}


def _med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 2) if xs else None


def _pct_rank(sorted_vals, x):
    if x is None or not sorted_vals:
        return None
    i = bisect.bisect_right(sorted_vals, x)
    return round(i / len(sorted_vals), 4)


def build_companies(cfg, resolver, mit, mit_int, peers, crm, odb, results, ext):
    cur, prev, intern_b = cfg["batches"]["current"], cfg["batches"]["previous"], cfg["batches"]["internship"]
    pw = cfg.get("peer_weights", {})
    by = defaultdict(lambda: {"mit": [], "mit_int": [], "peer": []})
    for r in mit:
        by[r["key"]]["mit"].append(r)
    for r in mit_int:
        by[r["key"]]["mit_int"].append(r)
    for r in peers:
        by[r["key"]]["peer"].append(r)
    keys = set(by) | set(crm) | set(odb) | set(results) | set(ext)

    companies = {}
    for k in keys:
        g = by.get(k, {"mit": [], "mit_int": [], "peer": []})
        batches = sorted({r["batch"] for r in g["mit"] if r["batch"]})
        cur_drives = [r for r in g["mit"] if r["batch"] == cur]
        prev_drives = [r for r in g["mit"] if r["batch"] == prev]
        crm_rows = crm.get(k, [])
        crm_cur = [c for c in crm_rows if c["batch"] == cur]
        peer_cols = sorted({r["college"] for r in g["peer"]})
        peer_w = sum(pw.get(c, pw.get("default", 1.0)) for c in peer_cols)
        ctcs = [r["ctc"]["point"] for grp in ("mit", "peer") for r in g[grp] if r.get("ctc")]
        ctcs += [c["typical_ctc_lpa"] for c in crm_rows if c.get("typical_ctc_lpa")]
        stips = [r["stipend"]["point"] for grp in ("mit", "mit_int", "peer") for r in g[grp] if r.get("stipend")]
        offers_peer = sum(r["offers"]["n"] for r in g["peer"] if r.get("offers"))
        offers_mitint = sum(r["offers"]["n"] for r in g["mit_int"] if r.get("offers"))
        crm_hires = max([c["hires"] for c in crm_rows if c.get("hires")] or [0])
        res_hires = sum(r.get("hires") or 0 for r in results.get(k, []))
        any_offer_data = any(r.get("offers") for grp in ("peer", "mit_int") for r in g[grp]) or crm_hires or res_hires
        offers_total = offers_peer + offers_mitint + max(crm_hires, res_hires) if any_offer_data else None
        fams = sorted({f for grp in ("mit", "mit_int", "peer") for r in g[grp] for f in r.get("branch_fams", [])})
        role_fams = Counter(r["role_family"] for grp in ("mit", "peer") for r in g[grp] if r.get("role_family"))
        kinds = Counter(kd for grp in ("mit", "mit_int", "peer") for r in g[grp] for kd in r.get("offer_kinds", []))
        o = odb.get(k)
        calls = sorted(o["calls"], key=lambda c: c["date"] or "") if o else []
        e = ext.get(k, {})

        if cur_drives:
            mit_status = f"Coming ({cur})"
        elif prev_drives:
            mit_status = f"Lapsed (came {prev}, not {cur})"
        elif batches:
            mit_status = f"Other batch only ({', '.join(map(str, batches))})"
        elif g["mit_int"]:
            mit_status = "MIT internship list only"
        else:
            mit_status = "Never in MIT exports"

        logo = next((r.get("logo") for r in g["mit"] if r.get("logo")), None) or \
            next((c.get("logo") for c in crm_rows if c.get("logo")), None)
        industry = (e.get("industry") or {}).get("value") or next((c["sector"] for c in crm_rows if c.get("sector")), None)
        companies[k] = {
            "key": k, "name": resolver.display(k), "logo": logo,
            "mit_batches": batches, "mit_status": mit_status,
            "mit_cur_drives": len(cur_drives), "mit_prev_drives": len(prev_drives),
            "crm_status_cur": crm_cur[-1]["status"] if crm_cur else None,
            "crm_tier": next((c["tier"] for c in reversed(crm_rows) if c.get("tier")), None),
            "crm_owner": next((c["owner"] for c in reversed(crm_rows) if c.get("owner")), None),
            "crm_score": next((c["crm_score"] for c in reversed(crm_rows) if c.get("crm_score") is not None), None),
            "industry": industry,
            "peer_colleges": peer_cols, "peer_weight": round(peer_w, 2),
            "ctc_median": _med(ctcs), "ctc_max": max(ctcs) if ctcs else None, "ctc_n": len(ctcs),
            "stipend_median": _med(stips), "stipend_n": len(stips),
            "offers_known": offers_total,
            "branch_fams": fams, "role_fams": [f for f, _ in role_fams.most_common()],
            "offer_kinds": [f for f, _ in kinds.most_common()],
            "contacts_in_db": o["contacts"] if o else 0,
            "alumni_contacts_db": o["alumni_contacts"] if o else 0,
            "call_attempts": len(calls),
            "last_call": calls[-1]["date"] if calls else None,
            "last_outcome": calls[-1]["outcome"] if calls else None,
            "hr_known": any(c.get("hr_name") for c in crm_rows) or bool(o and o["contacts"]),
            "external": {f: v for f, v in e.items()},
            "_g": g, "_crm": crm_rows, "_odb": o, "_results": results.get(k, []),
        }
    return companies


def compute_components(cfg, companies, hit_index):
    sat = cfg["saturation"]
    ctc_sorted = sorted(c["ctc_median"] for c in companies.values() if c["ctc_median"] is not None)
    stip_sorted = sorted(c["stipend_median"] for c in companies.values() if c["stipend_median"] is not None)
    for c in companies.values():
        e = c["external"]
        comp = {}
        comp["peer_demand"] = round(min(1.0, c["peer_weight"] / sat["peer_colleges"]), 4) if c["peer_colleges"] else None
        if c["ctc_median"] is not None:
            comp["compensation"] = _pct_rank(ctc_sorted, c["ctc_median"])
        else:
            comp["compensation"] = _pct_rank(stip_sorted, c["stipend_median"])
        if c["mit_cur_drives"]:
            comp["mit_gap"] = 0.0
        elif c["mit_prev_drives"] or c["peer_colleges"] or c["mit_batches"]:
            comp["mit_gap"] = 1.0
        else:
            comp["mit_gap"] = None
        comp["volume"] = round(min(1.0, math.log1p(c["offers_known"]) / math.log1p(sat["offers"])), 4) \
            if c["offers_known"] is not None else None
        posts = as_num((e.get("job_posts_30d") or {}).get("value"))
        active = as_bool((e.get("active_hiring") or {}).get("value"))
        comp["active_hiring"] = round(min(1.0, posts / sat["job_posts_30d"]), 4) if posts is not None else \
            (1.0 if active else 0.0) if active is not None else None
        # warmth
        w = []
        alumni = as_num((e.get("alumni_count") or {}).get("value"))
        if alumni is not None:
            w.append(min(1.0, alumni / sat["alumni"]))
        elif c["alumni_contacts_db"]:
            w.append(min(1.0, c["alumni_contacts_db"] / sat["alumni"]))
        if c["hr_known"]:
            w.append(1.0)
        if c["last_outcome"]:
            sig = CALL_SIGNAL.get(c["last_outcome"].lower())
            if sig is not None:
                w.append(sig)
        crm_s = CRM_SIGNAL.get((c["crm_status_cur"] or "").lower())
        if crm_s is not None:
            w.append(crm_s)
        comp["warmth"] = round(sum(w) / len(w), 4) if w else None
        # growth
        gr = []
        fund = as_bool((e.get("funding_recent") or {}).get("value"))
        if fund is not None:
            gr.append(1.0 if fund else 0.0)
        rev = as_num((e.get("revenue_growth_pct") or {}).get("value"))
        if rev is not None:
            gr.append(max(0.0, min(1.0, rev / 30)))
        comp["growth"] = round(sum(gr) / len(gr), 4) if gr else None
        # fit
        f = []
        if c["branch_fams"]:
            f.append(1.0 if "ALL" in c["branch_fams"] else len(set(c["branch_fams"]) & set(ALL_FAMS)) / len(ALL_FAMS))
        hits = [hit_index[r]["score"] for r in c["role_fams"] if r in hit_index]
        if hits:
            f.append(max(hits))
        comp["fit"] = round(sum(f) / len(f), 4) if f else None
        c["components"] = comp
    return {"ctc_sorted": ctc_sorted, "stipend_sorted": stip_sorted}


def score_all(cfg, companies):
    W = cfg["weights"]
    mode = cfg.get("missing_mode", "neutral")
    priors = {}
    for comp in COMPONENTS:
        vals = [c["components"][comp] for c in companies.values() if c["components"].get(comp) is not None]
        priors[comp] = round(st.median(vals), 4) if vals else 0.5
    total_w = sum(W.values())
    for c in companies.values():
        num = den = known_w = 0.0
        for comp in COMPONENTS:
            v = c["components"].get(comp)
            w = W.get(comp, 0)
            if v is None:
                if mode == "neutral":
                    num += w * priors[comp]; den += w
            else:
                num += w * v; den += w; known_w += w
        c["score"] = round(100 * num / den, 1) if den else 0.0
        c["confidence"] = round(known_w / total_w, 3) if total_w else 0.0
    ranked = sorted(companies.values(), key=lambda c: (-c["score"], -c["confidence"], c["name"].lower()))
    for i, c in enumerate(ranked, 1):
        c["rank"] = i
    return priors


def why_text(c, cfg):
    """Plain-language reasons built only from data present."""
    cur, prev = cfg["batches"]["current"], cfg["batches"]["previous"]
    bits = []
    if c["peer_colleges"]:
        bits.append(f"Recruits at {len(c['peer_colleges'])} peer college(s): {', '.join(c['peer_colleges'][:5])}"
                    + ("…" if len(c["peer_colleges"]) > 5 else ""))
    if c["mit_prev_drives"] and not c["mit_cur_drives"]:
        bits.append(f"Came to MIT for {prev} but has no {cur} drive yet")
    if c["ctc_median"]:
        bits.append(f"Known CTC around {c['ctc_median']} LPA ({c['ctc_n']} data point(s))")
    elif c["stipend_median"]:
        bits.append(f"Known stipend around ₹{int(c['stipend_median']):,}/month")
    if c["offers_known"]:
        bits.append(f"At least {int(c['offers_known'])} known offers/hires across sources")
    e = c["external"]
    for f in ("active_hiring", "job_posts_30d", "funding_recent", "alumni_count"):
        if f in e:
            bits.append(f"{KNOWN_FIELDS.get(f, f)}: {e[f]['value']} ({e[f]['source']})")
    if c["alumni_contacts_db"]:
        bits.append(f"{c['alumni_contacts_db']} alumni contact(s) in calling DB")
    return bits
