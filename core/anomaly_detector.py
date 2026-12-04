"""Aykırı değer, hatalı hücre ve veri bütünlüğü tespiti."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

import config
from core.column_detector import ColumnType, detect_all
from utils.helpers import (is_text_dtype, numeric_columns, parse_dates, parse_numbers, sample_df,
                           duplicated_mask)
from utils.validators import email_mask, phone_mask


# ------------------------------------------------------------------ aykırı değerler
def iqr_bounds(s: pd.Series, factor: float = config.OUTLIER_IQR_FACTOR) -> tuple[float, float] | None:
    x = s.dropna()
    if len(x) < 4:
        return None
    q1, q3 = x.quantile(0.25), x.quantile(0.75)
    iqr = q3 - q1
    if iqr == 0:
        return None
    return float(q1 - factor * iqr), float(q3 + factor * iqr)


def iqr_outlier_mask(s: pd.Series, factor: float = config.OUTLIER_IQR_FACTOR) -> pd.Series:
    b = iqr_bounds(s, factor)
    if b is None:
        return pd.Series(False, index=s.index)
    return (s < b[0]) | (s > b[1])


def zscore_outlier_mask(s: pd.Series, threshold: float = config.OUTLIER_Z_THRESHOLD) -> pd.Series:
    """Modifiye z-skoru (MAD tabanlı; uç değerlere dayanıklı)."""
    x = s.astype(float)
    med = x.median()
    mad = (x - med).abs().median()
    if not np.isfinite(mad) or mad == 0:
        std = x.std()
        if not np.isfinite(std) or std == 0:
            return pd.Series(False, index=s.index)
        return ((x - x.mean()).abs() / std) > threshold
    return (0.6745 * (x - med).abs() / mad) > threshold


def detect_outliers(df: pd.DataFrame, method: str = "iqr", factor: float = config.OUTLIER_IQR_FACTOR) -> dict[str, dict]:
    """Sayısal sütun başına aykırı değer özeti: {col: {count, pct, lower, upper, mask}}"""
    res = {}
    for c in numeric_columns(df):
        s = df[c]
        if s.nunique() < 5:
            continue
        mask = iqr_outlier_mask(s, factor) if method == "iqr" else zscore_outlier_mask(s)
        n = int(mask.sum())
        b = iqr_bounds(s, factor)
        res[c] = {"count": n, "pct": n / max(1, s.notna().sum()) * 100,
                  "lower": b[0] if b else None, "upper": b[1] if b else None, "mask": mask}
    return res


def isolation_forest_outliers(df: pd.DataFrame, contamination: float = 0.01) -> pd.Series | None:
    """Çok değişkenli aykırı satır tespiti (scikit-learn). Yeterli sayısal sütun yoksa None."""
    cols = [c for c in numeric_columns(df) if df[c].nunique() > 5]
    if len(cols) < 2 or len(df) < 50:
        return None
    from sklearn.ensemble import IsolationForest
    sample = sample_df(df[cols], config.ANALYSIS_SAMPLE_ROWS)
    X = sample.fillna(sample.median())
    model = IsolationForest(contamination=contamination, random_state=42, n_jobs=1)
    model.fit(X)
    full = df[cols].fillna(sample.median())
    pred = model.predict(full)
    return pd.Series(pred == -1, index=df.index)


# ------------------------------------------------------------------ hatalı hücreler
_NONNEG_NAME = re.compile(r"(?i)^(adet|miktar|quantity|qty|fiyat|price|tutar|amount|maaş|maas|salary|yaş|yas|age|stok|stock)")


def find_invalid_cells(df: pd.DataFrame, types: dict[str, ColumnType] | None = None, limit: int = 5000) -> pd.DataFrame:
    """Sütun türüne uymayan / geçersiz hücreler. Sütunlar: Satır, Sütun, Değer, Sorun"""
    types = types or detect_all(df)
    rows = []

    def add(col, mask, issue):
        idx = np.flatnonzero(mask.to_numpy())
        for i in idx[: max(0, limit - len(rows))]:
            rows.append({"Satır": int(i) + 2, "Sütun": str(col), "Değer": str(df[col].iloc[i])[:80], "Sorun": issue})

    for c in df.columns:
        if len(rows) >= limit:
            break
        t = types.get(c)
        if t is None:
            continue
        s = df[c]
        nonempty = s.notna() & (s.astype(str).str.strip() != "")
        if t.kind in ("numeric", "integer", "currency", "percent", "mixed") and not pd.api.types.is_numeric_dtype(s):
            if t.kind == "mixed" and t.details.get("numeric_ratio", 0) < 0.5:
                continue
            num, _ = parse_numbers(s)
            add(c, nonempty & num.isna(), "Sayısal sütunda sayı olmayan değer")
        elif t.kind == "date" and not pd.api.types.is_datetime64_any_dtype(s):
            d, _ = parse_dates(s)
            add(c, nonempty & d.isna(), "Tarih sütununda tarih olmayan değer")
        elif t.kind == "email":
            add(c, nonempty & ~email_mask(s), "Geçersiz e-posta biçimi")
        elif t.kind == "phone":
            add(c, nonempty & ~phone_mask(s), "Geçersiz telefon numarası")
        if pd.api.types.is_numeric_dtype(s) and _NONNEG_NAME.match(str(c)):
            add(c, s < 0, "Negatif değer olması beklenmeyen sütun")
        if re.search(r"(?i)^(yaş|yas|age)$", str(c)) and pd.api.types.is_numeric_dtype(s):
            add(c, (s > 120), "Gerçekçi olmayan yaş değeri")
    return pd.DataFrame(rows, columns=["Satır", "Sütun", "Değer", "Sorun"])


# ------------------------------------------------------------------ bütünlük
def check_integrity(df: pd.DataFrame, types: dict[str, ColumnType] | None = None) -> list[dict]:
    """Veri bütünlüğü sorunları: [{severity, issue, detail}]"""
    types = types or detect_all(df)
    out: list[dict] = []
    if len(df) == 0:
        return [{"severity": "yüksek", "issue": "Boş tablo", "detail": "Tabloda hiç satır yok."}]
    for c, t in types.items():
        if t.kind == "id" or re.search(r"(?i)(^|[\s_])(id|no)$", str(c)):
            dup = int(df[c].dropna().duplicated().sum())
            if dup and t.kind == "id":
                out.append({"severity": "yüksek", "issue": "Tekrarlanan kimlik değeri",
                            "detail": f"'{c}' sütununda {dup} yinelenen kimlik var."})
        if t.kind == "empty":
            out.append({"severity": "orta", "issue": "Tamamen boş sütun", "detail": f"'{c}' hiç veri içermiyor."})
        elif df[c].nunique(dropna=True) == 1 and len(df) > 5:
            out.append({"severity": "düşük", "issue": "Sabit değerli sütun",
                        "detail": f"'{c}' tüm satırlarda aynı değere sahip."})
    # başlangıç/bitiş tarihi tutarlılığı
    names = {str(c): c for c in df.columns}
    for sname, sc in names.items():
        m = re.match(r"(?i)(baş|bas)langıç|start|başlama", sname)
        if m:
            for ename, ec in names.items():
                if re.match(r"(?i)bitiş|bitis|end|son", ename):
                    a, _ = parse_dates(df[sc]); b, _ = parse_dates(df[ec])
                    bad = int((a > b).sum())
                    if bad:
                        out.append({"severity": "yüksek", "issue": "Tarih tutarsızlığı",
                                    "detail": f"{bad} satırda '{sname}' > '{ename}'."})
    for c in numeric_columns(df):
        if re.search(r"(?i)yüzde|oran|percent|pct|%", str(c)) and (df[c] > 100).any():
            out.append({"severity": "orta", "issue": "Oran 100'ü aşıyor", "detail": f"'{c}' sütununda 100'den büyük değerler var."})
    blank_rows = int(df.isna().all(axis=1).sum())
    if blank_rows:
        out.append({"severity": "düşük", "issue": "Tamamen boş satırlar", "detail": f"{blank_rows} boş satır."})
    dups = int(duplicated_mask(df).sum())
    if dups:
        out.append({"severity": "orta", "issue": "Yinelenen satırlar", "detail": f"{dups} yinelenen satır."})
    return out
