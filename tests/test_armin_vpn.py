"""Unit tests for armin-vpn branding, random accounts, i18n, system proxy, and assets."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import APP_NAME, APP_VERSION, DEFAULT_EMAIL, DEFAULT_PASSWORD, generate_random_account
from desktop_ui import DesktopBridge, _find_ui_index
from gui import find_asset
from i18n import TRANSLATIONS, tr
from sys_proxy import SystemProxyManager
from updater import parse_version


class TestArminVPN(unittest.TestCase):
    def test_no_hardcoded_personal_credentials(self) -> None:
        self.assertEqual(APP_NAME, "armin-vpn")
        self.assertEqual(DEFAULT_EMAIL, "")
        self.assertEqual(DEFAULT_PASSWORD, "")

    def test_generate_random_account_format(self) -> None:
        email1, pw1 = generate_random_account()
        email2, pw2 = generate_random_account()
        self.assertTrue(email1.endswith("@gmail.com"))
        self.assertEqual(pw1, email1.removesuffix("@gmail.com"))
        self.assertTrue(pw1[0].isalpha())
        self.assertNotEqual(email1, email2)
        self.assertNotEqual(pw1, pw2)

    def test_i18n_parity_and_formatting(self) -> None:
        en_keys = set(TRANSLATIONS["en"].keys())
        fa_keys = set(TRANSLATIONS["fa"].keys())
        self.assertEqual(en_keys, fa_keys)
        self.assertIn("5", tr("fa", "servers_count", count=5))
        self.assertIn("5", tr("en", "servers_count", count=5))

    def test_system_proxy_manager_safe_restore(self) -> None:
        mgr = SystemProxyManager()
        self.assertIsInstance(mgr.is_supported, bool)
        ok, _msg = mgr.restore()
        self.assertTrue(ok)

    def test_icons_present(self) -> None:
        self.assertIsNotNone(find_asset("armin_vpn.png"))
        self.assertIsNotNone(find_asset("armin_vpn.ico"))

    def test_version_and_stitch_ui_assets(self) -> None:
        self.assertEqual(APP_VERSION, "3.0.2")
        self.assertGreater(parse_version("v3.0.2"), parse_version("3.0.1"))
        self.assertEqual(parse_version("v3.0.1"), (3, 0, 1))
        ui_index = _find_ui_index()
        self.assertTrue(ui_index.is_file())
        self.assertTrue((ui_index.parent / "styles.css").is_file())
        self.assertTrue((ui_index.parent / "app.js").is_file())

    def test_desktop_bridge_state_and_toggles(self) -> None:
        bridge = DesktopBridge(start_background=False)
        st = bridge.get_state()
        self.assertIn("split_tunnel", st)
        self.assertIn("kill_switch", st)
        self.assertEqual(len(st["servers"]), 40)
        prev_ks = st["kill_switch"]
        st2 = bridge.toggle_setting("kill_switch")
        self.assertEqual(st2["kill_switch"], not prev_ks)
        bridge.toggle_setting("kill_switch")


if __name__ == "__main__":
    unittest.main()
