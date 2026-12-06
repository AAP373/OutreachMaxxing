#!/usr/bin/env python3
"""Placement Intelligence pipeline.

    python run.py build            # read everything in data/, write out/
    python run.py enrich           # fetch external data for the companies that need it most
    python run.py all              # enrich, then build (what the scheduler runs)

Outputs (out/):
    dashboard.html        searchable dashboard (open in any browser)
    company_master.csv    one row per company, every feature + score
    reapproach.csv        companies that came for the previous batch but not the current one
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
from pi.profile import build_profiles, build_reapproach  # noqa: E402


def load_cfg():
    with open(os.path.join(ROOT, "config.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    for k, v in cfg["inputs"].items():
        cfg["inputs"][k] = os.path.join(ROOT, v)
    return cfg


def build(cfg):
    report = {"built_at": datetime.now().strftime("%Y-%m-%d %H:%M")}
    res = Resolver(cfg["inputs"]["aliases"])
    mit = ingest.read_mit_drives(cfg, res, report)
    mit_int = ingest.read_mit_internship(cfg, res, report)
    peers = ingest.read_peers(cfg, res, report)
    crm = ingest.read_crm(cfg, res, report)
    odb = ingest.read_outreach_db(cfg, res, report)
    results = ingest.read_mit_results(cfg, res, report)
    ext, ext_rep = load_facts(cfg["inputs"]["external"], res)
    report["external"] = ext_rep

    companies = build_companies(cfg, res, mit, mit_int, peers, crm, odb, results, ext)
    _, hit = build_profiles(cfg, mit, mit_int, peers, companies)
    params = compute_components(cfg, companies, hit["role"])
    priors = score_all(cfg, companies)
    groups, hit = build_profiles(cfg, mit, mit_int, peers, companies)  # again, now with ranks
    cur, prev, ib = cfg["batches"]["current"], cfg["batches"]["previous"], cfg["batches"]["internship"]
    reap = build_reapproach(cfg, companies, mit, prev, cur, odb)
    reap_int = build_reapproach(cfg, companies, mit, cur, ib, odb)
    for c in companies.values():
        c["why"] = why_text(c, cfg)

    # data health
    fields = ["ctc_median", "stipend_median", "offers_known", "industry", "branch_fams", "role_fams"]
    report["companies_total"] = len(companies)
    report["field_coverage"] = {f: round(sum(1 for c in companies.values() if c.get(f)) / len(companies), 3) for f in fields}
    report["component_coverage"] = {k: round(sum(1 for c in companies.values() if c["components"].get(k) is not None) / len(companies), 3)
                                    for k in COMPONENTS}
    review = res.review_queue(companies.keys())
    report["review_queue"] = len(review)
    report["unmapped_branch_tokens"] = _top_unmapped(mit + mit_int + peers)
    report["flagged_values"] = sorted({(r["company_raw"], r["batch"], r["ref"], r["ctc_flag"]) for r in mit if r.get("ctc_flag")})

    os.makedirs(os.path.join(ROOT, "out"), exist_ok=True)
    _write_master(companies, os.path.join(ROOT, "out", "company_master.csv"))
    _write_rows(reap, os.path.join(ROOT, "out", "reapproach.csv"))
    _write_rows(review, os.path.join(ROOT, "out", "review_queue.csv"))
    _write_results_template(companies, mit, cur, prev, os.path.join(ROOT, "out", "mit_results_template.csv"))
    with open(os.path.join(ROOT, "out", "college_profiles.json"), "w", encoding="utf-8") as f:
        json.dump({"groups": groups, "hit": hit}, f, indent=1, default=str)
    with open(os.path.join(ROOT, "out", "data_health.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)

    from pi.dashboard import render
    render(cfg, companies, groups, hit, reap, reap_int, params, priors, report, review,
           os.path.join(ROOT, "out", "dashboard.html"))
    print(f"Built {len(companies)} companies -> out/dashboard.html")
    return companies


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


def _write_master(companies, path):
    cols = ["rank", "name", "score", "confidence", "mit_status", "crm_status_cur", "crm_tier", "industry",
            "peer_colleges", "ctc_median", "ctc_max", "stipend_median", "offers_known", "branch_fams", "role_fams",
            "offer_kinds", "contacts_in_db", "alumni_contacts_db", "call_attempts", "last_call", "last_outcome",
            "crm_score"] + [f"c_{k}" for k in COMPONENTS] + ["external_fields", "why"]
    rows = []
    for c in sorted(companies.values(), key=lambda c: c["rank"]):
        r = {k: c.get(k) for k in cols if not k.startswith("c_")}
        r.update({f"c_{k}": c["components"].get(k) for k in COMPONENTS})
        r["external_fields"] = "; ".join(f"{k}={v['value']}" for k, v in c["external"].items())
        r["why"] = " | ".join(c["why"])
        rows.append(r)
    _write_rows(rows, path)


def _write_results_template(companies, mit, cur, prev, path):
    seen = set()
    rows = []
    for r in sorted(mit, key=lambda r: (-(r["batch"] or 0), r["company_raw"] or "")):
        if r["batch"] not in (cur, prev):
            continue
        k = (r["key"], r["batch"])
        if k in seen:
            continue
        seen.add(k)
        crm_h = [x.get("hires") for x in companies[r["key"]]["_crm"] if x["batch"] == r["batch"] and x.get("hires")]
        rows.append({"company": companies[r["key"]]["name"], "batch": r["batch"],
                     "hires": int(crm_h[0]) if crm_h else "", "rejected": "", "converted": "", "waitlisted": "", "notes": ""})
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
