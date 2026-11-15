#!/bin/sh
# Foreground process for systemd. Listens on 127.0.0.1 only.
set -eu
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
else
  PY="$(command -v python3)"
fi
exec "$PY" -m matrix_connector
