# Plan: demo paper, step 3 (cited-explanation eval, N5), 30 Nov 2026

**Status: a proposal for the owner. Nothing is built.** This carries out step 3 of `PLAN_DEMO_PAPER_2026-11-29.md`, decision E4: run N5, then decide whether to switch it on live. Decisions G1–G5 are in §6.

**Why it matters for the paper.** "Explanations cite the facts they rest on, and a checker blocks the rest" is one of the six claimed features. At present, the only evidence for it is a partial trial on 22 Nov [REPORTED-ONLY, `HANDOVER.md` 22 Nov addendum]:
- 113 live answers before the free quota ran out;
- the checker passed about 97% of the cars the model wrote about;
- a blind read of 50 sentences found 46 supported, 4 unsupported, 0 wrong.

The checker was tightened afterwards (PR #48), so those numbers no longer describe the code. Without a fresh run, the paper can only describe the checker as untested.

**Rules:**
- No KB access.
- One LLM call per query, on a free tier, paced and resumable.
- The engine and the checker are not changed.
- Sonnet writes any glue code. Opus runs everything and reviews it. The blind reader is a fresh Opus subagent; Haiku is never used.

---

## 1. What runs
`eval/rag_eval.py` (already on `main`) is run in the `paper-demo` worktree at 9b1b8c0, with `RAG_EXPLAIN=on` and the app's own default provider.

**Queries:** 120, stratified from the 329 (main + held-out) by category and by set, seed 1130. Two exclusions:
- **vague and unsupported-brand queries**, which have no personalised explanation;
- **the 19 relaxed answers.** They are kept apart and all run, because their explanations have to talk about a violation. The checker's "absence" and "fit" rules matter most there.

That is about 139 calls. All 329 would take about 3 days of quota (see §2).

**Timeout for the eval: 20 s** (`RAG_EXPLAIN_TIMEOUT=20`). The checker is measured on what the model writes. The 2 s production default would turn most calls into a template fallback, which measures the timeout instead. Latency (p50 / p95 / max) is reported separately, and it feeds the live decision (G4).

**Resumable:** `--cache` after every live call, `--pace 6`.

**Seed cache:** the saved 22 Nov cache (`~/carrec_saved/rag_cache_2026-11-22.json`, 109 answers) is copied in. Its keys include the prompt version and a hash of the facts, so a hit is the same input. Cache hits and live calls are counted separately, and the paper reports both.

## 2. Quota and the research paper
- The research paper's step runs use the same `GEMINI_API_KEY`. Its subject model is Gemini 3.1 Flash-Lite; the app defaults to `gemini-3.5-flash-lite`. AI Studio free quotas are probably per model [unverified], but a clash would cost the research paper time.
- **So before the first live call,** I send one message to the research-paper session asking which days it uses Gemini, and schedule around them. The demo run is small (about 139 calls, roughly one free-tier day).
- If the quota runs out mid-run, the run stops and resumes the next day. Nothing is retried in a tight loop (`--max-wait 1800`).
- **The fallback provider is not used** unless you choose it (G2). A different model would measure a different system from the one the site would run.

## 3. Blind faithfulness read (precision of the checker)
- `rag_eval.py --sheet/--key` writes a shuffled sheet: opaque id, query, car, sentence, and the cited facts' text. The key (verdict, reasons) is kept apart.
- **Sample:** 100 sentences from cars that passed the checker, plus every sentence from cars that failed (up to 50), mixed. The reader cannot tell them apart.
- **Reader:** a fresh Opus subagent. It sees only the sheet and one question per sentence: is every claim supported by the cited facts? The answers are supported / unsupported / contradicted, plus a one-line reason. It never sees the key, the checker code or this plan.
- **Scoring is done by me afterwards, from the key:**
  - precision of the gate: the share of passed sentences that are supported;
  - over-blocking: the share of failed sentences the reader judged supported;
  - per-rule failure counts.

## 4. Gate, fixed before the run (for E4)
The live switch is recommended only if **all** of these hold:
- the checker passes at least 85% of the cars the model wrote about;
- at least 95% of passed sentences are judged supported, and **none** is contradicted;
- p95 latency is within a timeout you accept (G4).

Otherwise the paper reports the numbers, and the live site keeps template explanations, which the paper states.

## 5. Outputs
- **Branch `paper/demo`:**
  - `paper_demo/results/rag_eval_summary.json` (aggregates: pass rates, reasons, latency, counts; no raw text);
  - the scored blind-read table (opaque id, verdict, checker verdict, reason category);
  - `STEP3_RESULTS.md`;
  - the manifest updated.
- **Kept local** in `~/carrec_saved/demo_paper/`, not pushed: the raw answer cache, the sheet and the key. They contain the model's sentences and the cited facts, and some facts quote expert reviews and owner themes. Release scope (E9) excludes the review layer, and `paper/demo` is a public branch.

## 6. Decisions for the owner
| # | Decision | Recommendation |
|---|---|---|
| G1 | Approve step 3 as above | yes |
| G2 | Provider: the app's default Gemini Flash-Lite on your existing key; no other provider unless the Gemini quota is unusable for more than 3 days | yes |
| G3 | Size: 120 stratified queries + the 19 relaxed ones (about 139 calls), not all 329 | yes |
| G4 | Live timeout. The decision is made after the results, from the measured p95. On 22 Nov p95 was 6.2 s [REPORTED-ONLY]; a timeout that long would make a buyer wait. One option: show the template at once and the cited text when it arrives (a UI change, which would need its own plan) | decide after the results |
| G5 | Raw answers, the sheet and the key stay local; only aggregates are pushed | yes |

**Effort:** about 1 hour of setup, then 1 day of unattended run time, then about 1 hour for the blind read and scoring.

**Owner time:** this approval, then the G4 decision with the results.
