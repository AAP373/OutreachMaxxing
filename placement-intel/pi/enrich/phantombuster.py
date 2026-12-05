"""MIT alumni count via PhantomBuster.  Env: PHANTOMBUSTER_KEY, PHANTOMBUSTER_AGENT_ID

Set up once in PhantomBuster: a "LinkedIn Search Export" phantom whose input is a
LinkedIn people-search URL filtered to School = Manipal Institute of Technology.
This module launches that agent with one search per company (current company =
<name>) and, on the next run, reads finished results. Phantoms are asynchronous,
so a company's alumni_count appears one run after it was queued.

Keep the volume low and within LinkedIn's terms; PhantomBuster's own limits apply.
"""
from __future__ import annotations

import json
import os
import urllib.parse

from ._http import get_json, post_json

API = "https://api.phantombuster.com/api/v2"
NAME = "PhantomBuster (LinkedIn search)"
SCHOOL_QUERY = 'school:"Manipal Institute of Technology"'


def available():
    return bool(os.environ.get("PHANTOMBUSTER_KEY") and os.environ.get("PHANTOMBUSTER_AGENT_ID"))


def _h():
    return {"X-Phantombuster-Key-1": os.environ["PHANTOMBUSTER_KEY"]}


def search_url(company: str) -> str:
    q = f'"{company}" {SCHOOL_QUERY}'
    return "https://www.linkedin.com/search/results/people/?" + urllib.parse.urlencode({"keywords": q})


def launch(companies: list[str]):
    """Queue one agent run covering several companies (one search URL per line)."""
    arg = {"search": "\n".join(search_url(c) for c in companies), "numberOfResultsPerSearch": 100}
    return post_json(f"{API}/agents/launch", {"id": os.environ["PHANTOMBUSTER_AGENT_ID"], "argument": arg}, _h())


def collect():
    """Read the agent's latest result file -> {company query: profile count}."""
    meta = get_json(f"{API}/agents/fetch", {"id": os.environ["PHANTOMBUSTER_AGENT_ID"]}, _h())
    s3, org = meta.get("s3Folder"), meta.get("orgS3Folder")
    if not (s3 and org):
        return {}
    url = f"https://phantombuster.s3.amazonaws.com/{org}/{s3}/result.json"
    try:
        rows = get_json(url)
    except Exception:
        return {}
    counts = {}
    for r in rows if isinstance(rows, list) else []:
        q = r.get("query") or r.get("searchUrl") or ""
        counts[q] = counts.get(q, 0) + 1
    return counts


def facts_from_counts(counts: dict, companies: list[str]):
    out = []
    for c in companies:
        u = search_url(c)
        if u in counts:
            out.append({"company": c, "field": "alumni_count", "value": counts[u], "source": NAME,
                        "confidence": "capped at numberOfResultsPerSearch"})
    return out
