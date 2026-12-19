#!/bin/sh
# Set up and open VI Vehicle Mods on Linux or macOS: .venv with numpy and scipy, the checks, the web interface.
#   ./start.sh [--check] [--port N] [--no-browser]
set -e
cd "$(dirname "$0")"
PY=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then PY="$c"; break; fi
done
[ -n "$PY" ] || { echo "MISSING  Python 3.10 or newer: install it from your package manager or python.org"; exit 1; }
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python -c "import numpy, scipy" 2>/dev/null || .venv/bin/python -m pip install -q -r requirements.txt
[ -f vimod.env ] || cp vimod.env.example vimod.env
CHECK=0; ARGS=""
for a in "$@"; do [ "$a" = "--check" ] && CHECK=1 || ARGS="$ARGS $a"; done
set +e
.venv/bin/python tools/doctor.py
OK=$?
set -e
[ "$CHECK" = 1 ] && exit $OK
# shellcheck disable=SC2086
exec .venv/bin/python tools/import/ui.py $ARGS
