#!/bin/zsh
set -eu
umask 077
cd "${0:A:h}"
[[ $(/usr/bin/uname -m) == arm64 ]] || { echo "Apple Silicon benötigt. Terminal ohne Rosetta öffnen."; exit 1; }
base="$HOME/Library/Application Support/LDI Mac OCR"
mkdir -p "$base"
if [[ ! -x "$base/uv" ]]; then
  echo "Lade den Paketmanager uv für diese Installation …"
  temp=$(/usr/bin/mktemp -d)
  trap '/bin/rm -f "$temp/uv.tar.gz" "$temp/uv"; /bin/rmdir "$temp"' EXIT
  /usr/bin/curl --proto '=https' --proto-redir '=https' -fL https://github.com/astral-sh/uv/releases/download/0.8.22/uv-aarch64-apple-darwin.tar.gz -o "$temp/uv.tar.gz"
  digest=$(/usr/bin/shasum -a 256 "$temp/uv.tar.gz" | /usr/bin/cut -d ' ' -f1)
  [[ "$digest" == 3f61099e261e449527141dbf125629fab33ad696468c8c90cebbac40185a306c ]] || { echo "Prüfsumme falsch"; exit 1; }
  /usr/bin/tar -xzf "$temp/uv.tar.gz" -C "$temp" --strip-components 1 uv-aarch64-apple-darwin/uv
  /usr/bin/install -m 700 "$temp/uv" "$base/uv"
fi
export UV_PYTHON_INSTALL_DIR="$base/python"
"$base/uv" venv --managed-python --python 3.12 --allow-existing "$base/bootstrap/.venv"
"$base/bootstrap/.venv/bin/python" scripts/mac_ocr/manage.py install
