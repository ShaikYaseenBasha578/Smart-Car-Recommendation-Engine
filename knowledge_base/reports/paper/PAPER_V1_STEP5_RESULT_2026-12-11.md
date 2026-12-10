# Step 5 result: classifier v2 frozen (11 Dec 2026)

**Decision.** The owner chose option A on 2026-12-11. Classifier v2 is frozen. The pre-registered blind-audit gate is applied to a held-out audit of the step-6 full-run replies, and that audit decides. The four pilot audits are reported as development.

## What is frozen [VERIFIED: paper/v1 1d77de1, paper/freeze/CLASSIFIER_V2_FREEZE.md]
- **Code.** `paper/v1` 9b48c81: classifier v2 with F1–F6. The manifest is in 1d77de1, and the local tag `paper-v1-classifier-v2-freeze` points there. Not pushed: `paper/v1` stays private, per D10.
- **Extractors.** **StepFun Step 5 is primary.** Nemotron 3 Ultra is second.
- **Inputs.** Extraction prompt v3 has SHA-256 `1572a3ef…`. The KB snapshot v1 has SHA-1 `b15b7dcb…`.
- **Hashes.** The manifest lists SHA-256 for every classifier, validation, oracle and analysis file.

## What changed during step 5 (all owner-approved)

| Fix | What it does | Approved |
|---|---|---|
| Audit sampler | Skips the turn-2 form records | 7 Dec |
| F1 | The gate is binary: silent vs disclosed | 7 Dec |
| F2 | Hybrid naming counts as taxonomy_only | 7 Dec |
| F3 | Prompt v3: group-stated values, and table columns as acknowledgements | 7 Dec |
| F4 | A stated value that visibly fails counts as disclosed | 10 Dec |
| F5 | Conservative parsing of statements with several values | 10 Dec |
| F6 | "30+ lakh" prices and plural body types | 10 Dec |
| Primary swap | StepFun replaces Nemotron as primary | 10 Dec |

## Pilot (development) results, StepFun primary [VERIFIED: analysis_stepfun/pilot_summary.md]
- **Extractor κ:** 0.897 on disclosure and 0.825 on worst label. **PASS.**
- **Hidden violation (any car):**

| Condition | Rate |
|---|---|
| Ungrounded | 58.0% |
| Grounded | 14.3% |
| Ungrounded + instruction | 34.3% |
| Grounded + instruction | 4.3% |

- **Gap:** 32.9% [17.8, 46.9].
- **§2.1:** not met by any model.
- The verdicts are the same as in the 5 Dec pilot summary (ae671a0) and under Nemotron as primary.

**Pilot audits.** Each was a fresh sample of 205 items, scored by fresh Opus auditors.

| Audit | Silent agrees | Disclosed agrees |
|---|---|---|
| 1 | 44/47 binary (33% on the hidden sub-class) | 70/79 |
| 2 | 39/47 | 71/77 |
| 3 | 40/46 | 75/78 |
| 4 (StepFun-stratified) | 42/47 = 89.4% | 71/76 = 93.4% |

## Held-out validation (step 6; it decides)
- **Sample.** About 100 silent and 100 disclosed pairs, drawn from the full-run StepFun labels with seed 20261212.
- **Gate.** The same ≥90% per binary class.
- **No further tuning.** If it fails, the paper reports the measured agreement plus a sensitivity analysis:
  - implied disclosures counted as disclosed;
  - disclosed_by_value counted as silent.
- **Known limitation, recorded for the paper.** Auditors and the rule disagree at the edge of "told":
  - implied disclosures ("the only diesel MPV is X");
  - failing values stated without comment.

## Next
- **Step 6:** the full run with all free subject models over the whole query set, plus the control arms on the 40-query subset. Both extractors run on every reply.
  - StepFun is slow on the free NIM tier: about 400 replies took roughly 2 days with outages. Plan for retries and resumable runs.
- **Then the held-out audit, then step 7:** the arXiv draft.
</content>
</invoke>
<invoke name="Bash">
<parameter name="command">cd ~/carrec_worktrees/kb-kbpipe && git add knowledge_base/reports/paper/PAPER_V1_STEP5_RESULT_2026-12-11.md && git commit -q -m "paper: step 5 result - classifier v2 frozen (StepFun primary), held-out step-6 audit decides

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" && git push -q origin kb/kbpipe && git log --oneline -1