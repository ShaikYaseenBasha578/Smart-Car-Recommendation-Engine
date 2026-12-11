# kbpipe control panel: UI/UX audit (2026-12-11)

Audit only. No code was changed and nothing was committed.

**What was audited**
- `kbpipe/panel.py` on `kb/kbpipe`, as built after `PLAN_KBPIPE_PANEL_UI_2026-12-11.md`.
- It was checked live on a scratch panel (port 8776), on the scratch KB copy (SHA-1 `b15b7dcb…`, unchanged before and after; no -wal/-shm).

**What was done on the scratch panel**
- One **Look only** run, `audit1`: model cap 3; audit, export, checks, pages and pr skipped; no verifier.
  - It was stopped with "Stop after this model" (stage 4, model 100 of 105), resumed, and ran to the end.
- The write-confirmation dialog was opened via "Weekly refresh" and **cancelled**.
  - The server returns 428 before it spawns anything (`panel.py:615`), and no run folder was created.

**What was checked**
- Themes: dark and light.
- Widths: 1440, 1280, 900 and 375 px.
- Keyboard order and computed contrast.

Screenshots: `knowledge_base/reports/kbpipe/panel_ui_audit_2026-12-11/` (numbered `01`–`23`; cited below as `[NN]`).

**Skills used**
- impeccable `critique` and `audit`;
- ui-design-review `ui-review`;
- design `design-critique` and `accessibility-review`;
- audit-suite `make-interfaces-feel-better`.

The ui-compare pass uses well-known conventions from GitHub Actions, Vercel, Airflow and Dagster. UXKIN is not connected, so no product screens were pulled.

> ⚠️ DEGRADED: single-context (I am already running as a subagent, and the session rules say not to spawn agents for this). Assessment A (the design review) was written before I read the detector output; Assessment B (the `impeccable detect` CLI) ran afterwards. The live detector overlay was **not** injected: I did not want third-party script running in the token-protected panel. The critique snapshot was not saved to `.impeccable/critique/`, to keep the worktree clean. `Questions skipped: running as a background subagent, so I cannot ask the owner; the owner decides from section 6.`

---

## 1. Verdict

**The panel works correctly. It does not communicate.** Each part is reasonable: the map, the Now card, chips, a result card, history, the "How it works" dialog. But the page has no focal point, no story and no proof, so it reads as a well-organised admin form, not as a system that keeps a car database honest.

- **For the owner (a):** it is usable but tiring:
  - 2,708 px of scroll at 1280 px wide;
  - 13 identical boxes, then 13 identical rows with 13 "Details" toggles;
  - two cards that say the same thing;
  - write runs and look-only runs look the same at the moment of choice.
- **For a visitor (b):** it fails the 10-second test (§3):
  - the first screen is a three-radio form;
  - the word "car" does not appear on it;
  - the one piece of proof that the system is trustworthy is `b15b7dcb → b15b7dcb (unchanged)`.

What fixes it is not more polish on the current layout. The page needs a different hierarchy:
- a header that states the job and shows proof numbers;
- **one** dominant run card;
- the pipeline drawn as a flow (sources → checks → gate → KB → app), not as boxes inside boxes;
- trust shown as evidence (the safety gates passing), not as a paragraph in a hidden dialog.

### Impeccable critique, Nielsen heuristic scores

| # | Heuristic | Score | Key issue |
|---|---|---|---|
| 1 | Visibility of system status | 3 | The running state is good [14]. While starting, the Now card disappears and only "Starting..." shows [13]. Stages you chose to skip show as *pending* during the run. When idle, the Now card still says "the knowledge base will not be written" (future tense) after the run has ended [16][18]. |
| 2 | Match with the real world | 2 | Jargon and leaks: "Skip pr / text / saved", "KB", "blanks", "fingerprint", `./bin/kbpipe update --resume --label audit1`, `app_repo /private/tmp/…/noapp is not a git checkout; stages 8-11 will fail`, `gemini_alt 112/3000` [04][12][16]. |
| 3 | User control and freedom | 3 | Stop after this model, Resume, Copy, and Cancel in the dialogs all work. A reload always lands on the Start tab, even when a run is going or has just finished. |
| 4 | Consistency and standards | 2 | The same stage has three names: map "Pull request", skip list "pr", rows "11. Pull request". Look only and Write share one accent and one button style [02][10]. The Now card and the result card repeat each other [03]. |
| 5 | Error prevention | 2 | The 428 confirmation is solid. But a write preset looks the same as Look only [10]. The dialog says "production knowledge base" without showing *which file* (this panel was on a scratch copy) [11]. "Skip preflight" (the safety check) and "No verifier" are bare checkboxes with no warning [12]. |
| 6 | Recognition rather than recall | 2 | The 13 px marker glyphs need a legend line to decode [05]. Stage descriptions on the map are tooltip-only (`title`). Done, skipped and pending nodes differ only by a 15 px icon [19][20]. |
| 7 | Flexibility and efficiency | 2 | The Progress tab has 13 map buttons before the first action ("Start a run" is tab stop 18). There is no deep link to a run and no shortcut for Stop. |
| 8 | Aesthetic and minimalist design | 1 | A flat type scale (the detector agrees), seven sizes between 13 and 22 px, borders on everything, 13 "Details" toggles (8 of them on skipped stages with nothing to show) [06], duplicate cards, and no element that dominates. |
| 9 | Help users recover from errors | 3 | The halt card is the best thing on the page: "Nothing from that stage was kept. Resume runs it again from its start." [16]. Warnings, though, are raw paths. |
| 10 | Help and documentation | 3 | "How it works" is clear and well written [09], but it sits behind a small text link that visitors will not find. |
| **Total** | | **23/40** | **Acceptable: functionally sound, communicatively weak** |

**Cognitive load:** 5 of 8 checklist items fail: single focus, visual hierarchy, minimal choices (13 equal map nodes and 12 skip checkboxes), progressive disclosure (Details on empty stages) and chunking. **High.**

### Impeccable audit, technical scores

| # | Dimension | Score | Key finding |
|---|---|---|---|
| 1 | Accessibility | 2 | Light `--neutral` text at 3.05:1; live regions that re-announce on every 2 s poll; tabs without arrow keys or `aria-controls`; field borders at 1.6:1. Details in §4. |
| 2 | Performance | 3 | Tiny page with no assets. The progress bar animates `width` (detector `layout-transition`); use `transform:scaleX`. The DOM is rebuilt every 2 s, which is harmless at this size. |
| 3 | Responsive | 3 | No overflow at 375, 900 or 1280 px; the map reflows to 2×2 and then one column [20][23]. At 375 px the Now card is fully below the fold. |
| 4 | Theming | 3 | A full set of tokens with both themes. The `@keyframes pulse` colour is hard-coded to the *light* accent `rgb(180 65 15)` and does not change in dark mode. |
| 5 | Implementation integrity | 2 | The chip logic contradicts what the run did: "0 models read" while the log walks 105 models; specs chips are capped at 4, so "3 variants to add" vanishes from the row but appears in the totals. Stage descriptions differ between the map tooltip and the row. |
| **Total** | | **13/20** | **Acceptable (significant work needed)** |

**Detector (Assessment B):** `impeccable detect` on the served HTML returned exit 2 with 2 warnings:
- `flat-type-hierarchy`: "body 16px, h2 18px, h1 22px (largest adjacent step 1.22:1)". **Confirmed**; this is the root cause of the missing focal point.
- `layout-transition`: `transition: width` on `.bar i`. **Real but minor.**

The detector found no anti-patterns of the generic-AI kind (no gradients, glass or emoji). The page is restrained, which is good. It is only restrained to the point of saying nothing.

**Design specificity:** low. Swap the 13 labels and this could be any job runner. Nothing visual says *cars*, *two sources must agree* or *a gated database write*. The only product-specific artefact, the trust story, is text in a modal.

---

## 2. Top 10 problems, ranked by impact

### 1. The page never says what it is or why it matters. (b, critical)
- **What:** The header is `kbpipe` plus "Knowledge base: free · fingerprint b15b7dcb" [02].
  - The default first screen is the Start form, "What do you want to run?" [02]. A reload also lands there.
  - The word "car" does not appear anywhere on the first screen.
  - The plan's "plain-language header" (PLAN §Build result) became a status line, not a statement.
- **Why:** A visitor reads "kbpipe", "knowledge base", "fingerprint" and three radio buttons, and concludes "some internal script launcher". The essence (a car database refreshed from public sources, every changed number cross-checked, written only through safety gates) is two clicks away, in a dialog.
- **Fix:**
  - Make an **Overview/Run** view the default landing, and turn Start into a "New run" button that opens the form.
  - Add a one-line product statement under the title, for example: *"Keeps CarRec's database of 832 Indian car variants current: reads 4 car sites and maker brochures, cross-checks every changed number, and writes only through safety gates."*
  - Follow it with a **proof strip** of 3–4 numbers: variants in the KB · last refresh (date, outcome) · numbers checked last run (and % agreeing) · runs since the last incident.

### 2. No focal point: a flat type scale and a map that eats the screen. (a+b, high)
- **What:**
  - The detector found the type flat: seven sizes, 13/14/15/16/18/19/22 px; stage names 13 px, phase titles 15 px, the page title 22 px.
  - At 1280×800 the map takes y 80–440, and the Now card starts at y 462 [19].
  - Every element is a bordered rounded box: phases, nodes, cards, every Details toggle.
- **Why:** The eye has nowhere to land. The most important sentence on the page ("Collecting review scores: model 90 of 105") is 19 px, only 3 px larger than body text. A visitor scans 13 identical tiles and learns nothing. The owner has to read to find the state.
- **Fix:**
  - Use a real scale: **13 / 15 / 18 / 24 / 32** (about 1.25–1.33 per step).
  - The run status sentence goes to 28–32 px, semibold; the run title to 24 px; stage names to 15 px.
  - Shrink the map to a single **flow rail** about 120–140 px tall (§5) and put the run card first.
  - Remove borders from everything except the run card and dialogs; use spacing and one surface tint for grouping.

### 3. Two cards say the same thing, and the idle one contradicts itself. (a+b, high)
- **What:** When idle, finished or stopped, the Now card shows "Look only · the knowledge base will not be written" and a "Start a run" link. Directly under it, the result card says "Look only · finished · knowledge base unchanged" [03][16][18].
  - In the stopped state, "Start a run" competes with **Resume** [16].
  - During "Starting..." the Now card disappears entirely [13].
- **Why:**
  - Duplication doubles reading and weakens the outcome.
  - "will not be written", in the future tense after the run has ended, reads as a mistake.
  - Two next steps in the halted state blur the one you want: Resume.
- **Fix:** Merge them into **one Run card** with four states:
  - starting: skeleton plus the "Starting…" sentence;
  - running: sentence, bar, ETA, Stop;
  - halted: why, plus Resume as the single primary action;
  - finished: outcome headline, totals, before → after.

  The mode badge stays in the card header in every state.

### 4. Trust is claimed in prose, not shown as evidence. (b, high)
- **What:**
  - The safety model (one run at a time, backup, one transaction, hash before and after, look-only never writes) is only in the "How it works" dialog [09].
  - On the page, the proof is `Knowledge base fingerprint: b15b7dcb → b15b7dcb (unchanged)` [03].
  - The run never shows "backup written ✓", "gates passed ✓", "41 of 41 numbers agreed", or a sample of what changed.
- **Why:** Audience (b) is asked "why is this trustworthy?" and there is nothing to point at. A hash means nothing to a professor or a recruiter. A visible chain of checks that each lit up green means everything.
- **Fix:** Add a **Safety gates** strip, drawn as a gate on the rail between "Check" and "Write" and listed in the run card:
  - KB free (lock) → backup taken → numbers cross-checked (N of M agree) → one transaction → fingerprint verified;
  - each item has a status icon and a plain word;
  - for look-only runs the write gates show "not needed: look only", with a lock icon.

  Replace the hash line with *"Knowledge base unchanged (verified by fingerprint)"*, with the hash in small mono on hover or focus.

  Optionally, in the result card, list "3 examples of what changed": model, field, old → new, source. This is the single most persuasive thing you can show.

### 5. Writing runs look exactly like look-only runs at the decision point. (a, high, safety-relevant)
- **What:**
  - "Weekly refresh" selected gets the same orange card and the same orange "Start weekly refresh" button as "Look only" [02 vs 10].
  - The confirmation dialog [11] says "Write the production knowledge base" but does not show the DB **path**. This panel was pointed at a scratch copy, so the wording was false there, and in a misconfiguration it would not reveal which file is about to be written.
  - Its LLM line is the same for every preset ("…the full update also uses Sonnet and Opus").
  - It uses CLI wording ("unless --no-pr is set").
  - Under More options, "Skip preflight" (the safety check) and "No verifier" are plain checkboxes with no warning [12].
- **Why:** The riskiest choice on the page carries no visual weight. Showing a recruiter "it confirms before it writes" is weakened when nothing looked different until the modal.
- **Fix:**
  - Give look-only the calm token (green, eye icon), including its button.
  - Give write presets a distinct "writes" treatment: a pencil/database icon, the button labelled **"Start: writes the knowledge base"**, and a thin accent band across the header while a write run is live.
  - In the dialog, add a **Target** row (the DB path, abbreviated, with its SHA-1), make the LLM line specific to the preset, and turn `--no-pr` into "unless 'No pull request' is ticked".
  - Put a warning hint beside "Skip preflight" and "No verifier" ("turns off a safety check"), or move both behind a second "Expert" disclosure.

### 6. The stage list is long, uniform and mostly empty. (a, medium-high)
- **What:**
  - 13 rows of about 70 px each, every one with a full-width "Details" toggle, including the 8 skipped stages, which have nothing behind them [06][22].
  - The page is 2,708 px tall at 1280 px.
  - The log, the owner's real debugging tool, is at the very bottom [07].
- **Why:** The owner scrolls past noise to find the one stage that matters. The visitor sees a wall.
- **Fix:**
  - One compact line per stage: icon · name · key chip · duration.
  - Expand only the running, failed or stopped stage by default.
  - Fold all skipped stages into one line: "8 stages skipped: Brochures, Review notes, … (by your choice)".
  - Show "Details" only when there is detail text.
  - Put the log in a collapsible "Log" panel next to the stage list on wide screens (two columns at ≥1200 px), or open it by default only while a run is going.

### 7. Some numbers mislead. (a+b, medium-high)
- **What:**
  - "4. Review scores · done · **0 models read**" [04][21], while the log shows it walking "model 63 of 105…" (all were inside the 90-day cache).
  - Stage 2 shows "4 new models / 41 blanks found / 0 values to change / KB unchanged". "3 variants to add" is dropped by the 4-chip cap (`stage_chips` slices to `[:4]`, `panel.py:189`), yet the totals card shows "3 variants to add" [03].
  - "41 blanks found" is unexplained (empty cells that the sites can fill).
- **Why:** A number that looks wrong destroys trust faster than no number. "0 models read" reads like a failure. And a visitor cannot reconcile the row with the totals.
- **Fix:**
  - Reviews: "105 models checked · 0 re-read (all up to date)".
  - Rank chips by importance and never drop a *change* count. Drop "KB unchanged" from the row, since the card already says it.
  - Word blanks as "41 empty values can be filled".

### 8. Internal names, paths and commands leak into the page. (b, medium)
- **What:**
  - The skip checkboxes use stage ids: "preflight, specs, … text, saved, … pr" [12].
  - The preflight warning shows a raw absolute path: "app_repo /private/tmp/…/noapp is not a git checkout; stages 8-11 will fail" [04].
  - The halt card prints `./bin/kbpipe update --resume --label audit1` [16].
  - The footer says "LLM calls today: gemini_alt 112/3000" [02].
  - The run title is "Update uitest2" / "Update audit1".
- **Why:** Every leaked identifier tells a visitor that this is an engineer's console, and it forces the owner to translate.
- **Fix:**
  - Use the map's short names everywhere.
  - Rewrite warnings in plain words with the path in a monospace sub-line: "The app folder isn't a git checkout, so Export, App checks, Project pages and Pull request will fail."
  - Move the CLI command behind the Copy button, with no visible command text.
  - Give the quota line a label: "AI quota today: Gemini 112 of 3,000 calls".
  - Title runs by date: "Update of 11 Dec, 21:15 · audit1".

### 9. The map is hard to read and its states blur together. (a+b, medium)
- **What:**
  - Node names are 13 px, status icons 15 px and markers 13 px [05].
  - Done, skipped and pending differ by a small icon and a dashed border [19][20].
  - Stages you chose to skip draw as *pending* while the run goes [13][14].
  - The four phases are separate boxes with no connection, so the flow is implied by reading order only.
  - The 2-column "Publish" box packs 5 nodes with "Report" full width [03].
  - Descriptions are tooltip-only.
- **Why:** This is meant to be the essence diagram, and it reads as a grid of buttons. A visitor sees no direction, no inputs and no outputs.
- **Fix:** Redraw it as a horizontal **rail** (§5):
  - inputs on the left (car sites, brochures, review sites, saved pages);
  - phases as labelled segments on one line, with stage dots or pills on it;
  - the safety gate as a distinct glyph before the write;
  - outputs on the right (knowledge base, app pull request).
  - Status should be carried by fill: done = solid, running = ring with a pulse, skipped = hollow and small, failed = solid danger with ✕.
  - Markers appear only where they carry risk: a "writes KB" icon on writing stages, a GitHub icon on the PR.
  - Read the planned skips from the run's opts so they show as skipped from the start.

### 10. History lists runs but tells no story. (b, medium)
- **What:**
  - The columns are When / Mode / What happened / KB fingerprint.
  - Every row says "Finished · knowledge base unchanged" and then "unchanged · b15b7dcb" again [08].
  - It shows no counts, no duration and no trend.
- **Why:** "It has run 40 times, wrote 1,200 values, and never broke the KB" is the strongest trust statement you can make, and History is where it should live.
- **Fix:**
  - Columns: When · Mode · Result (chips: "4 new models, 41 filled") · Duration · Gates (✓).
  - Above the table, add a summary line: "N runs since <date> · X values written · 0 failed writes · last write <date>".
  - Optionally, an Airflow-style **grid**: rows are runs, 13 small squares per row coloured by stage status. It shows reliability at a glance.

---

## 3. The 10-second test

**What an outsider gets today** (first screen at 1440×900, dark [02]):
> "kbpipe" (a name that means nothing) · "Knowledge base: free · fingerprint b15b7dcb" (free of what? a hash?) · "What do you want to run?" · three options: Look only / Weekly refresh / Full update, with sentences about "the KB", "a pull request", "Claude allowance", "Sonnet and Opus" · an orange button.

They understand: *it is a tool that runs some job against some "knowledge base", in three modes, one of which only looks.* They do **not** learn:
- that it is about cars;
- where the data comes from;
- what is checked or why it is safe;
- whether it has ever worked.

If the owner clicks to Progress [03], they get 13 small tiles, a legend of icons, and a hash arrow. That's better, but still not *the point*.

**What they should understand in 10 seconds:**
1. **What:** it keeps a car recommender's database of N Indian car variants up to date, automatically.
2. **How:** it reads car sites and maker brochures → cross-checks every changed number (two sources plus AI, brochures win) → writes through safety gates → opens a pull request on the app for human review.
3. **Why trust it:** a visible chain of gates (backup, one transaction, fingerprint verified), look-only by default, nothing merged automatically, and a record: "N runs, 0 broken writes".
4. **Now:** the state of the latest or current run, in one large sentence.

The redesign below is built so that items 1–4 occupy the top 450 px.

---

## 4. Accessibility (WCAG 2.1 AA)

**Summary:** 11 issues: 0 blocking, 6 major (AA failures or near-failures), 5 minor. The basics are good:
- `lang`, a visible 3 px focus ring (5.3:1 light, about 9:1 dark);
- `<dialog>` with focus moved in and returned on Escape;
- `role="log"` on the log;
- status always has an icon plus a word, never colour alone;
- `prefers-reduced-motion` honoured for the pulse and the bar.

### Perceivable
| # | Issue | WCAG | Severity | Fix |
|---|---|---|---|---|
| 1 | Light theme `--neutral` #8a8d94 is used for the status words "– pending" / "– skipped" (14 px) and the node numbers: **3.05:1** on `--bg`, **3.32:1** on white. Dark `--neutral` on `--surface` is **4.27:1**. | 1.4.3 | Major | Darken light `--neutral` to about #6b6e75 (≥4.6:1). Use `--ink-3` for text and keep `--neutral` for icons only. |
| 2 | Input and select borders (`--line-strong` #cbc5b8 on #f7f5f0 / #fff): **about 1.6–1.7:1**. In dark, #44474e on #1b1d21 is **1.8:1**. Text fields are identified only by that border. | 1.4.11 | Major | Field borders ≥3:1: about #8f897c light, #6a6d75 dark. |
| 3 | "Off" markers (`.mk .off`, opacity .45) at **1.9:1** light and **2.4:1** dark, used to convey "this touch is disabled in this run". | 1.4.11 | Minor | Don't encode meaning in opacity: hide disabled markers, or strike them through with a text alternative (already in `aria-label`). |
| 4 | Phase descriptions, legend and chips are at 13 px. They pass contrast but are small for meaning-bearing text. | (1.4.4 OK) | Minor | 14–15 px minimum for any sentence. |

### Operable
| # | Issue | WCAG | Severity | Fix |
|---|---|---|---|---|
| 5 | `role="tablist"` / `role="tab"` have no arrow-key navigation, no `aria-controls`, and every tab is a tab stop. This is a role promise without the behaviour. | 4.1.2 / 2.1.1 (pattern) | Major | Implement the APG tabs pattern (roving `tabindex`, ←/→/Home/End, `aria-controls`), or drop the tab roles and use plain buttons with `aria-current`. |
| 6 | Focus order on Progress: 13 map buttons come before the first action ("Start a run" is stop 18; Stop sits behind the same 13). | 2.4.3 | Minor | Put the run card before the map in DOM order, or add a "Skip to current run" link. |
| 7 | Small targets: "Summary" / "Review file" links 61×17 and 69×17 px, the "Show raw lines" checkbox 13×13, the fingerprint `span` 63×15, "How it works" about 20 px tall. | 2.5.5 is AAA; 2.5.8 (2.2 AA) asks 24 px | Minor | Pad links and checkboxes to ≥24 px (44 px ideal); make the label the hit area. |
| 8 | The fingerprint `<span tabindex="0" title=…>` is focusable but not interactive, and appears 3 times on the page. | 2.4.3 / 4.1.2 | Minor | Either make it a "Copy fingerprint" button or remove `tabindex` and give the full SHA as visible small text. |

### Understandable / Robust
| # | Issue | WCAG | Severity | Fix |
|---|---|---|---|---|
| 9 | `#kbline` and `#nowline` are `aria-live="polite"` and rebuilt on every poll (2 s while running). `#kbline` rebuilds its text including an `.sr` span with the full 40-character SHA-1. Screen readers re-announce "Knowledge base: free · fingerprint … b15b7dcb5017db48…" and "model 57 of 105…" continuously. | 4.1.3 | Major | Only write into a live region when the *text changes*. Announce stage changes and the outcome, not every model tick (for example every 10th model, or on stage change). Take the SHA out of the live region. |
| 10 | Preset radios carry `aria-label="Look only"`, which **overrides** the visible label, so the description ("Reads the sites…; writes nothing") is never announced. Skip checkboxes duplicate their `<label>` with an `aria-label` of the internal id ("Skip pr"). | 1.3.1 / 4.1.2 | Major | Remove the redundant `aria-label`s. Tie each description with `aria-describedby`. Label checkboxes with the plain stage names. |
| 11 | The progress bar is a bare `<div><i>`, with no `role="progressbar"` / `aria-valuenow` / `aria-valuemax`. | 4.1.2 | Minor | Add the role and values (or use `<progress>`). |

**Not tested:** VoiceOver live pass, and 200% zoom (at 375 px wide, which approximates 400% reflow, nothing overflowed).

---

## 5. Proposed direction

**Principle:** *The top of the page proves; the middle operates; the bottom explains.* This is still Operate mode in the existing visual world: same warm-paper and charcoal palette, system font, no CDN, no build, and the security model untouched (no endpoint or behaviour change; the only server-side additions would be read-only fields in `/api/progress` and `/api/history`).

### Layout
- **Default view = "Run"** (renamed from Progress). The Start form becomes a **"New run"** button at the top right that opens a sheet or `<dialog>`. History stays a tab.
- At ≥1200 px, below the hero: a **two-column** body.
  - Left (about 62%): Run card, then stage list.
  - Right (about 38%): Safety gates, then a "What changed" sample, then the log (collapsible).
  - Below 1200 px it stacks in that order.

### Hierarchy (one focal element per state)
1. **Hero (about 120 px):** "CarRec knowledge-base pipeline" (24 px) plus the one-sentence purpose (15 px, `--ink-2`), and a **proof strip** of four numbers in 24 px tabular figures with 13 px labels:
   - `832 variants`
   - `last refresh 11 Dec`
   - `98.6% numbers agree`
   - `0 failed writes in 41 runs`
2. **Flow rail (about 130 px):** the essence diagram, full width.
3. **Run card (the focal element):**
   - a 28–32 px sentence;
   - the mode badge;
   - bar and ETA;
   - **one** primary action per state (Stop / Resume / New run).
4. Everything else is secondary: 15 px, no borders, separated by spacing.

### Typography
- Scale 13 / 15 / 18 / 24 / 32; weights 400 / 600 / 700 only.
- `text-wrap: balance` on headings; `pretty` on descriptions.
- `-webkit-font-smoothing: antialiased`.
- Keep `tabular-nums`.
- Monospace only for hashes and paths, always secondary.

### How the pipeline story is told (the rail)
- **Inputs** at the left as small labelled sources: car sites · maker brochures · review sites · your saved pages.
- **One line** runs left to right through four labelled segments: **Find → Enrich → Check → Publish**. The 13 stages are pills on it (name 13–14 px, number above).
- A **gate glyph** (a shield or lock) sits between Check and the KB write. It is what visitors' eyes should stop on.
- **Outputs** on the right: the knowledge base (cylinder) and the app pull request ("you review").
- **Status by fill and shape:**
  - done = solid with ✓;
  - running = ring with a gentle pulse (token-based, dark-aware);
  - skipped = small hollow dot with a strike;
  - failed = solid danger with ✕;
  - stopped = amber with ‖.
- The "How it works" text becomes a 4-step caption strip that can be shown under the rail ("Show the story", on by default for first launch or demo mode), not a hidden modal.

### Progress / Run tab wireframe (1280 px, running write run)

The numbers in the hero (98.6%, 41 runs, the changed values) are placeholders for layout. Only the 832-variant count comes from the project notes; every real number must come from the KB or the run files.

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│ CarRec knowledge-base pipeline                                    [ New run ▸ ]  ◐ IST  │
│ Keeps 832 Indian car variants current from 4 sites + maker brochures. Every changed    │
│ number is cross-checked; nothing is written except through the safety gates.           │
│                                                                                        │
│   832            11 Dec 21:15        98.6%                 0                           │
│   variants       last refresh        numbers agree         failed writes (41 runs)     │
├────────────────────────────────────────────────────────────────────────────────────────┤
│ SOURCES        FIND            ENRICH            CHECK             ▣ GATE     PUBLISH       OUTPUTS │
│ car sites ─┐                                                                                       │
│ brochures ─┼──●─────●─────○────◉─────○────○──────○────○────────[🔒]────○──○──○──○──●──▶ KB  ▣      │
│ reviews  ──┤  1     2     3    4     5    6      7    8                9  10 11 12 13    app PR ⑂   │
│ saved    ──┘ Safety New   Bro- Review Rev. Saved Audit Export     backup App Pages PR Photos Report │
│              check  cars  chures scores notes pages            1 txn  checks                       │
│                                                                fp ✓                                 │
├───────────────────────────────────────────────────────┬────────────────────────────────┤
│ ✎ WRITES THE KNOWLEDGE BASE          stage 4 of 13     │ SAFETY GATES                    │
│                                                        │ ✓ KB free, locked for this run  │
│ Collecting review scores —                             │ ✓ Backup taken  21:15           │
│ model 90 of 105 (MG Comet EV)                          │ ✓ Fingerprint noted  b15b7dcb   │
│ ███████████████████████████████░░░░░░  86%             │ ○ Numbers cross-checked         │
│ this stage 6 s · run 10 s · about 1 min left           │ ○ One transaction               │
│                                                        │ ○ Fingerprint re-verified       │
│ [ Stop after this model ]                              ├────────────────────────────────┤
├───────────────────────────────────────────────────────┤ WHAT CHANGED SO FAR            │
│ STAGES                                                 │ Hyundai Alcazar  price  →  ₹…   │
│ ✓ 1 Safety check      24 GB free                  0 s  │ Tata Nexon  boot  blank → 382 l │
│ ✓ 2 New cars & specs  4 new models · 41 filled ·  3 s  │ … 39 more   (open review file)  │
│                       3 variants added                 ├────────────────────────────────┤
│ ◉ 4 Review scores     105 checked · 0 re-read    6 s…  │ LOG  (live)          [raw ☐] ▾  │
│ ○ 5 Review notes · 6 Saved pages · 7 Audit …  pending  │ 21:15:57 model 90 of 105 …      │
│ – 4 stages skipped by you: Brochures, Export, …   ▸    │ 21:15:57 Hyundai Aura: fresh …  │
└───────────────────────────────────────────────────────┴────────────────────────────────┘
```

Idle or finished: the run card becomes the result ("✓ Finished · wrote 41 values · pull request #71 · KB verified"). The gates column shows all green ticks, and "What changed" shows the real sample.

Halted: the run card carries the halt reason and a single **Resume** button. The CLI command sits behind "Copy command".

### Comparison with known run dashboards (ui-compare, from conventions)
- **GitHub Actions run page:**
  - a run header with status, trigger and total duration;
  - a summary **graph of connected job pills**, each with an icon and duration;
  - steps collapsed except the failing one;
  - skipped jobs greyed and non-expandable.
  - **kbpipe differs:** boxes without connectors, Details on every stage including skipped ones, no durations on the map.
- **Vercel deployments:**
  - one huge status ("Ready", "Building") with duration as *the* focal element;
  - the log collapsed by default;
  - a clear "Promote / Redeploy" primary action.
  - **kbpipe differs:** a 19 px status line and duplicated cards.
- **Airflow grid view:** runs × tasks as small coloured squares, so reliability over time is visible at a glance. **kbpipe's History** has no such view.
- **Dagster:** asset lineage (inputs → assets) plus a run timeline. kbpipe can borrow the **sources → KB → app** framing for the rail, which is exactly the story audience (b) needs.
- **What all four do that kbpipe doesn't:** one dominant status, edges between steps, and durations on the graph.

---

## 6. Quick wins versus larger changes

### Quick wins (CSS, copy and small JS; about half a day, no server change)
1. Darken light `--neutral` (#8a8d94 → about #6b6e75) and field borders to ≥3:1 (§4 #1, #2).
2. Type scale 13/15/18/24/32: `.nowline` to 28 px, h1 to 24 px, node names to 14 px, phase text to 14 px (§2 #2).
3. Hide the idle Now card when a result card exists; drop "Start a run" when Resume is shown; keep the Now card skeleton during "Starting..." (#3).
4. Show "Details" only when a stage has result text; fold skipped stages into one line (#6).
5. Look-only versus write styling on preset cards and the Start button; button label "Start: writes the knowledge base" (#5).
6. Plain stage names in the skip checkboxes; a warning hint on "Skip preflight" and "No verifier" (#5, #8).
7. Reword "0 models read" → "105 checked · 0 re-read"; raise the specs chip cap or drop "KB unchanged" from rows so "variants" shows (#7).
8. Live regions: write only on text change; take the SHA out of `#kbline`'s live text (§4 #9).
9. Remove the redundant `aria-label`s on radios and checkboxes; add `aria-describedby` and `role="progressbar"` (§4 #10, #11).
10. Pulse colour from a token (dark-aware); progress bar `transform:scaleX` instead of `width`.
11. Land on Progress when a run is active or finished in the last 24 h.

### Larger changes (a spec, coder, reviewer; 1–2 days)
1. **Hero with a purpose sentence and proof strip.** Needs read-only `/api/progress` or `/api/summary` fields: variant count from the KB (read-only query), last refresh, last audit accuracy, run counts. No new process-starting endpoint (#1).
2. **Flow-rail map** replacing the phase boxes: sources → 13 pills → gate → outputs, with planned skips read from `opts` (#9).
3. **One Run card** with four states (#3).
4. **Safety-gates panel** driven by existing stage data (preflight lock and fingerprint, write backup, transaction and fingerprint after) (#4).
5. **"What changed" sample**, the first N rows of the run's review or changeset file. Read-only, through the existing `/file` containment (#4).
6. **Two-column layout** at ≥1200 px with the log in the side column (#6).
7. **History with results, duration and gates**, plus a summary line and an optional runs × stages grid (#10).
8. **Start as a "New run" sheet**; Overview as the landing (#1).
9. **APG-correct tabs** and DOM order with the run card before the map (§4 #5, #6).
10. A **"Show the story"** caption strip under the rail for demos, replacing the hidden "How it works" modal as the primary explainer (the dialog can stay).

**Suggested order:** do quick wins 1–9 first (they remove most of the owner's day-to-day friction and all the AA failures). Then do larger changes 1–4 together: they are the ones that make a visitor "get it", and they share the hero, rail and card layout. Larger changes 5–10 follow.
