"""Write out/dashboard.html: one self-contained file, data embedded as JSON."""
from __future__ import annotations

import json
import os

from .external import KNOWN_FIELDS
from .model import ALL_FAMS, CALL_SIGNAL, COMPONENTS, CRM_SIGNAL


def _r(x, n=2):
    return None if x is None else round(x, n)


def _money(m):
    return None if not m else _r(m["point"], 2)


def _company_payload(c):
    g = c["_g"]
    ev_mit = [{"b": r["batch"], "role": r.get("role"), "ctc": _money(r.get("ctc")), "st": _money(r.get("stipend")),
               "code": r.get("offer_code"), "status": r.get("status"), "date": r.get("date"), "ref": r.get("ref"),
               "br": r.get("branches_raw")[:160] if r.get("branches_raw") else None, "cg": r.get("min_cgpa"),
               "loc": r.get("location"), "flags": r.get("flags", []), "ctc_raw": (r.get("ctc_detail") or {}).get("raw"),
               "ctc_status": (r.get("ctc_detail") or {}).get("status"), "codes": r.get("offer_code_status")} for r in sorted(g["mit"], key=lambda r: (-(r["batch"] or 0), r.get("date") or ""))]
    ev_int = [{"season": r.get("season_label"), "st": _money(r.get("stipend")), "dur": r.get("duration_months"),
               "br": r.get("branches_raw"), "cg": r.get("min_cgpa"),
               "off": r["offers"]["n"] if r.get("offers") else None} for r in g["mit_int"]]
    ev_peer = [{"col": r["college"], "seg": r.get("segment"), "yr": r.get("season_raw"), "season": r.get("season"),
                "flags": r.get("flags", []), "status": r.get("drive_status"),
                "ctc_status": (r.get("ctc_detail") or {}).get("status"), "role": r.get("role"),
                "ctc": _money(r.get("ctc")), "ctc_raw": r.get("ctc_raw"), "st": _money(r.get("stipend")),
                "st_raw": r.get("stipend_raw") if not r.get("stipend") else None,
                "kind": r.get("offer_type_raw"), "off": r["offers"]["n"] if r.get("offers") else None,
                "off_raw": r.get("offers_raw"), "br": r.get("branches_raw")[:120] if r.get("branches_raw") else None,
                "src": r.get("source_ref")[:80] if r.get("source_ref") else None}
               for r in sorted(g["peer"], key=lambda r: r["college"])][:60]
    o = c["_odb"]
    calls = sorted(o["calls"], key=lambda x: x["date"] or "", reverse=True)[:8] if o else []
    fups = o["followups"] if o else []
    crm = [{"b": x["batch"], "status": x["status"], "tier": x["tier"], "owner": x["owner"], "hr": x["hr_name"],
            "hrd": x["hr_designation"], "email": x["hr_has_email"], "phone": x["hr_has_phone"],
            "notes": x["notes"], "hires": x["hires"], "sector": x["sector"]} for x in c["_crm"]]
    return {
        "k": c["key"], "n": c["name"], "r": c["rank"], "s": c["score"], "cf": c["confidence"],
        "ms": c["mit_status"], "mb": c["mit_batches"], "cs": c["crm_status_cur"], "tier": c["crm_tier"],
        "own": c["crm_owner"], "ind": c["industry"], "pc": c["peer_colleges"], "pw": c["peer_weight"],
        "ctc": c["ctc_median"], "ctcx": _r(c["ctc_max"]), "ctcn": c["ctc_n"], "st": c["stipend_median"],
        "off": c["offers_known"], "bf": c["branch_fams"], "rf": c["role_fams"], "ok": c["offer_kinds"],
        "cdb": c["contacts_in_db"], "alum": c["alumni_contacts_db"], "ca": c["call_attempts"],
        "lc": c["last_call"], "lo": c["last_outcome"], "hrk": c["hr_known"], "crmS": c["crm_score"],
        "comp": c["components"], "why": c["why"],
        "ext": {f: {"v": v["value"], "src": v["source"], "at": v.get("fetched_at"), "url": v.get("url"),
                    "ver": v.get("verification"), "per": v.get("period"), "note": v.get("note")}
                for f, v in c["external"].items() if f != "_status"},
        "extlog": (c["external"].get("_status") or {}).get("value", []),
        "dom": c.get("domain"), "pcc": c.get("peer_colleges_current", []), "pns": c.get("peer_newest_season", {}),
        "mh": {str(b): n for b, n in sorted((c.get("mit_hires") or {}).items())},
        "pb": c.get("pay_bar"), "ib": c.get("intern_bar"), "mr": bool(c.get("mass_recruiter")),
        "arch": c.get("mit_cur_archived_only"), "comp_only": c.get("mit_cur_competition_only"),
        "conv": c.get("converted_contacts"), "rej": c.get("rejections"),
        "ev": {"mit": ev_mit, "int": ev_int, "peer": ev_peer, "calls": calls, "fup": fups[-3:], "crm": crm,
               "res": c["_results"]},
    }


def render(cfg, companies, groups, hit, reap, reap_int, params, priors, report, review, path, react=None):
    comps = sorted(companies.values(), key=lambda c: c["rank"])
    payload = {
        "meta": {"college": cfg["college"], "built": report["built_at"], "batches": cfg["batches"],
                 "n": len(comps)},
        "companies": [_company_payload(c) for c in comps],
        "params": {"weights": cfg["weights"], "priors": priors, "sat": cfg["saturation"],
                   "missing_mode": cfg.get("missing_mode", "neutral"), "components": COMPONENTS,
                   "ctc_sorted": params["ctc_sorted"], "st_sorted": params["stipend_sorted"],
                   "hit_role": hit["role"], "call_signal": CALL_SIGNAL, "crm_signal": CRM_SIGNAL,
                   "all_fams": ALL_FAMS, "known_fields": KNOWN_FIELDS},
        "groups": groups, "hit": hit, "reap": reap, "reap_int": reap_int, "react": react or [],
        "health": {k: v for k, v in report.items() if not k.startswith("_")},
        "review": [r for r in review if (r.get("human_decision") or r.get("decision")) in ("UNRESOLVED", "SAME", "DIFFERENT")][:600],
    }
    data = json.dumps(payload, separators=(",", ":"), default=str, ensure_ascii=False).replace("</", "<\\/")
    tpl_path = os.path.join(os.path.dirname(__file__), "templates", "dashboard.html")
    with open(tpl_path, encoding="utf-8") as f:
        html = f.read()
    html = html.replace("/*__DATA__*/null", data)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
