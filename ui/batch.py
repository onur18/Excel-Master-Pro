"""Toplu İşlem sayfası (Phase 2 — Bölüm 4):
MOD 1: Çoklu Excel dosyalarını hata izolasyonuyla ayrı ayrı temizle ve raporla.
MOD 2: Farklı adlandırılmış eşdeğer sütunları akıllı eşleştirme ve kullanıcı onayıyla ortak tabloda birleştir.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

import config
from core.batch_processor import (
    BatchInspection,
    BatchResult,
    inspect_batch_files,
    run_batch_mode1,
    run_batch_mode2,
)
from exporters.excel_exporter import export_excel
from ui.common import kpi_cards, navigate_to, page_header, progress_ctx, show_df
from ui.state import session_dir, ws
from utils import history
from utils.helpers import fmt_int
from utils.validators import safe_filename


def _prepare_sample_batch_files() -> None:
    """Farklı sütun isimlerine sahip 3 örnek şube Excel dosyası üretir (müşteri_adı / müşteri adı / Customer Name)."""
    bdir = session_dir() / "sample_batch"
    bdir.mkdir(parents=True, exist_ok=True)

    df1 = pd.DataFrame({
        "müşteri_adı": ["  Ayşe Yılmaz ", "Mehmet Kaya", "Zeynep Demir", "Ayşe Yılmaz"],
        "e_posta": ["AYSE@ornek.com", "mehmet@firma.com.tr", "hatali_mail", "ayse@ornek.com"],
        "tarih": ["12.03.2025", "15/03/2025", "2025-03-18", "12.03.2025"],
        "kategori": ["Elektronik", "elektronik ", "Ev & Yaşam", "Elektronik"],
        "adet": [2, 5, 1, 2],
        "birim_fiyat": ["1.250,00 TL", "450,50 TL", "980,00 TL", "1.250,00 TL"],
    })
    df2 = pd.DataFrame({
        "müşteri adı": ["Caner Aydın", "Elif Şahin", "Burak Çelik"],
        "Email": ["caner@kurum.com", "elif@sirket.org", "burak@test.net"],
        "Sipariş Tarihi": ["20.03.2025", "22.03.2025", "25.03.2025"],
        "Ürün Kategorisi": ["Giyim", "Elektronik", "Kırtasiye"],
        "Miktar": [3, 1, 10],
        "Fiyat": [600.0, 2400.0, 85.0],
    })
    df3 = pd.DataFrame({
        "Customer Name": ["Selin Arslan", "Murat Koç", "Deniz Özkan"],
        "Customer Email": ["selin@global.com", "murat@global.com", "deniz@global.com"],
        "Order Date": ["2025-03-27", "2025-03-28", "2025-03-29"],
        "Category": ["Ev & Yaşam", "Elektronik", "Giyim"],
        "Quantity": [4, 2, 6],
        "Unit Price": [720.0, 3150.0, 490.0],
    })

    entries: list[tuple[Path, str]] = []
    for fname, frame in [
        ("istanbul_sube_satis.xlsx", df1),
        ("ankara_sube_satis.xlsx", df2),
        ("global_branch_sales.xlsx", df3),
    ]:
        p = bdir / fname
        p.write_bytes(export_excel(frame, sheet_name="Veri"))
        entries.append((p, fname))

    st.session_state["batch_demo_entries"] = entries
    st.session_state.pop("batch_inspection_cache", None)
    st.session_state.pop("batch_last_result", None)


def _render_batch_summary(res: BatchResult) -> None:
    st.markdown(
        '<div class="section-hdr"><h3>📊 Toplu İşlem Sonuç Özeti</h3>'
        '<span>Hata izolasyonlu çoklu dosya işleme raporu</span></div>',
        unsafe_allow_html=True,
    )
    kpi_cards([
        {
            "label": "Toplam Dosya",
            "value": fmt_int(res.total_files),
            "sub": "Yüklenen paket",
            "tone": "blue",
            "svg": "database",
            "progress": 100.0,
        },
        {
            "label": "Başarılı Dosya",
            "value": fmt_int(res.succeeded_files),
            "sub": "Tamamlanan",
            "tone": "good" if res.succeeded_files > 0 else "bad",
            "svg": "shield",
            "progress": res.succeeded_files / max(1, res.total_files) * 100.0,
        },
        {
            "label": "Hatalı Dosya",
            "value": fmt_int(res.failed_files),
            "sub": "İzole edildi" if res.failed_files else "Hata yok",
            "tone": "warn" if res.failed_files else "good",
            "svg": "alert",
            "progress": 100.0 if res.failed_files == 0 else 40.0,
        },
        {
            "label": "Toplam Kayıt",
            "value": fmt_int(res.total_rows),
            "sub": "İşlenen satır",
            "tone": "cyan",
            "svg": "database",
            "progress": 100.0,
        },
        {
            "label": "Temizlenen Kayıt",
            "value": fmt_int(res.cleaned_records),
            "sub": "Düzeltilen öğe",
            "tone": "good",
            "svg": "shield",
            "progress": 85.0,
        },
        {
            "label": "Tespit Edilen Hata",
            "value": fmt_int(res.detected_errors),
            "sub": "Başlangıç taraması",
            "tone": "warn" if res.detected_errors else "good",
            "svg": "alert",
            "progress": 70.0,
        },
        {
            "label": "İşlem Süresi",
            "value": f"{res.elapsed_seconds:.2f} sn".replace(".", ","),
            "sub": "Toplam süre",
            "tone": "blue",
            "svg": "columns",
            "progress": 100.0,
        },
    ])

    if res.failed_files > 0:
        st.warning(
            f"⚠️ **{res.failed_files} dosyada** okuma/biçim hatası oluştu; hata izolasyonu devreye girdi ve "
            f"kalan **{res.succeeded_files} dosya** kesintisiz işlendi."
        )

    summ_df = res.summary_dataframe()
    if not summ_df.empty:
        st.dataframe(summ_df, width="stretch", hide_index=True)

    if res.merged_df is not None:
        with st.expander(f"🔗 Birleştirilmiş Ortak Tablo Önizlemesi ({fmt_int(len(res.merged_df))} satır × {res.merged_df.shape[1]} sütun)", expanded=True):
            show_df(res.merged_df, height=300)

            def _open_merged_in_workspace(mdf=res.merged_df):
                w = ws()
                tkey = "Toplu Birleşim › Birleşik_Veri"
                idx = 2
                while tkey in w.tables:
                    tkey = f"Toplu Birleşim ({idx}) › Birleşik_Veri"
                    idx += 1
                w.add(tkey, mdf.copy(), {
                    "file": "Toplu_Birlestirilmis.xlsx",
                    "sheet": "Birleşik_Veri",
                    "method": "Toplu İşlem MOD 2",
                    "warnings": [],
                    "backup": "",
                })
                w.logs[tkey].add("toplu_birleştir", "", f"{len(mdf)} satır ortak tabloda birleştirildi", len(mdf), "toplu_işlem")
                st.session_state["nav_page"] = "Genel Bakış"

            st.button(
                "📂 Birleştirilmiş Tabloyu Aktif Çalışma Alanında Aç ve Dashboard'da İncele",
                key="batch_open_merged_ws",
                on_click=_open_merged_in_workspace,
            )

    if res.artifacts:
        zip_bytes = res.build_zip()
        zip_name = "toplu_islem_ayri_raporlar.zip" if res.mode == "mode1" else "toplu_islem_birlesik_rapor.zip"
        st.download_button(
            f"📦 Tüm Toplu İşlem Çıktılarını Tek ZIP Dosyasında İndir ({len(zip_bytes) / 1024:.0f} KB)",
            zip_bytes,
            zip_name,
            "application/zip",
            type="primary",
            width="stretch",
            key="batch_zip_dl",
        )


def render() -> None:
    page_header(
        "Çoklu Excel Toplu İşleme",
        "Birden fazla Excel/CSV dosyasını aynı anda temizleyip raporlayın (MOD 1) veya farklı adlandırılmış sütunları akıllı eşleştirmeyle tek tabloda birleştirin (MOD 2).",
    )

    exts = sorted(e.lstrip(".") for e in config.SUPPORTED_EXTENSIONS)
    c_up, c_sample = st.columns([2.2, 1.0])
    with c_up:
        uploaded = st.file_uploader(
            "Toplu işlenecek dosyaları seçin (birden fazla dosya yükleyebilirsiniz)",
            type=exts,
            accept_multiple_files=True,
            key="batch_multi_uploader",
        )
    with c_sample:
        st.markdown(
            '<div class="card" style="padding:13px 16px"><h4>🧪 Hızlı Çoklu Dosya Testi</h4>'
            '<p>Farklı sütun adlarına (müşteri_adı / müşteri adı / Customer Name) sahip 3 örnek şube dosyasını hazırlar.</p></div>',
            unsafe_allow_html=True,
        )
        st.button(
            "🧪 3 Örnek Şube Dosyasını Hazırla",
            on_click=_prepare_sample_batch_files,
            width="stretch",
            key="batch_prep_demo_btn",
        )

    file_entries: list[tuple[Path, str]] = []
    if uploaded:
        bdir = session_dir() / "batch_uploads"
        bdir.mkdir(parents=True, exist_ok=True)
        for idx, f in enumerate(uploaded):
            p = bdir / f"{idx}_{safe_filename(f.name)}"
            p.write_bytes(f.getbuffer())
            file_entries.append((p, f.name))
    elif "batch_demo_entries" in st.session_state:
        file_entries = [
            (p, name) for p, name in st.session_state["batch_demo_entries"] if Path(p).exists()
        ]

    if not file_entries:
        st.info("📂 Başlamak için yukarıdan birden fazla Excel/CSV dosyası yükleyin veya **3 Örnek Şube Dosyasını Hazırla** butonuna tıklayın.")
        return

    st.caption(f"📦 Seçili dosya sayısı: **{len(file_entries)}** — " + ", ".join(name for _, name in file_entries[:8]))

    mode = st.radio(
        "Çalışma Modu Seçin",
        [
            "MOD 1 — Dosyaları ayrı ayrı temizle ve her dosya için ayrı rapor üret",
            "MOD 2 — Dosyaları analiz et, sütunları akıllı eşleştir ve ortak bir Excel tablosunda birleştir",
        ],
        key="batch_mode_radio",
    )

    opt1, opt2 = st.columns(2)
    confirm_dest = opt1.checkbox(
        "Yinelenen satır kaldırma gibi veri silen güvenli işlemleri de uygula (onaylıyorum)",
        value=False,
        key="batch_conf_dest",
    )
    inc_pdf = opt2.checkbox(
        "Her çıktı için Profesyonel PDF Analiz Raporu da üret",
        value=True,
        key="batch_inc_pdf",
    )

    # ================================================================= MOD 1
    if mode.startswith("MOD 1"):
        if st.button("▶️ Toplu Temizleme ve Raporlamayı Başlat (MOD 1)", type="primary", key="run_batch_m1"):
            bar, cb = progress_ctx("Dosyalar ayrı ayrı temizleniyor ve raporlanıyor...")
            try:
                res = run_batch_mode1(
                    file_entries,
                    confirm_destructive=confirm_dest,
                    include_pdf=inc_pdf,
                    progress=cb,
                )
                st.session_state["batch_last_result"] = res
                history.record(
                    "Toplu İşlem (MOD 1)",
                    f"{res.total_files} dosya",
                    f"{res.succeeded_files} başarılı, {res.failed_files} hatalı, {res.total_rows} kayıt",
                    res.total_rows,
                    res.total_rows,
                )
            finally:
                bar.empty()

    # ================================================================= MOD 2
    else:
        sig = tuple((str(p), n, Path(p).stat().st_size if Path(p).exists() else 0) for p, n in file_entries)
        cached_insp = st.session_state.get("batch_inspection_cache")
        if not cached_insp or cached_insp[0] != sig:
            bar, cb = progress_ctx("Dosyalar okunuyor ve sütun eşleştirmeleri analiz ediliyor...")
            insp: BatchInspection = inspect_batch_files(file_entries, progress=cb)
            bar.empty()
            st.session_state["batch_inspection_cache"] = (sig, insp)
        else:
            insp = cached_insp[1]

        for bad_f, err_m in insp.file_errors.items():
            st.warning(f"⚠️ **{bad_f}** okunamadı ve izole edildi (diğer dosyalar birleştirilmeye devam edebilir): {err_m}")

        if not insp.frames:
            st.error("Yüklenen dosyalarda birleştirilebilecek geçerli veri tablosu bulunamadı.")
            return

        st.markdown(
            '<div class="section-hdr"><h3>🧠 Akıllı Sütun Eşleştirme Önerisi (Kullanıcı Onayı)</h3>'
            '<span>Farklı adlandırılmış eşdeğer sütunlar ortak hedef sütunda hizalanır</span></div>',
            unsafe_allow_html=True,
        )
        st.caption(
            "Örnek: `müşteri_adı`, `müşteri adı` ve `Customer Name` sütunları otomatik olarak ortak `Müşteri Adı` sütununa eşleştirilir. "
            "**Hedef Ortak Sütun** hücrelerini dilediğiniz gibi düzenleyebilirsiniz; onayınız olmadan birleştirme yapılmaz."
        )

        edited_map = st.data_editor(
            pd.DataFrame(insp.proposals),
            width="stretch",
            hide_index=True,
            disabled=["Tablo", "Orijinal Sütun", "Algılanan Tür", "Güven (%)", "Eşleşme Nedeni"],
            key=f"batch_map_editor_{hash(sig)}",
        )

        clean_first = st.checkbox(
            "Birleştirme öncesinde her tabloya güvenli otomatik veri temizleme uygula",
            value=True,
            key="batch_m2_clean_first",
        )
        approve_merge = st.checkbox(
            "✅ Yukarıdaki sütun eşleştirmelerini inceledim ve tabloların ortak şemada birleştirilmesini onaylıyorum",
            value=False,
            key="batch_m2_approve",
        )

        if st.button(
            "🔗 Onaylanan Eşleştirmeyle Birleştir ve Raporla (MOD 2)",
            type="primary",
            disabled=not approve_merge,
            key="run_batch_m2",
        ):
            bar, cb = progress_ctx("Tablolar hizalanıyor, Kaynak_Dosya korunarak birleştiriliyor ve raporlanıyor...")
            try:
                res = run_batch_mode2(
                    insp,
                    approved_mapping=edited_map,
                    clean_before_merge=clean_first,
                    confirm_destructive=confirm_dest,
                    include_pdf=inc_pdf,
                    progress=cb,
                )
                st.session_state["batch_last_result"] = res
                history.record(
                    "Toplu Birleştirme (MOD 2)",
                    f"{res.total_files} dosya",
                    f"{res.succeeded_files} dosya birleştirildi ({res.total_rows} satır)",
                    0,
                    res.total_rows,
                )
            finally:
                bar.empty()

    last_res: BatchResult | None = st.session_state.get("batch_last_result")
    if last_res is not None:
        st.divider()
        _render_batch_summary(last_res)
