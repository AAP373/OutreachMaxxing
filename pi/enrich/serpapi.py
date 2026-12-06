"""SerpAPI: Google Jobs (backup hiring signal) + Google knowledge panel (HQ, size, industry).
Env: SERPAPI_KEY.  Knowledge-panel facts are only taken when the panel's title
normalises to the same company key — otherwise nothing is written.
"""
from __future__ import annotations

import os

from ..companies import norm_key
from ._http import get_json

URL = "https://serpapi.com/search.json"
NAME = "SerpAPI"


def available():
    return bool(os.environ.get("SERPAPI_KEY"))


def fetch(company: str, key: str, want=(), **_):
    out = []
    k = os.environ["SERPAPI_KEY"]
    if {"hq_location", "employee_count", "industry", "website"} & set(want):
        d = get_json(URL, {"engine": "google", "q": f"{company} company", "gl": "in", "hl": "en", "api_key": k})
        kg = d.get("knowledge_graph") or {}
        if kg and norm_key(kg.get("title")) == key:
            for src, field in (("headquarters", "hq_location"), ("number_of_employees", "employee_count"),
                               ("type", "industry"), ("website", "website"), ("revenue", "revenue_note"),
                               ("founded", "founded")):
                if kg.get(src):
                    out.append({"field": field, "value": kg[src], "source": "SerpAPI · Google knowledge panel"})
    if {"active_hiring", "job_posts_30d"} & set(want):
        d = get_json(URL, {"engine": "google_jobs", "q": f"{company} jobs", "location": "India",
                           "chips": "date_posted:month", "api_key": k})
        jobs = [j for j in d.get("jobs_results", []) if norm_key(j.get("company_name")) == key]
        out.append({"field": "job_posts_30d", "value": len(jobs), "source": "SerpAPI · Google Jobs",
                    "confidence": "first page of results only"})
    return out
