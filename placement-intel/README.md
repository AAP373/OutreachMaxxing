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
| `data/raw/mit_drives/` | NeoPAT "recruitment drives" CSV exports, any batch | de-duplicated by Drive ID; multi-batch drives counted for each batch |
| `data/raw/mit_internship/` | internship outcome sheets (Company, Stipend, Branches, Duration, CGPA, Total Offers) | |
| `data/raw/mit_results/` | `company,batch,hires,rejected,converted,waitlisted,notes` | start from `out/mit_results_template.csv` |
| `data/raw/peers/` | peer-college workbook, one sheet per college | header row is found automatically; new sheets/colleges just work |
| `data/raw/outreach_db/` | the calling workbook (RAW_NUMBERS, CALL_LOG, …) | calls are matched to companies by phone number |
| `data/raw/crm/` | CRM leads export CSV | |
| `data/external/` | enrichment facts, long format: `company,field,value,source,fetched_at,url,confidence` | API results land in `api_cache.csv`; Fit-check exports go here too. **Any new field name is accepted.** |

## Rules the code follows
* **Nothing is guessed.** A CTC like "Not announced (last year 8–10 L)" stays as text; only clear numbers are parsed.
* **Nothing is dropped for missing data.** Each score component is 0–1 or *no data*. No data is filled with the median (or skipped — switch in `config.yaml` or live in the dashboard) and a **confidence** % shows how much of the score is real.
* **Company names are only merged when certain** (case/punctuation/legal suffixes/plurals). Look-alikes go to `out/review_queue.csv`; approve them in `data/aliases.csv`.
* Everything tunable is in `config.yaml`: batches, weights, peer-college weights, branch abbreviations, offer-code labels, refresh intervals.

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
