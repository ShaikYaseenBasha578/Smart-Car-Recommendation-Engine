# Plan: demo paper, steps 1–2 (frozen offline eval + cheap measurements), 30 Nov 2026

**Status: a proposal for the owner. Nothing is built.** It carries out steps 1–2 of `PLAN_DEMO_PAPER_2026-11-29.md` (approved 30 Nov with E1–E9 as recommended). The two steps are bundled because both are offline or read-only measurements, so one approval covers them. Decisions F1–F3 are in §6.

**Rules:**
- No KB access of any kind: the app reads only its exported catalogue in git.
- No LLM or API calls. The only network traffic is about 70 public queries to the live site, the same as a visitor typing them.
- Sonnet subagents write the scripts. Opus reviews them and runs every test and measurement itself.
- Never run from the repo root; `pytest tests` only.

---

## 1. Setup
- New worktree `~/carrec_worktrees/paper-demo` on a new branch `paper/demo`, cut from `origin/main` 9b1b8c0 (27 Nov, PR #63). [VERIFIED: the current `origin/main` head.]
- **Is 9b1b8c0 what the live site runs?** Render deploys `main` on merge. The live `data_as_of` (exported 2026-11-22, phase `kbpipe-ev_range_windsor_brochure_2026-11-22-review`) matches `data/catalogue_v3/catalogue_meta.json` on 9b1b8c0 [VERIFIED]. That proves the catalogue matches, not the code. So the code is checked by measurement: 20 queries are run both offline at 9b1b8c0 and on the live site, and the top-8 model lists and the relaxation messages must be identical (§4, N3b). If they differ, stop and report. The paper then pins whatever commit the live site really runs.
- **Python:** a fresh `.venv` in the new worktree from `requirements.txt` + `requirements-api.txt` (Python 3.12, as CI uses). The `recsys-v3` venv is not reused, because that checkout is 34 files behind `main`.
- **Gate before any number:** `python -m pytest tests -q` in the worktree must pass. A failure stops the step and is reported, not fixed here.

## 2. N1: the frozen re-run (the paper's only source of eval numbers)
**Commands**, rules only (`--llm off`, `RAG_EXPLAIN` unset), default catalogue:
- `eval/run_eval.py --check-labels`. Every `expect_empty` label must still hold on the 1,556-variant catalogue. A label that fails is reported, and that query is left out of the over-constrained table with its count stated. Labels are not edited here.
- `eval/run_eval.py --out paper_demo/results/demo_v1_main.json` (209 queries).
- `eval/run_eval.py --queries eval/heldout_queries.jsonl --out paper_demo/results/demo_v1_heldout.json` (120 queries).
- The hard-query draft set (`draft: true`) is **not** run: it has not been approved.

**Determinism:** both runs are repeated, and the `summary` blocks must be byte-identical. The SHA-256 of each output file is recorded.

**Per-record recheck, in a small script:**
- every "cars_returned_unmarked" record must carry the "data is blank" disclosure message;
- every non-relaxed violation is listed with its parsed intent beside its label, so a parse error is told apart from a filter error.

A **filter error** (a car breaking a constraint the parser did get right) is a real bug. It stops the step, is reported, and any fix gets its own plan.

**Kept:** the results files, the run log, and `paper_demo/results/MANIFEST.md`, which lists the commit, `data_as_of`, the catalogue SHA-256, the command lines, the Python version and the file hashes.

## 3. N2 and N4: analyses from N1 (offline)
**N2, relaxation statistics** (`paper_demo/analysis/relax_stats.py`). For each relaxed query in both sets, the script calls `services.recsys.api.recommend` (as the runner does) and records:
- the moves used;
- the number of constraints relaxed out of the number stated;
- the cost;
- `far`, `cumulative` and `seats_relaxed`;
- the models returned;
- whether a single budget step was enough.

**Two counterfactual baselines**, each counted with `filter_candidates`:
- (a) "drop every non-budget constraint";
- (b) "drop everything".

Both report how many models a buyer would see, and how many of them break at least one stated requirement, against CarRec's relaxation. This shows that the relaxation is small, not only that it is named. The baselines are counted on the catalogue only, and the code is untouched.

**N4, the Hinglish slice** (`paper_demo/analysis/slices.py`), from the N1 records. For the `hinglish` category against `plain_english` (main: 34 vs 40; held-out: 28 vs 22 [VERIFIED counts]), it reports:
- constraint satisfaction;
- verified satisfaction;
- parse precision and recall, per query, from `label` vs `expect`.

Paraphrase groups are reported separately: each has one Hinglish wording, and their consistency is already in the summary. **The paper states the small n.**

## 4. N3: live latency and live = offline (public site, read-only)
- **N3a:** the first request after the site has been idle is timed until the first 200 (the cold start, observed once; Render's wake page is a 503). Then 50 queries drawn with a fixed seed from `eval/queries.jsonl` are sent to `POST /predict` one at a time, 3 s apart. The script reports p50 and p95 server round-trip, and the client location.
- **N3b:** 20 of those queries are compared with the offline run at 9b1b8c0: top-8 models, the relaxation message, and `ignored_terms`. All 20 must match.
- **Load:** about 70 requests over about 5 minutes, all public query text and no personal data. The free tier is not stressed.

## 5. Outputs and where they go
- **Branch `paper/demo` (pushed, no PR, never merged into `main`):**
  - `paper_demo/results/` (N1 files and the manifest);
  - `paper_demo/analysis/` (the three scripts, plus a short test for each on a tiny fixture);
  - `paper_demo/results/STEP1_2_RESULTS.md`, about 1 page, with every number tagged [VERIFIED] to a file and key.
- **`kb/kbpipe`:** this plan only.
- **Report to the owner:** the 1-page results note. If the re-run changes a headline (for example a new non-relaxed violation), it says so before anything else.

## 6. Decisions for the owner
| # | Decision | Recommendation |
|---|---|---|
| F1 | Approve steps 1–2 as above | yes |
| F2 | `paper/demo` is a branch only: pushed, no PR, never merged into `main` (paper files don't belong on the deployed branch). This corrects the parent plan's "via PR" for step 1 | yes |
| F3 | E5 (rename "cars_returned_unmarked" in `eval/run_eval.py`) is done **after** N1, as its own tiny PR to `main` that you merge. It renames output keys only; the paper's numbers come from N1 | yes, after N1 |

**Effort:** about half a day of agent time, plus about 10 minutes of live querying.

**Owner time:** this approval only.
