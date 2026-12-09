#!/bin/sh
# Checks the Python add-on inside an image that has it (the default settings: Python 3.12 with ruff, pytest and pyright). Run from the root of this repo.
set -e
d=$(mktemp -d)
test -x "${UNIRE_PYTHON:-}" || export UNIRE_PYTHON=/opt/py/py312/bin/python3
python --version | grep -q 'Python 3.12'
python3 --version | grep -q 'Python 3.12'
unire-python list | grep -q py312
uv --version
ruff --version
command -v pytest >/dev/null
command -v pyright-langserver >/dev/null
cd "$d"
uv venv --python "$UNIRE_PYTHON" .venv
printf 'def add(a, b):\n    return a + b\n\n\ndef test_add():\n    assert add(1, 2) == 3\n' > t_test.py
.venv/bin/python -m ensurepip >/dev/null 2>&1 || true
pytest -q t_test.py
ruff check t_test.py
echo "python add-on: all checks passed"
