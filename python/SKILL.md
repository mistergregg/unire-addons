---
name: python
description: Run, test and lint Python projects in the sandbox with the Python versions the owner installed (3.9 to 3.13), uv for venvs and packages, ruff, pytest, mypy and pyright, using the owner's package index if they set one. Use when the task involves Python code, a pyproject.toml, requirements.txt, pip, venvs, pytest, ruff, type checking, or choosing a Python version.
---

# Python add-on

When to use: the project is Python and you need to run it, install its dependencies, run its tests or lint and type-check your change.

## What is set up

- `python` and `python3` run the owner's default Python (`UNIRE_PYTHON`). Every installed version also has its own variable: `PYTHON_39`, `PYTHON_310`, `PYTHON_311`, `PYTHON_312`, `PYTHON_313` (they exist for all versions; only the installed ones have a file). `unire-python list` shows what is installed. For another version in one command: `$PYTHON_311 script.py`, or make the venv with it: `uv venv --python 3.11`.
- A version that is not installed cannot be added from here. If the project needs one (see `requires-python` in `pyproject.toml`, `.python-version`, `tox.ini`), tell the owner to switch it on in Settings, Add-ons, Python, Python versions to install.
- `uv` makes venvs and installs packages quickly: `uv venv --python "$UNIRE_PYTHON"` (the owner's default; leave `--python` out only if the project pins a version), then `uv pip install -r requirements.txt` or `uv pip install -e ".[dev]"`; or `uv sync` for a project with a `uv.lock`. `uv` never downloads another Python. Do not set `UV_PYTHON`: it makes `uv pip install` ignore the project's `.venv`. `pip` also works (`python -m pip`).
- Installed tools (each only if the owner kept it on; `command -v <tool>` tells): `ruff` (`ruff check .`, `ruff format --check .`), `pytest` (with pytest-cov), `mypy`, `pyright`, `bandit -r src` (security checks), `coverage` (`coverage report`, `coverage xml`), `tox`, `nox`, `poetry`. They run from their own environments, so for a project's tests install pytest and the project into the project's venv (`uv pip install pytest -e .`) and run `.venv/bin/python -m pytest`; a pytest that cannot import the project's packages is the usual sign you used the global one.
- `unire-lsp refs|def|symbols file.py:<line> <name>` finds uses, definitions and the symbols of a file with pyright. Point pyright at the venv with a `pyrightconfig.json` (`{"venvPath": ".", "venv": ".venv"}`) or imports of installed packages show up as unresolved.
- If the owner set a package index, pip and uv already use it (`~/.config/pip/pip.conf`, `~/.config/uv/uv.toml`). Do not add `--index-url` or `--extra-index-url` or change those files. If a download fails, say so: the index may need to be allowed in Unire's network settings, or may lack the package.
- If the index needs a login, the owner saved it in Unire, not here: pip and uv then talk to `http://unire-artifacts/python/...`, which Unire answers by fetching from the real index with the login. You never see the login, and it only reads: you cannot upload packages from here. This works only while the chat has network protection on (not Full access).

## How to work

1. Look at `pyproject.toml`, `requirements*.txt`, `uv.lock`, `poetry.lock`, `tox.ini` and the CI config to see how the project is installed and tested, and use that.
2. Make a venv in the project (`uv venv --python "$UNIRE_PYTHON"`, keep `.venv` out of commits: check `.gitignore`), install the dependencies, and run the tests with `.venv/bin/python -m pytest -q`.
3. While you iterate run one test: `-k name` or `path/to/test_file.py::test_name`.
4. If the owner has the `test-report` add-on, run pytest with `--junitxml=junit.xml --cov --cov-report=xml` and then `unire-report`: it shows them the results and coverage in the side panel.
5. Before you finish, run what the project's CI runs (usually `ruff check`, `ruff format --check`, a type check, `pytest`), in the project's venv.

## Limits

- pipenv is not installed, and Poetry, tox and nox only if the owner switched them on: otherwise use `uv pip` or install them into a venv when a project needs one.
- Downloaded packages are cached in the shared home folder (or thrown away with the chat, if the owner chose that), so installs in later chats are quicker.
- Native packages without a wheel for the Python version need compilers, which the image does not have; say so rather than installing build tools.
