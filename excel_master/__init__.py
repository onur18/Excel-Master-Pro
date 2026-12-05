"""Excel Master Pro — Public Python SDK, CLI & MCP Paketi."""
from __future__ import annotations

from excel_master.api import clean, export_report, inspect, merge

__version__ = "2.2.0"
__all__ = ["__version__", "inspect", "clean", "merge", "export_report"]
