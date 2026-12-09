# Placement Intelligence — MIT Manipal outreach

Reads every placement source we have, merges them per company, and produces a
ranked, searchable outreach dashboard. It is **not a CRM** — the CRM stays the
place where calls and statuses are logged; this reads its export.

## Run it
```
pip install -r requirements.txt
python run.py build      # read data/ -> write out/dashboard.html (+ CSVs)
python run.py enrich     # fetch external data (needs keys in env; see .env.example)
python run.py all        # enrich, then build — what the weekly job runs
```
Open `out/dashboard.html` in any browser. No server needed.

## Where to drop files (any number, any time — the next build picks them up)
| Folder | What | Notes |
|---|---|---|
| `data/raw/original/mit_drives/` | NeoPAT "recruitment drives" CSV exports, any batch | de-duplicated by Drive ID; multi-batch drives counted for each batch |
| `data/raw/original/mit_internship/` | internship outcome sheets (Company, Stipend, Branches, Duration, CGPA, Total Offers) | |
| `data/raw/original/mit_results/` | applied, shortlisted, offers, hires, rejected, converted, waitlisted per company and batch | start from `out/mit_results_template.csv` |
| `data/raw/original/peers/` | peer-college workbook, one sheet per college | header row is found automatically; new sheets/colleges just work |
| `data/raw/original/peer_sources/` | newer peer sources in their own format (VIT tracker, Thapar export, BITS Goa screenshots, PICT web table) | `python tools/build_peer_updates.py` turns them into `data/raw/derived/peers/peer_updates.xlsx`; superseded sheets are listed in `data/reference/peer_sheets.csv` |
| `data/raw/original/outreach_db/` | the calling workbook (RAW_NUMBERS, CALL_LOG, …) | calls are matched to companies by phone number |
| `data/raw/original/crm/` | CRM leads export CSV | |
| `data/external/` | enrichment facts, long format: `company,field,value,source,fetched_at,url,confidence` | API results land in `api_cache.csv`; Fit-check exports go here too. **Any new field name is accepted.** |

## Rules the code follows
* **Nothing is guessed.** A CTC like "Not announced (last year 8–10 L)" stays as text; only clear numbers are parsed.
* **Nothing is dropped for missing data.** Each score component is 0–1 or *no data*. No data is filled with the median (or skipped — switch in `config.yaml` or live in the dashboard) and a **confidence** % shows how much of the score is real.
* **Company names are only merged with evidence** (a shared company domain plus names that differ only by role/location words). Look-alikes go to `data/reference/alias_review.csv` for a human decision; approved merges are in `data/reference/aliases.csv`.
* **Originals are never edited.** Files in `data/raw/original/` are read-only inputs; their hashes are in `audit/source_manifest.csv`.
* Settings (batches, weights, policies, refresh intervals) are in `config.yaml`; mappings (branches, roles, offer codes, colleges, aliases) are in `data/reference/`.

## Pay bar and reactivation
* `config.yaml` → `target_criteria` holds the placement cell's pay bar (CS 7 LPA+, core 5–6 LPA+, internship Rs 30k/month + 8 LPA). Each company gets a `pay_bar` label; ITES/MRC companies are labelled mass recruiters. Labels never change scores.
* `out/datasets/enrichment_targets.csv`: every company in rank order with search name, name variants, domain (+ confidence) and the API fields still missing — the input for `python run.py enrich`.
* `out/reactivate.csv`: companies whose only current-batch drives are archived or competitions. They count as visits but have not actually come yet.

## Checking a build
```
python tools/validate.py         # independent recomputation of the ranking (must be 0 failed)
python -m pytest -q tests
python tools/test_dashboard.py   # browser test of every tab; page figures = company_master.csv
python tools/dq_report.py        # out/dq_report.md with release gates
```
Audit trail: `audit/AUDIT_REPORT.md`, `audit/issue_register.csv`, `audit/CHANGELOG.md`, `audit/OPEN_QUESTIONS.md`. Upkeep: `MAINTENANCE.md`.

## Layout
```
run.py               entry point
config.yaml          all settings
pi/parse.py          conservative parsers (money, offers, years, branches, role families)
pi/companies.py      company identity + duplicate suggestions
pi/ingest.py         one reader per source
pi/external.py       long-format enrichment facts
pi/model.py          company master + ranking components
pi/profile.py        college profiles, "where we take a hit", re-approach lists
pi/dashboard.py      writes the HTML (template in pi/templates/)
pi/enrich/           JSearch, SerpAPI, PhantomBuster, funding RSS + scheduler logic
.github/workflows/   weekly refresh (keep the repo private)
```
