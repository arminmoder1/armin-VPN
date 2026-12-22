"""Unit tests validating sing-box TUN JSON config schema and manager helpers."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from singbox_manager import generate_singbox_config, is_admin


class TestSingBoxConfig(unittest.TestCase):
    def test_generated_config_schema(self) -> None:
        cfg = generate_singbox_config(
            upstream_host="frankfurt.protect-my-ip.com",
            upstream_port=3128,
            email="nggfg4546@gmail.com",
            password="nggfg4546",
            resolved_ips=["198.51.100.10", "203.0.113.20"],
        )

        # Ensure JSON serializable
        raw = json.dumps(cfg)
        self.assertTrue(raw)

        # Inbounds: TUN interface matching required parameters
        self.assertIn("inbounds", cfg)
        self.assertEqual(len(cfg["inbounds"]), 1)
        tun = cfg["inbounds"][0]
        self.assertEqual(tun["type"], "tun")
        self.assertEqual(tun["address"], ["172.19.0.1/30"])
        self.assertEqual(tun["route_exclude_address"], ["198.51.100.10/32", "203.0.113.20/32"])
        self.assertTrue(tun["auto_route"])
        self.assertTrue(tun["strict_route"])
        self.assertEqual(tun["stack"], "mixed")
        self.assertTrue(tun["sniff"])

        # Outbounds: HTTP proxy with TLS + credentials, direct, block, dns
        outbounds = {o["tag"]: o for o in cfg["outbounds"]}
        self.assertIn("proxy", outbounds)
        self.assertIn("direct", outbounds)
        self.assertIn("block", outbounds)
        self.assertIn("dns-out", outbounds)

        proxy = outbounds["proxy"]
        self.assertEqual(proxy["type"], "http")
        self.assertEqual(proxy["server"], "198.51.100.10")
        self.assertEqual(proxy["server_port"], 3128)
        self.assertEqual(proxy["username"], "nggfg4546@gmail.com")
        self.assertEqual(proxy["password"], "nggfg4546")
        self.assertTrue(proxy["tls"]["enabled"])
        self.assertEqual(proxy["tls"]["server_name"], "frankfurt.protect-my-ip.com")

        # DNS: DoH 1.1.1.1 routed through proxy outbound, local direct-dns
        dns = cfg["dns"]
        dns_servers = {s["tag"]: s for s in dns["servers"]}
        self.assertEqual(dns_servers["remote-dns"]["address"], "https://1.1.1.1/dns-query")
        self.assertEqual(dns_servers["remote-dns"]["detour"], "proxy")
        self.assertEqual(dns["final"], "remote-dns")
        self.assertEqual(dns_servers["direct-dns"]["address"], "local")
        self.assertEqual(dns_servers["direct-dns"]["detour"], "direct")
        self.assertTrue(
            any(
                r.get("domain") == ["frankfurt.protect-my-ip.com"] and r.get("server") == "direct-dns"
                for r in dns["rules"]
            )
        )

        # Route: anti-loop bypass for proxy host + resolved IPs + private + dns + udp block
        route = cfg["route"]
        self.assertFalse(route["auto_detect_interface"])
        self.assertEqual(route["final"], "proxy")
        rules = route["rules"]
        self.assertTrue(any(r.get("protocol") == "dns" and r.get("outbound") == "dns-out" for r in rules))
        self.assertTrue(
            any(r.get("domain") == ["frankfurt.protect-my-ip.com"] and r.get("outbound") == "direct" for r in rules)
        )
        self.assertTrue(
            any(
                r.get("ip_cidr") == ["198.51.100.10/32", "203.0.113.20/32"] and r.get("outbound") == "direct"
                for r in rules
            )
        )
        self.assertTrue(any(r.get("ip_is_private") is True and r.get("outbound") == "direct" for r in rules))
        self.assertTrue(any(r.get("network") == "udp" and r.get("outbound") == "block" for r in rules))

    def test_generated_config_without_resolved_ips(self) -> None:
        cfg = generate_singbox_config(
            upstream_host="tokyo.protect-my-ip.com",
            upstream_port=3128,
            email="u@example.com",
            password="pw",
            resolved_ips=[],
        )
        self.assertFalse(any("ip_cidr" in r for r in cfg["route"]["rules"]))
        self.assertTrue(cfg["route"]["auto_detect_interface"])
        self.assertNotIn("route_exclude_address", cfg["inbounds"][0])
        self.assertEqual(cfg["outbounds"][0]["server"], "tokyo.protect-my-ip.com")

    def test_generated_config_insecure_tls(self) -> None:
        cfg = generate_singbox_config(
            upstream_host="lenoir.protect-my-ip.com",
            upstream_port=3128,
            email="u@example.com",
            password="pw",
            resolved_ips=["104.244.158.103"],
            insecure_tls=True,
        )
        proxy = {o["tag"]: o for o in cfg["outbounds"]}["proxy"]
        self.assertTrue(proxy["tls"]["insecure"])

    def test_generated_config_split_tunnel_ir(self) -> None:
        cfg_split = generate_singbox_config(
            upstream_host="frankfurt.protect-my-ip.com",
            upstream_port=3128,
            email="u@example.com",
            password="pw",
            resolved_ips=["108.61.210.36"],
            split_tunnel=True,
        )
        self.assertTrue(
            any(r.get("domain_suffix") == [".ir"] and r.get("outbound") == "direct" for r in cfg_split["route"]["rules"])
        )
        self.assertTrue(
            any(r.get("domain_suffix") == [".ir"] and r.get("server") == "direct-dns" for r in cfg_split["dns"]["rules"])
        )

        cfg_no_split = generate_singbox_config(
            upstream_host="frankfurt.protect-my-ip.com",
            upstream_port=3128,
            email="u@example.com",
            password="pw",
            resolved_ips=["108.61.210.36"],
            split_tunnel=False,
        )
        self.assertFalse(any(r.get("domain_suffix") == [".ir"] for r in cfg_no_split["route"]["rules"]))

    def test_is_admin_returns_bool(self) -> None:
        self.assertIsInstance(is_admin(), bool)


if __name__ == "__main__":
    unittest.main()
