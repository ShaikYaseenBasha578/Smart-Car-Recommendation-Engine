# Spec: CarRec Pipeline.app (Dock launcher for the kbpipe panel), 2026-12-16

Plan: `PLAN_KBPIPE_PANEL_MAC_APP_2026-12-16.md`. Owner approved **"Build, no login start"**: do NOT build `--at-login`, LaunchAgents or anything that runs at login.

Worktree: `~/carrec_worktrees/kb-kbpipe`, branch `kb/kbpipe`. Commit nothing; the main session commits.

## Files
- `kbpipe/mac/make_app.sh` (new, executable)
- `kbpipe/mac/launcher.sh` (new, executable): the source of the script copied into the bundle
- `kbpipe/tests/test_mac_app.py` (new)
- `kbpipe/README.md`: a short "Open the panel from the Dock" subsection under "Control panel"
- No change to `kbpipe/panel.py`, `kbpipe/panel_page/**`, `bin/kbpipe` or any other file.

## make_app.sh
Usage: `kbpipe/mac/make_app.sh [--dest DIR] [--remove]`.
- `ROOT` = the repo root, resolved from the script's own location (`pwd -P`). DEST defaults to `$HOME/Applications`, and the app is `"$DEST/CarRec Pipeline.app"`.
- Bundle: `Contents/Info.plist` (CFBundleName and CFBundleDisplayName "CarRec Pipeline", CFBundleIdentifier `com.carrec.kbpipe-panel`, CFBundleExecutable `CarRec Pipeline`, CFBundleIconFile `AppIcon`, CFBundlePackageType APPL, LSMinimumSystemVersion 11.0, NSHighResolutionCapable true). `Contents/MacOS/CarRec Pipeline` is a copy of `launcher.sh` with the line `KBPIPE_ROOT=...` set to ROOT (quote it properly; the path may contain spaces). `Contents/Resources/AppIcon.icns`.
- Icon: built from `kbpipe/panel_page/icons/ui/database.svg` as a white glyph on a dark rounded square (the panel's logo look). Render the PNGs with tools already on macOS or this Mac (headless Google Chrome at `/Applications/Google Chrome.app`, or `qlmanage`, then `sips` for the sizes and `iconutil -c icns`). If no renderer works, build the app without an icon and print a warning, never fail. Build in a temp dir and clean it up.
- Rebuilding replaces the old bundle: build into `DEST/.CarRec Pipeline.app.tmp`, then move it into place. Only ever delete that exact path or the exact app path, never anything else, and never with a variable that could be empty. Guard against `rm -rf ""`/`/`.
- `--remove`: deletes exactly `"$DEST/CarRec Pipeline.app"` if it exists and prints what it removed.
- Prints the app's path and "Drag it to the Dock, or right-click its Dock icon → Options → Keep in Dock."
- Afterwards, run `touch` on the app so Finder refreshes the icon.

## launcher.sh (runs as the app's executable; Finder gives it almost no environment)
- `set -u`. `export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"`.
- Settable by environment variables for the tests: `KBPIPE_ROOT` (baked in by make_app.sh; an env value wins only when `KBPIPE_APP_TEST=1`), `KBPIPE_PORT` (default 8765), `KBPIPE_LOG` (default `$HOME/Library/Logs/kbpipe-panel.log`), `KBPIPE_OPEN` (the command that opens a URL; default `open`), `KBPIPE_ALERT` (the command that shows an error; default an `osascript` dialog: title "CarRec Pipeline", the message, one OK button), `KBPIPE_WAIT` (seconds to wait for start-up, default 10).
- `is_panel URL`: `curl -s -m 2 URL` and the body contains `<title>` text that the real panel serves. Read `kbpipe/panel_page/page.html` for the exact title and use a marker that is specific to the panel. Must be false for any other server on the port.
- Steps:
  1. If `$KBPIPE_ROOT/bin/kbpipe` isn't executable: alert "The kbpipe folder was not found at <path>. Rebuild the app with kbpipe/mac/make_app.sh from where kbpipe now lives.", exit 1.
  2. Candidates: `http://127.0.0.1:$KBPIPE_PORT/`, then the address in the last `kbpipe panel: http://127.0.0.1:N/` line of the log, if there is one. Open the first candidate that passes `is_panel`, then exit 0. That makes a second click reuse the panel and start nothing.
  3. Otherwise: `mkdir -p` the log dir, then append a line `--- started <date> ---` to the log. Start `"$KBPIPE_ROOT/bin/kbpipe" panel --no-open --port "$KBPIPE_PORT"` with `nohup`, stdin from /dev/null, stdout and stderr appended to the log, in the background and `disown`ed, so it outlives the launcher. Record its PID.
  4. Poll every 0.25 s up to `KBPIPE_WAIT` s: take the newest `kbpipe panel: http://...` line written after the marker (the panel falls back to a random port when the port is taken, so read the real address, never assume). When it passes `is_panel`, open it and exit 0. If the PID dies first, or time runs out: alert "The panel did not start. See the log: <log path>" (plus the last 5 log lines), exit 1.
- Never kill any process. Never touch `knowledge_base/`. Never start `kbpipe update`.

## Tests (test_mac_app.py; run `.venv-kbpipe/bin/python -m pytest kbpipe/tests -q` in the worktree, never from the repo root)
Skip on non-macOS where a tool (`iconutil`, `sips`) is missing. Use `tmp_path`, free ports and fake commands: `KBPIPE_OPEN`/`KBPIPE_ALERT` are scripts that append their arguments to a file. Never use port 8765. A real panel is running on 8765 at the moment and must not be touched.
1. make_app builds the bundle into `--dest tmp`: Info.plist parses with `plistlib` and has the keys above, the executable is executable, ROOT is baked in (test a ROOT path with a space by copying the scripts into a temp "repo" with a fake `bin/kbpipe`), and the icns exists (or the warning is printed when rendering is unavailable).
2. Rebuild is idempotent and leaves no `.tmp` dir behind. `--remove` removes only the app; a sibling file in DEST survives.
3. The launcher, with a fake panel already serving the marker on a free port: opens that URL, and the fake `bin/kbpipe` is never called.
4. The launcher with no panel: it starts the fake `bin/kbpipe`, a small Python script that serves the marker on a free port and prints `kbpipe panel: http://127.0.0.1:N/` (with N different from KBPIPE_PORT, to cover the fallback). It opens that URL, and the fake process outlives the launcher (clean it up in the test).
5. A non-panel server on KBPIPE_PORT is not treated as the panel.
6. Missing root → alert called, exit code 1, nothing started.
7. A fake kbpipe that exits at once → alert with the log path, exit 1, within KBPIPE_WAIT.
8. Address from the log: a stale log line pointing to a live panel on another port is reused (step 2).
All existing tests must still pass (359 before this change).

## Done when
The new and the old tests pass. `bash -n` and `shellcheck` (if installed) are clean on both scripts. Report the test output and anything you could not do. Do NOT run make_app.sh into `~/Applications` yourself; the main session does the real install.

## Amendment 1 (2026-12-16, after the hand test; owner approved "Yes, add the file")
**Finding (main session, by hand):** when the app's executable exits, macOS ends every process the app started, including a `setsid` child and a launchd job the app itself bootstrapped (the job was removed). A job that was registered from a normal shell and only *kickstarted* by the app survives the app exiting (tested with the real panel). So the panel must be a launchd job that is registered beforehand, outside the app.

**Owner decision:** a LaunchAgent file is allowed, provided it **starts nothing at login** (`RunAtLoad` false, `KeepAlive` false). The panel starts only when the owner clicks the app.

### make_app.sh changes
- Also write `~/Library/LaunchAgents/com.carrec.kbpipe-panel.plist` (dir overridable with `--agents-dir DIR` for tests). It contains: Label `com.carrec.kbpipe-panel`; ProgramArguments `[ROOT/bin/kbpipe, panel, --no-open, --port, 8765]`; WorkingDirectory ROOT; EnvironmentVariables PATH (the launcher's PATH) and PYTHONUNBUFFERED=1; StandardInPath /dev/null; StandardOutPath and StandardErrorPath `~/Library/Logs/kbpipe-panel.log`; RunAtLoad **false**; KeepAlive **false**; AbandonProcessGroup **true**, so a kbpipe run the panel started outlives the panel, the same as today. XML-escape the paths. Validate with `plutil -lint`.
- Register it in `gui/$(id -u)`: if the label is loaded **and running**, do not touch it; print "The panel is running; close it (Close panel program) and run make_app.sh again to refresh its registration." and still build the app. Otherwise `launchctl bootout` (ignore 'not loaded') then `launchctl bootstrap gui/UID <plist>`. `--no-register` skips the launchctl calls (tests use it; tests must never call launchctl).
- `--remove`: if the job is running, refuse with the same message and exit 1, changing nothing. Otherwise bootout (unless `--no-register`), delete exactly the plist path and exactly the app path.
- At login, launchd loads the plist from LaunchAgents but starts nothing (RunAtLoad false).

### launcher.sh changes
- Remove the transient-plist code (`KBPIPE_DETACH=launchd` writing a plist into TMPDIR and bootstrapping it). It does not work from Finder.
- Start step when `DETACH=launchd` (the default): label `com.carrec.kbpipe-panel`. If `launchctl print gui/UID/LABEL` fails (not registered): alert "The panel is not registered with macOS. Run kbpipe/mac/make_app.sh once from Terminal.", exit 1. If it shows `state = running` but no candidate answered: alert "The panel is running but does not answer. See the log: <log>", exit 1. Otherwise `launchctl kickstart gui/UID/LABEL` (never `-k`, which kills a running instance). If that fails: alert with the log path, exit 1. Then the existing wait loop: read the address from the log after the marker, `job_running` via `launchctl print ... state = running`, with the grace of the first 4 ticks.
- The `--- started <date> ---` marker line is still appended before kickstart (launchd appends its output to the same log).
- `KBPIPE_DETACH=nohup` stays the test path, unchanged.

### Tests to add or update
- make_app with `--agents-dir tmp --no-register`: the plist exists, `plistlib` parses it, RunAtLoad false, KeepAlive false, AbandonProcessGroup true, and ProgramArguments and paths are right (including a ROOT with a space). `--remove --no-register` deletes the plist and the app and leaves sibling files.
- `grep` check that `launcher.sh` never calls `kickstart -k` and that no test ever runs launchctl. Keep tests 1–8 passing.
