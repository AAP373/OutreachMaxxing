"""Turn the peer-college sources received on 9 Dec 2026 into standard peer sheets.

Reads (never edits)  data/raw/original/peer_sources/
Writes               data/raw/derived/peers/peer_updates.xlsx   (read by the pipeline like any peer workbook)

Sheets written, one per source:
  VIT 2025-26       VIT_2025-26_placements.xlsx (VIT placement tracker, batch 2025-26; supersedes the older VIT sheet)
  Thapar 2026-27    Thapar_Placement_Data_2026_27.xlsx (compensation text split into CTC / stipend; SELECTED = offers)
  BITS Goa 2024-25  BITS_Goa_2024-25_transcribed.csv (typed from the screenshot; offers total checked = 203)
  BITS Goa 2026-27  BITS_Goa_2026-27_transcribed.csv (typed from the screenshot; offers total checked = 202)
  PICT 2025-26      PICT_2025-26_pict.live.csv (pict.live table, fetched 9 Dec 2026; supersedes the older PICT sheet)

Nothing is invented: a column the source does not have stays empty, and every row keeps its source text.
Usage: python tools/build_peer_updates.py
"""
import os
import re

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "data", "raw", "original", "peer_sources")
OUT = os.path.join(ROOT, "data", "raw", "derived", "peers", "peer_updates.xlsx")
COLS = ["College", "Year", "Company", "Role", "Branches", "CTC", "Stipend", "Internship/FTE/PPO", "Offers/Hires",
        "Source", "First-year TC (LPA)", "Source text", "Note"]
NA = {"not provided", "nan", "none", ""}


def blank(v):
    return None if v is None or str(v).strip().lower() in NA else v


def vit():
    d = pd.read_excel(os.path.join(SRC, "VIT_2025-26_placements.xlsx"), dtype=object)
    rows = []
    for _, r in d.iterrows():
        rows.append({"College": "VIT", "Year": "2025-26", "Company": r["Company"], "Role": blank(r["Role"]),
                     "Branches": blank(r["Branches"]), "CTC": blank(r["CTC (LPA, avg)"]), "Stipend": blank(r["Stipend"]),
                     "Internship/FTE/PPO": blank(r["Internship/FTE/PPO"]), "Offers/Hires": blank(r["Offers/Hires"]),
                     "Source": r["Source"], "Note": "CTC is the tracker's average LPA"})
    return rows


_RUP = r"[₹$]\s*([\d,]+(?:\.\d+)?)"


def _amounts(text):
    """'₹8,00,000 – ₹10,00,000' -> ([800000.0, 1000000.0], currency)"""
    cur = "USD" if "$" in text else "INR"
    return [float(x.replace(",", "")) for x in re.findall(_RUP, text)], cur


def _money(text, kind):
    vals, cur = _amounts(text)
    if not vals:
        return None
    if cur != "INR":
        return f"{cur} " + "-".join(f"{v:g}" for v in vals)
    if kind == "ctc":
        vals = [v / 1e5 if v >= 1000 else v for v in vals]  # rupees per year -> LPA ('Base: ₹8 LPA' style kept as LPA)
        return "-".join(f"{v:.2f}".rstrip("0").rstrip(".") for v in vals)
    return "-".join(f"{v:g}" for v in vals)


def thapar():
    d = pd.read_excel(os.path.join(SRC, "Thapar_Placement_Data_2026_27.xlsx"), dtype=object)
    rows = []
    for _, r in d.iterrows():
        typ = re.sub(r"\s*\+\s*", " + ", str(r["TYPE"]).split("UPDATED:")[-1].strip())  # an UPDATED type wins
        comp = str(r["COMPENSATION"]) if blank(r["COMPENSATION"]) else ""
        parts = {}
        for line in comp.split("\n"):
            if ":" in line:
                k, v = line.split(":", 1)
                parts[k.strip().lower()] = v.strip()
        ctc_txt = parts.get("updated ctc") or parts.get("ctc")
        notes = []
        if "updated ctc" in parts:
            notes.append("CTC updated in source")
        if not ctc_txt and parts.get("base"):
            notes.append(f"only base pay given ({parts['base']}); CTC left blank")
        sel = str(r["SELECTED"]) if blank(r["SELECTED"]) is not None else ""
        nums = [int(x) for x in re.findall(r"\d+", sel)]
        if len(nums) > 1:
            notes.append(f"selected split in source: {sel.replace(chr(10), '; ')}")
        rows.append({"College": "Thapar", "Year": "2026-27", "Company": r["COMPANY"], "Role": blank(r["JOB ROLE"]),
                     "Branches": ", ".join(b.strip() for b in str(r["ELIGIBLE BRANCHES"]).split("\n") if b.strip()),
                     "CTC": _money(ctc_txt, "ctc") if ctc_txt else None,
                     "Stipend": _money(parts["stipend"], "stipend") if parts.get("stipend") else None,
                     "Internship/FTE/PPO": typ, "Offers/Hires": sum(nums) if nums else None,
                     "Source": f"Thapar placement data 2026-27 (drive date {r['DATE']})",
                     "Source text": comp.replace("\n", " | ") or None, "Note": "; ".join(notes) or None})
    return rows


def bits(season, fname, label):
    d = pd.read_csv(os.path.join(SRC, fname), dtype=str, keep_default_na=False)
    rows = []
    for _, r in d.iterrows():
        rows.append({"College": "BITS Goa", "Year": season, "Company": r["company"], "Role": None,
                     "Branches": "CSE" if label else None, "CTC": blank(r["ctc"]), "Stipend": None,
                     "Internship/FTE/PPO": "Placement", "Offers/Hires": int(r["offers"]),
                     "Source": f"BITS Goa placement sheet {season} (screenshot, transcribed 9 Dec 2026)",
                     "First-year TC (LPA)": blank(r["first_year_tc"]),
                     "Note": "; ".join(x for x in [r["note"], label] if x) or None})
    return rows


def pict():
    d = pd.read_csv(os.path.join(SRC, "PICT_2025-26_pict.live.csv"), dtype=str)
    rows = []
    for _, r in d.iterrows():
        br = [b for b, c in (("CE", "CE"), ("E&TC", "ETC"), ("IT", "IT")) if int(r[c])]
        note = [f"offers by branch: CE {r['CE']}, E&TC {r['ETC']}, IT {r['IT']}, PG {r['PG']}"]
        if r["group_II"] == "Y":
            note.append("Group II recruiter (below 5 LPA) per source")
        rows.append({"College": "PICT", "Year": "2025-26", "Company": r["company"], "Role": None,
                     "Branches": ", ".join(br) or None, "CTC": r["lpa"], "Stipend": None,
                     "Internship/FTE/PPO": "Placement", "Offers/Hires": int(r["total_offers"]),
                     "Source": "https://pict.live/placements (PICT Training & Placement Report data, fetched 9 Dec 2026)",
                     "Note": "; ".join(note)})
    return rows


def main():
    sheets = {
        "VIT 2025-26": vit(),
        "Thapar 2026-27": thapar(),
        # the 2024-25 screenshot carries the label "BITS GOA CSE"; the 2026-27 one has no branch label
        "BITS Goa 2024-25": bits("2024-25", "BITS_Goa_2024-25_transcribed.csv", "branch from the sheet's 'BITS GOA CSE' label"),
        "BITS Goa 2026-27": bits("2026-27", "BITS_Goa_2026-27_transcribed.csv", None),
        "PICT 2025-26": pict(),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with pd.ExcelWriter(OUT) as w:
        for name, rows in sheets.items():
            pd.DataFrame(rows, columns=COLS).to_excel(w, sheet_name=name, index=False)
            print(f"{name}: {len(rows)} rows, {sum(int(r['Offers/Hires'] or 0) for r in rows)} offers")
    print("wrote", os.path.relpath(OUT, ROOT))


if __name__ == "__main__":
    main()
