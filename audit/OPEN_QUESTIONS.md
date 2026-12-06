# Open questions and inputs needed from the placement office

Each answer goes into the file named in the last column; the next `python run.py build` picks it up.
Until answered, the pipeline uses the safe default shown — it never guesses.

| # | Question | Why it matters | Safe default used now | Where the answer goes |
|---|---|---|---|---|
| 1 | What do offer codes P, 8I, 7I, SI and their combinations mean (duration, semester)? | Separates placements from internships in every count | All codes UNCONFIRMED, labels from the runbook | `data/reference/offer_codes.csv` → set status CONFIRMED |
| 2 | What does ITES/MRC mean? (23 drives: Accenture, Cognizant, Deloitte, Infosys, LTIMindtree, TCS, GALE) | Same | Raw code kept, type UNKNOWN | `data/reference/offer_codes.csv` |
| 3 | Should archived drives count as a company "coming"? Should competitions (hackathons etc.) count? | Decides "Coming" vs "Lapsed" for some companies | Both count (as in v0.1); archived-only shown separately | `config.yaml` → `policy:` |
| 4 | Is CTC 0 in NeoPAT always "not disclosed"? | Otherwise some low offers are hidden | Treated as not disclosed | `config.yaml` → `mit_ctc_zero_means_undisclosed` |
| 5 | The 36 CTC values that look like monthly stipends — what are the real figures? | Compensation score for those companies | Excluded from CTC | fix in the next NeoPAT export; list in `out/dq/mit_salary_exceptions.csv` |
| 6 | Are the CTC values above 1 Cr (e.g. OpenAI, Citicorp) correct? | They top the compensation percentile | Kept, flagged | same |
| 7 | Which batch is the internship sheet (MIT_Internship_2025-26)? | Can't use it for coming/lapsed without a batch | Shown as evidence only | add a batch column, or tell us and set it in `config.yaml` |
| 8 | What does the CRM "hires" column count? | Could be the missing outcome data | Not used for scoring | `out/mit_results_template.csv` (`crm_hires_reference_only`) |
| 9 | MIT outcomes per company per batch: applied, shortlisted, offers, hires, rejected, converted, waitlisted | Volume and conversion are currently from peers only | Volume uses known offers | `data/raw/original/mit_results/` from `out/mit_results_template.csv` |
| 10 | Thapar branch tokens EEC, MEC, ET (580 rows) and other core tokens — which branches? | Branch fit for core-engineering recruiters | Left unmapped | `data/reference/branch_map.csv` → status CONFIRMED |
| 11 | 361 company-name pairs that look alike (e.g. "SAP Labs (TDC)" vs "Saplabs PPO") — same company or not? | Duplicate or split companies in the ranking | Kept separate | `data/reference/alias_review.csv` → `human_decision` = SAME / DIFFERENT, then `python tools/review_aliases.py` |
| 12 | Newer data for BITS Goa (mostly 2024), BITS Pilani and IIIT Bangalore (no season) | These count at half weight and are left out of "where we take a hit" | Half weight | `data/raw/original/peers/` (template: `templates/peer_college_rows_template.csv`) |
| 13 | Role titles for peer colleges with no role column (VIT, PICT, NIT Surathkal) | Role comparison now rests on 2 colleges | Not compared | same |
| 14 | The deadline 2026-02-15 00:00 on many drives — placeholder? | Recency | Treated as missing | next NeoPAT export |
| 15 | Two contacts in the calling sheet lost their follow-up row to a header error (C03512, C02022) | Call history for those contacts | Logged | fix in the calling workbook |
| 16 | API keys for JSearch / SerpAPI / PhantomBuster, and who may hold them | Active hiring and growth for all companies | Not researched = no data | `.env` (see `.env.example`); APIs have **not** been tested |
| 17 | A permitted alumni source | Warmth beyond calls | Not used | `templates/alumni_evidence_template.csv` |
| 18 | Who owns each source file? | Escalation for questions above | "TO CONFIRM" | `audit/source_manifest.csv` → `owner` |
