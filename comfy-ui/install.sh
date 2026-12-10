#!/bin/sh
# ComfyUI control add-on: the unire-comfy CLI. Pure Python standard library, so
# there is nothing to install beyond putting the command on PATH.
# Runs as root while the image is built; this folder is at /opt/unire-addons/comfy-ui.
set -eu
here=/opt/unire-addons/comfy-ui

chmod 755 "$here"/bin/*
for f in "$here"/bin/*; do ln -sf "$f" /usr/local/bin/"$(basename "$f")"; done

# Fail the image build early if the package does not even parse.
python3 -m compileall -q "$here/comfyaddon" >/dev/null
