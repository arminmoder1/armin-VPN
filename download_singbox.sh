#!/usr/bin/env bash
set -euo pipefail

VERSION="1.10.7"
ARCH="$(uname -m)"
case "$ARCH" in
  x86_64|amd64) SB_ARCH="linux-amd64" ;;
  aarch64|arm64) SB_ARCH="linux-arm64" ;;
  *) echo "Unsupported architecture: $ARCH"; exit 1 ;;
esac

TAR_NAME="sing-box-${VERSION}-${SB_ARCH}.tar.gz"
URL="https://github.com/SagerNet/sing-box/releases/download/v${VERSION}/${TAR_NAME}"

echo "[1/3] Downloading sing-box v${VERSION} (${SB_ARCH})..."
curl -fSL "$URL" -o "$TAR_NAME"

echo "[2/3] Extracting sing-box..."
rm -rf singbox_tmp
mkdir -p singbox_tmp
tar -xzf "$TAR_NAME" -C singbox_tmp
cp "singbox_tmp/sing-box-${VERSION}-${SB_ARCH}/sing-box" ./sing-box
chmod +x ./sing-box

echo "[3/3] Cleaning up..."
rm -rf singbox_tmp "$TAR_NAME"
echo "Done: ./sing-box"
