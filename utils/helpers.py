"""Genel yardımcı fonksiyonlar (Türkçe-duyarlı metin, sayı ve tarih ayrıştırma)."""
from __future__ import annotations

import re
import unicodedata
from typing import Iterable

import numpy as np
import pandas as pd

import config

# ---------------------------------------------------------------- Türkçe metin
_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})
_TR_UPPER = str.maketrans({"i": "İ", "ı": "I"})


def tr_lower(s: str) -> str:
    return s.translate(_TR_LOWER).lower()


def tr_upper(s: str) -> str:
    return s.translate(_TR_UPPER).upper()


def tr_title(s: str) -> str:
    def _w(w: str) -> str:
        return tr_upper(w[:1]) + tr_lower(w[1:]) if w else w
    return re.sub(r"\S+", lambda m: _w(m.group(0)), s)


def ascii_fold(s: str) -> str:
    """Karşılaştırma için Türkçe karakterleri ASCII'ye indirger (veriyi değiştirmez)."""
    s = s.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU"))
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text_value(s: str) -> str:
    s = _CONTROL.sub("", s).replace("\u00a0", " ").replace("\u200b", "")
    return re.sub(r"\s+", " ", s).strip()


def normalize_column_name(name: object, idx: int = 0) -> str:
    """Bozuk sütun adını okunabilir hale getirir (Türkçe karakterleri korur)."""
    if name is None or (isinstance(name, float) and np.isnan(name)):
        return f"Sutun_{idx + 1}"
    s = clean_text_value(str(name))
    s = re.sub(r"[\r\n\t]+", " ", s)
    s = re.sub(r"[^\w\s\-%./()]", "", s, flags=re.UNICODE).strip()
    if not s or re.fullmatch(r"unnamed[:_ ]*\d*.*", s, flags=re.I):
        return f"Sutun_{idx + 1}"
    return s


def make_unique(names: Iterable[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for n in names:
        key = tr_lower(n)
        if key in seen:
            seen[key] += 1
            out.append(f"{n}_{seen[key]}")
        else:
            seen[key] = 0
            out.append(n)
    return out


# ---------------------------------------------------------------- dtype yardımı
def is_text_dtype(s: pd.Series) -> bool:
    return bool(pd.api.types.is_string_dtype(s) or s.dtype == object) and not pd.api.types.is_bool_dtype(s)


def text_columns(df: pd.DataFrame) -> list:
    return [c for c in df.columns if is_text_dtype(df[c])]


def numeric_columns(df: pd.DataFrame) -> list:
    return [c for c in df.columns
            if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])]


def datetime_columns(df: pd.DataFrame) -> list:
    return [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]


def format_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


NUM_LANG = "tr"   # utils.i18n.set_runtime_lang tarafından güncellenir (tr: 1.234,5 • en: 1,234.5)


def fmt_int(n: float) -> str:
    if NUM_LANG == "en":
        return f"{int(n):,}"
    return f"{int(n):,}".replace(",", ".")


def fmt_num(x: float, digits: int = 2) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "-"
    s = f"{x:,.{digits}f}"
    if NUM_LANG == "en":
        return s
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------------------------------------------------------- sayı ayrıştırma
_CURRENCY = re.compile(r"(?i)(₺|\btl\b|\btry\b|\$|€|£|\busd\b|\beur\b|\bgbp\b|¥)")
CURRENCY_SYMBOLS = {"₺": "TRY", "tl": "TRY", "try": "TRY", "$": "USD", "usd": "USD",
                    "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP"}
_NUM_CLEAN = re.compile(r"[^\d,.\-+eE]")


def detect_currency(series: pd.Series) -> str | None:
    s = series.dropna().astype(str).head(500)
    if s.empty:
        return None
    hits = s.str.extract(_CURRENCY, expand=False).dropna()
    if len(hits) / len(s) < 0.5:
        return None
    return CURRENCY_SYMBOLS.get(hits.str.lower().mode().iloc[0])


def is_percent_series(series: pd.Series) -> bool:
    s = series.dropna().astype(str).str.strip().head(500)
    return len(s) > 0 and s.str.contains(r"%").mean() >= 0.5


def parse_numbers(series: pd.Series) -> tuple[pd.Series, float]:
    """Metin sütunu sayıya çevirir (1.234,56 / 1,234.56 / ₺ / % / (123) destekli).

    Dönüş: (sayısal seri, başarı oranı = ayrıştırılan / boş olmayan)
    """
    if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
        return series.astype("float64"), 1.0
    s = series.astype("object").where(series.notna(), None)
    nonnull_mask = series.notna() & (series.astype(str).str.strip() != "")
    st = series.astype(str).str.strip().where(nonnull_mask, np.nan)
    neg_paren = st.str.match(r"^\(.*\)$", na=False)
    pct = st.str.contains("%", na=False)
    t = st.str.replace(_CURRENCY, "", regex=True).str.replace("\u00a0", " ", regex=False).str.replace(r"[\s'%()]", "", regex=True)
    t = t.str.replace(r"^\+", "", regex=True)
    valid = t.str.fullmatch(r"-?[\d.,]*\d[\d.,]*(?:[eE][-+]?\d+)?", na=False)

    comma_dec = t.str.contains(r"\d,\d{1,2}$", na=False) | t.str.contains(r"\d,\d{4,}$", na=False)
    dot_dec = t.str.contains(r"\d\.\d{1,2}$", na=False) | t.str.contains(r"\d\.\d{4,}$", na=False)
    tr_mode = bool(comma_dec[valid].any()) and not bool((dot_dec & ~t.str.contains(",", na=False))[valid].any())

    both = t.str.contains(",", na=False) & t.str.contains(r"\.", na=False)
    last_comma = t.str.rfind(",") > t.str.rfind(".")
    out = t.copy()
    # her iki ayraç da var: sonuncusu ondalık
    m1 = both & last_comma
    out[m1] = t[m1].str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    m2 = both & ~last_comma
    out[m2] = t[m2].str.replace(",", "", regex=False)
    only_comma = t.str.contains(",", na=False) & ~both
    multi_comma = only_comma & (t.str.count(",") > 1)
    out[multi_comma] = t[multi_comma].str.replace(",", "", regex=False)
    single_comma = only_comma & ~multi_comma
    thousands_like = single_comma & t.str.fullmatch(r"-?\d{1,3},\d{3}", na=False)
    dec_comma = single_comma & ~(thousands_like & (not tr_mode))
    out[dec_comma] = t[dec_comma].str.replace(",", ".", regex=False)
    out[thousands_like & (not tr_mode)] = t[thousands_like & (not tr_mode)].str.replace(",", "", regex=False)
    only_dot = t.str.contains(r"\.", na=False) & ~both
    multi_dot = only_dot & (t.str.count(r"\.") > 1)
    out[multi_dot] = t[multi_dot].str.replace(".", "", regex=False)
    if tr_mode:
        single_dot = only_dot & ~multi_dot & t.str.fullmatch(r"-?\d{1,3}\.\d{3}", na=False)
        out[single_dot] = t[single_dot].str.replace(".", "", regex=False)

    num = pd.to_numeric(out.where(valid), errors="coerce")
    num = num.where(~neg_paren, -num.abs())
    ok = num.notna().sum()
    total = int(nonnull_mask.sum())
    ratio = float(ok / total) if total else 0.0
    return num.astype("float64"), ratio


# ---------------------------------------------------------------- tarih ayrıştırma
_TR_MONTHS = {
    "ocak": "january", "şubat": "february", "subat": "february", "mart": "march",
    "nisan": "april", "mayıs": "may", "mayis": "may", "haziran": "june",
    "temmuz": "july", "ağustos": "august", "agustos": "august", "eylül": "september",
    "eylul": "september", "ekim": "october", "kasım": "november", "kasim": "november",
    "aralık": "december", "aralik": "december",
}
_DATE_FORMATS_DAYFIRST = [
    "%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%y", "%d/%m/%y", "%d-%m-%y",
    "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
]
_DATE_FORMATS_COMMON = [
    "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y%m%d",
    "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y", "%d %B %Y %H:%M",
]
_DATE_FORMATS_MONTHFIRST = ["%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%m/%d/%Y %H:%M:%S"]


def parse_dates(series: pd.Series, dayfirst: bool | None = None) -> tuple[pd.Series, float]:
    """Karışık biçimli tarihleri hücre bazında çözer. (seri, başarı oranı)"""
    if dayfirst is None:
        dayfirst = config.DAYFIRST
    if pd.api.types.is_datetime64_any_dtype(series):
        return series, 1.0
    nonnull = series.notna() & (series.astype(str).str.strip() != "")
    st = series.astype(str).str.strip().where(nonnull, np.nan)
    low = st.str.lower()
    for tr, en in _TR_MONTHS.items():
        low = low.str.replace(rf"\b{tr}\b", en, regex=True)
    result = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    remaining = low.notna()
    formats = (_DATE_FORMATS_DAYFIRST + _DATE_FORMATS_COMMON + _DATE_FORMATS_MONTHFIRST) if dayfirst \
        else (_DATE_FORMATS_MONTHFIRST + _DATE_FORMATS_DAYFIRST + _DATE_FORMATS_COMMON)
    for fmt in formats:
        if not remaining.any():
            break
        try:
            parsed = pd.to_datetime(low[remaining], format=fmt, errors="coerce")
        except Exception:
            continue
        parsed = parsed.astype("datetime64[ns]")
        hit = parsed.notna()
        if hit.any():
            result.loc[parsed.index[hit]] = parsed[hit]
            remaining.loc[parsed.index[hit]] = False
    ok = int(result.notna().sum())
    total = int(nonnull.sum())
    return result, (ok / total if total else 0.0)


def excel_serial_to_datetime(series: pd.Series) -> pd.Series:
    num = pd.to_numeric(series, errors="coerce")
    return pd.to_datetime(num, unit="D", origin="1899-12-30", errors="coerce").astype("datetime64[ns]")


def sample_df(df: pd.DataFrame, n: int, seed: int = 42) -> pd.DataFrame:
    return df if len(df) <= n else df.sample(n=n, random_state=seed)


def hashable_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Liste/dict gibi hashlenemeyen hücreleri metne çevirir (yinelenen tespiti için)."""
    out = df
    for c in df.columns:
        if df[c].dtype == object:
            sample = df[c].dropna().head(50)
            if any(isinstance(v, (list, dict, set)) for v in sample):
                out = out.copy() if out is df else out
                out[c] = df[c].astype(str)
    return out


def duplicated_mask(df: pd.DataFrame, subset=None, keep="first") -> pd.Series:
    """Güvenli yinelenen satır maskesi."""
    if df.shape[1] == 0 or len(df) == 0:
        return pd.Series(False, index=df.index)
    return hashable_frame(df).duplicated(subset=subset, keep=keep)
