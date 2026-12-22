"""Local unauthenticated HTTP proxy forwarding traffic over TLS (HTTPS proxy)."""

from __future__ import annotations

import base64
import json
import re
import select
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from config import API_URL, generate_random_account, parse_server_line


def make_basic_auth_header(email: str, password: str) -> str:
    """Build Proxy-Authorization Basic header value."""
    token = f"{email}:{password}".encode("utf-8")
    return "Basic " + base64.b64encode(token).decode("ascii")


def create_tls_context(verify: bool = True) -> ssl.SSLContext:
    """Create a standard TLS client context for connecting to HTTPS proxies."""
    if verify:
        ctx = ssl.create_default_context()
    else:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _create_api_ssl_context() -> ssl.SSLContext:
    """Create a TLS context compatible with legacy DH parameters on the API host."""
    ctx = ssl.create_default_context()
    try:
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
    except ssl.SSLError:
        pass
    return ctx


def probe_upstream_proxy(
    host: str,
    port: int = 3128,
    email: str = "",
    password: str = "",
    timeout: float = 8.0,
) -> tuple[bool, bool, str]:
    """Verify TCP, TLS (with insecure fallback on cert error), and Basic Auth CONNECT.

    Returns (ok, insecure_tls, message).
    """
    auth_header = make_basic_auth_header(email, password)
    for verify_tls in (True, False):
        raw_sock: socket.socket | None = None
        tls_sock: ssl.SSLSocket | None = None
        try:
            raw_sock = socket.create_connection((host, port), timeout=timeout)
            raw_sock.settimeout(timeout)
            ctx = create_tls_context(verify=verify_tls)
            tls_sock = ctx.wrap_socket(raw_sock, server_hostname=host)

            req = (
                f"CONNECT api.ipify.org:443 HTTP/1.1\r\n"
                f"Host: api.ipify.org:443\r\n"
                f"Proxy-Authorization: {auth_header}\r\n"
                f"Proxy-Connection: close\r\n"
                f"\r\n"
            ).encode("latin-1")
            tls_sock.sendall(req)
            resp_header, _ = read_http_header(tls_sock)
            if not resp_header:
                return False, not verify_tls, f"Empty response from {host}:{port}."

            first_line = resp_header.split(b"\r\n", 1)[0].split(b"\n", 1)[0].decode("latin-1", errors="replace")
            if " 200 " in first_line or first_line.endswith(" 200"):
                if not verify_tls:
                    return True, True, f"TLS certificate for {host} failed verification; using unverified TLS fallback."
                return True, False, "OK"
            if "407" in first_line:
                return False, not verify_tls, "Upstream returned 407 Proxy Authentication Required. Check email/password."
            return False, not verify_tls, f"Upstream proxy rejected CONNECT: {first_line}"
        except ssl.SSLCertVerificationError:
            if verify_tls:
                continue
            return False, True, f"TLS certificate verification failed for {host}:{port}."
        except Exception as exc:
            return False, not verify_tls, f"Cannot connect to {host}:{port}: {exc}"
        finally:
            for s in (tls_sock, raw_sock):
                if s is not None:
                    try:
                        s.close()
                    except Exception:
                        pass
    return False, True, f"Cannot connect to {host}:{port}."


def ping_server(host: str, port: int = 3128, timeout: float = 6.0, verify_tls: bool = True) -> float | None:
    """Measure TCP + TLS handshake latency (in milliseconds) to an HTTPS proxy server."""
    start = time.perf_counter()
    raw_sock: socket.socket | None = None
    tls_sock: ssl.SSLSocket | None = None
    try:
        raw_sock = socket.create_connection((host, port), timeout=timeout)
        ctx = create_tls_context(verify=verify_tls)
        tls_sock = ctx.wrap_socket(raw_sock, server_hostname=host)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return round(elapsed_ms, 1)
    except ssl.SSLCertVerificationError:
        # Retry without strict verification only to measure raw reachability if cert hostname differs
        if verify_tls:
            try:
                if raw_sock:
                    raw_sock.close()
            except Exception:
                pass
            return ping_server(host, port, timeout=timeout, verify_tls=False)
        return None
    except Exception:
        return None
    finally:
        for s in (tls_sock, raw_sock):
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass


def read_http_header(sock: socket.socket, max_bytes: int = 65536) -> tuple[bytes, bytes]:
    """Read until CRLFCRLF (or LFLF) and return (header_bytes, leftover_body_bytes)."""
    buf = bytearray()
    while len(buf) < max_bytes:
        chunk = sock.recv(4096)
        if not chunk:
            break
        buf.extend(chunk)
        idx = buf.find(b"\r\n\r\n")
        if idx != -1:
            end = idx + 4
            return bytes(buf[:end]), bytes(buf[end:])
        idx = buf.find(b"\n\n")
        if idx != -1:
            end = idx + 2
            return bytes(buf[:end]), bytes(buf[end:])
    return bytes(buf), b""


def relay_bidirectional(
    client: socket.socket,
    upstream: socket.socket,
    stop_event: threading.Event,
    idle_timeout: float = 120.0,
    on_bytes: Callable[[int, int], None] | None = None,
) -> None:
    """Relay data in both directions until either side closes or stop_event is set."""
    sockets = [client, upstream]
    last_active = time.monotonic()
    try:
        while not stop_event.is_set():
            if time.monotonic() - last_active > idle_timeout:
                break
            try:
                readable, _, exceptional = select.select(sockets, [], sockets, 1.0)
            except (OSError, ValueError):
                break
            if exceptional:
                break
            if not readable:
                continue
            for src in readable:
                dst = upstream if src is client else client
                try:
                    data = src.recv(16384)
                except (OSError, ssl.SSLWantReadError, ssl.SSLWantWriteError):
                    return
                if not data:
                    return
                try:
                    dst.sendall(data)
                except OSError:
                    return
                if on_bytes:
                    try:
                        if src is client:
                            on_bytes(len(data), 0)
                        else:
                            on_bytes(0, len(data))
                    except Exception:
                        pass
                last_active = time.monotonic()
    finally:
        for s in sockets:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                s.close()
            except OSError:
                pass


class LocalHTTPSProxyServer:
    """Local unauthenticated HTTP proxy server tunneling through an upstream HTTPS proxy."""

    def __init__(
        self,
        listen_host: str = "127.0.0.1",
        listen_port: int = 8080,
        upstream_host: str = "",
        upstream_port: int = 3128,
        email: str = "",
        password: str = "",
        verify_tls: bool = True,
        split_tunnel: bool = True,
        on_log: Callable[[str], None] | None = None,
    ) -> None:
        self.listen_host = listen_host
        self.listen_port = listen_port
        self.upstream_host = upstream_host
        self.upstream_port = upstream_port
        self.email = email
        self.password = password
        self.verify_tls = verify_tls
        self.split_tunnel = split_tunnel
        self._on_log = on_log

        self._server_sock: socket.socket | None = None
        self._accept_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._running = False
        self._auth_header = make_basic_auth_header(email, password)
        self._tls_ctx = create_tls_context(verify=verify_tls)
        self.active_connections = 0
        self.bytes_tx = 0
        self.bytes_rx = 0
        self._conn_lock = threading.Lock()

    def _record_bytes(self, tx: int, rx: int) -> None:
        with self._conn_lock:
            self.bytes_tx += tx
            self.bytes_rx += rx

    def _log(self, msg: str) -> None:
        if self._on_log:
            try:
                self._on_log(msg)
            except Exception:
                pass

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self) -> int:
        """Start listening on the local port. Returns the actual bound port."""
        if self._running:
            return self.listen_port

        self._stop_event.clear()
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.listen_host, self.listen_port))
        srv.listen(128)
        srv.settimeout(0.5)

        self.listen_port = srv.getsockname()[1]
        self._server_sock = srv
        self._running = True

        self._accept_thread = threading.Thread(
            target=self._accept_loop,
            name="LocalProxyAccept",
            daemon=True,
        )
        self._accept_thread.start()
        self._log(
            f"Local proxy listening on {self.listen_host}:{self.listen_port} "
            f"-> TLS {self.upstream_host}:{self.upstream_port}"
        )
        return self.listen_port

    def stop(self) -> None:
        """Stop the local proxy server and close the listening socket."""
        if not self._running:
            return
        self._stop_event.set()
        self._running = False
        srv = self._server_sock
        self._server_sock = None
        if srv is not None:
            try:
                srv.close()
            except OSError:
                pass
        if self._accept_thread is not None and self._accept_thread.is_alive():
            self._accept_thread.join(timeout=2.0)
        self._log("Local proxy stopped.")

    def _accept_loop(self) -> None:
        while not self._stop_event.is_set() and self._server_sock is not None:
            try:
                client_sock, _ = self._server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            t = threading.Thread(
                target=self._handle_client,
                args=(client_sock,),
                daemon=True,
            )
            t.start()

    def _connect_upstream(self, timeout: float = 15.0) -> ssl.SSLSocket:
        raw_sock = socket.create_connection(
            (self.upstream_host, self.upstream_port),
            timeout=timeout,
        )
        raw_sock.settimeout(timeout)
        try:
            tls_sock = self._tls_ctx.wrap_socket(
                raw_sock,
                server_hostname=self.upstream_host,
            )
            return tls_sock
        except Exception:
            try:
                raw_sock.close()
            except OSError:
                pass
            raise

    def _handle_client(self, client_sock: socket.socket) -> None:
        with self._conn_lock:
            self.active_connections += 1
        upstream_sock: ssl.SSLSocket | None = None
        try:
            client_sock.settimeout(15.0)
            header_bytes, leftover = read_http_header(client_sock)
            if not header_bytes:
                client_sock.close()
                return

            header_text = header_bytes.decode("latin-1", errors="replace")
            lines = header_text.splitlines()
            if not lines:
                client_sock.close()
                return

            request_line = lines[0].strip()
            parts = request_line.split()
            if len(parts) < 2:
                client_sock.sendall(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n")
                client_sock.close()
                return

            method = parts[0].upper()
            target = parts[1]

            if self.split_tunnel and method == "CONNECT":
                host_only = target.rsplit(":", 1)[0].strip().lower()
                if host_only.endswith(".ir"):
                    port_num = int(target.rsplit(":", 1)[1]) if ":" in target else 443
                    direct_sock = socket.create_connection((host_only, port_num), timeout=15.0)
                    client_sock.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    if leftover:
                        direct_sock.sendall(leftover)
                    client_sock.settimeout(None)
                    direct_sock.settimeout(None)
                    relay_bidirectional(client_sock, direct_sock, self._stop_event, on_bytes=self._record_bytes)
                    return

            upstream_sock = self._connect_upstream(timeout=15.0)

            if method == "CONNECT":
                # Ensure host:port format
                if ":" not in target:
                    target = f"{target}:443"
                connect_req = (
                    f"CONNECT {target} HTTP/1.1\r\n"
                    f"Host: {target}\r\n"
                    f"Proxy-Authorization: {self._auth_header}\r\n"
                    f"Proxy-Connection: keep-alive\r\n"
                    f"User-Agent: Mozilla/5.0\r\n"
                    f"\r\n"
                ).encode("latin-1")
                upstream_sock.sendall(connect_req)

                resp_header, resp_leftover = read_http_header(upstream_sock)
                if not resp_header:
                    client_sock.sendall(b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n")
                    client_sock.close()
                    upstream_sock.close()
                    return

                first_line = resp_header.split(b"\r\n", 1)[0].split(b"\n", 1)[0]
                if b" 200 " in first_line or first_line.endswith(b" 200"):
                    client_sock.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    if resp_leftover:
                        client_sock.sendall(resp_leftover)
                    if leftover:
                        upstream_sock.sendall(leftover)
                    client_sock.settimeout(None)
                    upstream_sock.settimeout(None)
                    relay_bidirectional(client_sock, upstream_sock, self._stop_event, on_bytes=self._record_bytes)
                    return
                else:
                    # Forward upstream error status (e.g., 407 Proxy Authentication Required)
                    client_sock.sendall(resp_header)
                    if resp_leftover:
                        client_sock.sendall(resp_leftover)
                    client_sock.close()
                    upstream_sock.close()
                    if b"407" in first_line:
                        self._log("Upstream returned 407 Proxy Authentication Required. Check email/password.")
                    return

            # Plain HTTP request forwarding over TLS to HTTPS proxy
            filtered_headers: list[str] = []
            for raw_line in lines[1:]:
                if not raw_line:
                    continue
                lower = raw_line.lower()
                if lower.startswith("proxy-authorization:") or lower.startswith("proxy-connection:"):
                    continue
                if lower.startswith("connection:"):
                    continue
                filtered_headers.append(raw_line)

            filtered_headers.append(f"Proxy-Authorization: {self._auth_header}")
            filtered_headers.append("Connection: close")

            rebuilt = f"{request_line}\r\n" + "\r\n".join(filtered_headers) + "\r\n\r\n"
            upstream_sock.sendall(rebuilt.encode("latin-1"))
            if leftover:
                upstream_sock.sendall(leftover)

            client_sock.settimeout(None)
            upstream_sock.settimeout(None)
            relay_bidirectional(client_sock, upstream_sock, self._stop_event, on_bytes=self._record_bytes)
        except ssl.SSLError as exc:
            self._log(f"TLS error to {self.upstream_host}:{self.upstream_port}: {exc}")
            try:
                client_sock.sendall(b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n")
            except OSError:
                pass
            try:
                client_sock.close()
            except OSError:
                pass
            if upstream_sock:
                try:
                    upstream_sock.close()
                except OSError:
                    pass
        except Exception as exc:
            self._log(f"Proxy request error: {exc}")
            try:
                client_sock.sendall(b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n")
            except OSError:
                pass
            try:
                client_sock.close()
            except OSError:
                pass
            if upstream_sock:
                try:
                    upstream_sock.close()
                except OSError:
                    pass
        finally:
            with self._conn_lock:
                self.active_connections = max(0, self.active_connections - 1)


CHECK_ERROR_MESSAGES = {
    "-1": "Wrong password.",
    "-2": "Account is not approved.",
    "-3": "Account is disabled.",
    "-4": "Please wait 90 seconds before next login attempt.",
    "-5": "Internal server error.",
    "-6": "User does not exist.",
}

def find_next_active_sequential_account(
    prefix: str = "arminmod",
    domain: str = "gmail.com",
    start_index: int = 101,
    max_attempts: int = 25,
    timeout: float = 12.0,
) -> tuple[bool, str, str, int, dict[str, Any]]:
    """Log in to sequential accounts (e.g. arminmod101@gmail.com / arminmod101) until an active one is found.

    Uses op=check (login only, no signup).
    Returns (ok, email, password, next_index, last_sub_result).
    """
    idx = max(1, int(start_index))
    last_sub: dict[str, Any] = {"ok": False, "message": "No accounts checked."}
    for _ in range(max_attempts):
        email = f"{prefix}{idx}@{domain}"
        password = f"{prefix}{idx}"
        sub = check_subscription(email, password, timeout=timeout)
        last_sub = sub
        if sub.get("ok") and not sub.get("expired"):
            return True, email, password, idx + 1, sub
        if (sub.get("ok") and sub.get("expired")) or sub.get("error_code") in ("-1", "-2", "-3", "-6"):
            idx += 1
            continue
        return False, "", "", idx, sub
    return False, "", "", idx, {"ok": False, "message": f"No active sequential account found after {max_attempts} attempts. Last: {last_sub.get('message', '')}"}


def parse_check_response(body: str) -> dict[str, Any]:
    """Parse op=check response ('OK:<valid>:<total>:<invoice>' or 'ERR:<code>')."""
    text = (body or "").strip()
    if not text:
        return {"ok": False, "expired": False, "valid_days": None, "total_days": None, "error_code": "", "message": "Empty response from server."}

    if text.startswith("OK"):
        parts = text.split(":")
        valid_days: int | None = None
        total_days: int | None = None
        if len(parts) >= 2:
            try:
                valid_days = int(parts[1])
            except ValueError:
                pass
        if len(parts) >= 3:
            try:
                total_days = int(parts[2])
            except ValueError:
                pass
        expired = valid_days is not None and valid_days < 0
        if valid_days is not None and total_days is not None:
            msg = f"Expired ({valid_days}/{total_days} days)" if expired else f"Active: {valid_days} / {total_days} days remaining"
        elif valid_days is not None:
            msg = f"Expired ({valid_days} days)" if expired else f"Active: {valid_days} days remaining"
        else:
            msg = text[:240]
        return {
            "ok": True,
            "expired": expired,
            "valid_days": valid_days,
            "total_days": total_days,
            "error_code": "",
            "message": msg,
        }

    if text.startswith("ERR"):
        parts = text.split(":")
        code = parts[1].strip() if len(parts) >= 2 else ""
        msg = CHECK_ERROR_MESSAGES.get(code, text[:240])
        return {
            "ok": False,
            "expired": False,
            "valid_days": None,
            "total_days": None,
            "error_code": code,
            "message": msg,
        }

    lower = text.lower()
    ok = ("ok" in lower or "valid" in lower or "active" in lower) and "error" not in lower and "invalid" not in lower
    return {
        "ok": ok,
        "expired": False,
        "valid_days": None,
        "total_days": None,
        "error_code": "",
        "message": text[:240],
    }


def check_subscription(email: str, password: str, timeout: float = 12.0) -> dict[str, Any]:
    """Check ProxyListPro account and remaining subscription days via POST op=check."""
    data = urllib.parse.urlencode(
        {
            "op": "check",
            "source": "CHV",
            "email": email.strip(),
            "password": password,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        API_URL,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_create_api_ssl_context()) as resp:
            body = resp.read().decode("utf-8", errors="replace").strip()
            return parse_check_response(body)
    except Exception as exc:
        return {
            "ok": False,
            "expired": False,
            "valid_days": None,
            "total_days": None,
            "error_code": "",
            "message": f"Account check failed: {exc}",
        }


def test_account(email: str, password: str, timeout: float = 12.0) -> tuple[bool, str]:
    """Check ProxyListPro account via POST op=check."""
    res = check_subscription(email, password, timeout=timeout)
    return bool(res["ok"]), str(res["message"])


REGISTER_ERROR_MESSAGES = {
    "-1": "Invalid email address.",
    "-2": "Registration is currently unavailable.",
    "-3": "Account already exists.",
}


def register_account(email: str, password: str, timeout: float = 12.0) -> tuple[bool, str, str]:
    """Register an account via POST op=add. Returns (ok, error_code, message)."""
    data = urllib.parse.urlencode(
        {
            "op": "add",
            "source": "CHV",
            "email": email.strip(),
            "password": password,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        API_URL,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_create_api_ssl_context()) as resp:
            body = resp.read().decode("utf-8", errors="replace").strip()
            if body.startswith("OK"):
                return True, "", f"Account created: {email.strip()}"
            if body.startswith("ERR"):
                parts = body.split(":")
                code = parts[1].strip() if len(parts) >= 2 else ""
                return False, code, REGISTER_ERROR_MESSAGES.get(code, body[:240])
            return False, "", body[:240] or "Empty response from server."
    except Exception as exc:
        return False, "", f"Account creation failed: {exc}"


def provision_random_account(max_attempts: int = 8, timeout: float = 12.0) -> tuple[bool, str, str, str]:
    """Generate and register a random (<token>@gmail.com, <token>) account."""
    for _ in range(max_attempts):
        email, password = generate_random_account()
        ok, err_code, msg = register_account(email, password, timeout=timeout)
        if ok:
            return True, email, password, msg
        if err_code == "-3":
            continue
        return False, "", "", msg
    return False, "", "", "Could not provision a unique random account."


def ensure_active_account(
    email: str,
    password: str,
    auto_provision: bool = True,
    timeout: float = 12.0,
) -> tuple[bool, str, str, dict[str, Any], str]:
    """Ensure the current account is active, provisioning a random account if missing or expired."""
    clean_email = (email or "").strip()
    if not clean_email or not password:
        if not auto_provision:
            sub = {"ok": False, "expired": False, "valid_days": None, "total_days": None, "error_code": "", "message": "No account configured."}
            return False, clean_email, password, sub, "No account configured."
        ok, new_email, new_pw, msg = provision_random_account(timeout=timeout)
        if not ok:
            sub = {"ok": False, "expired": False, "valid_days": None, "total_days": None, "error_code": "", "message": msg}
            return False, clean_email, password, sub, msg
        sub = check_subscription(new_email, new_pw, timeout=timeout)
        return True, new_email, new_pw, sub, f"Auto-provisioned account: {new_email}"

    sub = check_subscription(clean_email, password, timeout=timeout)
    should_renew = auto_provision and ((sub.get("ok") and sub.get("expired")) or sub.get("error_code") == "-6")
    if not should_renew:
        return bool(sub.get("ok")), clean_email, password, sub, str(sub.get("message", ""))

    ok, new_email, new_pw, msg = provision_random_account(timeout=timeout)
    if not ok:
        return False, clean_email, password, sub, f"Subscription expired; auto-renew failed: {msg}"
    new_sub = check_subscription(new_email, new_pw, timeout=timeout)
    return True, new_email, new_pw, new_sub, f"Subscription expired -> switched to {new_email}"


def parse_server_list_response(raw_text: str) -> list[dict[str, Any]]:
    """Parse op=listvpn response text into normalized server dicts."""
    servers: list[dict[str, Any]] = []
    # Check JSON first
    try:
        parsed = json.loads(raw_text)
        if isinstance(parsed, dict):
            candidates = parsed.get("servers") or parsed.get("data") or parsed.get("list") or []
            if isinstance(candidates, str):
                raw_text = candidates
            elif isinstance(candidates, list):
                for item in candidates:
                    if isinstance(item, str):
                        s = parse_server_line(item)
                        if s:
                            servers.append(s)
                    elif isinstance(item, dict):
                        code = str(item.get("code") or item.get("country_code") or "un")
                        country = str(item.get("country") or item.get("name") or "")
                        city = str(item.get("city") or "")
                        host = str(item.get("host") or item.get("hostname") or item.get("ip") or "")
                        port = int(item.get("port") or 3128)
                        if host:
                            label = f"{country}, {city}" if city else country or host
                            s = parse_server_line(f"{code}|{label}|{host}:{port}")
                            if s:
                                servers.append(s)
                if servers:
                    return servers
    except Exception:
        pass

    for line in raw_text.replace("\r\n", "\n").split("\n"):
        s = parse_server_line(line)
        if s:
            servers.append(s)
    return servers


def refresh_server_list(email: str, timeout: float = 12.0) -> tuple[bool, list[dict[str, Any]], str]:
    """Fetch updated server list via POST op=listvpn."""
    data = urllib.parse.urlencode(
        {
            "op": "listvpn",
            "source": "CHV",
            "email": email.strip(),
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        API_URL,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_create_api_ssl_context()) as resp:
            body = resp.read().decode("utf-8", errors="replace").strip()
            servers = parse_server_list_response(body)
            if servers:
                return True, servers, f"Loaded {len(servers)} servers."
            return False, [], f"No servers parsed from response: {body[:160]}"
    except Exception as exc:
        return False, [], f"Refresh failed: {exc}"


def fetch_public_ip(local_port: int | None = None, listen_host: str = "127.0.0.1", timeout: float = 10.0) -> tuple[bool, str]:
    """Fetch current public IP via api.ipify.org (optionally routed through local proxy)."""
    url = "https://api.ipify.org?format=json"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        if local_port:
            proxy_url = f"http://{listen_host}:{local_port}"
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url})
            )
            with opener.open(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                return True, str(data.get("ip", "Unknown"))
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return True, str(data.get("ip", "Unknown"))
    except Exception as exc:
        return False, str(exc)
