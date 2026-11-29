# Demo paper, frozen eval: manifest (step 1)

These files are the only source of evaluation numbers for the demo paper. Plan: `PLAN_DEMO_STEP1_2_2026-11-30.md` (kb/kbpipe 9b37878).

## What was run
| Item | Value |
|---|---|
| Code commit | `9b1b8c09801b3994aff716ebb59c1975f8c0237b` (origin/main, PR #63, 27 Nov 2026) |
| Catalogue | `data/catalogue_v3/catalogue.csv`, SHA-256 `7fcf2ad366a17d0aff48cb6e34ee39ab2f176ef01d8da4d0af77ab417eb4d2c5` (equal to `catalogue_sha256` in `catalogue_meta.json`) |
| `data_as_of` | exported 2026-11-22; KB phase `kbpipe-ev_range_windsor_brochure_2026-11-22-review`; KB SHA-256 per meta `e7bd37cf…8538642`. The KB itself was not opened. |
| Review files | `data/assessments.csv` `4e5ee375…995c4d5c`; `data/owner_ratings.csv` `2c2ae6f6…995bc2`. Used by the ranking only; not released. |
| Query files | `eval/queries.jsonl` `a8bf934b…24d5122` (209); `eval/heldout_queries.jsonl` `6f1459e3…7f638` (120) |
| Python | 3.12.14, fresh `.venv` from `requirements.txt` + `requirements-api.txt` (pandas 2.2.2, numpy 1.26.4, Flask 3.0.3, scikit-learn 1.4.2) |
| Tests | `python -m pytest tests -q`: 1300 passed, 1 skipped. `pytest paper_demo/tests`: 14 passed |
| Mode | rules only: `LLM_PARSER` off, `RAG_EXPLAIN` unset, no network |

## Commands (repo root of the worktree)
```
.venv/bin/python eval/run_eval.py --check-labels
.venv/bin/python eval/run_eval.py --check-labels --queries eval/heldout_queries.jsonl
.venv/bin/python eval/run_eval.py --out paper_demo/results/demo_v1_main.json
.venv/bin/python eval/run_eval.py --queries eval/heldout_queries.jsonl --out paper_demo/results/demo_v1_heldout.json
.venv/bin/python paper_demo/analysis/recheck.py --results paper_demo/results/demo_v1_main.json paper_demo/results/demo_v1_heldout.json --out paper_demo/results/recheck.json
.venv/bin/python paper_demo/analysis/slices.py --results (same two) --out paper_demo/results/slices.json
.venv/bin/python paper_demo/analysis/relax_stats.py --results (same two) --out paper_demo/results/relax_stats.json
.venv/bin/python paper_demo/analysis/live_check.py --base-url https://carrec.onrender.com --n 50 --compare 20 --seed 1130 --pace 3 --out paper_demo/results/live_check.json
```

**Determinism:** each eval run was done twice. Both copies were byte-identical (same SHA-256), and the second copy was deleted.

## Files (SHA-256)
| File | SHA-256 |
|---|---|
| `demo_v1_main.json` | `73615c18e6a184e2b711df21c34f0bc71d7a0234e57f79d343b075eba4d842b7` |
| `demo_v1_heldout.json` | `9494b88b3b69678a93815c962f869069df5affe69f7c802d50aa7fdf12d0fe80` |
| `recheck.json` | `c7dff27ac87560d6235d42879d939cf58a9fef9c00adc32eaf7577c99c9e8c2b` |
| `slices.json` | `2431e2aeae80d0169433cbdc44a8a80eaa3238dcc2d8cdbafd05bc828eb229db` |
| `relax_stats.json` | `f90ec65eddd3813fec75de8bef47e17dd47c5434ddffa9ea8553360c9351598a` |
| `live_check.json` | `191997126d98ebee89294dfc061f73a68eacd3fba57c293923d07ba1f84c9962` (contains timings, so it is not reproducible byte for byte) |
| `run_log.txt` | the console output of the label checks and the eval runs (renamed from run.log, which `*.log` in .gitignore hides) |
