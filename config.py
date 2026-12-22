"""Configuration, random account helpers, and embedded server list for armin-vpn."""

from __future__ import annotations

import json
import os
import secrets
import string
import sys
from pathlib import Path
from typing import Any

APP_NAME = "armin-vpn"
APP_VERSION = "3.0.2"
API_URL = "https://my-safe-net.com/misc/proxylistpro/action"

DEFAULT_EMAIL = ""
DEFAULT_PASSWORD = ""
DEFAULT_LOCAL_HOST = "127.0.0.1"
DEFAULT_LOCAL_PORT = 8080

# Exact 40 embedded HTTPS proxy servers (TLS on port 3128 + HTTP/1.1 CONNECT + Basic Auth)
RAW_SERVERS = """us|United States, New Jersey|newjersey.my-safe-net.com:3128
ch|Switzerland, Lucerne|lucerne.protect-my-ip.com:3128
se|Sweden, Stockholm|stockholm.protect-my-ip.com:3128
us|United States, San Francisco|sanfrancisco.protect-my-ip.com:3128
us|United States, Lenoir|lenoir.protect-my-ip.com:3128
de|Germany, Berlin|berlin.my-safe-net.com:3128
lv|Latvia, Riga|riga.protect-my-ip.com:3128
fr|France, Paris #1|paris1.protect-my-ip.com:3128
ru|Russia, Moscow #1|moscow.my-safe-net.com:3128
de|Germany, Frankfurt|frankfurt.protect-my-ip.com:3128
au|Australia, Sydney|sydney.protect-my-ip.com:3128
jp|Japan, Tokyo|tokyo.protect-my-ip.com:3128
uk|United Kingdom, London #1|london1.protect-my-ip.com:3128
nl|Netherlands, Amsterdam #1|amsterdam1.protect-my-ip.com:3128
us|United States, San Jose|sanjose.protect-my-ip.com:3128
cz|Czech Republic, Ktis|ktis.my-safe-net.com:3128
at|Austria, Vienna|vienna.protect-my-ip.com:3128
kr|South Korea, Seoul|seoul.my-safe-net.com:3128
nz|New Zealand, Auckland|auckland.protect-my-ip.com:3128
at|Austria, Vienna #2|vienna2.my-safe-net.com:3128
hu|Hungary, Budapest|budapest.protect-my-ip.com:3128
pt|Portugal, Lisbon|lisbon.my-safe-net.com:3128
ca|Canada, Vancouver|vancouver.protect-my-ip.com:3128
in|India, Pune|pune.protect-my-ip.com:3128
us|United States, Buffalo|buffalo.my-safe-net.com:3128
us|United States, Tampa|tampa.my-safe-net.com:3128
be|Belgium, Meerbeke|meerbeke.my-safe-net.com:3128
it|Italy, Milan|milan.protect-my-ip.com:3128
us|United States, Las Vegas|lasvegas.my-safe-net.com:3128
ro|Romania, Bucharest|bucharest.protect-my-ip.com:3128
lt|Lithuania, Siauliai|siauliai.protect-my-ip.com:3128
us|United States, Miami #1|miami1.protect-my-ip.com:3128
us|United States, Miami #2|miami2.protect-my-ip.com:3128
nl|Netherlands, Dronten|dronten.protect-my-ip.com:3128
no|Norway, Oslo|oslo.protect-my-ip.com:3128
es|Spain, Madrid #1|madrid1.protect-my-ip.com:3128
us|United States, Seattle|seattle.protect-my-ip.com:3128
us|United States, Portland|portland.protect-my-ip.com:3128
us|United States, Seattle #2|seattle2.protect-my-ip.com:3128
us|United States, Los Angeles|losangeles.protect-my-ip.com:3128"""

FLAG_MAP = {
    "us": "🇺🇸",
    "ch": "🇨🇭",
    "se": "🇸🇪",
    "de": "🇩🇪",
    "lv": "🇱🇻",
    "fr": "🇫🇷",
    "ru": "🇷🇺",
    "au": "🇦🇺",
    "jp": "🇯🇵",
    "uk": "🇬🇧",
    "gb": "🇬🇧",
    "nl": "🇳🇱",
    "cz": "🇨🇿",
    "at": "🇦🇹",
    "kr": "🇰🇷",
    "nz": "🇳🇿",
    "hu": "🇭🇺",
    "pt": "🇵🇹",
    "ca": "🇨🇦",
    "in": "🇮🇳",
    "be": "🇧🇪",
    "it": "🇮🇹",
    "ro": "🇷🇴",
    "lt": "🇱🇹",
    "no": "🇳🇴",
    "es": "🇪🇸",
}


def code_to_flag(code: str) -> str:
    """Return a Unicode flag emoji for a 2-letter country code."""
    c = (code or "").strip().lower()
    if c in FLAG_MAP:
        return FLAG_MAP[c]
    if len(c) == 2 and c.isalpha():
        base = 0x1F1E6
        return chr(base + ord(c[0]) - ord("a")) + chr(base + ord(c[1]) - ord("a"))
    return "🌐"


def parse_server_line(line: str) -> dict[str, Any] | None:
    """Parse a line formatted as 'code|Country, City|host:port'."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    parts = [p.strip() for p in line.split("|")]
    if len(parts) < 3:
        return None
    code = parts[0].lower()
    label = parts[1]
    endpoint = parts[2]

    if "," in label:
        country, city = [p.strip() for p in label.split(",", 1)]
    else:
        country, city = label, ""

    if ":" in endpoint:
        host, port_str = endpoint.rsplit(":", 1)
        try:
            port = int(port_str)
        except ValueError:
            port = 3128
    else:
        host, port = endpoint, 3128

    host = host.strip()
    if not host:
        return None

    return {
        "code": code,
        "flag": code_to_flag(code),
        "country": country,
        "city": city,
        "label": label,
        "host": host,
        "port": port,
        "endpoint": f"{host}:{port}",
        "latency_ms": None,
    }


def get_embedded_servers() -> list[dict[str, Any]]:
    """Return the default list of 40 embedded HTTPS proxy servers."""
    servers: list[dict[str, Any]] = []
    for line in RAW_SERVERS.splitlines():
        parsed = parse_server_line(line)
        if parsed:
            servers.append(parsed)
    return servers


def generate_random_prefix(length: int = 10) -> str:
    """Generate a random lowercase alphanumeric string starting with a letter."""
    head = secrets.choice(string.ascii_lowercase)
    tail = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(max(4, length - 1)))
    return head + tail


def generate_random_account(length: int = 10) -> tuple[str, str]:
    """Generate a random (<token>@gmail.com, <token>) credential pair."""
    token = generate_random_prefix(length=length)
    return f"{token}@gmail.com", token


def get_config_path() -> Path:
    """Return a writable path for config.json across Windows, Linux, and macOS."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            cfg_dir = Path(appdata) / "armin-vpn"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            return cfg_dir / "config.json"
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg) if xdg else (Path.home() / ".config")
        cfg_dir = base / "armin-vpn"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        return cfg_dir / "config.json"
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "config.json"
    return Path.home() / ".armin_vpn_config.json"


def load_config() -> dict[str, Any]:
    """Load saved configuration or return defaults."""
    cfg_path = get_config_path()
    data: dict[str, Any] = {
        "email": DEFAULT_EMAIL,
        "password": DEFAULT_PASSWORD,
        "local_port": DEFAULT_LOCAL_PORT,
        "system_proxy": True,
        "tunnel_mode": "proxy",
        "last_server": "",
        "auto_renew": True,
        "split_tunnel": True,
        "kill_switch": False,
        "language": "fa",
        "servers": get_embedded_servers(),
    }
    if cfg_path.exists():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data["email"] = str(loaded.get("email", DEFAULT_EMAIL)).strip()
                data["password"] = str(loaded.get("password", DEFAULT_PASSWORD))
                try:
                    port = int(loaded.get("local_port", DEFAULT_LOCAL_PORT))
                    if 1 <= port <= 65535:
                        data["local_port"] = port
                except (TypeError, ValueError):
                    pass
                data["system_proxy"] = bool(loaded.get("system_proxy", True))
                mode = str(loaded.get("tunnel_mode", "proxy"))
                data["tunnel_mode"] = mode if mode in ("proxy", "tun") else "proxy"
                data["last_server"] = str(loaded.get("last_server", ""))
                data["auto_renew"] = bool(loaded.get("auto_renew", True))
                data["split_tunnel"] = bool(loaded.get("split_tunnel", True))
                data["kill_switch"] = bool(loaded.get("kill_switch", False))
                lang = str(loaded.get("language", "fa")).strip().lower()
                data["language"] = lang if lang in ("fa", "en") else "fa"
                saved_servers = loaded.get("servers")
                if isinstance(saved_servers, list) and saved_servers:
                    cleaned = []
                    for s in saved_servers:
                        if isinstance(s, dict) and s.get("host"):
                            item = dict(s)
                            item.setdefault("port", 3128)
                            item.setdefault("code", "un")
                            item["flag"] = code_to_flag(str(item.get("code", "")))
                            item["endpoint"] = f"{item['host']}:{item['port']}"
                            item["latency_ms"] = None
                            cleaned.append(item)
                    if cleaned:
                        data["servers"] = cleaned
        except Exception:
            pass
    return data


def save_config(cfg: dict[str, Any]) -> Path:
    """Persist configuration to disk."""
    cfg_path = get_config_path()
    payload = {
        "email": str(cfg.get("email", DEFAULT_EMAIL)).strip(),
        "password": str(cfg.get("password", DEFAULT_PASSWORD)),
        "local_port": int(cfg.get("local_port", DEFAULT_LOCAL_PORT)),
        "system_proxy": bool(cfg.get("system_proxy", True)),
        "tunnel_mode": str(cfg.get("tunnel_mode", "proxy")),
        "last_server": str(cfg.get("last_server", "")),
        "auto_renew": bool(cfg.get("auto_renew", True)),
        "split_tunnel": bool(cfg.get("split_tunnel", True)),
        "kill_switch": bool(cfg.get("kill_switch", False)),
        "language": str(cfg.get("language", "fa")) if cfg.get("language") in ("fa", "en") else "fa",
        "servers": [
            {
                "code": s.get("code", ""),
                "country": s.get("country", ""),
                "city": s.get("city", ""),
                "label": s.get("label", ""),
                "host": s.get("host", ""),
                "port": int(s.get("port", 3128)),
            }
            for s in cfg.get("servers", [])
        ],
    }
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return cfg_path
