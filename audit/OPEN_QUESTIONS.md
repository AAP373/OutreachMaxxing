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

## Still open
| # | Question | Why it matters | Safe default used now | Where the answer goes |
|---|---|---|---|---|
| 1 | Core bar: is it 5 or 6 LPA? | Companies paying 5–6 LPA are labelled "Borderline" until settled | 6 LPA meets, 5–6 borderline | `config.yaml` `target_criteria` |
| 2 | Thapar branch code ET (74 rows) | Branch fit | Left unmapped | `data/reference/branch_map.csv` |
| 3 | Is CTC 0 in NeoPAT always "not disclosed"? | Otherwise some low offers are hidden | Treated as not disclosed | `config.yaml` `mit_ctc_zero_means_undisclosed` |
| 4 | Real figures for the 36 CTC values that look like monthly stipends, and the CTCs above 1 Cr | Compensation score and pay bar | Excluded / flagged | next NeoPAT export (`out/dq/mit_salary_exceptions.csv`) |
| 5 | Which batch is `MIT_Internship_2025-26.xlsx`? | Can't use it for coming/lapsed without a batch | Evidence only | tell us; set in `config.yaml` |
| 6 | What does the CRM `hires` column count? | Could be the missing outcome data | Not used for scoring | `out/mit_results_template.csv` (`crm_hires_reference_only`) |
| 7 | MIT outcomes per company and batch (applied, shortlisted, offers, hires, rejected, converted, waitlisted) | Volume and conversion are from peers only | Volume uses known offers | `data/raw/original/mit_results/` from `out/mit_results_template.csv` |
| 8 | 361 look-alike company pairs: same or different? | Duplicate or split companies | Kept separate | `data/reference/alias_review.csv` → `human_decision`, then `python tools/review_aliases.py` |
| 9 | Newer peer data for BITS Goa (mostly 2024), BITS Pilani and IIIT Bangalore (no season); role titles for VIT, PICT, NIT Surathkal | Half weight; Hit tab rests on 2 colleges | Half weight | `data/raw/original/peers/` |
| 10 | Deadline 2026-02-15 00:00 on many drives — placeholder? | Recency | Treated as missing | next NeoPAT export |
| 11 | API keys (JSearch, SerpAPI, PhantomBuster) | Active hiring and growth | Not researched = no data | `.env`; **APIs not tested yet** |
| 12 | (Optional) who exports each source file | Who to ask about a bad value in that file | "TO CONFIRM" | `audit/source_manifest.csv` → `owner` |
