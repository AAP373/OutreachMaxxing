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


def fetch(company: str, key: str, **_):
    headers = {"X-RapidAPI-Key": os.environ["RAPIDAPI_KEY"], "X-RapidAPI-Host": "jsearch.p.rapidapi.com"}
    data = get_json(URL, {"query": f"{company} jobs in India", "date_posted": "month", "country": "in",
                          "num_pages": 1, "page": 1}, headers)
    jobs = [j for j in data.get("data", []) if norm_key(j.get("employer_name")) == key]
    facts = [{"field": "job_posts_30d", "value": len(jobs)},
             {"field": "active_hiring", "value": "yes" if jobs else "no"}]
    if jobs:
        titles = Counter(j.get("job_title") for j in jobs if j.get("job_title"))
        facts.append({"field": "open_roles", "value": "; ".join(t for t, _ in titles.most_common(6))})
        skills = Counter(s for j in jobs for s in (j.get("job_required_skills") or []))
        if skills:
            facts.append({"field": "skills", "value": "; ".join(s for s, _ in skills.most_common(10))})
        if jobs[0].get("employer_website"):
            facts.append({"field": "website", "value": jobs[0]["employer_website"]})
    return [{**f, "source": NAME, "confidence": "first page of results only"} for f in facts]
