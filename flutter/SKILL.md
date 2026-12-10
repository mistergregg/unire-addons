---
name: flutter
description: Build, analyze, test and look at Flutter and Dart apps in the sandbox with the Flutter SDK (flutter pub get, flutter analyze, flutter test with coverage, dart format, flutter build web, flutter-shot pictures), and let the owner try the app in Unire's Preview tab before merging. Use when the task involves Flutter or Dart code, a pubspec.yaml, widgets, screens, or the look of an app.
---

# Flutter add-on

When to use: the project has a `pubspec.yaml` (Flutter or plain Dart) and you need to run its checks, look at the result or let the owner try it.

## What is set up

- `flutter` and `dart` are on the PATH (SDK in `/opt/flutter`, the owner picked the version; `flutter --version` tells). Linux x86-64, web and tests only: there is no Android SDK, no iOS toolchain and no emulator, so you cannot build an APK or run on a device. Say so if the task needs one.
- Packages come from pub.dev through Unire's network filter. The pub cache (`PUB_CACHE`) is kept between chats unless the owner chose otherwise, so `flutter pub get` is quick after the first time.
- Nothing asks questions: analytics are off. Do not run `flutter run` in the foreground (it never ends and waits for keys).

## How to work

1. `flutter pub get` once, and again whenever you change `pubspec.yaml`.
2. After each change: `dart format .` (or `dart format --output=none --set-exit-if-changed lib test` to only check), `flutter analyze`, `flutter test`. Run the full set before you finish. Fix what `flutter analyze` reports rather than adding `// ignore` comments, unless the project already does.
3. Tests: `flutter test` runs everything under `test/`; one file: `flutter test test/foo_test.dart`; one test: `--plain-name "text"`. Widget tests run without a device. Golden-file tests: only update goldens (`--update-goldens`) when the owner asked for a visual change, and say so.
4. Show the owner the results: `flutter test --coverage` writes `coverage/lcov.info`, and `flutter test --machine | tojunit -o junit.xml` writes JUnit XML. If the `test-report` add-on is on, run `unire-report` afterwards and the owner sees tests and coverage in the side panel.

## Looking at the app

- Quick picture: `flutter build web` (about a minute), then `flutter-shot out.png 390x800` (size is optional) draws `build/web` in headless Chromium and saves a picture. Look at it yourself and share it with the owner (`unire share out.png`) when the change is visual. Take it at phone and desktop widths when the layout matters. (`unire-shot` is too quick for Flutter's startup: it shows a blank page.)
- To let the owner try the real, running app: tell them to open the **Preview** tab of the chat side panel and start the preview. It runs this chat's workspace (your branch, with your uncommitted changes), in the same Flutter version as yours, and reloads on a hot restart from there. That is how they test before merging. Do not start `flutter run` yourself for this. If the owner says the preview shows an old version or an error, look at its log (the preview's **Logs**), reproduce it with `flutter analyze` and `flutter build web`, and fix it.
- A repo can say how to preview in `unire.preview.json` (see Unire's previews doc): useful in a monorepo (`"dir": "app"`).

## Limits

- The first `flutter pub get` or `flutter build web` in a chat can take a minute or two. Native packages (plugins that need Android/iOS) do not run on the web: a plugin without web support fails at run time in the preview.
- Packages from a private pub server need the owner to set that up; it is not part of this add-on.
