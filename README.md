# Notebook Env Doctor

**Catch Python & Jupyter environment mismatches *before* you run a notebook cell — in plain English.**

Notebook Env Doctor is a zero-dependency Python diagnostic CLI and VSCode extension built for junior developers, students, and anyone tired of cryptic errors like:

- `ValueError: numpy.dtype size changed, may indicate binary incompatibility`
- `ModuleNotFoundError: No module named 'pandas'` right after running `pip install pandas` (the "phantom venv" kernel mismatch)
- VSCode silently falling back to a global Python because `ipykernel` wasn't installed in `.venv`

---

## Why Notebook Env Doctor?

| Feature | Notebook Env Doctor | Existing Tools |
|---|---|---|
| **Runs inside VSCode automatically** | Checks when you open a `.ipynb` or change kernels | Standalone CLIs you have to remember to run |
| **Plain-English diagnosis** | Tells you *what* broke and *why* without ABI/GLIBC jargon | Deep binary reports aimed at ML infra engineers |
| **1-click fix command** | Targets the exact Python executable (`".venv/Scripts/python.exe" -m pip install ...`) | Generic suggestions or bare `pip install` |
| **Works with any env manager** | `venv`, `conda`, `uv`, `poetry`, `pixi`, and global Python | Often tied to one tool (e.g. Pixi only) |
| **Zero Python dependencies** | Pure Python 3.8+ standard library — never breaks your env | Can conflict with the environment you're trying to debug |

---

## 60-Second Quick Start (for Junior Devs)

### Option 1: One-Command Setup (Recommended)

**Windows (PowerShell):**
```powershell
.\setup.ps1
```

**macOS / Linux:**
```bash
chmod +x setup.sh
./setup.sh
```

The setup script checks Python, installs `notebook-doctor`, runs the test suite, builds the VSCode extension (if Node.js is installed), and previews a simulated broken environment.

### Option 2: Use the CLI Directly (Zero Dependencies)

```bash
# Install in editable mode
pip install -e .

# Check your current project environment & Jupyter kernel
notebook-doctor check

# Preview what a broken environment report looks like (safe simulation)
notebook-doctor demo

# List all Jupyter kernelspecs and flag any pointing to deleted Pythons
notebook-doctor kernels

# Interactively fix issues (asks [y/N] before running anything)
notebook-doctor check --fix
```

> **Tip:** You don't even have to `pip install` it inside every virtual environment. Run it from your repo or point it at any `.venv` with `--python`:
> ```bash
> notebook-doctor check --python path/to/.venv/Scripts/python.exe
> ```

### Option 3: Try the VSCode Extension Locally

1. Open this repository folder in VSCode.
2. Make sure you ran `npm --prefix vscode-extension install` (or `setup.ps1` / `setup.sh`).
3. Press **`F5`** to launch the **Extension Development Host** with `examples/sample_notebook.ipynb` open.
4. Look at the bottom-right status bar (`Env OK` / `Env: X issue(s)`), or open the Command Palette (`Ctrl+Shift+P` / `Cmd+Shift+P`) and run:
   - `Notebook Env Doctor: Check Current Notebook Environment`
   - `Notebook Env Doctor: Preview Demo Report`

---

## Example Output

```text
Notebook Env Doctor v0.1.0
--------------------------
Python:  3.12.4 (venv: .venv)
Path:    C:\projects\data-101\.venv\Scripts\python.exe

Found 3 error(s) and 0 warning(s) in '.venv' (Python 3.12.4) [SIMULATED DEMO].

1. [ERROR] NumPy 2.x is incompatible with your older pandas version
   Why:  pandas 2.0.3 was built for NumPy 1.x and crashes when paired with NumPy 2.1.0. Upgrade pandas to 2.2.2+ (recommended) or downgrade NumPy below 2.0.
   Sign: ValueError: numpy.dtype size changed, may indicate binary incompatibility
   Fix:  C:\projects\data-101\.venv\Scripts\python.exe -m pip install --upgrade "pandas>=2.2.2"
   Alt:  C:\projects\data-101\.venv\Scripts\python.exe -m pip install "numpy<2"
```

---

## What It Checks

1. **Kernel vs. Workspace Interpreter Mismatch ("Phantom venv")**
   Detects when your notebook's Jupyter kernel points to a different Python (e.g., global Python) than your workspace `.venv` / active terminal.
2. **Missing `ipykernel` in Active Environment**
   Flags when your `.venv` lacks `ipykernel`, preventing VSCode from silently falling back to another interpreter.
3. **Stale / Broken Jupyter Kernelspecs**
   Finds `kernel.json` entries pointing to Python executables that no longer exist.
4. **Curated Real-World Package Conflicts (`src/notebook_doctor/rules/known_bad.json`)**
   - NumPy 2.x vs older `pandas`, `matplotlib`, `scikit-learn`, `scipy`, `numba`, `torch`, `tensorflow`, `opencv-python`
   - Python 3.12+ & 3.13+ incompatibilities (`ipykernel`, `numpy`, `pandas`, `ipython`)
   - `jupyter_client` 8+ vs older `ipykernel`, `pyzmq` 26+ vs older `jupyter_client`, Python 3.8 EOL conflicts
5. **Broken Package Dependencies**
   Uses Python's built-in `importlib.metadata` to spot missing or mismatched required dependencies.

---

## Project Structure

```text
├── src/notebook_doctor/          # Zero-dependency Python diagnostic core & CLI
│   ├── rules/known_bad.json      # Curated compatibility rules database
│   ├── versioning.py             # Pure-stdlib PEP 440 parser & range matcher
│   ├── inspector.py              # Interpreter probe & Jupyter kernelspec scanner
│   ├── checker.py                # Rule evaluator & fix command generator
│   └── cli.py                    # Plain-English CLI & interactive --fix mode
├── tests/                        # Python unittest suite (zero external deps)
├── vscode-extension/             # VSCode extension wrapping the bundled core
│   ├── src/extension.ts          # Notebook/kernel listeners, status bar & commands
│   ├── src/reportPanel.ts        # Interactive HTML report with 1-click terminal fix
│   └── scripts/sync-python.js    # Syncs Python core into extension/bundled/
├── examples/sample_notebook.ipynb
├── setup.ps1 / setup.sh          # One-command onboarding scripts
└── .github/workflows/ci.yml      # Cross-platform CI (Python 3.9–3.12 + TS extension)
```

---

## Contributing a New Compatibility Rule

Adding a rule doesn't require touching Python or TypeScript code — just add an entry to [`src/notebook_doctor/rules/known_bad.json`](src/notebook_doctor/rules/known_bad.json) and run:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

---

## License

[MIT](LICENSE)
