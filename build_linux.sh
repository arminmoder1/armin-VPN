#!/usr/bin/env bash
set -euo pipefail

echo "[1/4] Installing build dependencies..."
python3 -m pip install --upgrade pip pyinstaller pywebview pystray pillow

if [ ! -f "./sing-box" ]; then
  echo "[2/4] Downloading sing-box for Linux..."
  bash ./download_singbox.sh
else
  echo "[2/4] Found ./sing-box"
fi

echo "[3/4] Building armin-vpn Linux binary..."
python3 -m PyInstaller --noconfirm --clean --onefile --windowed \
  --name "armin-vpn" \
  --add-data "assets:assets" \
  --add-data "ui:ui" \
  --add-binary "sing-box:." \
  app.py

echo "[4/4] Packaging armin-vpn-linux-x64.tar.gz..."
mkdir -p dist/pkg
cp dist/armin-vpn dist/pkg/armin-vpn
cp assets/armin_vpn.png dist/pkg/armin_vpn.png
tar -czf dist/armin-vpn-linux-x64.tar.gz -C dist/pkg armin-vpn armin_vpn.png
echo "Done: dist/armin-vpn-linux-x64.tar.gz"
