# Spec: kbpipe panel v4 (the map)

2026-12-12. The owner picked **picture A** (`knowledge_base/reports/kbpipe/panel_v4_pictures/`, open `pictures.html`). Plan: `PLAN_KBPIPE_PANEL_UI_V4_2026-12-12.md`. The picture is the visual truth: copy its CSS tokens, sizes, tiles, lines, side panel, result bar and bottom strip. This spec says where real data, real states and the existing behaviour go.

## 0. Hard limits
- Never start a kbpipe run (`update`, `run`, `reviews`, resume, look-only included). No AI call. Never press Start/Resume/Redo on a panel that has the real `_spawn`.
- Never open or write the production KB. Do not touch any pipeline file. Allowed: `kbpipe/panel.py`, new `kbpipe/panel_page/`, `kbpipe/tests/test_panel*.py`, `kbpipe/README.md` ("Control panel" only).
- Do not touch `scratch/temp_resolver*.py`, anything in `knowledge_base/runs/`, or the real panel on port 8765. Do not commit, stash, reset or switch branches. Never run pytest from the repo root: `.venv-kbpipe/bin/python -m pytest kbpipe/tests -q`.
- No Gemini/agy.
- Server security stays byte-for-byte in behaviour: token, Host/Origin, Content-Length, allow-list, 428 confirm, `/file` containment, "panel never opens the KB". No innerHTML, no external resource, no build step, standard library only.

## 1. Files
`kbpipe/panel_page/page.html`, `page.css`, `pure.js`, `page.js`, `icons/ui/*.svg`, `icons/brand/*.svg`, `icons/README.md` (copy versions, licences and notes from the pictures README). `panel.py` assembles them once at import into `PAGE` (so `P.PAGE` still works in tests): css into `<style>`, `pure.js` into `<script id="pure">`, page.js into the second script, icons into `<symbol>`s. Copy only icons that are used. A missing file fails loudly at import. If you need an icon that is not in the pictures folder, use the existing inline symbols of the current page; download nothing.

## 2. New server facts (in `/api/progress`, additive)
Each stage gets `tile` (short text or null), `facts` (list of [label, value], at most 4) and `tools` (list of ids). Pure function `stage_facts(name, entry, sub_run)`, tolerant of missing or wrong-typed data (then null/[]; never raise, never invent 0).

| Stage | tile when done (wrote / look-only) | facts |
|---|---|---|
| preflight | `Backup made` if data.backup else `Database free` | Backup made/Not needed; Disk space `24 GB free` |
| specs | `13 cars added` / `4 new cars found` | New cars found (data.new_models); Added (`13, in 155 variants`, from sub-run `stats.models_added`, `variants_added`, only if the stage wrote); Blanks filled; Values checked `467 of 468 match` (sub-run `verify.overall`) |
| brochures | `635 blanks filled` / `20 models read` | Models covered; Blanks filled; Values confirmed |
| reviews | `171 changes saved` / `171 changes found` / `Nothing new` for 0 | Changes |
| text, saved | same pattern as reviews | Changes; AI calls if known |
| audit | `333 of 337 match` (sum of by_group, else data.overall) | Match; Wrong (mismatch); Could not be checked (unreachable + verifier_error) |
| export | `4 files updated` | Files updated |
| checks | `938 passed` (number from data.tests or the result text with a strict regex) | Passed; Skipped; Searches breaking a rule (`0 of 193`, from eval_after.zero_violations) |
| pages | `Updated` | |
| pr | `41 opened` (pr_number of data.url) / `Not opened` | Pull request; Merged by kbpipe: No |
| images | `5 to pick` (need_human) / `None to pick` | |
| summary | `Ready` | |

- Blanks filled / changed / confirmed: use `data.filled`, `data.changed`, `data.confirmed`; when absent (older runs) a strict regex over `result` (`(\d+) blank cell\(s\) filled, (\d+) stored value\(s\) changed, (\d+) confirmed`); no match means the fact is left out.
- A stage's sub-run folder is the basename of `entry.run_dir` if that folder is inside runs_dir, else `<label>_<stage>`. (Audit can be `_audit_2`.)
- Singular/plural right ("1 car added"). Thousands separators.
- tools: from the sub-run `llm.by_model` (or the model names in its `llm_calls.jsonl`, cached) when not empty: gemini* -> `gemini`, gpt-oss*/groq -> `groq`, claude*/sonnet/opus -> `claude`. Otherwise defaults: specs gemini+groq, brochures claude, text claude, saved claude, audit gemini; checks `pytest`; pr `github`. Default tools of a skipped stage are [].
- `/api/progress` also gets `cars`: `{"total": n, "variants": v, "makes": [{"make": "Hyundai", "n": 1}, ...]}` for a run whose specs or brochures sub-run **wrote** and added models; from `add_model` ops in changeset.json, cached by (mtime, size), separate cap 40 MB; over the cap or unreadable: makes [] but total from stats. null when nothing was added.
- `totals`: `{"filled": n|null, "changed": n|null}` over specs+brochures, plus `wrote` bool.
- `span`: `{"work_seconds": sum of stage seconds, "wall_seconds": created to last finish, "resumes": len(resumes)}`.
- `variants`: `{"before": n, "after": n}` from the first and last sub-run coverage of this update; after only if it wrote.
- `/api/history` rows get `replayable` (no halt, no pending/running/failed stage, at least 6 stages done).
- `progress` must not touch the KB (it does not today; add a test that monkeypatches kb.sha1 and kb.check_free to raise).

## 3. The page
Order in DOM and on screen: top bar, (starting/error messages), result bar, map + step panel, bottom strip. Two tabs stay: Pipeline and History, as a small segmented tablist in the top bar (keep the arrow-key behaviour).

**Top bar:** logo tile, "CarRec data pipeline", tabs, native `<select>` "Run" (updates from history, newest first: `18 Nov · Finished`, `11 Dec · Look only · stopped by you`), Replay button, one primary: `New run`, or `Stop` while a run is going.

**Result bar** (one `h2` sentence + one line + at most two buttons; tones ok green, run blue, warn amber, bad red, idle neutral). Keep `id="sentence"` focusable for the focus handling.
- finished, wrote: "13 new cars added and checked" if cars added; else "Database updated and checked"; add ", pull request opened" when there is one. Never say "checked" if the audit was skipped or has mismatches, or a write failed.
- finished, look-only: "Look-only run finished. Nothing was saved."
- running: nowSentence text as today; line: "Step 7 of 13 · 20 min so far · about 14 min left".
- stopped by owner: "You stopped this run before Review scores"; line: "Nothing was saved" when true, else "Saved steps are kept"; buttons Resume, Copy command.
- limit: "Paused: the AI quota ran out"; Resume. failed: "Pull request failed" + the plain reason shortened to ~140 characters; Resume. incomplete: as today.
- line for finished: `2 h 5 min of work`; when resumes > 0 and wall time is over 2 x work: "resumed 3 times, finished 3 days after it started".
- No update at all: idle bar "No runs yet", map shown with everything Waiting, button New run. Never a blank page; skeleton while the first load is going.

**Map:** tiles and lines as in picture A, from the 13 stages plus hub tiles Safety gate and Database. Statuses: done, running, waiting, skipped ("Not in this run"), stopped ("You stopped here"), limit ("Paused: AI quota"), failed ("Failed"). Failed is red with alert icon, stopped/limit amber with pause icon; both get the same large treatment as running. Planned skips (existing `plannedSkips`) show as skipped from the start. In a look-only run the gate says "Look only" and the Database "Not changed", both neutral, and lines into them are neutral.
- Gate: done only if every write has sha1_after, no failures, nothing unreadable; "Failed" if gates.failures; "Check record" (amber) if unreadable. Database: variants after, or before, or no number.
- Running tile: progress bar only when done/total is known (from `inner`; audit uses vdone/vtotal), else no bar. Text like `34 of 107 cars`, `200 of 337 checked`.
- Lines recompute on resize, font load and render. Each tile is a button with a full accessible name ("Audit, done, 333 of 337 match"). The map is an ordered list for assistive tech or has an equivalent label; lines are aria-hidden.
- Under 900 px: one column, no lines, with a small vertical connector between groups.

**Step panel:** opens on click; until the owner clicks, it follows running/failed/stopped, else the pull request, else the last done step. A click pins it; picking another run or starting one unpins it. Content: icon, full name, status and time, one sentence (shorten `desc` as in the picture), facts, Uses, links (pull request, summary, review file), warnings, and `Technical details` (closed): started/finished, chips, full result, the gate record. While running and the running step is selected: the log (last 200 lines, raw-lines switch, local times, follows the end unless the user scrolled up) under "What kbpipe recorded", closed by default except on failure.
- Gate panel: the whole v3 gates checklist with its exact logic (failures before success; "not run: AI quota ran out"; "could not read run record"; "Not needed: look only").
- Database panel: variants before/after, knowledge base free / in use by run X / busy (another program), last written, fingerprint, and "What changed" (five rows, too-large case, link).
- Do not rebuild the panel or tiles on a poll when nothing changed (keep the `sig` idea): focus, text selection, open details and scroll must survive polling.

**Bottom strip:** cars added with makers; blanks filled + "No existing value was changed" only if totals.changed is 0 (else "3 values changed"); audit. Look-only: "would be filled". Missing data: the cell is left out. No update: the strip is hidden. Makers with a logo: Hyundai, Kia, Mahindra, Maruti Suzuki, Tata; all others the plain car icon + name.

**Replay:** button "Replay this run" when the shown run is `replayable`; otherwise "Replay a past run", which loads the newest replayable run that wrote (else the newest replayable). Hidden when there is none.
- One GET `/api/progress?label=` then everything is client-side. While replaying: no request of any kind (`loop`, status, overview stopped; pending timers cancelled); a visible "Replay" badge in the result bar; New run, Resume, Redo export, Stop and the run picker are disabled; buttons Pause/Continue and Exit. Exit, switching to History, or the end stops it; at the end the finished state shows with "Replay finished" and Replay again / Exit. Exit resumes polling at once and returns to the run shown before. If a real run is going, replay is disabled with a title saying why.
- Pure function `replayPlan(stages)` in pure.js: only stages that ran, in number order; real seconds s -> screen ms: `clamp(3000, 1500*ln(1+s), 9000)`, then if the total is over 60 s shrink the part above 3,000 ms so the total is at most 60 s. Numbers on tiles appear when the step finishes; hub tiles wait until the saves are done (amended after review: "Saving" for a whole step that mostly reads would be untrue).
- Line: "Replay, not real time. Final attempt of each step; the real run took 2 h 5 min." Each finished tile shows its real time in the step panel.
- Reduced motion: replay works, without moving lines.

**New run sheet:** keep the dialog, all fields, ids, warnings and behaviour. Restyle the three presets as cards with a large icon: Quick look (`look`), Weekly refresh, Full update; each with: what it does (one sentence), usual time (median wall or work time of finished past runs of that mode from history; left out if none), and an AI line with logos: "Uses your Gemini quota" for all three, plus "and Claude" for full. The write warnings stay as visible text.

**Confirm dialog, how-it-works dialog, Quit:** keep. Quit and "How it works" go in a small footer row. The "story" section is removed (the map tells it); remove its localStorage key use.

**History:** same table/rows and data, new tokens and icons; a Replay button on replayable rows. Phone layout as today.

Copy rules: plain words; "database", not KB, on the map (dialogs may keep "knowledge base"); no "fingerprint" outside technical details/gate/database panels and the confirm dialog. Visible words on the first screen at 1440 x 900 for a finished run: aim for under 190.

## 4. Look
Tokens from `template.html` for light and dark, following `prefers-color-scheme` (no theme switch). Add amber and red sets with AA contrast in both. rem sizes, not px: allowed set .8125, .875, .9375, 1, 1.125, 1.3125rem (+ icon sizes). Focus ring 3px. Targets at least 32 px high. No gradients except the dotted map ground (`radial-gradient` dots; update the test to allow only that). Motion: 150-200 ms state transitions, moving dashes and spinner only for running; all off with reduced motion.

## 5. Tests
Update the page tests whose strings/ids are gone, keeping what each protects (escape-safe DOM, accessible names, warnings, failure-before-success, unknown never 0, focus kept, announcements). Never delete a server or security test. New tests: stage_facts per stage with real-shaped, missing and bad data; regex fallback; cars cache/cap/containment (symlinked sub-run outside runs_dir is ignored); span; variants; replayable; progress never touches the KB; replayPlan under node (3 s minimum, 9 s cap, total <= 60 s, skipped stages out, real numbers of the November run); page: replay code path calls no api during play (test by running page.js under a small node stub, or by structure: one guard in `api()` that rejects while `st.replay`), icons all resolve, no unused `#i-` reference, GitHub mark not recoloured except ink/white.

## 6. Done when
All kbpipe tests pass; on a scratch copy with the real saved runs the finished, stopped, failed, skipped, running (fixture) and empty states match this spec at 1440, 1280, 900 and 375 px, light and dark, with no console errors, no horizontal overflow and no contrast failure; replay of `update_missing16_2026-11-18` plays to the end in 60 s or less with zero requests.

For scratch checks: make a folder under the session scratchpad with copies of `knowledge_base/runs/update_*` **without** `*.db` files, a cfg whose `runs_dir` is that copy and whose `prod_db` is a small dummy file, `serve(...)` with a `spawn` stub that only records, on port 8771.

## Changes after the checks (2026-12-12)
The design audit, a first-time reader and three code reviews changed these points; the code and `kbpipe/README.md` are current where they differ from the text above.
- One server function, `verdict()` in `panel.py`, decides how a run went. Every view reads it.
- "Replay" is called "Play back". "Safety check" is called "Backup". "Stage" is "step" and "knowledge base" is "database" on the page.
- The result strip starts with "Left for you by this run" (pull request, photos, items to review).
- The step panel sits beside the map from 1240 px up.
- "Sample check passed" needs no mismatch and at least 80% of the sampled values matched.
- The New run cards show past run times (one time or a range), not a median.
