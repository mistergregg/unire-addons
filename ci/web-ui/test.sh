#!/bin/sh
# Checks the web-ui add-on inside an image that has it. Run from the root of this repo.
set -e
command -v web-preview-vite >/dev/null
d=$(mktemp -d)
cd "$d"
npm create vite@latest app -- --template react --no-interactive >/dev/null
cd app
# the Vite recipe's command: installs the packages and starts the dev server on port 8080
web-preview-vite </dev/null >"$d/run.log" 2>&1 &
pid=$!
n=0
until curl -fs -o /dev/null http://127.0.0.1:8080/; do
  n=$((n + 1)); [ "$n" -lt 90 ] || { echo "the dev server did not answer"; cat "$d/run.log"; kill $pid 2>/dev/null; exit 1; }
  sleep 2
done
# a host name other than localhost is refused by the dev server: the recipe's host_header is what avoids it
test "$(curl -s -o /dev/null -w '%{http_code}' -H 'Host: some-name.lan:9101' http://127.0.0.1:8080/)" = 403
test "$(curl -s -o /dev/null -w '%{http_code}' -H 'Host: localhost' http://127.0.0.1:8080/)" = 200
kill $pid 2>/dev/null || true
echo "web-ui add-on: all checks passed"
