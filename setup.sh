#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=== KernelDoc Setup ==="

PYTHON_BIN=""
if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  echo "[ERROR] Python 3.8+ was not found on PATH."
  echo "Install Python 3 from https://www.python.org/downloads/ and re-run ./setup.sh"
  exit 1
fi

echo "[OK] Found $("$PYTHON_BIN" --version)"

echo ""
echo "Installing kerneldoc CLI..."
CLI_READY=false
if "$PYTHON_BIN" -m pip install --no-build-isolation -e "$SCRIPT_DIR" >/dev/null 2>&1; then
  CLI_READY=true
elif "$PYTHON_BIN" -m pip install -e "$SCRIPT_DIR" >/dev/null 2>&1; then
  CLI_READY=true
else
  # Handle PEP 668 (externally-managed-environment) cleanly with a local .venv
  if "$PYTHON_BIN" -m venv "${SCRIPT_DIR}/.venv" >/dev/null 2>&1; then
    if "${SCRIPT_DIR}/.venv/bin/python" -m pip install -e "$SCRIPT_DIR" >/dev/null 2>&1; then
      PYTHON_BIN="${SCRIPT_DIR}/.venv/bin/python"
      CLI_READY=true
      echo "[OK] Installed inside .venv (run '.venv/bin/kerneldoc check' or activate .venv)."
    fi
  fi
fi

if [ "$CLI_READY" = true ] && [ "$PYTHON_BIN" != "${SCRIPT_DIR}/.venv/bin/python" ]; then
  echo "[OK] Installed! You can run 'kerneldoc check' anywhere."
elif [ "$CLI_READY" = false ]; then
  echo "[INFO] Skipped pip install; run directly with: PYTHONPATH=src $PYTHON_BIN -m kerneldoc check"
fi

echo ""
echo "Running Python tests..."
PYTHONPATH="${SCRIPT_DIR}/src" "$PYTHON_BIN" -m unittest discover -s "${SCRIPT_DIR}/tests" -v

echo ""
if command -v npm >/dev/null 2>&1; then
  echo "Building VSCode extension..."
  npm --prefix "${SCRIPT_DIR}/vscode-extension" install
  npm --prefix "${SCRIPT_DIR}/vscode-extension" test
  echo "[OK] VSCode extension built! Open this folder in VSCode and press F5 to try it."
else
  echo "[INFO] Node.js not found — skipped VSCode extension build (Python CLI is ready)."
fi

echo ""
echo "Previewing 'kerneldoc demo':"
PYTHONPATH="${SCRIPT_DIR}/src" "$PYTHON_BIN" -m kerneldoc demo

echo ""
echo "=== Ready to go! ==="
echo "Next commands:"
echo "  kerneldoc check        # Check your current Python & Jupyter kernel"
echo "  kerneldoc kernels      # List all Jupyter kernels on your machine"
echo "  Press F5 in VSCode     # Launch the KernelDoc extension"
