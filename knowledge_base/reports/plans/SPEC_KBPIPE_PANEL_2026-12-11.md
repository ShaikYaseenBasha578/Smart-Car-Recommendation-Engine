# Build spec: `kbpipe panel` (owner-approved plan PLAN_KBPIPE_CONTROL_PANEL_2026-12-11.md)

Repo: `~/carrec_worktrees/kb-kbpipe`, branch `kb/kbpipe`. Do not commit (the main session commits). Do not touch `scratch/temp_resolver*.py`, `main`, the remote, the app repo or the deploy.

## Hard rules
- Never run kbpipe, pytest or any repo script against the production KB (`~/Car_recommender_app/Flask Based App with Used Cars Function/knowledge_base/carrec_kb.db`). Tests use temporary folders and fake stages. Run tests only with `.venv-kbpipe/bin/python -m pytest kbpipe/tests -q` from the worktree root, never plain `pytest` from the repo root.
- Standard library only (plus what `kbpipe/requirements.txt` already has). No network loads from the page: inline CSS, JS and SVG.
- The panel adds **no** new way to write the KB. It only starts `python -m kbpipe update ...` as a child process, using a fixed allow-list of arguments.
- No Gemini/agy.

## 1. Runner changes

### `kbpipe/runlock.py` (new)
- Lock file `<runs_dir>/kbpipe.lock` holds JSON: `{pid, label, cmd, started}`.
- `acquire(cfg, label, cmd)`:
  - It is re-entrant for the same PID. `update` calls `pipeline.run` inside a stage, so the same process must pass.
  - It raises `kb.Stop("another kbpipe run is going: <label> (pid N, since T)")` if the lock is held by another live PID (check with `os.kill(pid, 0)`).
  - A lock whose PID is dead is replaced, and a line says so.
- `release(cfg)` removes the lock only if it is ours.
- `current(cfg)` returns the lock dict if its PID is alive, else None. The panel reads it.
- Write the lock atomically: a tmp file plus `os.replace`.
- Use it in `update.run`, covering the whole loop and released in `finally`, and in `pipeline.run`.
- Lock refused: `update.run` returns rc 2 with a clear message, and `pipeline.run` records `R["stopped"]` and returns.
- `--resume-audit` and the `reviews` command also open the KB, but leave them alone unless it is trivial; say what you did.

### Stop request in `kbpipe/update.py`
- Constant `STOPPED = "stopped_by_owner"`. Stop file: `<update_dir>/STOP_REQUESTED`, a JSON file written by the panel.
- At the top of each loop iteration, **before** a stage starts, and only for stages that would actually run (not skipped, not already done, and not the `always` summary): if the file exists, the runner:
  - renames it to `stop_request_<UTC ts>.json` (a kept record; never delete it);
  - sets `state["halt"] = {"stage": st.name, "kind": STOPPED, "why": "stop requested from the panel", "resume": resume_command(state)}`;
  - echoes a STOPPED line with the resume command;
  - sets rc 4;
  - then follows the same "halted" path as LIMIT and FAILED: later stages stay pending, the summary still runs, the loop breaks.
- `--resume` must continue from that stage.
- A stage left `running` by a dead process is re-run on resume; check that this is already true and add a test.
- Document rc 4 in the module docstring. Make `UPDATE_SUMMARY.md` / `update_stages.summary` show the "stopped by you" halt kind correctly, with its resume command; read how it renders LIMIT and FAILED.

## 2. `kbpipe/panel.py` (new) and `./bin/kbpipe panel`

### Command and server
- Command: `kbpipe panel [--port N] [--no-open]`. The default port is 8765; if it is taken, use any free port.
- Server: `http.server.ThreadingHTTPServer` bound to **127.0.0.1 only**.
- On start:
  - print the URL;
  - open the browser with `webbrowser.open` unless `--no-open`;
  - Ctrl-C or POST `/api/quit` stops the server. A run that is going keeps running, because the child is started with `start_new_session=True`. When the panel starts again, it re-attaches by reading the lock and the latest `state.json`.
- Security:
  - A random token (`secrets.token_urlsafe(24)`) per launch is embedded in the served page.
  - Every `/api/*` request must send header `X-Panel-Token` equal to it.
  - The `Host` header must be `127.0.0.1:<port>` or `localhost:<port>`; this stops DNS rebinding.
  - If an `Origin` header is present, it must match.
  - Answer 403 otherwise.
  - POST bodies are JSON and at most 4 KB.

### Endpoints (JSON)
- **`GET /api/status`:**
  - KB SHA-1 of `cfg["prod_db"]`, cached by (mtime, size).
  - The KB holder/side-file check via the existing `kb.holders` and side-file rules in `kb.preflight(..., for_write=False)`. Catch `kb.Stop` and report its text as "busy". Never copy or open the KB.
  - The last `KB_CHANGELOG.md` heading and its date.
  - Today's LLM calls used / daily limit per backend, from the state `llm.py` keeps (find it: `_used_today` / `state_path`). Say "not tracked" if it cannot be read.
  - The active lock (`runlock.current`).
  - Whether the panel's own child is alive.
- **`GET /api/progress?label=` (default: the active run's label, else the latest `update_*` folder):**
  - The `state.json` content: label, created, opts, halt, and stages in order (num, name, title, status, started, finished, seconds, result, kb_sha1 before and after, run_dir).
  - Plus `inner`, for the running stage:
    - for `specs`, parse its sub-run `run.log` (`<runs_dir>/<label>_specs/run.log`). Total = EXISTING + NEW_MODEL from the `[discover] {json}` line, capped by `opts.max_models` if set. Done = the number of distinct models in `[extract] <Make> <Model>: N versions` lines. Current = the last such model.
    - for other stages, the elapsed time and the last log line only.
  - Plus `log`: the last 200 lines of the most relevant log (the running stage's sub-run `run.log` if it exists, else the panel child's output file).
  - Plus `summary_path` and `review_path` (the specs run's `REVIEW_*.md`) when they exist.
- **`GET /api/history`:** the `update_*` folders newest first (label, created, mode, last status / halt kind, KB hash start to end), plus the plain `kbpipe run` folders that have `run.json`.
- **`GET /file?path=&token=`:** serves only `.md`, `.log` and `.json` files that resolve inside `runs_dir`, as text/plain. Everything else is 403.
- **`POST /api/start {preset, options}`:**
  - The preset is `look` (`update --no-write --quick`), `weekly` (`update --quick`) or `full` (`update`).
  - The allowed options are:
    - `max_models`: int 1–500;
    - `skip_stages`: a subset of the stage names from `update.default_stages()`;
    - `no_pr`: bool;
    - `no_verify`: bool;
    - `label`: `^[A-Za-z0-9_.-]{1,64}$`.
  - Reject anything else with 400.
  - Refuse with 409 if `runlock.current()` or the panel's child is alive.
  - Write presets (`weekly`, `full`) need `"confirm": true` in the body; otherwise answer 428 with the exact command line, the KB SHA-1 and the list of what the run may do. The page shows that in its confirmation dialog.
  - Spawn `[sys.executable, "-m", "kbpipe", "update", ...]` with cwd = repo root and the panel's own environment, so `KBPIPE_*` overrides pass through. stdout and stderr go to `<runs_dir>/panel/<UTC ts>_<preset>.out`.
  - Return the command and the PID.
- **`POST /api/resume {label?}`:** `update --resume [--label X]`. The same lock checks and confirmation apply when the stored opts are not no-write; read the stored opts from that `state.json`.
- **`POST /api/redo-export {label}`:** `update --resume --redo export --label X`. It needs confirmation; it pushes and opens a PR unless no-write or no-pr.
- **`POST /api/stop`:** writes `STOP_REQUESTED` (JSON with the time) into the active update folder. It returns 409 if no update is active. It never sends a signal.
- **`POST /api/quit`:** shuts the server down.

### Launcher
- `kbpipe-panel.command` in the repo root, executable: `#!/bin/bash`, `cd` to its own folder, `exec ./bin/kbpipe panel`.

## 3. The page (one self-contained HTML string in `panel.py`)

**Design direction.** This is an Operate-mode utility for one owner on a desktop browser. Reuse the visual world of `kbpipe/dashboard.py`: copy its CSS custom properties (around line 1077: warm paper background, burnt-orange accent `--accent`, the `--good`/`--warn`/`--danger` sets, the dark-mode block via `prefers-color-scheme`, system font stack, `--mono` only for commands, hashes and the log). It is a calm, precise tool, not a marketing page.

**Layout.**
- **Header:**
  - the title "kbpipe";
  - one plain status line (for example "Knowledge base free · last written 22 Nov 2026 · b15b7dcb");
  - three text tabs: **Start**, **Progress**, **History**. Switch to Progress automatically when a run is active.
- **Start tab:**
  - The three presets are a radio group of large selectable rows, each with a one-sentence plain explanation. "Look only" is selected by default.
  - **More options** is a `<details>` element: model cap, the stage checkboxes to skip, no PR, no verifier, label.
  - The primary button reads "Start look-only run", "Start weekly refresh" or "Start full update". It is disabled with the reason shown when a run is going or the KB is busy.
  - Secondary buttons: "Resume last update", shown only when the latest update halted or has pending stages, and "Redo export" (with its label).
- **Confirmation for write runs.** Use a native `<dialog>` (protected focus is justified: it writes the production KB). It shows:
  - the exact command in mono;
  - the KB SHA-1;
  - a bullet list of what may happen;
  - "Cancel" and "Start and write".
- **Progress tab:**
  - **Stage list.** A vertical ordered list of the 13 stages. Each row has an authored inline-SVG status mark (one stroke weight; no emoji or Unicode glyphs), the stage title, status in words, start time, duration, and the one-line result. Running = accent; done = good; failed = danger; stopped on a limit or by you = warn; skipped and pending are muted.
  - **Running stage.** Show a real progress bar when a total is known ("Model 34 of 108 · Toyota Innova Hycross"), else the elapsed time.
  - **Stop button.** "Stop after this stage", with an inline note once requested: "Stop requested. The run stops before the next stage starts."
  - **Log.** A log panel (mono, last 200 lines) where lines with STOP, FAILED, error or Traceback are tinted danger. It auto-scrolls only if the user is already at the bottom.
  - **When halted or finished.** A callout with the halt kind in plain words, the resume command (with a copy button) and "Resume" (the same rules as above). Also links to the summary and the review file (via `/file`), and the KB hash before and after.
  - Use `aria-live="polite"` on the current-step line.
- **History tab:** a table of past updates and runs, with tabular numerals and links to their summaries. When there are none, say "No updates yet. Start one from the Start tab."
- **Polling.** `/api/status` and `/api/progress` every 2 s while a run is active, every 10 s otherwise. If the server stops answering, show a banner: "The panel server stopped. Start it again with ./bin/kbpipe panel. A run that was going keeps running." Do not spin silently.
- **Craft checks:**
  - contrast ≥ 4.5:1 for body text in both themes;
  - visible keyboard focus (`--focus`);
  - text selection, scrollbars and caret themed from the palette;
  - `font-variant-numeric: tabular-nums` for times, counts and hashes;
  - hover, disabled, loading, error and empty states for every control and view;
  - no cards inside cards, no eyebrow labels above headings, no gradient text, no coloured thick side borders, no decorative glass;
  - one motion moment only: the progress bar fill eases out, and it respects `prefers-reduced-motion`.
  - Width: comfortable on a 1280 px laptop and still usable at 800 px.

## 4. README and tests
- **README:** a new section "Control panel" near the top of `kbpipe/README.md` covering how to start it, what each preset does, stop and resume, that it listens on 127.0.0.1 only, and that a run keeps going if the panel is closed. Also add `panel` to the Commands table.
- **Tests (`kbpipe/tests/test_runlock.py`, `test_update_stop.py`, `test_panel.py`):**
  - Lock: acquire/refuse/stale/re-entrant/release.
  - Stop: a stop file before stage 2 halts with `stopped_by_owner`; the summary still runs; the stop file is renamed and kept; resume continues from stage 2; a `running` stage left by a dead process re-runs. Use fake stages and a temporary `runs_dir`, like the existing update tests.
  - Panel:
    - token, Host and Origin checks (403);
    - the start allow-list rejects unknown keys, bad labels and an unknown stage (400);
    - a write preset without confirm returns 428 with the command;
    - start refused while the lock is held (409);
    - the specs progress parser on a saved sample log;
    - `/file` refuses paths outside `runs_dir`.
  - Stub the spawn function so no real kbpipe process starts.
- All existing tests must still pass. Report the counts.

## Report back
The files changed, the test counts, anything you could not do or decided differently, and the exact command to start the panel against a scratch KB copy for a live check (`KBPIPE_PROD_DB=<copy> KBPIPE_RUNS_DIR=<scratch> ... ./bin/kbpipe panel --no-open`).
