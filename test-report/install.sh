#!/bin/sh
# Test and coverage report add-on. Runs as root while the image is built; this folder is at
# /opt/unire-addons/test-report. The command is a Python 3 script that needs only the standard library.
set -eu
here=/opt/unire-addons/test-report
chmod 755 "$here"/bin/*
ln -sf "$here/bin/unire-report" /usr/local/bin/unire-report
