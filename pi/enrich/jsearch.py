"""Active hiring via JSearch (RapidAPI).  Env: RAPIDAPI_KEY

Facts: active_hiring, job_posts_30d, open_roles, skills (when the API lists them).
Only postings whose employer name normalises to the same company key are counted,
so a search for "Zeta" never counts "Zeta Global" jobs as Zeta's.
"""
from __future__ import annotations

import os
from collections import Counter

from ..companies import norm_key
from ._http import get_json

URL = "https://jsearch.p.rapidapi.com/search"
NAME = "JSearch (RapidAPI)"


def available():
    return bool(os.environ.get("RAPIDAPI_KEY"))


def _employer_matches(employer: str | None, key: str, domain: str | None, site: str | None) -> bool:
    """Same company if the employer name normalises to our key (or our key plus a location/legal tail such as
    'Amazon Development Centre India'), or the employer's website is on our company domain."""
    ek = norm_key(employer)
    if not ek:
        return False
    if ek == key:
        return True
    if domain and site and domain.lower() in site.lower():
        return True
    # a longer employer name that starts with our full key, e.g. "amazondevelopmentcentre" for "amazon";
    # only for keys of 5+ characters so "ola" never matches "olacabs"-style look-alikes by accident
    return len(key) >= 5 and ek.startswith(key)


def fetch(company: str, key: str, domain: str | None = None, pages: int = 2, **_):
    """Returns facts for one company. Zero matching posts is recorded as 'not found' (a search result),
    never as active_hiring = no: a name mismatch or a thin first page is not evidence of no hiring."""
    headers = {"X-RapidAPI-Key": os.environ["RAPIDAPI_KEY"], "X-RapidAPI-Host": "jsearch.p.rapidapi.com"}
    data = get_json(URL, {"query": f"{company} jobs in India", "date_posted": "month", "country": "in",
                          "num_pages": pages, "page": 1}, headers)
    allj = data.get("data", [])
    jobs = [j for j in allj if _employer_matches(j.get("employer_name"), key, domain, j.get("employer_website"))]
    note = f"{len(jobs)} of {len(allj)} postings matched the employer; {pages} page(s) searched"
    if not jobs:
        return [{"field": "active_hiring", "value": "", "verification": "not found", "source": NAME, "note": note},
                {"field": "job_posts_30d", "value": "", "verification": "not found", "source": NAME, "note": note}]
    facts = [{"field": "job_posts_30d", "value": len(jobs)},
             {"field": "active_hiring", "value": "yes"}]
    titles = Counter(j.get("job_title") for j in jobs if j.get("job_title"))
    facts.append({"field": "open_roles", "value": "; ".join(t for t, _ in titles.most_common(6))})
    skills = Counter(s for j in jobs for s in (j.get("job_required_skills") or []))
    if skills:
        facts.append({"field": "skills", "value": "; ".join(s for s, _ in skills.most_common(10))})
    if jobs[0].get("employer_website"):
        facts.append({"field": "website", "value": jobs[0]["employer_website"]})
    return [{**f, "source": NAME, "confidence": "medium", "period": "last 30 days", "verification": "estimated",
             "note": note} for f in facts]
