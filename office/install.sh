#!/bin/sh
# Office documents add-on. Runs as root while the image is built; this folder is
# at /opt/unire-addons/office. /opt/office/bin is put last on the PATH by the add-on (addon.json), so it never
# hides another add-on's python; office-python runs the venv's Python.
set -eu
here=/opt/unire-addons/office

apt-get update
apt-get install -y --no-install-recommends \
  libreoffice-writer libreoffice-calc libreoffice-impress \
  poppler-utils fonts-liberation fonts-dejavu-core
rm -rf /var/lib/apt/lists/*

# Python libraries in their own venv, so the system python stays as it was.
/usr/bin/python3 -m venv /opt/office
/opt/office/bin/pip install --no-cache-dir --upgrade pip
/opt/office/bin/pip install --no-cache-dir openpyxl python-docx python-pptx reportlab pandas pypdf pdfplumber pillow

chmod 755 "$here"/bin/*
for f in "$here"/bin/*; do ln -sf "$f" /usr/local/bin/"$(basename "$f")"; done

# With no other add-on giving python, python and python3 are this venv's Python, as they always were
# here. Another add-on that installs later (the python add-on) replaces them, which is the point.
for name in python python3; do
  if [ ! -e "/usr/local/bin/$name" ]; then
    printf '#!/bin/sh\nexec /opt/office/bin/python "$@"\n' > "/usr/local/bin/$name"
    chmod 755 "/usr/local/bin/$name"
  fi
done
