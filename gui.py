"""Modern bilingual (FA/EN) dark-themed desktop GUI for armin-vpn (Windows & Linux)."""

from __future__ import annotations

import concurrent.futures
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

from config import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_LOCAL_HOST,
    DEFAULT_LOCAL_PORT,
    load_config,
    save_config,
)
from i18n import tr
from proxy_core import (
    LocalHTTPSProxyServer,
    ensure_active_account,
    fetch_public_ip,
    ping_server,
    probe_upstream_proxy,
    provision_random_account,
    refresh_server_list,
)
from singbox_manager import SingBoxTUNManager, find_singbox_binary, is_admin
from sys_proxy import SystemProxyManager

try:
    import pystray
    from PIL import Image

    HAS_TRAY = True
except Exception:
    pystray = None  # type: ignore[assignment]
    Image = None  # type: ignore[assignment]
    HAS_TRAY = False

# Dark minimal color palette
BG_ROOT = "#0f1117"
BG_CARD = "#171a23"
BG_INPUT = "#212636"
BG_ROW_ALT = "#141720"
BORDER = "#2a3042"
TEXT_PRIMARY = "#eef2f7"
TEXT_MUTED = "#8f9bb3"
ACCENT = "#3b82f6"
ACCENT_HOVER = "#2563eb"
GREEN = "#10b981"
RED = "#ef4444"
RED_HOVER = "#dc2626"
YELLOW = "#f59e0b"


def find_asset(filename: str) -> Path | None:
    """Locate an asset file in PyInstaller _MEIPASS or local assets/ directory."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "assets" / filename)
            candidates.append(Path(meipass) / filename)
    base = Path(__file__).resolve().parent
    candidates.append(base / "assets" / filename)
    candidates.append(base / filename)
    for c in candidates:
        if c.is_file():
            return c
    return None


class ArminVPNApp:
    """Main application window and controller for armin-vpn."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.cfg = load_config()
        self.lang: str = str(self.cfg.get("language", "fa"))
        if self.lang not in ("fa", "en"):
            self.lang = "fa"

        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        self.root.geometry("940x680")
        self.root.minsize(840, 600)
        self.root.configure(bg=BG_ROOT)
        self._apply_window_icon()

        self.servers: list[dict[str, Any]] = list(self.cfg.get("servers", []))
        self.filtered_servers: list[dict[str, Any]] = list(self.servers)
        self.selected_endpoint: str = str(self.cfg.get("last_server", ""))
        self.sort_mode: str = "default"
        self.sort_reverse: bool = False

        self.proxy_server: LocalHTTPSProxyServer | None = None
        self.sys_proxy = SystemProxyManager()
        self.tun_manager = SingBoxTUNManager(on_log=self._set_log, on_exit=self._on_tun_exit)
        self.tunnel_mode_var = tk.StringVar(value=str(self.cfg.get("tunnel_mode", "proxy")))
        self.active_mode: str = "proxy"
        self.is_connected = False
        self.is_pinging = False
        self._show_password = False
        self._tray_icon: Any = None
        self._quitting = False

        self._setup_styles()
        self._build_ui()
        self._apply_language()
        self._populate_countries()
        self._apply_filter_and_sort()
        self._select_initial_server()
        self._install_safety_hooks()
        self._init_tray()

        self._check_ip_async(use_proxy=False)
        self.root.after(350, self._check_subscription_startup_async)

    def _t(self, key: str, **kwargs: object) -> str:
        return tr(self.lang, key, **kwargs)

    def _apply_window_icon(self) -> None:
        if sys.platform == "win32":
            ico = find_asset("armin_vpn.ico")
            if ico:
                try:
                    self.root.iconbitmap(str(ico))
                    return
                except Exception:
                    pass
        png = find_asset("armin_vpn.png")
        if png:
            try:
                img = tk.PhotoImage(file=str(png))
                self.root.iconphoto(True, img)
                self._icon_ref = img
            except Exception:
                pass

    def _setup_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            "Dark.TNotebook",
            background=BG_ROOT,
            borderwidth=0,
            tabmargins=[0, 0, 0, 0],
        )
        style.configure(
            "Dark.TNotebook.Tab",
            background=BG_CARD,
            foreground=TEXT_MUTED,
            padding=[16, 8],
            font=("Segoe UI Semibold", 9),
            borderwidth=0,
        )
        style.map(
            "Dark.TNotebook.Tab",
            background=[("selected", BG_INPUT), ("active", BG_INPUT)],
            foreground=[("selected", TEXT_PRIMARY), ("active", TEXT_PRIMARY)],
        )

        style.configure(
            "Dark.Treeview",
            background=BG_CARD,
            fieldbackground=BG_CARD,
            foreground=TEXT_PRIMARY,
            borderwidth=0,
            rowheight=30,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Dark.Treeview.Heading",
            background=BG_INPUT,
            foreground=TEXT_MUTED,
            relief="flat",
            font=("Segoe UI Semibold", 9),
            padding=(8, 6),
        )
        style.map(
            "Dark.Treeview",
            background=[("selected", "#233554")],
            foreground=[("selected", "#ffffff")],
        )
        style.map("Dark.Treeview.Heading", background=[("active", BORDER)])
        style.configure(
            "Dark.TCombobox",
            fieldbackground=BG_INPUT,
            background=BG_INPUT,
            foreground=TEXT_PRIMARY,
            arrowcolor=TEXT_MUTED,
            borderwidth=0,
            padding=5,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", BG_INPUT)],
            foreground=[("readonly", TEXT_PRIMARY)],
        )

    def _make_btn(
        self,
        parent: tk.Widget,
        text: str,
        command: Any,
        bg: str = BG_INPUT,
        fg: str = TEXT_PRIMARY,
        hover_bg: str = BORDER,
        font: tuple[str, int, str] = ("Segoe UI", 9, "bold"),
        padx: int = 12,
        pady: int = 6,
    ) -> tk.Button:
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=hover_bg,
            activeforeground=fg,
            relief="flat",
            bd=0,
            cursor="hand2",
            font=font,
            padx=padx,
            pady=pady,
        )
        btn.bind("<Enter>", lambda _e: btn.configure(bg=hover_bg) if str(btn["state"]) != "disabled" else None)
        btn.bind("<Leave>", lambda _e: btn.configure(bg=bg) if str(btn["state"]) != "disabled" else None)
        return btn

    def _build_ui(self) -> None:
        container = tk.Frame(self.root, bg=BG_ROOT, padx=16, pady=14)
        container.pack(fill="both", expand=True)

        # ---- Top Header ----
        header = tk.Frame(container, bg=BG_ROOT)
        header.pack(fill="x", pady=(0, 12))

        title_wrap = tk.Frame(header, bg=BG_ROOT)
        title_wrap.pack(side="left")
        tk.Label(
            title_wrap,
            text=APP_NAME,
            bg=BG_ROOT,
            fg=TEXT_PRIMARY,
            font=("Segoe UI", 17, "bold"),
        ).pack(side="left")
        self.subtitle_lbl = tk.Label(
            title_wrap,
            text="",
            bg=BG_ROOT,
            fg=TEXT_MUTED,
            font=("Segoe UI", 9),
        )
        self.subtitle_lbl.pack(side="left", padx=(10, 0), pady=(4, 0))

        badges = tk.Frame(header, bg=BG_ROOT)
        badges.pack(side="right")

        self.lang_btn = self._make_btn(
            badges,
            "EN",
            self._toggle_language,
            bg=BG_CARD,
            hover_bg=BORDER,
            padx=9,
            pady=4,
        )
        self.lang_btn.pack(side="left", padx=(0, 8))

        self.sub_var = tk.StringVar(value="")
        self.sub_badge = tk.Label(
            badges,
            textvariable=self.sub_var,
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=("Consolas", 9),
            padx=10,
            pady=5,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.sub_badge.pack(side="left", padx=(0, 8))

        self.ip_var = tk.StringVar(value="IP: ...")
        self.ip_badge = tk.Label(
            badges,
            textvariable=self.ip_var,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Consolas", 9),
            padx=10,
            pady=5,
            highlightthickness=1,
            highlightbackground=BORDER,
            cursor="hand2",
        )
        self.ip_badge.pack(side="left", padx=(0, 8))
        self.ip_badge.bind("<Button-1>", lambda _e: self._check_ip_async(use_proxy=(self.is_connected and self.active_mode == "proxy")))

        self.status_var = tk.StringVar(value="")
        self.status_badge = tk.Label(
            badges,
            textvariable=self.status_var,
            bg="#2b1b1d",
            fg=RED,
            font=("Segoe UI Semibold", 9),
            padx=12,
            pady=5,
        )
        self.status_badge.pack(side="left")

        # ---- Hero Connection Card ----
        hero = tk.Frame(
            container,
            bg=BG_CARD,
            padx=16,
            pady=14,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        hero.pack(fill="x", pady=(0, 10))

        hero_left = tk.Frame(hero, bg=BG_CARD)
        hero_left.pack(side="left", fill="x", expand=True)

        self.selected_title_var = tk.StringVar(value="")
        tk.Label(
            hero_left,
            textvariable=self.selected_title_var,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Segoe UI", 12, "bold"),
            anchor="w",
        ).pack(fill="x")

        self.selected_sub_var = tk.StringVar(value="")
        tk.Label(
            hero_left,
            textvariable=self.selected_sub_var,
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=("Consolas", 9),
            anchor="w",
        ).pack(fill="x", pady=(3, 0))

        hero_right = tk.Frame(hero, bg=BG_CARD)
        hero_right.pack(side="right", padx=(12, 0))

        self.fastest_btn = self._make_btn(
            hero_right,
            "",
            self._select_fastest_server,
            bg=BG_INPUT,
            hover_bg=BORDER,
            padx=10,
            pady=8,
        )
        self.fastest_btn.pack(side="left", padx=(0, 8))

        self.copy_btn = self._make_btn(
            hero_right,
            "",
            self._copy_local_proxy,
            bg=BG_INPUT,
            hover_bg=BORDER,
            padx=10,
            pady=8,
        )
        self.copy_btn.pack(side="left", padx=(0, 8))

        self.connect_btn = self._make_btn(
            hero_right,
            "",
            self._toggle_connection,
            bg=ACCENT,
            fg="#ffffff",
            hover_bg=ACCENT_HOVER,
            font=("Segoe UI", 10, "bold"),
            padx=22,
            pady=8,
        )
        self.connect_btn.pack(side="left")

        # ---- Tunnel Mode Bar ----
        mode_bar = tk.Frame(
            container,
            bg=BG_CARD,
            padx=14,
            pady=9,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        mode_bar.pack(fill="x", pady=(0, 10))

        self.mode_lbl = tk.Label(
            mode_bar,
            text="",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=("Segoe UI Semibold", 9),
        )
        self.mode_lbl.pack(side="left", padx=(0, 8))

        self.rb_proxy = tk.Radiobutton(
            mode_bar,
            text="",
            variable=self.tunnel_mode_var,
            value="proxy",
            command=self._on_mode_change,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=TEXT_PRIMARY,
            font=("Segoe UI", 9),
            highlightthickness=0,
        )
        self.rb_proxy.pack(side="left", padx=(0, 16))

        self.rb_tun = tk.Radiobutton(
            mode_bar,
            text="",
            variable=self.tunnel_mode_var,
            value="tun",
            command=self._on_mode_change,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=TEXT_PRIMARY,
            font=("Segoe UI", 9),
            highlightthickness=0,
        )
        self.rb_tun.pack(side="left")

        self.tun_hint_var = tk.StringVar(value="")
        tk.Label(
            mode_bar,
            textvariable=self.tun_hint_var,
            bg=BG_CARD,
            fg=YELLOW,
            font=("Segoe UI", 8),
        ).pack(side="right")

        # ---- Tabbed Workspace ----
        self.notebook = ttk.Notebook(container, style="Dark.TNotebook")
        self.notebook.pack(fill="both", expand=True)

        self.tab_servers = tk.Frame(self.notebook, bg=BG_ROOT, pady=8)
        self.tab_settings = tk.Frame(self.notebook, bg=BG_ROOT, pady=8)
        self.tab_logs = tk.Frame(self.notebook, bg=BG_ROOT, pady=8)
        self.notebook.add(self.tab_servers, text="")
        self.notebook.add(self.tab_settings, text="")
        self.notebook.add(self.tab_logs, text="")

        self._build_servers_tab()
        self._build_settings_tab()
        self._build_logs_tab()

        # ---- Footer Status Bar ----
        footer = tk.Frame(container, bg=BG_ROOT)
        footer.pack(fill="x", pady=(8, 0))
        self.log_var = tk.StringVar(value=f"{APP_NAME} v{APP_VERSION} ready.")
        tk.Label(
            footer,
            textvariable=self.log_var,
            bg=BG_ROOT,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(side="left", fill="x", expand=True)

    def _build_servers_tab(self) -> None:
        toolbar = tk.Frame(self.tab_servers, bg=BG_ROOT)
        toolbar.pack(fill="x", pady=(0, 8))

        self.search_lbl = tk.Label(toolbar, text="", bg=BG_ROOT, fg=TEXT_MUTED, font=("Segoe UI", 9))
        self.search_lbl.pack(side="left")
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._apply_filter_and_sort())
        tk.Entry(
            toolbar,
            textvariable=self.search_var,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            font=("Segoe UI", 9),
            width=24,
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
        ).pack(side="left", padx=(6, 12), ipady=4)

        self.country_lbl = tk.Label(toolbar, text="", bg=BG_ROOT, fg=TEXT_MUTED, font=("Segoe UI", 9))
        self.country_lbl.pack(side="left")
        self.country_var = tk.StringVar(value="All Countries")
        self.country_combo = ttk.Combobox(
            toolbar,
            textvariable=self.country_var,
            state="readonly",
            width=20,
            style="Dark.TCombobox",
        )
        self.country_combo.pack(side="left", padx=(6, 12))
        self.country_combo.bind("<<ComboboxSelected>>", lambda _e: self._apply_filter_and_sort())

        self.count_var = tk.StringVar(value="")
        tk.Label(toolbar, textvariable=self.count_var, bg=BG_ROOT, fg=TEXT_MUTED, font=("Segoe UI", 9)).pack(side="left")

        toolbar_right = tk.Frame(toolbar, bg=BG_ROOT)
        toolbar_right.pack(side="right")

        self.sort_btn = self._make_btn(toolbar_right, "", self._sort_by_ping, bg=BG_CARD, hover_bg=BORDER, padx=10, pady=5)
        self.sort_btn.pack(side="left", padx=(0, 6))

        self.ping_btn = self._make_btn(
            toolbar_right, "", self._ping_all_async, bg=ACCENT, fg="#ffffff", hover_bg=ACCENT_HOVER, padx=12, pady=5
        )
        self.ping_btn.pack(side="left")

        table_wrap = tk.Frame(
            self.tab_servers,
            bg=BG_CARD,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        table_wrap.pack(fill="both", expand=True)

        columns = ("country", "city", "host", "ping")
        self.tree = ttk.Treeview(
            table_wrap,
            columns=columns,
            show="headings",
            selectmode="browse",
            style="Dark.Treeview",
        )
        self.tree.heading("country", command=lambda: self._toggle_sort("country"))
        self.tree.heading("city", command=lambda: self._toggle_sort("name"))
        self.tree.heading("host", command=lambda: self._toggle_sort("name"))
        self.tree.heading("ping", command=lambda: self._toggle_sort("ping"))

        self.tree.column("country", width=210, anchor="w")
        self.tree.column("city", width=180, anchor="w")
        self.tree.column("host", width=310, anchor="w")
        self.tree.column("ping", width=110, anchor="center")

        self.tree.tag_configure("odd", background=BG_CARD)
        self.tree.tag_configure("even", background=BG_ROW_ALT)
        self.tree.tag_configure("fast", foreground=GREEN)
        self.tree.tag_configure("medium", foreground=YELLOW)
        self.tree.tag_configure("slow", foreground=RED)

        scroll = ttk.Scrollbar(table_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self.tree.bind("<<TreeviewSelect>>", self._on_server_select)
        self.tree.bind("<Double-1>", lambda _e: self._connect())

    def _build_settings_tab(self) -> None:
        acct = tk.Frame(
            self.tab_settings,
            bg=BG_CARD,
            padx=18,
            pady=16,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        acct.pack(fill="x")

        row1 = tk.Frame(acct, bg=BG_CARD)
        row1.pack(fill="x")

        self.email_lbl = tk.Label(row1, text="", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9))
        self.email_lbl.pack(side="left")
        self.email_var = tk.StringVar(value=str(self.cfg.get("email", "")))
        tk.Entry(
            row1,
            textvariable=self.email_var,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            font=("Segoe UI", 9),
            width=26,
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
        ).pack(side="left", padx=(6, 14), ipady=4)

        self.pw_lbl = tk.Label(row1, text="", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9))
        self.pw_lbl.pack(side="left")
        self.password_var = tk.StringVar(value=str(self.cfg.get("password", "")))
        self.password_entry = tk.Entry(
            row1,
            textvariable=self.password_var,
            show="•",
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            font=("Segoe UI", 9),
            width=18,
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
        )
        self.password_entry.pack(side="left", padx=(6, 4), ipady=4)

        self.show_pw_btn = self._make_btn(
            row1, "", self._toggle_password_visibility, bg=BG_INPUT, hover_bg=BORDER, font=("Segoe UI", 8, "normal"), padx=7, pady=4
        )
        self.show_pw_btn.pack(side="left", padx=(0, 14))

        self.port_lbl = tk.Label(row1, text="", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9))
        self.port_lbl.pack(side="left")
        self.port_var = tk.StringVar(value=str(self.cfg.get("local_port", DEFAULT_LOCAL_PORT)))
        tk.Entry(
            row1,
            textvariable=self.port_var,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            font=("Consolas", 9),
            width=6,
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
        ).pack(side="left", padx=(6, 0), ipady=4)

        row2 = tk.Frame(acct, bg=BG_CARD)
        row2.pack(fill="x", pady=(14, 0))

        self.sys_proxy_var = tk.BooleanVar(value=bool(self.cfg.get("system_proxy", True)))
        self.sys_cb = tk.Checkbutton(
            row2,
            text="",
            variable=self.sys_proxy_var,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=TEXT_PRIMARY,
            font=("Segoe UI", 9),
            highlightthickness=0,
        )
        self.sys_cb.pack(anchor="w")

        self.auto_renew_var = tk.BooleanVar(value=bool(self.cfg.get("auto_renew", True)))
        self.renew_cb = tk.Checkbutton(
            row2,
            text="",
            variable=self.auto_renew_var,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=TEXT_PRIMARY,
            font=("Segoe UI", 9),
            highlightthickness=0,
        )
        self.renew_cb.pack(anchor="w", pady=(6, 0))

        row3 = tk.Frame(acct, bg=BG_CARD)
        row3.pack(fill="x", pady=(14, 0))

        self.save_btn = self._make_btn(row3, "", self._save_settings, bg=ACCENT, fg="#ffffff", hover_bg=ACCENT_HOVER, padx=12, pady=6)
        self.save_btn.pack(side="left", padx=(0, 8))

        self.check_acct_btn = self._make_btn(row3, "", self._check_account_async, bg=BG_INPUT, hover_bg=BORDER, padx=12, pady=6)
        self.check_acct_btn.pack(side="left", padx=(0, 8))

        self.new_acct_btn = self._make_btn(row3, "", self._provision_new_account_async, bg=BG_INPUT, hover_bg=BORDER, padx=12, pady=6)
        self.new_acct_btn.pack(side="left", padx=(0, 8))

        self.refresh_btn = self._make_btn(row3, "", self._refresh_servers_async, bg=BG_INPUT, hover_bg=BORDER, padx=12, pady=6)
        self.refresh_btn.pack(side="left")

    def _build_logs_tab(self) -> None:
        top = tk.Frame(self.tab_logs, bg=BG_ROOT)
        top.pack(fill="x", pady=(0, 6))
        self.clear_logs_btn = self._make_btn(top, "", self._clear_logs, bg=BG_CARD, hover_bg=BORDER, padx=10, pady=4)
        self.clear_logs_btn.pack(side="right")

        wrap = tk.Frame(self.tab_logs, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER)
        wrap.pack(fill="both", expand=True)

        self.log_text = tk.Text(
            wrap,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=("Consolas", 9),
            relief="flat",
            state="disabled",
            wrap="word",
            padx=10,
            pady=8,
        )
        scroll = ttk.Scrollbar(wrap, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _apply_language(self) -> None:
        self.subtitle_lbl.configure(text=self._t("app_subtitle"))
        self.lang_btn.configure(text=self._t("lang_btn"))
        self.fastest_btn.configure(text=self._t("btn_fastest"))
        self.mode_lbl.configure(text=self._t("mode_label"))
        self.rb_proxy.configure(text=self._t("mode_proxy"))
        self.rb_tun.configure(text=self._t("mode_tun"))

        self.notebook.tab(self.tab_servers, text=self._t("tab_servers"))
        self.notebook.tab(self.tab_settings, text=self._t("tab_settings"))
        self.notebook.tab(self.tab_logs, text=self._t("tab_logs"))

        self.search_lbl.configure(text=self._t("search_label"))
        self.country_lbl.configure(text=self._t("country_label"))
        self.sort_btn.configure(text=self._t("btn_sort_ping"))
        self.ping_btn.configure(text=self._t("btn_pinging") if self.is_pinging else self._t("btn_ping_all"))
        self.tree.heading("country", text=self._t("col_country"))
        self.tree.heading("city", text=self._t("col_city"))
        self.tree.heading("host", text=self._t("col_host"))
        self.tree.heading("ping", text=self._t("col_ping"))

        self.email_lbl.configure(text=self._t("email_label"))
        self.pw_lbl.configure(text=self._t("password_label"))
        self.port_lbl.configure(text=self._t("port_label"))
        self.show_pw_btn.configure(text=self._t("btn_hide") if self._show_password else self._t("btn_show"))
        self.sys_cb.configure(text=self._t("chk_sys_proxy"))
        self.renew_cb.configure(text=self._t("chk_auto_renew"))
        self.save_btn.configure(text=self._t("btn_save"))
        self.check_acct_btn.configure(text=self._t("btn_check_acct"))
        self.new_acct_btn.configure(text=self._t("btn_new_acct"))
        self.refresh_btn.configure(text=self._t("btn_refresh_srv"))
        self.clear_logs_btn.configure(text=self._t("btn_clear_logs"))

        if self.is_connected:
            self.connect_btn.configure(text=self._t("btn_disconnect"))
            self.status_var.set(self._t("status_connected_tun") if self.active_mode == "tun" else self._t("status_connected"))
        else:
            self.connect_btn.configure(text=self._t("btn_connect"))
            self.status_var.set(self._t("status_disconnected"))

        self._update_mode_hint()
        self._update_selected_banner()
        self.count_var.set(self._t("servers_count", count=len(self.filtered_servers)))

    def _toggle_language(self) -> None:
        self.lang = "en" if self.lang == "fa" else "fa"
        self.cfg["language"] = self.lang
        self._apply_language()
        self._save_settings(silent=True)

    def _install_safety_hooks(self) -> None:
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _init_tray(self) -> None:
        if not HAS_TRAY or pystray is None or Image is None:
            return
        png = find_asset("armin_vpn.png")
        if not png:
            return
        try:
            image = Image.open(png)
            menu = pystray.Menu(
                pystray.MenuItem(lambda _i: self._t("tray_show"), self._tray_show, default=True),
                pystray.MenuItem(
                    lambda _i: self._t("tray_disconnect") if self.is_connected else self._t("tray_connect"),
                    self._tray_toggle,
                ),
                pystray.MenuItem(lambda _i: self._t("tray_quit"), self._tray_quit),
            )
            self._tray_icon = pystray.Icon(APP_NAME, image, APP_NAME, menu)
            threading.Thread(target=self._tray_icon.run, daemon=True).start()
        except Exception:
            self._tray_icon = None

    def _tray_show(self, _icon: Any = None, _item: Any = None) -> None:
        self.root.after(0, lambda: (self.root.deiconify(), self.root.lift(), self.root.focus_force()))

    def _tray_toggle(self, _icon: Any = None, _item: Any = None) -> None:
        self.root.after(0, self._toggle_connection)

    def _tray_quit(self, _icon: Any = None, _item: Any = None) -> None:
        self._quitting = True
        self.root.after(0, self._shutdown_app)

    def _on_close(self) -> None:
        if self._tray_icon is not None and not self._quitting:
            self.root.withdraw()
            return
        self._shutdown_app()

    def _shutdown_app(self) -> None:
        try:
            self._save_settings(silent=True)
        except Exception:
            pass
        try:
            if self.tun_manager.is_running:
                self.tun_manager.stop()
        except Exception:
            pass
        try:
            if self.proxy_server is not None:
                self.proxy_server.stop()
        except Exception:
            pass
        try:
            self.sys_proxy.restore()
        except Exception:
            pass
        if self._tray_icon is not None:
            try:
                self._tray_icon.stop()
            except Exception:
                pass
            self._tray_icon = None
        self.root.destroy()

    def _set_log(self, msg: str) -> None:
        def update() -> None:
            self.log_var.set(msg)
            stamp = time.strftime("%H:%M:%S")
            self.log_text.configure(state="normal")
            self.log_text.insert("end", f"[{stamp}] {msg}\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

        try:
            self.root.after(0, update)
        except Exception:
            pass

    def _clear_logs(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _toggle_password_visibility(self) -> None:
        self._show_password = not self._show_password
        self.password_entry.configure(show="" if self._show_password else "•")
        self.show_pw_btn.configure(text=self._t("btn_hide") if self._show_password else self._t("btn_show"))

    def _get_local_port(self) -> int:
        try:
            p = int(self.port_var.get().strip())
            if 1 <= p <= 65535:
                return p
        except ValueError:
            pass
        return DEFAULT_LOCAL_PORT

    def _copy_local_proxy(self) -> None:
        port = self._get_local_port()
        text = f"{DEFAULT_LOCAL_HOST}:{port}"
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._set_log(self._t("msg_copied", text=text))

    def _on_mode_change(self) -> None:
        self._update_mode_hint()
        self._update_selected_banner()
        self._save_settings(silent=True)

    def _update_mode_hint(self) -> None:
        mode = self.tunnel_mode_var.get()
        if mode == "tun":
            if find_singbox_binary() is None:
                self.tun_hint_var.set(self._t("hint_tun_missing"))
            elif not is_admin():
                self.tun_hint_var.set(self._t("hint_tun_admin"))
            else:
                self.tun_hint_var.set(self._t("hint_tun_ok"))
        else:
            self.tun_hint_var.set("")

    def _populate_countries(self) -> None:
        countries = sorted({s.get("country", "") for s in self.servers if s.get("country")})
        all_label = self._t("all_countries")
        self.country_combo["values"] = [all_label] + countries
        if self.country_var.get() not in ([all_label] + countries):
            self.country_var.set(all_label)

    def _get_server_by_endpoint(self, endpoint: str) -> dict[str, Any] | None:
        for s in self.servers:
            if s.get("endpoint") == endpoint:
                return s
        return None

    def _select_initial_server(self) -> None:
        target = self.selected_endpoint
        if not target and self.servers:
            target = self.servers[0]["endpoint"]
        if target and self.tree.exists(target):
            self.tree.selection_set(target)
            self.tree.focus(target)
            self.tree.see(target)
            self.selected_endpoint = target
        self._update_selected_banner()

    def _update_selected_banner(self) -> None:
        srv = self._get_server_by_endpoint(self.selected_endpoint)
        port = self._get_local_port()
        self.copy_btn.configure(text=self._t("btn_copy", host=DEFAULT_LOCAL_HOST, port=port))
        if srv:
            ping_txt = f" • {srv['latency_ms']:.0f} ms" if isinstance(srv.get("latency_ms"), (int, float)) and srv["latency_ms"] >= 0 else ""
            self.selected_title_var.set(f"{srv['flag']}  {srv['label']}{ping_txt}")
            if self.tunnel_mode_var.get() == "tun":
                self.selected_sub_var.set(f"Full TUN (ArminVPNTUN 172.19.0.1/30) -> TLS {srv['endpoint']}")
            else:
                self.selected_sub_var.set(f"Local {DEFAULT_LOCAL_HOST}:{port} -> TLS {srv['endpoint']}")
        else:
            self.selected_title_var.set(self._t("select_server"))
            self.selected_sub_var.set(f"Local {DEFAULT_LOCAL_HOST}:{port}")

    def _apply_filter_and_sort(self) -> None:
        query = self.search_var.get().strip().lower()
        country_filter = self.country_var.get()

        filtered = []
        for s in self.servers:
            if country_filter not in ("All Countries", self._t("all_countries")) and s.get("country") != country_filter:
                continue
            if query:
                hay = f"{s.get('country', '')} {s.get('city', '')} {s.get('host', '')}".lower()
                if query not in hay:
                    continue
            filtered.append(s)

        if self.sort_mode == "ping":
            def ping_key(item: dict[str, Any]) -> tuple[int, float]:
                ms = item.get("latency_ms")
                if isinstance(ms, (int, float)) and ms >= 0:
                    return (0, float(ms))
                if ms == -1:
                    return (2, 999999.0)
                return (1, 999999.0)

            filtered.sort(key=ping_key, reverse=self.sort_reverse)
        elif self.sort_mode == "country":
            filtered.sort(key=lambda x: (x.get("country", ""), x.get("city", "")), reverse=self.sort_reverse)
        elif self.sort_mode == "name":
            filtered.sort(key=lambda x: x.get("host", ""), reverse=self.sort_reverse)

        self.filtered_servers = filtered
        self.count_var.set(self._t("servers_count", count=len(filtered)))
        self._render_table()

    def _render_table(self) -> None:
        selected = self.selected_endpoint
        for item in self.tree.get_children():
            self.tree.delete(item)

        for idx, s in enumerate(self.filtered_servers):
            ms = s.get("latency_ms")
            if ms is None:
                ping_str = "—"
                ping_tag = ""
            elif ms < 0:
                ping_str = "Timeout"
                ping_tag = "slow"
            else:
                ping_str = f"{ms:.0f} ms"
                ping_tag = "fast" if ms < 180 else ("medium" if ms < 400 else "slow")

            row_tag = "even" if idx % 2 == 0 else "odd"
            tags = (row_tag, ping_tag) if ping_tag else (row_tag,)
            self.tree.insert(
                "",
                "end",
                iid=s["endpoint"],
                values=(f"{s['flag']}  {s['country']}", s.get("city", ""), s["endpoint"], ping_str),
                tags=tags,
            )

        if selected and self.tree.exists(selected):
            self.tree.selection_set(selected)

    def _on_server_select(self, _event: Any = None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        self.selected_endpoint = sel[0]
        self._update_selected_banner()

    def _select_fastest_server(self) -> None:
        reachable = [
            s for s in self.servers
            if isinstance(s.get("latency_ms"), (int, float)) and float(s["latency_ms"]) >= 0
        ]
        if not reachable:
            messagebox.showinfo(APP_NAME, self._t("msg_fastest_none"))
            return
        fastest = min(reachable, key=lambda s: float(s["latency_ms"]))
        self.selected_endpoint = fastest["endpoint"]
        self._sort_by_ping()
        if self.tree.exists(self.selected_endpoint):
            self.tree.selection_set(self.selected_endpoint)
            self.tree.focus(self.selected_endpoint)
            self.tree.see(self.selected_endpoint)
        self._update_selected_banner()
        self._set_log(f"Selected fastest server: {fastest['label']} ({fastest['latency_ms']:.0f} ms)")

    def _toggle_sort(self, mode: str) -> None:
        if self.sort_mode == mode:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_mode = mode
            self.sort_reverse = False
        self._apply_filter_and_sort()

    def _sort_by_ping(self) -> None:
        self.sort_mode = "ping"
        self.sort_reverse = False
        self._apply_filter_and_sort()

    def _save_settings(self, silent: bool = False) -> None:
        port = self._get_local_port()
        self.port_var.set(str(port))
        self.cfg["email"] = self.email_var.get().strip()
        self.cfg["password"] = self.password_var.get()
        self.cfg["local_port"] = port
        self.cfg["system_proxy"] = bool(self.sys_proxy_var.get())
        self.cfg["auto_renew"] = bool(self.auto_renew_var.get())
        self.cfg["tunnel_mode"] = self.tunnel_mode_var.get()
        self.cfg["language"] = self.lang
        self.cfg["last_server"] = self.selected_endpoint
        self.cfg["servers"] = self.servers
        try:
            path = save_config(self.cfg)
            self._update_selected_banner()
            if not silent:
                self._set_log(f"Settings saved to {path}")
        except Exception as exc:
            if not silent:
                messagebox.showerror(APP_NAME, f"Could not save settings:\n{exc}")

    def _toggle_connection(self) -> None:
        if self.is_connected:
            self._disconnect()
        else:
            self._connect()

    def _connect(self) -> None:
        srv = self._get_server_by_endpoint(self.selected_endpoint)
        if not srv:
            messagebox.showwarning(APP_NAME, self._t("msg_select_server"))
            return

        email = self.email_var.get().strip()
        password = self.password_var.get()
        mode = self.tunnel_mode_var.get()
        local_port = self._get_local_port()
        self._save_settings(silent=True)

        if mode == "tun" and not is_admin():
            msg = self._t("msg_need_admin_win") if sys.platform == "win32" else self._t("msg_need_admin_linux")
            self._set_log(msg)
            messagebox.showwarning(APP_NAME, msg)
            return

        self.status_var.set(self._t("status_starting_tun") if mode == "tun" else self._t("status_connecting"))
        self.status_badge.configure(bg="#2b2416", fg=YELLOW)
        self.connect_btn.configure(state="disabled")
        self._set_log(f"Connecting ({mode.upper()}) -> {srv['endpoint']}...")

        if mode == "tun":
            def tun_worker() -> None:
                sub_ok, active_email, active_pw, sub_note = self._ensure_active_subscription(email, password)
                if sub_note:
                    self._set_log(sub_note)
                if not sub_ok:
                    ok, msg = False, sub_note or "Account check failed."
                else:
                    probe_ok, insecure_tls, probe_msg = probe_upstream_proxy(
                        srv["host"], int(srv["port"]), active_email, active_pw, timeout=8.0
                    )
                    if not probe_ok:
                        ok, msg = False, probe_msg
                    else:
                        if insecure_tls:
                            self._set_log(probe_msg)
                        ok, msg = self.tun_manager.start(
                            upstream_host=srv["host"],
                            upstream_port=int(srv["port"]),
                            email=active_email,
                            password=active_pw,
                            insecure_tls=insecure_tls,
                        )

                def tun_done() -> None:
                    if not ok:
                        self.is_connected = False
                        self.status_var.set(self._t("status_disconnected"))
                        self.status_badge.configure(bg="#2b1b1d", fg=RED)
                        self.connect_btn.configure(state="normal", text=self._t("btn_connect"), bg=ACCENT)
                        self._set_log(msg)
                        messagebox.showerror(APP_NAME, msg)
                        return

                    self.active_mode = "tun"
                    self.is_connected = True
                    self.status_var.set(self._t("status_connected_tun"))
                    self.status_badge.configure(bg="#112922", fg=GREEN)
                    self.connect_btn.configure(state="normal", text=self._t("btn_disconnect"), bg=RED, activebackground=RED_HOVER)
                    self.connect_btn.bind("<Enter>", lambda _e: self.connect_btn.configure(bg=RED_HOVER))
                    self.connect_btn.bind("<Leave>", lambda _e: self.connect_btn.configure(bg=RED))
                    self._set_log(msg)
                    self.root.after(1500, lambda: self._check_ip_async(use_proxy=False))

                self.root.after(0, tun_done)

            threading.Thread(target=tun_worker, daemon=True).start()
            return

        def proxy_worker() -> None:
            sub_ok, active_email, active_pw, sub_note = self._ensure_active_subscription(email, password)
            if sub_note:
                self._set_log(sub_note)
            if not sub_ok:
                probe_ok, insecure_tls, probe_msg = False, False, (sub_note or "Account check failed.")
            else:
                probe_ok, insecure_tls, probe_msg = probe_upstream_proxy(
                    srv["host"], int(srv["port"]), active_email, active_pw, timeout=8.0
                )

            def proxy_done() -> None:
                if not probe_ok:
                    self.is_connected = False
                    self.status_var.set(self._t("status_disconnected"))
                    self.status_badge.configure(bg="#2b1b1d", fg=RED)
                    self.connect_btn.configure(state="normal", text=self._t("btn_connect"), bg=ACCENT)
                    self._set_log(probe_msg)
                    messagebox.showerror(APP_NAME, probe_msg)
                    return

                if insecure_tls:
                    self._set_log(probe_msg)

                try:
                    self.proxy_server = LocalHTTPSProxyServer(
                        listen_host=DEFAULT_LOCAL_HOST,
                        listen_port=local_port,
                        upstream_host=srv["host"],
                        upstream_port=int(srv["port"]),
                        email=active_email,
                        password=active_pw,
                        verify_tls=not insecure_tls,
                        on_log=self._set_log,
                    )
                    bound_port = self.proxy_server.start()
                except OSError as exc:
                    self.proxy_server = None
                    self.is_connected = False
                    self.status_var.set(self._t("status_disconnected"))
                    self.status_badge.configure(bg="#2b1b1d", fg=RED)
                    self.connect_btn.configure(state="normal", text=self._t("btn_connect"), bg=ACCENT)
                    self._set_log(f"Failed to bind {DEFAULT_LOCAL_HOST}:{local_port}: {exc}")
                    messagebox.showerror(APP_NAME, f"Could not start local proxy on port {local_port}:\n{exc}")
                    return

                if self.sys_proxy_var.get():
                    ok, msg = self.sys_proxy.enable(DEFAULT_LOCAL_HOST, bound_port)
                    if ok or self.sys_proxy.is_supported:
                        self._set_log(msg)
                else:
                    self._set_log(f"Local proxy active at {DEFAULT_LOCAL_HOST}:{bound_port} (System proxy disabled).")

                self.active_mode = "proxy"
                self.is_connected = True
                self.status_var.set(self._t("status_connected"))
                self.status_badge.configure(bg="#112922", fg=GREEN)
                self.connect_btn.configure(state="normal", text=self._t("btn_disconnect"), bg=RED, activebackground=RED_HOVER)
                self.connect_btn.bind("<Enter>", lambda _e: self.connect_btn.configure(bg=RED_HOVER))
                self.connect_btn.bind("<Leave>", lambda _e: self.connect_btn.configure(bg=RED))
                self._check_ip_async(use_proxy=True)

            self.root.after(0, proxy_done)

        threading.Thread(target=proxy_worker, daemon=True).start()

    def _on_tun_exit(self, code: int | None, detail: str) -> None:
        def handle() -> None:
            if not self.is_connected or self.active_mode != "tun":
                return
            self.is_connected = False
            self.status_var.set(self._t("status_disconnected"))
            self.status_badge.configure(bg="#2b1b1d", fg=RED)
            self.connect_btn.configure(state="normal", text=self._t("btn_connect"), bg=ACCENT, activebackground=ACCENT_HOVER)
            self.connect_btn.bind("<Enter>", lambda _e: self.connect_btn.configure(bg=ACCENT_HOVER))
            self.connect_btn.bind("<Leave>", lambda _e: self.connect_btn.configure(bg=ACCENT))
            msg = f"sing-box TUN stopped (exit code: {code})."
            if detail:
                msg = f"{msg}\n{detail}"
            self._set_log(msg)
            messagebox.showerror(APP_NAME, msg)

        try:
            self.root.after(0, handle)
        except Exception:
            pass

    def _disconnect(self) -> None:
        if self.tun_manager.is_running:
            self.tun_manager.stop()
        if self.proxy_server is not None:
            try:
                self.proxy_server.stop()
            except Exception:
                pass
            self.proxy_server = None

        self.sys_proxy.restore()
        self.is_connected = False
        self.status_var.set(self._t("status_disconnected"))
        self.status_badge.configure(bg="#2b1b1d", fg=RED)
        self.connect_btn.configure(state="normal", text=self._t("btn_connect"), bg=ACCENT, activebackground=ACCENT_HOVER)
        self.connect_btn.bind("<Enter>", lambda _e: self.connect_btn.configure(bg=ACCENT_HOVER))
        self.connect_btn.bind("<Leave>", lambda _e: self.connect_btn.configure(bg=ACCENT))
        self._set_log("Disconnected. System proxy restored.")
        self._check_ip_async(use_proxy=False)

    def _check_ip_async(self, use_proxy: bool) -> None:
        port = self._get_local_port() if use_proxy else None
        self.ip_var.set(self._t("ip_checking"))

        def worker() -> None:
            ok, res = fetch_public_ip(local_port=port, listen_host=DEFAULT_LOCAL_HOST, timeout=10.0)
            if ok:
                prefix = "VPN IP" if use_proxy else "IP"
                self.root.after(0, lambda: self.ip_var.set(f"{prefix}: {res}"))
                if use_proxy:
                    self._set_log(f"Connected via HTTPS proxy • Exit IP: {res}")
            else:
                self.root.after(0, lambda: self.ip_var.set(self._t("ip_error")))
                if use_proxy:
                    self._set_log(f"Connected, but IP check failed: {res[:120]}")

        threading.Thread(target=worker, daemon=True).start()

    def _update_sub_badge(self, sub: dict[str, Any]) -> None:
        if sub.get("ok"):
            valid_days = sub.get("valid_days")
            total_days = sub.get("total_days")
            if sub.get("expired"):
                self.sub_var.set(self._t("sub_expired"))
                self.sub_badge.configure(fg=RED)
            elif valid_days is not None and total_days is not None:
                self.sub_var.set(self._t("sub_active", valid=valid_days, total=total_days))
                self.sub_badge.configure(fg=GREEN)
            else:
                self.sub_var.set("Sub: Active")
                self.sub_badge.configure(fg=GREEN)
        else:
            self.sub_var.set(self._t("sub_error"))
            self.sub_badge.configure(fg=YELLOW)

    def _ensure_active_subscription(self, email: str, password: str) -> tuple[bool, str, str, str]:
        ok, new_email, new_pw, sub, note = ensure_active_account(
            email=email,
            password=password,
            auto_provision=bool(self.auto_renew_var.get()),
        )

        def apply_ui() -> None:
            if new_email and (new_email != email or new_pw != password):
                self.email_var.set(new_email)
                self.password_var.set(new_pw)
                self._save_settings(silent=True)
            self._update_sub_badge(sub)

        self.root.after(0, apply_ui)
        return ok, new_email, new_pw, note

    def _check_subscription_startup_async(self) -> None:
        email = self.email_var.get().strip()
        password = self.password_var.get()
        if not email and not self.auto_renew_var.get():
            self.sub_var.set(self._t("sub_none"))
            return
        self.sub_var.set(self._t("sub_checking"))

        def worker() -> None:
            ok, new_email, _pw, note = self._ensure_active_subscription(email, password)
            if note and (not email or new_email != email or not ok):
                self._set_log(note)

        threading.Thread(target=worker, daemon=True).start()

    def _check_account_async(self) -> None:
        email = self.email_var.get().strip()
        password = self.password_var.get()
        self.check_acct_btn.configure(state="disabled")
        self._set_log("Checking account subscription...")

        def worker() -> None:
            ok, new_email, _pw, msg = self._ensure_active_subscription(email, password)

            def done() -> None:
                self.check_acct_btn.configure(state="normal")
                self._set_log(f"Account check: {msg[:120]}")
                if ok:
                    messagebox.showinfo(APP_NAME, f"{msg}\nActive: {new_email}")
                else:
                    messagebox.showwarning(APP_NAME, msg)

            self.root.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _provision_new_account_async(self) -> None:
        self.new_acct_btn.configure(state="disabled")
        self._set_log("Creating new random account...")

        def worker() -> None:
            ok, new_email, new_pw, msg = provision_random_account()
            if ok:
                from proxy_core import check_subscription
                sub = check_subscription(new_email, new_pw)
            else:
                sub = {"ok": False, "message": msg}

            def done() -> None:
                self.new_acct_btn.configure(state="normal")
                if ok:
                    self.email_var.set(new_email)
                    self.password_var.set(new_pw)
                    self._save_settings(silent=True)
                    self._update_sub_badge(sub)
                    self._set_log(msg)
                    messagebox.showinfo(APP_NAME, msg)
                else:
                    self._set_log(msg)
                    messagebox.showwarning(APP_NAME, msg)

            self.root.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _refresh_servers_async(self) -> None:
        email = self.email_var.get().strip()
        if not email:
            messagebox.showwarning(APP_NAME, "Enter or create an account first.")
            return
        self.refresh_btn.configure(state="disabled")
        self._set_log("Refreshing server list...")

        def worker() -> None:
            ok, new_servers, msg = refresh_server_list(email)

            def done() -> None:
                self.refresh_btn.configure(state="normal")
                if ok and new_servers:
                    self.servers = new_servers
                    self._populate_countries()
                    self._apply_filter_and_sort()
                    self._save_settings(silent=True)
                    self._set_log(msg)
                else:
                    self._set_log(msg)
                    messagebox.showwarning(APP_NAME, msg)

            self.root.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _ping_all_async(self) -> None:
        if self.is_pinging:
            return
        self.is_pinging = True
        self.ping_btn.configure(state="disabled", text=self._t("btn_pinging"))
        self._set_log(f"Testing TLS handshake latency for {len(self.servers)} servers...")

        servers_snapshot = list(self.servers)

        def worker() -> None:
            completed = 0
            total = len(servers_snapshot)
            with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
                future_map = {
                    pool.submit(ping_server, s["host"], int(s["port"]), 6.0): s
                    for s in servers_snapshot
                }
                for future in concurrent.futures.as_completed(future_map):
                    srv = future_map[future]
                    try:
                        ms = future.result()
                    except Exception:
                        ms = None
                    srv["latency_ms"] = ms if ms is not None else -1
                    completed += 1
                    if completed % 4 == 0 or completed == total:
                        self.root.after(0, lambda c=completed: self._on_ping_progress(c, total))

            def finish() -> None:
                self.is_pinging = False
                self.ping_btn.configure(state="normal", text=self._t("btn_ping_all"))
                self.sort_mode = "ping"
                self.sort_reverse = False
                self._apply_filter_and_sort()
                self._update_selected_banner()
                reachable = sum(1 for s in self.servers if isinstance(s.get("latency_ms"), (int, float)) and s["latency_ms"] >= 0)
                self._set_log(f"Ping complete: {reachable}/{len(self.servers)} servers reachable.")

            self.root.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def _on_ping_progress(self, completed: int, total: int) -> None:
        self.log_var.set(f"Pinging servers: {completed}/{total}...")
        self._apply_filter_and_sort()


def launch_app() -> None:
    root = tk.Tk()
    ArminVPNApp(root)
    root.mainloop()
