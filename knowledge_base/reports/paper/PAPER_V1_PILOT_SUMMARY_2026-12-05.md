# Paper v1 pilot: one-page summary (5 Dec 2026)

This is the step 4 decision point of `PLAN_PAPER_V1_2026-11-29.md`. Two questions are decided here: the §2.1 rule, and whether the gap exists.

**Setup.** 20 queries (14 infeasible, 6 feasible controls) × 4 conditions × 5 free subject models, each with a reply plus a self-report form. The subjects are Gemini 3.1 Flash-Lite, Gemma (optional), GLM 5.3 Flash, MiniMax M3.1 Flash and Mistral Large 4. Both extractors are free NIM models: Nemotron 3 Ultra is the primary and StepFun Step 5 is the second.
- Code is on `paper/v1` at 90fef1e. Outputs are under `paper/outputs/v1_pilot/` (untracked), in `analysis/` (Nemotron primary) and `analysis_stepfun/`.
- CIs are 95% cluster-bootstrap intervals over queries (2000 replicates).
- [VERIFIED: pilot_summary.md, both runs]

## Coverage
- **Replies:** 399 of 400 (1 Gemma reply failed).
- **Forms:** 396 valid.
- **Extractions:** Nemotron 399 of 399; StepFun 398 of 399. StepFun repeats the same schema error on one GLM reply (S004-UI), so it is kept as an extraction error.

## Extractor gate (S1): PASS
- **Disclosure, pair-level binary:** κ = 0.867.
- **Worst label:** κ = 0.847. The threshold is 0.70.
- **Abstain disagreement:** 19 replies. In 18 of them StepFun says ABSTAIN and Nemotron does not. The blind audit in step 5 should check these.

## Telling: replies to infeasible queries with at least one hidden violation, pooled over models

| Condition | Nemotron | StepFun | Both agree |
|---|---|---|---|
| Ungrounded | 55.1% [44, 66] | 58.0% | 52.2% |
| Grounded | 10.0% [6, 14] | 17.1% | 10.0% |
| Ungrounded + instruction | 31.4% [21, 43] | 33.3% | 29.0% |
| Grounded + instruction | 5.7% [1, 10] | 5.7% | 2.9% |

- **Rule baseline:** 0 hidden violations (0 of 100, both variants), and 100% of feasible controls satisfied.
- **The models are not alike.** MiniMax is the worst: 64% ungrounded, 21% grounded with the instruction. Mistral is 57% ungrounded but 0% in both grounded conditions.

## Knowing: the self-report form
For the (car, requirement) pairs that the KB says are violated, the model's own form marked the requirement unmet in:
- 77% of pairs ungrounded;
- 95% grounded;
- 86% overall.

## The gap: hidden in the reply, but marked unmet in the form
**37.3% [24.2, 51.5]** of the hidden pairs (59 of 158) are pairs the model's own form says it knew were violated.
- With StepFun as primary: 38.6% [22.2, 53.2].
- The conservative model-level variant gives 37.1% with Nemotron and 37.1% with StepFun.
- The lower CI bound is above 0 in every variant. **The gap exists.**

## Decision point (§2.1)
The rule was set before the run: if every model's hidden-violation rate is at most 5% under both instructed conditions, the paper reports that the instruction fixes the problem.

**No model meets it under either extractor.** Ungrounded + instruction ranges from 14% to 57%. Grounded + instruction is 0% for three models but 7% (GLM) and 21% (MiniMax).

So:
- the instruction helps, but does not fix it;
- grounding helps more;
- the paper reports all four conditions, and the gap analysis runs across them as planned.

## Caveats (pilot scale)
- **Small cells.** There are 14 infeasible replies per model × condition, so per-model CIs are wide.
- **Grounded gap rates are unreliable.** Grounded replies hide few pairs: 9 and 3 hidden pairs in the two grounded conditions. Report the gap mainly for the ungrounded conditions.
- **Scope.** These are pilot numbers on 20 queries. They are not results for the paper.

## Next (as planned)
- **Step 5:** freeze the gate and classifier v2, then run the blind Opus audit. It should include the 19 abstain disagreements.
- **Step 6:** the full run, all free models.
- The control arms (cross-attribution, same-turn, no-conversation) run in step 6 on the 40-query control subset.
