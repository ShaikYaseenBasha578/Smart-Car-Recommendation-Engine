# kbpipe control panel v3: independent re-audit (2026-12-11)

Audit only. No code was changed and nothing was committed.

**Verdict: FAIL against the bar.**
- Heuristics: **30/40**. The bar is ≥ 32.
- WCAG 2.1 AA: **1 failure** (4.1.3 Status messages). The bar is 0.

v3 is a large step up from v2 (23/40 → 30/40; technical audit 13/20 → 17/20; 6 major accessibility issues → 1 AA failure). Three changes would clear the bar (§4 #1–#3).

> ⚠️ DEGRADED: single-context. I am running as a subagent, and the session rules say not to spawn agents for this. As in the v2 audit, Assessment A (the design review) was finished before the detector ran (Assessment B). The detector's live overlay was not injected into the token-protected page. No snapshot was saved to `.impeccable/critique/`, to keep the worktree clean. `Questions skipped: background subagent; the owner decides from §4.`

---

## 0. Method

**Target**
- `kbpipe/panel.py` in `~/carrec_worktrees/kb-kbpipe`, uncommitted v3 working tree.
- Served on a scratch panel on port 8779, using the scratch KB copy at `/private/tmp/claude-501/s/989537088657/scratchpad/panel/kb.db`.
- The KB SHA-1 was `b15b7dcb5017db48…` before and after; there were no -wal/-shm files and no backups were written.
- The panel was stopped at the end.

**What was done**
- One **Look only** run, `reaudit1`:
  - model cap 3;
  - Audit, Export to app, App checks, Project pages and Pull request skipped;
  - No verifier.
- It was stopped with "Stop after this model" (stage 4, model 90 of 105), resumed, and ran to the end.

**States seen live**
- Idle/landing (the latest run halted), starting, running, stop requested, halted, finished, History, and "server stopped".

**Not seen live**
- "No runs yet" (empty) and the "old" state (last run more than 24 h ago). These were reviewed from code only.
- Any write run, so the gate in its passed or failed state and the write gates were not seen.
- A failed stage.

**Write-confirmation dialog**
- The brief forbids pressing any write preset's start, and that button is the only real path to the dialog (the server answers 428).
- So I opened `#dlg` with `showModal()` and filled it with the server's own 428 fields (`MAY_DO`, `db_path`, command, SHA). No request was sent.
- I then cancelled it with the keyboard. The 428 is still raised before any spawn (`panel.py:833-835`).

**Widths and themes**
- 1440, 1280, 900 and 375 px in dark and light.
- Also 768 px (ui-review) and 320 px (reflow).

**Measured**
- Contrast was computed from the CSS tokens with the WCAG formula, with alpha tokens composited over their real background.
- Tabs were driven with real key presses.
- The live region was recorded with a MutationObserver over the whole run.
- Target sizes and element positions were taken with `getBoundingClientRect`.

**Skills**
- impeccable `critique` and `audit`;
- `ui-design-review:ui-review`;
- `design:accessibility-review`;
- `audit-suite:make-interfaces-feel-better`.

UXKIN is not connected, so no product screens were pulled.

**Detector (Assessment B)**
- `impeccable detect --json` on the served HTML returned exit 0 with no findings.
- Both v2 findings are gone: `flat-type-hierarchy` and `layout-transition`.

**Screenshots:** `panel_ui_reaudit_v3_2026-12-11/`, numbered `01`–`21` and cited as `[NN]`.

---

## 1. Scores

### Nielsen heuristics (impeccable critique), v3 against v2

| # | Heuristic | v2 | v3 | Evidence (v3) |
|---|---|---|---|---|
| 1 | Visibility of system status | 3 | **3** | **Running is excellent** [07]: 32 px sentence "Collecting review scores: model 57 of 105 (Mahindra BE 6 Sporteq).", "stage 4 of 13", bar, stage and run time, ETA, and "Stop requested" feedback [08]. **Gaps:** <br>• While starting, the card says "Starting…" but the rail, stage list and Safety gates still show the *previous* run (v3test: stage 4 stopped, gates passed) [06]. <br>• The card never names the run, its date or its duration. <br>• After the server stopped, the header still said "Knowledge base: free" [21]. |
| 2 | Match with the real world | 2 | **3** | **Better:** plain stage names everywhere, "41 empty values can be filled", "105 checked · 0 re-read", and the plain app-folder warning. **Leaks remain:** <br>• stage 4 Details: ``Resume with exactly: `./bin/kbpipe update --resume --label reaudit1` ``; <br>• "AI quota today: gemini-3.5-flash-lite 112 of 3,000 calls"; <br>• the dialog's "hash" (the page says "fingerprint"); <br>• "0 changes staged", and "19 for you to review" (review what, where?); <br>• the 40-character SHA in Safety gates. |
| 3 | User control and freedom | 3 | **3** | Stop, Resume, Copy command, Cancel and Escape on both dialogs (focus returns to "New run"), "Back to the latest", and the story toggle is remembered. There is no URL per run or view, so a reload always shows the latest run. |
| 4 | Consistency and standards | 2 | **3** | Stage names are now the same in the rail, sheet, list and History. **Remaining:** <br>• the History grid draws a halted run's planned skips as *pending* while the Run view draws them as *skipped* (v3test: `done,done,skip,stop,pend×9`); <br>• "fingerprint" vs "hash"; <br>• the radio dot uses the orange accent inside the calm green Look-only card [03]; <br>• below 1100 px the sources line "→ Car sites → Maker brochures → …" reads as a sequence [14]. |
| 5 | Error prevention | 2 | **3** | **Strong:** <br>• the write presets are amber with a warning icon and "writes the knowledge base" in the title; the button reads "Start: writes the knowledge base" [04]; <br>• the dialog shows the DB file path, the command and the SHA, and focus starts on Cancel [05]; <br>• inline warnings on "Safety check" and "No verifier". **Remaining:** <br>• the dialog still says "Write the **production** knowledge base" right under a scratch path (`MAY_DO[0]`, `panel.py:30`); <br>• the sheet remembers the last preset (Weekly stayed selected between openings), and initial focus goes to the Start button. |
| 6 | Recognition rather than recall | 2 | **3** | The rail labels every stage with its number, name and duration; the story strip is visible; skipped stages fold into one plain line. **But:** <br>• stage descriptions and proof-number sources are only in `title` tooltips (no keyboard or touch access); <br>• History squares are 16 px glyphs, and *pending* and *skipped* share one grey [19]; <br>• the gate glyph shows no state on a look-only run. |
| 7 | Flexibility and efficiency | 2 | **3** | APG tabs (←/→, Home, End, roving tabindex) verified with real keys. The run card's action is reached before the 13 rail pills; a pill jumps to its stage row and focuses it [18]; History rows open their run; Copy command. **No** deep link to a run and no shortcut for Stop. |
| 8 | Aesthetic and minimalist design | 1 | **3** | **Real hierarchy now:** 13/15/18/24/32 px only, weights 400/600/700, one 32 px focal sentence, page 1,708 px tall at 1440 (v2: 2,708). The detector is clean. **But** at ≥900 px the rail and the story (~400 px) sit *above* the focal card: <br>• the card top is at y=676 at 1280×800 and 1440×900; <br>• at 900×900 it is at y=906, below the fold [14]. <br>The rail is still 13 bordered pills. The stopped headline and its note say the same thing twice. |
| 9 | Help users recover from errors | 3 | **3** | Halt note: "Nothing from that stage was kept. Resume runs it again from its start." with one Resume button [09]. The plain warning has the path on a mono sub-line. The server-stopped banner gives the restart command [21]. **But** the banner leaves stale state live (KB "free", New run enabled). |
| 10 | Help and documentation | 3 | **3** | The 4-step story is on by default under the rail, "How it works, in full" stays, and the risky options have inline warnings. Contextual detail for stages and proof numbers is tooltip-only. |
| | **Total** | **23** | **30/40** | **Good (75 %), below the 32 bar** |

**Cognitive load**
- 2 of 8 checklist items still fail:
  - single focus at ≥900 px (rail plus story before the card);
  - chunking on mobile (the rail is 1,371 px tall at 375 px).
- v2 failed 5. The level is now **moderate**.

**Design specificity**
- **Medium–high.** "1,622 Indian car variants", "maker brochures", a gate glyph between Check and Publish, and "What would change: Honda Alpha Core 51.3 kWh · power bhp: blank → 162.0" are product-specific and persuasive.
- The best trust element on the page is that "What would change" list.

### Technical scores (impeccable audit), v3 against v2

| # | Dimension | v2 | v3 | Key finding |
|---|---|---|---|---|
| 1 | Accessibility | 2 | **3** | One AA failure (4.1.3, §3). Every v2 item is fixed: contrast, field borders, tabs, live-region spam, redundant labels, progressbar. |
| 2 | Performance | 3 | **4** | The bar animates `transform: scaleX`, and the DOM is rebuilt only when a signature changes. No assets. |
| 3 | Responsive | 3 | **3** | No overflow from 320 to 1440 px. But at 900 px the card is below the fold; at 375 px the page is 4,143 px tall; touch targets are under 44 px (pills 32, Details 24, links 18–23). |
| 4 | Theming | 3 | **4** | The pulse is a token (`--pulse`) in both themes. Every colour is a token. |
| 5 | Implementation integrity | 2 | **3** | The starting state shows the previous run's data; the History grid disagrees with the Run view; "13. Report – waiting" showed a Details toggle while still waiting; pill names read "1Safety check, done, <1 s<1 s". |
| | **Total** | **13** | **17/20** | **Good** |

---

## 2. Pass or fail

| Bar | Result |
|---|---|
| Heuristics ≥ 32/40 | **Fail: 30/40** (+7 on v2) |
| No WCAG 2.1 AA failures | **Fail: 1** (4.1.3) |
| Visitor grasps the what, how and why in 10 s | **Pass at 1440×900; partial at ≤1280×800** (§5) |
| Owner can operate it easily | **Pass.** One primary action per state; Stop and Resume worked first time; History opens a run. |

**Overall: FAIL.**
- Fixing §4 #1–#3 should lift H1, H7 and H8 to 4 (about 33/40) and clear the AA failure.

---

## 3. WCAG 2.1 AA

### Failures

| # | SC | Measured | Where | Fix |
|---|---|---|---|---|
| F1 | **4.1.3 Status messages** | The MutationObserver on `#announce` recorded, over the whole run, exactly: "Stage 2 of 13…", "Stage 4 of 13…", the halt sentence and note, "Stage 4 of 13…" (after Resume), and "Finished · knowledge base unchanged". **Not announced:** <br>• "Starting…" after Start or Resume; <br>• "Stop requested / Stopping after the current model." after Stop. <br>In both cases the focused control vanished or became disabled, and `document.activeElement` fell to `<body>`, so the changed button text is not read either. A screen-reader user who presses Stop hears nothing until the run halts. | `post()` and `stopRun()` (`panel.py:1503-1516`); `renderRun()` "starting" and `stop_requested` branches (`1622`, `1635-1636`). | Call `announce("Starting the look-only run reaudit1…")` in `post()` on 200; call `announce("Stop requested. Stopping after the current model.")` in `stopRun()`. After Start, Stop and Resume, move focus to `#sentence` (it already has `tabindex="-1"`) so it never falls to `<body>`. |

### Checked and passing (with numbers)

**Text contrast, minimum ratio per token pair** (needs 4.5:1):

| Token pair | Light | Dark |
|---|---|---|
| `--neutral` on `--bg` (skipped pill text) | 5.05 | 6.85 |
| `--ink-3` on `--bg` | 5.95 | 7.03 |
| `--good` on `--good-soft` (look badge) | 5.55 | 6.90 (on surface) |
| `--warn` on `--warn-soft` (write badge) | 6.29 | 8.51 |
| `--accent-ink` on `--accent` (write button) | 5.67 | 7.58 |
| `--good-ink` on `--good` (calm button) | 6.50 | 9.07 |
| `--accent-text` on `--accent-soft` (running pill) | 6.64 | 8.00 |
| `--danger` on `--surface-2` (log error line) | 6.25 | 7.32 |

**Non-text contrast** (needs 3:1):

| Element | Light | Dark |
|---|---|---|
| Field, button and pill borders (`--field`) on surface | 3.72 | 4.10 |
| Field, button and pill borders (`--field`) on bg | 3.41 | 4.51 |
| Focus ring | 5.26 | 8.97 |
| Progress fill on track | 4.77 | 6.01 |
| Write-preset checked border | 3.74 | 5.08 |
| Stopped pill border | 3.44 | 5.60 |

**Other checks**
- **Advisory, not a failure:** `--line-strong` is 1.58 (light) and 2.00 (dark) on bg. It is used only for the run-card outline and the rail's connector line and arrow. The flow is also given in text (the Find → Enrich → Check → Gate → Publish heading order and the story), so these are not required graphics.
- **Keyboard (2.1.1, 2.4.7):**
  - APG tabs: ArrowRight, ArrowLeft, Home and End change selection and focus; `aria-controls` is set; the inactive tab has `tabindex=-1`.
  - The sheet and dialog are native `<dialog>`; Escape closes them and focus returns to "New run".
  - Focus starts on Cancel in the write dialog.
  - The ring is 3 px.
- **Reflow (1.4.10):** at 320 px wide the overflow is 0 px.
- **Structure (1.3.1):**
  - headings h1 → h2 (card, rail, Stages, Safety gates, What would change, History) → h3 (phases);
  - the table has a caption and `scope=col`;
  - the progressbar has `aria-valuenow` and `aria-valuetext`;
  - the log is `aria-live=off`.
- **Labels (3.3.2, 4.1.2):** skip checkboxes have plain names; "Show raw lines" is labelled; the fingerprint is plain `<code>`, not focusable.
- **Not tested:** a VoiceOver/NVDA listening pass, and 200 % browser zoom at desktop width (the 320 px reflow covers 400 %).

### Advisories (not AA failures, worth fixing)

1. **Visual order and DOM order differ at ≥900 px.** The DOM is card → rail; the grid shows the rail first. Tab goes header → card (below) → back up to the rail. This is close to 2.4.3/1.3.2 and goes away with §4 #1.
2. **Pill accessible names.**
   - Measured: "1Safety check, done, <1 s<1 s". The number runs into the name and the duration is read twice.
   - Fix: add a space after `.pn` and `aria-hidden="true"` on the visible `.pd` (`buildRail`, `panel.py:1570`).
3. **Preset radio names are 169–261 characters long**, because the whole `<label>` is the name and `aria-describedby` then repeats the description.
   - Fix: wrap only `<b>` as the label text (use `aria-labelledby` pointing at the `<b>`), and keep `aria-describedby` for the description (`panel.py:1322-1324`).
4. **Targets** (2.5.8 is WCAG 2.2 AA, not 2.1):
   - "Summary" 65×23 and "Review file" 73×23;
   - "Open the full file" 113×18;
   - Details summaries 24 px tall;
   - pills 32 px tall.

---

## 4. Remaining problems, ranked by impact

1. **The focal card sits under the rail and story at ≥900 px** (owner and visitor; H8, H1, H7).
   - Measured card top:

     | Viewport | Card top (y) | Note |
     |---|---|---|
     | 768 px | 342 | best |
     | 900×900 | 906 | below the fold |
     | 1280×800 | 676 | sentence at the fold, action below it |
     | 1440×900 | 676 | |

   - **Fix** in `panel.py:1103-1105` (`.runlayout` grid areas):
     - at ≥900 px use `"card" "rail" "stages" "side"`;
     - at ≥1200 px use `"card side" "rail side" "stages side"`, so the visual order matches the DOM order;
     - after the first dismissal, render the story (`#story`) collapsed by default. The toggle already persists, so make the first-visit default "off" once `kbpipe.story` has ever been set.
   - This also removes advisory 1.
2. **Silent start and stop, and focus lost to `<body>`** (F1 above). `post()`, `stopRun()`, `renderRun()`.
3. **The starting state mixes two runs** (H1, integrity) [06].
   - **Fix** in `renderProgress()` (`panel.py:1723-1731`): when `runKind(p)==="starting"`, hide `#stagescol` and `#sidecol` and call `updateRail` with `live=false`, so every pill reads "waiting".
4. **The run card doesn't say which run it is.**
   - **Fix** in `renderRun()`: put `label · started 11 Dec 21:42 · 1 min 22 s` in `.cardtop` next to the badge (the `#stagepos` slot is empty when the run isn't running).
5. **The write dialog still says "production"** under a scratch path, and uses "hash".
   - **Fix** `MAY_DO[0]` (`panel.py:30`): "Write the knowledge base file shown above through the safety gates (backup first, one transaction, fingerprint checked before and after)."
   - **And** in `openSheet()` (`panel.py:1488`): reset to Look only on every open, and focus the checked radio rather than `#go`.
6. **The History grid contradicts the Run view for halted runs** (planned skips shown as pending), and *pending* and *skipped* share one grey at 16 px [19].
   - **Fix:** in `/api/history`, apply the same `plannedSkips(opts)` mapping before returning `grid` (or send `opts` and map in `loadHist()`, `panel.py:1749`).
   - Give skipped squares a lighter dashed glyph and pending a solid ring, or drop pending squares for halted runs.
7. **Leftover jargon:**
   - stage `result` text ``Resume with exactly: `./bin/kbpipe …` `` (strip it in `summarize_update`, since the card has Copy command);
   - raw model id `gemini-3.5-flash-lite` in the `#llm` line (map it to "Gemini Flash Lite" in `renderStatus()`, `panel.py:1530`);
   - the 40-character SHA in the Safety gates sub-line (show 8 characters, `gateItems()`, `panel.py:1687`);
   - "0 changes staged" and "19 for you to review": say what and where, e.g. "19 to check in the review file".
8. **The gate glyph is mute on look-only runs**, the one element a visitor's eye stops on.
   - **Fix** in `updateRail()` (`panel.py:1589-1591`): add `data-s="na"` with the lock icon and a visible "Not needed: look only" (or "Passed" / "Failed" as visible text, not just a border colour).
9. **Mobile is long and small-targeted:**
   - the page is 4,143 px tall and the rail 1,371 px at 375 px wide;
   - pills are 32 px tall and links 18–23 px.
   - **Fix:**
     - under `@media (max-width:899px)`, render the rail as one summary line ("5 done · 8 skipped · 0 failed", in a `<details>`);
     - under `@media (pointer:coarse)`, set `min-height:44px` on `.pill`, `.linkbtn`, `summary` and the `#links` anchors.
10. **The server-stopped banner leaves stale controls** [21].
    - **Fix:** when `st.down`, set `#kbline` to "Knowledge base: unknown (panel stopped)" and disable `#newrun` (`api()`, `panel.py:1445`).
11. **Smaller items:**
    - the halted headline and note repeat each other (drop "during stage 4" from the headline);
    - the sources line uses arrows (`i-src`) when laid out horizontally, so it reads as a sequence (use a dot icon below 1100 px);
    - a Details toggle on a waiting stage;
    - no press feedback on buttons (a `scale(.97)` on `:active`, honouring reduced motion).

---

## 5. The 10-second test

**At 1440×900** [12, 10], a first-time visitor sees, in order:
- "CarRec knowledge-base pipeline";
- "Keeps CarRec's database of 1,622 Indian car variants current. It reads car sites and maker brochures, cross-checks every changed number, and writes to the database only through safety gates.";
- the proof strip: 1,622 variants · 11 Dec last update · 0 writes so far (9 runs, all look only);
- a left-to-right rail: Sources → Find, Enrich, Check → a shield **Gate** ("Backup, one transaction, fingerprint check") → Publish → Outputs (Knowledge base, App pull request, "you review it");
- the 4-step story;
- and at y=676 the run card's status sentence.

| What they should learn in 10 s | v2 | v3 |
|---|---|---|
| What: keeps a car database current | No | **Yes**: the title, the sentence and "1,622 Indian car variants" |
| How: sources, cross-check, gate, app PR | No | **Yes**: the rail and the story say it twice |
| Why trust it | No (a hash) | **Mostly**: the gate glyph, "two sources must agree", "look-only runs never write", "nothing merges by itself", and the "What would change" sample. The proof numbers are honest but weak today ("0 writes so far"; no agreement % because no run used the verifier). |
| Now: the state of the run | Weak | **Yes at 1440×900; at the fold edge at 1280×800; missed at 900×900** |

**Result**
- **Pass at 1440×900** (4/4). **Partial at 1280×800 and 900 px** (3/4): the "now" item sits at or below the fold.
- §4 #1 makes it a pass at every desktop size.

**Owner operability**
- **Easy.** Every state has one obvious primary action: Stop → Resume → New run.
- Stop and Resume worked first time.
- History rows open their run, and rail pills jump to stage rows.
- The friction left is §4 #2–#4.

---

## Round 2 (after the coder's fixes, same day)

**Method**
- Same as round 1, on the same scratch setup: port 8779, the scratch KB still `b15b7dcb…` before and after, no -wal/-shm, no backups. The panel was stopped at the end and the viewport reset.
- One **Look only** run, `reaudit2`, with the same options as round 1 (cap 3; Audit, Export, App checks, Project pages and Pull request skipped; No verifier). It was stopped at stage 4 (model 90 of 105), resumed, and finished.
- No write start was pressed. The dialog text was checked against `MAY_DO` in the source.
- `localStorage` was cleared first, to test the first visit.
- Detector on the page template: exit 0, no findings.
- Screenshots: `r2_01`–`r2_06`.

**Colour tokens:** byte-identical to round 1, and no new hard-coded colours. The round-1 contrast table stands: lowest text pair 5.05:1, field borders ≥3.41:1.

### Measurements

**Fold positions** (page y, in px):

| Viewport | Card top | Sentence | Primary action | Inside the fold? |
|---|---|---|---|---|
| 1440×900 | 278 | 346–385 | 503–544 | yes (round 1: 676) |
| 1280×800 | 278 | 346–385 | 503–544 | yes (round 1: 676) |
| 900×900 | 342 | 411–449 | 568–608 | yes (round 1: 906) |

Visual order now matches DOM order (card → rail), so round-1 advisory 1 is closed.

**Live region:** the MutationObserver on `#announce` recorded the whole run, in order:
1. "Run started. Starting…"
2. "Stage 2 of 13: New cars and specs."
3. "Stage 4 of 13: Review scores."
4. "Stop requested. Stopping after the current model."
5. "Stage 4 of 13: Review scores." (a redundant repeat)
6. the halt sentence and its note
7. "Resuming. Starting…"
8. "Stage 4 of 13: Review scores."
9. "Finished · knowledge base unchanged"

So Start, Stop and Resume are now announced, and **4.1.3 is fixed**. There is no per-poll chatter.

**Focus target:** `#sentence` (the card's h2, `tabindex=-1`) after Start, Stop and Resume. Focus never fell to `<body>`.

**Other fixes confirmed**
- **Starting state:** the stage list and side column are hidden, and the rail shows only this run's planned skips.
- **Run identity on the card:** "reaudit2 · started 11 Dec 2026, 21:55 · 49 s in total".
- **New run sheet:** it reopens on Look only after Weekly was selected, and focus goes to the checked radio.
- **Dialog wording:** "Write the knowledge base file shown above… fingerprint checked…" (no longer "production" or "hash").
- **History grid:** the halted v3test row now shows `skip` for its planned skips.
- **Quota line:** "Gemini Flash Lite".
- **Pill names:** "1 Safety check, done, <1 s"; the duration is no longer read twice.
- **Gate:** shows "Not needed: look only".
- **Server stopped:** the header reads "Knowledge base: unknown (the panel server stopped)" and New run is disabled.
- **Story:** shown on the first visit, collapsed afterwards and while a run is active.

### Scores, round 2

| # | Heuristic | v2 | R1 | **R2** | Why |
|---|---|---|---|---|---|
| 1 | System status | 3 | 3 | **4** | Every action is confirmed visually and aloud; a clean starting state; run identity; an honest stopped-server state. |
| 2 | Real-world match | 2 | 3 | **3** | Still "0 changes staged", "19 for you to review" (where?), and an 8-character hash in three places. |
| 3 | Control | 3 | 3 | **3** | No URL per run or view. |
| 4 | Consistency | 2 | 3 | **3** | The grid and Run view agree, and the wording is unified; minor: the orange radio dot inside the green Look-only card. |
| 5 | Error prevention | 2 | 3 | **4** | Write presets marked; the dialog shows the real path in accurate words; the sheet resets to Look only; focus starts on Cancel or on the radio. |
| 6 | Recognition | 2 | 3 | **3** | Stage descriptions and proof sources are still tooltip-only. |
| 7 | Efficiency | 2 | 3 | **3** | APG tabs, action before the rail, pill → row; no deep link and no Stop shortcut. |
| 8 | Aesthetic | 1 | 3 | **3** | A clear focal card in every desktop fold. Pill names now wrap to 2 lines in the narrower rail column at 1280–1440 px, and the halted headline and note still repeat each other. |
| 9 | Error recovery | 3 | 3 | **4** | The halt note names the stage, says nothing was kept and offers one Resume; the stopped server gives a clear state, the command, and disabled actions. |
| 10 | Help | 3 | 3 | **3** | The story is shown on the first visit; the detail is tooltip-only. |
| | **Total** | **23** | **30** | **33/40** | **Good (82 %)** |

**Technical audit:** 18/20. Accessibility 4 (AA met), Performance 4, Responsive 3 (mobile targets and length unchanged), Theming 4, Integrity 3.

### Result: PASS

| Bar | Result |
|---|---|
| Heuristics ≥ 32/40 | **Pass: 33/40** |
| No WCAG 2.1 AA failures | **Pass: 0** (4.1.3 fixed) |
| 10-second test | **Pass at 1440×900, 1280×800 and 900**: the what, how, trust and now are all in the first screen |
| Owner operability | **Pass** |

### Remaining (none blocks the bar)
1. **Redundant re-announcement.** `announce(...,true)` resets the de-duplication, so the next poll repeats "Stage 4 of 13" right after "Stop requested". Fix in `announce()`: keep a separate `lastStage` key for stage announcements.
2. **Rail pills wrap** ("1 Safety / check") in the 1.65fr column at 1200–1440 px. Fix: let the rail span both columns below the card (`grid-template-areas: "card side" "rail rail" "stages side"`), or shorten the `.pill` grid gap and padding.
3. **Halted headline and note repeat** "stopped during stage 4". Drop it from the headline.
4. **Plain words** for "0 changes staged" and "19 for you to review".
5. **Tooltip-only help** (`title`) on pills and proof numbers. Show a visible description for the focused or running stage.
6. **WCAG 2.2 / mobile targets:** "Summary" and "Review file" are 23 px, "Open the full file" 18 px, pills 32 px; the rail on mobile is long.
7. **Copy:** "Run started. Starting…" would read better as "Look-only run reaudit2 started."
