"""Conservative parsers.

Rule for every parser here: if the text cannot be read with certainty, return
None and let the caller keep the raw text. We never guess a number.
"""
from __future__ import annotations

import math
import re

NULL_TOKENS = {
    "", "nan", "none", "null", "na", "n/a", "-", "—", "–", "not available",
    "not provided", "not specified", "not publicly available", "not publically avaliable",
    "not declared", "not disclosed", "not announced", "not known", "to be filled",
    "check neopat", "check neopat or whatsapp", "no description provided.", "sample",
    "unspecified role", "pbc",
}


def clean(v):
    """Return a stripped string, or None for empty / placeholder values."""
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    s = str(v).replace("\xa0", " ").strip()
    if s.lower() in NULL_TOKENS:
        return None
    return s


def is_null(v) -> bool:
    return clean(v) is None


# ---------------------------------------------------------------- money ----
_NUM = r"(\d+(?:\.\d+)?)"
_UNIT = r"(k|l|lpa|lakhs?|lacs?|cr|crores?|lpm|kpm|pm)?"
_MONEY_RE = re.compile(
    rf"^(?:>=\s*)?{_NUM}\s*{_UNIT}\s*(?:-\s*{_NUM}\s*{_UNIT})?\s*(?:/\s*month|per\s*month|/\s*m|pm|lpa)?$"
)


def _prep_money(s: str) -> str:
    s = s.lower()
    s = re.sub(r"\(.*?\)", " ", s)        # drop parenthetical notes
    s = re.sub(r"\(.*$", " ", s)          # drop unclosed "(..."
    s = s.replace("₹", "").replace("~", "").replace("*", "").replace("≈", "")
    s = re.sub(r"\b(rs\.?|inr)\b", "", s)
    s = s.replace("–", "-").replace("—", "-")
    s = re.sub(r"(?<=\d),(?=\d)", "", s)  # 6,56,000 -> 656000
    s = re.sub(r"\s+", " ", s).strip(" ,;")
    return s


def _unit_mult(unit: str | None, kind: str, value: float) -> float | None:
    """Convert a number + unit to LPA (kind='ctc') or Rs/month (kind='stipend')."""
    u = (unit or "").strip()
    if kind == "ctc":
        if u in ("cr", "crore", "crores"):
            return value * 100
        if u in ("l", "lpa", "lakh", "lakhs", "lac", "lacs"):
            return value
        if u == "k":
            return value * 1000 / 1e5
        if u == "":
            return value / 1e5 if value >= 1000 else value
        return None
    # stipend, per month
    if u in ("k", "kpm"):
        return value * 1000
    if u in ("l", "lpm", "lakh", "lakhs"):
        return value * 1e5
    if u in ("", "pm"):
        return value if value >= 500 else None
    return None


def parse_money(v, kind: str):
    """-> dict(low, high, point, raw) or None. kind: 'ctc' (LPA) | 'stipend' (Rs/month)."""
    raw = clean(v)
    if raw is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        x = float(v)
        if x <= 0:
            return None  # MIT exports use 0.0 for "not disclosed"
        val = _unit_mult("", kind, x)
        return None if val is None else {"low": val, "high": val, "point": val, "raw": raw}
    s = _prep_money(raw)
    if any(t in s for t in ("aed", "usd", "$", "eur", "+", "/ ", " or ")) or "/" in s.replace("/month", "").replace("/ month", "").replace("/m", ""):
        return None
    m = _MONEY_RE.match(s)
    if not m:
        return None
    a, ua, b, ub = m.group(1), m.group(2), m.group(3), m.group(4)
    unit_a = ua or ub  # "1.5-2.0 l" -> both in lakhs
    lo = _unit_mult(unit_a, kind, float(a))
    hi = _unit_mult(ub or ua, kind, float(b)) if b else lo
    if lo is None or hi is None or lo <= 0:
        return None
    if hi < lo:
        lo, hi = hi, lo
    return {"low": round(lo, 3), "high": round(hi, 3), "point": round((lo + hi) / 2, 3), "raw": raw}


# --------------------------------------------------------------- offers ----
def parse_offers(v):
    """-> dict(n, lower_bound, raw) or None."""
    raw = clean(v)
    if raw is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return {"n": int(v), "lower_bound": False, "raw": raw} if v >= 0 else None
    s = raw.lower().strip()
    if any(t in s for t in ("revok", "cancel", "pending", "not conducted", "removed", "awaited", "formula")):
        if not re.match(r"^\d+\s*\(", s):
            return None
        if "revok" in s:
            return None
    if re.fullmatch(r"\d+(\.0)?", s):
        return {"n": int(float(s)), "lower_bound": False, "raw": raw}
    # "Both: 3; Internship: 2"  /  "FTE: 40"
    parts = re.findall(r"(both|internship|fte|ppo/fte|ppo)\s*:\s*(\d+)", s)
    if parts and re.fullmatch(r"[;\s]*((both|internship|fte|ppo/fte|ppo)\s*:\s*\d+[;\s,]*)+", s):
        return {"n": sum(int(n) for _, n in parts), "lower_bound": False, "raw": raw,
                "breakdown": {k: int(n) for k, n in parts}}
    m = re.match(r"^(\d+)\s*\+?\s*(named|reported)", s)
    if m:
        return {"n": int(m.group(1)), "lower_bound": True, "raw": raw}
    m = re.match(r"^(\d+)\s*(\(|\+|,|$)", s)
    if m:
        return {"n": int(m.group(1)), "lower_bound": True, "raw": raw}
    return None


# ----------------------------------------------------------------- years ---
def parse_season(v):
    """'2024-25' -> 2025; '2023-24 (Class 2024)' -> 2024; '2025, 2026' -> 2026."""
    raw = clean(v)
    if raw is None:
        return None
    m = re.search(r"class\s*(\d{4})", raw, re.I)
    if m:
        return int(m.group(1))
    m = re.fullmatch(r"\s*(\d{4})\s*-\s*(\d{2,4})\s*", raw)
    if m:
        end = m.group(2)
        return int(end) if len(end) == 4 else int(m.group(1)[:2] + end)
    yrs = [int(y) for y in re.findall(r"\b(20\d{2})\b", raw)]
    if not yrs and re.fullmatch(r"\d{4}(\.0)?", raw):
        yrs = [int(float(raw))]
    return max(yrs) if yrs else None


# ------------------------------------------------------------ offer kind ---
def peer_offer_kinds(v):
    raw = clean(v)
    if raw is None or re.fullmatch(r"[\d.]+", raw):
        return []
    s = raw.lower()
    kinds = []
    if "intern" in s or re.search(r"\bit\b", s):
        kinds.append("Intern")
    if "ppo" in s:
        kinds.append("PPO")
    if "fte" in s or "placement" in s or "regular" in s:
        kinds.append("FTE")
    return kinds


# ------------------------------------------------------------ role family --
ROLE_RULES = [
    ("Hardware / VLSI / Embedded", r"vlsi|hardware|asic|rtl|physical design|verification|embedded|firmware|analog|silicon|semiconductor|chip|dft|soc\b|fpga"),
    ("Quant / Trading / Finance", r"quant|trad(er|ing)|investment|summer analyst|risk|financ|actuar|treasury|equity|banking"),
    ("Data / AI / ML", r"data scien|machine learning|\bml\b|\bai\b|artificial intelligence|deep learning|computer vision|nlp|data engineer|analytics engineer|\bgen ?ai\b|llm"),
    ("Software / SDE", r"software|\bsde\b|\bswe\b|developer|full ?stack|back ?end|front ?end|programmer|devops|\bsre\b|cloud|web|mobile|qa\b|test engineer|cyber|security|platform engineer|technology analyst|it analyst|technical undergraduate|application"),
    ("Core / Manufacturing", r"manufactur|mechanical|production|plant|process engineer|civil|design engineer|maintenance|quality|supply chain|operations engineer|electrical|instrumentation|automotive|aerospace|flight|\bstructur|chemical|metallurg|trainee - engineering"),
    ("Analyst / Consulting / Business", r"business analyst|analyst|consult|product manag|management trainee|associate|sales|marketing|strategy|operations|political|hr\b|ites"),
]


def role_family(role) -> str | None:
    s = clean(role)
    if s is None:
        return None
    sl = s.lower()
    if re.fullmatch(r"(multiple|\d+\s*roles?.*|intern|trainee|project intern|other|graduate engineer trainees?(\s*\(get\))?|get|graduate trainee)", sl):
        return None
    for fam, pat in ROLE_RULES:
        if re.search(pat, sl):
            return fam
    return None


# --------------------------------------------------------------- branches --
BRANCH_FAMILIES = {
    "CS_IT": ["computer science", "cse", "cs", "it", "information technology", "information science", "ise", "is",
               "data science", "ds", "aiml", "ai & ml", "ai&ml", "aids", "cc", "computer and communication",
               "csft", "financial technology", "mc", "mathematics and computing", "coe", "copc", "cobs", "cd",
               "computer engineering", "cse(aiml)", "cs(aiml)", "cse-aiml", "electronics and computer", "ecm",
               "cps", "cyber physical", "cse/related", "iot", "cyber", "ml", "ai", "computing", "fintech", "information science and engineering"],
    "ELECTRICAL": ["eee", "ee", "ele", "electrical", "eee-related"],
    "ELECTRONICS": ["ece", "ec", "electronics & communication", "electronics and communication", "e&tc", "entc",
                     "enc", "eic", "ei", "eie", "electronics & instrumentation", "electronics and instrumentation",
                     "vlsi", "ec (vlsi)", "electronics engineering (vlsi", "ete", "ece/eee-related", "instrumentation", "electronics", "electronics engineering"],
    "MECHANICAL_ALLIED": ["mech", "me", "mechanical", "mt", "mechatronics", "ae", "aeronautical", "ase", "aerospace",
                          "automobile", "au", "ip", "industrial production", "ie", "industrial", "iem", "mee"],
    "CIVIL": ["civil", "cv", "cie"],
    "CHEMICAL": ["chemical", "ch", "che"],
    "BIO": ["bt", "biotechnology", "bm", "biomedical", "bme", "biotech"],
}
_ALL_TOKENS = {"*", "all", "all branches", "open to all", "b.e. all branches", "all ug branches"}
_PG_TOKENS = ("m.e", "mtech", "m.tech", "mca", "m.sc", "msc", "mba", "phd", "m.e.")


def branch_families(text, college: str | None = None, overrides: dict | None = None):
    """-> (families: list[str], unmapped: list[str]). 'ALL' when open to all."""
    s = clean(text)
    if s is None:
        return [], []
    if s.strip().lower() in _ALL_TOKENS:
        return ["ALL"], []
    ov = (overrides or {}).get(college or "", {})
    fams, unmapped = set(), []
    for tok in re.split(r"[,/;|]", s):
        t = tok.strip().strip(".").strip()
        if not t:
            continue
        if t in ov:
            fams.add(ov[t]); continue
        tl = t.lower()
        if tl in _ALL_TOKENS or "all branches" in tl:
            fams.add("ALL"); continue
        if tl.startswith(_PG_TOKENS) or tl in ("not applicable",):
            continue  # postgraduate-only or empty token: not a UG branch
        tl = re.sub(r"[()]", " ", tl).strip()
        tl = re.sub(r"\s+", " ", tl)
        tl_core = re.sub(r"\s*\(.*?\)\s*$", "", tl).strip() if not tl.startswith("electronics engineering (vlsi") else tl
        hit = None
        for fam, keys in BRANCH_FAMILIES.items():
            for k in keys:
                if tl == k or tl_core == k or (len(k) > 4 and k in tl):
                    hit = fam; break
            if hit:
                break
        if not hit:
            for sub in tl.split():
                for fam, keys in BRANCH_FAMILIES.items():
                    if sub in keys and len(sub) >= 2:
                        hit = fam; break
                if hit:
                    break
        if hit:
            fams.add(hit)
        elif tl in ("core branches",):
            unmapped.append(t)
        else:
            unmapped.append(t)
    return sorted(fams), unmapped


def to_float(v):
    s = clean(v)
    if s is None:
        return None
    try:
        x = float(s)
        return None if math.isnan(x) else x
    except ValueError:
        return None
