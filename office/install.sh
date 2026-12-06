#!/bin/sh
# Office documents add-on. Runs as root while the image is built; this folder is
# at /opt/unire-addons/office. The PATH it needs is set by the add-on (addon.json).
set -eu
here=/opt/unire-addons/office

apt-get update
apt-get install -y --no-install-recommends \
  libreoffice-writer libreoffice-calc libreoffice-impress \
  poppler-utils fonts-liberation fonts-dejavu-core
rm -rf /var/lib/apt/lists/*

# Python libraries in their own venv, so the system python stays as it was.
python3 -m venv /opt/office
/opt/office/bin/pip install --no-cache-dir --upgrade pip
/opt/office/bin/pip install --no-cache-dir openpyxl python-docx python-pptx reportlab pandas pypdf pdfplumber pillow

chmod 755 "$here"/bin/*
for f in "$here"/bin/*; do ln -sf "$f" /usr/local/bin/"$(basename "$f")"; done
