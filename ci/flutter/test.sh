#!/bin/sh
# Checks the Flutter add-on inside an image that has it (the default settings). Run from the root of this repo.
set -e
d=$(mktemp -d)
cd "$d"
flutter --version | grep -q "Flutter 3.50.2"
command -v dart >/dev/null
flutter create --platforms=web --no-pub app >/dev/null
cd app
flutter pub get
flutter analyze
dart format --output=none --set-exit-if-changed lib test
flutter test --coverage
flutter test --machine | tojunit -o junit.xml
grep -q "<testcase" junit.xml
test -s coverage/lcov.info
flutter build web
flutter-shot "$d/shot.png" 390x700
test -s "$d/shot.png"
# the Preview recipe's command (flutter run -d web-server) answers over HTTP
flutter run -d web-server --web-hostname 127.0.0.1 --web-port 8080 </dev/null >"$d/run.log" 2>&1 &
pid=$!
n=0
until curl -fs -o /dev/null http://127.0.0.1:8080/; do
  n=$((n + 1)); [ "$n" -lt 60 ] || { echo "the web server did not answer"; cat "$d/run.log"; kill $pid 2>/dev/null; exit 1; }
  sleep 2
done
kill $pid 2>/dev/null || true
echo "flutter add-on: all checks passed"
