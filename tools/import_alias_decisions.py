"""Copy a reviewer's decisions (an edited copy of alias_review, as .xlsx or .csv) into
data/reference/alias_review.csv -> human_decision. Original file is kept unchanged in data/raw/original/reviews/.

Decision text is normalised:
  SAME, SAME (DIFFERENT ROLE SAME COMPANY), SAME(SUBCOMPONENT) ...  -> SAME            (merged)
  DIFFERENT (SUB-COMPANY), DIFFERENT(SUBCOMPANY) ...                 -> PARENT_SUBSIDIARY (kept separate, linked)
  DIFFERENT                                                          -> DIFFERENT       (kept separate)
  UNRESOLVED / blank                                                 -> left for later
The reviewer's original wording goes into `note`, their chosen canonical into `canonical`.
Usage: python tools/import_alias_decisions.py <file> [reviewer]
"""
import csv
import os
import re
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEW = os.path.join(ROOT, "data", "reference", "alias_review.csv")


def norm(d):
    t = re.sub(r"\s+", " ", str(d or "")).strip().upper()
    if not t or t in ("UNRESOLVED", "DECISION", "NAN"):
        return None
    if t in ("PARENT_SUBSIDIARY", "PARENT SUBSIDIARY"):
        return "PARENT_SUBSIDIARY"
    if t.startswith("SAME"):
        return "SAME"
    if t.startswith("DIFFERENT") and "SUB" in t:
        return "PARENT_SUBSIDIARY"
    if t.startswith("DIFFERENT"):
        return "DIFFERENT"
    raise SystemExit(f"Unrecognised decision: {d!r}")


def main(path, reviewer):
    src = pd.read_excel(path, dtype=str) if path.endswith(".xlsx") else pd.read_csv(path, dtype=str)
    src = src[src["key_a"].notna() & (src["key_a"] != "key_a")]  # drop blank rows and a repeated header row
    rows = list(csv.DictReader(open(REVIEW, encoding="utf-8")))
    idx = {(r["key_a"], r["key_b"]): r for r in rows}
    fields = list(rows[0])
    stats = {"applied": 0, "left_unresolved": 0, "pair_not_found": []}
    for _, s in src.iterrows():
        d = norm(s.get("decision"))
        r = idx.get((s["key_a"], s["key_b"])) or idx.get((s["key_b"], s["key_a"]))
        if r is None:
            stats["pair_not_found"].append(f"{s['key_a']} / {s['key_b']}")
            continue
        if d is None:
            stats["left_unresolved"] += 1
            continue
        r["human_decision"] = d
        if isinstance(s.get("canonical"), str) and s["canonical"].strip() in (r["key_a"], r["key_b"]):
            r["canonical"] = s["canonical"].strip()
        r["reviewer"] = reviewer
        r["review_date"] = "2026-12-09"
        r["note"] = str(s["note"]).strip() if isinstance(s.get("note"), str) and s["note"].strip() else \
            f"reviewer wrote: {str(s['decision']).strip()}"
        if isinstance(s.get("reviewer"), str) and s["reviewer"].strip():
            r["reviewer"] = s["reviewer"].strip()
        stats["applied"] += 1
    with open(REVIEW, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(stats["applied"], "decisions applied;", stats["left_unresolved"], "left unresolved;",
          len(stats["pair_not_found"]), "pairs not found", stats["pair_not_found"][:10])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "placement cell")
