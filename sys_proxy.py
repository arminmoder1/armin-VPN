"""Cross-platform System Proxy manager (Windows Registry + Linux GNOME/KDE) with safe restore."""

from __future__ import annotations

import atexit
import shutil
import subprocess
import sys
import threading
from typing import Any

INTERNET_SETTINGS_KEY = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
INTERNET_OPTION_SETTINGS_CHANGED = 39
INTERNET_OPTION_REFRESH = 37


class SystemProxyManager:
    """Enables/disables OS system proxy on Windows and Linux, restoring prior state on exit."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = False
        self._backend: str | None = None
        self._backup: dict[str, Any] | None = None
        atexit.register(self.restore)

    @property
    def is_supported(self) -> bool:
        if sys.platform == "win32":
            return True
        if sys.platform.startswith("linux"):
            return bool(shutil.which("gsettings") or shutil.which("kwriteconfig5"))
        return False

    @property
    def is_active(self) -> bool:
        return self._active

    # ---- Windows helpers ----
    def _notify_windows(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import ctypes

            internet_set_option = ctypes.windll.wininet.InternetSetOptionW
            internet_set_option(0, INTERNET_OPTION_SETTINGS_CHANGED, 0, 0)
            internet_set_option(0, INTERNET_OPTION_REFRESH, 0, 0)
        except Exception:
            pass

    def _read_winreg_value(self, key: Any, name: str) -> tuple[bool, Any, int | None]:
        import winreg

        try:
            value, reg_type = winreg.QueryValueEx(key, name)
            return True, value, reg_type
        except FileNotFoundError:
            return False, None, None

    def _enable_windows(self, host: str, port: int, split_tunnel: bool = True) -> tuple[bool, str]:
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                INTERNET_SETTINGS_KEY,
                0,
                winreg.KEY_READ | winreg.KEY_WRITE,
            ) as key:
                if not self._active:
                    self._backup = {
                        "ProxyEnable": self._read_winreg_value(key, "ProxyEnable"),
                        "ProxyServer": self._read_winreg_value(key, "ProxyServer"),
                        "ProxyOverride": self._read_winreg_value(key, "ProxyOverride"),
                    }

                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, f"{host}:{port}")
                override = "localhost;127.*;10.*;172.16.*;192.168.*;<local>"
                if split_tunnel:
                    override = f"*.ir;{override}"
                winreg.SetValueEx(
                    key,
                    "ProxyOverride",
                    0,
                    winreg.REG_SZ,
                    override,
                )

            self._active = True
            self._backend = "windows"
            self._notify_windows()
            return True, f"Windows system proxy set to {host}:{port}"
        except Exception as exc:
            return False, f"Failed to set Windows system proxy: {exc}"

    def _restore_windows(self) -> tuple[bool, str]:
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                INTERNET_SETTINGS_KEY,
                0,
                winreg.KEY_READ | winreg.KEY_WRITE,
            ) as key:
                backup = self._backup or {}
                for name, (existed, value, reg_type) in backup.items():
                    if existed and reg_type is not None:
                        winreg.SetValueEx(key, name, 0, reg_type, value)
                    else:
                        try:
                            winreg.DeleteValue(key, name)
                        except FileNotFoundError:
                            pass

                if "ProxyEnable" not in backup:
                    winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)

            self._active = False
            self._backup = None
            self._backend = None
            self._notify_windows()
            return True, "Windows system proxy restored."
        except Exception as exc:
            self._active = False
            return False, f"Failed to restore Windows system proxy: {exc}"

    # ---- Linux helpers (GNOME gsettings / KDE kwriteconfig5) ----
    def _run_cmd(self, cmd: list[str]) -> str:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=3.0)
        return res.stdout.strip()

    def _enable_linux(self, host: str, port: int) -> tuple[bool, str]:
        if shutil.which("gsettings"):
            try:
                if not self._active:
                    self._backup = {
                        "mode": self._run_cmd(["gsettings", "get", "org.gnome.system.proxy", "mode"]),
                        "http_host": self._run_cmd(["gsettings", "get", "org.gnome.system.proxy.http", "host"]),
                        "http_port": self._run_cmd(["gsettings", "get", "org.gnome.system.proxy.http", "port"]),
                        "https_host": self._run_cmd(["gsettings", "get", "org.gnome.system.proxy.https", "host"]),
                        "https_port": self._run_cmd(["gsettings", "get", "org.gnome.system.proxy.https", "port"]),
                    }
                subprocess.run(["gsettings", "set", "org.gnome.system.proxy", "mode", "manual"], check=True, timeout=3.0)
                subprocess.run(["gsettings", "set", "org.gnome.system.proxy.http", "host", host], check=True, timeout=3.0)
                subprocess.run(["gsettings", "set", "org.gnome.system.proxy.http", "port", str(port)], check=True, timeout=3.0)
                subprocess.run(["gsettings", "set", "org.gnome.system.proxy.https", "host", host], check=True, timeout=3.0)
                subprocess.run(["gsettings", "set", "org.gnome.system.proxy.https", "port", str(port)], check=True, timeout=3.0)
                self._active = True
                self._backend = "gnome"
                return True, f"GNOME system proxy set to {host}:{port}"
            except Exception as exc:
                return False, f"Failed to set GNOME system proxy: {exc}"

        if shutil.which("kwriteconfig5"):
            try:
                if not self._active:
                    prev_type = self._run_cmd(["kreadconfig5", "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "ProxyType"]) if shutil.which("kreadconfig5") else "0"
                    self._backup = {"ProxyType": prev_type or "0"}
                subprocess.run(["kwriteconfig5", "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "ProxyType", "1"], check=True, timeout=3.0)
                subprocess.run(["kwriteconfig5", "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "httpProxy", f"http://{host} {port}"], check=True, timeout=3.0)
                subprocess.run(["kwriteconfig5", "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "httpsProxy", f"http://{host} {port}"], check=True, timeout=3.0)
                self._active = True
                self._backend = "kde"
                return True, f"KDE system proxy set to {host}:{port}"
            except Exception as exc:
                return False, f"Failed to set KDE system proxy: {exc}"

        return False, "No supported Linux desktop proxy tool found (configure apps to use local proxy manually)."

    def _restore_linux(self) -> tuple[bool, str]:
        backend = self._backend
        backup = self._backup or {}
        self._active = False
        self._backup = None
        self._backend = None

        if backend == "gnome" and shutil.which("gsettings"):
            try:
                mode = backup.get("mode", "'none'").strip("'") or "none"
                subprocess.run(["gsettings", "set", "org.gnome.system.proxy", "mode", mode], timeout=3.0)
                if "http_host" in backup:
                    subprocess.run(["gsettings", "set", "org.gnome.system.proxy.http", "host", backup["http_host"].strip("'")], timeout=3.0)
                if "http_port" in backup and backup["http_port"].isdigit():
                    subprocess.run(["gsettings", "set", "org.gnome.system.proxy.http", "port", backup["http_port"]], timeout=3.0)
                if "https_host" in backup:
                    subprocess.run(["gsettings", "set", "org.gnome.system.proxy.https", "host", backup["https_host"].strip("'")], timeout=3.0)
                if "https_port" in backup and backup["https_port"].isdigit():
                    subprocess.run(["gsettings", "set", "org.gnome.system.proxy.https", "port", backup["https_port"]], timeout=3.0)
                return True, "GNOME system proxy restored."
            except Exception as exc:
                return False, f"Failed to restore GNOME system proxy: {exc}"

        if backend == "kde" and shutil.which("kwriteconfig5"):
            try:
                prev_type = backup.get("ProxyType", "0")
                subprocess.run(["kwriteconfig5", "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "ProxyType", prev_type], timeout=3.0)
                return True, "KDE system proxy restored."
            except Exception as exc:
                return False, f"Failed to restore KDE system proxy: {exc}"

        return True, "System proxy restored."

    # ---- Public API ----
    def enable(self, host: str = "127.0.0.1", port: int = 8080, split_tunnel: bool = True) -> tuple[bool, str]:
        """Backup current OS proxy settings and enable the local proxy."""
        with self._lock:
            if sys.platform == "win32":
                return self._enable_windows(host, port, split_tunnel=split_tunnel)
            if sys.platform.startswith("linux"):
                return self._enable_linux(host, port)
            self._active = False
            return False, "System proxy automation is only supported on Windows and Linux."

    def restore(self) -> tuple[bool, str]:
        """Restore previously backed-up OS proxy settings."""
        with self._lock:
            if not self._active:
                return True, "System proxy not active."
            if sys.platform == "win32":
                return self._restore_windows()
            if sys.platform.startswith("linux"):
                return self._restore_linux()
            self._active = False
            return True, "System proxy restored."


WindowsProxyManager = SystemProxyManager
