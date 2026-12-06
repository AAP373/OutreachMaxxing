"""Decide which companies to enrich, call the providers, append facts.

Priority = current rank (best first) among companies whose fields are missing or
older than their TTL in config.yaml. Capped per run to protect API quotas.
Provider failures are logged and skipped; they never stop the build.
"""
from __future__ import annotations

import csv
import os
from datetime import datetime

from ..external import append_facts, is_stale
from . import funding_news, jsearch, phantombuster, serpapi


def _load_master(root):
    p = os.path.join(root, "out", "company_master.csv")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run_enrichment(cfg, root):
    from ..companies import Resolver, norm_key
    from ..external import load_facts

    res = Resolver(cfg["inputs"]["aliases"])
    facts, _ = load_facts(cfg["inputs"]["external"], res)
    master = _load_master(root)
    if not master:
        print("Run `python run.py build` once first."); return
    ttl = cfg["enrichment_ttl_days"]
    cache = os.path.join(root, "data", "external", "api_cache.csv")
    log = []

    def todo(fields):
        picked = []
        for row in master:
            key = norm_key(row["name"])
            have = facts.get(key, {})
            stale = [f for f in fields if is_stale(have.get(f), ttl.get(f, 30))]
            if stale:
                picked.append((row["name"], key, stale))
            if len(picked) >= cfg["enrichment_batch_size"]:
                break
        return picked

    if jsearch.available():
        for name, key, want in todo(["active_hiring", "job_posts_30d"]):
            try:
                append_facts(cache, [{"company": name, **f} for f in jsearch.fetch(name, key)])
            except Exception as e:
                log.append(f"jsearch {name}: {e}")
    if serpapi.available():
        for name, key, want in todo(["hq_location", "employee_count", "industry"]):
            try:
                append_facts(cache, [{"company": name, **f} for f in serpapi.fetch(name, key, want=want)])
            except Exception as e:
                log.append(f"serpapi {name}: {e}")
    if phantombuster.available():
        try:
            batch = [n for n, _, _ in todo(["alumni_count"])]
            append_facts(cache, phantombuster.facts_from_counts(phantombuster.collect(), batch))
            phantombuster.launch(batch[:10])
        except Exception as e:
            log.append(f"phantombuster: {e}")
    try:
        names = {norm_key(r["name"]): r["name"] for r in master[:1500]}
        append_facts(cache, funding_news.match(funding_news.latest_items(log), names))
    except Exception as e:
        log.append(f"funding feeds: {e}")

    with open(os.path.join(root, "out", "enrich_log.txt"), "a", encoding="utf-8") as f:
        f.write(f"--- {datetime.now():%Y-%m-%d %H:%M}\n" + "\n".join(log) + "\n")
    missing = [n for n, m in (("RAPIDAPI_KEY", jsearch), ("SERPAPI_KEY", serpapi),
                              ("PHANTOMBUSTER_KEY/AGENT_ID", phantombuster)) if not m.available()]
    print(f"Enrichment done. {len(log)} error(s). Not configured: {', '.join(missing) or 'none'}")
