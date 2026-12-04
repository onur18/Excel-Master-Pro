"""CSV dışa aktarma — Excel formül enjeksiyonuna karşı güvenli."""
from __future__ import annotations

import re

import pandas as pd

from utils.helpers import is_text_dtype

_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")
_NUMERIC_TEXT = re.compile(r"^[+-]?\d+([.,]\d+)?([eE][+-]?\d+)?$")


def sanitize_cell(v):
    """Formül gibi yorumlanabilecek metinlerin başına ' ekler (sayı gibi görünen metinlere dokunmaz)."""
    if isinstance(v, str) and v and v[0] in _DANGEROUS and not _NUMERIC_TEXT.match(v.strip()):
        return "'" + v
    return v


def sanitize_for_csv(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """(güvenli df, değiştirilen hücre sayısı). Sütun adları da denetlenir."""
    out = df.copy()
    changed = 0
    for c in out.columns:
        s = out[c]
        if is_text_dtype(s):
            new = s.map(sanitize_cell)
            changed += int((new.astype(object) != s.astype(object)).fillna(False).sum())
            out[c] = new
    out.columns = [sanitize_cell(str(c)) for c in out.columns]
    return out, changed


def to_csv_bytes(df: pd.DataFrame, sep: str = ";", encoding: str = "utf-8-sig", decimal: str = ",") -> tuple[bytes, int]:
    safe, changed = sanitize_for_csv(df)
    data = safe.to_csv(index=False, sep=sep, decimal=decimal, date_format="%d.%m.%Y", lineterminator="\r\n")
    return data.encode(encoding, errors="replace"), changed
