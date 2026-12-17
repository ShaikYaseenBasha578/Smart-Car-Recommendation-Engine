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

## Step 3 (cited explanations), 30 Nov 2026
`eval/rag_eval.py --pace 6 --max-wait 1800 --queries paper_demo/rag/queries_step3.jsonl --cache ~/carrec_saved/demo_paper/rag_cache_step3.json --sheet-size 1000000 ...`, with `LLM_PARSER_PROVIDER=gemini` and `LLM_PARSER_MODEL=gemini-3.5-flash-lite`. The cache was seeded from `~/carrec_saved/rag_cache_2026-11-22.json` (4 hits). Then `paper_demo/rag/build_sheet.py --n-pass 100 --max-fail 50 --seed 1130` and `score_blind.py`.

| File | SHA-256 |
|---|---|
| `rag_eval_summary.json` | `823defe6d4d2bc164a04d95535b449a1ea32fa3df027b972a59dc256e6a295fe` |
| `rag_blind_score.json` | `f57e195205b296dbeba40c56328df619f96ab37523c94b93cfe2a14322033c85` |
| `rag_blind_table.csv` | `77768320cfb437783b7e2863157a2857bfd8aa5ab5297070ed9b7f7a3ed36997` |
| (local) `rag_cache_step3.json` | `5e72da2ed5fd951f3fb9e2589aa21c1012fdc67393ede63456fcb3423f03423f` |
| (local) `blind_sheet.csv` | `7ee8ea6402482f47b894255bcf95e22ab903e6dae25a217ebda93fee4b26a982` |
| (local) `blind_judgements.csv` | `085270ab94b9bbc45b21049a2010d23a3654c18e9af3f39c1bf9bc8a7c53285d` |

## Per-sentence gating replay (17 Dec 2026)
`env -u GEMINI_API_KEY .venv/bin/python paper_demo/rag/replay_gating.py --blind-dir ~/carrec_saved/demo_paper`: cache only (a copy of `rag_cache_step3.json` in a temp dir, original untouched, client raises on any call, 0 misses), no network, no .db file. Unpatched it reproduces 774 of 913 and every `per_query` row of `rag_eval_summary.json`. The 6 queries whose answer was invalid JSON (never cached) are forced to that recorded outcome. Then `check_car` is replaced by the gating code copied verbatim from main 0ac26fe (PRs #70, #72; SHA-256 of the copied text in the output).

| File | SHA-256 |
|---|---|
| `gating_replay.json` | `d3cf3cf32eb549e5123614256f2e7753ce3b33f22a1d4817244eee24455e1815` (counts only) |
