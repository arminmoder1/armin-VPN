"""Unit tests for config parsing, TLS handshake ping, and local HTTPS proxy forwarding."""

from __future__ import annotations

import base64
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from unittest.mock import patch

from config import DEFAULT_EMAIL, DEFAULT_PASSWORD, get_embedded_servers, parse_server_line
from proxy_core import (
    LocalHTTPSProxyServer,
    ensure_active_account,
    make_basic_auth_header,
    parse_check_response,
    parse_server_list_response,
    ping_server,
    provision_random_account,
    read_http_header,
)


def _generate_self_signed_cert(cert_dir: Path) -> tuple[Path, Path]:
    cert_path = cert_dir / "cert.pem"
    key_path = cert_dir / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(key_path),
            "-out",
            str(cert_path),
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return cert_path, key_path


class MockTLSUpstreamProxy:
    """Minimal mock HTTPS proxy speaking TLS and verifying Basic Auth."""

    def __init__(self, cert_path: Path, key_path: Path, expected_auth: str) -> None:
        self.expected_auth = expected_auth
        self.seen_requests: list[str] = []
        self.seen_auth_headers: list[str] = []
        self._stop = threading.Event()

        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.sock.settimeout(0.5)
        self.port = self.sock.getsockname()[1]

        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                raw_conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(raw_conn,), daemon=True).start()

    def _handle(self, raw_conn: socket.socket) -> None:
        try:
            with self.ctx.wrap_socket(raw_conn, server_side=True) as tls_conn:
                header_bytes, leftover = read_http_header(tls_conn)
                if not header_bytes:
                    return
                text = header_bytes.decode("latin-1", errors="replace")
                lines = text.splitlines()
                req_line = lines[0]
                self.seen_requests.append(req_line)

                auth = ""
                for line in lines[1:]:
                    if line.lower().startswith("proxy-authorization:"):
                        auth = line.split(":", 1)[1].strip()
                        break
                self.seen_auth_headers.append(auth)

                if auth != self.expected_auth:
                    tls_conn.sendall(b"HTTP/1.1 407 Proxy Authentication Required\r\nConnection: close\r\n\r\n")
                    return

                if req_line.upper().startswith("CONNECT "):
                    tls_conn.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    # Echo back whatever the client sends inside the tunnel
                    data = leftover or tls_conn.recv(4096)
                    if data:
                        tls_conn.sendall(b"ECHO:" + data)
                else:
                    body = b"MOCK_HTTP_OK"
                    resp = (
                        b"HTTP/1.1 200 OK\r\n"
                        b"Content-Type: text/plain\r\n"
                        + f"Content-Length: {len(body)}\r\n".encode("ascii")
                        + b"Connection: close\r\n\r\n"
                        + body
                    )
                    tls_conn.sendall(resp)
        except Exception:
            pass

    def close(self) -> None:
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
        self._thread.join(timeout=2.0)


class TestHTTPSProxyVPN(unittest.TestCase):
    def test_embedded_servers_count_and_format(self) -> None:
        servers = get_embedded_servers()
        self.assertEqual(len(servers), 40)
        for s in servers:
            self.assertEqual(s["port"], 3128)
            self.assertTrue(s["host"].endswith(("my-safe-net.com", "protect-my-ip.com")))
            self.assertTrue(s["code"])
            self.assertTrue(s["country"])

        endpoints = {s["endpoint"] for s in servers}
        self.assertIn("newjersey.my-safe-net.com:3128", endpoints)
        self.assertIn("losangeles.protect-my-ip.com:3128", endpoints)
        self.assertIn("tokyo.protect-my-ip.com:3128", endpoints)

    def test_basic_auth_header(self) -> None:
        header = make_basic_auth_header(DEFAULT_EMAIL, DEFAULT_PASSWORD)
        self.assertTrue(header.startswith("Basic "))
        decoded = base64.b64decode(header.split(" ", 1)[1]).decode("utf-8")
        self.assertEqual(decoded, f"{DEFAULT_EMAIL}:{DEFAULT_PASSWORD}")

    def test_parse_server_list_response(self) -> None:
        sample = "de|Germany, Berlin|berlin.my-safe-net.com:3128\njp|Japan, Tokyo|tokyo.protect-my-ip.com:3128\n"
        parsed = parse_server_list_response(sample)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["code"], "de")
        self.assertEqual(parsed[1]["city"], "Tokyo")

    def test_parse_server_line_invalid(self) -> None:
        self.assertIsNone(parse_server_line(""))
        self.assertIsNone(parse_server_line("# comment"))
        self.assertIsNone(parse_server_line("badline"))

    @unittest.skipUnless(shutil.which("openssl"), "openssl not available")
    def test_local_proxy_tls_connect_and_http_forwarding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cert_path, key_path = _generate_self_signed_cert(Path(tmp))
            expected_auth = make_basic_auth_header(DEFAULT_EMAIL, DEFAULT_PASSWORD)
            upstream = MockTLSUpstreamProxy(cert_path, key_path, expected_auth)
            local = LocalHTTPSProxyServer(
                listen_host="127.0.0.1",
                listen_port=0,
                upstream_host="127.0.0.1",
                upstream_port=upstream.port,
                email=DEFAULT_EMAIL,
                password=DEFAULT_PASSWORD,
                verify_tls=False,
            )
            try:
                local_port = local.start()

                # 1. Verify TLS handshake ping
                ms = ping_server("127.0.0.1", upstream.port, timeout=3.0, verify_tls=False)
                self.assertIsNotNone(ms)
                assert ms is not None
                self.assertGreaterEqual(ms, 0.0)

                # 2. Verify CONNECT tunnel over TLS with Proxy-Authorization: Basic
                with socket.create_connection(("127.0.0.1", local_port), timeout=5.0) as client:
                    client.sendall(b"CONNECT example.com:443 HTTP/1.1\r\nHost: example.com:443\r\n\r\n")
                    resp_hdr, _ = read_http_header(client)
                    self.assertIn(b"200 Connection Established", resp_hdr)
                    client.sendall(b"HELLO_TLS_TUNNEL")
                    echoed = client.recv(4096)
                    self.assertEqual(echoed, b"ECHO:HELLO_TLS_TUNNEL")

                # 3. Verify plain HTTP request forwarding over TLS with Proxy-Authorization: Basic
                with socket.create_connection(("127.0.0.1", local_port), timeout=5.0) as client:
                    client.sendall(
                        b"GET http://example.com/test HTTP/1.1\r\n"
                        b"Host: example.com\r\n"
                        b"Connection: keep-alive\r\n\r\n"
                    )
                    chunks = []
                    while True:
                        data = client.recv(4096)
                        if not data:
                            break
                        chunks.append(data)
                    full = b"".join(chunks)
                    self.assertIn(b"200 OK", full)
                    self.assertIn(b"MOCK_HTTP_OK", full)

                # Verify upstream saw Basic auth on both requests
                self.assertEqual(len(upstream.seen_auth_headers), 2)
                self.assertTrue(all(h == expected_auth for h in upstream.seen_auth_headers))
                self.assertTrue(any(r.startswith("CONNECT example.com:443") for r in upstream.seen_requests))
                self.assertTrue(any(r.startswith("GET http://example.com/test") for r in upstream.seen_requests))
            finally:
                local.stop()
                upstream.close()

    def test_parse_check_response_active_expired_and_error(self) -> None:
        active = parse_check_response("OK:2:3:")
        self.assertTrue(active["ok"])
        self.assertFalse(active["expired"])
        self.assertEqual(active["valid_days"], 2)
        self.assertEqual(active["total_days"], 3)

        expired = parse_check_response("OK:-1:3:")
        self.assertTrue(expired["ok"])
        self.assertTrue(expired["expired"])
        self.assertEqual(expired["valid_days"], -1)

        err = parse_check_response("ERR:-6")
        self.assertFalse(err["ok"])
        self.assertEqual(err["error_code"], "-6")

    def test_provision_random_account_and_ensure_active(self) -> None:
        with patch("proxy_core.register_account", return_value=(True, "", "Account created")) as reg_mock:
            ok, email, pw, _msg = provision_random_account()
        self.assertTrue(ok)
        self.assertTrue(email.endswith("@gmail.com"))
        self.assertEqual(pw, email.removesuffix("@gmail.com"))
        self.assertEqual(reg_mock.call_count, 1)

        with (
            patch("proxy_core.check_subscription", side_effect=[
                {"ok": True, "expired": True, "valid_days": -1, "total_days": 3, "error_code": "", "message": "Expired"},
                {"ok": True, "expired": False, "valid_days": 3, "total_days": 3, "error_code": "", "message": "Active: 3 / 3 days remaining"},
            ]),
            patch("proxy_core.register_account", return_value=(True, "", "Account created")),
        ):
            ok2, new_email, new_pw, sub, _note = ensure_active_account("old@gmail.com", "old", auto_provision=True)
        self.assertTrue(ok2)
        self.assertNotEqual(new_email, "old@gmail.com")
        self.assertEqual(new_pw, new_email.removesuffix("@gmail.com"))
        self.assertEqual(sub["valid_days"], 3)


if __name__ == "__main__":
    unittest.main()
