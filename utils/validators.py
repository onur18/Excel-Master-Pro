"""E-posta, telefon ve yükleme adı doğrulayıcıları."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")


def email_mask(series: pd.Series) -> pd.Series:
    """Boş olmayan değerler için geçerli e-posta maskesi (boşlar False)."""
    s = series.astype("object").where(series.notna(), "").astype(str).str.strip()
    return s.str.match(EMAIL_RE) & (s != "")


def normalize_phone_value(v: object) -> str | None:
    """Türkiye telefonlarını '+90 5XX XXX XX XX' biçimine çevirir; geçersizse None."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    digits = re.sub(r"\D", "", str(v))
    if digits.startswith("0090"):
        digits = digits[4:]
    elif digits.startswith("90") and len(digits) == 12:
        digits = digits[2:]
    elif digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "2345":
        return None
    return f"+90 {digits[0:3]} {digits[3:6]} {digits[6:8]} {digits[8:10]}"


def phone_mask(series: pd.Series) -> pd.Series:
    nn = series.notna()
    ok = series.map(lambda v: normalize_phone_value(v) is not None)
    return (ok & nn).astype(bool)


def looks_like_email_column(series: pd.Series) -> bool:
    s = series.dropna().astype(str).head(500)
    return len(s) > 0 and s.str.contains("@").mean() > 0.5


def looks_like_phone_column(series: pd.Series, name: str = "") -> bool:
    s = series.dropna().astype(str).str.strip().head(500)
    if s.empty:
        return False
    name_hint = bool(re.search(r"(?i)tel|phone|gsm|cep|mobil", str(name)))
    pat = s.str.fullmatch(r"[+()\d\s\-.]{7,20}").mean()
    return pat > 0.8 and (name_hint or s.map(lambda v: normalize_phone_value(v) is not None).mean() > 0.8)


def safe_filename(name: str) -> str:
    base = re.sub(r"[^\w.\- ]", "_", name.replace("\\", "/").split("/")[-1], flags=re.UNICODE)
    return base[:120] or "dosya"
