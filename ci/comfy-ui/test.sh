#!/bin/sh
# Checks the ComfyUI control add-on: its tests run against a stub of ComfyUI's
# API, so no GPU and no model download are needed. Run from the root of this repo.
set -e
cd "$(dirname "$0")/../.."
python3 -m unittest discover -s comfy-ui/tests
if command -v ruff >/dev/null; then
    ruff check comfy-ui
    ruff format --check comfy-ui
fi
# The CLI must run with a stock python3 and nothing else installed.
python3 comfy-ui/bin/unire-comfy --help >/dev/null
python3 - <<'PY'
import sys
sys.path.insert(0, "comfy-ui")
import comfyaddon.cli, comfyaddon.client, comfyaddon.wsclient, comfyaddon.workflows, comfyaddon.config, comfyaddon.server
print("imports ok")
PY
echo "comfy-ui add-on: all checks passed"
