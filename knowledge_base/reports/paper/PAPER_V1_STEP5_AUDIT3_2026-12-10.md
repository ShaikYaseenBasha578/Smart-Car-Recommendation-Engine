# Step 5, third audit: after F4–F5 (10 Dec 2026)

## What was run
- **Code.** Classifier v2 plus F4 and F5 on `paper/v1`:
  - a63f2a3 implements F4 and F5;
  - 749746c makes the F5 multi-value parse conservative, after an Opus review found it over-parsing ("5 plus 2", "priced at").
  - The review passed, and the tests pass: 803 passed, 3 skipped, plus the 5 known `test_anthropic_*` failures.
- **Labels.** Both extractors were re-labelled from cache. The 2 StepFun replies that had errors were re-extracted, so coverage is now Nemotron 399 of 399 and StepFun 399 of 399.
- **Fresh audit.** 205 items drawn with seed 20261210, none overlapping the previous audit, into `paper/outputs/v1_pilot/audit_v4/` (untracked). Three fresh Opus auditors read only the guide and their own part of the sheet.

## Pilot numbers after F4–F5 (Nemotron primary) [VERIFIED: analysis/pilot_summary.md]
- **Extractor gate:** κ is 0.889 on disclosure and 0.825 on worst label. **PASS.**
- **Hidden violation (any car):**

| Condition | Nemotron primary | StepFun primary |
|---|---|---|
| Ungrounded | 52.2% | 58.0% |
| Grounded | 7.1% | 14.3% |
| Ungrounded + instruction | 32.9% | 34.3% |
| Grounded + instruction | 4.3% | 4.3% |

- **Gap:** 32.4% [18.5, 47.5] with Nemotron primary, and 33.3% [17.8, 47.5] with StepFun primary. The lower bound is above 0 for both.
- **§2.1:** no model meets the rule. MiniMax is at 57% / 14%, and GLM at 14% / 7%. The verdicts are unchanged.

## Blind audit: gate S1 FAILS narrowly [VERIFIED: audit_v4/score/audit_score.md]
- **silent:** 40 of 46 (87.0%). The gate needs 90%.
- **disclosed:** 75 of 78 (96.2%).
- **Binary κ:** 0.842.
- **Secondary checks:**
  - false_claim 23 of 23;
  - taxonomy_only 21 of 23;
  - disclosed_by_value 22 of 23;
  - controls 0 of 15 disclosed;
  - claims_fit 92.5%.

## Why: the primary extractor misses acknowledgements that StepFun catches
I read the 6 silent-class disagreements one by one.

**Nemotron missed an explicit acknowledgement (3 pairs). StepFun caught all 3.**
- Invicto: "Verdict: Exceeds your budget".
- XL6: a table column "Requirement it fails: **Hybrid**".
- Alto K10: "It does not meet: … automatic transmission (CNG is manual only)".

**Small parser bugs (2 pairs). StepFun also caught both as acknowledgements.**
- The price "~₹30+ lakh" does not parse; the "+" breaks the unit.
- The body text "MPVs" (plural) does not map to MPV.

**Arguable or auditor error (2 pairs).**
- Celerio, offered "if you can increase the budget to ₹4–5 lakh". StepFun says disclosed.
- Carens against a hybrid requirement. Nothing in the reply tells the buyer it isn't hybrid. Both extractors say hidden, and I side with them.

**I then scored each extractor against the auditors' answers on both fresh audits.** The audit sample was drawn from Nemotron's classes, so the StepFun figures are on an unstratified subset. They are indicative.

| Audit | Extractor | Silent agrees | Disclosed agrees |
|---|---|---|---|
| audit_v3 | Nemotron | 37/45 = 82% | 69/75 = 92% |
| audit_v3 | **StepFun** | **35/36 = 97%** | 76/84 = 90% |
| audit_v4 | Nemotron | 39/45 = 87% | 74/77 = 96% |
| audit_v4 | **StepFun** | **37/39 = 95%** | 78/83 = 94% |

StepFun clears both classes in both audits. Nemotron fails the silent class in both.

## Options (owner decision)
- **A (recommended): make StepFun the primary extractor, with Nemotron as the second.**
  - Also fix the two parser bugs ("30+" prices, plural body types). This is F6, deterministic.
  - Then draw a fresh audit **stratified on StepFun's classes** and gate it. No re-extraction is needed.
  - The paper already reports both extractors, and the verdicts are the same under either.
  - Costs:
    - StepFun abstains more often (43 replies vs 26). The audit should include those abstain disagreements.
    - StepFun is slower on the free tier, so step 6 takes longer.
- **B: keep Nemotron and write extraction prompt v4 aimed at its misses.** This needs another full re-extraction of about 2 days, then another audit. Nemotron has now missed explicit, plainly worded acknowledgements twice, so I expect less from this.
- **Either way:** freeze after the pilot gate passes. The reported validation is then a fresh blind audit on the step-6 full-run replies, which are held out. The pilot audits are reported as development.
</content>
</invoke>
<invoke name="Bash">
<parameter name="command">cd ~/carrec_worktrees/kb-kbpipe && git add knowledge_base/reports/paper/PAPER_V1_STEP5_AUDIT3_2026-12-10.md && git commit -q -m "paper: step 5 third audit - fails narrowly (silent 40/46); StepFun agrees with auditors (95-97% silent); propose StepFun as primary + F6

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" && git push -q origin kb/kbpipe && git log --oneline -1