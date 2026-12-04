"""Veri kümesi düzeyinde analiz: özet, korelasyon, kalite puanı."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

import config
from core.anomaly_detector import detect_outliers, find_invalid_cells, check_integrity
from core.column_detector import ColumnType, detect_all, find_bad_column_names, find_similar_columns
from core.data_profiler import profile_dataframe
from utils.helpers import duplicated_mask, is_text_dtype, numeric_columns, sample_df


@dataclass
class AnalysisResult:
    overview: dict
    types: dict[str, ColumnType]
    profiles: dict[str, dict]
    correlation: pd.DataFrame
    top_correlations: list[dict]
    outliers: dict[str, dict]
    invalid_cells: pd.DataFrame
    integrity: list[dict]
    bad_names: list[dict]
    similar_columns: list[dict]
    quality: dict
    sampled: bool = False


def missing_cells(df: pd.DataFrame) -> int:
    n = int(df.isna().sum().sum())
    for c in df.columns:
        if is_text_dtype(df[c]):
            n += int(((df[c].astype(str).str.strip() == "") & df[c].notna()).sum())
    return n


def compute_correlation(df: pd.DataFrame, method: str = "pearson") -> pd.DataFrame:
    cols = [c for c in numeric_columns(df) if df[c].nunique() > 1]
    if len(cols) < 2:
        return pd.DataFrame()
    s = sample_df(df[cols], config.ANALYSIS_SAMPLE_ROWS)
    return s.corr(method=method)


def top_correlation_pairs(corr: pd.DataFrame, threshold: float = 0.5, limit: int = 15) -> list[dict]:
    if corr.empty:
        return []
    pairs = []
    cols = list(corr.columns)
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            v = corr.iloc[i, j]
            if pd.notna(v) and abs(v) >= threshold:
                pairs.append({"a": cols[i], "b": cols[j], "r": float(v),
                              "güç": "çok güçlü" if abs(v) >= .8 else "güçlü" if abs(v) >= .6 else "orta",
                              "yön": "pozitif" if v > 0 else "negatif"})
    return sorted(pairs, key=lambda d: -abs(d["r"]))[:limit]


def quality_score(df: pd.DataFrame, types: dict[str, ColumnType], invalid_n: int,
                  outlier_cells: int, bad_name_n: int, dup_n: int, misc_issue_cells: int = 0) -> dict:
    """0-100 veri kalitesi puanı ve bileşenleri."""
    rows, cols = len(df), max(1, df.shape[1])
    cells = max(1, rows * cols)
    if rows == 0:
        return {"score": 0.0, "grade": "F", "components": {}}
    miss_pct = missing_cells(df) / cells
    dup_pct = dup_n / rows
    invalid_pct = min(1.0, (invalid_n + misc_issue_cells) / cells)
    convertible = sum(1 for t in types.values() if t.convertible_to or t.kind == "mixed") / cols
    out_pct = min(1.0, outlier_cells / cells)
    comps = {
        "Tamlık (eksiksizlik)": (max(0.0, 1 - miss_pct * 1.5), 30),
        "Tekillik (yinelenen yok)": (max(0.0, 1 - dup_pct * 2), 15),
        "Geçerlilik (hatalı hücre yok)": (max(0.0, 1 - invalid_pct * 5), 20),
        "Tür tutarlılığı": (max(0.0, 1 - convertible), 15),
        "Aykırı değer": (max(0.0, 1 - out_pct * 4), 10),
        "Sütun adı düzeni": (max(0.0, 1 - bad_name_n / cols), 10),
    }
    score = sum(v * w for v, w in comps.values())
    grade = "A" if score >= 90 else "B" if score >= 80 else "C" if score >= 65 else "D" if score >= 50 else "F"
    return {"score": round(score, 1), "grade": grade,
            "components": {k: {"puan": round(v * w, 1), "maks": w, "oran": round(v * 100, 1)} for k, (v, w) in comps.items()}}


def analyze(df: pd.DataFrame) -> AnalysisResult:
    """Tam analiz. Çok büyük tablolarda ağır adımlar örneklem üzerinde çalışır."""
    sampled = len(df) > config.ANALYSIS_SAMPLE_ROWS
    work = sample_df(df, config.ANALYSIS_SAMPLE_ROWS) if sampled else df
    types = detect_all(work)
    profiles = profile_dataframe(work, types)
    if sampled:  # temel sayımlar tüm veri üzerinden
        for c in df.columns:
            s = df[c]
            miss = int(s.isna().sum())
            profiles[c].update(satır=len(df), eksik=miss, dolu=len(df) - miss,
                               eksik_oran=miss / len(df) * 100)
    corr = compute_correlation(work)
    outs = detect_outliers(work)
    invalid = find_invalid_cells(work, types)
    integrity = check_integrity(work, types)
    bad_names = find_bad_column_names(df)
    similar = find_similar_columns(work)
    dup_n = int(duplicated_mask(df).sum())
    miss = missing_cells(df)
    overview = {
        "rows": len(df), "cols": df.shape[1], "missing_cells": miss,
        "missing_pct": miss / max(1, len(df) * df.shape[1]) * 100,
        "duplicates": dup_n,
        "memory_mb": float(df.memory_usage(deep=False).sum() / 1024 / 1024),
        "type_counts": pd.Series([t.kind for t in types.values()]).value_counts().to_dict(),
        "numeric_cols": len(numeric_columns(df)),
        "empty_rows": int(df.isna().all(axis=1).sum()),
    }
    out_cells = int(sum(o["count"] for o in outs.values()))
    q = quality_score(work, types, len(invalid), out_cells, len(bad_names),
                      int(duplicated_mask(work).sum()))
    return AnalysisResult(overview, types, profiles, corr, top_correlation_pairs(corr), outs,
                          invalid, integrity, bad_names, similar, q, sampled)
