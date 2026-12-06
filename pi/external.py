"""External enrichment facts, stored long-format so new fields need no schema change.

Every CSV in data/external/ has these columns:
    company, field, value, source, fetched_at, url (optional), confidence (optional)

Any `field` name is accepted. Known fields feed the ranking model; unknown
fields are still shown on the company card, so adding a new kind of data is
just adding rows. The newest value per (company, field) wins; history stays.
"""
from __future__ import annotations

import csv
import glob
import os
from collections import defaultdict
from datetime import datetime, timezone

from .parse import clean

FACT_COLUMNS = ["company", "field", "value", "source", "fetched_at", "url", "confidence", "period", "verification", "note"]

# fields the model understands; everything else is displayed as-is
KNOWN_FIELDS = {
    "industry": "Industry", "hq_location": "HQ location", "company_size": "Company size",
    "employee_count": "Employees", "revenue_growth_pct": "Revenue growth %",
    "funding_recent": "Recently funded", "funding_note": "Funding note",
    "active_hiring": "Hiring in last 30 days", "job_posts_30d": "Job posts (30d)",
    "open_roles": "Open roles", "skills": "Skills asked for", "alumni_count": "MIT alumni at company",
    "peer_colleges_ext": "Peer colleges (external)", "lead_source": "Lead source",
    "why_reach_out": "Why reach out", "website": "Website",
    "india_presence": "India presence", "funding_last_round": "Last funding round", "listing": "Listing / IPO",
    "careers_url": "Careers page", "description": "Description",
}


def load_facts(pattern: str, resolver):
    facts = defaultdict(lambda: defaultdict(list))
    status_rows = defaultdict(list)
    files = sorted(glob.glob(pattern))
    n = 0
    for f in files:
        with open(f, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                key = resolver.key(row.get("company"))
                field = clean(row.get("field"))
                value = clean(row.get("value"))
                if key is None or field is None:
                    continue
                if value is None and (clean(row.get("verification")) or "").lower() not in (
                        "not found", "not researched", "not applicable", "conflicting", "unknown"):
                    continue
                ver = (clean(row.get("verification")) or "").lower()
                if ver in ("not found", "not researched", "not applicable", "conflicting", "unknown"):
                    # status rows document the search; they are not values
                    status_rows[key].append({"field": field, "status": ver, "note": clean(row.get("note")),
                                             "url": clean(row.get("url")), "fetched_at": clean(row.get("fetched_at"))})
                    continue
                facts[key][field].append({
                    "value": value, "source": clean(row.get("source")) or os.path.basename(f),
                    "fetched_at": clean(row.get("fetched_at")), "url": clean(row.get("url")),
                    "confidence": clean(row.get("confidence")), "period": clean(row.get("period")),
                    "verification": clean(row.get("verification")), "note": clean(row.get("note")),
                })
                n += 1
    latest = {}
    for key, fields in facts.items():
        latest[key] = {}
        for field, vals in fields.items():
            vals.sort(key=lambda v: v["fetched_at"] or "")
            latest[key][field] = {**vals[-1], "history": len(vals)}
    for key, rows in status_rows.items():
        latest.setdefault(key, {})["_status"] = {"value": rows, "source": "research log"}
    return latest, {"files": [os.path.basename(f) for f in files], "facts": n,
                    "companies_with_facts": sum(1 for v in latest.values() if any(k != "_status" for k in v))}


def append_facts(path: str, rows: list[dict]):
    new = not os.path.exists(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FACT_COLUMNS)
        if new:
            w.writeheader()
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for r in rows:
            w.writerow({c: r.get(c, now if c == "fetched_at" else "") for c in FACT_COLUMNS})


def is_stale(fact: dict | None, ttl_days: int) -> bool:
    if not fact or not fact.get("fetched_at"):
        return True
    try:
        t = datetime.fromisoformat(fact["fetched_at"].replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
    except ValueError:
        return True
    return (datetime.now(timezone.utc) - t).days >= ttl_days


def as_bool(v):
    s = (clean(v) or "").lower()
    if s in ("yes", "y", "true", "1"):
        return True
    if s in ("no", "n", "false", "0"):
        return False
    return None


def as_num(v):
    s = clean(v)
    if s is None:
        return None
    try:
        return float(str(s).replace(",", "").replace("%", ""))
    except ValueError:
        return None
