# Demo paper, steps 1–2: results (30 Nov 2026)

Every number below is [VERIFIED] against a file in this folder (see `MANIFEST.md`): the commit 9b1b8c0, the 1,556-variant catalogue exported 2026-11-22, rules only.

## Headline
- **No filter error.** Every non-relaxed car that breaks a stated requirement does so because the parser misread the query, never because the filter let it through: 0 such queries in main, 2 in held-out (`recheck.json`).
- **Every relaxed answer is labelled truthfully:** 11/11 in main, 9/9 in held-out (`demo_v1_*.json` → `summary.relaxed_responses`). Re-running each one reproduces its result exactly (`relax_stats.json`).
- **The live site runs this code.** 20 of 20 sampled queries gave identical top-8 models, relaxation messages and "Didn't use" terms, live and offline. `data_as_of` is identical (`live_check.json`).

## 1. Main table (for the paper's Table 1)
| Metric | Main (209) | Held-out (120) | Key |
|---|---|---|---|
| Non-relaxed queries answered with cars | 193 | 107 | `constraint_satisfaction.queries_with_cars` |
| ... no known violation | 193 (100%) | 105 (98.1%) | `queries_zero_violations` |
| ... every hard requirement verified | 182 (94.3%) | 91 (85.0%) | `verified_satisfaction` |
| Relaxed answers, truthfully labelled | 11/11 | 9/9 | `relaxed_responses` |
| "Nothing verified fits" queries | 15 | 11 | `empty_handling` |
| ... answered with a labelled relaxation | 11 | 8 | " |
| ... answered with blank-data cars, disclosed | 4 | 3 | " + `recheck.json` (a): disclosure check 7/7 pass |
| ... silent | 0 | 0 | " |
| False "nothing fits" on satisfiable queries | 0 | 0 | `false_empty_on_satisfiable_queries` |
| Parse micro P / R (hard fields) | 0.989 / 1.000 | 0.975 / 0.990 | `parse_accuracy` (tp/fp/fn 456/5/0; 393/10/4) |
| Paraphrase consistency (Jaccard@5, top-1, RBO@8) | 1.0 / 1.0 / 1.0 (10 groups) | 1.0 / 1.0 / 1.0 (5 groups) | all groups parsed to identical labels |
| Vague queries flagged "not personalised" | 10/10 | 5/5 | `vague_handling` |
| Unsupported brand named in the message | 5/5 | 4/5 | h-105 "Opel Corsa dikhao" treated as vague |
| Unknown-handling probe: known-lacking car newly above | 4 of 75 | 4 of 75 | `unknown_probe` (soft wishes only) |
| Shortlist agreement (40 hand-made, main only) | recall@8 0.740, MRR 0.789 | — | `shortlist_agreement` |

**The 2 held-out violations are parse errors.**
- h-030: "12 lakh ke aaspaas" was parsed as a maximum of 12 lakh.
- h-035: "petrol bachana hai" was parsed as petrol-or-hybrid.

**A third Hinglish parse error caused a relaxation rather than a violation.**
- h-084 "kia seltos jaisi koi aur gaadi batao, petrol wali" ("show me another car like the Kia Seltos, a petrol one") was parsed with an extra make = Kia.
- The app relaxed body type and showed two Kia MPVs, labelled truthfully against the parsed intent.
- Neither car breaks what the query actually asked for, but the answer is worse than it should be. The paper lists it among the parse limitations.

## 2. The label check flags 7 "nothing fits" labels; they are kept, and here is why
`--check-labels` reports these 7 queries: empty-04, -06, -08, -11 and h-092, -093, -094. It counts a row as "satisfying" when it has no **known** violation, so a car whose value is blank counts. Counted directly, every one of the 7 has **0 verified matches** and 2–26 blank-data rows. For example, "electric car with 900 km range" has 26 EVs whose range is blank, and none with a known range of 900 km or more.

So the labels are correct for "no car is *known* to fit". These are exactly the queries the app answers with blank-data cars and the "listed because the data is blank" disclosure. No label was edited. The paper defines this outcome and reports it as its own row. E5's runner rename should also give `--check-labels` this distinction.

## 3. Relaxation statistics (`relax_stats.json`)
| | Main (11 relaxed) | Held-out (9) |
|---|---|---|
| Constraints relaxed | 1 in 10 answers; 5 in 1 (empty-12, flagged `far`) | 1 in 8; 2 in 1 |
| Moves used | body 6, fuel 6, budget 1, transmission 1, budget dropped 1 | body 4, fuel 4, budget 1, camera_360 1 |
| Models shown (median) | 5 | 2 |
| A budget-only fallback would show (median models) | 44 | 33 |
| Dropping every constraint would show | 101 | 101 |
| Seats lowered | 0 | 0 |

**How to read this:**
- CarRec gives up the fewest requirements it can, usually one.
- It shows a handful of models, each carrying its violation chip.
- A plain "ignore everything but the budget" fallback would show 33–44 models with no labels.

Because these queries have no match by construction, every baseline car breaks a requirement. The paper reports the baselines as "unlabelled cars shown", not as an error rate.

## 4. Hinglish vs English (`slices.json`)
| | n | Answered, no violation | Verified | Parse P / R | Exact parse |
|---|---|---|---|---|---|
| Main, Hinglish | 34 | 34 | 34 | 1.000 / 1.000 | 1.000 |
| Main, plain English | 40 | 40 | 36 | 1.000 / 1.000 | 1.000 |
| Held-out, Hinglish | 28 | 26 of 28 | 24 | 0.978 / 0.978 | 0.929 |
| Held-out, plain English | 22 | 20 of 20 non-relaxed | 18 | 0.989 / 1.000 | 0.955 |

Both held-out violations are Hinglish queries (h-030, h-035). Hinglish is close to English on held-out and equal on main. The samples are small, and the paper says so.

## 5. Live site (`live_check.json`, 29 Nov 19:29 UTC, client on the owner's machine)
- **Cold start:** the first request timed out at 30 s, and the site answered after **37 s**.
- **Warm latency** over 50 `/predict` calls: **p50 1.10 s, p95 2.25 s**, max 13.6 s. 50/50 succeeded.
- **Live vs offline:** 20/20 identical. LLM parser off, cited explanations off (as on 29 Nov).

## 6. What changed since the 17 Nov files (so README and old plan numbers are superseded)
| | 17 Nov `audit_fix` | Now |
|---|---|---|
| Main: verified | 180 | 182 |
| Held-out: answered / no violation / verified | 106 / 104 / 94 | 107 / 105 / 91 |
| Held-out: relaxed / blank-data | 10 (9 of them "nothing fits") / 2 | 9 (8) / 3 |
| Main: recall@8 | 0.755 | 0.740 |

h-093 ("800 km EV under 15 lakh") moved from a relaxed answer to a disclosed blank-data answer.

## 7. Next
- **E5:** the tiny runner-label PR to `main`, for you to merge.
- **Step 3 (N5, the cited-explanation eval)** gets its own short plan.
- Then the related-work read and the screencast.
