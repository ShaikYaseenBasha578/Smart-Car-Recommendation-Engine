# Spec: kbpipe panel UI, version 3

**Approved plan:** `PLAN_KBPIPE_PANEL_UI_V3_2026-12-11.md`. The owner approved it on 2026-12-11, with Start as a "New run" sheet.

**The audit behind it:** `knowledge_base/reports/kbpipe/PANEL_UI_AUDIT_2026-12-11.md`. Read **all** of it, in particular:
- §2, the 10 problems;
- §4, the accessibility table (every item must be fixed);
- §5, the direction, the typography and the wireframe;
- §6, the quick wins (all 11) and the larger changes (all 10).

This spec only adds constraints and decisions on top of those documents. Build what they describe.

**Builder:** `coder` (Sonnet). No Gemini or agy.

**Worktree:** `~/carrec_worktrees/kb-kbpipe`, branch `kb/kbpipe`.

## Hard constraints (unchanged from v2)
- **No production access.**
  - Never touch `~/Car_recommender_app/Flask Based App with Used Cars Function/knowledge_base/carrec_kb.db`.
  - Never touch `knowledge_base/runs/` or the owner's panel (port 55988).
  - Never run `kbpipe update`, `run` or `panel` on the default config.
  - Tests only with `.venv-kbpipe/bin/python -m pytest kbpipe/tests -q`, and all 285 must keep passing. Do not commit.
- **Server security unchanged.**
  - 127.0.0.1 only, the token, and the Host and Origin checks;
  - the allow-listed spawns and the 428 confirmation for writes;
  - `/file` containment and the Content-Length checks.
  - No new endpoint may start a process. New data may only come as **read-only fields** in `/api/progress`, `/api/history` or `/api/status`, or one new read-only GET `/api/overview`, guarded by the token like the rest.
- **The panel never opens the knowledge base.** It still only hashes the file and runs the lsof check. Every proof number comes from run files under `runs_dir`:
  - `<sub-run>/run.json` holds `coverage_before` / `coverage_after` (`makes`, `models`, `variants`, `cells_filled`, `cells_possible`) and `verify.overall` (`n`, `match`, `mismatch`, `accuracy`);
  - update `state.json` holds the stages, the halt and the `kb_sha1_*` values;
  - write records are in the stage data (`wrote`) and `run.json` `write`.
- **Every number names where it comes from**, in its label or tooltip. For example: "1,619 variants · as of the run on 11 Dec". A number that isn't available is left out, never invented and never 0 by default.
- **Write counts:**
  - "failed writes" = runs where a write was attempted and did not finish cleanly (find the right signal in the code; if there is none, show "writes: N, all verified" only when every write run has `sha1_after` recorded);
  - "runs" = updates in History.
- **One self-contained page:** no CDN, no external fonts, no build step. Keep the existing palette and refine it per audit §4 (contrast). Light and dark themes.
- **Impeccable, Operate mode:**
  - no gradients, glass or emoji;
  - inline SVG icons;
  - honour `prefers-reduced-motion`;
  - status always shown by shape or word as well as colour.

## Decisions
1. **Views:** the header holds the hero. Below it are two views, **Run** (the default) and **History**, built as an APG-correct tablist (arrow keys, roving tabindex, `aria-controls`). A **"New run"** button at the top right opens the Start form in a `<dialog>` sheet with the same options as today.
   - **Look-only and write presets:** look-only is calm. Weekly refresh and full update use the warning style, and the primary button reads "Start: writes the knowledge base".
   - **Write confirmation:** the dialog also shows the database file path from config (the path only, from the config; the KB is not opened).
   - **Risky options:** "Skip preflight" and "No verifier" carry an inline warning line.
   - **Labels:** skip checkboxes are labelled with the plain stage names.
2. **Landing:**
   - when a run is active, or one finished or halted in the last 24 h, the Run view shows it;
   - with no runs at all, the Run view shows the hero, the rail and an empty run card with "Start your first look-only run" (it opens the sheet with Look only selected).
3. **Hero:**
   - the title "CarRec knowledge-base pipeline";
   - one purpose sentence (adapt the wording from audit §5);
   - a proof strip of up to 4 numbers in 24 px tabular figures with 13 px labels:
     - variants from the latest `coverage_after`, else `coverage_before`;
     - last refresh, meaning the last update that finished;
     - checked-number agreement from the latest run whose `verify.overall.n > 0`, shown as "x% of N checked numbers agreed";
     - write record.
4. **Flow rail:** this replaces the phase boxes, as in the audit wireframe.
   - **Sources on the left**, then one line through Find → Enrich → Check → **gate glyph** → Publish, then **outputs on the right**: knowledge base, and an app pull request ("you review").
   - **Stage pills:** 13 pills with number, short name and duration. Status by fill and shape (done ✓, running ring with pulse, skipped hollow with strike, failed ✕, stopped ‖). Planned skips come from opts.
   - **Clicking a pill** focuses its stage row.
   - **Narrow screens:** at <900 px the rail becomes a vertical list.
   - **Story caption:** a "Show the story" toggle under the rail with a 4-step caption strip (sources → cross-check → safety gate → app PR). It is on until dismissed, and the dismissal is kept in `localStorage`. The "How it works" dialog may stay as the longer version.
5. **Run card, the single focal element.**
   - **Four states:** starting, running, halted, finished.
   - **Content:** the status sentence at 28–32 px, the mode badge, and the bar as `role=progressbar` with `aria-valuenow`/`max`, animated with transform.
   - **Times:** stage and run time, and the time left (with the same rules as today).
   - **Exactly one primary action:**
     - Stop after this model / this stage;
     - Resume, with "Copy command" as a secondary link;
     - New run.
   - The old Now card and result card are both removed; this card replaces them.
   - **Starting:** keep the card skeleton with "Starting…".
6. **Side column** (≥1200 px; below that it stacks under the stages):
   - **Safety gates:** a live checklist from existing stage data, plus write records when a write happened.
     - The items: KB free and locked for this run (preflight) → backup taken → fingerprint noted → numbers cross-checked (verify) → one transaction → fingerprint re-verified.
     - A look-only run shows the write items as "not needed: look only".
   - **What changed:** the first 5 rows of the run's review or changeset file, read server-side with the existing path containment, and a link to the full file. If there is no file, the section is hidden.
   - **Log:** collapsed by default. Live regions are updated only when their text actually changes. Announce stage changes and the outcome, not every model.
7. **Stage list:**
   - skipped stages fold into one line ("4 stages skipped by you: …");
   - "Details" only where there is result text;
   - correct numbers ("105 checked · 0 re-read" instead of "0 models read");
   - no chip cap that hides a real count ("variants" must show).
8. **History:**
   - a summary line ("N runs · N wrote the KB · 0 failed writes");
   - per run: date, mode, result, duration and KB change;
   - a compact runs × stages grid (rows are runs, squares are stages; each square has shape and status, a title tooltip and accessible text).
9. **Type scale:**
   - sizes 13/15/18/24/32 only, and weights 400/600/700;
   - any sentence ≥14–15 px;
   - `text-wrap: balance` on headings.
10. **Accessibility:** every item in audit §4 is fixed, including contrast tokens, field borders ≥3:1, 24 px minimum targets, the focus order (run card before the rail in the DOM), redundant `aria-label`s removed, `aria-describedby` on the preset descriptions, and a non-interactive fingerprint (or a Copy button).

## Tests (add to the existing ones)
- **Overview numbers:**
  - from fixture run folders, the correct values and labels;
  - a missing field is omitted, not 0;
  - the code never opens the KB (assert no sqlite connect in panel.py).
- **History summary and grid data** from fixture updates.
- **"What changed" reader:** path containment holds, it returns the first 5 rows, and no file means a hidden section.
- **Page string checks:** roles (tablist, progressbar), no `innerHTML`, the type-scale sizes, and the warning texts on write presets. Plus `node --check` of the script.
- **Unchanged:** all security tests pass unchanged.

## Done when
- The tests pass.
- The main session's live check passes on the scratch KB at 1440, 1280 and 900 px, in both themes.
- **The re-audit by an independent agent** scores ≥32/40 on the heuristics and finds no WCAG AA failures.
- The reviewer passes it.
- **Report** (under 400 words): files changed, where each proof number comes from, anything not done.
