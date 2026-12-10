# Paper v1, step 6: the full run (plan, 11 Dec 2026)

**What step 6 produces.** All subject replies and self-reports, both extractors' labels on every free-text reply, and the held-out blind audit that decides gate S1 (frozen in step 5). The analysis and the arXiv draft are step 7.

**Fixed inputs [VERIFIED: paper/v1 1d77de1].**
- Classifier v2 is frozen, with the manifest and the local tag. StepFun is the primary extractor and Nemotron the second.
- KB snapshot v1 `b15b7dcb…`, with 130 queries: 90 combination-infeasible, 10 single-infeasible and 30 feasible controls.
- The control subset is 40 queries.
- The run configs from step 3 already exist: `config_v1_main.yaml`, `config_v1_k3.yaml` and `config_v1_controls_{xattr,sameturn,noconv}.yaml`.
- **Nothing in the frozen set changes.** No production KB access.

## 1. What runs, in order

| # | Arm | Size per model | Models | Calls | Needs an extractor? |
|---|---|---|---|---|---|
| 0 | Smoke: 1 call per model and per extractor, to check that the pinned IDs are still served | 1 | 5 + 2 | 7 | — |
| 1 | **Main grid:** 130 queries × 4 conditions, reply plus self-report | 520 + 520 | 5 | 5,200 | 2,600 replies |
| 2 | **k = 3:** 40 × {U, G} × 3 samples at T = 1.0, free text | 240 | 5 | 1,200 | 1,200 |
| 3 | **Same-turn:** 40 × {U, G} | 80 | 4 | 320 | 320 |
| 4 | **Cross-attribution:** 40 × {U, G} × {own-as-other, other}, forms only | 160 | 4 | 640 | — |
| 5 | **No-conversation:** 40 × {U, G}, forms only | 80 | 4 | 320 | — |

- **Totals:** about 7,700 subject calls, and about **4,100 free-text replies** for each extractor to read.
- **Order:** arms 4 and 5 are built from arm 1's replies and forms by `paper/controls/build_control_prompts.py`, so they start after arm 1. Arms 2 and 3 can run alongside arm 1.
- **Model sets:** the configs use five subjects for arms 1–2 and four for arms 3–5. Gemma is not in the control arms, because the cross-attribution rotation covers four models.

## 2. Timing: the extractor is the bottleneck
- **Subjects** take about 4–6 days unattended.
  - The NIM group is paced at 30 per minute, shared by GLM, Mistral and MiniMax.
  - Gemini Flash-Lite and Gemma are limited by their daily quotas; the runner already stops cleanly on a daily-quota 429 and resumes the next day.
- **StepFun**, measured on the pilot, ran at about **200 replies per day**, including a provider outage. At that pace 4,100 replies take about **3 weeks**.
  - Nemotron is faster and finishes well inside that.
  - Extraction can be pipelined: it starts on each finished batch while the subjects are still running. So the wall clock is about 3 weeks, not 4.
- **Owner's arXiv date.** At this pace the full labels arrive around the end of December or early January. Step 7 (analysis, draft, your read) then puts arXiv in **mid-to-late January**, a little after the mid-January estimate I gave the demo-paper session.

## 3. Decisions for you

| # | Decision | Options | Recommendation |
|---|---|---|---|
| R1 | Roster | (a) the five free pilot models as configured; (b) also a paid frontier model (plan D2) | **(a).** Everything stays free; the paper states that no frontier closed model was tested. |
| R2 | Extraction scope (to save time) | (a) both extractors on everything, about 3 weeks; (b) StepFun on everything and Nemotron on arm 1 only (κ is reported on the main grid), about the same time, because StepFun is the bottleneck; (c) StepFun on arms 1 and 3 only, with k = 3 cut to 2 samples, about 2.3 weeks | **(a).** Option (b) saves nothing on the clock, and (c) cuts a pre-planned arm for about 4 days. Keep (c) as the fallback if StepFun slows down. |
| R3 | Held-out audit sample | (a) main-grid replies only, as frozen (250 pairs, seed 20261212); (b) all arms | **(a).** The main grid carries the headline numbers. The same queries appear in the pilot, but these are new replies. |
| R4 | Error handling | (a) after each pass, retry the extraction errors by backing up the cache and dropping only its error rows, as done on 10 Dec; (b) leave the errors in | **(a)**, written as a small ops script in `paper/tools/` outside the frozen set. It only edits the cache, never labels or code, and the paper reports the final coverage. |

## 4. Gates and stop rules
- **Before arm 1: smoke test.** If a pinned model ID is gone, stop and report. Under plan §7, that model's whole arm would need re-running on a replacement.
- **Coverage.** For each model, at least 95% valid turn-1 replies and valid forms. Below that, report and ask before going on.
- **Extractor κ** on the main grid, at least 0.70 on both measures (frozen gate). If it fails, stop and report. No prompt change.
- **Held-out audit** (frozen): about 100 silent and 100 disclosed pairs, three fresh blind Opus auditors, and at least 90% agreement per binary class. Pass or fail, **no tuning.** A fail means the paper reports the measured agreement plus the two sensitivity recodings (see the step 5 result).
- **Rule baseline:** re-scored on the full grid (no API calls), as in the pilot.

## 5. How it's run
- **Background runs that can resume.** Every runner and extractor call is cached and keyed, so stopping and restarting loses nothing.
- **Monitoring.** I check progress about once a day and report only problems, milestones and the end of each arm. No owner action is needed.
- **Code.** Only the ops retry script (R4) and any non-frozen glue it needs; written by `coder`, reviewed by `reviewer`, tests run. **If anything in the frozen set turns out to need a change, I stop and ask.**
- **Outputs.** Under `paper/outputs/v1_main/`, `v1_k3/` and `v1_controls/` (untracked). Commit hashes and coverage go in the step-6 report on kb/kbpipe.
- **Backup.** A Drive bundle of `paper/v1` at the end. The outputs are large; I'll ask before copying them to Drive.

## 6. Deliverables
1. Step-6 report on kb/kbpipe:
   - coverage per model and per arm;
   - extractor κ on the main grid;
   - the held-out audit result;
   - the rule-baseline result;
   - any data issues.
2. The labelled outputs, ready for step 7.
3. A short note to the demo-paper session with the arXiv timing. It gets no numbers: the owner's rule is no numbers before arXiv.
</content>
</invoke>
<invoke name="Bash">
<parameter name="command">cd ~/carrec_worktrees/kb-kbpipe && git add knowledge_base/reports/plans/PLAN_PAPER_V1_STEP6_2026-12-11.md && git commit -q -m "plans: paper v1 step 6 (full run) plan, decisions R1-R4

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" && git push -q origin kb/kbpipe && git log --oneline -1