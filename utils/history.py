"""İşlem geçmişi (SQLite / SQLAlchemy). Yalnızca yerel diskte; hassas içerik değil, özet bilgiler saklanır."""
from __future__ import annotations

import json
from datetime import datetime

import pandas as pd
from sqlalchemy import Column, DateTime, Integer, String, Text, create_engine, delete, select
from sqlalchemy.orm import DeclarativeBase, Session

import config
from utils.logger import get_logger, mask_sensitive

log = get_logger("history")


class Base(DeclarativeBase):
    pass


class HistoryRow(Base):
    __tablename__ = "history"
    id = Column(Integer, primary_key=True, autoincrement=True)
    ts = Column(DateTime, default=datetime.now, nullable=False)
    file_name = Column(String(260), default="")
    action = Column(String(80), nullable=False)
    summary = Column(Text, default="")
    rows_before = Column(Integer, default=0)
    rows_after = Column(Integer, default=0)
    details = Column(Text, default="{}")


_engine = None


def _get_engine():
    global _engine
    if _engine is None:
        _engine = create_engine(f"sqlite:///{config.HISTORY_DB.as_posix()}", future=True)
        Base.metadata.create_all(_engine)
    return _engine


def record(action: str, file_name: str = "", summary: str = "", rows_before: int = 0,
           rows_after: int = 0, details: dict | None = None) -> None:
    try:
        with Session(_get_engine()) as s:
            s.add(HistoryRow(file_name=file_name[:260], action=action[:80], summary=mask_sensitive(summary),
                             rows_before=int(rows_before), rows_after=int(rows_after),
                             details=json.dumps(details or {}, ensure_ascii=False, default=str)))
            s.commit()
    except Exception as e:  # geçmiş yazılamasa da uygulama çalışmalı; ama sessiz geçme
        log.error("Geçmiş kaydı yazılamadı: %s", type(e).__name__)


def list_history(limit: int = 500) -> pd.DataFrame:
    with Session(_get_engine()) as s:
        rows = s.execute(select(HistoryRow).order_by(HistoryRow.id.desc()).limit(limit)).scalars().all()
    return pd.DataFrame([{"Zaman": r.ts.strftime("%d.%m.%Y %H:%M:%S"), "Dosya": r.file_name, "İşlem": r.action,
                          "Özet": r.summary, "Satır (önce)": r.rows_before, "Satır (sonra)": r.rows_after} for r in rows],
                        columns=["Zaman", "Dosya", "İşlem", "Özet", "Satır (önce)", "Satır (sonra)"])


def clear_history() -> int:
    with Session(_get_engine()) as s:
        n = s.query(HistoryRow).count()
        s.execute(delete(HistoryRow))
        s.commit()
    return n
