# Blind recount of the portal baselines (7 Dec 2026)

**Who:** a fresh Opus subagent that never saw `paper_demo/compare/`, `paper_demo/results/`, `eval/run_eval.py` or `services/`. It wrote its own counter from the written definitions of P1, P2 and P3, and read only `data/catalogue_v3/catalogue.csv` and the two query files.

**Sample:** 20 queries drawn with `random.Random(20261207)`:
- 5 "nothing fits" queries;
- 10 satisfiable queries in which P1 drops a requirement;
- 5 satisfiable queries without one.

The ids are the keys of `blind_recount_counts.json`.

**What was compared:** for each query and each of P1, P2 and P3, three counts: n_rows, silent_violation_rows and unknown_as_met_rows. The recount was checked against `compare.json` per_query, SHA-1 `cba30e4e5c691789ca6804e8fcc0896516e2012e`.

**Result:** 180 of 180 values match.

**Not recounted blind:**
- the CarRec rows C, A1 and A2, which need the engine;
- for those rows, the evidence is the tests in `test_compare.py` and the design checks in `compare.json` `consistency_checks`: C has 0 empty pages on satisfiable queries and 0 silent violations.
