#!/usr/bin/env bash
# One-command installer for Hush on Linux and macOS.
# Checks Python >= 3.10, installs dependencies, optionally builds the dashboard,
# and can launch the server with --open.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

USE_VENV=1
API_ONLY=0
NO_BUILD=0
OPEN_AFTER=0
REINSTALL=0

usage() {
  cat <<'EOF'
Usage: ./scripts/install.sh [options]

Options:
  --venv        Create and use .venv in the repository (default).
  --no-venv     Install into the active Python environment instead of .venv.
  --api-only    Install agent/requirements-api.txt (no browser or desktop packages).
  --no-build    Skip building the web dashboard (dist/app.html).
  --reinstall   Re-run pip install even if the dependency marker matches.
  --open        Start the control server and open the dashboard after install.
  -h, --help    Show this help message.
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --venv)
      USE_VENV=1
      ;;
    --no-venv)
      USE_VENV=0
      ;;
    --api-only)
      API_ONLY=1
      ;;
    --no-build)
      NO_BUILD=1
      ;;
    --reinstall)
      REINSTALL=1
      ;;
    --open)
      OPEN_AFTER=1
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

check_python_version() {
  local bin="$1"
  command -v "$bin" >/dev/null 2>&1 || return 1
  "$bin" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1
}

BASE_PYTHON=""
if check_python_version python3; then
  BASE_PYTHON="$(command -v python3)"
elif check_python_version python; then
  BASE_PYTHON="$(command -v python)"
fi

if [ -z "$BASE_PYTHON" ]; then
  echo "Python 3.10 or newer was not found." >&2
  echo "Install Python 3.10+ from https://www.python.org/downloads/ or your package manager, then run this script again." >&2
  exit 1
fi

PY_VERSION="$("$BASE_PYTHON" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")')"
echo "Using Python $PY_VERSION ($BASE_PYTHON)"

if [ "$USE_VENV" -eq 1 ]; then
  VENV_DIR="$ROOT_DIR/.venv"
  PYTHON="$VENV_DIR/bin/python"
  MARKER="$VENV_DIR/.deps-installed"
  if [ ! -x "$PYTHON" ]; then
    echo "Creating virtual environment in .venv..."
    if ! "$BASE_PYTHON" -m venv "$VENV_DIR"; then
      echo "Failed to create .venv. On Debian/Ubuntu, install python3-venv and try again, or pass --no-venv." >&2
      exit 1
    fi
  fi
else
  PYTHON="$BASE_PYTHON"
  MARKER="$ROOT_DIR/agent/.deps-installed"
fi

if [ "$API_ONLY" -eq 1 ]; then
  REQ_FILE="$ROOT_DIR/agent/requirements-api.txt"
  PROFILE="api"
else
  REQ_FILE="$ROOT_DIR/agent/requirements.txt"
  PROFILE="full"
fi

if [ ! -f "$REQ_FILE" ]; then
  echo "Requirements file not found: $REQ_FILE" >&2
  exit 1
fi

NEEDS_PIP=1
if [ "$REINSTALL" -eq 0 ] && [ -f "$MARKER" ]; then
  EXISTING_PROFILE="$(tr -d '[:space:]' < "$MARKER" || true)"
  if [ "$EXISTING_PROFILE" = "$PROFILE" ]; then
    NEEDS_PIP=0
  fi
fi

if [ "$NEEDS_PIP" -eq 1 ]; then
  echo "Installing Python packages from ${REQ_FILE#"$ROOT_DIR"/}..."
  if ! "$PYTHON" -m pip install -r "$REQ_FILE"; then
    echo "pip install failed. Review the error above and run this script again." >&2
    exit 1
  fi
  mkdir -p "$(dirname "$MARKER")"
  printf '%s\n' "$PROFILE" > "$MARKER"
else
  echo "Python packages already installed ($PROFILE profile). Pass --reinstall to reinstall."
fi

if [ "$NO_BUILD" -eq 1 ]; then
  if [ ! -f "$ROOT_DIR/dist/app.html" ]; then
    echo "Skipping dashboard build (--no-build). The CLI API engine still works without dist/."
  fi
elif [ ! -f "$ROOT_DIR/dist/app.html" ]; then
  if ! command -v npm >/dev/null 2>&1; then
    echo "Node.js / npm was not found, so the dashboard cannot be built." >&2
    echo "Install Node.js 22+ from https://nodejs.org, or re-run with --no-build to use the CLI only." >&2
    exit 1
  fi
  echo "Building the dashboard..."
  if [ -f "$ROOT_DIR/package-lock.json" ] && [ ! -d "$ROOT_DIR/node_modules" ]; then
    npm ci --no-audit --no-fund
  else
    npm install --no-audit --no-fund
  fi
  npm run build
else
  echo "Dashboard build already present at dist/app.html."
fi

if [ ! -d "$ROOT_DIR/agent" ]; then
  echo "The agent/ directory is missing. Clone or unpack Hush again." >&2
  exit 1
fi

if [ "$OPEN_AFTER" -eq 1 ]; then
  echo "Starting Hush. Press Ctrl+C to stop."
  cd "$ROOT_DIR/agent"
  exec "$PYTHON" -m server.app --open
fi

echo ""
echo "Hush is ready."
if [ "$USE_VENV" -eq 1 ]; then
  PY_HINT="../.venv/bin/python"
else
  PY_HINT="$(basename "$PYTHON")"
fi
echo "  Dashboard: cd agent && $PY_HINT -m server.app --open"
echo "  CLI (API): export GEMINI_API_KEY=... && cd agent && $PY_HINT orchestrator.py --engine api \"your idea\""
