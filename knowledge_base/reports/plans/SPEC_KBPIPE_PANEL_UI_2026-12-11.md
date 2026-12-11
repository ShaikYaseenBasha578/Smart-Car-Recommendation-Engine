# Spec: kbpipe panel UI redesign and "stop after this model" (O1)

**Plan:** `PLAN_KBPIPE_PANEL_UI_2026-12-11.md`. The owner approved it on 2026-12-11, including O1. Read it first, especially §1 (problems P1 to P9) and §2.

**Worktree:** `~/carrec_worktrees/kb-kbpipe`, branch `kb/kbpipe`.

**Builder:** `coder` (Sonnet). No Gemini or agy: this work sits under the KB rules.

## Hard constraints
- **Do not touch production.**
  - Never open, copy into or run anything against `~/Car_recommender_app/Flask Based App with Used Cars Function/knowledge_base/carrec_kb.db`.
  - Never run `kbpipe update`, `kbpipe run` or `kbpipe panel` against the default config.
  - The owner's look-only run `update_2026-12-11` may still be going in `knowledge_base/runs/`, and the owner's panel runs on 127.0.0.1:52099. Leave both alone, together with `kbpipe.lock` and anything in `knowledge_base/runs/`.
- **Tests:** run only `.venv-kbpipe/bin/python -m pytest kbpipe/tests -q`, never from the repo root. All 248 existing tests must keep passing.
- **Do not commit.** Leave `scratch/temp_resolver*.py` alone.
- **Server security stays exactly as it is:**
  - 127.0.0.1 only, with the per-launch token;
  - Host and Origin checks;
  - the allow-listed spawn arguments;
  - the 428 confirmation for writing runs;
  - `/file` containment;
  - Content-Length checks.

  No new endpoint may start a process or take free-form arguments.
- **The page stays one self-contained inline page:** no CDN, no external fonts, no build step. Keep the existing palette tokens and light/dark themes; colour is not the problem.
- **Impeccable:** this is Operate mode inside the existing visual world. It is a refinement of structure and hierarchy, not a new brand. The rules:
  - no decorative gradients, glassmorphism or emoji;
  - icons are small inline SVGs;
  - honour `prefers-reduced-motion` for the pulse;
  - every control keeps an accessible name;
  - status is never shown by colour alone.

## Part A: O1, stop between models (runner)
1. Add a stop-check callable, for example `should_stop()`, that `update.py` gives to the specs stage (`pipeline.run`, via `update_stages.py:97`) and to `reviews.run` (the reviews and text stages, `update_stages.py:224`). It returns True when `<update dir>/STOP_REQUESTED` exists and is not stale, using the same staleness rule as today.
   - Default None, so CLI calls of `pipeline.run` and `reviews.run` behave exactly as before.
2. **Where to check:**
   - `pipeline._run`: before each model in the extract loop, and before each verify batch.
   - `reviews.run`: before each model.
   - Never after staging or the gates have started. Once `write.stage` is called, the stage runs to its end.
3. **On a stop:**
   - The run ends early with no staging and no write. Reuse the existing `R["stopped"]` path, with a text such as "stopped by you after model N of M".
   - The update marks that stage `stopped`, with halt `{"kind": "stopped_by_owner", "stage": <this stage>, "why": "stopped by you after model N of M"}`, and consumes the stop file exactly as today.
   - `--resume` re-runs that stage from its start. The 90-day "not re-read" cache keeps that cheap.
   - The KB hash must be unchanged.
4. **Write runs:** the same applies. A stop before `write.stage` means nothing is written, and the KB hash is unchanged.
5. **Tests:**
   - Specs stage stopped mid-loop (with fake models): stage stopped, no staging dir promoted, hash unchanged, resume re-runs it.
   - Reviews stage stopped mid-loop.
   - A stop file that appears after `write.stage` has started does not interrupt the write.
   - CLI default (`should_stop=None`) unchanged.
6. **README:** "Stop" now means: the specs, reviews and text stages stop after the current model; other stages stop at their end.

## Part B: page redesign (`kbpipe/panel.py`)
The order on the Progress tab, top to bottom:

**B1. Pipeline map** (plan §2.1).
- Show the 13 stages in 4 phases:
  - **Find:** 1–3;
  - **Enrich:** 4–6;
  - **Check and save:** 7–8;
  - **Publish:** 9–13.
- Each stage is a node with its number, short name, status icon and the touch markers.
- It fits a 1280 px wide window without horizontal scroll, and wraps cleanly to two rows at 900 px.
- Clicking a node scrolls to that stage's detail row.
- Put the stage information in one table in `panel.py`, `STAGE_INFO` (name → phase, short name, plain description, markers), and serve it in `/api/progress` or inline.
- Use these descriptions. **Check each marker against the code** (does the stage fetch, call an LLM, write the KB, push?) and correct any that are wrong, then list your corrections in your report.

| stage | short name | description | markers |
|---|---|---|---|
| preflight | Safety check | Checks the knowledge base is free, notes its fingerprint (SHA-1) and the disk space. | — |
| specs | New cars and specs | Compares the car sites with the knowledge base: new models and variants, prices and specs. An AI model double-checks changed numbers. | web, AI, writes KB |
| brochures | Brochures | Downloads official maker brochures for new models and models with many blanks, and reads their spec tables. | web, AI, writes KB |
| reviews | Review scores | Collects expert scores and owner ratings. | web, writes KB |
| text | Review notes | Turns review text into short notes and owner themes. | web, AI, writes KB |
| saved | Saved pages | Reads the Team-BHP pages you saved by hand; kbpipe never fetches Team-BHP. | writes KB |
| audit | Audit | Checks what changed against the KB rules and records it. | — |
| export | Export to app | Copies the updated catalogue and review files into the recommender app. | — |
| checks | App checks | Runs the app's tests and evaluation so nothing breaks. | — |
| pages | Project pages | Updates the project's pages with the new numbers. | — |
| pr | Pull request | Commits the app changes on a branch and opens a pull request for you to review. It is never merged automatically. | GitHub |
| images | Photos | Finds photo candidates for models that have none. | web |
| summary | Report | Writes the final report of the run. | — |

- **Marker legend:** one line under the map, with icon plus word.
- **"How it works" link:** opens a `<dialog>` with 4 short paragraphs:
  1. Where the data comes from: car sites, maker brochures, review sites, the pages you saved.
  2. How it is checked: two sites must agree, an AI double-checks, brochures win, then the audit.
  3. How the KB is protected: one run at a time, a backup first, one transaction, the hash checked before and after, look-only runs never write.
  4. What reaches the app: export, tests, a pull request that you review.

  Plain words, under 180 words in all.

**B2. "Now" card** (plan §2.2). It sits directly under the map, and always above the fold at 1280×800.
- **Mode badge:** "Look only · the knowledge base will not be written", or "This run writes the knowledge base", from the run's opts.
- **One plain sentence for what is happening**, built from the stage info and the existing inner progress, which must also cover the verify phase ("[verify] 25 of 33 cells checked" → "AI is double-checking changed numbers: 25 of 33"). Examples:
  - "Reading new cars and specs: model 5 of 108 (Hyundai Alcazar)."
  - "Checking changed numbers with AI: 25 of 33."
  - "Running the safety gates before writing."
- **Progress bar**, plus "stage 2 of 13".
- **Elapsed time** for the stage and for the run.
- **Estimated time left in this stage**, from the rate so far. Show it only after ≥3 items and ≥60 s, as "about N min left"; otherwise show nothing. Never show a fake number.
- **Stop button.** After a stop is requested:
  - specs, reviews or text: "Stopping after the current model.";
  - other stages: "Stopping when this stage ends", plus the estimate when known.
- When idle, the card shows the latest run's outcome sentence (B4) and a "Start a run" link to the Start tab.

**B3. Stage rows.**
- Each row shows: number, short name, status word and icon, local start time, duration, and the description in muted text.
- A finished stage shows up to 4 **number chips** built from `stage.data`, for example "4 new models", "41 blanks filled", "0 values changed", "3 variants added", "KB unchanged".
  - Write one small formatter per stage, and look at the real `data` keys in `kbpipe/update_stages.py`.
  - If the data is missing, show no chips; never parse the result text.
  - The full `result` text sits behind a "Details" `<details>`.
- Warnings show as a short list, with a warning icon and text.

**B4. Result card** (plan §2.4). When a run is finished, halted or failed, show it under the Now card.
- **Outcome sentence**, for example:
  - "Look only · stopped by you during stage 2 · knowledge base unchanged"
  - "Finished · wrote 41 cells · pull request #71"
- **Totals:** chips summed from the stages.
- **KB fingerprint:** before → after, with "unchanged" spelled out.
- **PR link** if there is one, plus the summary and review-file links.
- **Resume/Copy** for a halt (keep today's behaviour).

**B5. Times.** Every time on the page is local time, labelled once with the zone abbreviation, for example "times in IST".
- **Log lines:** shown in local time as well. Convert the leading `HH:MM:SS` (UTC) client-side using the run's date. Keep the raw text available.

**B6. Log.** By default, hide lines whose message is a JSON blob (starts with `{` or `[`) and add a "Show raw lines" checkbox. It keeps the existing role, label and auto-scroll behaviour.

**B7. History** (plan §2.5).
- **One row per update:** fold the `<label>_<stage>` sub-runs under their update. Sub-runs whose parent update is gone are still listed, marked as "sub-run".
- **Columns:** date and time (local), mode (Look only or Writes), outcome sentence (as in B4), KB fingerprint before → after.
- Clicking a row opens that update on the Progress tab (the existing label view).

**B8. Start tab.** Under each preset, one muted line with what it touches and its rough cost:
- Look only: "Reads the sites; writes nothing; uses free AI quotas."
- Weekly refresh: "Writes the KB and opens a PR; free AI quotas only."
- Full update: "Writes the KB and opens a PR; also uses Claude (Sonnet, Opus)."

  Check these against the real flags. Do not add time estimates.

**B9. Header.** Replace the bare hash with:
- "Knowledge base: free";
- "Knowledge base: in use by run update_2026-12-11";
- "Knowledge base: busy (another program)".

The full SHA-1 stays available on hover/focus (title + accessible text) and shows in small monospace after "fingerprint".

## Tests (in addition to Part A)
- `/api/progress` includes the stage info (phase, short name, description, markers) for all 13 stages, and the markers match the table you checked.
- Chip formatters: given real-shaped `data`, they give the expected chips; given missing keys, no chips and no exception.
- History folding: an update plus its 2 sub-runs gives 1 row; an orphan sub-run is listed.
- ETA helper: nothing under 3 items or 60 s; otherwise a sane rounded value.
- Log JSON-line filter and UTC-to-local conversion: pure JS. Keep it small, and test it by string checks plus `node --check`, as before.
- Security regression: every existing panel test still passes unchanged.

## Done when
- 248 + new tests pass.
- The live check by the main session on a scratch KB copy looks right: map, Now card above the fold, stop between models, chips, history, both themes.
- An independent reviewer passes it.
- Report: the files changed, the marker corrections, the test count, and anything you could not do.
