# Change log

Every change is also in git (`git log`, `git diff f864e3f..HEAD`). Issue IDs refer to `audit/issue_register.csv`.

## v0.5.1 — 11 Dec 2026 (group-company rule)
- Placement-cell rule: role and spelling variants are the same company; separate companies of a big group (Tata Jewellery vs Tata Motors) hire separately and stay separate. The re-sent aliases file was identical to the 9 Dec one (stored as received).
- Applied the rule to the 29 open pairs (26 decided, 3 left open: Aspectrati / Aspect Ratio Ai, Insightsoft / insightsoftware, Scaler / Scaler AI Labs) and reversed 6 earlier SAME decisions that merged group companies (Godrej & Boyce, Godrej Capital, Godrej Properties, L&T Infotech, Siemens Digital Industries Software, Siemens PLM). Each is marked "applied by Claude, to confirm" in `alias_review.csv`; decisions file in `data/raw/original/reviews/`.
- 212 approved aliases; no pair marked different is merged through a chain.

## v0.5 — 11 Dec 2026 (aliases, internship batch, encryption)
- Placement-cell alias decisions (aliases.xlsx, 9 Dec 2026) imported with `tools/import_alias_decisions.py`: 241 SAME, 79 parent/subsidiary (kept separate), 60 DIFFERENT; the file is kept unchanged in `data/raw/original/reviews/`.
- `tools/review_aliases.py` now groups SAME pairs into one company (a=b, b=c) and names the group by the reviewer's canonical choice; no pair marked different is merged through a chain (checked). 196 approved aliases; 3,144 → 2,972 companies.
- 29 pairs still undecided (25 are new, mostly spellings from the BITS Goa screenshots); listed in `alias_review.csv`.
- `MIT_Internship_2025-26` set to batch 2026 (placement cell: the 2025-26 batch), via `config.yaml` `mit_internship_batches`.
- Files derived from placement data are encrypted with git-crypt (`.gitattributes`) and removed from all earlier commits; a pre-commit hook blocks committing them unencrypted.

## v0.4 — 9 Dec 2026 (latest peer data, CRM selections, API-ready dataset)
- New peer sources stored unchanged in `data/raw/original/peer_sources/`; `tools/build_peer_updates.py` turns them into standard sheets in `data/raw/derived/peers/peer_updates.xlsx`:
  - VIT 2025-26 (308 rows, 3,498 offers) — supersedes the older VIT sheet (same tracker and season; all 289 old companies included).
  - Thapar 2026-27 (110 rows, 832 selected) — compensation text split into CTC / stipend; USD amounts kept in USD; "UPDATED" types and CTCs used.
  - BITS Goa 2024-25 (77 rows, 203 offers) and 2026-27 (93 rows, 202 offers) — typed from screenshots; offer totals match the sheets' own totals exactly. Names cut off in the screenshots are noted per row.
  - PICT 2025-26 from pict.live (110 drives, 591 offers, total matches the site's footer) — supersedes the older PICT sheet (same data, OCR misspellings fixed, offers per branch added).
- Superseded sheets are listed in `data/reference/peer_sheets.csv`, logged in the exceptions and not counted, so no offers are double-counted.
- CRM `hires` = students finally selected (placement cell): used as MIT selections per batch (`mit_hires`). A CRM 0 counts as a real zero only for a completed season with status Confirmed. 241 companies now have MIT selection counts; they feed volume and the results template.
- Core pay bar set to 6 LPA (no borderline band).
- Branch codes: Thapar RAI (CS/IT + Mechanical), EVD (Electronics), CCA (Civil), FINANCE (not a branch), ET (not a branch at Thapar); MSRIT ET = Electronics and Telecommunication (from the colleges' own programme lists).
- API readiness: `out/datasets/enrichment_targets.csv` (ranked search names, name variants, domain + confidence, missing API fields, already-searched fields). JSearch: 2 pages, employer matched by name, longer-name prefix (5+ character keys) or company domain; zero matches saved as "not found", never as "not hiring"; a recent "not found" is not re-queried. Company domain now prefers e-mail / website evidence over logo URLs. **APIs still untested (no keys).**
- Every machine builds identical outputs (deterministic tie-breaks).

## v0.3 — 9 Dec 2026 (placement-cell answers)
- Offer codes confirmed (P, 8I, 7I, SI, ITES/MRC); internship durations removed from labels because they were not stated (DQ-010).
- ITES/MRC drives mark a company as a mass recruiter: still a visit, labelled as not a priority target.
- Pay bar added (`config.yaml` `target_criteria`): CS 7 LPA+, core 5–6 LPA+ (5–6 borderline), internship Rs 30,000/month + 8 LPA placement. Labels `pay_bar` and `intern_bar` in `company_master.csv`, the re-approach lists and a dashboard filter. Scores and weights unchanged (DQ-033).
- Archived drives and competitions confirmed as visits; companies whose only current-batch drives are archived or competitions (and none completed) go to `out/reactivate.csv` and a new "Reactivate" mode on the Re-approach tab (DQ-013).
- Thapar EEC → CS/IT + Electrical, MEC → Mechanical & allied, BT → Bio confirmed; a branch token can now map to two families. ET still unknown (DQ-019).
- Removed the superseded v0.1 folder `placement-intel/` from the repo (its history stays in git; it never held raw data or personal data).
- `SI List 2024-25.xlsx` confirmed not an input.

## v0.2 — 6 Dec 2026 (audit and repair)

### Data handling
- Raw exports moved to `data/raw/original/` and never written to; SHA-256 manifest in `audit/source_manifest.csv` (DQ-001). The data-quality report re-checks the hashes on every run.
- Non-company rows (peer totals, "Off Campus") excluded through `data/reference/non_company_names.csv` and logged, not deleted (DQ-015).
- Exact duplicate peer rows flagged; their offers counted once (DQ-014).
- Every exception written to `out/dq/exceptions.csv` with file, sheet, row and action.
- Normalised datasets written to `out/datasets/` (MIT drives, internship, peer rows, company identity, company domains).

### Identity
- `data/aliases.csv` (v0.1) superseded → kept as `audit/superseded_aliases_v0.1.csv`.
- New `pi/domains.py`: company domains from website, contact e-mails, and logo URLs only when the domain matches the name (DQ-003).
- New `tools/review_aliases.py`: proposes SAME / DIFFERENT / UNRESOLVED with evidence; preserves human decisions; writes `data/reference/aliases.csv` (23 approved) and `alias_review.csv` (361 unresolved) (DQ-002, DQ-004).
- Name key: legal suffixes always stripped; descriptive ones kept when the rest is ≤ 3 characters ("L&T Technology Services" ≠ "L&T"); "India" stripped; display name prefers proper capitalisation (DQ-005).

### Parsing
- `parse_comp()` returns status, low/high/point, currency, period, components and prior-year values (DQ-006 to DQ-008).
- CTC 0 = not disclosed (policy switch); stipend-sized CTC excluded and listed in `out/dq/mit_salary_exceptions.csv`; CTC > 1 Cr flagged.
- Branch, role, offer-code and college mappings moved from code/config to `data/reference/*.csv` with a status per row; unknown tokens stay unknown (DQ-010, DQ-019, DQ-020).

### Sources
- Calling sheet: fill-down only with a matching e-mail domain; multi-number phone cells split; shared phones and unmatched calls logged with masked numbers (DQ-021, DQ-022).
- CRM: most advanced status per company and batch; repeats listed in `out/dq/crm_reconciliation.csv` (DQ-023).
- Peers: college names canonicalised (`colleges.csv`); season recorded per row; historical / no-season flags.

### Model and profiles
- Policy block in `config.yaml` (archived drives, competitions, CTC 0, current peer seasons, MIT complete batch).
- Peer demand weights current-season evidence 1.0, older or unknown 0.5.
- "Where we take a hit": MIT 2026 vs peer seasons 2025–2026, median of per-college shares, coverage thresholds (DQ-016, DQ-017).
- Neutral fill shrunk towards 0.5 (`prior_shrinkage_k: 30`) (DQ-025).
- Components stored at 4 dp, half-up rounding; dashboard uses the same tie-break → page and CSV agree exactly (DQ-026).
- Ranking weights unchanged.

### External data
- 31 researched facts for 10 companies with source, URL, period and verification state (`data/external/research_2026-12-06.csv`) (DQ-027).
- Fact schema adds `period`, `verification`, `note`; "not found / not researched / conflicting" kept as status, never as a value.

### Dashboard
- Hit tab: basis card, per-college counts, current-season missing list. Data health tab: build ID, identity review with filter, exceptions, peer coverage. Evidence drawer: domain, flags, verification and period on facts, peer season chips.

### Tooling and tests
- `tools/audit_sources.py`, `tools/validate.py` (28 checks), `tools/test_dashboard.py` (29 browser checks), `tools/dq_report.py`, `tests/test_parsers.py` (11 tests).
- Build ID = time + git revision + input hash, shown in the dashboard and `out/data_health.json`.
- Templates: MIT results (per company and batch), external facts, alumni evidence, peer-college rows.
