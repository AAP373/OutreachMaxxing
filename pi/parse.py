"""Conservative parsers.

Rule for every parser here: if the text cannot be read with certainty, return
None and let the caller keep the raw text. We never guess a number.
"""
from __future__ import annotations

import csv
import math
import os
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


_REF_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "reference")
_ROLE_CACHE = None


def _role_rules():
    global _ROLE_CACHE
    if _ROLE_CACHE is None:
        path = os.path.join(_REF_DIR, "role_rules.csv")
        if os.path.exists(path):
            with open(path, newline="", encoding="utf-8") as f:
                rows = sorted(csv.DictReader(f), key=lambda r: int(r["order"]))
            _ROLE_CACHE = [(r["family"], re.compile(r["regex"], re.I)) for r in rows]
        else:
            _ROLE_CACHE = [(fam, re.compile(p, re.I)) for fam, p in ROLE_RULES]
    return _ROLE_CACHE


def role_family(role) -> str | None:
    """Keyword rules from data/reference/role_rules.csv, first match wins; ambiguous -> None."""
    s = clean(role)
    if s is None:
        return None
    sl = re.sub(r"\s+", " ", s.lower()).strip(" .-")
    for fam, rx in _role_rules():
        if rx.search(sl):
            return None if fam == "UNKNOWN" else fam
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


_BRANCH_CACHE = None


def _branch_map():
    """token -> family from data/reference/branch_map.csv (college-specific rows win)."""
    global _BRANCH_CACHE
    if _BRANCH_CACHE is None:
        gen, per, unknown = {}, {}, set()
        path = os.path.join(_REF_DIR, "branch_map.csv")
        rows = []
        if os.path.exists(path):
            with open(path, newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        else:
            rows = [{"token": k, "family": fam, "college": "", "match": "exact" if len(k) <= 4 else "contains"}
                    for fam, ks in BRANCH_FAMILIES.items() for k in ks]
        for r in rows:
            tok = r["token"].strip().lower()
            if not r["family"]:
                unknown.add((r.get("college", ""), tok)); continue
            if r.get("college"):
                per[(r["college"], tok)] = [x for x in r["family"].split("|") if x]
            else:
                gen[tok] = (r["family"], r.get("match", "exact"))
        _BRANCH_CACHE = (gen, per, unknown)
    return _BRANCH_CACHE


def branch_families(text, college: str | None = None, overrides: dict | None = None):
    """-> (families: list[str], unmapped: list[str]). 'ALL' when open to all.
    Mapping lives in data/reference/branch_map.csv; unknown tokens are returned, never guessed."""
    s = clean(text)
    if s is None:
        return [], []
    gen, per, unknown = _branch_map()
    fams, unmapped = set(), []
    for tok in re.split(r"[,/;|]", s):
        t = tok.strip().strip(".").strip()
        if not t:
            continue
        tl = re.sub(r"\s+", " ", t.lower())
        first = re.split(r"[\s(]", tl, 1)[0]
        if college and ((college, tl) in per or (college, first) in per):
            # a family cell may list several families, e.g. "CS_IT|ELECTRICAL"; NOT_A_BRANCH tokens are dropped
            fams.update(f for f in (per.get((college, tl)) or per[(college, first)]) if f != "NOT_A_BRANCH"); continue
        if (overrides or {}).get(college or "", {}).get(t):
            fams.add(overrides[college][t]); continue
        if (college or "", tl) in unknown or ("", tl) in unknown:
            unmapped.append(t); continue
        if tl in gen and gen[tl][0] == "ALL" or "all branches" in tl:
            fams.add("ALL"); continue
        if tl.startswith(_PG_TOKENS) or tl == "not applicable":
            continue
        tl2 = re.sub(r"\s+", " ", re.sub(r"[()]", " ", tl)).strip()
        hit = None
        for cand in (tl, tl2, re.sub(r"\s*\(.*?\)\s*$", "", tl).strip()):
            if cand in gen:
                hit = gen[cand][0]; break
        if not hit:
            for k, (fam, how) in gen.items():
                if how == "contains" and len(k) > 4 and k in tl2:
                    hit = fam; break
        if not hit:
            for sub in tl2.split():
                if sub in gen and len(sub) >= 2 and gen[sub][1] == "exact":
                    hit = gen[sub][0]; break
        if hit and hit != "ALL":
            fams.add(hit)
        elif hit == "ALL":
            fams.add("ALL")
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


# ------------------------------------------------- structured compensation ---
_CUR = [("AED", r"\baed\b|dirham"), ("USD", r"\busd\b|\$|us dollars?"), ("EUR", r"\beur\b|€"),
        ("GBP", r"\bgbp\b|£"), ("SGD", r"\bsgd\b"), ("JPY", r"\bjpy\b|¥")]
_EXTRA_LABEL = r"(joining|retention|relocation|sign[- ]?on|variable|performance|bonus|esops?|rsus?|stocks?|incentives?)"


def parse_comp(v, kind: str, zero_means_undisclosed: bool = False) -> dict:
    """Structured reading of a CTC / stipend cell. Never guesses.

    Returns {raw, status, low, high, point, currency, period, components, prior_low, prior_high, note}
    status: ok | range | composite | ug_of_alternatives | prior_year_only | foreign_currency |
            zero_undisclosed | unparsed | missing
    point (INR LPA for ctc, INR/month for stipend) is set only when the meaning is unambiguous;
    composite packages use the fixed/base part and keep the extras in `components`.
    """
    period = "annual" if kind == "ctc" else "monthly"
    out = {"raw": None, "status": "missing", "low": None, "high": None, "point": None, "currency": "INR",
           "period": period, "components": [], "prior_low": None, "prior_high": None, "note": None}
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if isinstance(v, float) and math.isnan(v):
            return out
        out["raw"] = str(v)
        if v == 0:
            out["status"] = "zero_undisclosed" if zero_means_undisclosed else "unparsed"
            out["note"] = "0 in source" + (": treated as not disclosed (confirmed convention for this source)" if zero_means_undisclosed else "")
            return out
        m = parse_money(v, kind)
        if m:
            out.update(status="ok", low=m["low"], high=m["high"], point=m["point"])
        else:
            out["status"] = "unparsed"
        return out
    raw = clean(v)
    if raw is None:
        return out
    out["raw"] = raw
    s = raw.lower()
    for cur, pat in _CUR:
        if re.search(pat, s):
            out.update(status="foreign_currency", currency=cur,
                       note="amount kept in source currency; not compared with INR without an approved conversion")
            nums = [float(n) * (1000 if k else 1) for n, k in re.findall(r"(\d+(?:\.\d+)?)\s*(k\b)?", s.replace(",", ""))]
            if nums:
                out["low"] = nums[0]; out["high"] = nums[-1]
            return out
    m = parse_money(raw, kind)
    if m:
        out.update(low=m["low"], high=m["high"], point=m["point"], status="range" if m["low"] != m["high"] else "ok")
        return out
    # "Not announced (Last year 8-10 L)" -> prior-year value only
    py = re.search(r"last\s*year[^0-9]*([0-9][0-9,.\s\-–lLpPaAkK]*)", raw, re.I)
    if py and re.search(r"not\s+(announced|declared|disclosed)|tbd|tba|awaited", s):
        pm = parse_money(py.group(1).strip(" )"), kind)
        if pm:
            out.update(status="prior_year_only", prior_low=pm["low"], prior_high=pm["high"],
                       note="this season not announced; previous season's value kept separately")
            return out
    # "6,56,000 (B.E.) / 7,36,000 (M.E./M.Sc.)" -> undergraduate value
    alt = re.findall(r"([0-9][0-9,.]*\s*(?:lpa|l|k|cr)?)\s*\(([^)]*)\)", raw, re.I)
    if len(alt) >= 2:
        ug = [a for a, lab in alt if re.search(r"b\.?\s?e\b|b\.?\s?tech|ug|bachelor", lab, re.I)]
        if len(ug) == 1:
            pm = parse_money(ug[0], kind)
            if pm:
                out.update(status="ug_of_alternatives", low=pm["low"], high=pm["high"], point=pm["point"],
                           note="source lists values per degree; B.E./B.Tech value used")
                return out
    # "6.5/8LPA" -> range
    sl = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*(lpa|l|k|lpm|cr)?\s*", s)
    if sl:
        a = parse_money(f"{sl.group(1)}{sl.group(3) or ''}", kind); b = parse_money(f"{sl.group(2)}{sl.group(3) or ''}", kind)
        if a and b:
            out.update(status="range", low=min(a["low"], b["low"]), high=max(a["high"], b["high"]),
                       point=round((a["low"] + b["high"]) / 2, 3), note="two alternative values in source")
            return out
    # "11 LPA + 3 L retention bonus" -> base + labelled extras
    parts = [p.strip() for p in re.split(r"\s*\+\s*", re.sub(r"\(.*?\)", "", raw)) if p.strip()]
    if len(parts) >= 2:
        base = parse_money(re.sub(_EXTRA_LABEL, "", parts[0], flags=re.I).strip(), kind)
        extras = []
        ok = base is not None and not re.search(_EXTRA_LABEL, parts[0], re.I)
        for p in parts[1:]:
            lab = re.search(_EXTRA_LABEL, p, re.I)
            pct = re.fullmatch(r"(\d+(?:\.\d+)?)\s*%\s*" + _EXTRA_LABEL + r".*", p, re.I)
            amt = parse_money(re.sub(_EXTRA_LABEL + r".*$", "", p, flags=re.I).strip(), kind) if lab else None
            if pct:
                extras.append({"label": pct.group(2).lower(), "percent": float(pct.group(1))})
            elif lab and amt:
                extras.append({"label": lab.group(1).lower(), "amount": amt["point"]})
            else:
                ok = False
        if ok and extras:
            out.update(status="composite", low=base["low"], high=base["high"], point=base["point"], components=extras,
                       note="base/fixed part used; extras kept separately")
            return out
    out["status"] = "unparsed"
    return out
