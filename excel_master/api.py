"""Excel Master Pro Public Python SDK.

Mevcut ``core/``, ``dashboard/`` ve ``exporters/`` motorlarını Streamlit bağımlılığı olmadan
doğrudan Python, CLI ve MCP katmanlarına sunar.
"""
from __future__ import annotations

import math
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from core.batch_processor import inspect_batch_files, run_batch_mode2
from core.cleaning_engine import CleaningEngine, DESTRUCTIVE_OPS
from core.data_analyzer import analyze
from core.error_detector import detect_errors, error_to_suggestion
from core.file_reader import read_file
from exporters.csv_exporter import to_csv_bytes
from exporters.excel_exporter import export_excel
from utils import i18n


def _to_jsonable(obj: Any) -> Any:
    """NumPy, Pandas ve Path tiplerini JSON uyumlu saf Python nesnelerine dönüştürür."""
    if obj is None or isinstance(obj, (str, bool, int)):
        return obj
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else obj
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        val = float(obj)
        return None if (math.isnan(val) or math.isinf(val)) else val
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, (pd.Timestamp, datetime, date)):
        return obj.isoformat()
    if obj is pd.NA or obj is pd.NaT:
        return None
    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_to_jsonable(v) for v in obj]
    if isinstance(obj, pd.Series):
        return [_to_jsonable(v) for v in obj.tolist()]
    if isinstance(obj, pd.DataFrame):
        return [_to_jsonable(r) for r in obj.to_dict("records")]
    return str(obj)


def _load_source(source: str | Path | pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """Dosya yolunu veya DataFrame'i yükler ve (DataFrame, kaynak_adı) döndürür."""
    if isinstance(source, pd.DataFrame):
        copy_df = source.copy(deep=True)
        copy_df.attrs = dict(source.attrs)
        return copy_df, "DataFrame"
    path = Path(source)
    if not path.exists():
        raise FileNotFoundError(f"Dosya bulunamadı: {path}")
    res = read_file(path, path.name)
    if not res.ok or not res.sheets:
        err_msg = "; ".join(res.errors) if res.errors else f"Okunabilir tablo bulunamadı: {path}"
        raise ValueError(err_msg)
    first_sheet = next(iter(res.sheets.values()))
    return first_sheet, path.name


def _save_dataframe(
    df: pd.DataFrame,
    output_path: Path,
    *,
    analysis=None,
    op_log: pd.DataFrame | None = None,
    lang: str = "en",
) -> Path:
    """DataFrame'i hedef uzantıya (.xlsx, .csv, .parquet, .json, .tsv) göre diske yazar."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    ext = out.suffix.lower() or ".xlsx"
    if ext in (".xlsx", ".xlsm"):
        out.write_bytes(export_excel(df, analysis=analysis, op_log=op_log, lang=lang))
    elif ext == ".csv":
        data, _ = to_csv_bytes(df)
        out.write_bytes(data)
    elif ext == ".tsv":
        data, _ = to_csv_bytes(df, sep="\t")
        out.write_bytes(data)
    elif ext == ".parquet":
        df.to_parquet(out, index=False)
    elif ext == ".json":
        out.write_text(df.to_json(orient="records", force_ascii=False, date_format="iso"), encoding="utf-8")
    else:
        raise ValueError(f"Desteklenmeyen çıktı uzantısı: {ext}")
    return out.resolve()


def inspect(source: str | Path | pd.DataFrame) -> dict[str, Any]:
    """Dosya veya DataFrame şemasını, veri kalitesi skorunu ve 13 hata kuralı bulgularını analiz eder."""
    df, source_name = _load_source(source)
    an = analyze(df)
    err_rep = detect_errors(df, an.types)

    schema = []
    for col in df.columns:
        col_str = str(col)
        t = an.types.get(col)
        p = an.profiles.get(col, {})
        schema.append({
            "column": col_str,
            "detected_type": t.kind if t else "unknown",
            "dtype": t.dtype if t else str(df[col].dtype),
            "confidence": round(float(t.confidence), 3) if t else 0.0,
            "convertible_to": t.convertible_to if t else None,
            "missing": int(p.get("eksik", int(df[col].isna().sum()))),
            "missing_pct": round(float(p.get("eksik_oran", 0.0)), 2),
            "unique": int(p.get("benzersiz", int(df[col].nunique(dropna=True)))),
        })

    items = [
        {
            "id": e.id,
            "error_type": e.error_type,
            "column": e.column,
            "affected_count": int(e.affected_count),
            "severity": e.severity,
            "confidence": int(e.confidence),
            "destructive": bool(e.destructive),
            "fix_op": e.fix_op,
            "suggested_fix": e.suggested_fix,
            "detail": e.detail,
            "row_indices": [int(i) for i in e.row_indices[:50]],
            "examples": e.examples[:5],
        }
        for e in err_rep.errors
    ]

    return _to_jsonable({
        "source": source_name,
        "overview": {
            "rows": int(an.overview["rows"]),
            "cols": int(an.overview["cols"]),
            "missing_cells": int(an.overview["missing_cells"]),
            "missing_pct": round(float(an.overview["missing_pct"]), 2),
            "duplicates": int(an.overview["duplicates"]),
            "empty_rows": int(an.overview["empty_rows"]),
            "memory_mb": round(float(an.overview["memory_mb"]), 3),
        },
        "quality": {
            "score": float(an.quality["score"]),
            "grade": an.quality["grade"],
            "components": an.quality.get("components", {}),
        },
        "schema": schema,
        "errors": {
            "total_groups": int(err_rep.total_groups),
            "total_affected": int(err_rep.total_affected),
            "critical_or_high_count": int(err_rep.critical_or_high_count),
            "severity_counts": err_rep.severity_counts,
            "items": items,
        },
    })


def clean(
    source: str | Path | pd.DataFrame,
    rules: list[str] | None = None,
    auto_only: bool = True,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Veriyi CleaningEngine ve Error Detector kurallarıyla temizler; (cleaned_df, summary) döndürür."""
    df, source_name = _load_source(source)
    before_an = analyze(df)
    before_err = detect_errors(df, before_an.types)

    engine = CleaningEngine()
    sugs = engine.suggest(df, before_an.types)
    seen = {(s.op, s.column) for s in sugs}
    for err in before_err.errors:
        es = error_to_suggestion(err)
        if es is not None and (es.op, es.column) not in seen:
            sugs.append(es)
            seen.add((es.op, es.column))

    if rules is not None:
        wanted = {r.strip().lower() for r in rules if str(r).strip()}
        chosen = [
            s for s in sugs
            if s.op.lower() in wanted or s.id.lower() in wanted or s.category.lower() in wanted
        ]
        confirm_flag = True
    elif auto_only:
        chosen = [s for s in sugs if (not s.destructive) and (s.auto or s.confidence >= 0.8)]
        confirm_flag = False
    else:
        chosen = [
            s for s in sugs
            if (not s.destructive and s.confidence >= 0.6)
            or (s.destructive and (s.confidence >= 0.7 or s.op in DESTRUCTIVE_OPS - {"drop_column", "clip_outliers"}))
        ]
        confirm_flag = True

    res = engine.apply(df, chosen, confirm_destructive=confirm_flag)
    after_an = analyze(res.df)
    after_err = detect_errors(res.df, after_an.types)
    log_df = res.log.to_dataframe()

    q_before = float(before_an.quality["score"])
    q_after = float(after_an.quality["score"])

    summary = _to_jsonable({
        "source": source_name,
        "rows_before": int(res.rows_before),
        "rows_after": int(len(res.df)),
        "cols_before": int(res.cols_before),
        "cols_after": int(res.df.shape[1]),
        "cells_changed": int(res.cells_changed),
        "rows_removed": int(res.rows_removed),
        "cleaned_total": int(res.cleaned_total),
        "applied": list(res.applied),
        "skipped": list(res.skipped),
        "quality_before": q_before,
        "quality_after": q_after,
        "quality_delta": round(q_after - q_before, 2),
        "errors_before": int(before_err.total_affected),
        "errors_after": int(after_err.total_affected),
        "operations": log_df.to_dict("records") if not log_df.empty else [],
    })
    return res.df, summary


def merge(
    paths: list[str | Path],
    output_path: str | Path | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Birden fazla dosyayı akıllı sütun eşleştirme ile birleştirir ve (merged_df, summary) döndürür."""
    if not paths:
        raise ValueError("En az bir dosya yolu verilmelidir.")
    entries = [(Path(p), Path(p).name) for p in paths]
    insp = inspect_batch_files(entries)
    if not insp.frames:
        err_detail = "; ".join(f"{k}: {v}" for k, v in insp.file_errors.items()) or "Geçerli tablo bulunamadı."
        raise ValueError(f"Birleştirilecek geçerli dosya bulunamadı: {err_detail}")

    batch_res = run_batch_mode2(
        insp,
        approved_mapping=insp.proposals,
        clean_before_merge=True,
        confirm_destructive=False,
        include_pdf=False,
        include_reports=False,
    )
    if batch_res.merged_df is None:
        raise ValueError("Tablolar birleştirilemedi.")

    saved_path: str | None = None
    if output_path is not None:
        saved = _save_dataframe(batch_res.merged_df, Path(output_path), lang=i18n.get_lang())
        saved_path = str(saved)

    summary = _to_jsonable({
        "total_files": int(batch_res.total_files),
        "succeeded_files": int(batch_res.succeeded_files),
        "failed_files": int(batch_res.failed_files),
        "total_rows": int(batch_res.total_rows),
        "total_cols": int(batch_res.merged_df.shape[1]),
        "cleaned_records": int(batch_res.cleaned_records),
        "detected_errors": int(batch_res.detected_errors),
        "elapsed_seconds": float(batch_res.elapsed_seconds),
        "column_mapping": insp.proposals,
        "file_summaries": [
            {
                "filename": f.filename,
                "status": f.status,
                "sheets_read": int(f.sheets_read),
                "rows": int(f.rows),
                "cols": int(f.cols),
                "quality_before": float(f.quality_before),
                "quality_after": float(f.quality_after),
                "message": f.message,
            }
            for f in batch_res.file_summaries
        ],
        "output_path": saved_path,
    })
    return batch_res.merged_df, summary


def export_report(
    source: str | Path | pd.DataFrame,
    output_path: str | Path,
    format: Literal["xlsx", "pdf", "html", "csv"] = "html",
    lang: str = "en",
) -> Path:
    """Belirtilen biçimde (xlsx, pdf, html, csv) kurumsal rapor üretir ve dosya yolunu döndürür."""
    fmt = str(format).strip().lower()
    if fmt not in ("xlsx", "pdf", "html", "csv"):
        raise ValueError(f"Desteklenmeyen rapor biçimi: {format}. Geçerliler: xlsx, pdf, html, csv")

    df, source_name = _load_source(source)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    prev_lang = i18n.get_lang()
    target_lang = lang if lang in i18n.LANGS else "en"
    i18n.set_runtime_lang(target_lang)
    try:
        an = analyze(df)
        err_rep = detect_errors(df, an.types)

        if fmt == "xlsx":
            out.write_bytes(export_excel(df, analysis=an, lang=target_lang))
        elif fmt == "csv":
            data, _ = to_csv_bytes(df)
            out.write_bytes(data)
        elif fmt == "html":
            from dashboard.dashboard_builder import build_dashboard
            from exporters.html_exporter import dashboard_to_html

            dash = build_dashboard(
                df,
                an,
                title=f"Analytics Dashboard — {source_name}",
                error_report=err_rep,
            )
            html_str = dashboard_to_html(
                dash,
                source_name,
                error_report=err_rep,
                analysis=an,
                lang=target_lang,
            )
            out.write_bytes(html_str.encode("utf-8"))
        else:
            from exporters.pdf_exporter import export_pdf

            pdf_bytes = export_pdf(
                df,
                an,
                source_name=source_name,
                error_report=err_rep,
                lang=target_lang,
            )
            out.write_bytes(pdf_bytes)
    finally:
        i18n.set_runtime_lang(prev_lang)

    return out.resolve()
