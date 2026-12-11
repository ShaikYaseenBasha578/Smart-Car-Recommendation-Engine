# Plan: kbpipe panel UI, version 3 (from the UI audit), 2026-12-11

Status: **approved by the owner 2026-12-11 ("Approve, New run sheet")**: D1 yes; D2: Start becomes a "New run" sheet and the page lands on the Run view.

**Why:** the owner said the panel "still isn't up to the mark". An independent audit agent reviewed it (impeccable critique + audit, ui-review, design-critique, an accessibility review, make-interfaces-feel-better, and a comparison with GitHub Actions, Vercel, Airflow and Dagster). The full report, with 23 screenshots, is `knowledge_base/reports/kbpipe/PANEL_UI_AUDIT_2026-12-11.md`.

## Audit verdict
The panel works but doesn't communicate. It scores 23/40 on the usability heuristics and 13/20 on the technical audit.
- **No purpose:** the first screen never says it is about cars, or why the pipeline can be trusted.
- **No focal point:** the type scale is flat (7 sizes between 13 and 22 px), and 13 equal tiles take 58% of the screen.
- **Duplicates and contradictions:** two cards say the same thing, and the idle card still says "will not be written" after a run has ended.
- **Trust is claimed, not shown:** the safety gates live only in a hidden dialog.
- **Write and look-only runs look the same** at the moment you choose one.
- **Misleading numbers:** "0 models read" when 105 were checked, and "3 variants" is dropped from the stage row.
- **Accessibility:** 6 major issues, 5 of them WCAG AA failures (grey text at 3:1, input borders at 1.6:1, screen readers re-announcing every 2 s, labels hiding the descriptions, a progress bar with no role); the sixth is tabs without arrow keys.

## Proposed design
Principle: **the top proves, the middle operates, the bottom explains.**

1. **Hero.**
   - Title: "CarRec knowledge-base pipeline".
   - One sentence: it keeps N Indian car variants current from car sites and maker brochures, cross-checks every changed number, and writes only through safety gates.
   - A **proof strip** of 4 real numbers: variants in the KB, last refresh, how many checked numbers agreed in the last run, and "0 failed writes in N runs".
2. **Flow rail** (replacing the boxes): sources (car sites, brochures, review sites, your saved pages) → one line through Find → Enrich → Check → **safety gate** → Publish → outputs (knowledge base, app pull request for you to review).
   - The 13 stages are pills on that line, with their durations.
   - Status shows by fill and shape, not colour alone.
   - Under the rail, a 4-step "story" caption that you can switch on when showing someone.
3. **One Run card**, the focal point:
   - a 28–32 px sentence;
   - a mode badge;
   - the bar and the time left;
   - **one** main button per state: Stop, Resume or New run.

   It replaces the two duplicate cards.
4. **Side column** at ≥1200 px wide:
   - **Safety gates**, a live checklist from existing stage data: KB free and locked → backup → fingerprint noted → numbers cross-checked → one transaction → fingerprint re-verified.
   - **"What changed"**, the first rows of the run's review file.
   - **The log**, collapsed by default.
5. **Stage list:**
   - skipped stages are folded into one line;
   - "Details" appears only where there is something to show;
   - the numbers are correct ("105 checked · 0 re-read").
6. **Start becomes a "New run" sheet**, opened from a button at the top right, and the page lands on the Run view.
   - Write presets look clearly different: a warning style, and the button reads "Start: writes the knowledge base".
   - The confirmation dialog names the exact database file.
   - "Skip preflight" and "No verifier" carry warnings.
7. **History:** result, duration and KB change per run, a summary line ("41 runs · 0 failed writes"), and a small runs × stages grid that shows reliability over time.
8. **Type and accessibility:**
   - a 13/15/18/24/32 type scale;
   - contrast fixes (grey text and field borders ≥ 4.5:1 and 3:1);
   - live regions announce only real changes;
   - proper tabs (arrow keys) or plain buttons;
   - the run card comes before the map in keyboard order;
   - progress bar role and values;
   - 24 px minimum hit targets.

## Where the proof numbers come from (safety)
- **Run files only:** `state.json`, `run.json` (which already holds `coverage_before`, the variant counts) and `RUN_SUMMARY.md` of past runs in `runs_dir`.
- **The panel never queries the knowledge base.** Today it only takes its fingerprint, and that does not change. No new endpoint starts anything.
- **Nothing is invented:** a number that isn't in the run files is left out. The audit's wireframe numbers (98.6%, 41 runs) were placeholders.

## Process
1. Spec, written by me (Opus), with impeccable.
2. `coder` (Sonnet) builds it.
3. Live check on the scratch KB copy at 1440, 1280 and 900 px, in both themes.
4. **The same audit agent re-audits it** (target: no AA failures, heuristics ≥ 32/40).
5. Independent `reviewer` (Opus) checks safety and security.
6. Commit on `kb/kbpipe`. No production writes at any point.

## Decisions for you
- **D1:** approve the design above?
- **D2:** Start becomes a "New run" sheet and the page lands on the Run view (recommended), or keep Start as the first tab?

## Build result (2026-12-11)

**Built:**
- **Hero:** a purpose sentence and proof numbers, all taken from run files (the panel never opens the KB).
- **Flow rail:** sources → Find → Enrich → Check → safety gate → Publish → outputs, with a story strip.
- **One Run card** with states: idle, starting, running, halted and finished.
- **Side column:** a safety-gates checklist and "what changed".
- **"New run" sheet**, with write presets clearly marked.
- **History** with a summary line and a runs × stages grid.
- **Accessibility:** APG tabs, announcements and focus handling, contrast fixes.

**Results:**
- **UI re-audit** (independent agent; impeccable critique/audit, ui-review, accessibility review): round 1 30/40 with 1 AA failure, round 2 **33/40 with no WCAG 2.1 AA failures** (v2 scored 23/40). Report: `knowledge_base/reports/kbpipe/PANEL_UI_REAUDIT_V3_2026-12-11.md`.
- **Safety and security review** (`reviewer`, Opus): round 1 FAIL on truthfulness. A failed write could still show gates as passed, a look-only staging count reached the hero, and a quota-skipped verifier was shown as "not needed". All were fixed. Round 2 found two cap regressions, which were fixed. Round 3 **PASS**.
- **Tests:** kbpipe tests 310 passed.
- **Screenshots:** `knowledge_base/reports/kbpipe/panel_ui_v3_2026-12-11/`.

**Remaining cosmetic items:**
- "Safety check" is truncated in its rail pill.
- Stage and proof details are available only as tooltips.
- On mobile the rail could collapse into one line.
