#!/usr/bin/env bash
# RT·Lab launcher.   ./rtlab.sh setup   one-time install (no root needed)
#                    ./rtlab.sh serve   start the web app (installs first if needed)
set -euo pipefail
cd "$(dirname "$0")"
PORT="${PORT:-8765}"

setup() {
  command -v python3 >/dev/null || { echo "python3 is required"; exit 1; }
  [ -d .venv ] || python3 -m venv .venv
  .venv/bin/pip install --disable-pip-version-check -q -r requirements.txt
  if command -v gcc >/dev/null || command -v cc >/dev/null || command -v clang >/dev/null; then
    echo "System C compiler found: $(command -v gcc || command -v cc || command -v clang)"
    command -v cmake >/dev/null || .venv/bin/pip install --disable-pip-version-check -q cmake ninja
  else
    echo "No C compiler found: installing cmake + ninja + zig cc from PyPI (no root needed)…"
    .venv/bin/pip install --disable-pip-version-check -q -r requirements-toolchain.txt
  fi
  echo "Setup complete. Start the app with:  ./rtlab.sh serve"
}

serve() {
  [ -x .venv/bin/python ] && .venv/bin/python -c "import flask, pandas, matplotlib" 2>/dev/null || setup
  exec .venv/bin/python -m app --port "$PORT"
}

case "${1:-serve}" in
  setup) setup ;;
  serve) serve ;;
  *) echo "usage: $0 [setup|serve]"; exit 2 ;;
esac
