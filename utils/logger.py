"""Hassas veriyi maskeleyen uygulama günlüğü ve işlem günlüğü (audit log)."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime
from logging.handlers import RotatingFileHandler

import pandas as pd

import config

_EMAIL = re.compile(r"[\w.%+\-]+@[\w\-]+(\.[\w\-]+)+")
_LONGNUM = re.compile(r"\b\d{7,}\b")


def mask_sensitive(text: str) -> str:
    text = _EMAIL.sub("[e-posta]", str(text))
    return _LONGNUM.sub("[sayı]", text)


class SensitiveFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = mask_sensitive(record.getMessage())
        record.args = ()
        return True


_configured = False


def get_logger(name: str = "excel_master_pro") -> logging.Logger:
    global _configured
    logger = logging.getLogger(name)
    if not _configured:
        root = logging.getLogger("excel_master_pro")
        root.setLevel(logging.INFO)
        fh = RotatingFileHandler(config.LOGS_DIR / "app.log", maxBytes=1_000_000,
                                 backupCount=3, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s"))
        fh.addFilter(SensitiveFilter())
        root.addHandler(fh)
        _configured = True
    return logger


@dataclass
class LogEntry:
    operation: str
    column: str = ""
    detail: str = ""
    affected: int = 0
    category: str = "temizleme"
    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


class OperationLog:
    """Veri üzerinde yapılan her değişikliğin kaydı."""

    def __init__(self) -> None:
        self.entries: list[LogEntry] = []

    def add(self, operation: str, column: str = "", detail: str = "",
            affected: int = 0, category: str = "temizleme") -> LogEntry:
        e = LogEntry(operation, str(column), detail, int(affected), category)
        self.entries.append(e)
        get_logger("operations").info("%s | %s | %s | %d", operation, column, detail, affected)
        return e

    def extend(self, entries: list[LogEntry]) -> None:
        self.entries.extend(entries)

    def to_dataframe(self) -> pd.DataFrame:
        cols = ["timestamp", "category", "operation", "column", "detail", "affected"]
        if not self.entries:
            return pd.DataFrame(columns=cols)
        return pd.DataFrame([asdict(e) for e in self.entries])[cols].rename(columns={
            "timestamp": "Zaman", "category": "Kategori", "operation": "İşlem",
            "column": "Sütun", "detail": "Açıklama", "affected": "Etkilenen"})

    def total_affected(self, category: str | None = None) -> int:
        return sum(e.affected for e in self.entries if category in (None, e.category))

    def __len__(self) -> int:
        return len(self.entries)
