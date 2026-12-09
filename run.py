#!/usr/bin/env python3
"""Placement Intelligence pipeline.

    python run.py build            # read everything in data/, write out/
    python run.py enrich           # fetch external data for the companies that need it most
    python run.py all              # enrich, then build (what the scheduler runs)

Outputs (out/):
    dashboard.html        searchable dashboard (open in any browser)
    company_master.csv    one row per company, every feature + score
    reapproach.csv        companies that came for the previous batch but not the current one
    reactivate.csv        current-batch drives that are only archived or competitions: counted as visits, to reactivate
    college_profiles.json profiling per college + 'where MIT takes a hit'
    review_queue.csv      possible duplicate company names to approve in data/aliases.csv
    data_health.json      what was read, what was matched, what is missing
    mit_results_template.csv  fill in hires / rejected / converted / waitlisted, drop into data/raw/mit_results/
"""
from __future__ import annotations

import csv
import json
import os
import sys
from datetime import datetime

import yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from pi import ingest  # noqa: E402
from pi.companies import Resolver  # noqa: E402
from pi.external import KNOWN_FIELDS, load_facts  # noqa: E402
from pi.model import COMPONENTS, build_companies, compute_components, score_all, why_text  # noqa: E402
from pi.profile import build_profiles, build_reactivate, build_reapproach  # noqa: E402


def load_cfg():
    with open(os.path.join(ROOT, "config.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    for k, v in cfg["inputs"].items():
        cfg["inputs"][k] = [os.path.join(ROOT, x) for x in v] if isinstance(v, list) else os.path.join(ROOT, v)
    cfg["_root"] = ROOT
    return cfg


def build(cfg):
    from pi.domains import DomainEvidence
    from pi.quality import write_quality_outputs
    report = {"built_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "build_id": _build_id()}
    res = Resolver(cfg["inputs"]["aliases"])
    exc, dom = ingest.Exceptions(), DomainEvidence()
    mit_all = ingest.read_mit_drives(cfg, res, report, exc, dom)
    mit_int = ingest.read_mit_internship(cfg, res, report, exc)
    peers_all = ingest.read_peers(cfg, res, report, exc)
    crm = ingest.read_crm(cfg, res, report, exc, dom)
    odb = ingest.read_outreach_db(cfg, res, report, exc, dom)
    results = ingest.read_mit_results(cfg, res, report, exc)
    ext, ext_rep = load_facts(cfg["inputs"]["external"], res)
    report["external"] = ext_rep
    domains = dom.finalize()
    # records that are not company evidence stay in the row datasets but not in companies
    mit = [r for r in mit_all if r.get("key")]
    peers = [r for r in peers_all if r.get("key")]
    report["excluded_rows"] = {"mit_drive": len(mit_all) - len(mit), "peer": len(peers_all) - len(peers)}

    companies = build_companies(cfg, res, mit, mit_int, peers, crm, odb, results, ext, domains)
    _, hit = build_profiles(cfg, mit, mit_int, peers, companies)
    params = compute_components(cfg, companies, hit["role"])
    priors = score_all(cfg, companies)
    groups, hit = build_profiles(cfg, mit, mit_int, peers, companies)  # again, now with ranks
    cur, prev, ib = cfg["batches"]["current"], cfg["batches"]["previous"], cfg["batches"]["internship"]
    reap = build_reapproach(cfg, companies, mit, prev, cur, odb)
    reap_int = build_reapproach(cfg, companies, mit, cur, ib, odb)
    react = build_reactivate(cfg, companies, mit, cur)
    for c in companies.values():
        c["why"] = why_text(c, cfg)

    fields = ["ctc_median", "stipend_median", "offers_known", "industry", "branch_fams", "role_fams"]
    report["companies_total"] = len(companies)
    report["field_coverage"] = {f: round(sum(1 for c in companies.values() if c.get(f)) / len(companies), 3) for f in fields}
    report["component_coverage"] = {k: round(sum(1 for c in companies.values() if c["components"].get(k) is not None) / len(companies), 3)
                                    for k in COMPONENTS}
    review = _review_rows()
    report["review_queue"] = sum(1 for r in review if (r.get("human_decision") or r["decision"]) == "UNRESOLVED")
    report["unmapped_branch_tokens"] = _top_unmapped(mit + mit_int + peers)
    report["flagged_values"] = sorted({(r["company_raw"], r["batch"], r["ref"], "; ".join(r["flags"]))
                                       for r in mit if any(f.startswith(("ctc_", "stipend_")) for f in r.get("flags", []))})
    report["identity"] = {"raw_names": sum(len(v) for v in res.names.values()), "canonical_companies": len(companies),
                          "aliases_applied": len(res.alias), "unresolved_pairs": report["review_queue"]}

    out = os.path.join(ROOT, "out")
    os.makedirs(out, exist_ok=True)
    _write_master(companies, os.path.join(out, "company_master.csv"))
    _write_enrichment_targets(companies, res, reap, react, os.path.join(out, "datasets", "enrichment_targets.csv"))
    _write_rows(reap, os.path.join(out, "reapproach.csv"))
    _write_rows(reap_int, os.path.join(out, "reapproach_internships.csv"))
    _write_rows(react, os.path.join(out, "reactivate.csv"))
    _write_results_template(companies, mit, cur, prev, os.path.join(out, "mit_results_template.csv"))
    with open(os.path.join(out, "college_profiles.json"), "w", encoding="utf-8") as f:
        json.dump({"groups": groups, "hit": hit}, f, indent=1, default=str)
    write_quality_outputs(cfg, out, report, exc, mit_all, mit_int, peers_all, crm, odb, companies, domains, res)
    with open(os.path.join(out, "data_health.json"), "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in report.items() if not k.startswith("_")}, f, indent=1, default=str)

    from pi.dashboard import render
    render(cfg, companies, groups, hit, reap, reap_int, params, priors, report, review,
           os.path.join(out, "dashboard.html"), react=react)
    print(f"Built {len(companies)} companies -> out/dashboard.html (build {report['build_id']})")
    return companies


def _build_id():
    import hashlib, subprocess
    try:
        rev = subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    except Exception:
        rev = "nogit"
    h = hashlib.sha256()
    for p in sorted(__import__("glob").glob(os.path.join(ROOT, "data", "raw", "original", "*", "*"))) + \
            sorted(__import__("glob").glob(os.path.join(ROOT, "data", "reference", "*.csv"))) + [os.path.join(ROOT, "config.yaml")]:
        if os.path.isfile(p):
            with open(p, "rb") as f:
                h.update(f.read())
    return f"{datetime.now():%Y%m%d-%H%M}-{rev}-in{h.hexdigest()[:8]}"


def _review_rows():
    p = os.path.join(ROOT, "data", "reference", "alias_review.csv")
    if not os.path.exists(p):
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _top_unmapped(recs):
    from collections import Counter
    c = Counter(t for r in recs for t in r.get("branches_unmapped", []))
    return c.most_common(40)


def _write_rows(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        if not rows:
            f.write(""); return
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow({k: ("; ".join(map(str, v)) if isinstance(v, list) else v) for k, v in r.items()})


API_FIELDS = {  # field -> which provider fills it
    "active_hiring": "JSearch", "job_posts_30d": "JSearch", "open_roles": "JSearch",
    "hq_location": "SerpAPI", "employee_count": "SerpAPI", "industry": "SerpAPI",
    "funding_recent": "funding feeds", "revenue_growth_pct": "manual research", "alumni_count": "PhantomBuster",
}


def _domain_conf(c):
    ev = (c.get("domain_evidence") or {}).get(c.get("domain")) or []
    s_ = " ".join(ev)
    if not c.get("domain"):
        return ""
    return "high" if ("email_domain" in s_ or "crm_website" in s_) else "low (logo URL only)"


def _write_enrichment_targets(companies, res, reap, react, path):
    """One row per company, in ranking order: what to search for, how to recognise the right company,
    and which API fields are still missing. Input for `python run.py enrich` and for manual research."""
    reap_k, react_k = {r["key"] for r in reap}, {r["key"] for r in react}
    rows = []
    for c in sorted(companies.values(), key=lambda c: c["rank"]):
        variants = sorted((res.names.get(c["key"]) or {}).keys(), key=lambda v: (-res.names[c["key"]][v], v))
        have = {k for k, v in c["external"].items() if k != "_status"}
        searched = {r["field"]: r["status"] for r in (c["external"].get("_status") or {}).get("value", [])}
        missing = [f for f in API_FIELDS if f not in have]
        ambiguous = len(c["key"]) <= 4 or c["key"] in {"eternal", "apple", "harness", "quince", "stride", "turing",
                                                          "pattern", "searce", "opus", "zeta", "graviton"}
        rows.append({
            "priority": c["rank"], "key": c["key"], "search_name": c["name"], "name_variants": " | ".join(variants[:8]),
            "domain": c.get("domain") or "", "domain_sources": "; ".join(f"{d} ({', '.join(sorted(set(s)))})"
                                                                         for d, s in (c.get("domain_evidence") or {}).items()),
            "domain_confidence": _domain_conf(c),
            "needs_domain_check": "yes" if ambiguous and _domain_conf(c) != "high" else "",
            "mit_status": c["mit_status"], "pay_bar": c.get("pay_bar") or "",
            "on_reapproach_list": "yes" if c["key"] in reap_k else "", "on_reactivate_list": "yes" if c["key"] in react_k else "",
            "peer_colleges": len(c["peer_colleges"]), "confidence": c["confidence"],
            "missing_api_fields": "; ".join(f"{f} ({API_FIELDS[f]})" for f in missing),
            "already_searched_not_found": "; ".join(f"{f}: {st}" for f, st in searched.items()),
        })
    _write_rows(rows, path)


def _write_master(companies, path):
    cols = ["rank", "name", "score", "confidence", "mit_status", "crm_status_cur", "crm_tier", "industry",
            "peer_colleges", "ctc_median", "ctc_max", "stipend_median", "offers_known", "branch_fams", "role_fams",
            "offer_kinds", "contacts_in_db", "alumni_contacts_db", "call_attempts", "last_call", "last_outcome",
            "crm_score"] + [f"c_{k}" for k in COMPONENTS] + ["external_fields", "why", "pay_bar", "intern_bar",
                                                             "mass_recruiter", "mit_hires"]
    rows = []
    for c in sorted(companies.values(), key=lambda c: c["rank"]):
        r = {k: c.get(k) for k in cols if not k.startswith("c_")}
        r.update({f"c_{k}": c["components"].get(k) for k in COMPONENTS})
        r["external_fields"] = "; ".join(f"{k}={v['value']}" for k, v in c["external"].items())
        r["why"] = " | ".join(c["why"])
        r["mit_hires"] = "; ".join(f"{b}: {int(n)}" for b, n in sorted(c.get("mit_hires", {}).items()))
        rows.append(r)
    _write_rows(rows, path)


def _write_results_template(companies, mit, cur, prev, path):
    """One row per company x batch that ran a drive. 'hires' is pre-filled from the CRM (students finally
    selected); the other counts stay blank until the placement office has them. Optional input."""
    seen, rows = set(), []
    for r in sorted(mit, key=lambda r: (-(r["batch"] or 0), r["company_raw"] or "")):
        if r["batch"] not in (cur, prev):
            continue
        k = (r["key"], r["batch"])
        if k in seen:
            continue
        seen.add(k)
        drives = [x for x in mit if x["key"] == r["key"] and x["batch"] == r["batch"]]
        c = companies[r["key"]]
        h = c.get("mit_hires", {}).get(r["batch"])
        rows.append({"company": companies[r["key"]]["name"], "batch": r["batch"],
                     "drive_ids": "; ".join(sorted({x["drive_id"] for x in drives})),
                     "offer_codes": "; ".join(sorted({x["offer_code"] or "" for x in drives})),
                     "applied": "", "shortlisted": "", "offers": "", "hires": "" if h is None else int(h),
                     "hires_source": c.get("mit_hires_source", {}).get(r["batch"], ""), "rejected": "",
                     "converted_ppo": "", "waitlisted": "", "offers_declined": "", "notes": "",
                     "source_document": "", "entered_by": "", "entered_on": ""})
    _write_rows(rows, path)


def enrich(cfg):
    from pi.enrich.runner import run_enrichment
    run_enrichment(cfg, ROOT)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    cfg = load_cfg()
    if cmd in ("enrich", "all"):
        enrich(cfg)
    if cmd in ("build", "all"):
        build(cfg)
