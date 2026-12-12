# KernelDoc

**Catch Python & Jupyter environment mismatches *before* you run a notebook cell, in plain English.**

KernelDoc automatically checks your `.ipynb` notebook's selected Jupyter kernel and project Python environment (`.venv`, `conda`, `uv`, `poetry`, `pixi`, or global) and tells you the exact command to fix mismatches.

## What It Catches

- **Phantom venv / Kernel Mismatch**: When your notebook kernel uses a different Python than your project `.venv` (the classic "I ran `pip install` in terminal, why does my notebook say `ModuleNotFoundError`?" bug).
- **Missing `ipykernel`**: When your `.venv` lacks `ipykernel`, causing VSCode to silently fall back to global Python.
- **Known Package Incompatibilities**: NumPy 2.x vs older `pandas`, `matplotlib`, `scikit-learn`, `scipy`, `numba`, `torch`, `tensorflow`, `opencv-python`; Python 3.12+/3.13+ incompatibilities; and `jupyter_client`/`ipykernel`/`pyzmq` mismatches.
- **Broken Dependencies**: Missing or incompatible required dependencies detected via `importlib.metadata`.

## Features

- **Automatic checks** when opening a notebook, switching notebooks, or changing kernels.
- **Status bar health indicator** (`Env OK` / `Env: X issue(s)`) with click-to-open report.
- **1-click "Run Fix in Terminal"** and **"Copy Command"** buttons targeting the exact Python interpreter path.
- **Zero Python `pip install` needed**: Bundles the pure-stdlib diagnostic core directly in the extension.

## Commands

Open the Command Palette (`Ctrl+Shift+P` / `Cmd+Shift+P`):

- `KernelDoc: Check Current Notebook Environment`
- `KernelDoc: Open Diagnostic Report`
- `KernelDoc: Preview Demo Report`
- `KernelDoc: Run Suggested Fix in Terminal`

## Requirements

- Python 3.8+ installed on your machine.

## CLI & Source

- **CLI**: `pip install kerneldoc` ([PyPI](https://pypi.org/project/kerneldoc/))
- **Source & Issue Tracker**: [github.com/Abdur-Rafay-AR/kerneldoc](https://github.com/Abdur-Rafay-AR/kerneldoc)
