"""Raporlama sayfası (Phase 2 — Bölüm 3):
Tek tuşla müşteriye doğrudan teslim edilebilir Profesyonel PDF Analiz Raporu,
İnteraktif HTML Dashboard, Temizlenmiş Excel, Veri Kalite Raporu, İşlem Geçmişi ve ZIP Paketi.
"""
from __future__ import annotations

import io
import zipfile
from datetime import datetime

import pandas as pd
import streamlit as st

import config
from exporters.csv_exporter import to_csv_bytes
from exporters.excel_exporter import export_excel, quality_frames
from exporters.html_exporter import dashboard_to_html
from exporters.pdf_exporter import export_pdf
from ui.common import kpi_cards, page_header, progress_ctx, require_data
from ui.settings import get_setting
from ui.state import (
    active_key,
    get_analysis,
    get_error_report,
    get_original_analysis,
    get_original_error_report,
    ws,
)
from utils import history, i18n
from utils.helpers import fmt_int, fmt_num
from utils.validators import safe_filename

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def build_all(key: str, cb=None) -> dict[str, tuple[bytes, str, str]]:
    """Tek tuşla tüm profesyonel rapor paketini üretir: {anahtar: (bayt, dosya_adı, mime)}."""
    from ui.dashboard import get_dashboard

    w = ws()
    df = w.tables[key]
    src = w.sources.get(key, {})
    an = get_analysis(key)
    err_rep = get_error_report(key)
    orig_df = w.originals.get(key)
    orig_an = get_original_analysis(key)
    orig_err = get_original_error_report(key)

    lang = i18n.get_lang()
    is_en = lang == "en"
    base = safe_filename(
        str(src.get("file", key)).rsplit(".", 1)[0] + "_" + str(src.get("sheet", ""))
    )[:60].strip("_ ") or ("report" if is_en else "rapor")
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    log_df = w.logs[key].to_dataframe()
    out: dict[str, tuple[bytes, str, str]] = {}

    sfx = (
        {"pdf": "analysis_report", "html": "interactive_dashboard", "xlsx": "clean_data", "quality": "data_quality_report", "ops": "operation_history", "csv": "clean_data"}
        if is_en
        else {"pdf": "analiz_raporu", "html": "interaktif_dashboard", "xlsx": "temiz_veri", "quality": "veri_kalite_raporu", "ops": "islem_gecmisi", "csv": "temiz_veri"}
    )

    steps = [
        ("Profesyonel PDF analiz raporu hazırlanıyor...", "pdf"),
        ("İnteraktif SaaS HTML dashboard hazırlanıyor...", "html"),
        ("Biçimlendirilmiş temiz Excel dosyası hazırlanıyor...", "xlsx"),
        ("Veri kalite raporu hazırlanıyor...", "quality"),
        ("İşlem geçmişi raporu hazırlanıyor...", "ops"),
        ("Güvenli CSV çıktısı hazırlanıyor...", "csv"),
    ]

    for i, (msg, what) in enumerate(steps):
        if cb:
            cb(i / len(steps), msg)
        if what == "pdf":
            pdf_bytes = export_pdf(
                df,
                an,
                src.get("file", key),
                op_log=log_df,
                cleaned_total=w.cleaned_totals.get(key, 0),
                orig_df=orig_df,
                orig_analysis=orig_an,
                error_report=err_rep,
                orig_error_count=orig_err.total_affected if orig_err else None,
                uploaded_at=src.get("uploaded_at"),
                sheet_name=src.get("sheet"),
            )
            out["pdf"] = (pdf_bytes, f"{base}_{sfx['pdf']}_{stamp}.pdf", "application/pdf")

        elif what == "html":
            d = get_dashboard(key)
            html_bytes = dashboard_to_html(
                d,
                src.get("file", key),
                error_report=err_rep,
                analysis=an,
            ).encode("utf-8")
            out["html"] = (html_bytes, f"{base}_{sfx['html']}_{stamp}.html", "text/html")

        elif what == "xlsx":
            xlsx_bytes = export_excel(df, an, log_df, w.removed[key], w.lost[key])
            out["xlsx"] = (xlsx_bytes, f"{base}_{sfx['xlsx']}_{stamp}.xlsx", XLSX)

        elif what == "quality":
            qf = quality_frames(an, df)
            err_df = err_rep.to_dataframe()
            extra_q = {**qf, "Hata Dedektörü": err_df if not err_df.empty else pd.DataFrame({"Bilgi": ["Hata tespit edilmedi"]})}
            summary_sheet = qf.get("Kalite Puanı", qf.get("Özet", pd.DataFrame({"Bilgi": ["Kalite Özeti"]})))
            extra_rest = {k: v for k, v in extra_q.items() if k not in ("Kalite Puanı", "Özet")}
            q_bytes = export_excel(summary_sheet, sheet_name="Quality Score" if is_en else "Kalite Puanı", extra_sheets=extra_rest)
            out["quality"] = (q_bytes, f"{base}_{sfx['quality']}_{stamp}.xlsx", XLSX)

        elif what == "ops":
            no_op_msg = "No cleaning/editing operation has been applied to this table yet." if is_en else "Bu tabloda henüz temizleme/düzenleme işlemi uygulanmadı."
            ops_frame = log_df if len(log_df) else pd.DataFrame({"Info" if is_en else "Bilgi": [no_op_msg]})
            ops_bytes = export_excel(ops_frame, sheet_name="Operation History" if is_en else "İşlem Geçmişi")
            out["ops"] = (ops_bytes, f"{base}_{sfx['ops']}_{stamp}.xlsx", XLSX)

        elif what == "csv":
            data, changed = to_csv_bytes(df, get_setting("csv_sep"), get_setting("csv_encoding"), get_setting("csv_decimal"))
            out["csv"] = (data, f"{base}_{sfx['csv']}_{stamp}.csv", "text/csv")
            out["_csv_changed"] = (b"", str(changed), "")

    if cb:
        cb(1.0, "Tüm profesyonel rapor paketi hazır!")

    for k, (data, name, _m) in out.items():
        if not k.startswith("_") and data:
            (config.EXPORTS_DIR / name).write_bytes(data)
    return out


def build_zip_bytes(res: dict[str, tuple[bytes, str, str]]) -> bytes:
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, (data, name, _m) in res.items():
            if not k.startswith("_") and data:
                z.writestr(name, data)
    return zbuf.getvalue()


def render() -> None:
    page_header(
        "Profesyonel Raporlama Merkezi",
        "Tek tuşla müşteriye doğrudan teslim edilebilir 12 bölümlü PDF analiz raporu, interaktif BI HTML dashboard, temiz Excel, kalite raporu ve işlem geçmişi üretin.",
    )
    if require_data() is None:
        return

    w = ws()
    key = active_key()
    df = w.tables[key]
    ver = w.versions.get(key, 0)
    an = get_analysis(key)
    orig_an = get_original_analysis(key)
    err_rep = get_error_report(key)
    orig_err = get_original_error_report(key)

    # Üst Önce/Sonra Özet Kartları
    kpi_cards([
        {
            "label": "Mevcut Kalite Puanı",
            "value": f"{fmt_num(an.quality['score'], 1)}/100",
            "sub": f"İlk yükleme: {fmt_num(orig_an.quality['score'], 1)}/100",
            "tone": "good" if an.quality["score"] >= 80 else "warn",
            "svg": "shield",
            "progress": an.quality["score"],
        },
        {
            "label": "Aktif Kayıt × Sütun",
            "value": f"{fmt_int(len(df))} × {df.shape[1]}",
            "sub": f"İlk yükleme: {fmt_int(orig_an.overview['rows'])} × {orig_an.overview['cols']}",
            "tone": "blue",
            "svg": "database",
            "progress": 100.0,
        },
        {
            "label": "Kalan Açık Hata",
            "value": fmt_int(err_rep.total_affected),
            "sub": f"İlk yükleme: {fmt_int(orig_err.total_affected)}",
            "tone": "good" if err_rep.total_affected == 0 else "warn",
            "svg": "alert",
            "progress": 100.0 if err_rep.total_affected == 0 else 50.0,
        },
        {
            "label": "Uygulanan İşlem Adımı",
            "value": fmt_int(len(w.logs[key].entries)),
            "sub": f"{fmt_int(w.cleaned_totals.get(key, 0))} temizlenen öğe",
            "tone": "cyan",
            "svg": "columns",
            "progress": 100.0,
        },
    ])

    st.markdown(
        '<div class="card">'
        '<h4>📦 Müşteri Teslimat Paketi İçeriği</h4>'
        '<p><b>1) Profesyonel PDF Analiz Raporu:</b> Kapak sayfası, dosya bilgileri, KPI kartları, veri kalite puanı, eksik veri analizi, '
        'hata dedektörü analizi, aykırı değer analizi, istatistiksel analiz, yüksek çözünürlüklü grafikler ve yorumları, '
        'temizleme öncesi/sonrası karşılaştırma ve genel değerlendirme.<br/>'
        '<b>2) İnteraktif HTML Dashboard • 3) Biçimli Temiz Excel • 4) Veri Kalite Raporu • 5) İşlem Geçmişi • 6) Güvenli CSV</b></p>'
        '</div>',
        unsafe_allow_html=True,
    )

    auto_trigger = bool(st.session_state.pop("auto_build_report", False))
    clicked = st.button("🚀 Profesyonel Rapor Oluştur", type="primary", width="stretch", key="btn_pro_report")

    if clicked or auto_trigger:
        bar, cb = progress_ctx("Profesyonel rapor paketi hazırlanıyor...")
        try:
            res = build_all(key, cb)
            st.session_state["reports"] = (key, ver, res)
            history.record(
                "Profesyonel rapor oluşturuldu",
                w.sources[key].get("file", key),
                "PDF Analiz Raporu, İnteraktif HTML Dashboard, Temiz Excel, Kalite Raporu, İşlem Geçmişi, CSV",
                len(df),
                len(df),
            )
        except Exception as e:
            st.error(f"Rapor paketi oluşturulurken hata oluştu: {type(e).__name__}: {str(e)[:220]}")
        finally:
            bar.empty()

    stored = st.session_state.get("reports")
    if not stored or stored[0] != key:
        return

    if stored[1] != ver:
        st.warning("⚠️ Tablo rapor oluşturulduktan sonra güncellendi. En güncel veriler için **Profesyonel Rapor Oluştur** butonuna tekrar tıklayın.")

    res = stored[2]
    zip_payload = build_zip_bytes(res)
    base_zip = safe_filename(str(w.sources[key].get("file", "excel_master_pro")).rsplit(".", 1)[0])[:45] or "excel_master_pro"
    zip_fname = f"{base_zip}_professional_report_pack.zip" if i18n.get_lang() == "en" else f"{base_zip}_profesyonel_rapor_paketi.zip"

    st.success(f"✅ Tüm profesyonel raporlar hazırlandı ve `{config.EXPORTS_DIR}` klasörüne de yedeklendi.")
    st.download_button(
        f"📦 Tüm Raporları Tek ZIP Dosyasında İndir ({len(zip_payload) / 1024:.0f} KB)",
        zip_payload,
        zip_fname,
        "application/zip",
        type="primary",
        width="stretch",
        key="dl_all_zip",
    )

    st.write("")
    items = [
        ("pdf", "📕 Profesyonel PDF Analiz Raporu", "12 kurumsal bölüm, kapak, grafikler, önce/sonra ve değerlendirme"),
        ("html", "🌐 İnteraktif HTML Dashboard", "Çevrimdışı çalışan modern SaaS BI görsel analiz paneli"),
        ("xlsx", "📗 Temizlenmiş Excel Dosyası", "Koşullu biçimli veri + kalite özeti + günlük + karantina sayfaları"),
        ("quality", "🏅 Veri Kalite Raporu", "6 kalite bileşeni, sütun sağlığı, hata dedektörü ve bütünlük tabloları"),
        ("ops", "🧾 İşlem Geçmişi", "Uygulanan tüm temizleme ve dönüştürme adımlarının denetim kaydı"),
        ("csv", "📄 Güvenli CSV Çıktısı", "Formül enjeksiyonuna karşı korumalı evrensel veri çıktısı"),
    ]
    cols = st.columns(3)
    for i, (k, title, desc) in enumerate(items):
        data, name, mime = res[k]
        with cols[i % 3]:
            st.markdown(f'<div class="card"><h4>{title}</h4><p>{desc}</p></div>', unsafe_allow_html=True)
            st.download_button(
                f"📥 İndir ({max(1, len(data) // 1024)} KB)",
                data,
                name,
                mime,
                key=f"dl_{k}_{key}",
                width="stretch",
            )

    if int(res["_csv_changed"][1]):
        st.info(f"🛡️ CSV güvenliği: formül enjeksiyonu riski taşıyan {res['_csv_changed'][1]} hücrenin başına `'` eklendi.")
