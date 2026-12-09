# Open questions and inputs needed from the placement cell

Each answer goes into the file named in the last column; the next `python run.py build` picks it up.
Until answered, the pipeline uses the safe default shown — it never guesses.

## Answered (9 Dec 2026)
| Question | Answer | Where it is recorded |
|---|---|---|
| Offer codes | P = placement, 8I = 8th-sem internship, 7I = 7th-sem internship, SI = summer internship | `data/reference/offer_codes.csv` (CONFIRMED) |
| ITES/MRC | IT-enabled services / mass recruiting companies. Students holding these offers can still sit for better companies, so these count as visits but are not priority targets | offer code table; `mass_recruiter` flag; pay bar label "Mass recruiter (ITES/MRC)" |
| Archived drives and competitions | Count as visits. If the company has not actually come yet, list it for reactivation | `config.yaml` policy; `out/reactivate.csv`; dashboard Re-approach tab, "Reactivate" mode |
| Pay bar | Placement: 7 LPA+ for CS-related branches, 5–6 LPA+ for core engineering. Internship: Rs 30,000/month stipend and 8 LPA+ placement | `config.yaml` `target_criteria`; `pay_bar` / `intern_bar` columns; dashboard filter |
| Thapar EEC, MEC, BT | Electrical and Computer Engineering, Mechatronics, Biotechnology | `data/reference/branch_map.csv` (CONFIRMED) |
| SI List 2024-25.xlsx | Not a pipeline input | — |
| Alumni data | None available yet | warmth uses calls and CRM only |
| Core bar | 6 LPA | `config.yaml` `target_criteria` |
| CRM `hires` | Students finally selected | `mit_hires` per batch in `company_master.csv` |
| Thapar ET / RAI / EVD / CCA; MSRIT ET | ET at Thapar = Engineering Trainee (not a branch); RAI, EVD, CCA and MSRIT ET from the colleges' programme lists | `branch_map.csv` |
| Newer peer data | VIT 2025-26, Thapar 2026-27, BITS Goa 2024-25 + 2026-27, PICT 2025-26 (web) added; none more for IIIT Bangalore, NIT Surathkal, BITS Pilani; no role titles for VIT / PICT / BITS Goa | `data/raw/derived/peers/peer_updates.xlsx` |

## Still open
| # | Question | Why it matters | Safe default used now | Where the answer goes |
|---|---|---|---|---|
| 1 | 361 look-alike company pairs: same or different? (aliases file promised) | Duplicate or split companies | Kept separate | `data/reference/alias_review.csv` → `human_decision`, then `python tools/review_aliases.py` |
| 2 | Which batch is `data/raw/original/mit_internship/610945a5-MIT_Internship_2025-26.xlsx`? | Can't use it for coming/lapsed without a batch | Evidence only | tell us; set in `config.yaml` |
| 3 | Is CTC 0 in NeoPAT always "not disclosed"? | Otherwise some low offers are hidden | Treated as not disclosed | `config.yaml` `mit_ctc_zero_means_undisclosed` |
| 4 | Real figures for the 36 CTC values that look like monthly stipends, and the CTCs above 1 Cr | Compensation score and pay bar | Excluded / flagged | next NeoPAT export |
| 5 | API keys (JSearch, SerpAPI, PhantomBuster) | Active hiring and growth | Not researched = no data | `.env`; **APIs not tested yet** |
| 6 | (Optional) BITS Goa names cut off in the screenshots: "Wealth beac", "Aspectrati" | Matching those 2 companies | Kept as seen | `data/raw/original/peer_sources/BITS_Goa_*_transcribed.csv` |
