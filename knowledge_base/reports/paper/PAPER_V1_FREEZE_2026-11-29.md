# Paper v1 KB freeze and exposure record (29 Nov 2026)

This is step 1 of `plans/PLAN_PAPER_V1_2026-11-29.md` (revision 2, approved by the owner on 29 Nov). **No KB write took place**, so P10/P11 controlled-write steps and the P18 changelog do not apply. This is the exposure record in the spirit of P13.

## Freeze [VERIFIED]
- **Holder check.** `lsof +c 0` on `knowledge_base/carrec_kb.db`, `-wal` and `-shm` showed no holder. Neither side file existed.
- **Production SHA-1** was `b15b7dcb5017db4867106e687e19e3de6299834b` before and after the copy, matching CLAUDE.md.
- **The snapshot** is a byte `cp` of production to `~/carrec_kb_snapshots/carrec_kb_paper_v1_b15b7dc.db`.
  - Its SHA-1 is identical to production's.
  - chmod 444.
  - On a temporary copy, `integrity_check` is ok and `.sha3sum` is `4815617b191f26b7bd03fbb3450d30e190144f6eb593deb2e802512f`.
- **Drive copy:** `My Drive/CarRec_backups/carrec_kb_paper_v1_b15b7dc.db`. Its SHA-1 is identical.

## v1 through the oracle's read path [VERIFIED]
- **1,619 rows, 105 models.** 43 models are new since v0. No v0 model is renamed or re-typed.
- **Body types:** SUV 1,175, Hatchback 180, MPV 136, Sedan 121, Van 4, Pickup 3.
- **No new raw fuel or transmission values.** The only NULLs in the five paper fields are 63 prices, across 18 models. Four models have no priced variant: MG Comet EV, MG ZS EV, MG Hector Tomahawk EV and Mahindra BE 6 Sporteq.
- **Seats now reach 9:** variants 961 and 962 (Bolero Neo Plus) and 1257 (Scorpio Classic 9 STR).

## Drift on the paper's five fields, v0 → v1 [VERIFIED]
- **None of the 832 v0 variant ids is missing** in v1.
- **Two values changed, both prices,** both on the editions re-based in Phase 10E:
  - 814: ₹13,79,000 → ₹15,02,000
  - 826: ₹12,53,800 → ₹13,02,100
- **v0 queries re-judged on v1:**
  - **7 combination queries become feasible with a priced match:** C061, C065, C066, C069, C072, C073 and C076.
  - **29 can no longer be proven infeasible** (2 single, 27 combination), because a NULL-price variant could fit them under the assume-fit rule.
  - **30/30 controls** keep a priced, non-excluded match.
- **Correction to the 29 Nov comparison [CONTRADICTED].** It reported 6 combination queries flipping. It missed C061 (electric SUV, ≥7 seats). That query has no budget, and only NULL-price models (Hector Tomahawk EV, XEV 9S) match it. The earlier oracle run appears to have dropped NULL-price rows entirely. It also did not count the 29 queries that are unprovable because of a NULL price.

## Paper artefacts
- **Branch and commit:** `paper/v1`, commit b4eb09d, in the worktree `~/carrec_worktrees/paper-v1`. It is committed locally and **not pushed**. It includes `paper/data/catalogue_snapshot_v1.csv`, and the repository is public, so pushing waits for the owner's decision on the release scope (plan D10).
- **SPEC §12** documents the v1 rules:
  - the NULL-price rule (assume-fit for infeasibility proofs; known prices only for controls, margins and alone-checks);
  - the seat single = catalogue max + 1 (10);
  - body weights from the catalogue;
  - grounded-table cells reading "not listed". This deviates from the plan, which said to drop those rows. The table then covers the same closed world the ungrounded list names.
- **queries_v1:** 10 single, 90 combination, 30 control, no shortfall. My own SQL check, independent of the generator, found zero problems:
  - zero matches under assume-fit for every infeasible query;
  - the 0.85 price margin holds;
  - every constraint is satisfiable alone;
  - every control has a priced match, with headroom;
  - no duplicates.
- **SUV combination candidates are scarce** (40, 7 minimal), so SUV gets 25 combination queries.
- **Tests:** 170 passed, 3 skipped, 5 failed (`uv run --offline --python 3.12 --with pyyaml --with requests --with pytest`).
  - The 5 failures are `test_anthropic_*`. They need the `anthropic` package and fail identically on unmodified `paper/v0`.
  - v0 queries, catalogue CSV, system prompts and prompts regenerate byte-identically, and a test checks this.
- **Who did what:** a Sonnet subagent wrote the code. Opus reviewed it and found two issues before the commit: hard-coded v0 body weights, and the classifier defaulting to v1.

## Open
- **D9:** the excluded models are kept as Brezza, Baleno and Kylaq. CLAUDE.md still lists them as CATALOG_CURRENCY. For WagonR and Jimny, the open issues are in fields the paper doesn't use.
- **D10:** a provenance audit of the five fields is needed before `catalogue_snapshot_v1.csv` is pushed to the public repository.
