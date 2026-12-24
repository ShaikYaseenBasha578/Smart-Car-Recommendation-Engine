#!/bin/bash
# The LaunchAgent's program (make_app.sh): starts the panel with what launchd's bare environment lacks.
# The AI keys are exported in ~/.zshrc, which only an interactive zsh reads, so one is asked for those two values. They travel
# through a pipe into this process's environment and nowhere else: never a file, the log, or a command line.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
ZSH_CMD=/bin/zsh
# Tests put a fake shell here; only honoured in test mode.
if [ "${KBPIPE_APP_TEST:-}" = "1" ] && [ -n "${KBPIPE_ZSH:-}" ]; then ZSH_CMD="$KBPIPE_ZSH"; fi
WAIT=6

# The rc file may print anything, so the values are NUL-separated between two markers.
QUERY='builtin printf "\0__KBPIPE_BEGIN__\0%s\0%s\0__KBPIPE_END__\0" "${GEMINI_API_KEY-}" "${GROQ_API_KEY-}"'
# The first line is the pid of the shell asked (sh prints its own, then becomes that shell), so only it can be ended.
exec 3< <(exec /bin/sh -c 'echo $$; exec "$0" -ic "$1" </dev/null 2>/dev/null' "$ZSH_CMD" "$QUERY")

deadline=$(( SECONDS + WAIT ))
next() {   # reads the next NUL-terminated piece into $piece; fails at the deadline or end of output
  local left=$(( deadline - SECONDS ))
  [ "$left" -gt 0 ] && IFS= read -r -d '' -t "$left" -u 3 piece
}
child=""
IFS= read -r -t "$WAIT" -u 3 child
gemini="" groq="" answered=0
while next; do
  if [ "$piece" = "__KBPIPE_BEGIN__" ]; then
    next && gemini="$piece" && next && groq="$piece" && next && [ "$piece" = "__KBPIPE_END__" ] && answered=1
    break
  fi
done
exec 3<&-
if [ "$answered" != 1 ]; then
  gemini="" groq=""
  if [ "$SECONDS" -ge "$deadline" ]; then
    echo "Your Terminal settings did not answer within $WAIT seconds."
  else
    echo "Could not read your Terminal settings."
  fi
  # Still running means it hangs. An interactive shell ignores TERM, hence KILL; nothing but this one child is signalled.
  if [ -n "$child" ] && kill -0 "$child" 2>/dev/null; then
    kill -KILL "$child" 2>/dev/null
  fi
fi

[ -n "$gemini" ] && export GEMINI_API_KEY="$gemini"
[ -n "$groq" ] && export GROQ_API_KEY="$groq"
unset gemini groq piece
for name in GEMINI_API_KEY GROQ_API_KEY; do
  [ -n "${!name:-}" ] || echo "$name not found in your Terminal settings"
done

# The claude command is installed here.
export PATH="$PATH:$HOME/.local/bin"
# exec: launchd tracks this pid.
exec "$ROOT/bin/kbpipe" panel --no-open "$@"
