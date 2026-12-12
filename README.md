# KernelDoc

**Catch Python & Jupyter environment mismatches *before* you run a notebook cell — in plain English.**

KernelDoc is a zero-dependency Python CLI and VSCode extension built for junior developers and students tired of cryptic notebook errors like:

- `ValueError: numpy.dtype size changed, may indicate binary incompatibility`
- `ModuleNotFoundError: No module named 'pandas'` right after running `pip install pandas` (the "phantom venv" kernel mismatch)
- VSCode silently falling back to global Python because `ipykernel` wasn't installed in `.venv`

---

## 30-Second Quick Start

### 1. One-Command Setup (Recommended)

**Windows (PowerShell):**
```powershell
.\setup.ps1
```

**macOS / Linux:**
```bash
chmod +x setup.sh && ./setup.sh
```

That single script checks Python, installs `kerneldoc`, runs the tests, builds the VSCode extension (if Node.js is installed), and shows a live demo.

### 2. Run the CLI

```bash
# Check your current project .venv & Jupyter kernel
kerneldoc check

# Preview a simulated broken environment (safe, changes nothing)
kerneldoc demo

# List all Jupyter kernels and spot any pointing to deleted Pythons
kerneldoc kernels

# Interactively apply suggested fixes (asks [y/N] before running anything)
kerneldoc check --fix
```

> **Zero-install option:** You don't even need to install KernelDoc into every virtual environment. Run it from this folder or point it at any `.venv`:
> ```bash
> kerneldoc check --python path/to/.venv/Scripts/python.exe
> ```

### 3. Try the VSCode Extension

1. Open this folder in VSCode (after running `setup.ps1` / `setup.sh`).
2. Press **`F5`** to open the Extension Development Host with `examples/sample_notebook.ipynb`.
3. Check the bottom-right status bar (`Env OK` / `Env: X issue(s)`), or open the Command Palette (`Ctrl+Shift+P` / `Cmd+Shift+P`) and run:
   - `KernelDoc: Check Current Notebook Environment`
   - `KernelDoc: Preview Demo Report`

---

## Why KernelDoc?

| Feature | KernelDoc | Existing Tools |
|---|---|---|
| **Runs inside VSCode automatically** | Checks when you open a `.ipynb` or change kernels | Standalone CLIs you have to remember to run |
| **Plain-English diagnosis** | Tells you *what* broke and *why* without ABI/GLIBC jargon | Deep binary reports aimed at ML infra engineers |
| **1-click fix command** | Targets the exact Python path (`".venv/Scripts/python.exe" -m pip install ...`) | Generic suggestions or bare `pip install` |
| **Works with any env manager** | `venv`, `conda`, `uv`, `poetry`, `pixi`, and global Python | Often tied to one tool (e.g. Pixi only) |
| **Zero Python dependencies** | Pure Python 3.8+ standard library — never breaks your env | Can conflict with the environment you're trying to debug |

---

## Example Output

```text
KernelDoc v0.1.0
----------------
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

1. **Kernel vs. Workspace Interpreter Mismatch ("Phantom venv")** — flags when your notebook's Jupyter kernel uses a different Python than your project `.venv`.
2. **Missing `ipykernel`** — flags when your `.venv` has no `ipykernel`, preventing silent fallback to global Python.
3. **Stale / Broken Jupyter Kernelspecs** — finds `kernel.json` entries pointing to deleted Python paths.
4. **Curated Real-World Package Conflicts** ([`src/kerneldoc/rules/known_bad.json`](src/kerneldoc/rules/known_bad.json)) — NumPy 2.x vs older `pandas`, `matplotlib`, `scikit-learn`, `scipy`, `numba`, `torch`, `tensorflow`, `opencv-python`; Python 3.12+/3.13+ floors; `jupyter_client`/`ipykernel`/`pyzmq` issues.
5. **Broken Package Dependencies** — scans `importlib.metadata` for missing or mismatched required dependencies.

---

## Project Structure

```text
├── src/kerneldoc/                # Zero-dependency Python diagnostic core & CLI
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
└── .github/workflows/ci.yml      # Cross-platform CI (Python 3.11–3.13 + TS extension)
```

---

## Contributing a New Compatibility Rule

Adding a rule doesn't require touching Python or TypeScript code — just add an entry to [`src/kerneldoc/rules/known_bad.json`](src/kerneldoc/rules/known_bad.json) and run:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

---

## License

[MIT](LICENSE)
