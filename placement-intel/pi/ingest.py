"""Readers for every source. Each returns plain records with raw text kept
next to any parsed value, so nothing a source provides is thrown away."""
from __future__ import annotations

import glob
import re
from collections import Counter, defaultdict

import pandas as pd

from .parse import (branch_families, clean, parse_money, parse_offers, parse_season,
                    peer_offer_kinds, role_family, to_float)


def _files(pattern):
    return sorted(glob.glob(pattern))


def _iso(v):
    s = clean(v)
    if s is None:
        return None
    try:
        return pd.to_datetime(s).strftime("%Y-%m-%d")
    except Exception:
        return None


# ------------------------------------------------------------- MIT drives --
def _ctc_suspect(r):
    """CTC column is in rupees per year. Values between Rs 1,000 and Rs 3 lakh look like a
    monthly stipend typed into the CTC column: excluded from CTC (never moved), flagged."""
    v = to_float(r.get("CTC (LPA)"))
    if v and 1000 <= v < 300000:
        return f"CTC column holds {int(v):,} — looks like a monthly stipend; excluded from CTC"
    if v and v > 1e7:
        return f"CTC {v / 1e5:.0f} LPA — unusually high; kept, please verify"
    return None


def read_mit_drives(cfg, resolver, report):
    frames = []
    for f in _files(cfg["inputs"]["mit_drives"]):
        d = pd.read_csv(f, dtype=str, keep_default_na=False)
        d["_file"] = f.split("/")[-1]
        frames.append(d)
    if not frames:
        return []
    d = pd.concat(frames, ignore_index=True)
    before = len(d)
    d["_created"] = pd.to_datetime(d["Created At"].replace("", None), errors="coerce")
    d = d.sort_values("_created").drop_duplicates("Drive ID", keep="last")
    report["mit_drives"] = {"files": len(frames), "rows_read": before, "unique_drives": len(d)}
    codes = cfg.get("offer_codes", {})
    recs = []
    for _, r in d.iterrows():
        key = resolver.key(r["Company Name"])
        if key is None:
            continue
        fams, unmapped = branch_families(r.get("Eligible Branches"))
        code = clean(r.get("Offer Type"))
        code_norm = None
        if code:
            code_norm = next((k for k in codes if k.lower() == code.lower()), None)
        kinds = codes.get(code_norm, []) if code_norm else []
        batches = [int(b) for b in re.findall(r"20\d{2}", r.get("Eligible Batches", ""))] or [None]
        desc = clean(r.get("Description"))
        for b in batches:
            recs.append({
                "source": "mit_drive", "college": cfg["college"], "batch": b, "season": b,
                "company_raw": r["Company Name"], "key": key,
                "role": clean(r.get("Job Role")), "role_family": role_family(r.get("Job Role")),
                "ctc": None if (_ctc_suspect(r) or "").startswith("CTC column holds") else parse_money(to_float(r.get("CTC (LPA)")) or 0.0, "ctc"),
                "ctc_flag": _ctc_suspect(r),
                "stipend": parse_money(to_float(r.get("Stipend (Rs/month)")) or 0.0, "stipend"),
                "offer_code": code, "offer_kinds": kinds,
                "branches_raw": clean(r.get("Eligible Branches")), "branch_fams": fams, "branches_unmapped": unmapped,
                "min_cgpa": to_float(r.get("Min CGPA")) or None,
                "min_10": to_float(r.get("Min 10th %")) or None,
                "min_12": to_float(r.get("Min 12th %")) or None,
                "location": clean(r.get("Location")), "status": clean(r.get("Status")),
                "archived": str(r.get("Archived")).lower() == "true",
                "date": _iso(r.get("Deadline")) or _iso(r.get("Created At")),
                "ref": f"Drive {r['Drive ID']}",
                "description": desc if desc and len(desc) < 600 else (desc[:600] + "…" if desc else None),
                "logo": clean(r.get("Company Logo URL")),
            })
    return recs


# --------------------------------------------------- MIT internship sheet --
def read_mit_internship(cfg, resolver, report):
    recs = []
    for f in _files(cfg["inputs"]["mit_internship"]):
        label = re.sub(r"^[0-9a-f]{8}-", "", f.split("/")[-1]).rsplit(".", 1)[0]
        season = parse_season(label)
        d = pd.read_excel(f)
        d.columns = [str(c).strip() for c in d.columns]
        for i, r in d.iterrows():
            key = resolver.key(r.get("Company"))
            if key is None:
                continue
            dur = to_float(r.get("Duration"))
            kind = None
            if dur is not None:
                kind = "Summer intern" if dur <= 3 else ("Intern 6M" if dur <= 7 else "Intern ~1Y")
            fams, unm = branch_families(r.get("Branches"))
            recs.append({
                "source": "mit_internship", "college": cfg["college"], "batch": None, "season": season,
                "season_label": label, "company_raw": r.get("Company"), "key": key, "role": None, "role_family": None,
                "ctc": None, "stipend": parse_money(r.get("Stipend"), "stipend"),
                "offer_kinds": [kind] if kind else [], "duration_months": dur,
                "branches_raw": clean(r.get("Branches")), "branch_fams": fams, "branches_unmapped": unm,
                "min_cgpa": to_float(r.get("CGPA")) or None,
                "offers": parse_offers(r.get("Total Offers")), "ref": f"{label} row {i + 2}",
            })
        report.setdefault("mit_internship", []).append({"file": label, "rows": len(d)})
    return recs


# ----------------------------------------------------------- peer sheets --
_HEADER_MAP = {
    "college": "college", "year": "year", "company": "company", "role": "role", "branches": "branches",
    "ctc": "ctc", "stipend": "stipend", "internship/fte/ppo": "offer_type", "offers/hires": "offers",
    "job location": "location", "source": "source", "total compensation": "total_comp",
    "important links": "links",
}


def read_peers(cfg, resolver, report):
    recs, sheets = [], []
    skip = set(cfg.get("peer_sheets_skip", []))
    overrides = cfg.get("branch_overrides", {})
    for f in _files(cfg["inputs"]["peers"]):
        x = pd.ExcelFile(f)
        for sh in x.sheet_names:
            if sh in skip:
                sheets.append({"sheet": sh, "status": "skipped (summary sheet)"}); continue
            raw = pd.read_excel(f, sheet_name=sh, header=None, dtype=object)
            hdr_row = next((i for i in range(min(10, len(raw)))
                            if any(str(v).strip().lower() == "company" for v in raw.iloc[i].tolist())), None)
            if hdr_row is None:
                sheets.append({"sheet": sh, "status": "skipped (no Company column)"}); continue
            cols = {}
            for j, v in enumerate(raw.iloc[hdr_row].tolist()):
                h = str(v).strip().lower()
                if h in _HEADER_MAP and _HEADER_MAP[h] not in cols:
                    cols[_HEADER_MAP[h]] = j
            body = raw.iloc[hdr_row + 1:]
            colleges = Counter(clean(v) for v in body.iloc[:, cols["college"]] if clean(v)) if "college" in cols else Counter()
            college_default = colleges.most_common(1)[0][0] if colleges else sh
            n = 0
            for idx, row in body.iterrows():
                g = lambda k: row.iloc[cols[k]] if k in cols else None
                company = clean(g("company"))
                if company is None:
                    continue
                college = clean(g("college")) or college_default
                if len(college) > 60:  # a note row, not a college name
                    continue
                key = resolver.key(company)
                if key is None:
                    continue
                fams, unm = branch_families(g("branches"), college, overrides)
                kinds = peer_offer_kinds(g("offer_type"))
                if not kinds and "internship" in sh.lower():
                    kinds = ["Intern"]
                ctc = parse_money(g("ctc"), "ctc")
                recs.append({
                    "source": "peer", "college": college, "segment": sh, "batch": None,
                    "season": parse_season(g("year")), "season_raw": clean(g("year")),
                    "company_raw": company, "key": key,
                    "role": clean(g("role")), "role_family": role_family(g("role")),
                    "ctc": ctc, "ctc_raw": clean(g("ctc")) if ctc is None else None,
                    "total_comp": parse_money(g("total_comp"), "ctc"),
                    "stipend": parse_money(g("stipend"), "stipend"),
                    "stipend_raw": clean(g("stipend")),
                    "offer_kinds": kinds, "offer_type_raw": clean(g("offer_type")),
                    "branches_raw": clean(g("branches")), "branch_fams": fams, "branches_unmapped": unm,
                    "offers": parse_offers(g("offers")), "offers_raw": clean(g("offers")),
                    "location": clean(g("location")), "ref": f"{sh} row {idx + 1}",
                    "source_ref": clean(g("source")),
                })
                n += 1
            sheets.append({"sheet": sh, "college": college_default, "rows": n, "status": "ok",
                           "columns_found": sorted(cols)})
    report["peer_sheets"] = sheets
    return recs


# ------------------------------------------------------------------- CRM --
def read_crm(cfg, resolver, report):
    out = defaultdict(list)
    for f in _files(cfg["inputs"]["crm"]):
        d = pd.read_csv(f, dtype=str, keep_default_na=False)
        for _, r in d.iterrows():
            key = resolver.key(r.get("company_name"))
            if key is None:
                continue
            out[key].append({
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
        report["crm"] = {"rows": len(d), "companies": len(out)}
    return out


# ----------------------------------------------------- calling database ----
def _phone(v):
    s = re.sub(r"\D", "", str(v or ""))
    return s[-10:] if len(s) >= 10 else None


def read_outreach_db(cfg, resolver, report):
    """Aggregate the calling workbook per company."""
    files = _files(cfg["inputs"]["outreach_db"])
    out = defaultdict(lambda: {"contacts": 0, "alumni_contacts": 0, "calls": [], "followups": [], "converted_dates": []})
    if not files:
        return out
    f = files[-1]
    x = pd.ExcelFile(f)

    def sheet(name):
        if name not in x.sheet_names:
            return None
        d = pd.read_excel(f, sheet_name=name, dtype=object)
        d.columns = [str(c).strip() for c in d.columns]
        return d

    book_phone, book_id = {}, {}
    seen_contact = set()
    for name, alum_col in (("RAW_NUMBERS", "If Alumni"), ("Copy of RAW_NUMBERS", "Alum ?"), ("COMPANY_TRACKER", None)):
        d = sheet(name)
        if d is None:
            continue
        ccol = "Company" if "Company" in d.columns else "Company Name"
        for _, r in d.iterrows():
            key = resolver.key(r.get(ccol))
            if key is None:
                continue
            p = _phone(r.get("Phone"))
            if p and p not in book_phone:
                book_phone[p] = key
            cid = clean(r.get("Contact ID"))
            nm = (clean(r.get("Name")) or "").lower()[:5]
            if cid:
                book_id.setdefault(cid, (key, nm))
            ident = p or (cid, nm)
            if ident in seen_contact:
                continue
            seen_contact.add(ident)
            out[key]["contacts"] += 1
            if alum_col and str(r.get(alum_col, "")).strip().lower() == "yes":
                out[key]["alumni_contacts"] += 1

    def company_for(r):
        p = _phone(r.get("Phone"))
        if p and p in book_phone:
            return book_phone[p]
        cid = clean(r.get("Contact ID"))
        if cid in book_id:
            key, nm = book_id[cid]
            if nm and nm == (clean(r.get("Name")) or "").lower()[:5]:
                return key
        return None

    log = sheet("CALL_LOG")
    matched = unmatched = 0
    if log is not None:
        for _, r in log.iterrows():
            outcome = clean(r.get("Call outcome"))
            if outcome is None or len(outcome) < 3:
                continue
            key = company_for(r)
            if key is None:
                unmatched += 1; continue
            matched += 1
            out[key]["calls"].append({
                "date": _iso(r.get("Date called")), "outcome": outcome, "remark": clean(r.get("Remarks")),
                "next": clean(r.get("Next action")), "by": clean(r.get("Called by")),
                "referred": bool(clean(r.get("Referred person"))),
            })
    fu = sheet("FOLLOW_UP_INTERESTED")
    if fu is not None:
        fu.columns = ["Contact ID"] + list(fu.columns[1:])
        for _, r in fu.iterrows():
            key = company_for(r)
            if key is None:
                continue
            out[key]["followups"].append({
                "mail_sent": _iso(r.get("Mail sent date")), "last_contacted": _iso(r.get("Last contacted date")),
                "next_follow_up": _iso(r.get("Next follow up date")), "stage": clean(r.get("Follow up stage")),
                "count": to_float(r.get("Follow up count")), "status": clean(r.get("Status")),
            })
    conv = sheet("CONVERTED")
    if conv is not None:
        for _, r in conv.iterrows():
            key = company_for(r)
            if key:
                out[key]["converted_dates"].append(_iso(r.get("Date Converted")))
    report["outreach_db"] = {"file": f.split("/")[-1], "calls_matched_to_company": matched,
                             "calls_unmatched": unmatched, "companies": len(out)}
    return out


# ------------------------------------------------- optional MIT results ----
def read_mit_results(cfg, resolver, report):
    """Optional CSV: company,batch,hires,rejected,converted,waitlisted,notes"""
    out = defaultdict(list)
    for f in _files(cfg["inputs"].get("mit_results", "")):
        d = pd.read_csv(f, dtype=str, keep_default_na=False)
        for _, r in d.iterrows():
            key = resolver.key(r.get("company"))
            if key is None:
                continue
            row = {k: to_float(r.get(k)) for k in ("hires", "rejected", "converted", "waitlisted")}
            if all(v is None for v in row.values()) and not clean(r.get("notes")):
                continue
            row["batch"] = int(r["batch"]) if str(r.get("batch", "")).isdigit() else None
            row["notes"] = clean(r.get("notes"))
            out[key].append(row)
    report["mit_results"] = {"companies": len(out)}
    return out
