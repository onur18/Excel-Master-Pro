"""Müşteriye doğrudan teslim edilebilir kalitede Profesyonel PDF Analiz Raporu (ReportLab + Seaborn; Türkçe karakter tam destekli)."""
from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

import config
from dashboard.dashboard_builder import generate_smart_insights
from utils import i18n
from utils.helpers import fmt_int, fmt_num, numeric_columns, sample_df

NAVY = colors.HexColor("#0A1426")
NAVY_CARD = colors.HexColor("#101D33")
BLUE = colors.HexColor("#2563EB")
TURQ = colors.HexColor("#06B6D4")
SLATE = colors.HexColor("#475569")
BORDER = colors.HexColor("#CBD5E1")
ROW_ALT = colors.HexColor("#F1F5F9")
GOOD_BG = colors.HexColor("#ECFDF5")
WARN_BG = colors.HexColor("#FFFBEB")
BAD_BG = colors.HexColor("#FEF2F2")

_FONT, _FONT_B = "EMP", "EMP-B"
_registered = False


def _register_fonts() -> None:
    global _registered
    if _registered:
        return
    base = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    pdfmetrics.registerFont(TTFont(_FONT, str(base / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont(_FONT_B, str(base / "DejaVuSans-Bold.ttf")))
    _registered = True


def _esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _fig_png(fig, dpi: int = 140) -> io.BytesIO:
    b = io.BytesIO()
    fig.savefig(b, format="png", dpi=dpi, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    b.seek(0)
    return b


def _build_pdf_charts(df: pd.DataFrame, analysis, lang: str = "tr") -> list[tuple[str, str, io.BytesIO]]:
    """(Başlık, Analiz Yorumu, PNG BytesIO) listesi döndürür."""
    is_en = lang == "en"
    _t = lambda s: str(i18n.tr_text(s, lang))
    out: list[tuple[str, str, io.BytesIO]] = []
    sns.set_theme(style="whitegrid", font="DejaVu Sans")

    # 1. Kalite bileşenleri grafiği
    comps = analysis.quality.get("components", {})
    if comps:
        fig, ax = plt.subplots(figsize=(7.0, 2.7))
        raw_keys = list(comps.keys())
        labels = [_t(k) for k in raw_keys]
        vals = [comps[k]["oran"] for k in raw_keys]
        bar_cols = ["#10B981" if v >= 80 else "#F59E0B" if v >= 60 else "#EF4444" for v in vals]
        ax.barh(labels[::-1], vals[::-1], color=bar_cols[::-1], height=0.6)
        ax.set_xlim(0, 108)
        ax.set_xlabel(_t("Başarı Oranı (%)"))
        ax.set_title(_t("Veri Kalitesi Boyut Başarı Oranları"), fontweight="bold", color="#0A1426")
        for idx_b, val_b in enumerate(vals[::-1]):
            lbl_pct = f"{val_b:.0f}%" if is_en else f"%{val_b:.0f}"
            ax.text(min(101, val_b + 1.5), idx_b, lbl_pct, va="center", fontsize=8.5, fontweight="bold")
        weakest = min(comps.items(), key=lambda kv: kv[1]["oran"])
        strongest = max(comps.items(), key=lambda kv: kv[1]["oran"])
        if is_en:
            comment = (
                f"Strongest quality dimension is '{_t(strongest[0])}' ({strongest[1]['oran']:.1f}%), "
                f"while '{_t(weakest[0])}' ({weakest[1]['oran']:.1f}%) needs the most improvement."
            )
        else:
            comment = (
                f"En güçlü kalite boyutu '{strongest[0]}' (%{strongest[1]['oran']:.1f}), "
                f"en çok iyileştirme gerektiren boyut ise '{weakest[0]}' (%{weakest[1]['oran']:.1f}) olarak ölçüldü."
            ).replace(".", ",")
        out.append((_t("Veri Kalitesi Alt Boyut Analizi"), comment, _fig_png(fig)))

    # 2. Eksik veri grafiği
    miss = df.isna().mean().mul(100)
    miss = miss[miss > 0].sort_values(ascending=False).head(12)
    if len(miss):
        fig, ax = plt.subplots(figsize=(7.0, 2.9))
        sns.barplot(x=miss.values, y=miss.index.astype(str), color="#2563EB", ax=ax)
        ax.set_xlabel(_t("Eksik Veri Oranı (%)"))
        ax.set_ylabel("")
        ax.set_title(_t("Sütun Bazında Eksik Veri Dağılımı"), fontweight="bold", color="#0A1426")
        if is_en:
            comment = (
                f"Missing data is most concentrated in column '{miss.index[0]}' ({miss.iloc[0]:.1f}%); "
                f"empty cells were detected across {len(miss)} columns in total."
            )
        else:
            comment = (
                f"Eksik veri en yoğun '{miss.index[0]}' sütununda (%{miss.iloc[0]:.1f}) görülmektedir; "
                f"toplam {len(miss)} sütunda boş hücre saptanmıştır."
            ).replace(".", ",")
        out.append((_t("Eksik Veri Dağılım Grafiği"), comment, _fig_png(fig)))

    # 3. Kategori dağılımı / performans grafiği
    cats = [c for c, t in analysis.types.items() if t.kind == "category" and str(c) != "Kaynak_Sayfa"][:2]
    num = [c for c in numeric_columns(df) if df[c].nunique() > 5 and not str(c).lower().endswith(("id", "no", "kod"))][:10]
    for c in cats:
        vc = df[c].dropna().astype(str).value_counts().head(10)
        if len(vc) >= 2:
            fig, ax = plt.subplots(figsize=(7.0, 2.9))
            sns.barplot(x=vc.values, y=vc.index, color="#06B6D4", ax=ax)
            ax.set_title(f"{c} — {'Category Record Distribution' if is_en else 'Kategori Kayıt Dağılımı'}", fontweight="bold", color="#0A1426")
            ax.set_xlabel(_t("Kayıt Sayısı"))
            ax.set_ylabel("")
            share = vc.iloc[0] / max(1, vc.sum()) * 100
            if is_en:
                comment = f"In '{c}', category '{vc.index[0]}' ranks first with {fmt_int(int(vc.iloc[0]))} records ({share:.1f}% share)."
            else:
                comment = (
                    f"'{c}' alanında '{vc.index[0]}' kategorisi {fmt_int(int(vc.iloc[0]))} kayıt "
                    f"(%{share:.1f} pay) ile ilk sırada yer almaktadır."
                ).replace(".", ",")
            out.append((f"{c} {'Category Distribution' if is_en else 'Kategori Dağılımı'}", comment, _fig_png(fig)))

    # 4. Sayısal histogramlar
    for c in num[:2]:
        s_num = df[c].dropna()
        if len(s_num) >= 5:
            fig, ax = plt.subplots(figsize=(7.0, 2.8))
            sns.histplot(s_num, bins=28, color="#3B82F6", kde=True, ax=ax)
            ax.axvline(float(s_num.median()), color="#06B6D4", linestyle="--", linewidth=1.5, label="Median" if is_en else "Medyan")
            ax.axvline(float(s_num.mean()), color="#F59E0B", linestyle=":", linewidth=1.5, label="Mean" if is_en else "Ortalama")
            ax.legend(fontsize=8)
            ax.set_title(f"{c} — {'Numeric Distribution Histogram' if is_en else 'Sayısal Dağılım Histogramı'}", fontweight="bold", color="#0A1426")
            ax.set_xlabel(str(c))
            skew = float(s_num.skew()) if len(s_num) > 2 else 0.0
            if is_en:
                sh = "right-skewed" if skew > 1 else "left-skewed" if skew < -1 else "balanced"
                comment = f"'{c}' shows a {sh} distribution. Mean: {fmt_num(s_num.mean())}, median: {fmt_num(s_num.median())}, std dev: {fmt_num(s_num.std())}."
            else:
                sh = "sağa çarpık" if skew > 1 else "sola çarpık" if skew < -1 else "dengeli"
                comment = (
                    f"'{c}' dağılımı {sh} yapıdadır. Ortalama {fmt_num(s_num.mean())}, "
                    f"medyan {fmt_num(s_num.median())}, standart sapma {fmt_num(s_num.std())} olarak hesaplanmıştır."
                )
            out.append((f"{c} {'Distribution Analysis' if is_en else 'Dağılım Analizi'}", comment, _fig_png(fig)))

    # 5. Korelasyon matrisi
    if len(num) >= 2:
        corr_df = sample_df(df[num[:10]], 100_000).corr()
        fig, ax = plt.subplots(figsize=(6.6, 4.6))
        sns.heatmap(corr_df, annot=len(corr_df.columns) <= 8, fmt=".2f", cmap="RdBu_r", vmin=-1, vmax=1, ax=ax)
        ax.set_title(_t("Sayısal Değişkenler Korelasyon Matrisi"), fontweight="bold", color="#0A1426")
        if analysis.top_correlations:
            tc = analysis.top_correlations[0]
            if is_en:
                comment = f"Strongest linear correlation is between '{tc['a']}' and '{tc['b']}' (r = {fmt_num(tc['r'])})."
            else:
                comment = f"En belirgin doğrusal ilişki '{tc['a']}' ile '{tc['b']}' arasındadır (r = {fmt_num(tc['r'])}, {tc['güç']} {tc['yön']})."
        else:
            comment = _t("Sayısal değişkenler arasında yüksek düzeyli (|r| ≥ 0,5) doğrusal ilişki gözlenmemiştir.")
        out.append((_t("Korelasyon Matrisi"), comment, _fig_png(fig)))

    return out


def _table(data, widths=None, header: bool = True, font: float = 8.0, lang: str = "tr") -> Table:
    if lang == "en":
        data = [
            [str(i18n.tr_text(cell, lang)) if isinstance(cell, str) else cell for cell in row]
            for row in data
        ]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    st = [
        ("FONTNAME", (0, 0), (-1, -1), _FONT),
        ("FONTSIZE", (0, 0), (-1, -1), font),
        ("GRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
    if len(data) > 1:
        st.append(("ROWBACKGROUNDS", (0, 1 if header else 0), (-1, -1), [colors.white, ROW_ALT]))
    if header:
        st += [
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), _FONT_B),
            ("TOPPADDING", (0, 0), (-1, 0), 6),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
        ]
    t.setStyle(TableStyle(st))
    return t


def export_pdf(
    df: pd.DataFrame,
    analysis,
    source_name: str = "",
    op_log: pd.DataFrame | None = None,
    cleaned_total: int = 0,
    *,
    orig_df: pd.DataFrame | None = None,
    orig_analysis=None,
    error_report=None,
    orig_error_count: int | None = None,
    uploaded_at: str | None = None,
    sheet_name: str | None = None,
    lang: str | None = None,
) -> bytes:
    """12 kurumsal bölümden oluşan profesyonel (Türkçe / İngilizce) PDF analiz raporu üretir."""
    _register_fonts()
    lang = lang or i18n.get_lang()
    is_en = lang == "en"
    _t = lambda s: str(i18n.tr_text(s, lang))

    def _P(txt: str, style):
        return Paragraph(_t(txt) if is_en else txt, style)

    def _T(rows_data, widths=None, header: bool = True, font: float = 8.0):
        return _table(rows_data, widths=widths, header=header, font=font, lang=lang)
    if error_report is None:
        from core.error_detector import detect_errors
        error_report = detect_errors(df, analysis.types)
    if orig_analysis is None and orig_df is not None:
        from core.data_analyzer import analyze as _run_analyze
        orig_analysis = _run_analyze(orig_df)

    ss = getSampleStyleSheet()
    COVER_TAG = ParagraphStyle("COVER_TAG", parent=ss["Normal"], fontName=_FONT_B, fontSize=10, textColor=TURQ, spaceAfter=6)
    COVER_TITLE = ParagraphStyle("COVER_TITLE", parent=ss["Title"], fontName=_FONT_B, fontSize=24, leading=30, textColor=colors.white, alignment=0)
    COVER_SUB = ParagraphStyle("COVER_SUB", parent=ss["Normal"], fontName=_FONT, fontSize=11, leading=15, textColor=colors.HexColor("#CBD5E1"))
    H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontName=_FONT_B, fontSize=13.5, leading=17, textColor=NAVY, spaceBefore=14, spaceAfter=6)
    H3 = ParagraphStyle("H3", parent=ss["Heading3"], fontName=_FONT_B, fontSize=10.5, leading=14, textColor=BLUE, spaceBefore=8, spaceAfter=4)
    N = ParagraphStyle("N", parent=ss["Normal"], fontName=_FONT, fontSize=9, leading=13, textColor=colors.HexColor("#1E293B"))
    S = ParagraphStyle("S", parent=N, fontSize=7.6, leading=10.2)
    COMMENT_ST = ParagraphStyle("COMMENT_ST", parent=N, fontName=_FONT, fontSize=8.5, leading=12, textColor=colors.HexColor("#0F172A"))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.6 * cm,
        rightMargin=1.6 * cm,
        topMargin=1.7 * cm,
        bottomMargin=1.6 * cm,
        title=f"{config.APP_NAME} — {'Data Analysis Report' if is_en else 'Veri Analiz Raporu'}",
        author=config.APP_NAME,
    )
    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")

    def _draw_page(canvas, d):
        canvas.saveState()
        if d.page > 1:
            canvas.setStrokeColor(TURQ)
            canvas.setLineWidth(1.2)
            canvas.line(1.6 * cm, A4[1] - 1.2 * cm, A4[0] - 1.6 * cm, A4[1] - 1.2 * cm)
            canvas.setFont(_FONT_B, 7.5)
            canvas.setFillColor(NAVY)
            hdr_t = f"{config.APP_NAME} • {'Enterprise Data Analysis Report' if is_en else 'Kurumsal Veri Analiz Raporu'}"
            canvas.drawString(1.6 * cm, A4[1] - 1.05 * cm, hdr_t)
            canvas.setFont(_FONT, 7.5)
            canvas.setFillColor(SLATE)
            canvas.drawRightString(A4[0] - 1.6 * cm, A4[1] - 1.05 * cm, str(source_name)[:48])
        canvas.setFont(_FONT, 7.5)
        canvas.setFillColor(SLATE)
        gen_lbl = "Generated" if is_en else "Oluşturma"
        pg_lbl = "Page" if is_en else "Sayfa"
        canvas.drawString(1.6 * cm, 0.95 * cm, f"{config.APP_NAME} v{config.APP_VERSION} • {gen_lbl}: {now_str}")
        canvas.drawRightString(A4[0] - 1.6 * cm, 0.95 * cm, f"{pg_lbl} {d.page}")
        canvas.restoreState()

    ov, q = analysis.overview, analysis.quality
    score = float(q["score"])
    err_total = int(error_report.total_affected)
    sev_counts = error_report.severity_counts
    insights = generate_smart_insights(df, analysis, error_report=error_report, prev_analysis=orig_analysis)

    el = []

    # ===================================================== 1. KAPAK SAYFASI
    cover_banner = Table(
        [[
            _P(f"{config.APP_NAME} • {'ENTERPRISE DATA INTELLIGENCE' if is_en else 'KURUMSAL VERİ ZEKÂSI'}", COVER_TAG),
        ], [
            Paragraph(
                "PROFESSIONAL DATA ANALYSIS<br/>&amp; QUALITY REPORT" if is_en else "PROFESYONEL VERİ ANALİZ<br/>VE KALİTE RAPORU",
                COVER_TITLE,
            ),
        ], [
            Spacer(1, 6),
        ], [
            Paragraph(
                (
                    f"<b>Source File:</b> {_esc(source_name or 'Unspecified')}<br/>"
                    f"<b>Active Worksheet:</b> {_esc(sheet_name or 'Main Table')}<br/>"
                    f"<b>Report Date:</b> {now_str}"
                )
                if is_en
                else (
                    f"<b>Kaynak Dosya:</b> {_esc(source_name or 'Belirtilmedi')}<br/>"
                    f"<b>Aktif Çalışma Sayfası:</b> {_esc(sheet_name or 'Ana Tablo')}<br/>"
                    f"<b>Rapor Tarihi:</b> {now_str}"
                ),
                COVER_SUB,
            ),
        ]],
        colWidths=[17.8 * cm],
    )
    cover_banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NAVY),
        ("LEFTPADDING", (0, 0), (-1, -1), 22),
        ("RIGHTPADDING", (0, 0), (-1, -1), 22),
        ("TOPPADDING", (0, 0), (0, 0), 24),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 24),
        ("LINEBELOW", (0, -1), (-1, -1), 4, TURQ),
    ]))
    el += [Spacer(1, 0.6 * cm), cover_banner, Spacer(1, 0.8 * cm)]

    # Kapak Kalite Kartı
    grade_lbl = _t("Mükemmel" if score >= 90 else "İyi" if score >= 80 else "Orta / İyileştirilebilir" if score >= 65 else "Kritik İnceleme Gerekli")
    score_box = Table(
        [
            [_t("VERİ KALİTE PUANI"), _t("KALİTE NOTU"), _t("TOPLAM KAYIT"), _t("TESPİT EDİLEN HATA")],
            [f"{score:.1f} / 100", f"{q['grade']} ({grade_lbl})", fmt_int(ov["rows"]), fmt_int(err_total)],
        ],
        colWidths=[4.45 * cm] * 4,
    )
    score_box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY_CARD),
        ("TEXTCOLOR", (0, 0), (-1, 0), TURQ),
        ("FONTNAME", (0, 0), (-1, -1), _FONT_B),
        ("FONTSIZE", (0, 0), (-1, 0), 8.5),
        ("FONTSIZE", (0, 1), (-1, 1), 13),
        ("TEXTCOLOR", (0, 1), (-1, 1), NAVY),
        ("BACKGROUND", (0, 1), (-1, 1), ROW_ALT),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("BOX", (0, 0), (-1, -1), 1, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER),
    ]))
    el += [score_box, Spacer(1, 0.7 * cm)]

    # Kapak Yönetici Özeti
    el.append(_P("Yönetici Özeti ve Öne Çıkan Bulgular", H2))
    for ins in insights:
        bullet_prefix = "• "
        el.append(Paragraph(f"{bullet_prefix}{_esc(_t(ins['text']))}", N))
        el.append(Spacer(1, 3))

    el.append(Spacer(1, 0.6 * cm))
    toc_rows = [
        ["Rapor Bölümü", "Kapsam"],
        ["1. Dosya Bilgileri ve KPI Kartları", "Kaynak üst verileri, bellek/boyut yapısı ve 6 temel performans göstergesi"],
        ["2. Veri Kalite Puanı ve Eksik Veri Analizi", "6 kalite bileşeni kırılımı ve sütun bazlı boş hücre analizi"],
        ["3. Otomatik Hata Dedektörü ve Aykırı Değer Analizi", "Kritik/Yüksek/Orta/Düşük hata grupları ve IQR anomali sınırları"],
        ["4. İstatistiksel Analiz ve Korelasyonlar", "Çeyreklikler, ortalama/medyan/çarpıklık ve değişken ilişkileri"],
        ["5. Görsel Analiz Grafikleri ve Yorumları", "Otomatik üretilen grafikler ve veri tabanlı analitik yorumlar"],
        ["6. Temizleme Öncesi/Sonrası Karşılaştırma ve Değerlendirme", "İyileştirme kazanımları, işlem geçmişi ve uzman önerileri"],
    ]
    el.append(_T(toc_rows, [6.3 * cm, 11.5 * cm], font=8))
    el.append(PageBreak())

    # ===================================================== 2. DOSYA BİLGİLERİ & 3. KPI KARTLARI
    el.append(_P("1. Dosya Bilgileri", H2))
    type_summary = ", ".join(f"{k}: {v}" for k, v in ov.get("type_counts", {}).items()) or "-"
    mem_str = f"{ov['memory_mb']:.2f} MB" if is_en else f"{ov['memory_mb']:.2f} MB".replace(".", ",")
    meta_rows = [
        ["Alan", "Değer", "Alan", "Değer"],
        ["Dosya Adı", Paragraph(_esc(source_name or "-"), S), "Yükleme Tarihi", uploaded_at or now_str],
        ["Çalışma Sayfası", Paragraph(_esc(sheet_name or _t("Ana Tablo")), S), "Rapor Üretim Zamanı", now_str],
        ["Satır × Sütun", f"{fmt_int(ov['rows'])} × {fmt_int(ov['cols'])}", "Bellek Kullanımı", mem_str],
        ["Sayısal Sütun Sayısı", str(ov["numeric_cols"]), "Algılanan Tür Dağılımı", Paragraph(_esc(type_summary), S)],
    ]
    el.append(_T(meta_rows, [3.6 * cm, 5.3 * cm, 3.8 * cm, 5.1 * cm], font=8))

    el.append(_P("2. Temel Performans Göstergeleri (KPI Kartları)", H2))
    kpi_tbl = _T(
        [
            ["Toplam Kayıt", "Toplam Sütun", "Eksik Veri Oranı", "Yinelenen Kayıt", "Tespit Edilen Hata", "Veri Kalite Puanı"],
            [
                fmt_int(ov["rows"]),
                fmt_int(ov["cols"]),
                f"{fmt_num(ov['missing_pct'])}%" if is_en else f"%{fmt_num(ov['missing_pct'])}",
                fmt_int(ov["duplicates"]),
                fmt_int(err_total),
                f"{score:.0f}/100 ({q['grade']})",
            ],
        ],
        widths=[2.96 * cm] * 6,
        font=8.5,
    )
    kpi_tbl.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 1), (-1, 1), _FONT_B),
        ("FONTSIZE", (0, 1), (-1, 1), 10.5),
    ]))
    el.append(kpi_tbl)

    # ===================================================== 4. VERİ KALİTE PUANI
    el.append(_P("3. Veri Kalite Puanı ve Alt Bileşenler", H2))
    el.append(Paragraph(
        (
            f"Overall dataset quality score is <b>{score:.1f}/100 (Grade: {q['grade']})</b>. "
            "The score combines completeness, uniqueness, validity, type consistency, outlier density and column naming hygiene."
        )
        if is_en
        else (
            f"Veri setinin genel kalite skoru <b>{score:.1f}/100 (Not: {q['grade']})</b> olarak hesaplanmıştır. "
            "Puan; tamlık, tekillik, geçerlilik, tür tutarlılığı, aykırı değer yoğunluğu ve sütun adı düzeni ağırlıklandırılmasıyla üretilir."
        ),
        N,
    ))
    el.append(Spacer(1, 4))
    comp_rows = [["Kalite Boyutu", "Alınan Puan", "Maksimum Puan", "Başarı Oranı (%)"]]
    for k_c, v_c in q["components"].items():
        sc_str = str(v_c["puan"]) if is_en else str(v_c["puan"]).replace(".", ",")
        rt_str = f"{v_c['oran']:.1f}%" if is_en else f"%{v_c['oran']:.1f}".replace(".", ",")
        comp_rows.append([_t(k_c), sc_str, str(v_c["maks"]), rt_str])
    el.append(_T(comp_rows, [7.8 * cm, 3.2 * cm, 3.3 * cm, 3.5 * cm], font=8.2))

    # ===================================================== 5. EKSİK VERİ ANALİZİ
    el.append(_P("4. Eksik Veri Analizi", H2))
    miss_list = [
        (c, p["eksik"], p["eksik_oran"], p["tür"])
        for c, p in analysis.profiles.items()
        if p["eksik"] > 0
    ]
    miss_list.sort(key=lambda x: -x[2])
    if miss_list:
        m_rows = [["Sütun Adı", "Veri Türü", "Eksik Hücre Sayısı", "Eksik Oranı (%)", "Etki Değerlendirmesi"]]
        for c, m_cnt, m_pct, m_kind in miss_list[:20]:
            impact = "Kritik (Yüksek Kayıp)" if m_pct >= 30 else "Orta (Doldurma Önerilir)" if m_pct >= 5 else "Düşük"
            pct_s = f"{m_pct:.2f}%" if is_en else f"%{m_pct:.2f}".replace(".", ",")
            m_rows.append([Paragraph(_esc(c), S), m_kind, fmt_int(m_cnt), pct_s, _t(impact)])
        el.append(_T(m_rows, [4.5 * cm, 2.5 * cm, 3.2 * cm, 3.0 * cm, 4.6 * cm], font=7.8))
    else:
        el.append(_P("Veri setindeki hiçbir sütunda eksik (boş) hücre bulunmamaktadır (%100 veri tamlığı).", N))

    el.append(PageBreak())

    # ===================================================== 6. HATA ANALİZİ (Hata Dedektörü)
    el.append(_P("5. Otomatik Hata Dedektörü Analizi", H2))
    el.append(Paragraph(
        (
            f"Severity breakdown: <b>Critical: {sev_counts['Kritik']}</b> • <b>High: {sev_counts['Yüksek']}</b> • "
            f"<b>Medium: {sev_counts['Orta']}</b> • <b>Low: {sev_counts['Düşük']}</b> "
            f"({error_report.total_groups} rule groups, {fmt_int(err_total)} affected items in total)."
        )
        if is_en
        else (
            f"Önem dağılımı: <b>Kritik: {sev_counts['Kritik']}</b> • <b>Yüksek: {sev_counts['Yüksek']}</b> • "
            f"<b>Orta: {sev_counts['Orta']}</b> • <b>Düşük: {sev_counts['Düşük']}</b> "
            f"(Toplam {error_report.total_groups} kural grubu, {fmt_int(err_total)} etkilenen öğe)."
        ),
        N,
    ))
    el.append(Spacer(1, 4))
    if error_report.errors:
        e_rows = [["Önem", "Hata Türü", "İlgili Sütun", "Etk.", "Örnek Değerler", "Önerilen Çözüm", "Güven"]]
        for e in error_report.errors[:25]:
            ex_txt = "; ".join(f"{x['mevcut']} → {_t(str(x['önerilen']))}" for x in e.examples[:2])
            e_rows.append([
                _t(e.severity),
                Paragraph(_esc(_t(e.error_type)), S),
                Paragraph(_esc(e.column), S),
                fmt_int(e.affected_count),
                Paragraph(_esc(ex_txt or "-"), S),
                Paragraph(_esc(_t(e.suggested_fix)), S),
                f"{e.confidence}%" if is_en else f"%{e.confidence}",
            ])
        el.append(_T(e_rows, [1.5 * cm, 2.8 * cm, 2.5 * cm, 1.3 * cm, 3.8 * cm, 4.6 * cm, 1.3 * cm], font=7.2))
    else:
        el.append(_P("Hata Dedektörü herhangi bir veri hatası veya iş kuralı ihlali tespit etmedi.", N))

    # ===================================================== 7. AYKIRI DEĞER ANALİZİ
    el.append(_P("6. Aykırı Değer (Outlier) Analizi", H2))
    active_outliers = [(c, o) for c, o in analysis.outliers.items() if o["count"] > 0]
    active_outliers.sort(key=lambda kv: -kv[1]["count"])
    if active_outliers:
        o_rows = [["Sütun", "Aykırı Kayıt", "Aykırı Oranı (%)", "IQR Alt Sınır", "IQR Üst Sınır", "Min", "Maks"]]
        for c, o in active_outliers[:15]:
            pn = analysis.profiles.get(c, {}).get("sayısal", {})
            o_rows.append([
                Paragraph(_esc(c), S),
                fmt_int(o["count"]),
                f"{o['pct']:.2f}%" if is_en else f"%{o['pct']:.2f}".replace(".", ","),
                fmt_num(o["lower"]) if o["lower"] is not None else "-",
                fmt_num(o["upper"]) if o["upper"] is not None else "-",
                fmt_num(pn.get("min", 0)) if pn else "-",
                fmt_num(pn.get("max", 0)) if pn else "-",
            ])
        el.append(_T(o_rows, [3.6 * cm, 2.2 * cm, 2.4 * cm, 2.5 * cm, 2.5 * cm, 2.3 * cm, 2.3 * cm], font=7.6))
    else:
        el.append(_P("Sayısal sütunlarda IQR (1,5×) sınırlarını aşan aykırı değer tespit edilmedi.", N))

    # ===================================================== 8. İSTATİSTİKSEL ANALİZ
    el.append(_P("7. İstatistiksel Analiz", H2))
    stat_rows = [["Sütun", "Tür", "Dolu", "Min", "Q1", "Medyan", "Ortalama", "Q3", "Maks", "Std"]]
    has_num_stats = False
    for c, p in analysis.profiles.items():
        n = p.get("sayısal")
        if n:
            has_num_stats = True
            stat_rows.append([
                Paragraph(_esc(c), S), p["tür"], fmt_int(p["dolu"]),
                fmt_num(n["min"]), fmt_num(n["q1"]), fmt_num(n["medyan"]),
                fmt_num(n["ortalama"]), fmt_num(n["q3"]), fmt_num(n["max"]), fmt_num(n["std"]),
            ])
    if has_num_stats:
        el.append(_T(stat_rows, [3.0 * cm, 1.6 * cm, 1.5 * cm, 1.65 * cm, 1.65 * cm, 1.7 * cm, 1.75 * cm, 1.65 * cm, 1.65 * cm, 1.65 * cm], font=7.0))
    else:
        prof_rows = [["Sütun", "Algılanan Tür", "Dolu Kayıt", "Eksik (%)", "Benzersiz Değer", "En Sık Değer"]]
        for c, p in list(analysis.profiles.items())[:25]:
            top_v = p["en_sık"][0]["değer"] if p.get("en_sık") else "-"
            prof_rows.append([Paragraph(_esc(c), S), p["tür"], fmt_int(p["dolu"]), f"{p['eksik_oran']:.1f}%" if is_en else f"%{p['eksik_oran']:.1f}", fmt_int(p["benzersiz"]), Paragraph(_esc(top_v), S)])
        el.append(_T(prof_rows, [3.8 * cm, 2.3 * cm, 2.3 * cm, 2.0 * cm, 2.6 * cm, 4.8 * cm], font=7.5))

    if analysis.top_correlations:
        el.append(_P("Öne Çıkan Değişken Korelasyonları", H3))
        c_rows = [["Değişken A", "Değişken B", "Pearson r", "İlişki Gücü ve Yönü"]]
        for tc in analysis.top_correlations[:8]:
            rel_txt = f"{_t(tc['güç'])} {'positive' if tc['yön'] == 'pozitif' else 'negative'}" if is_en else f"{tc['güç']} {tc['yön']}"
            c_rows.append([Paragraph(_esc(tc["a"]), S), Paragraph(_esc(tc["b"]), S), fmt_num(tc["r"]), rel_txt])
        el.append(_T(c_rows, [5.2 * cm, 5.2 * cm, 2.6 * cm, 4.8 * cm], font=7.8))

    # ===================================================== 9. GRAFİKLER & 10. GRAFİK YORUMLARI
    charts = _build_pdf_charts(df, analysis, lang=lang)
    if charts:
        el.append(PageBreak())
        el.append(_P("8. Görsel Analiz Grafikleri ve Analitik Yorumlar", H2))
        for ch_title, ch_comment, img_buf in charts:
            img_h = 9.5 * cm if ("Korelasyon" in ch_title or "Correlation" in ch_title) else 6.4 * cm
            c_lbl = "Chart Commentary:" if is_en else "Grafik Yorumu:"
            comment_box = Table(
                [[Paragraph(f"<b>{c_lbl}</b> {_esc(ch_comment)}", COMMENT_ST)]],
                colWidths=[16.8 * cm],
            )
            comment_box.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), ROW_ALT),
                ("LINEBEFORE", (0, 0), (0, -1), 3, TURQ),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))
            block = KeepTogether([
                Paragraph(_esc(ch_title), H3),
                Image(img_buf, width=16.5 * cm, height=img_h, kind="proportional"),
                Spacer(1, 3),
                comment_box,
                Spacer(1, 10),
            ])
            el.append(block)

    # ===================================================== 11. TEMİZLEME ÖNCESİ VE SONRASI KARŞILAŞTIRMA
    el.append(PageBreak())
    el.append(_P("9. Temizleme Öncesi ve Sonrası Karşılaştırma", H2))
    base_an = orig_analysis or analysis
    bo = base_an.overview
    bq = base_an.quality
    b_err = orig_error_count if orig_error_count is not None else (
        err_total if orig_analysis is None else int(
            len(base_an.invalid_cells) + len(base_an.integrity) + len(base_an.bad_names) + sum(o["count"] for o in base_an.outliers.values())
        )
    )
    cmp_rows = [
        ["Metrik", "Temizleme Öncesi (İlk Durum)", "Temizleme Sonrası (Güncel)", "Net Değişim / Kazanım"],
        ["Toplam Kayıt Sayısı", fmt_int(bo["rows"]), fmt_int(ov["rows"]), f"{ov['rows'] - bo['rows']:+d} {'rows' if is_en else 'kayıt'}"],
        ["Toplam Sütun Sayısı", fmt_int(bo["cols"]), fmt_int(ov["cols"]), f"{ov['cols'] - bo['cols']:+d} {'cols' if is_en else 'sütun'}"],
        ["Eksik Hücre Sayısı", fmt_int(bo["missing_cells"]), fmt_int(ov["missing_cells"]), f"{ov['missing_cells'] - bo['missing_cells']:+d} {'cells' if is_en else 'hücre'}"],
        [
            "Eksik Veri Oranı",
            f"{fmt_num(bo['missing_pct'])}%" if is_en else f"%{fmt_num(bo['missing_pct'])}",
            f"{fmt_num(ov['missing_pct'])}%" if is_en else f"%{fmt_num(ov['missing_pct'])}",
            f"{ov['missing_pct'] - bo['missing_pct']:+.2f} pts" if is_en else f"{ov['missing_pct'] - bo['missing_pct']:+.2f} puan".replace(".", ","),
        ],
        ["Yinelenen Kayıt Sayısı", fmt_int(bo["duplicates"]), fmt_int(ov["duplicates"]), f"{ov['duplicates'] - bo['duplicates']:+d} {'rows' if is_en else 'kayıt'}"],
        ["Tespit Edilen Hata / Sorun", fmt_int(b_err), fmt_int(err_total), f"{err_total - b_err:+d} {'items' if is_en else 'öğe'}"],
        [
            "Veri Kalite Puanı",
            f"{bq['score']:.1f} / 100 ({bq['grade']})",
            f"{score:.1f} / 100 ({q['grade']})",
            f"{score - bq['score']:+.1f} pts" if is_en else f"{score - bq['score']:+.1f} puan".replace(".", ","),
        ],
        ["Toplam Temizlenen / Düzeltilen Öğe", "0", fmt_int(cleaned_total), f"{fmt_int(cleaned_total)} {'cleaned items' if is_en else 'işlem etkisi'}"],
    ]
    el.append(_T(cmp_rows, [5.4 * cm, 4.1 * cm, 4.1 * cm, 4.2 * cm], font=8.0))

    if op_log is not None and len(op_log):
        el.append(_P("Uygulanan İşlem Geçmişi Özeti", H3))
        log_rows = [["Zaman", "İşlem", "Sütun", "Açıklama", "Etkilenen"]]
        for r in op_log.head(80).itertuples(index=False):
            log_rows.append([
                str(r[0])[-8:],
                Paragraph(_esc(_t(str(r[2] if len(r) > 2 else r[1]))), S),
                Paragraph(_esc(str(r[3] if len(r) > 3 else "")), S),
                Paragraph(_esc(_t(str(r[4] if len(r) > 4 else ""))), S),
                str(r[5] if len(r) > 5 else 0),
            ])
        el.append(_T(log_rows, [1.8 * cm, 3.0 * cm, 2.8 * cm, 8.6 * cm, 1.6 * cm], font=7.2))

    # ===================================================== 12. GENEL DEĞERLENDİRME
    el.append(_P("10. Genel Değerlendirme ve Uzman Önerileri", H2))
    if is_en:
        if score >= 85 and sev_counts["Kritik"] == 0:
            eval_text = (
                f"With a quality score of <b>{score:.1f}/100 ({q['grade']})</b>, this dataset offers "
                "<b>high reliability</b> for enterprise reporting, BI modeling and decision-support workflows."
            )
        elif score >= 65:
            eval_text = (
                f"This dataset holds a quality score of <b>{score:.1f}/100 ({q['grade']})</b>. While analysis results capture general trends, "
                "resolving the high/medium-priority issues and missing fields listed in this report will further improve accuracy."
            )
        else:
            eval_text = (
                f"With a quality score of <b>{score:.1f}/100 ({q['grade']})</b>, this dataset carries <b>critical data quality risks</b>. "
                "Completing Error Detector and Auto Cleaning steps before financial or operational decision-making is strongly recommended."
            )
    else:
        if score >= 85 and sev_counts["Kritik"] == 0:
            eval_text = (
                f"Veri seti <b>{score:.1f}/100 ({q['grade']})</b> kalite skoru ile kurumsal raporlama, iş zekâsı modellemesi "
                "ve karar destek süreçleri için <b>yüksek güvenilirlik</b> düzeyindedir."
            )
        elif score >= 65:
            eval_text = (
                f"Veri seti <b>{score:.1f}/100 ({q['grade']})</b> kalite skoruna sahiptir. Analiz sonuçları genel eğilimleri yansıtmakla birlikte, "
                "raporda listelenen yüksek/orta öncelikli veri hatalarının ve eksik alanların giderilmesi doğruluğu artıracaktır."
            )
        else:
            eval_text = (
                f"Veri seti <b>{score:.1f}/100 ({q['grade']})</b> kalite skoru ile <b>kritik düzeyde veri kalitesi riski</b> taşımaktadır. "
                "Finansal veya operasyonel karar alma öncesinde Hata Dedektörü ve Otomatik Temizleme adımlarının tamamlanması önemle tavsiye edilir."
            )
    el.append(Paragraph(eval_text, N))
    el.append(Spacer(1, 6))

    recs = []
    if sev_counts["Kritik"] > 0 or sev_counts["Yüksek"] > 0:
        recs.append(
            f"Review and fix the {sev_counts['Kritik']} critical and {sev_counts['Yüksek']} high-priority rule violations in Error Detector."
            if is_en
            else f"Hata Dedektörü'nde tespit edilen {sev_counts['Kritik']} kritik ve {sev_counts['Yüksek']} yüksek öncelikli kural ihlalini satır bazında inceleyip düzeltin."
        )
    if ov["missing_pct"] >= 5:
        recs.append(_t("Eksik veri oranı yüksek sütunlarda veri toplama doğrulama kurallarını (zorunlu alan kontrolü) sıkılaştırın."))
    if ov["duplicates"] > 0:
        recs.append(
            f"Deduplicate the {fmt_int(ov['duplicates'])} repeated rows with user approval to avoid double counting in totals."
            if is_en
            else f"Tablodaki {fmt_int(ov['duplicates'])} yinelenen kaydı kullanıcı onayıyla tekilleştirerek toplamlarda çift sayım riskini önleyin."
        )
    if active_outliers:
        recs.append(
            f"Track median-based KPIs rather than means on numeric columns containing outliers such as '{active_outliers[0][0]}'."
            if is_en
            else f"'{active_outliers[0][0]}' başta olmak üzere aykırı değer barındıran sayısal sütunlarda ortalama yerine medyan bazlı KPI takibi yapın."
        )
    if not recs:
        recs.append(_t("Mevcut veri kalitesi standartlarını korumak için periyodik veri yüklemelerinde aynı doğrulama kurallarını sürdürün."))

    rec_lbl = "Recommendation" if is_en else "Öneri"
    for idx_r, r_txt in enumerate(recs, 1):
        el.append(Paragraph(f"<b>{rec_lbl} {idx_r}:</b> {_esc(r_txt)}", N))
        el.append(Spacer(1, 3))

    doc.build(el, onFirstPage=_draw_page, onLaterPages=_draw_page)
    return buf.getvalue()
