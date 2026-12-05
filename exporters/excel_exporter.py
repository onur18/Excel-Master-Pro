"""Profesyonel biçimlendirilmiş Excel çıktısı (XlsxWriter)."""
from __future__ import annotations

import io
from datetime import datetime

import numpy as np
import pandas as pd

import config
from utils import i18n
from utils.helpers import is_text_dtype

MAX_XLSX_ROWS = 1_048_575
HEADER_BG = "#13294B"
ACCENT = "#2F80ED"


def _width(name: str, series: pd.Series) -> float:
    s = series.head(1000)
    try:
        if pd.api.types.is_datetime64_any_dtype(s):
            ln = 19 if (s.dropna().dt.normalize() != s.dropna()).any() else 11
        else:
            ln = int(s.dropna().astype(str).str.len().quantile(0.95)) if len(s.dropna()) else 8
    except Exception:
        ln = 12
    return float(min(60, max(10, len(str(name)) + 4, ln + 3)))


def _write_table(wb, ws, df: pd.DataFrame, formats: dict | None = None, zebra: bool = False) -> None:
    formats = formats or df.attrs.get("formats", {})
    head = wb.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": HEADER_BG, "border": 1, "border_color": "#2F80ED",
                          "align": "center", "valign": "vcenter", "text_wrap": True})
    n = len(df)
    ws.set_row(0, 28)
    for j, col in enumerate(df.columns):
        s = df[col]
        ws.write_string(0, j, str(col), head)
        fm = formats.get(str(col), {})
        props = {}
        if pd.api.types.is_datetime64_any_dtype(s):
            has_time = bool((s.dropna().dt.normalize() != s.dropna()).any())
            props["num_format"] = "dd.mm.yyyy hh:mm" if has_time else "dd.mm.yyyy"
            props["align"] = "center"
        elif pd.api.types.is_bool_dtype(s):
            props["align"] = "center"
        elif pd.api.types.is_numeric_dtype(s):
            if fm.get("percent"):
                props["num_format"] = "0.00%"
            elif fm.get("currency"):
                sym = {"TRY": "₺", "USD": "$", "EUR": "€", "GBP": "£"}.get(fm["currency"], "")
                props["num_format"] = f'#,##0.00 "{sym}"'
            elif pd.api.types.is_integer_dtype(s):
                props["num_format"] = "#,##0" if s.abs().max() < 1e12 and not str(col).lower().endswith(("no", "id", "kod")) else "0"
            else:
                props["num_format"] = "#,##0.00"
        cf = wb.add_format(props) if props else None
        ws.set_column(j, j, _width(col, s), cf)
        if n == 0:
            continue
        if pd.api.types.is_datetime64_any_dtype(s):
            vals = [None if pd.isna(v) else v.to_pydatetime() for v in s]
            for i, v in enumerate(vals, 1):
                if v is not None:
                    ws.write_datetime(i, j, v, cf)
        elif pd.api.types.is_bool_dtype(s):
            for i, v in enumerate(s.tolist(), 1):
                ws.write_boolean(i, j, bool(v), cf)
        elif pd.api.types.is_numeric_dtype(s):
            arr = s.astype("float64").to_numpy()
            ok = np.isfinite(arr)
            is_int = pd.api.types.is_integer_dtype(s)
            for i in np.flatnonzero(ok):
                v = arr[i]
                ws.write_number(int(i) + 1, j, int(v) if is_int else float(v), cf)
        else:
            for i, v in enumerate(s.tolist(), 1):
                if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NA or v is pd.NaT:
                    continue
                if isinstance(v, (int, float, np.number)) and not isinstance(v, bool):
                    ws.write_number(i, j, float(v))
                elif isinstance(v, (datetime, pd.Timestamp)):
                    ws.write_datetime(i, j, pd.Timestamp(v).to_pydatetime(), wb.add_format({"num_format": "dd.mm.yyyy"}))
                else:
                    ws.write_string(i, j, str(v)[:32000])   # formül olarak yorumlanmasın
    ws.freeze_panes(1, 0)
    if df.shape[1] > 0:
        ws.autofilter(0, 0, max(n, 1), df.shape[1] - 1)
    ws.set_zoom(100)
    if n:
        # Koşullu biçimlendirme
        blank_fmt = wb.add_format({"bg_color": "#FDE2E2"})
        ws.conditional_format(1, 0, n, df.shape[1] - 1, {"type": "blanks", "format": blank_fmt})
        num_cols = [j for j, c in enumerate(df.columns)
                    if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])
                    and df[c].nunique() > 5 and not str(c).lower().endswith(("no", "id", "kod"))]
        for j in num_cols[:3]:
            ws.conditional_format(1, j, n, j, {"type": "3_color_scale", "min_color": "#F8FBFF", "mid_color": "#9CC3F5", "max_color": "#2F80ED"})


def _write_info_sheet(wb, ws, title: str, frame: pd.DataFrame, subtitle: str = "", lang: str = "tr") -> None:
    is_en = lang == "en"
    _t = lambda s: str(i18n.tr_text(s, lang))
    t = wb.add_format({"bold": True, "font_size": 16, "font_color": ACCENT})
    sub = wb.add_format({"italic": True, "font_color": "#555555"})
    ws.write(0, 0, _t(title) if is_en else title, t)
    gen_lbl = "Generated" if is_en else "Oluşturma"
    ws.write(1, 0, subtitle or f"{gen_lbl}: {datetime.now():%d.%m.%Y %H:%M} — {config.APP_NAME}", sub)
    head = wb.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": HEADER_BG, "border": 1})
    cell = wb.add_format({"text_wrap": True, "valign": "top", "border": 1, "border_color": "#D0D7E2"})
    for j, c in enumerate(frame.columns):
        hdr_s = _t(str(c)) if is_en else str(c)
        ws.write_string(3, j, hdr_s, head)
        nn_c = frame[c].dropna().astype(str)
        q_len = int(nn_c.str.len().quantile(0.9)) + 2 if len(nn_c) else 10
        w = max(len(hdr_s) + 2, min(70, q_len))
        ws.set_column(j, j, w)
    for i, row in enumerate(frame.itertuples(index=False), 4):
        for j, v in enumerate(row):
            if v is None or v is pd.NA or v is pd.NaT or (isinstance(v, float) and np.isnan(v)):
                ws.write_blank(i, j, None, cell)
            elif isinstance(v, (int, float, np.number)) and not isinstance(v, bool):
                ws.write_number(i, j, float(v), cell)
            else:
                val_s = str(v)[:32000]
                if is_en and str(frame.columns[j]) in ("Metrik", "Bileşen", "Önem", "Sorun", "Detay", "İşlem", "Açıklama", "Hata Türü", "Önerilen Çözüm", "Neden"):
                    val_s = _t(val_s)
                ws.write_string(i, j, val_s, cell)
    ws.freeze_panes(4, 0)
    if len(frame):
        ws.autofilter(3, 0, 3 + len(frame), frame.shape[1] - 1)


def quality_frames(analysis, df: pd.DataFrame | None = None) -> dict[str, pd.DataFrame]:
    """Analiz sonucundan rapor tablolarını üretir."""
    q = analysis.quality
    comp = pd.DataFrame([{"Bileşen": k, "Puan": v["puan"], "Maksimum": v["maks"], "Başarı %": v["oran"]}
                         for k, v in q["components"].items()])
    ov = analysis.overview
    summary = pd.DataFrame({"Metrik": ["Veri kalitesi puanı", "Not", "Satır sayısı", "Sütun sayısı", "Boş hücre", "Boş hücre %",
                                       "Yinelenen satır", "Hatalı hücre", "Aykırı değer (toplam)"],
                            "Değer": [q["score"], q["grade"], ov["rows"], ov["cols"], ov["missing_cells"], round(ov["missing_pct"], 2),
                                      ov["duplicates"], len(analysis.invalid_cells),
                                      int(sum(o["count"] for o in analysis.outliers.values()))]})
    cols = []
    for c, p in analysis.profiles.items():
        n = p.get("sayısal", {})
        cols.append({"Sütun": c, "Tür": p["tür"], "Dolu": p["dolu"], "Eksik": p["eksik"], "Eksik %": round(p["eksik_oran"], 2),
                     "Benzersiz": p["benzersiz"], "Min": n.get("min"), "Maks": n.get("max"), "Ortalama": n.get("ortalama"),
                     "Medyan": n.get("medyan"), "Std": n.get("std"), "Aykırı": n.get("aykırı"),
                     "En sık değer": p["en_sık"][0]["değer"] if p["en_sık"] else "", "Sorunlar": "; ".join(p["sorunlar"])})
    issues = pd.DataFrame(analysis.integrity) if analysis.integrity else pd.DataFrame(columns=["severity", "issue", "detail"])
    if len(issues):
        issues = issues.rename(columns={"severity": "Önem", "issue": "Sorun", "detail": "Detay"})
    return {"Özet": summary, "Puan Bileşenleri": comp, "Sütun Analizi": pd.DataFrame(cols),
            "Bütünlük Sorunları": issues, "Hatalı Hücreler": analysis.invalid_cells.head(5000)}


def export_excel(df: pd.DataFrame, analysis=None, op_log: pd.DataFrame | None = None,
                 removed_rows: pd.DataFrame | None = None, lost_cells: pd.DataFrame | None = None,
                 sheet_name: str = "Veri", extra_sheets: dict[str, pd.DataFrame] | None = None,
                 lang: str | None = None) -> bytes:
    """Temizlenmiş veriyi + (varsa) kalite raporu, işlem günlüğü ve karantina sayfalarını içeren .xlsx döndürür."""
    lang = lang or i18n.get_lang()
    is_en = lang == "en"
    _t = lambda s: str(i18n.tr_text(s, lang))
    if is_en and sheet_name == "Veri":
        sheet_name = "Data"
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter", datetime_format="dd.mm.yyyy") as xw:
        wb = xw.book
        wb.set_properties({
            "title": "EXCEL MASTER PRO Export" if is_en else "EXCEL MASTER PRO Çıktısı",
            "author": config.APP_NAME,
            "comments": "Automatically generated" if is_en else "Otomatik oluşturuldu",
        })
        formats = df.attrs.get("formats", {})
        chunks = [df.iloc[i:i + MAX_XLSX_ROWS] for i in range(0, max(len(df), 1), MAX_XLSX_ROWS)] if len(df) else [df]
        for k, ch in enumerate(chunks):
            ws = wb.add_worksheet(sheet_name[:31] if k == 0 else f"{sheet_name[:26]}_{k + 1}")
            xw.sheets[ws.get_name()] = ws
            _write_table(wb, ws, ch, formats)
        if analysis is not None:
            for name, fr in quality_frames(analysis, df).items():
                if name == "Hatalı Hücreler" and fr.empty:
                    continue
                if is_en:
                    en_name = _t(name)
                    ws_title = ("Quality - " + en_name)[:31] if name != "Özet" else "Quality Report"
                    hdr_title = f"Data Quality Report — {en_name}"
                else:
                    ws_title = ("Kalite - " + name)[:31] if name != "Özet" else "Kalite Raporu"
                    hdr_title = f"Veri Kalite Raporu — {name}"
                ws = wb.add_worksheet(ws_title)
                _write_info_sheet(wb, ws, hdr_title, fr, lang=lang)
        if op_log is not None and len(op_log):
            ws = wb.add_worksheet("Operation Log" if is_en else "İşlem Günlüğü")
            _write_info_sheet(wb, ws, "Applied Operations" if is_en else "Yapılan İşlemler", op_log, lang=lang)
        if removed_rows is not None and len(removed_rows):
            ws = wb.add_worksheet("Removed Rows" if is_en else "Silinen Satırlar")
            _write_info_sheet(wb, ws, "Silinen Satırlar (karantina — geri alma için)", removed_rows.astype(object).where(removed_rows.notna(), None), lang=lang)
        if lost_cells is not None and len(lost_cells):
            ws = wb.add_worksheet("Modified Cells" if is_en else "Değişen Hücreler")
            _write_info_sheet(wb, ws, "Değiştirilen/Boşaltılan Hücrelerin Eski Değerleri", lost_cells, lang=lang)
        for name, fr in (extra_sheets or {}).items():
            ws_t = (_t(name) if is_en else name)[:31]
            ws = wb.add_worksheet(ws_t)
            _write_info_sheet(wb, ws, name, fr.head(1_000_000), lang=lang)
    return buf.getvalue()


def diff_report_bytes(result) -> bytes:
    """Dosya karşılaştırma sonucunu (ComparisonResult) biçimlendirilmiş Excel fark raporuna çevirir."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter") as xw:
        for name, fr in result.report_frames().items():
            ws = xw.book.add_worksheet(name[:31])
            _write_info_sheet(xw.book, ws, f"Fark Raporu — {name}", fr.head(500_000).astype(object).where(fr.head(500_000).notna(), None))
    return buf.getvalue()
