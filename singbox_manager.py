"""sing-box full system-wide TUN manager and JSON config generator."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

SINGBOX_VERSION = "1.10.7"
SINGBOX_BINARY_NAME = "sing-box.exe" if sys.platform == "win32" else "sing-box"


def is_admin() -> bool:
    """Return True if the current process has Administrator privileges."""
    if sys.platform == "win32":
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return os.geteuid() == 0 if hasattr(os, "geteuid") else False


def resolve_server_ipv4(host: str) -> list[str]:
    """Resolve IPv4 addresses for a hostname to prevent TUN routing loops."""
    ips: list[str] = []
    try:
        infos = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
        for info in infos:
            ip = info[4][0]
            if ip and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips


def find_singbox_binary() -> Path | None:
    """Locate sing-box.exe bundled with PyInstaller, beside app, or in PATH."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / SINGBOX_BINARY_NAME)
            candidates.append(Path(meipass) / "bin" / SINGBOX_BINARY_NAME)
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / SINGBOX_BINARY_NAME)
        candidates.append(exe_dir / "bin" / SINGBOX_BINARY_NAME)

    app_dir = Path(__file__).resolve().parent
    candidates.append(app_dir / SINGBOX_BINARY_NAME)
    candidates.append(app_dir / "bin" / SINGBOX_BINARY_NAME)

    for candidate in candidates:
        if candidate.is_file():
            return candidate

    which_path = shutil.which(SINGBOX_BINARY_NAME) or shutil.which("sing-box")
    if which_path:
        return Path(which_path)
    return None


def generate_singbox_config(
    upstream_host: str,
    upstream_port: int,
    email: str,
    password: str,
    resolved_ips: list[str] | None = None,
    log_level: str = "warn",
    tun_address: str = "172.19.0.1/30",
    insecure_tls: bool = False,
    split_tunnel: bool = True,
    kill_switch: bool = False,
) -> dict[str, Any]:
    """Generate a valid sing-box JSON configuration (1.10.x schema) for HTTPS proxy TUN."""
    host = upstream_host.strip()
    port = int(upstream_port)

    bypass_cidrs = [f"{ip}/32" for ip in (resolved_ips or []) if ip]

    route_rules: list[dict[str, Any]] = [
        {"protocol": "dns", "outbound": "dns-out"},
        {"domain": [host], "outbound": "direct"},
    ]
    if bypass_cidrs:
        route_rules.append({"ip_cidr": bypass_cidrs, "outbound": "direct"})
    if split_tunnel:
        route_rules.append({"domain_suffix": [".ir"], "outbound": "direct"})
    route_rules.extend(
        [
            {"ip_is_private": True, "outbound": "direct"},
            # Raw non-DNS UDP cannot traverse an upstream HTTP/HTTPS TCP proxy (port 3128)
            {"network": "udp", "outbound": "block"},
        ]
    )

    dns_rules: list[dict[str, Any]] = [{"domain": [host], "server": "direct-dns"}]
    if split_tunnel:
        dns_rules.append({"domain_suffix": [".ir"], "server": "direct-dns"})

    server_addr = resolved_ips[0] if resolved_ips else host

    tun_inbound: dict[str, Any] = {
        "type": "tun",
        "tag": "tun-in",
        "interface_name": "ArminVPNTUN",
        "address": [tun_address],
        "auto_route": True,
        "strict_route": True,
        "stack": "mixed",
        "sniff": True,
    }
    if bypass_cidrs:
        tun_inbound["route_exclude_address"] = bypass_cidrs

    config: dict[str, Any] = {
        "log": {
            "level": log_level,
            "timestamp": True,
        },
        "dns": {
            "servers": [
                {
                    "tag": "remote-dns",
                    "address": "https://1.1.1.1/dns-query",
                    "detour": "proxy",
                },
                {
                    "tag": "direct-dns",
                    "address": "local",
                    "detour": "direct",
                },
            ],
            "rules": dns_rules,
            "final": "remote-dns",
            "strategy": "ipv4_only",
        },
        "inbounds": [tun_inbound],
        "outbounds": [
            {
                "type": "http",
                "tag": "proxy",
                "server": server_addr,
                "server_port": port,
                "username": email,
                "password": password,
                "tls": {
                    "enabled": True,
                    "server_name": host,
                    **({"insecure": True} if insecure_tls else {}),
                },
            },
            {
                "type": "direct",
                "tag": "direct",
            },
            {
                "type": "block",
                "tag": "block",
            },
            {
                "type": "dns",
                "tag": "dns-out",
            },
        ],
        "route": {
            "auto_detect_interface": not bool(bypass_cidrs),
            "rules": route_rules,
            "final": "proxy",
        },
    }
    return config


class SingBoxTUNManager:
    """Manages lifecycle of the sing-box TUN subprocess."""

    def __init__(
        self,
        on_log: Callable[[str], None] | None = None,
        on_exit: Callable[[int | None, str], None] | None = None,
    ) -> None:
        self._on_log = on_log
        self._on_exit = on_exit
        self._proc: subprocess.Popen[str] | None = None
        self._config_path: Path | None = None
        self._lock = threading.Lock()
        self._recent_logs: list[str] = []
        self._stopping = False

    def _log(self, msg: str) -> None:
        if self._on_log:
            try:
                self._on_log(msg)
            except Exception:
                pass

    @property
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(
        self,
        upstream_host: str,
        upstream_port: int,
        email: str,
        password: str,
        insecure_tls: bool = False,
        split_tunnel: bool = True,
        kill_switch: bool = False,
    ) -> tuple[bool, str]:
        """Write temporary config and start sing-box TUN process."""
        with self._lock:
            if self.is_running:
                return True, "sing-box TUN is already running."

            if not is_admin():
                if sys.platform == "win32":
                    return (
                        False,
                        "برای فعال‌سازی حالت Full TUN باید برنامه را با Run as Administrator اجرا کنید.",
                    )
                return (
                    False,
                    "Full TUN on Linux requires root privileges (run with sudo or pkexec).",
                )

            binary = find_singbox_binary()
            if binary is None:
                return (
                    False,
                    f"فایل {SINGBOX_BINARY_NAME} پیدا نشد. برای دانلود، اسکریپت download_singbox را اجرا کنید.",
                )

            resolved_ips = resolve_server_ipv4(upstream_host)
            self._recent_logs = []
            cfg = generate_singbox_config(
                upstream_host=upstream_host,
                upstream_port=upstream_port,
                email=email,
                password=password,
                resolved_ips=resolved_ips,
                insecure_tls=insecure_tls,
                split_tunnel=split_tunnel,
                kill_switch=kill_switch,
            )

            tmp_fd, tmp_name = tempfile.mkstemp(prefix="singbox_tun_", suffix=".json")
            os.close(tmp_fd)
            cfg_path = Path(tmp_name)
            cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
            self._config_path = cfg_path

            creationflags = 0
            if sys.platform == "win32":
                creationflags = subprocess.CREATE_NO_WINDOW

            try:
                proc = subprocess.Popen(
                    [str(binary), "run", "-c", str(cfg_path)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creationflags,
                )
            except Exception as exc:
                self._cleanup_config()
                return False, f"خطا در اجرای sing-box: {exc}"

            self._stopping = False
            self._proc = proc
            threading.Thread(target=self._read_output, args=(proc,), daemon=True).start()

            # Poll briefly to catch immediate config/driver startup errors
            for _ in range(10):
                time.sleep(0.15)
                if proc.poll() is not None:
                    code = proc.returncode
                    self._proc = None
                    self._cleanup_config()
                    detail = f"\n{chr(10).join(self._recent_logs[-5:])}" if self._recent_logs else ""
                    return False, f"sing-box بلافاصله متوقف شد (کد خروج: {code}).{detail}"

            bypass_note = f" (bypass IP: {', '.join(resolved_ips)})" if resolved_ips else ""
            return True, f"Full TUN active via sing-box -> TLS {upstream_host}:{upstream_port}{bypass_note}"

    def _read_output(self, proc: subprocess.Popen[str]) -> None:
        if proc.stdout is not None:
            try:
                for line in proc.stdout:
                    cleaned = line.strip()
                    if cleaned:
                        self._recent_logs.append(cleaned[:180])
                        if len(self._recent_logs) > 20:
                            self._recent_logs.pop(0)
                        self._log(f"[sing-box] {cleaned[:180]}")
            except Exception:
                pass
        code = proc.poll()
        if not self._stopping and self._proc is proc and code is not None:
            self._proc = None
            self._cleanup_config()
            if self._on_exit:
                try:
                    detail = "\n".join(self._recent_logs[-5:])
                    self._on_exit(code, detail)
                except Exception:
                    pass

    def stop(self) -> None:
        """Stop sing-box process cleanly and delete temporary config file."""
        with self._lock:
            self._stopping = True
            proc = self._proc
            self._proc = None
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=4.0)
                except subprocess.TimeoutExpired:
                    try:
                        proc.kill()
                        proc.wait(timeout=2.0)
                    except Exception:
                        pass
                except Exception:
                    pass
            self._cleanup_config()

    def _cleanup_config(self) -> None:
        path = self._config_path
        self._config_path = None
        if path is not None and path.exists():
            try:
                path.unlink()
            except OSError:
                pass
