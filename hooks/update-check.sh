#!/usr/bin/env bash
# SessionStart hook: start `agentkit update --quiet` in the background at most once per interval.
# Prints nothing to stdout, except one short line when the last background update needs attention.
# Always exits 0.

# Where is agentkit? Resolve this script's symlinks, then go up one level.
src="${BASH_SOURCE[0]}"
while [ -L "$src" ]; do
  d="$(cd "$(dirname "$src")" && pwd)"
  src="$(readlink "$src")"
  case "$src" in /*) ;; *) src="$d/$src" ;; esac
done
here="$(cd "$(dirname "$src")/.." 2>/dev/null && pwd)"
home="${AGENTKIT_HOME:-$here}"
python3 -I "$here/lib/agentkit_core/auto_update.py" hook "$home" 2>/dev/null || true
exit 0
