"""In-app GitHub Releases updater for armin-vpn (Windows)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Any, Callable

from config import APP_VERSION

GITHUB_LATEST_API = "https://api.github.com/repos/arminmoder1/armin-VPN/releases/latest"


def parse_version(ver: str) -> tuple[int, ...]:
    """Parse a semantic version string like 'v3.0.1' into a comparable tuple."""
    nums = [int(x) for x in re.findall(r"\d+", ver or "")]
    return tuple(nums) if nums else (0,)


def check_github_update(current_version: str = APP_VERSION, timeout: float = 10.0) -> dict[str, Any]:
    """Query GitHub Releases for a newer Windows release."""
    req = urllib.request.Request(
        GITHUB_LATEST_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"armin-vpn/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        return {
            "ok": False,
            "update_available": False,
            "latest_version": current_version,
            "current_version": current_version,
            "download_url": "",
            "asset_name": "",
            "message": f"Update check failed: {exc}",
        }

    tag = str(data.get("tag_name", "")).strip()
    latest_ver = tag.lstrip("vV") or current_version
    assets = data.get("assets") or []

    setup_url = ""
    setup_name = ""
    portable_url = ""
    portable_name = ""
    for asset in assets:
        name = str(asset.get("name", ""))
        url = str(asset.get("browser_download_url", ""))
        if name.endswith("-setup.exe"):
            setup_url, setup_name = url, name
        elif name.endswith(".exe"):
            portable_url, portable_name = url, name

    chosen_url = setup_url or portable_url
    chosen_name = setup_name or portable_name
    is_newer = parse_version(latest_ver) > parse_version(current_version)

    return {
        "ok": True,
        "update_available": bool(is_newer and chosen_url),
        "latest_version": latest_ver,
        "current_version": current_version,
        "download_url": chosen_url,
        "asset_name": chosen_name,
        "message": f"New version v{latest_ver} available!" if is_newer else f"Already up to date (v{current_version}).",
    }


def download_and_install_update(
    download_url: str,
    asset_name: str = "armin-vpn-windows-x64-setup.exe",
    on_progress: Callable[[int], None] | None = None,
    timeout: float = 60.0,
) -> tuple[bool, str]:
    """Download the Windows update from GitHub and launch the installer."""
    if sys.platform != "win32":
        return False, "In-app auto-installer is only supported on Windows."
    if not download_url:
        return False, "No download URL provided."

    upd_dir = Path(tempfile.gettempdir()) / "armin-vpn-update"
    upd_dir.mkdir(parents=True, exist_ok=True)
    safe_name = os.path.basename(asset_name) or "armin-vpn-windows-x64-setup.exe"
    dest = upd_dir / safe_name

    req = urllib.request.Request(download_url, headers={"User-Agent": f"armin-vpn/{APP_VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            with dest.open("wb") as fh:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    fh.write(chunk)
                    downloaded += len(chunk)
                    if on_progress and total > 0:
                        on_progress(min(100, int(downloaded * 100 / total)))
    except Exception as exc:
        return False, f"Download failed: {exc}"

    try:
        if safe_name.endswith("-setup.exe"):
            subprocess.Popen(
                [str(dest), "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"],
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
            )
            return True, f"Launching installer {safe_name}..."
        subprocess.Popen(
            [str(dest)],
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        return True, f"Launched {safe_name}."
    except Exception as exc:
        return False, f"Failed to launch installer: {exc}"
