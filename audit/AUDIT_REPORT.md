# Audit report — Company Outreach Pipeline

Audit and repair of v0.1 (built 5 Dec 2026, git `f864e3f`) carried out 6 Dec 2026.
Result: build `8ace77b` and later, all changes in git history, every issue in `audit/issue_register.csv`.

**How to read this report.** Section 1 says what was done; section 2 lists what was found and what happened to
each finding; section 3 validates the ranking; section 4 lists what was *not* done and why. Nothing in this
report is a plan presented as finished work: each item is labelled FIXED-VALIDATED, MITIGATED or OPEN.

## 1. Scope and method

| Step | What was done | Evidence |
|---|---|---|
| Inventory | Every source file hashed, its sheets, rows and columns profiled | `audit/source_manifest.csv`, `audit/source_profile.md` |
| Baseline | v0.1 outputs frozen before any change | `audit/baseline/`, git commit `f864e3f` |
| Code audit | Each reader, parser, scoring function and dashboard calculation read against the Master Plan | findings below |
| Repair | Fixes made in code and reference tables; originals never edited | git diff `f864e3f..HEAD`, `audit/CHANGELOG.md` |
| External research | 31 facts on the top 10 companies, each with source, URL, period, verification | `data/external/research_2026-12-06.csv` |
| Validation | 28 independent recomputation checks; 11 parser unit tests; 29 browser tests on the dashboard | `out/dq/validation_checks.csv`, `tests/`, `out/dq/dashboard_tests.json` |

## 2. Findings and actions

32 issues: **15 fixed and validated, 7 mitigated (handled safely, needs source-owner confirmation), 10 open
waiting for placement-office input.** Full list with evidence: `audit/issue_register.csv`. The ones that changed results:

**Identity (DQ-002 to DQ-005).** v0.1 merged names by look-alike rules. The CRM and NeoPAT "logo URLs" turned out to
be placeholders shared by unrelated companies (e.g. the same `ti.com` / `ge.com` logo on many firms), so a naive
domain match would have produced about 200 wrong merges. Now: a company domain is accepted from a website, a
work e-mail used by two or more contacts, or a logo URL only when its domain matches the company name. Two names
merge only when they share such a domain *and* differ only by role/location words, or are near-identical.
23 merges are approved, each with its evidence (`data/reference/aliases.csv`); 361 pairs are left separate for a
human decision (`data/reference/alias_review.csv`, also in the dashboard's Data health tab).

**Salary (DQ-006 to DQ-009).** 36 MIT drives have a monthly-stipend-sized number in the CTC column; CTC 0 meant
"not disclosed"; peer CTC text mixed ranges, UG/PG alternatives, prior-year figures and foreign currency. Now every
amount is parsed into a structure (status, low/high/point, currency, period, components, prior year) and anything
unclear stays as text. Stipend-sized CTCs are excluded and sent to the export owner
(`out/dq/mit_salary_exceptions.csv`), not silently moved.

**Like-for-like comparison (DQ-016 to DQ-018).** v0.1 pooled every peer row from every season against MIT. BITS Goa
is mostly 2024 data; BITS Pilani and IIIT Bangalore have no season at all; SRM alone contributes 950 rows. Now
"where we take a hit" compares MIT's complete 2026 season with peer seasons 2025–2026 only, uses the median of
per-college shares, and needs ≥ 60% field coverage and ≥ 20 companies per college. The role comparison is
honest but thin: only CBIT and Thapar qualify (DQ-018).

**Calling sheet (DQ-021, DQ-022).** Contacts below a company block were filled down even when their e-mail domain
belonged to another firm. Fill-down now requires a matching domain; conflicts stay blank. Calls matched to a
company: 1,184 → 1,234 of 1,255.

**Scoring (DQ-025, DQ-026).** A component known for one company (active hiring) had its "neutral" fill set to that
one company's value — full marks for everyone. The fill is now shrunk towards 0.5. The dashboard and Python
rounded differently (19 scores off by 0.1, 282 ranks shifted); they now agree exactly.

## 3. Ranking validation

The eight components and their weights (peer demand 20, compensation 20, MIT gap 15, volume 10, active hiring 10,
warmth 10, growth 5, fit 10) were **not changed**. Each was recomputed independently from the outputs
(`tools/validate.py`): all 28 checks pass. Detail, top 25 against v0.1 and the re-approach diff:
`audit/ranking_validation.md`.

What the ranking can and cannot tell you today:

| Component | Coverage | Read it as |
|---|---|---|
| Peer demand | 67% | reliable — counts peer colleges, older seasons at half weight |
| MIT gap | 72% | reliable — from NeoPAT exports |
| Compensation | 52% | reliable where present; stipend-in-CTC values excluded |
| Fit | 49% | branch/role match; unknown branch tokens not guessed |
| Warmth | 42% | calls + CRM only; no alumni data yet |
| Volume | 31% | known offers only |
| Active hiring | < 1% | researched for 10 companies; APIs not run |
| Growth | < 1% | researched for 10 companies |

Re-approach list (came for 2026, no 2027 drive yet): 143 in v0.1 → 127 now. The difference is role-variant names
that are now one company (e.g. eight "Amazon …" drive names, "Cisco PPO") and four companies newly added because
their names now match across files. Every change is listed in `audit/ranking_validation.md`.

## 4. Not done, and why

| Item | Why not | What is ready instead |
|---|---|---|
| API enrichment (JSearch, SerpAPI, PhantomBuster, funding RSS) | No API keys in this environment. **Not tested.** | Code in `pi/enrich/`, keys go in `.env` |
| External research beyond 10 companies | Done by hand from official sources; the rest are marked "not researched", never filled | `templates/external_facts_template.csv` |
| Alumni evidence | Needs a permitted source (alumni office, LinkedIn export the user owns); scraping profiles is not allowed | `templates/alumni_evidence_template.csv` |
| New peer-college data | Needs sheets from the peer colleges or their published reports | `templates/peer_college_rows_template.csv` |
| MIT outcomes (applied → hires) | Internal data the files do not contain | `out/mit_results_template.csv` |
| 361 identity decisions, offer codes, branch tokens, policies | Need the placement office | `audit/OPEN_QUESTIONS.md` |
