"""Modern pywebview desktop controller for armin-vpn (with Tkinter fallback)."""

from __future__ import annotations

import concurrent.futures
import sys
import threading
import time
from pathlib import Path
from typing import Any

from config import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_LOCAL_HOST,
    DEFAULT_LOCAL_PORT,
    load_config,
    save_config,
)
from proxy_core import (
    LocalHTTPSProxyServer,
    check_subscription,
    ensure_active_account,
    fetch_public_ip,
    ping_server,
    probe_upstream_proxy,
    provision_random_account,
    refresh_server_list,
)
from singbox_manager import SingBoxTUNManager, find_singbox_binary, is_admin
from sys_proxy import SystemProxyManager
from updater import check_github_update, download_and_install_update

try:
    import webview  # type: ignore

    HAS_WEBVIEW = True
except Exception:
    webview = None
    HAS_WEBVIEW = False

try:
    import pystray
    from PIL import Image

    HAS_TRAY = True
except Exception:
    pystray = None  # type: ignore[assignment]
    Image = None  # type: ignore[assignment]
    HAS_TRAY = False


def _find_ui_index() -> Path:
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            p = Path(meipass) / "ui" / "index.html"
            if p.is_file():
                return p
    return Path(__file__).resolve().parent / "ui" / "index.html"


def _find_asset(filename: str) -> Path | None:
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            p = Path(meipass) / "assets" / filename
            if p.is_file():
                return p
    p = Path(__file__).resolve().parent / "assets" / filename
    return p if p.is_file() else None


class DesktopBridge:
    """Thread-safe API exposed to the Stitch HTML/JS frontend via pywebview."""

    def __init__(self, start_background: bool = True) -> None:
        self._lock = threading.RLock()
        self.cfg = load_config()
        self.lang = str(self.cfg.get("language", "fa"))
        self.servers: list[dict[str, Any]] = list(self.cfg.get("servers", []))
        self.selected_endpoint = str(self.cfg.get("last_server", "")) or (self.servers[0]["endpoint"] if self.servers else "")
        self.mode = str(self.cfg.get("tunnel_mode", "proxy"))
        self.kill_switch = bool(self.cfg.get("kill_switch", False))
        self.split_tunnel = bool(self.cfg.get("split_tunnel", True))
        self.system_proxy = bool(self.cfg.get("system_proxy", True))
        self.auto_renew = bool(self.cfg.get("auto_renew", True))
        self.local_port = int(self.cfg.get("local_port", DEFAULT_LOCAL_PORT))
        self.email = str(self.cfg.get("email", ""))
        self.password = str(self.cfg.get("password", ""))

        self.connected = False
        self.connecting = False
        self.pinging = False
        self.checking_account = False
        self.creating_account = False
        self.refreshing_servers = False
        self.connect_started_at: float | None = None
        self.ip_text = "IP: ..."
        self.sub_text = "..."
        self.sub_ok = False
        self.sub_expired = False
        self._last_sub: dict[str, Any] = {}
        self._toast_seq = 0
        self.toast: dict[str, Any] | None = None
        self.logs: list[str] = []

        self.proxy_server: LocalHTTPSProxyServer | None = None
        self.sys_proxy = SystemProxyManager()
        self.tun_manager = SingBoxTUNManager(on_log=self._add_log, on_exit=self._on_tun_exit)

        self._last_rx = 0
        self._last_tx = 0
        self._last_speed_ts = time.monotonic()
        self.down_bps = 0.0
        self.up_bps = 0.0
        self.update_available = False
        self.latest_version = APP_VERSION
        self.update_url = ""
        self.update_asset = ""
        self.updating = False
        self._window: Any = None
        self._tray_icon: Any = None
        self._quitting = False

        self._add_log(f"INFO {APP_NAME} v{APP_VERSION} initialized")
        if start_background:
            threading.Thread(target=self._startup_checks, daemon=True).start()

    def _notify(self, text: str, kind: str = "info") -> None:
        with self._lock:
            self._toast_seq += 1
            self.toast = {"id": self._toast_seq, "text": text, "kind": kind}

    def _add_log(self, msg: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        with self._lock:
            self.logs.append(f"[{stamp}] {msg}")
            if len(self.logs) > 250:
                self.logs = self.logs[-250:]

    def _singbox_hint(self) -> str:
        if find_singbox_binary() is None:
            return "sing-box missing"
        if not is_admin():
            return "Needs Admin/root"
        return "sing-box آماده است" if self.lang == "fa" else "sing-box ready"

    def _update_speeds(self) -> None:
        now = time.monotonic()
        dt = max(0.2, now - self._last_speed_ts)
        if self.connected and self.proxy_server is not None:
            rx = self.proxy_server.bytes_rx
            tx = self.proxy_server.bytes_tx
            self.down_bps = max(0.0, (rx - self._last_rx) / dt)
            self.up_bps = max(0.0, (tx - self._last_tx) / dt)
            self._last_rx = rx
            self._last_tx = tx
        else:
            self.down_bps = 0.0
            self.up_bps = 0.0
            self._last_rx = 0
            self._last_tx = 0
        self._last_speed_ts = now

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            self._update_speeds()
            uptime = int(time.monotonic() - self.connect_started_at) if (self.connected and self.connect_started_at) else 0
            return {
                "lang": self.lang,
                "connected": self.connected,
                "connecting": self.connecting,
                "pinging": self.pinging,
                "checking_account": self.checking_account,
                "creating_account": self.creating_account,
                "refreshing_servers": self.refreshing_servers,
                "mode": self.mode,
                "kill_switch": self.kill_switch,
                "split_tunnel": self.split_tunnel,
                "system_proxy": self.system_proxy,
                "auto_renew": self.auto_renew,
                "local_port": self.local_port,
                "email": self.email,
                "password": self.password,
                "selected_endpoint": self.selected_endpoint,
                "servers": list(self.servers),
                "ip": self.ip_text,
                "sub_text": self.sub_text,
                "sub_ok": self.sub_ok,
                "sub_expired": self.sub_expired,
                "singbox_hint": self._singbox_hint(),
                "down_bps": self.down_bps,
                "up_bps": self.up_bps,
                "uptime_sec": uptime,
                "update_available": self.update_available,
                "latest_version": self.latest_version,
                "updating": self.updating,
                "toast": self.toast,
                "logs": list(self.logs),
            }

    def _persist(self) -> None:
        self.cfg.update(
            {
                "email": self.email,
                "password": self.password,
                "local_port": self.local_port,
                "system_proxy": self.system_proxy,
                "auto_renew": self.auto_renew,
                "split_tunnel": self.split_tunnel,
                "kill_switch": self.kill_switch,
                "tunnel_mode": self.mode,
                "language": self.lang,
                "last_server": self.selected_endpoint,
                "servers": self.servers,
            }
        )
        try:
            save_config(self.cfg)
        except Exception:
            pass

    def _startup_checks(self) -> None:
        self.refresh_ip()
        ok, new_email, new_pw, sub, note = ensure_active_account(self.email, self.password, auto_provision=self.auto_renew)
        with self._lock:
            if new_email:
                self.email = new_email
                self.password = new_pw
            self._apply_sub(sub)
            self._persist()
        if note:
            self._add_log(f"OK {note}" if ok else f"WARN {note}")
        if ok and new_email and not sub.get("expired"):
            ok_srv, new_servers, srv_msg = refresh_server_list(new_email)
            if ok_srv and new_servers:
                with self._lock:
                    self.servers = new_servers
                    if not any(s.get("endpoint") == self.selected_endpoint for s in self.servers):
                        self.selected_endpoint = self.servers[0]["endpoint"]
                    self._persist()
                self._add_log(f"OK {srv_msg}")
        self.check_update()

    def _apply_sub(self, sub: dict[str, Any]) -> None:
        self._last_sub = dict(sub)
        self.sub_ok = bool(sub.get("ok"))
        self.sub_expired = bool(sub.get("expired"))
        v, tot = sub.get("valid_days"), sub.get("total_days")
        if self.sub_ok and not self.sub_expired and v is not None and tot is not None:
            self.sub_text = f"اشتراک: {v}/{tot} روز" if self.lang == "fa" else f"Sub: {v}/{tot}d"
        elif self.sub_expired:
            self.sub_text = "اشتراک: منقضی" if self.lang == "fa" else "Sub: Expired"
        elif self.sub_ok:
            self.sub_text = "فعال" if self.lang == "fa" else "Active"
        else:
            self.sub_text = "اشتراک: خطا" if self.lang == "fa" else "Sub: Error"

    def toggle_language(self) -> dict[str, Any]:
        with self._lock:
            self.lang = "en" if self.lang == "fa" else "fa"
            if self._last_sub:
                self._apply_sub(self._last_sub)
            self._persist()
        return self.get_state()

    def set_mode(self, mode: str) -> dict[str, Any]:
        if mode in ("proxy", "tun"):
            with self._lock:
                self.mode = mode
                self._persist()
        return self.get_state()

    def toggle_setting(self, key: str) -> dict[str, Any]:
        with self._lock:
            if hasattr(self, key) and isinstance(getattr(self, key), bool):
                setattr(self, key, not getattr(self, key))
                self._persist()
                self._add_log(f"ROUTE {key} -> {getattr(self, key)}")
        return self.get_state()

    def select_server(self, endpoint: str) -> dict[str, Any]:
        with self._lock:
            self.selected_endpoint = endpoint
            self._persist()
        return self.get_state()

    def connect_server(self, endpoint: str) -> dict[str, Any]:
        with self._lock:
            self.selected_endpoint = endpoint
            self._persist()
        if self.connected:
            self.disconnect()
        return self.connect()

    def toggle_connect(self) -> dict[str, Any]:
        if self.connected:
            return self.disconnect()
        return self.connect()

    def connect(self) -> dict[str, Any]:
        with self._lock:
            if self.connecting or self.connected:
                return self.get_state()
            srv = next((s for s in self.servers if s.get("endpoint") == self.selected_endpoint), None)
            if not srv:
                self._add_log("ERROR No server selected.")
                self._notify("Select a server first" if self.lang == "en" else "ابتدا یک سرور انتخاب کنید", "err")
                return self.get_state()
            if self.mode == "tun" and not is_admin():
                msg = "Full TUN requires Administrator / root." if self.lang == "en" else "حالت Full TUN نیاز به دسترسی Administrator دارد"
                self._add_log(f"ERROR {msg}")
                self._notify(msg, "err")
                return self.get_state()
            self.connecting = True

        threading.Thread(target=self._connect_worker, args=(srv,), daemon=True).start()
        return self.get_state()

    def _connect_worker(self, srv: dict[str, Any]) -> None:
        ok, active_email, active_pw, sub, note = ensure_active_account(self.email, self.password, auto_provision=self.auto_renew)
        with self._lock:
            if active_email:
                self.email = active_email
                self.password = active_pw
            self._apply_sub(sub)
            self._persist()
        if not ok:
            self._add_log(f"ERROR {note}")
            self._notify(note, "err")
            with self._lock:
                self.connecting = False
            return

        probe_ok, insecure_tls, probe_msg = probe_upstream_proxy(srv["host"], int(srv["port"]), active_email, active_pw, timeout=8.0)
        if not probe_ok:
            self._add_log(f"ERROR {probe_msg}")
            self._notify(probe_msg, "err")
            with self._lock:
                self.connecting = False
            return
        if insecure_tls:
            self._add_log(f"WARN {probe_msg}")

        if self.mode == "tun":
            tun_ok, tun_msg = self.tun_manager.start(
                upstream_host=srv["host"],
                upstream_port=int(srv["port"]),
                email=active_email,
                password=active_pw,
                insecure_tls=insecure_tls,
                split_tunnel=self.split_tunnel,
                kill_switch=self.kill_switch,
            )
            with self._lock:
                self.connecting = False
                self.connected = tun_ok
                if tun_ok:
                    self.connect_started_at = time.monotonic()
            self._add_log(f"{'OK' if tun_ok else 'ERROR'} {tun_msg}")
            if tun_ok:
                time.sleep(1.5)
                self.refresh_ip()
            return

        try:
            self.proxy_server = LocalHTTPSProxyServer(
                listen_host=DEFAULT_LOCAL_HOST,
                listen_port=self.local_port,
                upstream_host=srv["host"],
                upstream_port=int(srv["port"]),
                email=active_email,
                password=active_pw,
                verify_tls=not insecure_tls,
                split_tunnel=self.split_tunnel,
                on_log=self._add_log,
            )
            bound_port = self.proxy_server.start()
            if self.system_proxy:
                ok_sp, sp_msg = self.sys_proxy.enable(DEFAULT_LOCAL_HOST, bound_port, split_tunnel=self.split_tunnel)
                self._add_log(f"{'OK' if ok_sp else 'WARN'} {sp_msg}")
            with self._lock:
                self.connecting = False
                self.connected = True
                self.connect_started_at = time.monotonic()
            self._add_log(f"OK Connected via TLS {srv['endpoint']}")
            self.refresh_ip()
        except Exception as exc:
            self._add_log(f"ERROR Proxy start failed: {exc}")
            with self._lock:
                self.connecting = False
                self.connected = False

    def _on_tun_exit(self, code: int | None, detail: str) -> None:
        with self._lock:
            was_connected = self.connected
            self.connected = False
            self.connect_started_at = None
        if was_connected:
            self._add_log(f"ERROR sing-box TUN exited (code {code}): {detail}")

    def disconnect(self) -> dict[str, Any]:
        if self.tun_manager.is_running:
            self.tun_manager.stop()
        if self.proxy_server is not None:
            try:
                self.proxy_server.stop()
            except Exception:
                pass
            self.proxy_server = None
        self.sys_proxy.restore()
        with self._lock:
            self.connected = False
            self.connecting = False
            self.connect_started_at = None
        self._add_log("INFO Disconnected")
        threading.Thread(target=self.refresh_ip, daemon=True).start()
        return self.get_state()

    def refresh_ip(self) -> dict[str, Any]:
        def worker() -> None:
            use_proxy = self.connected and self.mode == "proxy"
            ok, res = fetch_public_ip(local_port=self.local_port if use_proxy else None, timeout=10.0)
            with self._lock:
                self.ip_text = f"IP: {res}" if ok else "IP: error"

        threading.Thread(target=worker, daemon=True).start()
        return self.get_state()

    def ping_all(self) -> dict[str, Any]:
        with self._lock:
            if self.pinging:
                return self.get_state()
            self.pinging = True
            snap = list(self.servers)

        def worker() -> None:
            with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
                fmap = {pool.submit(ping_server, s["host"], int(s["port"]), 6.0): s for s in snap}
                for fut in concurrent.futures.as_completed(fmap):
                    srv = fmap[fut]
                    try:
                        ms = fut.result()
                    except Exception:
                        ms = None
                    srv["latency_ms"] = ms if ms is not None else -1
            with self._lock:
                self.pinging = False
            self._add_log("OK Ping scan finished.")

        threading.Thread(target=worker, daemon=True).start()
        return self.get_state()

    def select_fastest(self) -> dict[str, Any]:
        with self._lock:
            reachable = [s for s in self.servers if isinstance(s.get("latency_ms"), (int, float)) and s["latency_ms"] >= 0]
            if reachable:
                best = min(reachable, key=lambda s: float(s["latency_ms"]))
                self.selected_endpoint = best["endpoint"]
                self._persist()
                self._add_log(f"OK Selected fastest: {best['label']} ({best['latency_ms']:.0f} ms)")
            else:
                self._add_log("WARN Run Ping All first.")
        return self.get_state()

    def copy_proxy(self) -> dict[str, Any]:
        txt = f"{DEFAULT_LOCAL_HOST}:{self.local_port}"
        self._copy_to_clipboard(txt)
        self._add_log(f"INFO Copied {txt}")
        return self.get_state()

    def copy_logs(self) -> dict[str, Any]:
        self._copy_to_clipboard("\n".join(self.logs))
        self._add_log("INFO Logs copied to clipboard")
        return self.get_state()

    def clear_logs(self) -> dict[str, Any]:
        with self._lock:
            self.logs.clear()
        return self.get_state()

    def _copy_to_clipboard(self, text: str) -> None:
        try:
            import tkinter as tk
            r = tk.Tk()
            r.withdraw()
            r.clipboard_clear()
            r.clipboard_append(text)
            r.update()
            r.destroy()
        except Exception:
            pass

    def save_user_settings(self, email: str, password: str, port_str: str) -> dict[str, Any]:
        with self._lock:
            self.email = email.strip()
            self.password = password
            try:
                p = int(str(port_str).strip())
                if 1 <= p <= 65535:
                    self.local_port = p
            except ValueError:
                pass
            self._persist()
        self._add_log("OK Settings saved")
        return self.get_state()

    def check_account(self, email: str, password: str) -> dict[str, Any]:
        with self._lock:
            if self.checking_account:
                return self.get_state()
            self.checking_account = True
            self.email = email.strip()
            self.password = password

        def worker() -> None:
            try:
                ok, new_email, new_pw, sub, note = ensure_active_account(self.email, self.password, auto_provision=self.auto_renew)
                with self._lock:
                    if new_email:
                        self.email = new_email
                        self.password = new_pw
                    self._apply_sub(sub)
                    self._persist()
                self._add_log(f"{'OK' if ok else 'WARN'} {note}")
                self._notify(note, "ok" if ok else "err")
            finally:
                with self._lock:
                    self.checking_account = False

        threading.Thread(target=worker, daemon=True).start()
        return self.get_state()

    def new_random_account(self) -> dict[str, Any]:
        with self._lock:
            if self.creating_account:
                return self.get_state()
            self.creating_account = True

        def worker() -> None:
            try:
                ok, new_email, new_pw, msg = provision_random_account()
                if ok:
                    sub = check_subscription(new_email, new_pw)
                    with self._lock:
                        self.email = new_email
                        self.password = new_pw
                        self._apply_sub(sub)
                        self._persist()
                    self._add_log(f"OK {msg}")
                    self._notify(msg, "ok")
                    if sub.get("ok") and not sub.get("expired"):
                        ok_srv, new_servers, srv_msg = refresh_server_list(new_email)
                        if ok_srv and new_servers:
                            with self._lock:
                                self.servers = new_servers
                                self._persist()
                            self._add_log(f"OK {srv_msg}")
                else:
                    self._add_log(f"ERROR {msg}")
                    self._notify(msg, "err")
            finally:
                with self._lock:
                    self.creating_account = False

        threading.Thread(target=worker, daemon=True).start()
        return self.get_state()

    def refresh_servers(self, email: str) -> dict[str, Any]:
        with self._lock:
            if self.refreshing_servers:
                return self.get_state()
            self.refreshing_servers = True

        def worker() -> None:
            try:
                ok, new_servers, msg = refresh_server_list(email or self.email)
                if ok and new_servers:
                    with self._lock:
                        self.servers = new_servers
                        self._persist()
                    self._add_log(f"OK {msg}")
                    self._notify(msg, "ok")
                else:
                    self._add_log(f"WARN {msg}")
                    self._notify(msg, "err")
            finally:
                with self._lock:
                    self.refreshing_servers = False

        threading.Thread(target=worker, daemon=True).start()
        return self.get_state()

    def check_update(self) -> dict[str, Any]:
        def worker() -> None:
            res = check_github_update(APP_VERSION)
            with self._lock:
                self.update_available = bool(res.get("update_available"))
                self.latest_version = str(res.get("latest_version", APP_VERSION))
                self.update_url = str(res.get("download_url", ""))
                self.update_asset = str(res.get("asset_name", ""))
            if res.get("ok"):
                self._add_log(f"{'WARN' if self.update_available else 'INFO'} {res.get('message')}")

        threading.Thread(target=worker, daemon=True).start()
        return self.get_state()

    def install_update(self) -> dict[str, Any]:
        with self._lock:
            if self.updating:
                return self.get_state()
            url = self.update_url
            asset = self.update_asset
            if not url:
                self._add_log("INFO Checking GitHub for latest release...")
                self.updating = True
            else:
                self.updating = True

        def worker() -> None:
            nonlocal url, asset
            if not url:
                res = check_github_update(APP_VERSION)
                if not res.get("update_available"):
                    self._add_log(f"INFO {res.get('message')}")
                    with self._lock:
                        self.updating = False
                    return
                url = str(res.get("download_url", ""))
                asset = str(res.get("asset_name", ""))

            self._add_log(f"INFO Downloading {asset}...")
            ok, msg = download_and_install_update(url, asset)
            self._add_log(f"{'OK' if ok else 'ERROR'} {msg}")
            with self._lock:
                self.updating = False
            if ok and self._window is not None:
                self.disconnect()
                try:
                    self._window.destroy()
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()
        return self.get_state()

    def shutdown(self) -> None:
        self._quitting = True
        self.disconnect()
        if self._tray_icon is not None:
            try:
                self._tray_icon.stop()
            except Exception:
                pass


def launch_app() -> None:
    if not HAS_WEBVIEW or webview is None:
        from gui import launch_app as launch_tk_app
        launch_tk_app()
        return

    bridge = DesktopBridge()
    index_path = _find_ui_index()
    window = webview.create_window(
        title=f"{APP_NAME} v{APP_VERSION}",
        url=index_path.as_uri(),
        js_api=bridge,
        width=1080,
        height=720,
        min_size=(900, 620),
        background_color="#090F0E",
    )
    bridge._window = window

    if HAS_TRAY and pystray is not None and Image is not None:
        png = _find_asset("armin_vpn.png")
        if png:
            try:
                img = Image.open(png)
                menu = pystray.Menu(
                    pystray.MenuItem(APP_NAME, lambda: window.show(), default=True),
                    pystray.MenuItem("Connect / Disconnect", lambda: bridge.toggle_connect()),
                    pystray.MenuItem("Quit", lambda: (bridge.shutdown(), window.destroy())),
                )
                tray = pystray.Icon(APP_NAME, img, APP_NAME, menu)
                bridge._tray_icon = tray
                threading.Thread(target=tray.run, daemon=True).start()
            except Exception:
                pass

    try:
        webview.start()
    except Exception:
        bridge.shutdown()
        from gui import launch_app as launch_tk_app
        launch_tk_app()
        return
    finally:
        bridge.shutdown()
