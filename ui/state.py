"""Çalışma alanı (oturum) durumu: tablolar, orijinal kopyalar, geri alma, analiz ve hata önbelleği."""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from utils.logger import OperationLog

MAX_UNDO = 5


@dataclass
class Workspace:
    """Her tablo için: çalışma kopyası, saf orijinal, işlem günlüğü ve karantina."""
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    originals: dict[str, pd.DataFrame] = field(default_factory=dict)
    sources: dict[str, dict] = field(default_factory=dict)       # dosya adı, yükleme tarihi, yedek yolu, uyarılar
    logs: dict[str, OperationLog] = field(default_factory=dict)
    removed: dict[str, pd.DataFrame] = field(default_factory=dict)
    lost: dict[str, pd.DataFrame] = field(default_factory=dict)
    undo: dict[str, list] = field(default_factory=dict)
    versions: dict[str, int] = field(default_factory=dict)
    cleaned_totals: dict[str, int] = field(default_factory=dict)
    active: str | None = None

    def add(self, key: str, df: pd.DataFrame, source: dict) -> None:
        src = dict(source)
        src.setdefault("uploaded_at", datetime.now().strftime("%d.%m.%Y %H:%M"))
        orig_copy = df.copy(deep=True)
        orig_copy.attrs = dict(df.attrs)
        self.tables[key] = df
        self.originals[key] = orig_copy
        self.sources[key] = src
        self.logs[key] = OperationLog()
        self.removed[key] = pd.DataFrame()
        self.lost[key] = pd.DataFrame()
        self.undo[key] = []
        self.versions[key] = 0
        self.cleaned_totals[key] = 0
        self.active = key

    def remove(self, key: str) -> None:
        for d in (self.tables, self.originals, self.sources, self.logs, self.removed, self.lost, self.undo,
                  self.versions, self.cleaned_totals):
            d.pop(key, None)
        for cache_name in ("analysis_cache", "orig_analysis_cache", "error_cache", "orig_error_cache", "dash_cache", "sug_cache"):
            if cache_name in st.session_state:
                st.session_state[cache_name].pop(key, None)
        if self.active == key:
            self.active = next(iter(self.tables), None)

    def update(self, key: str, df: pd.DataFrame, label: str = "") -> None:
        """Çalışma kopyasını günceller; önceki hali geri alma yığınına eklenir."""
        stack = self.undo.setdefault(key, [])
        stack.append((self.tables[key], label))
        del stack[:-MAX_UNDO]
        self.tables[key] = df
        self.versions[key] = self.versions.get(key, 0) + 1

    def undo_last(self, key: str) -> str | None:
        stack = self.undo.get(key, [])
        if not stack:
            return None
        df, label = stack.pop()
        self.tables[key] = df
        self.versions[key] = self.versions.get(key, 0) + 1
        return label

    def reset_to_original(self, key: str) -> None:
        restored = self.originals[key].copy(deep=True)
        restored.attrs = dict(self.originals[key].attrs)
        self.update(key, restored, "Orijinale dönüş")
        self.logs[key].add("orijinale_dön", "", "Tablo yüklendiği ilk haline döndürüldü", 0, "sistem")
        self.removed[key] = pd.DataFrame()
        self.lost[key] = pd.DataFrame()
        self.cleaned_totals[key] = 0


def ws() -> Workspace:
    if "workspace" not in st.session_state:
        st.session_state.workspace = Workspace()
    return st.session_state.workspace


def session_dir() -> Path:
    import config
    if "session_id" not in st.session_state:
        st.session_state.session_id = uuid.uuid4().hex[:12]
    d = config.TEMP_DIR / st.session_state.session_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def active_key() -> str | None:
    w = ws()
    if w.active not in w.tables:
        w.active = next(iter(w.tables), None)
    return w.active


def active_df() -> pd.DataFrame | None:
    k = active_key()
    return ws().tables[k] if k else None


def get_analysis(key: str | None = None):
    """Analiz sonucunu tablo sürümüne göre önbelleğe alır."""
    from core.data_analyzer import analyze
    key = key or active_key()
    w = ws()
    cache = st.session_state.setdefault("analysis_cache", {})
    orig_cache = st.session_state.setdefault("orig_analysis_cache", {})
    ver = w.versions.get(key, 0)
    hit = cache.get(key)
    if hit and hit[0] == ver:
        return hit[1]
    res = analyze(w.tables[key])
    cache[key] = (ver, res)
    if ver == 0 and key not in orig_cache:
        orig_cache[key] = res
    return res


def get_original_analysis(key: str | None = None):
    """Tablonun ilk yüklendiği orijinal halinin analizini döndürür (Önce/Sonra karşılaştırma için)."""
    from core.data_analyzer import analyze
    key = key or active_key()
    w = ws()
    orig_cache = st.session_state.setdefault("orig_analysis_cache", {})
    if key in orig_cache:
        return orig_cache[key]
    if w.versions.get(key, 0) == 0:
        res = get_analysis(key)
        orig_cache[key] = res
        return res
    res = analyze(w.originals[key])
    orig_cache[key] = res
    return res


def get_error_report(key: str | None = None):
    """Hata Dedektörü raporunu tablo sürümüne göre önbelleğe alır."""
    from core.error_detector import detect_errors
    key = key or active_key()
    w = ws()
    cache = st.session_state.setdefault("error_cache", {})
    orig_cache = st.session_state.setdefault("orig_error_cache", {})
    ver = w.versions.get(key, 0)
    hit = cache.get(key)
    if hit and hit[0] == ver:
        return hit[1]
    an = get_analysis(key)
    rep = detect_errors(w.tables[key], an.types)
    cache[key] = (ver, rep)
    if ver == 0 and key not in orig_cache:
        orig_cache[key] = rep
    return rep


def get_original_error_report(key: str | None = None):
    """Tablonun ilk yüklendiği orijinal halinin hata raporunu döndürür."""
    from core.error_detector import detect_errors
    key = key or active_key()
    w = ws()
    orig_cache = st.session_state.setdefault("orig_error_cache", {})
    if key in orig_cache:
        return orig_cache[key]
    if w.versions.get(key, 0) == 0:
        rep = get_error_report(key)
        orig_cache[key] = rep
        return rep
    orig_an = get_original_analysis(key)
    rep = detect_errors(w.originals[key], orig_an.types)
    orig_cache[key] = rep
    return rep


def df_signature(df: pd.DataFrame) -> str:
    return hashlib.md5(f"{df.shape}{list(df.columns)}".encode()).hexdigest()[:8]
