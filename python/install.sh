#!/bin/sh
# Python add-on. Runs as root while the image is built; this folder is at
# /opt/unire-addons/python. Which Pythons and tools to install come from the
# add-on's settings, as UNIRE_VERSIONS and UNIRE_TOOLS ("a,!b,c": b is switched off).
set -eu
here=/opt/unire-addons/python
versions=${UNIRE_VERSIONS:-py312}
tools=${UNIRE_TOOLS:-ruff,pytest,pyright}

on() { echo ",$1," | grep -q ",$2,"; }

case "$(uname -m)" in
  x86_64) arch=x86_64 ;;
  aarch64|arm64) arch=aarch64 ;;
  *) echo "unsupported architecture $(uname -m)" >&2; exit 1 ;;
esac

apt-get update
apt-get install -y --no-install-recommends ca-certificates curl
rm -rf /var/lib/apt/lists/*

# uv installs and manages the Pythons (standalone builds), venvs and tools.
base="https://github.com/astral-sh/uv/releases/latest/download/uv-$arch-unknown-linux-gnu"
curl -fsSL "$base.tar.gz" -o /tmp/uv.tgz
curl -fsSL "$base.tar.gz.sha256" -o /tmp/uv.sha
echo "$(cut -d' ' -f1 /tmp/uv.sha)  /tmp/uv.tgz" | sha256sum -c -
mkdir -p /tmp/uv && tar -xzf /tmp/uv.tgz -C /tmp/uv --strip-components=1
install -m 755 /tmp/uv/uv /tmp/uv/uvx /usr/local/bin/
rm -rf /tmp/uv /tmp/uv.tgz /tmp/uv.sha
uv --version

export UV_PYTHON_INSTALL_DIR=/opt/python UV_PYTHON_DOWNLOADS=automatic
mkdir -p /opt/py
first=""
for id in py39 py310 py311 py312 py313; do
  on "$versions" "$id" || continue
  v="3.${id#py3}"
  echo "installing Python $v"
  uv python install "$v"
  exe=$(readlink -f "$(uv python find "$v")")
  case "$exe" in /opt/python/*) ;; *) echo "uv found $exe, not the Python it just installed" >&2; exit 1 ;; esac
  home=$(dirname "$(dirname "$exe")")
  ln -sfn "$home" "/opt/py/$id"
  test -x "/opt/py/$id/bin/python3"
  [ -n "$first" ] || first=$id
done
[ -n "$first" ] || { echo "no Python was installed: switch at least one on" >&2; exit 1; }

# Tools get their own environments, so a project's venv is never touched.
export UV_TOOL_DIR=/opt/uv-tools UV_TOOL_BIN_DIR=/usr/local/bin
for t in ruff pytest mypy; do
  if on "$tools" "$t"; then uv tool install --python "/opt/py/$first/bin/python3" "$t"; fi
done
if on "$tools" pyright; then npm install -g pyright; fi

chmod 755 "$here"/bin/*
for t in python python3; do ln -sf "$here/bin/py-tool" "/usr/local/bin/$t"; done
for t in pip pip3; do ln -sf "$here/bin/py-pip" "/usr/local/bin/$t"; done
ln -sf "$here/bin/unire-python" /usr/local/bin/unire-python
chmod -R a+rX /opt/python /opt/py /opt/uv-tools
