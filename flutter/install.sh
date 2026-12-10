#!/bin/sh
# Flutter add-on. Runs as root while the image is built; this folder is at
# /opt/unire-addons/flutter. UNIRE_VERSION (a build setting) is the Flutter release.
set -eu
here=/opt/unire-addons/flutter
version=${UNIRE_VERSION:-3.50.2}

# Pinned releases and their checksums (from Google's releases_linux.json). To add one, put its
# version in addon.json's options and its sha256 here.
case "$version" in
  3.50.2) sha=7a625ddf6a3370342e36e9a8b81092150f02455457ba81a17286e1ad0fd71462 ;;
  3.47.9) sha=25ed8c3c29d51a7353f2a944310b478af8214920639524b19c50a19e6c044c5a ;;
  *) echo "unknown Flutter version $version" >&2; exit 1 ;;
esac
case "$(uname -m)" in
  x86_64) ;;
  *) echo "Flutter publishes its Linux SDK for x86-64 only, not $(uname -m)" >&2; exit 1 ;;
esac

apt-get update
apt-get install -y --no-install-recommends ca-certificates curl git unzip xz-utils zip libglu1-mesa
rm -rf /var/lib/apt/lists/*

curl -fsSL "https://storage.googleapis.com/flutter_infra_release/releases/stable/linux/flutter_linux_$version-stable.tar.xz" -o /tmp/flutter.tar.xz
echo "$sha  /tmp/flutter.tar.xz" | sha256sum -c -
tar -xJf /tmp/flutter.tar.xz -C /opt
rm -f /tmp/flutter.tar.xz

# The Android engine builds are about 700 MB and useless without an Android SDK, which the image does not
# have; analyze, test, web builds and the Preview tab do not need them.
rm -rf /opt/flutter/bin/cache/artifacts/engine/android-*

# The SDK is a git checkout and is written to when it runs (its cache and lock files), so the user the
# agent and the Preview run as must own it.
chown -R node:node /opt/flutter
git config --system --add safe.directory /opt/flutter
su node -c "HOME=/tmp /opt/flutter/bin/flutter --version" >/dev/null

# tojunit turns flutter test --machine into JUnit XML, which the test-report add-on shows.
mkdir -p /opt/dart-tools
PUB_CACHE=/opt/dart-tools /opt/flutter/bin/dart pub global activate junitreport
chown -R node:node /opt/dart-tools

chmod 755 "$here"/bin/*
for f in "$here"/bin/*; do ln -sf "$f" /usr/local/bin/"$(basename "$f")"; done
