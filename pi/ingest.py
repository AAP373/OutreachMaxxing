"""Readers for every source.

Rules every reader follows
  * raw text is kept next to every parsed value, with file / sheet / row provenance
  * nothing is dropped silently: rows that are not company evidence (summary rows, "Off Campus",
    unreadable names) are kept in the record list with `exclude_reason` and reported
  * anything doubtful is written to the exception list (DQ report) instead of being "fixed"
"""
from __future__ import annotations

import csv
import glob
import os
import re
from collections import Counter, defaultdict

import pandas as pd

from .domains import DomainEvidence, from_email, from_logo_url, from_website
from .parse import (branch_families, clean, parse_comp, parse_offers, parse_season, peer_offer_kinds,
                    role_family, to_float)

STATUS_WORDS = re.compile(r"process|pending|cancel|removed|hold|not conducted|walk in|centrali[sz]ed|no applicant|"
                          r"special recruitment|domicile|awaited|revoked", re.I)
COMPETITION = re.compile(r"\b(season \d+|quest|hackathon|case challenge|innovation challenge|challenge)\b", re.I)


def _files(pattern):
    """A glob, or a list of globs (e.g. original exports + derived sheets)."""
    pats = pattern if isinstance(pattern, (list, tuple)) else [pattern]
    return sorted({f for p in pats if p for f in glob.glob(p) if not os.path.basename(f).startswith((".", "~$"))})


def _iso(v):
    s = clean(v)
    if s is None:
        return None
    try:
        return pd.to_datetime(s).strftime("%Y-%m-%d")
    except Exception:
        return None


def _ref(cfg, name):
    path = os.path.join(cfg["_root"], cfg.get("reference_dir", "data/reference"), name)
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Exceptions:
    """Data-quality exception log (becomes out/dq/exceptions.csv)."""

    def __init__(self):
        self.rows = []

    def add(self, source, issue, severity="medium", file=None, sheet=None, row=None, company=None, field=None,
            raw=None, action="flagged; no change", rid=None):
        self.rows.append({"source": source, "file": file, "sheet": sheet, "row": row, "record": rid,
                          "company": company, "field": field, "raw": None if raw is None else str(raw)[:200],
                          "issue": issue, "severity": severity, "action": action})


def non_company_rules(cfg):
    out = []
    for r in _ref(cfg, "non_company_names.csv"):
        out.append((re.compile(r["pattern"], re.I), r["applies_to"], r["reason"]))
    return out


def _non_company(name, scope, rules):
    n = (clean(name) or "").strip().lower()
    for rx, applies, reason in rules:
        if applies in (scope, "any") and rx.search(n):
            return reason
    return None


# ------------------------------------------------------------- MIT drives --
def read_mit_drives(cfg, resolver, report, exc: Exceptions, dom: DomainEvidence):
    frames = []
    for f in _files(cfg["inputs"]["mit_drives"]):
        d = pd.read_csv(f, dtype=str, keep_default_na=False)
        d["_file"] = os.path.basename(f)
        d["_row"] = range(2, len(d) + 2)
        m = re.search(r"batch_(\d{4})", f)
        d["_file_batch"] = m.group(1) if m else ""
        frames.append(d)
    if not frames:
        return []
    d = pd.concat(frames, ignore_index=True)
    before = len(d)
    # identical Drive ID in two exports: keep the newest, report if content differs
    d["_created"] = pd.to_datetime(d["Created At"].replace("", None), errors="coerce")
    content_cols = [c for c in d.columns if not c.startswith("_")]
    for did, g in d[d.duplicated("Drive ID", keep=False)].groupby("Drive ID"):
        if len(g[content_cols].drop_duplicates()) > 1:
            exc.add("mit_drive", "same Drive ID with different content in two exports; newest kept", "high",
                    rid=did, action="newest export used")
    d = d.sort_values("_created").drop_duplicates("Drive ID", keep="last")
    codes = {r["code"].lower(): r for r in _ref(cfg, "offer_codes.csv")}
    rules = non_company_rules(cfg)
    pol = cfg.get("policy", {})
    zero_undisc = pol.get("mit_ctc_zero_means_undisclosed", True)
    deadline_counts = Counter(d["Deadline"])
    placeholder_deadlines = {k for k, v in deadline_counts.items() if k and v >= 0.2 * len(d)}
    report["mit_drives"] = {"files": len(frames), "rows_read": before, "unique_drives": len(d),
                            "placeholder_deadlines": sorted(placeholder_deadlines)}
    recs = []
    for _, r in d.iterrows():
        prov = {"file": r["_file"], "row": int(r["_row"]), "rid": f"Drive {r['Drive ID']}"}
        name = clean(r["Company Name"])
        nc = _non_company(name, "mit_drive", rules)
        key = None if nc else resolver.key(name)
        if key:
            dom.add(key, from_logo_url(r.get("Company Logo URL")), "logo_domain")
        fams, unmapped = branch_families(r.get("Eligible Branches"), cfg["college"])
        code_raw = clean(r.get("Offer Type"))
        code = codes.get((code_raw or "").lower())
        if code_raw and not code:
            exc.add("mit_drive", "offer code not in reference table", "medium", company=name, field="Offer Type",
                    raw=code_raw, **_p(prov))
        kinds = [k for k in (code["labels"].split("|") if code and code["labels"] else []) if k]
        ctc_v = to_float(r.get("CTC (LPA)"))
        st_v = to_float(r.get("Stipend (Rs/month)"))
        flags = []
        ctc = parse_comp(ctc_v if ctc_v is not None else r.get("CTC (LPA)"), "ctc", zero_means_undisclosed=zero_undisc)
        stipend = parse_comp(st_v if st_v is not None else r.get("Stipend (Rs/month)"), "stipend",
                             zero_means_undisclosed=True)
        if ctc_v and 1000 <= ctc_v < 300000:
            flags.append("ctc_looks_like_monthly_stipend")
            exc.add("mit_drive", "CTC column holds a stipend-sized value (Rs 1,000–3,00,000); excluded from CTC, "
                    "not moved to stipend — confirm with export owner", "high", company=name, field="CTC (LPA)",
                    raw=ctc_v, action="excluded from CTC", **_p(prov))
            ctc = {**ctc, "point": None, "low": None, "high": None, "status": "excluded_suspect"}
        if ctc_v and ctc_v > 1e7:
            flags.append("ctc_above_1cr_verify")
            exc.add("mit_drive", f"CTC above 1 Cr ({ctc_v / 1e5:.0f} LPA) — verify against original offer", "high",
                    company=name, field="CTC (LPA)", raw=ctc_v, action="kept, flagged", **_p(prov))
        if st_v and st_v > 300000:
            flags.append("stipend_above_3l_month_verify")
            exc.add("mit_drive", f"stipend Rs {st_v:,.0f}/month is implausibly high — possible annual figure or "
                    "currency issue", "high", company=name, field="Stipend (Rs/month)", raw=st_v,
                    action="excluded from stipend", **_p(prov))
            stipend = {**stipend, "point": None, "low": None, "high": None, "status": "excluded_suspect"}
        archived = str(r.get("Archived")).lower() == "true"
        status = clean(r.get("Status"))
        if archived and status != "Archived":
            flags.append("archived_flag_with_status_" + (status or "blank").lower())
        desc = clean(r.get("Description"))
        if COMPETITION.search(clean(r.get("Job Role")) or "") or COMPETITION.search((desc or "")[:300]):
            flags.append("possible_competition")
        deadline = clean(r.get("Deadline"))
        date = _iso(deadline) if deadline and r.get("Deadline") not in placeholder_deadlines else None
        if r.get("Deadline") in placeholder_deadlines:
            flags.append("deadline_placeholder")
        batches = [int(b) for b in re.findall(r"20\d{2}", r.get("Eligible Batches", ""))]
        if not batches:
            exc.add("mit_drive", "no eligible batch", "high", company=name, **_p(prov))
            batches = [None]
        if r["_file_batch"] and int(r["_file_batch"]) not in batches:
            exc.add("mit_drive", f"file is for batch {r['_file_batch']} but Eligible Batches = {r['Eligible Batches']}",
                    "high", company=name, **_p(prov))
        if nc:
            exc.add("mit_drive", f"not a company: {nc}", "low", company=name, action="kept as drive, excluded from companies",
                    **_p(prov))
        for b in batches:
            recs.append({
                "source": "mit_drive", "college": cfg["college"], "batch": b, "season": b,
                "batches_all": batches, "company_raw": name, "key": key, "exclude_reason": nc,
                "drive_id": r["Drive ID"], "role": clean(r.get("Job Role")), "role_family": role_family(r.get("Job Role")),
                "ctc": ctc if ctc.get("point") is not None else None, "ctc_detail": ctc,
                "stipend": stipend if stipend.get("point") is not None else None, "stipend_detail": stipend,
                "offer_code": code_raw, "offer_code_status": code["status"] if code else "NOT_IN_TABLE",
                "offer_kinds": kinds, "drive_type": code["drive_type"] if code else "unknown",
                "branches_raw": clean(r.get("Eligible Branches")), "branch_fams": fams, "branches_unmapped": unmapped,
                "min_cgpa": to_float(r.get("Min CGPA")) or None,
                "min_10": to_float(r.get("Min 10th %")) or None, "min_12": to_float(r.get("Min 12th %")) or None,
                "location": clean(r.get("Location")), "status": status, "archived": archived,
                "date": date, "created": _iso(r.get("Created At")), "flags": flags,
                "ref": prov["rid"], "file": prov["file"], "row": prov["row"],
                "description": desc if not desc or len(desc) < 600 else desc[:600] + "…",
                "logo": clean(r.get("Company Logo URL")),
            })
    return recs


def _p(prov):
    return {"file": prov.get("file"), "row": prov.get("row"), "rid": prov.get("rid")}


# --------------------------------------------------- MIT internship sheet --
def read_mit_internship(cfg, resolver, report, exc: Exceptions):
    recs = []
    for f in _files(cfg["inputs"]["mit_internship"]):
        label = re.sub(r"^[0-9a-f]{8}-", "", os.path.basename(f)).rsplit(".", 1)[0]
        ib = (cfg.get("mit_internship_batches") or {}).get(label)  # graduating-year batch, as everywhere else
        d = pd.read_excel(f)
        d.columns = [str(c).strip() for c in d.columns]
        for i, r in d.iterrows():
            name = clean(r.get("Company"))
            key = resolver.key(name)
            if key is None:
                exc.add("mit_internship", "row without company name", "low", file=os.path.basename(f), row=i + 2)
                continue
            dur = to_float(r.get("Duration"))
            kind = None
            if dur is not None:
                kind = "Summer intern (<=3 months)" if dur <= 3 else ("Intern ~6 months" if dur <= 7 else "Intern ~1 year")
            fams, unm = branch_families(r.get("Branches"), cfg["college"])
            stip = parse_comp(r.get("Stipend"), "stipend", zero_means_undisclosed=False)
            recs.append({
                "source": "mit_internship", "college": cfg["college"], "batch": ib,
                "batch_status": f"{ib} (placement cell: {label} is the {ib - 1}-{str(ib)[2:]} batch)" if ib else
                                "UNKNOWN — not stated in source; ask placement office",
                "season": None, "season_label": label, "company_raw": name, "key": key,
                "role": None, "role_family": None, "ctc": None,
                "stipend": stip if stip.get("point") is not None else None, "stipend_detail": stip,
                "offer_kinds": [kind] if kind else [], "duration_months": dur,
                "branches_raw": clean(r.get("Branches")), "branch_fams": fams, "branches_unmapped": unm,
                "min_cgpa": to_float(r.get("CGPA")) or None,
                "offers": parse_offers(r.get("Total Offers")), "ref": f"{label} row {i + 2}",
                "file": os.path.basename(f), "row": i + 2, "flags": [],
            })
            if stip["status"] == "unparsed" and stip["raw"]:
                exc.add("mit_internship", "stipend not readable", "low", file=os.path.basename(f), row=i + 2,
                        company=name, field="Stipend", raw=stip["raw"])
        report.setdefault("mit_internship", []).append({"file": label, "rows": len(d), "batch": "unknown"})
    return recs


# ----------------------------------------------------------- peer sheets --
_HEADER_MAP = {
    "college": "college", "year": "year", "company": "company", "role": "role", "branches": "branches",
    "ctc": "ctc", "stipend": "stipend", "internship/fte/ppo": "offer_type", "offers/hires": "offers",
    "job location": "location", "source": "source", "total compensation": "total_comp",
    "important links": "links",
}


def read_peers(cfg, resolver, report, exc: Exceptions):
    recs, sheets = [], []
    skip = set(cfg.get("peer_sheets_skip", []))
    colmap = {r["source_label"].strip().lower(): r["canonical"] for r in _ref(cfg, "colleges.csv")}
    rules = non_company_rules(cfg)
    current = set(cfg.get("policy", {}).get("peer_current_seasons", []))
    superseded = [r for r in _ref(cfg, "peer_sheets.csv") if r.get("status", "").upper() == "SUPERSEDED"]
    for f in _files(cfg["inputs"]["peers"]):
        x = pd.ExcelFile(f)
        for sh in x.sheet_names:
            raw = pd.read_excel(f, sheet_name=sh, header=None, dtype=object)
            sup = next((r for r in superseded if r["file_contains"] in os.path.basename(f) and r["sheet"] == sh), None)
            if sup:
                sheets.append({"sheet": sh, "status": f"superseded by {sup['superseded_by']} — read, not counted", "rows": len(raw)})
                exc.add("peer", f"sheet superseded by {sup['superseded_by']}: {sup['note']}", "low",
                        file=os.path.basename(f), sheet=sh, action="not counted (newer, fuller source for the same season)")
                continue
            if sh in skip:
                sheets.append({"sheet": sh, "status": "summary sheet — read, not used as company rows", "rows": len(raw)})
                continue
            hdr_row = next((i for i in range(min(10, len(raw)))
                            if any(str(v).strip().lower() == "company" for v in raw.iloc[i].tolist())), None)
            if hdr_row is None:
                sheets.append({"sheet": sh, "status": "skipped (no Company column)", "rows": len(raw)})
                exc.add("peer", "sheet has no Company header; not read", "high", file=os.path.basename(f), sheet=sh)
                continue
            cols = {}
            for j, v in enumerate(raw.iloc[hdr_row].tolist()):
                h = str(v).strip().lower()
                if h in _HEADER_MAP and _HEADER_MAP[h] not in cols:
                    cols[_HEADER_MAP[h]] = j
            body = raw.iloc[hdr_row + 1:]
            colleges = Counter(clean(v) for v in body.iloc[:, cols["college"]] if clean(v)) if "college" in cols else Counter()
            college_default = colleges.most_common(1)[0][0] if colleges else sh
            n = skipped = 0
            seen_rows = set()
            for idx, row in body.iterrows():
                g = lambda k: row.iloc[cols[k]] if k in cols else None
                company = clean(g("company"))
                xl_row = int(idx) + 1
                if company is None:
                    if any(clean(v) for v in row.tolist()):
                        skipped += 1
                    continue
                college_raw = clean(g("college")) or college_default
                if len(college_raw) > 60:
                    exc.add("peer", "note row (long text in College column) — not a company row", "low",
                            file=os.path.basename(f), sheet=sh, row=xl_row, raw=college_raw)
                    continue
                college = colmap.get(college_raw.strip().lower(), college_raw)
                if college_raw.strip().lower() not in colmap:
                    exc.add("peer", f"college label '{college_raw}' not in colleges.csv", "medium",
                            file=os.path.basename(f), sheet=sh, row=xl_row)
                nc = _non_company(company, "peer", rules)
                key = None if nc else resolver.key(company)
                fams, unm = branch_families(g("branches"), college)
                kinds = peer_offer_kinds(g("offer_type"))
                if not kinds and "internship" in sh.lower():
                    kinds = ["Intern"]
                ctc = parse_comp(g("ctc"), "ctc")
                stip = parse_comp(g("stipend"), "stipend")
                offers_raw = clean(g("offers"))
                offers = parse_offers(g("offers"))
                drive_status = offers_raw if (offers is None and offers_raw and STATUS_WORDS.search(offers_raw)) else None
                season = parse_season(g("year"))
                sig = (college, (company or "").lower(), clean(g("role")), str(g("ctc")), str(g("year")), str(g("offers")))
                dup = sig in seen_rows
                seen_rows.add(sig)
                flags = []
                if dup:
                    flags.append("exact_duplicate_row")
                    exc.add("peer", "exact duplicate of an earlier row (same college, company, role, CTC, year, offers)",
                            "low", file=os.path.basename(f), sheet=sh, row=xl_row, company=company,
                            action="kept; counted once for offers")
                if season is None:
                    flags.append("season_unknown")
                elif current and season not in current:
                    flags.append("historical_season")
                if ctc["status"] in ("unparsed", "foreign_currency", "prior_year_only") and ctc["raw"]:
                    exc.add("peer", f"CTC {ctc['status'].replace('_', ' ')}", "low", file=os.path.basename(f), sheet=sh,
                            row=xl_row, company=company, field="CTC", raw=ctc["raw"])
                if nc:
                    exc.add("peer", f"not a company: {nc}", "low", file=os.path.basename(f), sheet=sh, row=xl_row,
                            company=company, action="kept as row, excluded from companies")
                recs.append({
                    "source": "peer", "college": college, "college_raw": college_raw, "segment": sh, "batch": None,
                    "season": season, "season_raw": clean(g("year")), "company_raw": company, "key": key,
                    "exclude_reason": nc,
                    "role": clean(g("role")), "role_family": role_family(g("role")),
                    "ctc": ctc if ctc.get("point") is not None else None, "ctc_detail": ctc,
                    "ctc_raw": ctc["raw"] if ctc.get("point") is None else None,
                    "total_comp": parse_comp(g("total_comp"), "ctc") if "total_comp" in cols else None,
                    "stipend": stip if stip.get("point") is not None else None, "stipend_detail": stip,
                    "stipend_raw": stip["raw"],
                    "offer_kinds": kinds, "offer_type_raw": clean(g("offer_type")),
                    "branches_raw": clean(g("branches")), "branch_fams": fams, "branches_unmapped": unm,
                    "offers": None if dup else offers, "offers_raw": offers_raw, "drive_status": drive_status,
                    "location": clean(g("location")), "ref": f"{sh} row {xl_row}", "file": os.path.basename(f),
                    "sheet": sh, "row": xl_row, "source_ref": clean(g("source")), "flags": flags,
                })
                n += 1
            sheets.append({"sheet": sh, "college": colmap.get(college_default.strip().lower(), college_default),
                           "rows": n, "rows_without_company": skipped, "status": "ok", "columns_found": sorted(cols)})
    report["peer_sheets"] = sheets
    return recs


# ------------------------------------------------------------------- CRM --
CRM_RANK = ["confirmed", "jaf sent", "follow up (call/mail)", "contacted (via phone)", "mail sent", "prospective",
            "on hold", "declined"]


def read_crm(cfg, resolver, report, exc: Exceptions, dom: DomainEvidence):
    out = defaultdict(list)
    for f in _files(cfg["inputs"]["crm"]):
        d = pd.read_csv(f, dtype=str, keep_default_na=False)
        for i, r in d.iterrows():
            key = resolver.key(r.get("company_name"))
            if key is None:
                exc.add("crm", "row without company name", "medium", file=os.path.basename(f), row=i + 2)
                continue
            dom.add(key, from_website(r.get("website")), "crm_website")
            dom.add(key, from_logo_url(r.get("logo_url")), "logo_domain")
            dom.add_email(key, r.get("hr_email"), r.get("hr_name"))
            for c in str(r.get("additional_contacts", "")).split(";"):
                m = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", c)
                if m:
                    dom.add_email(key, m.group(0), c.split("<")[0])
            out[key].append({
                "row": i + 2, "file": os.path.basename(f), "company_raw": clean(r.get("company_name")),
                "batch": int(r["batch"]) if str(r.get("batch", "")).isdigit() else None,
                "status": clean(r.get("status")), "tier": clean(r.get("tier")),
                "sector": clean(r.get("domain_sector")), "owner": clean(r.get("assigned_to_name")),
                "hr_name": clean(r.get("hr_name")), "hr_designation": clean(r.get("hr_designation")),
                "hr_has_email": bool(clean(r.get("hr_email"))), "hr_has_phone": bool(clean(r.get("hr_phone"))),
                "extra_contacts": len([c for c in str(r.get("additional_contacts", "")).split(";") if clean(c)]),
                "notes": clean(r.get("notes")), "hires": to_float(r.get("hires")),
                "typical_ctc_lpa": to_float(r.get("typical_ctc_lpa")),
                "crm_score": to_float(r.get("ranking_score")), "website": clean(r.get("website")),
                "logo": clean(r.get("logo_url")),
            })
        # same company + batch on several rows
        for key, rows in out.items():
            byb = defaultdict(list)
            for x in rows:
                byb[x["batch"]].append(x)
            for b, xs in byb.items():
                if len(xs) > 1:
                    sts = sorted({x["status"] for x in xs})
                    exc.add("crm", f"{len(xs)} rows for the same company and batch {b} (statuses: {', '.join(sts)}); "
                            "most advanced status used", "medium", file=os.path.basename(f), company=xs[0]["company_raw"],
                            row=",".join(str(x["row"]) for x in xs), action="kept all rows")
        report["crm"] = {"rows": len(d), "companies": len(out),
                         "companies_with_repeat_rows": sum(1 for v in out.values() if len(v) > 1)}
    return out


def crm_status_for(rows, batch):
    """Most advanced status among the company's rows for that batch."""
    sts = [x["status"] for x in rows if x["batch"] == batch and x.get("status")]
    if not sts:
        return None
    return min(sts, key=lambda s: CRM_RANK.index(s.lower()) if s.lower() in CRM_RANK else 99)


# ----------------------------------------------------- calling database ----
def phones(v):
    """All 10-digit numbers in a cell ('98765 43210 / 91234 56789' -> two numbers)."""
    out = []
    for part in re.split(r"[/,;]|\bor\b|\n", str(v or "")):
        s = re.sub(r"\D", "", part)
        if len(s) >= 10:
            out.append(s[-10:])
    return out


def _mask(p):
    return ("…" + p[-4:]) if p else None


def read_outreach_db(cfg, resolver, report, exc: Exceptions, dom: DomainEvidence):
    files = _files(cfg["inputs"]["outreach_db"])
    out = defaultdict(lambda: {"contacts": 0, "alumni_contacts": 0, "calls": [], "followups": [], "converted_dates": [],
                               "rejections": []})
    if not files:
        return out
    f = files[-1]
    fn = os.path.basename(f)
    x = pd.ExcelFile(f)

    def sheet(name):
        if name not in x.sheet_names:
            return None
        d = pd.read_excel(f, sheet_name=name, dtype=object)
        d.columns = [str(c).strip() for c in d.columns]
        d["_row"] = range(2, len(d) + 2)
        return d

    book_phone, book_id, book_src = {}, {}, {}
    seen_contact = set()
    filled = conflicts = 0
    phone_conflicts = 0
    for name, alum_col in (("RAW_NUMBERS", "If Alumni"), ("Copy of RAW_NUMBERS", "Alum ?"), ("COMPANY_TRACKER", None)):
        d = sheet(name)
        if d is None:
            continue
        ccol = "Company" if "Company" in d.columns else "Company Name"
        pcol = next(c for c in d.columns if c.startswith("Phone"))
        block_company, block_domains = None, set()
        prev_was_contact = False
        for _, r in d.iterrows():
            comp = clean(r.get(ccol))
            has_contact = bool(clean(r.get("Contact ID")) or clean(r.get("Name")))
            email_dom = from_email(r.get("Email"))
            src_company = comp
            if comp:
                block_company, block_domains = comp, ({email_dom} if email_dom else set())
            elif has_contact and prev_was_contact and block_company and name != "COMPANY_TRACKER":
                # sheet lists the company once per block of contacts (merged-cell style)
                from .domains import label_related
                if email_dom and ((block_domains and email_dom not in block_domains) or
                                  (not block_domains and not label_related(email_dom, resolver.key(block_company) or ""))):
                    conflicts += 1
                    exc.add("calling_db", "contact below a company block has an e-mail domain that does not match that company; company left blank",
                            "low", file=fn, sheet=name, row=r["_row"], company=block_company, field="Company",
                            raw=email_dom, action="not filled")
                    src_company = None
                else:
                    src_company = block_company
                    filled += 1
            if comp is None and not has_contact:
                block_company, block_domains = None, set()
            if email_dom and src_company:
                block_domains.add(email_dom)
            prev_was_contact = has_contact or bool(comp)
            key = resolver.key(src_company)
            if key is None:
                if has_contact:
                    exc.add("calling_db", "contact with no company (not even in its block)", "low", file=fn, sheet=name,
                            row=r["_row"])
                continue
            dom.add_email(key, r.get("Email"), r.get("Name"))
            explicit = comp is not None
            for p in phones(r.get(pcol)):
                if p in book_phone and book_phone[p] != key:
                    phone_conflicts += 1
                    keep_new = explicit and not book_src.get(p, True)
                    exc.add("calling_db", f"same phone listed under two companies ({book_phone[p]} / {key}); "
                            + ("explicitly named company kept" if keep_new else "first kept"),
                            "medium", file=fn, sheet=name, row=r["_row"], raw=_mask(p))
                    if keep_new:
                        book_phone[p] = key; book_src[p] = True
                    continue
                if p not in book_phone:
                    book_phone[p] = key; book_src[p] = explicit
            cid = clean(r.get("Contact ID"))
            nm = (clean(r.get("Name")) or "").lower()[:5]
            if cid:
                book_id.setdefault((name, cid), (key, nm))
                book_id.setdefault(cid, (key, nm))
            ident = tuple(phones(r.get(pcol))) or (cid, nm)
            if not has_contact or ident in seen_contact:
                continue
            seen_contact.add(ident)
            out[key]["contacts"] += 1
            if alum_col and str(r.get(alum_col, "")).strip().lower() == "yes":
                out[key]["alumni_contacts"] += 1

    def company_for(r):
        for p in phones(r.get("Phone")):
            if p in book_phone:
                return book_phone[p], "phone"
        cid = clean(r.get("Contact ID"))
        if cid in book_id:
            key, nm = book_id[cid]
            if nm and nm == (clean(r.get("Name")) or "").lower()[:5]:
                return key, "contact id + name"
        return None, None

    log = sheet("CALL_LOG")
    matched = unmatched = dupes = 0
    unmatched_rows = []
    labels = {o.lower() for o in ("Interested", "Not interested", "Retry", "Invalid number", "Referred to another person",
                                  "Call later long")}
    seen_events = set()
    if log is not None:
        for _, r in log.iterrows():
            outcome = clean(r.get("Call outcome"))
            if outcome is None:
                continue
            ev = (clean(r.get("Contact ID")), str(r.get("Phone")), str(r.get("Date called")), outcome, clean(r.get("Remarks")))
            if ev in seen_events:
                dupes += 1
                exc.add("calling_db", "exact duplicate call event", "low", file=fn, sheet="CALL_LOG", row=r["_row"],
                        action="counted once")
                continue
            seen_events.add(ev)
            if outcome.lower() not in labels:
                exc.add("calling_db", "call outcome not in the sheet's option list", "medium", file=fn, sheet="CALL_LOG",
                        row=r["_row"], raw=outcome, action="kept; ignored for warmth")
            date = _iso(r.get("Date called"))
            if date is None and clean(r.get("Date called")):
                exc.add("calling_db", "call date not readable", "low", file=fn, sheet="CALL_LOG", row=r["_row"],
                        raw=r.get("Date called"))
            key, how = company_for(r)
            if key is None:
                unmatched += 1
                reason = "no usable phone number" if not phones(r.get("Phone")) else "phone not found in any contact sheet"
                unmatched_rows.append({"row": r["_row"], "contact_id": clean(r.get("Contact ID")),
                                       "phone_last4": _mask((phones(r.get("Phone")) or [None])[0]),
                                       "date": date, "outcome": outcome, "reason": reason})
                continue
            matched += 1
            out[key]["calls"].append({
                "date": date, "outcome": outcome, "remark": clean(r.get("Remarks")), "next": clean(r.get("Next action")),
                "by": clean(r.get("Called by")), "referred": bool(clean(r.get("Referred person"))), "matched_by": how,
            })
    # follow-up sheets: first column header is a contact ID (header cell overwritten in the source)
    for sname in ("FOLLOW_UP_INTERESTED", "FOLLOW_UP_TRY"):
        fu = sheet(sname)
        if fu is None:
            continue
        first = fu.columns[0]
        if re.fullmatch(r"C\d{5}", first):
            exc.add("calling_db", f"header cell A1 holds contact ID {first} instead of 'Contact ID'; that contact's "
                    "follow-up row is lost in the source", "medium", file=fn, sheet=sname, row=1,
                    action="column treated as Contact ID")
        fu = fu.rename(columns={first: "Contact ID"})
        for _, r in fu.iterrows():
            key, _ = company_for(r)
            if key is None:
                continue
            out[key]["followups"].append({
                "sheet": sname, "mail_sent": _iso(r.get("Mail sent date")), "last_contacted": _iso(r.get("Last contacted date") or r.get("Last attempt")),
                "next_follow_up": _iso(r.get("Next follow up date")), "stage": clean(r.get("Follow up stage")),
                "count": to_float(r.get("Follow up count") or r.get("Attempt count")), "status": clean(r.get("Status")),
            })
    rej = sheet("REJECTED")
    if rej is not None:
        for _, r in rej.iterrows():
            key, _ = company_for(r)
            if key:
                out[key]["rejections"].append({"reason": clean(r.get("Remarks")), "by": clean(r.get("Called By"))})
    conv = sheet("CONVERTED")
    if conv is not None:
        for _, r in conv.iterrows():
            key, _ = company_for(r)
            if key:
                out[key]["converted_dates"].append(_iso(r.get("Date Converted")))
    report["outreach_db"] = {"file": fn, "calls_with_outcome": matched + unmatched + dupes,
                             "calls_matched_to_company": matched, "calls_unmatched": unmatched,
                             "duplicate_call_events": dupes, "contacts_company_filled_from_block": filled,
                             "block_fill_domain_conflicts": conflicts, "phone_shared_across_companies": phone_conflicts,
                             "companies": len(out)}
    report["_calls_unmatched_rows"] = unmatched_rows
    return out


# ------------------------------------------------- optional MIT results ----
def read_mit_results(cfg, resolver, report, exc: Exceptions):
    """Optional CSV: company,batch,hires,rejected,converted,waitlisted,notes"""
    out = defaultdict(list)
    for f in _files(cfg["inputs"].get("mit_results", "")):
        d = pd.read_csv(f, dtype=str, keep_default_na=False)
        for _, r in d.iterrows():
            key = resolver.key(r.get("company"))
            if key is None:
                continue
            row = {k: to_float(r.get(k)) for k in ("applied", "shortlisted", "offers", "hires", "rejected", "converted_ppo",
                                                   "waitlisted", "offers_declined")}
            row["converted"] = row.pop("converted_ppo")
            if all(v is None for v in row.values()) and not clean(r.get("notes")):
                continue
            row["batch"] = int(r["batch"]) if str(r.get("batch", "")).isdigit() else None
            row["notes"] = clean(r.get("notes"))
            out[key].append(row)
    report["mit_results"] = {"companies": len(out)}
    return out
