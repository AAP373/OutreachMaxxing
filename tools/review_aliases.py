"""Evidence-based company alias review.

Reads every source, collects company web domains from our own data (CRM website, logo-service
URLs, work e-mails of >= 2 contacts), then classifies candidate pairs:

  SAME (domain)        both names carry the same company domain           -> approved alias
  DIFFERENT (domain)   both carry domains and none overlap                -> never merged
  UNRESOLVED           no domain evidence on one or both sides             -> kept separate, needs a person

Candidates = fuzzy look-alike pairs + any two names that share a domain.
A person can override any row by filling `human_decision` (SAME / DIFFERENT / PARENT_SUBSIDIARY)
and `reviewer`; those decisions are kept on every re-run.

Writes data/reference/alias_review.csv and data/reference/aliases.csv (approved rows only).
"""
import csv
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pi import ingest  # noqa: E402
from pi.companies import Resolver, norm_key  # noqa: E402
from pi.domains import DomainEvidence  # noqa: E402
import run  # noqa: E402

REF = os.path.join(ROOT, "data", "reference")
REVIEW = os.path.join(REF, "alias_review.csv")
ALIASES = os.path.join(REF, "aliases.csv")
FIELDS = ["key_a", "name_a", "key_b", "name_b", "similarity", "domains_a", "domains_b", "shared_domain",
          "relation", "decision", "canonical", "evidence", "human_decision", "reviewer", "review_date", "note"]


def load_existing():
    if not os.path.exists(REVIEW):
        return {}
    with open(REVIEW, newline="", encoding="utf-8") as f:
        return {(r["key_a"], r["key_b"]): r for r in csv.DictReader(f)}


def main():
    cfg = run.load_cfg()
    res = Resolver(os.path.join(REF, "__none__.csv"))  # raw keys, no aliases applied
    rep, exc, dom = {}, ingest.Exceptions(), DomainEvidence()
    counts = defaultdict(int)
    for r in ingest.read_mit_drives(cfg, res, rep, exc, dom) + ingest.read_peers(cfg, res, rep, exc) + \
            ingest.read_mit_internship(cfg, res, rep, exc):
        if r.get("key"):
            counts[r["key"]] += 1
    crm = ingest.read_crm(cfg, res, rep, exc, dom)
    odb = ingest.read_outreach_db(cfg, res, rep, exc, dom)
    for k, v in crm.items():
        counts[k] += len(v)
    for k, v in odb.items():
        counts[k] += max(1, len(v["calls"]))
    ev = dom.finalize()
    keys = set(counts)
    pairs = {}
    for p in res.review_queue(keys, min_score=90):
        pairs[tuple(sorted((p["key_a"], p["key_b"])))] = p["similarity"]
    by_dom = defaultdict(set)
    for k, ds in ev.items():
        for d in ds:
            by_dom[d].add(k)
    for d, ks in by_dom.items():
        ks = sorted(ks)
        for i in range(len(ks)):
            for j in range(i + 1, len(ks)):
                pairs.setdefault((ks[i], ks[j]), None)
    from rapidfuzz import fuzz
    old = load_existing()
    from pi.parse import role_family
    ROLEISH = set("""sde swe sdet intern interns engineer engineers analyst analysts manager operations tech nontech non data
        program support quality assurance business intel intelligence ase aase pro i ii iii iv l1 l2 specialist programmer
        graduate trainee trainees associate associates consultant developer software hardware drive campus hiring role roles
        summer internship fte ppo off india indian chennai mumbai bangalore bengaluru hyderabad pune delhi gurgaon gurugram
        noida kolkata ahmedabad kochi coimbatore mysore usi gds ac capability""".split())

    def toks(name):
        import re as _re
        t = [x for x in _re.split(r"[^a-z0-9]+", (name or "").lower()) if x]
        return [x for x in t if x not in {"pvt", "private", "ltd", "limited", "inc", "llp", "llc", "the", "and", "co",
                                          "company", "corporation", "corp", "technologies", "technology", "solutions",
                                          "services", "group", "global", "labs"}]

    def name_relation(na, nb):
        ta, tb = toks(na), toks(nb)
        if not ta or not tb:
            return "distinct names"
        if fuzz.ratio(" ".join(ta), " ".join(tb)) >= 88:
            return "similar"
        short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
        if long_[:len(short)] == short or "".join(long_).startswith("".join(short)):
            extra = long_[len(short):]
            if all(x in ROLEISH or x.isdigit() for x in extra):
                return "same name + role/location words"
            return "same name + other words (division/subsidiary?)"
        return "distinct names"
    rows = []
    for (a, b), sim in sorted(pairs.items()):
        da, db = ev.get(a, {}), ev.get(b, {})
        shared = sorted(set(da) & set(db))
        sim = sim if sim is not None else round(fuzz.ratio(a, b))
        relation = name_relation(res.display(a), res.display(b))
        if shared and relation in ("similar", "same name + role/location words"):
            decision = "SAME"
            evidence = "; ".join(f"{d}: {'/'.join(da[d])} | {'/'.join(db[d])}" for d in shared)
        elif shared:
            decision = "UNRESOLVED"
            evidence = ("same domain " + ", ".join(shared) + f" but names differ ({relation}): could be parent/"
                        "subsidiary, brand, or a contact filed under the wrong company")
        elif da and db and relation == "distinct names" and \
                any(not all(x == "logo_domain" for x in v) for v in da.values()) and \
                any(not all(x == "logo_domain" for x in v) for v in db.values()):
            decision = "DIFFERENT"
            evidence = f"different domains: {', '.join(da)} vs {', '.join(db)}"
        elif da and db:
            decision = "UNRESOLVED"
            evidence = f"different domains ({', '.join(da)} vs {', '.join(db)}) but related names — check"
        else:
            decision = "UNRESOLVED"
            evidence = "no domain evidence for " + ("either name" if not da and not db else (res.display(a) if not da else res.display(b)))
        canonical = a if counts[a] >= counts[b] else b
        prev = old.get((a, b), {})
        rows.append({"key_a": a, "name_a": res.display(a), "key_b": b, "name_b": res.display(b), "similarity": sim,
                     "domains_a": ";".join(da), "domains_b": ";".join(db), "shared_domain": ";".join(shared),
                     "relation": relation, "decision": decision, "canonical": prev.get("canonical") or canonical,
                     "evidence": evidence, "human_decision": prev.get("human_decision", ""),
                     "reviewer": prev.get("reviewer", ""), "review_date": prev.get("review_date", ""),
                     "note": prev.get("note", "")})
    # carry over human rows for pairs no longer generated
    for k, r in old.items():
        if k not in pairs and r.get("human_decision"):
            rows.append(r)
    with open(REVIEW, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    # approved aliases: human SAME wins; else automatic SAME (domain); DIFFERENT / PARENT_SUBSIDIARY never merge.
    # SAME pairs are grouped (a=b, b=c -> one company); the group's name is the key reviewers picked as
    # canonical most often, then the most-used key.
    parent = {}

    def find(k):
        parent.setdefault(k, k)
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    same, votes, info = [], defaultdict(int), {}
    for r in rows:
        dec = (r.get("human_decision") or r["decision"]).upper()
        if dec != "SAME":
            continue
        a, b = r["key_a"], r["key_b"]
        parent[find(a)] = find(b)
        votes[r["canonical"]] += 1
        same.append(r)
    groups = defaultdict(set)
    for r in same:
        for k in (r["key_a"], r["key_b"]):
            groups[find(k)].add(k)
    approved = []
    for members in groups.values():
        can = max(members, key=lambda k: (votes[k], counts.get(k, 0), -len(k)))
        for r in same:
            if find(r["key_a"]) != find(can):
                continue
            for k in (r["key_a"], r["key_b"]):
                if k != can and k not in info:
                    info[k] = {"alias": k, "canonical": can,
                               "basis": "human review" if r.get("human_decision") else "shared company domain",
                               "evidence": r["evidence"][:300], "approved_by": r.get("reviewer") or "automatic (domain rule)"}
    approved = sorted(info.values(), key=lambda x: (x["canonical"], x["alias"]))
    with open(ALIASES, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["alias", "canonical", "basis", "evidence", "approved_by"])
        w.writeheader()
        w.writerows(approved)
    from collections import Counter
    print("pairs:", len(rows), Counter(r["decision"] for r in rows), "approved aliases:", len(approved),
          "companies with domain evidence:", len(ev))


if __name__ == "__main__":
    main()
