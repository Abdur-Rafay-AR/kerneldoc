#!/usr/bin/env bash
set -euo pipefail

echo "=== Notebook Env Doctor: Setup ==="

PYTHON_BIN=""
if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  echo "[ERROR] Python 3.8+ was not found on PATH."
  echo "Install Python 3 from https://www.python.org/downloads/ and re-run this script."
  exit 1
fi

echo "[OK] Found $($PYTHON_BIN --version) ($(command -v "$PYTHON_BIN"))"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="${SCRIPT_DIR}/src"

echo ""
echo "Installing notebook-doctor CLI in editable mode..."
if ! "$PYTHON_BIN" -m pip install --no-build-isolation -e "$SCRIPT_DIR" 2>/dev/null; then
  "$PYTHON_BIN" -m pip install -e "$SCRIPT_DIR" || echo "[WARN] Editable pip install skipped; run via 'python3 -m notebook_doctor'."
fi

echo ""
echo "Running Python tests..."
"$PYTHON_BIN" -m unittest discover -s "${SCRIPT_DIR}/tests" -v

echo ""
if command -v npm >/dev/null 2>&1; then
  echo "Found npm. Installing & building VSCode extension..."
  npm --prefix "${SCRIPT_DIR}/vscode-extension" install
  npm --prefix "${SCRIPT_DIR}/vscode-extension" test
  echo "[OK] VSCode extension built! Open this folder in VSCode and press F5 to try it."
else
  echo "[INFO] Node.js/npm not found — skipping VSCode extension build (Python CLI is ready)."
fi

echo ""
echo "Previewing 'notebook-doctor demo':"
"$PYTHON_BIN" -m notebook_doctor demo

echo ""
echo "=== Setup complete! ==="
echo "Try running:"
echo "  python3 -m notebook_doctor check     # Check your current environment"
echo "  python3 -m notebook_doctor kernels   # List Jupyter kernels"
echo "  Press F5 in VSCode                   # Launch Extension Development Host"
