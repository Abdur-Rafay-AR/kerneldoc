<div align="center">
  <img src="vscode-extension/media/icon.png" alt="KernelDoc logo" width="120" />

  <h1>KernelDoc</h1>

  <p>
    <strong>Catch Python &amp; Jupyter environment mismatches <em>before</em> you run a notebook cell, in plain English.</strong>
  </p>

  <p>
    <a href="https://pypi.org/project/kerneldoc/">
      <img src="https://img.shields.io/pypi/v/kerneldoc.svg" alt="PyPI version" />
    </a>
    <a href="https://pepy.tech/projects/kerneldoc">
      <img src="https://static.pepy.tech/personalized-badge/kerneldoc?period=total&amp;units=INTERNATIONAL_SYSTEM&amp;left_color=BLACK&amp;right_color=GREEN&amp;left_text=downloads" alt="PyPI Downloads" />
    </a>
    <a href="https://marketplace.visualstudio.com/items?itemName=AbdurRafay.kerneldoc-vscode">
      <img src="https://vsmarketplacebadges.dev/version/AbdurRafay.kerneldoc-vscode.svg" alt="VS Code Marketplace Version" />
    </a>
    <a href="https://github.com/Abdur-Rafay-AR/kerneldoc/actions/workflows/ci.yml">
      <img src="https://github.com/Abdur-Rafay-AR/kerneldoc/actions/workflows/ci.yml/badge.svg" alt="CI" />
    </a>
    <a href="https://www.python.org/downloads/">
      <img src="https://img.shields.io/badge/python-3.8%2B-blue.svg" alt="Python 3.8+" />
    </a>
    <a href="LICENSE">
      <img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License: MIT" />
    </a>
  </p>
</div>


KernelDoc is a zero-dependency Python CLI and VS Code extension built for junior developers and students tired of cryptic notebook errors like:

- `ValueError: numpy.dtype size changed, may indicate binary incompatibility`
- `ModuleNotFoundError: No module named 'pandas'` right after running `pip install pandas` (the "phantom venv" kernel mismatch)
- VS Code silently falling back to global Python because `ipykernel` wasn't installed in `.venv`

---

## Quick Start

### 1. VS Code Extension (No `pip install` Needed)

Install **[KernelDoc for Jupyter](https://marketplace.visualstudio.com/items?itemName=AbdurRafay.kerneldoc-vscode)** from the VS Code Marketplace, or press `Ctrl+P` / `Cmd+P` in VS Code and run:

```text
ext install AbdurRafay.kerneldoc-vscode
```

Open any `.ipynb` notebook and check the bottom-right status bar (`Env OK` / `Env: X issue(s)`), or open the Command Palette (`Ctrl+Shift+P` / `Cmd+Shift+P`) and run:
- `KernelDoc: Check Current Notebook Environment`
- `KernelDoc: Preview Demo Report`

### 2. Python CLI

```bash
pip install kerneldoc
```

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

> **Zero-install option:** You don't need to install KernelDoc into every virtual environment. Run it from one environment and point it at any `.venv`:
> ```bash
> kerneldoc check --python path/to/.venv/Scripts/python.exe
> ```

---

## Why KernelDoc?

| Feature | KernelDoc | Existing Tools |
|---|---|---|
| **Runs inside VSCode automatically** | Checks when you open a `.ipynb` or change kernels | Standalone CLIs you have to remember to run |
| **Plain-English diagnosis** | Tells you *what* broke and *why* without ABI/GLIBC jargon | Deep binary reports aimed at ML infra engineers |
| **1-click fix command** | Targets the exact Python path (`".venv/Scripts/python.exe" -m pip install ...`) | Generic suggestions or bare `pip install` |
| **Works with any env manager** | `venv`, `conda`, `uv`, `poetry`, `pixi`, and global Python | Often tied to one tool (e.g. Pixi only) |
| **Zero Python dependencies** | Pure Python 3.8+ standard library (never breaks your env) | Can conflict with the environment you're trying to debug |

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

1. **Kernel vs. Workspace Interpreter Mismatch ("Phantom venv")**: flags when your notebook's Jupyter kernel uses a different Python than your project `.venv`.
2. **Missing `ipykernel`**: flags when your `.venv` has no `ipykernel`, preventing silent fallback to global Python.
3. **Stale / Broken Jupyter Kernelspecs**: finds `kernel.json` entries pointing to deleted Python paths.
4. **Curated Real-World Package Conflicts** ([`src/kerneldoc/rules/known_bad.json`](src/kerneldoc/rules/known_bad.json)): NumPy 2.x vs older `pandas`, `matplotlib`, `scikit-learn`, `scipy`, `numba`, `torch`, `tensorflow`, `opencv-python`; Python 3.12+/3.13+ floors; `jupyter_client`/`ipykernel`/`pyzmq` issues.
5. **Broken Package Dependencies**: scans `importlib.metadata` for missing or mismatched required dependencies.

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

## Development Setup

Clone the repository and run the one-command setup script to install `kerneldoc` in editable mode, run tests, build the VS Code extension, and preview the demo:

**Windows (PowerShell):**
```powershell
.\setup.ps1
```

**macOS / Linux:**
```bash
chmod +x setup.sh && ./setup.sh
```

To test the extension locally in VS Code, open this folder and press **`F5`** to launch the Extension Development Host with `examples/sample_notebook.ipynb`.

---

## Contributing a New Compatibility Rule

Adding a rule doesn't require touching Python or TypeScript code: just add an entry to [`src/kerneldoc/rules/known_bad.json`](src/kerneldoc/rules/known_bad.json) and run:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

---

## License

[MIT](LICENSE)
