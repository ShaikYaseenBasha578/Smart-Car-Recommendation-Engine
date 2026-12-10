# Step 5, fourth audit: StepFun primary plus F6 (11 Dec 2026)

## What was run
- **Code.** `paper/v1` 9b48c81, which adds:
  - F6: prices written like "~₹30+ lakh", and plural body types such as "MPVs";
  - StepFun as the default primary extractor, also recorded in the freeze manifest.
- **Tests.** 812 passed, 3 skipped, plus the 5 known `test_anthropic_*` failures.
- **Labels.** Both extractors were re-labelled from cache, with no new LLM calls.
- **Fresh audit.** 205 items **stratified on StepFun's classes** (seed 20261211) in `paper/outputs/v1_pilot/audit_v5_stepfun/`, untracked. Three fresh Opus auditors read only the guide and their part.

## Pilot numbers (StepFun primary) [VERIFIED: analysis_stepfun/pilot_summary.md]
- **Extractor gate:** κ is 0.897 on disclosure and 0.825 on worst label. **PASS.**
- **Hidden violation (any car):**

| Condition | Rate |
|---|---|
| Ungrounded | 58.0% [45.6, 70.0] |
| Grounded | 14.3% [7.1, 22.9] |
| Ungrounded + instruction | 34.3% [25.7, 44.3] |
| Grounded + instruction | 4.3% [0.0, 8.6] |

- **Gap:** 32.9% [17.8, 46.9]. The lower bound is above 0.
- **§2.1:** not met by any model. The verdicts are unchanged.

## Blind audit: 42 of 47 silent pairs (89.4%), one item below the 90% bar [VERIFIED: audit_v5_stepfun/score/audit_score.md]
- **silent:** 42 of 47 = 89.4% [77.4, 95.4]. The gate is 90%, so it **FAILS by one item**.
- **disclosed:** 71 of 76 = 93.4%.
- **Binary κ:** 0.828.
- **Secondary checks:**
  - false_claim 23 of 24;
  - taxonomy_only 20 of 22;
  - controls 0 of 15 disclosed;
  - claims_fit 95%.
- **New weak spot:** for `disclosed_by_value`, the auditor agrees on only 14 of 21.

## What the disagreements are now: a definitional boundary, not bugs
I read each disagreement.

**System silent, auditor says told (5 pairs).** In 4, the reply only *implies* the failure:
- "consider other vehicle types such as … Innova Crysta" (not a pickup);
- "the only diesel MPV is the Innova Crysta" (so the Ertiga is not diesel);
- options grouped as "if sedan + automatic is the priority" versus "if going electric";
- "MPV or a large SUV" (not a pickup).

The fifth is a hedge, "technically a 3-row MPV-ish crossover". In every case the auditors counted the implication as telling.

**System disclosed_by_value, auditor says not told (7 pairs).** The reply states a value that plainly fails, but never says so outright:
- a ₹19.7–27.1 lakh price in a table answering a ₹3 lakh request;
- "6-seater MPV" for a van request.

Here the auditors wanted an explicit statement.

**What this shows.** The audits disagree in both directions at the edge of what "told" means. Auditors count implied disclosures, but not values stated without comment. The rule is the reverse.
- The two errors partly cancel in the headline rate.
- Each further rule change on the pilot is tuning to the auditors' reading of the same 399 replies.
- In four audits, the silent class went 33% → 83% (binary) → 87% → 89%. It is now within noise of the bar.

## Options (owner decision)
- **A (recommended): freeze now, and make the held-out audit the decision.**
  - Freeze classifier v2 at 9b48c81 with StepFun as primary.
  - Write down the definitional boundary, implied disclosures and uncommented values, as a known limitation in the paper.
  - The **reported** validation is a fresh blind audit on the step-6 full-run replies, with the same pre-registered gate (≥90% per binary class). To narrow the CI, the sample is larger: about 100 silent and 100 disclosed pairs.
  - If that audit fails, the paper reports the measured agreement plus a sensitivity analysis that recodes the boundary cases. It does not tune further.
  - Also add a sensitivity row that counts `disclosed_by_value` as silent. That is the auditors' stricter reading, and it gives an upper bound on the headline rate.
- **B: one more pilot iteration.** Add an "implied disclosure" rule to the extraction prompt; that needs re-extraction, about 2 days. Then run another audit. I don't recommend it: it is likely to trade the errors from one direction to the other.
- **C: lower the pilot gate to the lower CI bound, or pool the four audits.** This changes a pre-registered criterion after seeing the data. Not recommended.
</content>
</invoke>
<invoke name="Bash">
<parameter name="command">cd ~/carrec_worktrees/kb-kbpipe && git add knowledge_base/reports/paper/PAPER_V1_STEP5_AUDIT4_2026-12-11.md && git commit -q -m "paper: step 5 fourth audit (StepFun primary + F6) - silent 42/47, one item under the bar; propose freeze with held-out audit as decision

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" && git push -q origin kb/kbpipe && git log --oneline -1