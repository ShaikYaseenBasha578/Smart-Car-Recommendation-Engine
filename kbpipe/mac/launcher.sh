#!/bin/bash
# CarRec Pipeline.app executable: opens the kbpipe control panel in the browser, starting it first if it is not running.
# make_app.sh copies this file into the bundle and bakes in the repo path on the KBPIPE_ROOT= line below.
# Never kills a process, never touches knowledge_base/, never starts `kbpipe update`.
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
# Python buffers stdout when it goes to a file; the panel's address line must reach the log at once.
export PYTHONUNBUFFERED=1

ENV_ROOT="${KBPIPE_ROOT:-}"
KBPIPE_ROOT='__KBPIPE_ROOT_PLACEHOLDER__'
if [ "${KBPIPE_APP_TEST:-}" = "1" ] && [ -n "$ENV_ROOT" ]; then
  KBPIPE_ROOT="$ENV_ROOT"
fi

PORT="${KBPIPE_PORT:-8765}"
LOG="${KBPIPE_LOG:-$HOME/Library/Logs/kbpipe-panel.log}"
OPEN_CMD="${KBPIPE_OPEN:-open}"
ALERT_CMD="${KBPIPE_ALERT:-}"
# The job may spend about 6 s reading ~/.zshrc before the panel starts.
WAIT="${KBPIPE_WAIT:-20}"
TITLE_MARKER='<title>CarRec data pipeline</title>'

alert() {
  if [ -n "$ALERT_CMD" ]; then
    "$ALERT_CMD" "$1"
  else
    osascript - "$1" <<'OSA' >/dev/null 2>&1
on run argv
  display dialog (item 1 of argv) with title "CarRec Pipeline" buttons {"OK"} default button "OK" with icon caution
end run
OSA
  fi
}

# True only when the URL serves the kbpipe panel page (its exact <title>), never for another server.
is_panel() {
  local body
  body="$(curl -s -m 2 "$1" 2>/dev/null)" || return 1
  case "$body" in
    *"$TITLE_MARKER"*) return 0 ;;
  esac
  return 1
}

# Prints the address of the last "kbpipe panel: http://127.0.0.1:N/" line read from stdin, if any.
last_panel_url() {
  grep -o 'kbpipe panel: http://127\.0\.0\.1:[0-9]*/' | tail -n 1 | sed 's/^kbpipe panel: //'
}

if [ ! -x "$KBPIPE_ROOT/bin/kbpipe" ]; then
  alert "The kbpipe folder was not found at $KBPIPE_ROOT. Rebuild the app with kbpipe/mac/make_app.sh from where kbpipe now lives."
  exit 1
fi

# Reuse a panel that is already running (default port, then the address the last start logged).
candidates="http://127.0.0.1:$PORT/"
if [ -f "$LOG" ]; then
  logged="$(last_panel_url < "$LOG")"
  if [ -n "$logged" ] && [ "$logged" != "$candidates" ]; then
    candidates="$candidates $logged"
  fi
fi
for url in $candidates; do
  if is_panel "$url"; then
    "$OPEN_CMD" "$url"
    exit 0
  fi
done

# Not running: start it so it outlives this launcher.
# macOS ends every process an app started when the app's own process exits, even a setsid child or a launchd job the app
# bootstrapped. A launchd job registered beforehand (by make_app.sh, from a shell) and only kickstarted here survives.
# The job has RunAtLoad and KeepAlive off, so nothing starts at login. Tests set KBPIPE_DETACH=nohup to skip launchd.
DETACH="${KBPIPE_DETACH:-launchd}"
LAUNCHCTL=launchctl
# Tests put a fake launchctl here; only honoured in test mode.
if [ "${KBPIPE_APP_TEST:-}" = "1" ] && [ -n "${KBPIPE_LAUNCHCTL:-}" ]; then LAUNCHCTL="$KBPIPE_LAUNCHCTL"; fi
LABEL="com.carrec.kbpipe-panel"
DOMAIN="gui/$(id -u)"

# Appends the start marker (launchd appends the job's output to the same log) and remembers where it ends.
mark_start() {
  mkdir -p "$(dirname "$LOG")"
  echo "--- started $(date) ---" >> "$LOG"
  before="$(wc -l < "$LOG" | tr -d ' ')"
}

job_running() {
  if [ "$DETACH" = "launchd" ]; then
    "$LAUNCHCTL" print "$DOMAIN/$LABEL" 2>/dev/null | grep -q 'state = running'
  else
    kill -0 "$pid" 2>/dev/null
  fi
}

if [ "$DETACH" = "launchd" ]; then
  if ! info="$("$LAUNCHCTL" print "$DOMAIN/$LABEL" 2>/dev/null)"; then
    alert "The panel is not registered with macOS. Run kbpipe/mac/make_app.sh once from Terminal."
    exit 1
  fi
  case "$info" in
    *"state = running"*)
      # Probably a quick second click while the panel is still starting: wait for it to answer. Never kickstart or kill.
      j=0
      while [ "$j" -le "$(( WAIT * 4 ))" ]; do
        cand="http://127.0.0.1:$PORT/"
        started_url="$(awk '/^--- started /{buf=""; next} {buf = buf $0 "\n"} END{printf "%s", buf}' "$LOG" 2>/dev/null | last_panel_url)"
        [ -n "$started_url" ] && cand="$cand $started_url"
        for url in $cand; do
          if is_panel "$url"; then
            "$OPEN_CMD" "$url"
            exit 0
          fi
        done
        sleep 0.25
        j=$(( j + 1 ))
      done
      alert "The panel is running but does not answer. See the log: $LOG"
      exit 1 ;;
  esac
  mark_start
  # Never -k: that would kill a running instance.
  if ! "$LAUNCHCTL" kickstart "$DOMAIN/$LABEL" >> "$LOG" 2>&1; then
    alert "The panel could not be started. See the log: $LOG"
    exit 1
  fi
  pid=""
else
  mark_start
  nohup "$KBPIPE_ROOT/bin/kbpipe" panel --no-open --port "$PORT" </dev/null >> "$LOG" 2>&1 &
  pid=$!
  disown "$pid" 2>/dev/null || true
fi

# The panel falls back to a random port when the port is taken: read the real address from the log.
ticks=$(( WAIT * 4 ))
i=0
while [ "$i" -le "$ticks" ]; do
  url="$(tail -n +"$((before + 1))" "$LOG" | last_panel_url)"
  if [ -n "$url" ] && is_panel "$url"; then
    "$OPEN_CMD" "$url"
    exit 0
  fi
  # Give launchd a moment to start the job before treating "not running" as a failure.
  if [ "$i" -ge 4 ] && ! job_running; then
    break
  fi
  sleep 0.25
  i=$(( i + 1 ))
done

alert "The panel did not start. See the log: $LOG
$(tail -n 5 "$LOG")"
exit 1
