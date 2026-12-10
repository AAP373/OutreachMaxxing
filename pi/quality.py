"""Data-quality outputs written on every build (out/dq/ and out/datasets/).

Personal data rule: these files carry company names, record IDs and row numbers only. Phone
numbers are masked to the last 4 digits; contact names, e-mails and call remarks are never
written here.
"""
from __future__ import annotations

import csv
import json
import os
import re
from collections import Counter, defaultdict


def _w(path, rows, fields=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rows = list(rows)
    fields = fields or (list(rows[0].keys()) if rows else ["empty"])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("; ".join(map(str, v)) if isinstance(v, (list, tuple, set)) else v) for k, v in r.items()})


def _money_cols(prefix, m):
    m = m or {}
    return {f"{prefix}_raw": m.get("raw"), f"{prefix}_status": m.get("status"), f"{prefix}_point": m.get("point"),
            f"{prefix}_low": m.get("low"), f"{prefix}_high": m.get("high"), f"{prefix}_currency": m.get("currency"),
            f"{prefix}_components": json.dumps(m.get("components")) if m.get("components") else None,
            f"{prefix}_prior_low": m.get("prior_low"), f"{prefix}_prior_high": m.get("prior_high"), f"{prefix}_note": m.get("note")}


def write_quality_outputs(cfg, out, report, exc, mit_all, mit_int, peers_all, crm, odb, companies, domains, res):
    dq = os.path.join(out, "dq")
    ds = os.path.join(out, "datasets")
    _w(os.path.join(dq, "exceptions.csv"), exc.rows,
       ["severity", "source", "issue", "company", "field", "raw", "file", "sheet", "row", "record", "action"])
    _w(os.path.join(dq, "calls_unmatched.csv"), report.get("_calls_unmatched_rows", []),
       ["row", "contact_id", "phone_last4", "date", "outcome", "reason"])

    # normalised row datasets with provenance
    drows = []
    for r in mit_all:
        drows.append({"drive_id": r["drive_id"], "batch": r["batch"], "batches_all": r["batches_all"], "company_raw": r["company_raw"],
                      "company_key": r["key"], "company": companies[r["key"]]["name"] if r.get("key") in companies else None,
                      "excluded": r.get("exclude_reason"), "role": r["role"], "role_family": r["role_family"],
                      "offer_code": r["offer_code"], "offer_code_status": r["offer_code_status"], "drive_type": r["drive_type"],
                      **_money_cols("ctc_lpa", r["ctc_detail"]), **_money_cols("stipend_pm", r["stipend_detail"]),
                      "branches_raw": r["branches_raw"], "branch_families": r["branch_fams"], "branches_unmapped": r["branches_unmapped"],
                      "min_cgpa": r["min_cgpa"], "status": r["status"], "archived": r["archived"], "date": r["date"],
                      "created": r["created"], "flags": r["flags"], "file": r["file"], "row": r["row"]})
    _w(os.path.join(ds, "mit_drives_normalised.csv"), drows)
    prow = []
    for r in peers_all:
        prow.append({"college": r["college"], "college_raw": r["college_raw"], "sheet": r["sheet"], "row": r["row"],
                     "season": r["season"], "season_raw": r["season_raw"], "company_raw": r["company_raw"],
                     "company_key": r["key"], "excluded": r.get("exclude_reason"), "role": r["role"], "role_family": r["role_family"],
                     **_money_cols("ctc_lpa", r["ctc_detail"]), **_money_cols("stipend_pm", r["stipend_detail"]),
                     "offers": (r["offers"] or {}).get("n"), "offers_lower_bound": (r["offers"] or {}).get("lower_bound"),
                     "offers_raw": r["offers_raw"], "drive_status": r["drive_status"], "offer_type_raw": r["offer_type_raw"],
                     "branches_raw": r["branches_raw"], "branch_families": r["branch_fams"], "location": r["location"],
                     "source_ref": r["source_ref"], "flags": r["flags"]})
    _w(os.path.join(ds, "peer_rows_normalised.csv"), prow)
    _w(os.path.join(ds, "mit_internship_normalised.csv"), [
        {"company_raw": r["company_raw"], "company_key": r["key"], "batch": r.get("batch") or "UNKNOWN", "season_label": r["season_label"],
         **_money_cols("stipend_pm", r["stipend_detail"]), "duration_months": r["duration_months"], "branches_raw": r["branches_raw"],
         "branch_families": r["branch_fams"], "min_cgpa": r["min_cgpa"], "offers": (r["offers"] or {}).get("n"), "row": r["row"]}
        for r in mit_int])

    # peer coverage per college
    by = defaultdict(list)
    for r in peers_all:
        if r.get("key"):
            by[r["college"]].append(r)
    cur = set(cfg.get("policy", {}).get("peer_current_seasons", []))
    cov = []
    for c, rs in sorted(by.items(), key=lambda kv: -len(kv[1])):
        n = len(rs)
        pct = lambda fn: round(100 * sum(1 for r in rs if fn(r)) / n, 1)
        seasons = Counter(r["season"] for r in rs)
        cov.append({"college": c, "rows": n, "companies": len({r["key"] for r in rs}),
                    "seasons": "; ".join(f"{k or 'unknown'}:{v}" for k, v in sorted(seasons.items(), key=lambda kv: kv[0] or 0)),
                    "newest_season": max([s for s in seasons if s] or [None]) if any(seasons) else None,
                    "rows_current_season_pct": pct(lambda r: r["season"] in cur),
                    "season_pct": pct(lambda r: r["season"]), "role_pct": pct(lambda r: r["role"]),
                    "role_family_pct": pct(lambda r: r["role_family"]), "ctc_pct": pct(lambda r: r["ctc"]),
                    "ctc_text_only_pct": pct(lambda r: not r["ctc"] and r["ctc_raw"]), "stipend_pct": pct(lambda r: r["stipend"]),
                    "offers_pct": pct(lambda r: r["offers"]), "status_text_pct": pct(lambda r: r["drive_status"]),
                    "branches_pct": pct(lambda r: r["branch_fams"]), "location_pct": pct(lambda r: r["location"]),
                    "source_url_pct": pct(lambda r: r["source_ref"])})
    _w(os.path.join(dq, "peer_coverage.csv"), cov)
    report["peer_coverage"] = cov

    # batch report
    bc = Counter((r["file"], r["batch"]) for r in mit_all)
    multi = [r for r in mit_all if len(r["batches_all"]) > 1]
    _w(os.path.join(dq, "batch_report.csv"), [{"file": f, "batch": b, "drive_rows": n} for (f, b), n in sorted(bc.items())])
    report["batches"] = {"drives_per_batch": dict(Counter(r["batch"] for r in mit_all)),
                         "multi_batch_drives": len({r["drive_id"] for r in multi}),
                         "id_prefix_vs_batch": dict(Counter(f"{r['drive_id'][:2]}xxxx->{r['batch']}" for r in mit_all))}

    # salary exceptions
    sal = [d for d in drows if any(str(x).startswith(("ctc_", "stipend_")) for x in (d["flags"] or []))]
    _w(os.path.join(dq, "mit_salary_exceptions.csv"),
       [{**{k: d[k] for k in ("drive_id", "batch", "company_raw", "role", "offer_code", "ctc_lpa_raw", "stipend_pm_raw", "flags", "file", "row")},
         "decision": "WAITING FOR SOURCE OWNER", "corrected_value": "", "evidence": "", "approved_by": ""} for d in sal])

    # CRM reconciliation
    rec = []
    for k, rows in crm.items():
        for x in rows:
            rec.append({"company_key": k, "company": companies[k]["name"] if k in companies else k, "crm_name": x["company_raw"],
                        "batch": x["batch"], "status": x["status"], "rows_for_company": len(rows),
                        "rows_same_batch": sum(1 for y in rows if y["batch"] == x["batch"]), "hires": x["hires"],
                        "in_mit_exports": bool(companies.get(k, {}).get("mit_batches")), "file_row": x["row"]})
    _w(os.path.join(dq, "crm_reconciliation.csv"), rec)

    # identity: canonical -> raw variants + domains
    ident = []
    for k, c in companies.items():
        variants = res.names.get(k, {})
        ident.append({"company_key": k, "canonical_name": c["name"], "raw_variants": len(variants),
                      "variants": " | ".join(sorted(v for v in variants if v))[:500], "domain": c.get("domain"),
                      "domain_evidence": json.dumps(domains.get(k, {}))[:400]})
    _w(os.path.join(ds, "company_identity.csv"), sorted(ident, key=lambda r: r["canonical_name"].lower()))
    _w(os.path.join(ds, "company_domains.csv"),
       [{"company": companies[k]["name"] if k in companies else k, "company_key": k, "domain": d, "evidence": "/".join(src)}
        for k, ds_ in domains.items() for d, src in ds_.items()])
    report["dq_issue_summary"] = [{"source": s_, "severity": sev, "issue": iss[:140], "count": n} for (s_, sev, iss), n in
                                  Counter((e["source"], e["severity"], re.sub(r"\(.*?\)|'[^']*'", "(…)", e["issue"]))
                                          for e in exc.rows).most_common(60)]
    report["dq_counts"] = {f"{s} · {sev}": n for (s, sev), n in Counter((e["source"], e["severity"]) for e in exc.rows).items()}
