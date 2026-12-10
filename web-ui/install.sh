#!/bin/sh
# Web UI add-on. Runs as root while the image is built; this folder is at /opt/unire-addons/web-ui.
# It only puts the preview command on the PATH: Node and Chromium are in the sandbox image already.
set -eu
here=/opt/unire-addons/web-ui
chmod 755 "$here"/bin/*
for f in "$here"/bin/*; do ln -sf "$f" /usr/local/bin/"$(basename "$f")"; done
