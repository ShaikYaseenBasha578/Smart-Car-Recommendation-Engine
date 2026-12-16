#!/bin/bash
# Builds "CarRec Pipeline.app", a Dock launcher for the kbpipe control panel.
# Usage: kbpipe/mac/make_app.sh [--dest DIR] [--agents-dir DIR] [--no-register] [--remove]
set -eu

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
HERE="$ROOT/kbpipe/mac"
DEST="$HOME/Applications"
AGENTS_DIR="$HOME/Library/LaunchAgents"
REGISTER=1
REMOVE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dest) [ $# -ge 2 ] || { echo "--dest needs a folder" >&2; exit 2; }; DEST="$2"; shift 2 ;;
    --agents-dir) [ $# -ge 2 ] || { echo "--agents-dir needs a folder" >&2; exit 2; }; AGENTS_DIR="$2"; shift 2 ;;
    --no-register) REGISTER=0; shift ;;
    --remove) REMOVE=1; shift ;;
    -h|--help) echo "Usage: $0 [--dest DIR] [--agents-dir DIR] [--no-register] [--remove]"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

if [ -z "$DEST" ] || [ "$DEST" = "/" ]; then
  echo "Refusing to use an empty or root destination." >&2
  exit 2
fi
if [ -z "$AGENTS_DIR" ] || [ "$AGENTS_DIR" = "/" ]; then
  echo "Refusing to use an empty or root agents folder." >&2
  exit 2
fi
LABEL="com.carrec.kbpipe-panel"
PLIST="$AGENTS_DIR/$LABEL.plist"
GUI="gui/$(id -u)"
LOG_PATH="$HOME/Library/Logs/kbpipe-panel.log"
RUNNING_MSG="The panel is running; close it (Close panel program) and run make_app.sh again to refresh its registration."
REMOVE_RUNNING_MSG="The panel is running; close it (Close panel program) and run make_app.sh --remove again."
RUN_MSG="A kbpipe run is in progress; run make_app.sh again after it ends."
REMOVE_RUN_MSG="A kbpipe run is in progress; run make_app.sh --remove again after it ends."
# True (0) when a kbpipe run holds the run lock; the same test the panel and `update` use (runlock.current). If it cannot be
# asked (no venv or import error) it is treated as not held.
run_in_progress() {
  local py="$ROOT/.venv-kbpipe/bin/python"
  [ -x "$py" ] || py="python3"
  ( cd "$ROOT" && "$py" -c 'import sys
from kbpipe import config, runlock
sys.exit(0 if runlock.current(config.load()) else 1)' ) >/dev/null 2>&1
}
job_running() { launchctl print "$GUI/$LABEL" 2>/dev/null | grep -q 'state = running'; }
xml() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }
APP_NAME="CarRec Pipeline.app"
APP="$DEST/$APP_NAME"
TMP_APP="$DEST/.CarRec Pipeline.app.tmp"

if [ "$REMOVE" = 1 ]; then
  if run_in_progress; then echo "$REMOVE_RUN_MSG" >&2; exit 1; fi
  if [ "$REGISTER" = 1 ]; then
    if job_running; then echo "$REMOVE_RUNNING_MSG" >&2; exit 1; fi
    launchctl bootout "$GUI/$LABEL" >/dev/null 2>&1 || true
  fi
  if [ -f "$PLIST" ]; then
    rm -f "$PLIST"
    echo "Removed $PLIST"
  fi
  if [ -d "$APP" ]; then
    rm -rf "$APP"
    echo "Removed $APP"
  else
    echo "Nothing to remove: $APP does not exist."
  fi
  exit 0
fi

mkdir -p "$DEST"
# Only ever delete this exact path.
if [ -e "$TMP_APP" ]; then rm -rf "$TMP_APP"; fi
mkdir -p "$TMP_APP/Contents/MacOS" "$TMP_APP/Contents/Resources"

cat > "$TMP_APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>CarRec Pipeline</string>
  <key>CFBundleDisplayName</key><string>CarRec Pipeline</string>
  <key>CFBundleIdentifier</key><string>com.carrec.kbpipe-panel</string>
  <key>CFBundleExecutable</key><string>CarRec Pipeline</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

# Launcher: the repo path is baked in on the KBPIPE_ROOT= line, shell-escaped with printf %q (safe for spaces, quotes, $).
quoted="$(printf '%q' "$ROOT")"
EXE="$TMP_APP/Contents/MacOS/CarRec Pipeline"
QUOTED_ROOT="$quoted" awk '/^KBPIPE_ROOT=/ { print "KBPIPE_ROOT=" ENVIRON["QUOTED_ROOT"]; next } { print }' "$HERE/launcher.sh" > "$EXE"
chmod 755 "$EXE"

# Icon: white database glyph on a dark rounded square. Never fatal.
make_icon() {
  local work svg chrome html big iconset size
  work="$(mktemp -d "${TMPDIR:-/tmp}/carrec-icon.XXXXXX")" || return 1
  svg="$ROOT/kbpipe/panel_page/icons/ui/database.svg"
  chrome="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
  [ -f "$svg" ] && [ -x "$chrome" ] && command -v sips >/dev/null && command -v iconutil >/dev/null || { rm -rf "$work"; return 1; }
  # Glyph path data comes from the panel's own svg; recolour it white.
  html="$work/icon.html"
  {
    echo '<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:transparent}</style>'
    echo '<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">'
    echo '<rect x="50" y="50" width="924" height="924" rx="210" fill="#1b1f27"/>'
    echo '<g transform="translate(212 212) scale(25)" fill="none" stroke="#ffffff" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
    sed -n '/<ellipse/,/<path d="M3 12/p' "$svg"
    echo '</g></svg>'
  } > "$html"
  big="$work/big.png"
  "$chrome" --headless=new --disable-gpu --hide-scrollbars --default-background-color=00000000 \
    --window-size=1024,1024 --screenshot="$big" "file://$html" >/dev/null 2>&1 || { rm -rf "$work"; return 1; }
  [ -s "$big" ] || { rm -rf "$work"; return 1; }
  iconset="$work/AppIcon.iconset"
  mkdir -p "$iconset"
  for size in 16 32 128 256 512; do
    sips -z "$size" "$size" "$big" --out "$iconset/icon_${size}x${size}.png" >/dev/null 2>&1 || { rm -rf "$work"; return 1; }
    sips -z "$((size * 2))" "$((size * 2))" "$big" --out "$iconset/icon_${size}x${size}@2x.png" >/dev/null 2>&1 || { rm -rf "$work"; return 1; }
  done
  iconutil -c icns "$iconset" -o "$TMP_APP/Contents/Resources/AppIcon.icns" >/dev/null 2>&1 || { rm -rf "$work"; return 1; }
  rm -rf "$work"
  return 0
}
if ! make_icon; then
  echo "Warning: could not build the icon (needs Google Chrome, sips and iconutil); the app is built without one." >&2
fi

# LaunchAgent: registered from here (a shell), only kickstarted by the app. Starts nothing at login.
mkdir -p "$AGENTS_DIR"
cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>$(xml "$ROOT/bin/kbpipe")</string><string>panel</string><string>--no-open</string><string>--port</string><string>8765</string>
  </array>
  <key>WorkingDirectory</key><string>$(xml "$ROOT")</string>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>StandardInPath</key><string>/dev/null</string>
  <key>StandardOutPath</key><string>$(xml "$LOG_PATH")</string>
  <key>StandardErrorPath</key><string>$(xml "$LOG_PATH")</string>
  <key>RunAtLoad</key><false/>
  <key>KeepAlive</key><false/>
  <key>AbandonProcessGroup</key><true/>
</dict></plist>
PLISTEOF
plutil -lint "$PLIST" >/dev/null || { echo "The generated plist is invalid: $PLIST" >&2; exit 1; }
REGISTER_FAILED=0
if run_in_progress; then
  echo "$RUN_MSG"
elif [ "$REGISTER" = 1 ]; then
  if job_running; then
    echo "$RUNNING_MSG"
  else
    launchctl bootout "$GUI/$LABEL" >/dev/null 2>&1 || true
    if ! launchctl bootstrap "$GUI" "$PLIST"; then
      REGISTER_FAILED=1
    fi
  fi
fi

# Replace the old bundle.
if [ -e "$APP" ]; then rm -rf "$APP"; fi
mv "$TMP_APP" "$APP"
touch "$APP"

echo "Built: $APP"
echo "Drag it to the Dock, or right-click its Dock icon → Options → Keep in Dock."
if [ "$REGISTER_FAILED" = 1 ]; then
  echo "Error: launchctl could not register the panel job ($PLIST). The app is built, but it cannot start the panel until this works; fix the error above and run make_app.sh again." >&2
  exit 1
fi
