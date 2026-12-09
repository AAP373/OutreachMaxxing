"""Write out/dq_report.md from the latest build: data health, exceptions, coverage,
validation checks, dashboard tests and release gates. Run after build + validate + test_dashboard.
Usage: python tools/dq_report.py"""
import csv
import glob
import hashlib
import json
import os
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")


def rows(p):
    p = os.path.join(OUT, p)
    return list(csv.DictReader(open(p, encoding="utf-8"))) if os.path.exists(p) else []


def table(head, body):
    s = "| " + " | ".join(head) + " |\n|" + "---|" * len(head) + "\n"
    for r in body:
        s += "| " + " | ".join(str(x) for x in r) + " |\n"
    return s


def main():
    h = json.load(open(os.path.join(OUT, "data_health.json")))
    checks = rows("dq/validation_checks.csv")
    tests_p = os.path.join(OUT, "dq", "dashboard_tests.json")
    tests = json.load(open(tests_p)) if os.path.exists(tests_p) else []
    exc = rows("dq/exceptions.csv")
    master = rows("company_master.csv")

    md = [f"# Data-quality and exception report\n\nBuild `{h['build_id']}` · built {h['built_at']}\n"]

    man = list(csv.DictReader(open(os.path.join(ROOT, "audit", "source_manifest.csv"), encoding="utf-8")))
    have = {os.path.basename(f): hashlib.sha256(open(f, "rb").read()).hexdigest()[:16]
            for f in glob.glob(os.path.join(ROOT, "data", "raw", "original", "*", "*")) if os.path.isfile(f)}
    changed = [m["file"] for m in man if have.get(m["file"]) != m["sha256_16"]]
    codes = list(csv.DictReader(open(os.path.join(ROOT, "data", "reference", "offer_codes.csv"), encoding="utf-8")))
    unconf = [c["code"] for c in codes if c["status"] != "CONFIRMED"]
    hires_n = sum(1 for m in master if m.get("mit_hires"))
    gates = [
        ("Original source files unchanged since audit", not changed, f"{len(man) - len(changed)}/{len(man)} files match the SHA-256 in audit/source_manifest.csv" + (f"; changed/missing: {', '.join(changed)}" if changed else "")),
        ("No company dropped for missing data", len(master) == h["companies_total"], f"{len(master)} companies in master"),
        ("Independent recomputation of every score matches", all(c["result"] == "PASS" for c in checks), f"{sum(c['result'] == 'PASS' for c in checks)}/{len(checks)} validation checks pass"),
        ("Dashboard figures match the master", tests and all(t["result"] == "PASS" for t in tests), f"{sum(t['result'] == 'PASS' for t in tests)}/{len(tests)} browser tests pass" if tests else "browser tests not run"),
        ("Offer-type codes confirmed by placement office", not unconf, f"{len(codes) - len(unconf)}/{len(codes)} codes CONFIRMED" + (f"; open: {', '.join(unconf)}" if unconf else "")),
        ("Identity review complete", h["identity"]["unresolved_pairs"] == 0, f"{h['identity']['unresolved_pairs']} look-alike pairs await a human decision"),
        ("MIT students-selected counts loaded", hires_n > 0, f"{hires_n} companies have MIT selections (CRM 'hires'); applied/shortlisted counts not available"),
        ("External hiring signal covers the top of the ranking", h["component_coverage"]["active_hiring"] >= 0.05, f"active hiring known for {h['component_coverage']['active_hiring']:.1%} of companies"),
    ]
    md.append("## Release gates\n\nGates marked OPEN do not block using the dashboard, but every score that depends on them carries lower confidence.\n\n")
    md.append(table(["Gate", "State", "Evidence"], [(g, "MET" if ok else "OPEN", e) for g, ok, e in gates]))

    md.append("\n## Sources read\n\n")
    md.append(table(["Source", "Figure"], [
        ("MIT drive exports", f"{h['mit_drives']['files']} files, {h['mit_drives']['rows_read']} rows, {h['mit_drives']['unique_drives']} unique drives"),
        ("MIT internship sheet", "; ".join(f"{x['file']}: {x['rows']} rows, batch {x['batch']}" for x in h["mit_internship"])),
        ("Peer sheets", f"{len(h['peer_sheets'])} sheets, {sum(x['rows'] for x in h['peer_sheets'])} rows"),
        ("CRM export", f"{h['crm']['rows']} rows, {h['crm']['companies']} companies, {h['crm']['companies_with_repeat_rows']} with repeat rows"),
        ("Calling workbook", f"{h['outreach_db']['calls_with_outcome']} calls with an outcome; {h['outreach_db']['calls_matched_to_company']} matched, {h['outreach_db']['calls_unmatched']} unmatched, {h['outreach_db']['duplicate_call_events']} duplicate"),
        ("External facts", f"{h['external']['facts']} facts for {h['external']['companies_with_facts']} companies from {', '.join(h['external']['files'])}"),
        ("Records excluded as non-company", ", ".join(f"{k}: {v}" for k, v in h["excluded_rows"].items()) + " (listed in dq/exceptions.csv)"),
    ]))

    md.append("\n## Exceptions by source and severity\n\nEvery row is in `out/dq/exceptions.csv` with file, sheet, row and the action taken. Nothing listed here was deleted.\n\n")
    cnt = Counter((e["source"], e["severity"], e["issue"].split(" (")[0][:110]) for e in exc)
    md.append(table(["Source", "Severity", "Issue", "Rows"], [(s, sv, i, n) for (s, sv, i), n in sorted(cnt.items(), key=lambda kv: (-kv[1]))[:30]]))

    md.append("\n## Field coverage (share of companies with a real value)\n\n")
    md.append(table(["Field", "Coverage"], [(k, f"{v:.1%}") for k, v in h["field_coverage"].items()]))
    md.append("\n## Ranking component coverage\n\n")
    md.append(table(["Component", "Coverage"], [(k, f"{v:.1%}") for k, v in h["component_coverage"].items()]))

    md.append("\n## Peer-college coverage\n\n")
    md.append(table(["College", "Rows", "Companies", "Seasons", "Role %", "CTC %", "Offers %"],
                    [(p["college"], p["rows"], p["companies"], p["seasons"], p["role_pct"], p["ctc_pct"], p["offers_pct"]) for p in h["peer_coverage"]]))

    md.append("\n## Branch tokens not mapped to a family\n\nUnknown tokens are left unmapped rather than guessed; add them to `data/reference/branch_map.csv` once confirmed.\n\n")
    md.append(table(["Token", "Rows"], h["unmapped_branch_tokens"][:15]))

    md.append("\n## Validation checks\n\n")
    md.append(table(["Check", "Result", "Detail"], [(c["check"], c["result"], c["detail"][:120]) for c in checks]))
    if tests:
        md.append("\n## Dashboard browser tests\n\n")
        md.append(table(["Test", "Result", "Detail"], [(t["test"], t["result"], t["detail"].replace("\n", " ")[:100]) for t in tests]))

    with open(os.path.join(OUT, "dq_report.md"), "w", encoding="utf-8") as f:
        f.write("".join(md))
    print("wrote out/dq_report.md")


if __name__ == "__main__":
    main()
