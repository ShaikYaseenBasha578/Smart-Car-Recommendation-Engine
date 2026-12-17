# Demo paper, step 3: cited-explanation eval (30 Nov 2026)

**Plan:** `PLAN_DEMO_STEP3_2026-11-30.md` (kb/kbpipe 3bfa451), approved 30 Nov. Code 9b1b8c0 plus the merged PR #64, which touched the eval runner only (the engine and checker are unchanged). The catalogue is the step 1 one.

**Setup:**
- `eval/rag_eval.py` with `RAG_EXPLAIN=on` and the rule parser;
- `gemini-3.5-flash-lite` (the app default), free tier, `--pace 6`, 20 s timeout;
- 140 queries (`paper_demo/rag/queries_step3.jsonl`): all 20 relaxed answers plus 120 drawn stratified from 284, seed 1130. Vague and unsupported-brand queries are excluded.

The plan said "19 relaxed"; it was a miscount, since 11 + 9 = 20.

All numbers are [VERIFIED] from `rag_eval_summary.json`, `rag_blind_score.json` and `rag_blind_table.csv`.

## 1. The run
| | Value |
|---|---|
| Calls | 136 live, 4 cache hits, 0 errors, no 429 |
| Tokens | about 708k in, 64k out |
| Cars shown | 913 |
| Cars whose cited text passed the checker | **774 (84.8%)** |
| ... excluding the 41 cars in 6 calls whose JSON was invalid (the model wrote nothing usable) | **774 / 872 (88.8%)** |
| Queries where every car passed | 107 / 140 |
| Latency (live calls) | p50 **1.97 s**, p95 **2.69 s**, max 3.75 s. 62 of 136 calls exceed 2 s, the production default |

**Failure reasons (cars):**

| Reason | Cars |
|---|---|
| invalid JSON | 41 |
| absence claim | 31 |
| number not in a cited fact | 20 |
| attribute not in the facts | 17 |
| query-only citation | 16 |
| safety claim without an NCAP fact | 12 |
| fit claim with an unmet requirement | 10 |
| comparison not in the facts | 8 |
| feature not cited | 4 |

**By stratum (cars passed / shown):**

| Stratum | Passed / shown | With invalid JSON excluded |
|---|---|---|
| Hinglish | 186 / 202 (92.1%) | 95.9% |
| Other | 545 / 632 (86.2%) | 90.8% |
| **Relaxed answers** | **43 / 79 (54.4%)** | 55.1% |

When the car breaks a stated requirement, the model often over-claims ("fits your request") or makes absence claims the facts don't support. Those cars fall back to the template explanation, which still shows the violation chips. So the buyer is never told something false; they just get the plainer text.

## 2. Blind faithfulness read
- **Who read it:** a fresh Opus subagent. It saw only the sheet (query, car, sentence, cited facts). It had no verdicts and no code, and it opened no other file.
- **Sample:** 150 sentences, 100 from checker-passed cars and 50 from blocked cars, shuffled with opaque ids.

| | n | Supported | Unsupported | Contradicted |
|---|---|---|---|---|
| Checker passed | 100 | **99** (Wilson 95%: 0.946–0.998) | 1 | **0** |
| Checker blocked | 50 | 43 | 6 | 1 |

**The one passed-but-unsupported sentence** is S031, a Hinglish query. It claimed the car fits a request that included cruise control, but no cited fact covers cruise control. It's a gap in the fit-claim rule, recorded as a limitation and not fixed here.

**Blocked sentences the reader found unsupported or contradicted:**
- 4 invented seat counts ("5 seats" with no seats fact), caught by number_not_in_cited;
- 1 inflated NCAP claim, caught by the safety rule;
- 2 fit claims, caught by the fit rule; one of them was the only contradiction ("electric is unknown" for a petrol car).

**On over-blocking.** 43 of the 50 blocked sentences were individually supported. That is not a per-sentence false-positive rate. The checker blocks the **whole car** when any one sentence fails, so the sound sentences of a blocked car are blocked too. The paper reports it as the cost of blocking per car.

## 3. Gate (fixed in the plan before the run)
| Condition | Result |
|---|---|
| The checker passes at least 85% of the cars the model wrote about | **88.8%: pass.** It is 84.8% if the invalid-JSON calls count as written about, so this is borderline under the stricter reading. |
| At least 95% of passed sentences are supported | **99%: pass** (CI lower bound 94.6%) |
| No contradicted passed sentence | **0: pass** |
| p95 latency within a timeout you accept | **p95 2.7 s, max 3.75 s.** The 2 s default would drop about 46% of calls to the template. This needs your G4 decision |

**Recommendation for E4/G4:** switch cited explanations on live with `RAG_EXPLAIN_TIMEOUT=4`; on this run that covers every call.

**What it needs from you,** in the Render dashboard: `RAG_EXPLAIN=on`, `RAG_EXPLAIN_TIMEOUT=4`, and `GEMINI_API_KEY`. Agents never handle keys.

**Cost and limits:**
- The daily cap (`LLM_PARSER_DAILY_CAP`, default 400) bounds usage.
- The quota for this model is likely separate from the research paper's model (unverified).
- A request waits up to 4 s more when the model is slow. Showing the template first and swapping in the cited text would avoid the wait, but that is a UI change and would need its own plan.

## 4. Files
**On `paper/demo`:**
- `rag_eval_summary.json`: aggregates, ids and reason codes only, with no model text;
- `rag_blind_score.json`;
- `rag_blind_table.csv`: id, reader judgement, checker verdict, reason codes and stratum, with no text.

**Kept local in `~/carrec_saved/demo_paper/`, not pushed** (they contain the model's sentences and the cited facts, some of which quote reviews):
- the answer cache: `rag_cache_step3.json`, SHA-256 `5e72da2e…`;
- the full and blind sheets: `blind_sheet.csv`, `7ee8ea64…`;
- the key;
- the judgements: `blind_judgements.csv`, `085270ab…`;
- the run log.

## 5. Live switch (30 Nov 2026)
You set `RAG_EXPLAIN=on`, `RAG_EXPLAIN_TIMEOUT=4` and `GEMINI_API_KEY` in Render and redeployed. Code unchanged.

**Check:** 6 public queries [VERIFIED, `rag` block of the `/predict` response].
- "sunroof wali SUV 12 lakh ke andar": 8 of 8 cars cited, 1.4 s.
- "petrol hatchback under 7 lakh with 6 airbags": 9 of 9 cited, 3.1 s.
- "CNG car under 9 lakh for city": 7 of 8 cited, 3.9 s. One car was blocked by `safety_claim_without_ncap_fact`.
- The relaxed query "7 seater diesel automatic under 8 lakh": 0 of 1 cited (`number_not_in_cited`, `absence_claim`). The template and the violation chip are shown, as designed.
- The first request after the redeploy timed out at 60 s while the service woke up. The second took 21 s.

So the paper's screenshots and video can show cited explanations from the live site.

## 6. Per-sentence gating replay (17 Dec 2026): a later version than the one evaluated above
Everything above is the evaluated version (all-or-nothing per car). Main later gained per-sentence gating (`RAG_SENTENCE_GATING=on`, live since 10 Dec; merge commit 0ac26fe, PRs #70 and #72). `paper_demo/rag/replay_gating.py` replays it on the same saved answers, cache only, with the gating code copied verbatim from that commit (a test checks the copy against `git show`). Output: `gating_replay.json` (counts only).

- **Check:** unpatched, the replay gives 774 of 913 and the same per-query rows as `rag_eval_summary.json`.
- **Forced queries:** the 6 queries whose answer was invalid JSON (h-036, h-059, h-095, h-118, neg-10, neg-23; 41 cars) were never cached because their call failed. Their recorded `invalid_json` outcome is forced in both runs, so they fail under gating too. Zero cache misses otherwise.
- **Result:** cars with cited text go from 774 to 830 of 913 (56 partial cars, each with exactly one dropped sentence). 22 cars fall back because a dropped sentence is a caveat; 20 cars have every sentence failing.
- **Blind overlap:** all 50 blocked-car sentences of the blind sheet match a model sentence exactly (query id, car id, text). 20 of them are newly kept by gating: 19 supported, 0 unsupported, 1 contradicted. The sample was not drawn for this question, so the share is not an estimate.
