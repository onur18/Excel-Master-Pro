"""Sütun bazlı profil çıkarma (her sütun için ayrı analiz raporu)."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from core.anomaly_detector import iqr_bounds, iqr_outlier_mask
from core.column_detector import ColumnType, detect_column_type
from utils.helpers import (fmt_int, fmt_num, is_text_dtype, parse_dates, parse_numbers, tr_lower)


def _top_values(s: pd.Series, n: int = 10) -> list[dict]:
    vc = s.dropna().astype(str).value_counts().head(n)
    total = max(1, int(s.notna().sum()))
    return [{"değer": k, "adet": int(v), "oran": float(v / total * 100)} for k, v in vc.items()]


def profile_column(series: pd.Series, ctype: ColumnType | None = None) -> dict:
    ctype = ctype or detect_column_type(series)
    n = len(series)
    missing_mask = series.isna()
    if is_text_dtype(series):
        missing_mask = missing_mask | (series.astype(str).str.strip() == "")
    missing = int(missing_mask.sum())
    p: dict = {
        "sütun": str(series.name), "tür": ctype.kind, "dtype": ctype.dtype,
        "dönüştürülebilir": ctype.convertible_to,
        "satır": n, "dolu": n - missing, "eksik": missing,
        "eksik_oran": missing / n * 100 if n else 0.0,
        "benzersiz": int(series.nunique(dropna=True)),
        "benzersiz_oran": series.nunique(dropna=True) / max(1, n - missing) * 100,
        "en_sık": _top_values(series),
        "sorunlar": [],
    }
    issues: list[str] = p["sorunlar"]
    if p["eksik_oran"] > 0:
        issues.append(f"%{p['eksik_oran']:.1f} eksik veri")
    if ctype.convertible_to:
        issues.append(f"Metin olarak saklanıyor; '{ctype.convertible_to}' türüne çevrilebilir")
    if ctype.kind == "mixed":
        issues.append("Sayısal ve metinsel değerler karışık")
    if ctype.kind == "empty":
        issues.append("Sütun tamamen boş")

    num = None
    if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
        num = series.astype(float)
    elif ctype.kind in ("numeric", "currency", "percent", "mixed", "integer"):
        num, _ = parse_numbers(series)
    if num is not None and num.notna().any():
        x = num.dropna()
        b = iqr_bounds(num)
        out_n = int(iqr_outlier_mask(num).sum()) if b else 0
        p["sayısal"] = {
            "min": float(x.min()), "max": float(x.max()), "ortalama": float(x.mean()),
            "medyan": float(x.median()), "std": float(x.std()) if len(x) > 1 else 0.0,
            "q1": float(x.quantile(.25)), "q3": float(x.quantile(.75)),
            "toplam": float(x.sum()), "çarpıklık": float(x.skew()) if len(x) > 2 else 0.0,
            "basıklık": float(x.kurt()) if len(x) > 3 else 0.0,
            "sıfır": int((x == 0).sum()), "negatif": int((x < 0).sum()),
            "aykırı": out_n, "aykırı_oran": out_n / max(1, len(x)) * 100,
            "alt_sınır": b[0] if b else None, "üst_sınır": b[1] if b else None,
        }
        if out_n:
            issues.append(f"{out_n} aykırı değer (%{p['sayısal']['aykırı_oran']:.1f})")
    if ctype.kind == "date" or pd.api.types.is_datetime64_any_dtype(series):
        d = series if pd.api.types.is_datetime64_any_dtype(series) else parse_dates(series)[0]
        d = d.dropna()
        if len(d):
            p["tarih"] = {"min": d.min(), "max": d.max(), "aralık_gün": int((d.max() - d.min()).days),
                          "benzersiz_gün": int(d.dt.normalize().nunique())}
    if is_text_dtype(series):
        t = series.dropna().astype(str)
        if len(t):
            ln = t.str.len()
            lead_trail = int((t != t.str.strip()).sum())
            multi_space = int(t.str.contains(r"\s{2,}", regex=True).sum())
            groups = t.str.strip().groupby(t.str.strip().map(lambda v: tr_lower(re.sub(r"\s+", " ", v)))).nunique()
            case_incons = int((groups > 1).sum())
            p["metin"] = {"min_uzunluk": int(ln.min()), "max_uzunluk": int(ln.max()),
                          "ort_uzunluk": float(ln.mean()), "boşluk_sorunu": lead_trail + multi_space,
                          "büyük_küçük_tutarsızlık": case_incons}
            if lead_trail + multi_space:
                issues.append(f"{lead_trail + multi_space} hücrede fazladan boşluk")
            if case_incons and ctype.kind == "category":
                issues.append(f"{case_incons} değerde büyük/küçük harf tutarsızlığı")
    return p


def profile_dataframe(df: pd.DataFrame, types: dict[str, ColumnType]) -> dict[str, dict]:
    return {c: profile_column(df[c], types.get(c)) for c in df.columns}


def column_report_text(p: dict) -> str:
    """Tek sütun için okunabilir metin raporu."""
    L = [f"SÜTUN: {p['sütun']}", f"Algılanan tür: {p['tür']} (dtype: {p['dtype']})",
         f"Satır: {fmt_int(p['satır'])} | Dolu: {fmt_int(p['dolu'])} | Eksik: {fmt_int(p['eksik'])} (%{p['eksik_oran']:.1f})",
         f"Benzersiz: {fmt_int(p['benzersiz'])} (%{p['benzersiz_oran']:.1f})"]
    if "sayısal" in p:
        n = p["sayısal"]
        L.append(f"Min {fmt_num(n['min'])} | Maks {fmt_num(n['max'])} | Ort {fmt_num(n['ortalama'])} | "
                 f"Medyan {fmt_num(n['medyan'])} | Std {fmt_num(n['std'])} | Aykırı {n['aykırı']}")
    if "tarih" in p:
        L.append(f"Tarih aralığı: {p['tarih']['min']:%d.%m.%Y} - {p['tarih']['max']:%d.%m.%Y} ({p['tarih']['aralık_gün']} gün)")
    if p["en_sık"]:
        L.append("En sık: " + ", ".join(f"{v['değer']} ({v['adet']})" for v in p["en_sık"][:5]))
    L.append("Sorunlar: " + ("; ".join(p["sorunlar"]) if p["sorunlar"] else "yok"))
    return "\n".join(L)
