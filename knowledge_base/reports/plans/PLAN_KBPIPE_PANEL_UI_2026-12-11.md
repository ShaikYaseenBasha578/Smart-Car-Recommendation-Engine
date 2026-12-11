# Plan: kbpipe control panel, UI redesign (2026-12-11)

Status: **approved by the owner 2026-12-11 ("Approve with O1")**. D1 yes, D2 (O1) yes, D3 not answered, so all of section 2 is built in one go.

Your review (2026-12-11): "the UI is very basic and not easy to read / use like if i have to show it to someone they wont get the essence of it."

## 1. What is wrong today

I checked the live panel during your look-only run `update_2026-12-11` (KB unchanged, b15b7dcb).

| # | Problem | What you see now |
|---|---|---|
| P1 | **No story.** Nothing says what the pipeline is for. The 13 stage titles use our jargon ("Saved Team-BHP pages", "golden files", "Project pages"), with no grouping or plain explanation. | Someone new sees a list of 13 rows and can't tell what goes in or what comes out. |
| P2 | **What matters most is below the fold.** The current activity ("Model 5 of 108 · Hyundai Alcazar") and the Stop button sit under all 13 rows. The running row itself shows only "running". | You have to scroll to find out what is happening. |
| P3 | **No overall progress or time.** There is no "stage 2 of 13", no elapsed time on the running stage and no estimate of the time left. | "Model 5 of 108" doesn't tell you whether that is 5 minutes or 2 hours. |
| P4 | **Stop is misleading.** "Stop requested" appears at once, but the stop waits for the whole stage to finish. Your run is still going: stage 2 must read all 108 models before it can stop. | It looks as if Stop didn't work. |
| P5 | **Mixed clocks.** Stage rows show local time (20:28), but the log shows UTC (14:58). | It is the same moment shown two ways. |
| P6 | **Results are machine sentences.** For example: "discovery: 4 model(s) found on both sites… other listings: discontinued candidate 1, not on sale 58…". | You can't pick out the numbers that matter. |
| P7 | **Safety is invisible.** Look-only vs write, and "KB not touched", show up only in the header hash `b15b7dcb`. | The most reassuring fact on the page is the hardest to see. |
| P8 | **History is noisy.** Each update shows up as 2–3 rows (`…`, `…_specs`, `…_reviews`), and nothing says what changed. | It's hard to answer "what did last week's run do?" |
| P9 | **The log is raw.** It shows JSON blobs such as `{"DISCONTINUED_CANDIDATE": 1, …}`. | It's noise to anyone but me. |

## 2. Direction

The page has two jobs:
- **explain** the pipeline to someone who has never seen it;
- **operate** it for you.

The top of the page explains; everything below operates. It stays one local page, in the same colours and fonts (the existing palette, light and dark), so nothing about the panel's security or behaviour changes.

### 2.1 Pipeline map (the "essence", always at the top)
- A horizontal map of the 13 stages grouped into **4 phases**, each with a one-line plain description:
  1. **Find**: preflight, new models and specs, brochures.
  2. **Enrich**: reviews, review text, saved pages.
  3. **Check and save**: audit, export.
  4. **Publish**: app checks, project pages, pull request, photos, report.
- Each stage shows small markers for what it touches: *reads websites*, *uses an AI model*, *writes the KB*, *pushes to GitHub*. A visitor sees at a glance where the risky steps are.
- The map lights up live: done, running (pulsing), stopped, failed, skipped.
- Clicking a stage scrolls to its detail.
- A "How it works" link opens a short explainer: sources → checks → KB → app, plus the safety gates (backup, one transaction, hash before and after). Use it when showing someone.

### 2.2 "Now" card (directly under the map)
- One plain sentence: *"Reading specs for new models and variants: model 5 of 108 (Hyundai Alcazar)."*
- A progress bar, **elapsed** time, and an **estimated time left** (from the speed so far; hidden until there are enough models to estimate from).
- A big **mode badge**:
  - **Look only: the KB will not be written**, in a calm colour;
  - **Writes the KB**, in an accent colour.
- The Stop button lives here.
- After Stop is pressed, the card says plainly: *"Stopping after this stage. Stage 2 still has about N models (~M min) to go."* It never just says "Stop requested".

### 2.3 Stage details
- One row per stage, but collapsed: title, plain description, status, time.
- A finished stage shows its **key numbers as small chips**, from the stage's stored `data`, for example:
  - *4 new models*
  - *41 blanks filled*
  - *0 values changed*
  - *3 variants added*

  The full sentence stays available behind "details".

### 2.4 Result view (when a run ends)
A readable summary card:
- what changed (counts), KB hash before → after (with "unchanged" spelled out);
- the PR link, the review file, warnings in plain words;
- for a halted run: why, and the Resume button.

### 2.5 History
- One row per update; its sub-runs are folded into it.
- Each row has a one-line outcome: *"Look only · stopped at stage 2 · KB unchanged"*, or *"Wrote 41 cells · PR #71"*.

### 2.6 Smaller fixes
- All times in local time, labelled (IST).
- The log hides raw JSON lines by default (behind a "show raw" toggle).
- The Start page says, for each preset, roughly how long it takes and whether it uses Claude allowance.

## 3. One behaviour option (needs your yes; it changes the runner, not only the page)

**O1: "Stop after this model".** Today the specs and reviews stages only stop when the whole stage ends, which can be an hour for 108 models (your run right now).

The option: let those two stages check the stop request between models. The half-finished stage is then marked *stopped* and re-runs from the start on Resume. Nothing is written mid-stage, because writes only happen at the gated end of a stage.

This is the cleanest fix for P4. It is a runner change, needs tests, and gets the reviewer's eye on safety. If you say no, the page just explains the wait honestly (2.2).

## 4. Process (same as the panel build)
1. Spec, written by me (Opus), using impeccable in Operate mode within the existing look.
2. `coder` (Sonnet) builds it. No Gemini, because this is under `knowledge_base/`.
3. Live check in the built-in browser on a **scratch copy** of the KB, light and dark, desktop width. Screenshots go in `knowledge_base/reports/kbpipe/panel_ui_2026-12-11/`.
4. Independent `reviewer` (Opus); any FAIL goes back to `coder`.
5. Commit on `kb/kbpipe`. No production KB writes and no runs on prod at any point.

**Not changing:** the server's security (local only, token, confirmation for write runs), the run lock, the stage logic (apart from O1, if approved), or the KB policy.

## 5. Open decisions for you
- **D1:** Approve the direction in §2?
- **D2:** O1 "stop after this model": yes or no?
- **D3:** Build all of §2 in one go, or the map, Now card and stop fix first, then results and history?

## Build result (2026-12-11)

**Built:**
- **Pipeline map:** 4 phases and 13 stages, each with a plain description and markers for what it touches. It lights up live. A "How it works" explainer opens from it.
- **"Now" card:** a plain sentence, a progress bar, "stage N of 13", elapsed time, the time left (once it can be estimated), a look-only/write badge, and the Stop button.
- **Stage rows** with number chips from stage data (look-only runs say "found / to change", not "filled / changed").
- **Result card** for finished and halted runs.
- **History:** one row per update.
- **Other fixes:** local times labelled IST; raw JSON hidden in the log; cost notes on the Start presets; a plain-language header.
- **O1:** the specs, review-scores and review-notes stages stop after the current model. Nothing from a stopped stage is staged or written. Its sub-run folder is kept as `<sub>_stopped_<UTC>`, and Resume re-runs the stage in a clean folder.

**Marker corrections from the code:**
- `saved`: uses AI and writes the KB.
- `audit`: reads websites and uses AI.
- `images`: touches nothing.

**Safety fix found by the review:**
- Resuming after a stop, a usage limit or a crash used to reuse cached verifier verdicts. A batch whose cells were all cached could then skip the accuracy gate.
- A cached verdict now counts only for the exact same value; otherwise the cell is checked again. Cached verdicts also count in the batch judgement.
- In the summary totals, a re-checked cell counts once, by its latest verdict.
- These changes make the gate stricter, never looser. They apply to `pipeline` and `audit`.

**Process:**
- The spec is `SPEC_KBPIPE_PANEL_UI_2026-12-11.md`. `coder` (Sonnet) built it.
- Main session (Opus) live check on a scratch KB copy. It found 6 issues, all fixed: duplicate outcome sentence, a clumsy halt sentence, no "of N" on reviews, the previous run's map shown while a new one starts, the "GMT+5:30" label, and History layout.
- `reviewer` (Opus) returned FAIL on the verifier cache, then PASS after the fix. The two low findings left after that were fixed by the main session: re-checked cells counted once in the totals, and the stopped stage now records the folder it was kept in.
- kbpipe tests: 285 passed (248 before).

**Live check:**
- On a scratch copy of the KB (SHA-1 b15b7dcb) with look-only runs:
  - the review-scores stage stopped after model 100 of 105, with the KB hash unchanged;
  - a full look-only run finished with "4 new models / 41 blanks / 3 variants" chips;
  - checked in dark and light themes, at 1280 px and 900 px.
- Screenshots are in `knowledge_base/reports/kbpipe/panel_ui_2026-12-11/` (taken before the last cosmetic fixes).

**Known limits:**
- The review stages ignore the model cap. This predates the redesign.
- The panel you have open (port 52099) still runs the old code. Close it and start `./bin/kbpipe panel` again to see the new one.
