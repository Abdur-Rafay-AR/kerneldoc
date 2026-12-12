# Notebook Env Doctor

*A VSCode-integrated, junior-dev-friendly Python/Jupyter environment compatibility checker*

## Problem

Python notebook users (especially in VSCode) frequently hit cryptic runtime errors caused by version mismatches between the Python interpreter, the Jupyter kernel, and installed packages (`numpy`, `pandas`, `ipykernel`, etc.) — e.g. `ImportError: numpy.dtype size changed`, a kernel silently using the wrong interpreter (`ModuleNotFoundError` right after `pip install`), or `ipykernel` being missing or incompatible with the selected Python version.

Existing tools solve pieces of this but not the whole problem:

- **PyBinaryGuard / compatibillabuddy** — deep binary/ABI/CUDA diagnosis, but standalone CLIs you must remember to run manually. Built for ML infra power users, not beginners.
- **Pixi VSCode extension** — fixes kernel-selection issues, but only for people using Pixi specifically as their environment manager.
- **VSCode's own Jupyter extension** — discovers and lists kernels, but does not validate whether a kernel's packages are actually compatible with each other or match the workspace's active `.venv`.

**The gap:** no tool sits inside the actual VSCode notebook/kernel-selection moment, works regardless of env manager (`venv`, `conda`, `uv`, `poetry`, `pixi`, global), and explains mismatches in plain language a junior developer can act on immediately — not a GLIBC/ABI report, but *"your numpy (2.1.0) and pandas (2.0.3) don't work together — run this one command."*

## Target User

Junior/intermediate Python developers and students working in Jupyter notebooks inside VSCode, who hit environment errors they don't have the context to diagnose themselves.

## Spec Review & Angle Refinement

Reviewing the original v1/v2 split revealed three critical design improvements needed to make the product actually deliver on its pitch:

1. **VSCode integration belongs in v1, not deferred to v2.**
   The core differentiator is diagnosing *before* you run a cell inside VSCode without having to remember a CLI command. Deferring VSCode to v2 would ship the exact UX flaw we criticized in existing tools.
   **Refinement:** Build *both* a standalone Python CLI (`notebook-doctor`) and a lightweight VSCode extension (`Notebook Env Doctor`) backed by the exact same diagnostic engine.

2. **Zero third-party Python dependencies for the diagnostic core.**
   If `notebook-doctor` depends on `packaging`, `rich`, `tomli`, or `pydantic`, installing it into a student's broken environment can fail or mutate their packages.
   **Refinement:** Pure Python 3.8+ standard library only (`json`, `importlib.metadata`, `subprocess`, `pathlib`, `re`). Because it uses zero third-party packages, the VSCode extension can bundle and run the probe directly against *any* Python interpreter path without requiring the user to `pip install notebook-doctor` in every virtual environment.

3. **Include the "Phantom Interpreter" & "Missing `ipykernel`" checks from day one.**
   In practice, junior devs hit two failures as often as NumPy/pandas ABI breaks:
   - Running `pip install pandas` in their terminal `.venv` while their Jupyter kernel points to global Python (or another `kernelspec`), resulting in `ModuleNotFoundError`.
   - Creating a fresh `.venv` without `ipykernel`, causing VSCode to silently fall back to a global kernel.
   - Interpreter-qualified fix commands: never recommend bare `pip install ...` (which may target the wrong Python); always emit the exact path or manager command (e.g., `".venv\Scripts\python.exe" -m pip install "pandas>=2.2.2"` or `conda install ...`).

## Core Architecture

1. **Zero-Dependency Diagnostic Core & CLI (`src/notebook_doctor/`)**
   - Pure-stdlib PEP 440 version parser & range matcher (`versioning.py`).
   - Environment & kernel inspector (`inspector.py`) that probes any target Python interpreter via a self-contained stdlib script, detects env managers (`venv`, `conda`, `uv`, `poetry`, `pixi`, `global`), discovers Jupyter `kernelspec` (`kernel.json`) paths, and checks `importlib.metadata` dependency integrity.
   - Curated compatibility database (`rules/known_bad.json`) covering real-world breaks:
     - NumPy 2.x vs older `pandas`, `matplotlib`, `scikit-learn`, `scipy`, `numba`, `torch`, `tensorflow`
     - Python 3.12+ missing `setuptools`/`distutils` and older `ipykernel` / `numpy` / `pandas`
     - Python 3.13+ package compatibility floors
     - Python <3.9 EOL package mismatches
     - `ipykernel` vs `jupyter_client` / `traitlets` / `pyzmq` issues
   - Plain-English CLI (`notebook-doctor check`, `kernels`, `rules`, `demo`, `--json`, `--fix`).

2. **VSCode Extension (`vscode-extension/`)**
   - Automatically checks the environment when opening a `.ipynb` notebook, switching notebook editors, or selecting/changing a kernel (integrates with `vscode.notebooks` + `ms-toolsai.jupyter` API when available, with automatic workspace `.venv` / `kernelspec` fallback).
   - Status bar indicator (`Env OK` / `Env Warning` / `Env Issue`) + plain-English problem panel + notification with **1-click "Run Fix in Terminal"** and **"Copy Fix Command"**.
   - Bundles a synced copy of the stdlib Python diagnostic core so zero `pip install` is needed by the end user.

3. **Junior-Dev-Friendly Onboarding**
   - One-command setup scripts (`setup.ps1` for Windows, `setup.sh` for macOS/Linux).
   - Ready-to-run `.vscode/launch.json` (`F5` to launch Extension Development Host) and `.vscode/tasks.json`.
   - Interactive `notebook-doctor demo` mode so new contributors can see a simulated broken environment caught in 5 seconds without breaking their own Python install.

## Out of Scope for V1 (Future Roadmap)

- Deep CUDA / cuDNN / GLIBC binary symbol inspection (handled by tools like PyBinaryGuard).
- Remote/Docker/SSH kernel probing via Jupyter Server REST API.
- Community rule registry auto-updates over HTTPS.
