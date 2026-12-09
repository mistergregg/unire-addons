#!/bin/sh
# Checks the test-report add-on inside an image that has it. Run from the root of this repo.
set -e
command -v unire-report >/dev/null
python3 -m unittest discover -s test-report/tests
d=$(mktemp -d)
cd "$d"
unire-report -o "$d/unire-report.json" /workspace/test-report/tests/fixtures | grep -q "Tests: 10"
test -s "$d/unire-report.json"
echo "test-report add-on: all checks passed"
