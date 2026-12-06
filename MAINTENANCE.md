# Maintaining the pipeline

## Every refresh (about 5 minutes)
1. Put new exports in `data/raw/original/<source>/` next to the old ones. Never edit a file that is already there; add the new one with a dated name.
2. Run `python tools/audit_sources.py`: it adds the new file to `audit/source_manifest.csv` (hash, size, sheets, rows) and keeps what you typed before. Fill in `owner` and `replaces_or_supplements` for the new line.
3. Run, in this order:
   ```
   python run.py build
   python tools/validate.py          # must say "0 failed"
   python -m pytest -q tests
   python tools/test_dashboard.py    # needs: pip install playwright && playwright install chromium
   python tools/dq_report.py
   ```
4. Read `out/dq_report.md`: the release gates, then any new exceptions.
5. Share `out/dashboard.html` inside the placement cell only (it contains HR names and call remarks).

## When a check fails
| Failure | Usual cause | Fix |
|---|---|---|
| score recomputed … does not match | code change in `pi/model.py` not mirrored in `tools/validate.py` or the dashboard's `scoreOf()` | make all three use the same rule |
| page scores ≠ master | same, in `pi/templates/dashboard.html` | same |
| no MIT CTC below 3 LPA | new export has stipend in the CTC column | nothing to fix in code; the row is already excluded — send `out/dq/mit_salary_exceptions.csv` to the export owner |
| alias has no evidence | someone typed into `aliases.csv` by hand | add the evidence and basis columns, or decide it in `alias_review.csv` instead |

## Reference tables (`data/reference/`)
All mappings live here, not in code. Each row has a `status`; only CONFIRMED rows should be treated as settled.
- `aliases.csv` — approved merges (alias → canonical) with evidence. Written by `tools/review_aliases.py`.
- `alias_review.csv` — look-alike pairs. Put SAME or DIFFERENT in `human_decision` and your name in `reviewer`, then run `python tools/review_aliases.py` and rebuild. Your decisions are kept on every rerun.
- `branch_map.csv`, `role_rules.csv`, `offer_codes.csv`, `colleges.csv`, `non_company_names.csv` — edit, rebuild, check the coverage tables in the report.

## Adding external facts
Add a CSV to `data/external/` in the format of `templates/external_facts_template.csv`. Rules:
- one fact per row with `source`, `url`, `fetched_at`, `period` and `verification` (verified / estimated / unknown / not found / not researched / not applicable);
- check the page is about the right company (domain, HQ) before recording;
- a job post is evidence of hiring at that date only; a funding round is not evidence of revenue growth;
- record "not found" rather than leaving a company out, so the dashboard can show that it was looked for.

## Changing weights or policy
Weights and policies are in `config.yaml`. Change them only for a stated reason, note the reason in `audit/CHANGELOG.md`, and compare `audit/ranking_validation.md` before and after. The dashboard sliders are for exploring; they do not change the files.

## Batch roll-over (each academic year)
In `config.yaml` → `batches`, move `current` and `previous` forward, set `policy.mit_complete_batch` to the last finished season and `policy.peer_current_seasons` to the matching peer seasons. Rebuild and check the "where we take a hit" basis card.

## API enrichment (not tested yet)
`python run.py enrich` calls the providers in `pi/enrich/` with keys from `.env`. These calls have **not** been run in this project yet. On the first real run, check `out/enrich_log.txt` and a sample of `data/external/api_cache.csv` by hand before trusting the hiring signal.
