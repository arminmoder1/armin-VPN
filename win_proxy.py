"""Backwards-compatible wrapper re-exporting SystemProxyManager as WindowsProxyManager."""

from sys_proxy import SystemProxyManager, WindowsProxyManager

__all__ = ["SystemProxyManager", "WindowsProxyManager"]
