"""Company identity: one key per real company across every source.

1. Deterministic normalisation (case, punctuation, legal suffixes, spaces).
2. data/aliases.csv (alias -> canonical) — a human-approved list.
3. Fuzzy *suggestions* go to out/review_queue.csv. They are never merged
   automatically: approve one by copying it into aliases.csv.
"""
from __future__ import annotations

import csv
import os
import re
from collections import defaultdict

from .parse import clean

_LEGAL = {"pvt", "private", "ltd", "limited", "inc", "llc", "llp", "plc", "corp", "corporation", "co", "company",
          "gmbh", "sa", "ag", "bv", "the", "and", "india"}
_DESCRIPTIVE = {"technologies", "technology", "tech", "solutions", "services", "software", "systems", "labs",
                "group", "global"}
_SUFFIXES = _LEGAL | _DESCRIPTIVE
_KEEP_WHOLE = {"tech mahindra", "the trade desk", "global logic", "globallogic"}


def norm_key(name) -> str | None:
    s = clean(name)
    if s is None:
        return None
    s = s.lower().replace("&", " and ").replace("@", " at ")
    s = re.sub(r"\(.*?\)", " ", s)              # "Amazon(SDE)" -> amazon ; role notes in brackets
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if s in _KEEP_WHOLE:
        return s.replace(" ", "")
    toks = s.split()
    while len(toks) > 1 and toks[-1] in _LEGAL:
        toks.pop()
    core = lambda ts: "".join(t for t in ts if t != "and")
    while len(toks) > 1 and toks[-1] in _SUFFIXES:
        if toks[-1] in _DESCRIPTIVE and len(core(toks[:-1])) <= 3:
            break  # "L&T Technology Services" must not collapse to "L&T"; "HCL Tech" stays "hcltech"
        toks.pop()
    while len(toks) > 1 and toks[0] == "the":
        toks.pop(0)
    if len(toks) > 1 and re.fullmatch(r"[2-9]", toks[-1]):
        toks.pop()                               # "Flextrade 2" = second drive of the same company
    key = "".join(toks)
    if len(key) > 4 and key.endswith("s") and not key.endswith("ss"):
        key = key[:-1]                           # "Dish Networks" == "Dish Network"
    return key or None


class Resolver:
    def __init__(self, alias_path: str):
        self.alias_path = alias_path
        self.alias: dict[str, str] = {}
        if os.path.exists(alias_path):
            with open(alias_path, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    a, c = norm_key(row.get("alias")), norm_key(row.get("canonical"))
                    if a and c:
                        self.alias[a] = c
        self.names: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    def key(self, name) -> str | None:
        k = norm_key(name)
        if k is None:
            return None
        k = self.alias.get(k, k)
        self.names[k][clean(name)] += 1
        return k

    def display(self, key: str) -> str:
        variants = self.names.get(key)
        if not variants:
            return key
        # properly cased spellings first (calling sheets are often all lower case), then most frequent
        return sorted(variants.items(), key=lambda kv: (not any(ch.isupper() for ch in kv[0]), -kv[1], -len(kv[0])))[0][0]

    def review_queue(self, keys, min_score: int = 92):
        """Pairs of keys that look like the same company. Suggestions only."""
        try:
            from rapidfuzz import fuzz
        except ImportError:  # optional dependency
            return []
        keys = sorted(set(k for k in keys if k and len(k) >= 4))
        blocks = defaultdict(list)
        for k in keys:
            blocks[k[:3]].append(k)
        out = []
        for _, ks in blocks.items():
            for i in range(len(ks)):
                for j in range(i + 1, len(ks)):
                    a, b = ks[i], ks[j]
                    score = fuzz.ratio(a, b)
                    prefix = a.startswith(b) or b.startswith(a)
                    if score >= min_score or (prefix and min(len(a), len(b)) >= 5):
                        out.append({"key_a": a, "name_a": self.display(a), "key_b": b,
                                    "name_b": self.display(b), "similarity": round(score)})
        return sorted(out, key=lambda r: -r["similarity"])
