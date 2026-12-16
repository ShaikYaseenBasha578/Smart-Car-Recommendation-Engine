# Plan: open the kbpipe panel from the Dock (2026-12-16, draft for owner approval)

## Goal
The owner clicks one icon in the Dock or Launchpad and the panel opens in the browser. From there they start, stop and resume runs with no Terminal window and no help from Claude. If they choose, the panel can also start itself at login.

## What gets built
1. **`kbpipe/mac/make_app.sh`**: builds `~/Applications/CarRec Pipeline.app`, a plain app bundle that holds only a small launcher script and an icon. Its icon comes from the panel's own database/pipeline mark. Run it again at any time to rebuild the app, for example after the folder moves.
2. **The launcher inside the app**, in this order:
   - It sets a PATH that includes Homebrew (`/opt/homebrew/bin`), because apps started from Finder don't get the Terminal's PATH and kbpipe needs `git` and `gh`.
   - If a CarRec panel is already running, it opens the browser to that panel and stops there, so a second click never starts a second panel.
   - Otherwise it starts `bin/kbpipe panel --no-open` in the background, with output going to `~/Library/Logs/kbpipe-panel.log`. It waits up to 10 s for the panel to answer, then opens the browser. It reads the real address from the panel's first log line, because the panel moves to another port when 8765 is taken.
   - If the worktree folder is missing or the panel doesn't start, it shows a macOS dialog that says what went wrong and where the log is. It never fails silently.
3. **Login start (optional, asked separately)**: `make_app.sh --at-login` adds `~/Library/LaunchAgents/com.carrec.kbpipe-panel.plist`. This starts the panel quietly at login without opening the browser, and the Dock icon then just opens the page. `make_app.sh --remove` takes the app and the login item away again.
4. **README section** "Open the panel from the Dock".

## What stays the same
- No change to `kbpipe/panel.py` or the page: the security code (127.0.0.1 only, token, Host/Origin checks, confirmation before writes) is untouched.
- Closing the panel stays as it is: the "Close panel program" link. A run that is going keeps running.
- The panel never opens the KB, so leaving it running (or starting it at login) holds nothing on the database.

## Checks
- Tests (pytest, in the worktree): build the app into a temporary folder and check the bundle; launcher with a fake panel already running (opens it and starts nothing); with none running (starts one, reads the address from the log); with 8765 taken by something else (finds the real port); with the folder missing (shows an error and exits non-zero). The browser and dialog are stubbed in tests.
- By hand: build the real app, open it, click it a second time (no second panel), close the panel, then open it again. No kbpipe run is started.
- Code review by `reviewer` (Opus) before commit. Then commit on `kb/kbpipe` and push to `kb/kbpipe-panel`, so PR #73 picks it up.

## Things the owner should know
- The app isn't signed, which is fine for an app built on this Mac: macOS only blocks unsigned apps that were downloaded.
- The app points at `~/carrec_worktrees/kb-kbpipe`. If that worktree is ever removed, the app shows the error dialog; rebuild it from wherever kbpipe then lives.
- It writes outside the repo in two places only: `~/Applications/CarRec Pipeline.app`, and with `--at-login` the LaunchAgent plist.
