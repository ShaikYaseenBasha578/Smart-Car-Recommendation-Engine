# Plan: a control panel to start kbpipe and watch its progress (for owner approval)

Status: **proposed, not approved.** Nothing is built. The KB update from `PLAN_KB_UPDATE_2026-12-11.md` is paused at step 2 (waiting for Honda's server) by the owner's choice.

## What you asked for

You want to start the pipeline yourself, without asking Claude Code, and see which step it is on and how far it has got.

## What exists today

- `kbpipe update` and `kbpipe run` are terminal commands. `update` runs 13 stages and records each stage's status, times, KB hash and one-line result in `knowledge_base/runs/update_<date>/state.json`. Each stage also writes a `run.log`.
- `kbpipe/dashboard.py` builds a **static** presentation site (overview, pipeline, KB, engine). It reports on past runs. It cannot start anything and does not update while a run is going.
- The runner has **no lock**: two updates could start at once. It also has **no "stop" button**: Ctrl-C kills the process wherever it is.

## Proposal

A new command, **`./bin/kbpipe panel`**. It starts a small local web server (Python standard library only, no new package) and opens `http://127.0.0.1:<port>` in your browser. You close it with Ctrl-C or the panel's "Quit" button. Optionally, a double-click launcher `kbpipe-panel.command` in the repo root, which you can copy to your Desktop.

### Page 1: Start

- **Status strip:**
  - KB SHA-1 and last write (from `KB_CHANGELOG.md`).
  - Whether the KB is free: the same P11 holder and side-file check kbpipe already uses.
  - Today's remaining free LLM quota.
  - Whether a run is already going.
- **Three presets, each with a short explanation:**
  1. **Look only.** `update --no-write --quick`: nothing is written, pushed or opened. This is the default selection.
  2. **Weekly refresh.** `update --quick`: no Claude allowance used.
  3. **Full update.** `update`: brochures and review text use Sonnet and Opus.
- **Options under "More":** model cap, skip stages, `--no-pr`, `--no-verify`, run label.
- **Resume** the latest stopped update, and **Redo export** after you tick a review file. These are the same commands the README prints.
- **Confirmation before any write.** Any run without `--no-write` shows the exact command, the current KB hash, and what it may do: write the KB through the gates, push a branch, open a PR. It starts only after you confirm.

### Page 2: Progress (live, refreshed every 2 s)

- **The 13 stages as a vertical list.** Each shows its status (pending, running, done, failed, skipped, stopped on limit, stopped by you), start time, duration and one-line result. All of it comes from `state.json`.
- **Inside the running stage:**
  - For specs, it shows "model 34 of 108 (Toyota Innova Hycross)", counted from the stage's `run.log`. That log lists the models up front ("discover" line) and logs one "extract" line per model.
  - For other stages, it shows their own counter where the log has one; otherwise only elapsed time.
- **Log tail:** the last 200 lines, with stops and errors highlighted.
- **When it stops or ends:** the "Stopped?" advice and resume command from `UPDATE_SUMMARY.md`, links to the review file and summary, and the KB hash before and after.

### Page 3: History

Past updates and runs, read from `knowledge_base/runs/`: label, date, mode, result and hash change. Each opens its summary.

### Stop

**"Stop after this stage."** The panel leaves a request file in the update folder. The runner checks it **between** stages, so a stage that is writing the KB is never cut off. The update is recorded as `stopped_by_owner`, with the usual resume command. There is no "kill now" button. You keep Ctrl-C in the panel's terminal for emergencies, as today.

## Small runner changes this needs (`kbpipe/update.py`, tested)

1. **Lock.** A lock file in `runs_dir` holds the PID and label. A second `update` or `run`, from the panel or the terminal, refuses to start while the PID is alive. A lock left by a dead process is cleared, with a log line.
2. **Stop request.** Checked between stages. It halts with the kind `stopped_by_owner`, and `--resume` continues as it does after a limit stop.
3. **Live "running" status.** A stage is marked `running`, with its start time, when it begins. Today a stage is only marked when it ends.

Nothing else changes: the same stages, gates, P10/P11 code path in `write.py`, review file and PR stage. **The panel adds no new way to write the KB**: it starts the same command you would type, as a child process.

## Safety

- **Local only.** It listens only on 127.0.0.1. Every action needs a random token, generated per launch and placed in the page, so no other website or local page can trigger a run.
- **Fixed command list.** It runs `kbpipe` commands only from that list, never arbitrary text, with options checked against allowed values.
- **The KB is read only through kbpipe's own copy functions.** Hashes and holders are checked, and prod is never opened directly.
- **P7, P15 and the D5/D7 amendments are unchanged.** The panel cannot bypass held models or the review file.

## How it would be built and checked

- **Owner rules:** load the impeccable skill for the UI. `coder` (Sonnet) builds from a written spec, and `reviewer` (Opus) reviews before it is called done. Nothing under `knowledge_base/` goes to Gemini/agy.
- **Files:**
  - `kbpipe/panel.py`: the server, plus one self-contained HTML page with inline CSS and JS that loads nothing from the network.
  - runner changes in `kbpipe/update.py`, `__main__.py` (the `panel` command), the README section, and tests in `kbpipe/tests/`.
- **Tests:** lock, stop between stages, running status, token check, command allow-list, and progress parsing from saved logs.
- **Live check in the built-in browser, against a scratch copy of the KB** (`KBPIPE_PROD_DB` pointed at the copy):
  - start "Look only" and watch the stages advance;
  - press Stop and see it halt after the stage;
  - resume and see it finish.

  Screenshots go in the report. Prod is never written during the build, and its SHA-1 is checked before and after.
- **Delivery:** committed on `kb/kbpipe`, with no PR to `main` (the panel is a kbpipe tool, not part of the app). Rough size: one session.

## Owner answers (2026-12-11)

1. Form: a local web page (`./bin/kbpipe panel`).
2. Write runs: allowed, after the confirmation screen.
3. Stop: "stop after this stage" only.
4. Launcher: in the repo only.

Approval to build is asked separately.

## Questions for you (answered above)

1. **Form:** a local web page in your browser (recommended: no install, works with the existing code), or a native macOS app or menu-bar item (more work, needs packaging)?
2. **Write runs:** may the panel start runs that write the KB and push a PR, after the confirmation screen (recommended)? Or should it be limited to "Look only" and resume?
3. **Stop:** is "stop after this stage" enough (recommended), or do you also want an immediate stop that may leave a stage half done? Any KB write is still all-or-nothing in one transaction.
4. Should I also make the Desktop launcher (a file outside the repo), or keep it in the repo only?

## Build result (2026-12-11; owner said "Yes, build it")

**How to use it:**
- `./bin/kbpipe panel`, or double-click `kbpipe-panel.command`. It opens `http://127.0.0.1:8765/` in your browser.
- The README section "Control panel" explains each preset, stop and resume.

**Built:**
- `kbpipe/panel.py`: a local server plus one self-contained page. Its tabs are Start, Progress and History, in light and dark themes.
- `kbpipe/runlock.py`: one kbpipe run at a time. The lock is created atomically. It is taken by `update`, `run`, `apply-review`, `reviews` and `run --resume-audit`, and released only by the process that created it.
- `update.py`: "stop after this stage" (`STOP_REQUESTED`, halt kind `stopped_by_owner`, exit code 4). An old stop request never halts a fresh run.
- `kb.check_free`: the P11 holder and side-file check without hashing. `preflight` is unchanged.
- The `panel` command, the README section and 55 new tests. The kbpipe suite is 248 passed (193 before).

**Process:**
- The spec is in `SPEC_KBPIPE_PANEL_2026-12-11.md`. `coder` (Sonnet) built it from that spec.
- The main session (Opus) ran a live check in the built-in browser. It found that the Progress tab lost runs with custom labels, that a stop request with no stage left was never cleared, that form controls had no names, and some copy issues. All were fixed.
- `reviewer` (Opus) first returned FAIL. Findings:
  - Redo export of a write run with `--no-pr` skipped the confirmation.
  - The lock was not atomic.
  - Smaller items: a stop-file race, `.` labels, a bad Content-Length.

  All were fixed, and a re-review returned PASS. Its two remaining low findings were fixed by the main session: a stale-lock takeover race (with a test) and the one-second stop timestamp.

**Live check:**
- It ran on a scratch, hash-checked copy of the KB (`KBPIPE_PROD_DB` and `KBPIPE_RUNS_DIR` pointed at scratch), using look-only runs capped at 2–3 models.
- Checked: start; live stages; the "Model 3 of 3 · Honda Amaze" counter; stop after the specs stage (halted before Reviews as `stopped_by_owner`, with the request kept as a record); Resume (continued from Reviews to the end); the write-confirmation dialog (cancelled); the "label already used" error; History; light and dark themes.
- Production KB SHA-1 was `b15b7dcb…` before and after; no side files.
- Screenshots are in `knowledge_base/reports/kbpipe/panel_2026-12-11/`.

**Known limits:**
- The specs counter's total can overstate when unchanged models are skipped without an extract line.
- The panel has no "kill now" button, by your choice; Ctrl-C in the terminal running the run remains available.
- A run started from the panel keeps going if the panel is closed. Open the panel again to see it.
