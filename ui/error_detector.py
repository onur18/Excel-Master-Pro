"""Hata Dedektörü sayfası (Phase 2 — Bölüm 2):
13 hata sınıfını tespit eder, önem derecesine göre filtreler, tek tek satır bazında
Düzeltme Öncesi ve Sonrası karşılaştırma sunar ve onay kurallarına uyarak düzeltir.
"""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from core.error_detector import apply_error_fixes, preview_error_fix
from dashboard.chart_generator import make_error_severity_chart
from ui.common import kpi_cards, navigate_to, page_header, require_data, severity_badge, show_df
from ui.state import active_key, get_error_report, get_original_error_report, ws
from utils import history
from utils.helpers import fmt_int


def _record_clean_result(key: str, res, action_label: str) -> None:
    w = ws()
    cur_df = w.tables[key]
    res.df.attrs = {**cur_df.attrs, **res.df.attrs}
    w.update(key, res.df, action_label)
    w.logs[key].extend(res.log.entries)
    if len(res.removed_rows):
        w.removed[key] = pd.concat([w.removed[key], res.removed_rows], ignore_index=True, sort=False)
    if len(res.lost_cells):
        w.lost[key] = pd.concat([w.lost[key], res.lost_cells], ignore_index=True)
    w.cleaned_totals[key] += res.cleaned_total
    history.record(
        action_label,
        w.sources[key].get("file", key),
        f"{len(res.applied)} düzeltme uygulandı, {res.cells_changed} hücre güncellendi, {res.rows_removed} satır karantinaya alındı",
        res.rows_before,
        len(res.df),
    )
    st.session_state["last_err_fix_msg"] = (
        f"✅ {action_label}: {len(res.applied)} işlem uygulandı • "
        f"{fmt_int(res.cells_changed)} hücre düzeltildi • {fmt_int(res.rows_removed)} satır karantinaya taşındı."
    )


def render() -> None:
    page_header(
        "Otomatik Hata Dedektörü",
        "Tarih, e-posta, telefon, negatif stok, fiyat, kategori, veri tipi ve mantıksal tutarsızlıkları tek ekranda inceleyin; düzeltme öncesi ve sonrasını karşılaştırıp güvenle onarın.",
    )
    if require_data() is None:
        return

    w = ws()
    key = active_key()
    df = w.tables[key]
    ver = w.versions.get(key, 0)

    if msg := st.session_state.pop("last_err_fix_msg", None):
        st.success(msg)

    with st.spinner("Hata Dedektörü 13 kural sınıfını tarıyor..."):
        rep = get_error_report(key)
        orig_rep = get_original_error_report(key) if ver > 0 else None

    sev = rep.severity_counts
    err_delta = None
    err_dtone = "info"
    if orig_rep is not None:
        diff = rep.total_affected - orig_rep.total_affected
        if diff != 0:
            err_delta = f"{'+' if diff > 0 else ''}{fmt_int(diff)} öğe"
            err_dtone = "good" if diff < 0 else "bad"

    kpi_cards([
        {
            "label": "Tespit Edilen Hata",
            "value": fmt_int(rep.total_affected),
            "sub": f"{rep.total_groups} hata grubu",
            "tone": "good" if rep.total_affected == 0 else "bad" if rep.critical_or_high_count else "warn",
            "svg": "alert",
            "delta": err_delta,
            "delta_tone": err_dtone,
            "progress": 100.0 if rep.total_affected == 0 else 40.0,
        },
        {
            "label": "Kritik Derece",
            "value": fmt_int(sev.get("Kritik", 0)),
            "sub": "Acil müdahale önerilir",
            "tone": "bad" if sev.get("Kritik", 0) else "good",
            "svg": "alert",
            "progress": 100.0 if sev.get("Kritik", 0) == 0 else 25.0,
        },
        {
            "label": "Yüksek Derece",
            "value": fmt_int(sev.get("Yüksek", 0)),
            "sub": "Analiz doğruluğunu etkiler",
            "tone": "bad" if sev.get("Yüksek", 0) else "good",
            "svg": "missing",
            "progress": 100.0 if sev.get("Yüksek", 0) == 0 else 45.0,
        },
        {
            "label": "Orta Derece",
            "value": fmt_int(sev.get("Orta", 0)),
            "sub": "Standartlaştırma önerilir",
            "tone": "warn" if sev.get("Orta", 0) else "good",
            "svg": "columns",
            "progress": 100.0 if sev.get("Orta", 0) == 0 else 70.0,
        },
        {
            "label": "Düşük Derece",
            "value": fmt_int(sev.get("Düşük", 0)),
            "sub": "Biçimsel iyileştirme",
            "tone": "cyan" if sev.get("Düşük", 0) else "good",
            "svg": "shield",
            "progress": 90.0,
        },
    ])

    # Üst Hızlı Aksiyon Barı: Tüm Güvenli Hataları Düzelt | Son İşlemi Geri Al | Rapor Al
    safe_fixable = [e for e in rep.errors if e.fix_op and not e.destructive and e.confidence >= 80]

    def _fix_all_safe(cur_key=key, cur_df=df, errs=safe_fixable):
        res = apply_error_fixes(cur_df, errs, confirm_destructive=False)
        _record_clean_result(cur_key, res, "Hata Dedektörü (Güvenli Otomatik Düzeltme)")

    def _undo_err_fix(cur_key=key):
        lbl = w.undo_last(cur_key)
        if lbl:
            w.logs[cur_key].add("geri_al", "", f"'{lbl}' işlemi geri alındı", 0, "sistem")

    top_a, top_b, top_c = st.columns([2.1, 1.2, 1.3])
    top_a.button(
        f"⚡ Tüm Güvenli Hataları Otomatik Düzelt ({len(safe_fixable)} grup)",
        type="primary",
        disabled=not safe_fixable,
        width="stretch",
        on_click=_fix_all_safe,
        key=f"err_fix_all_safe_{key}_{ver}",
    )
    top_b.button(
        "↩️ Son Düzeltmeyi Geri Al",
        disabled=not w.undo.get(key),
        width="stretch",
        on_click=_undo_err_fix,
        key=f"err_undo_{key}_{ver}",
    )
    top_c.button(
        "📑 Profesyonel Rapor Oluştur",
        width="stretch",
        on_click=navigate_to("Raporlama", auto_build_report=True),
        key=f"err_to_rep_{key}",
    )

    if not rep.errors:
        st.success("🎉 Veri setinde 13 hata kuralının hiçbirinde sorun tespit edilmedi!")
        return

    # Filtreler
    st.markdown(
        '<div class="section-hdr"><h3>🔎 Hata Özeti ve Filtreleme</h3>'
        '<span>Önem derecesi, hata türü ve sütuna göre daraltın</span></div>',
        unsafe_allow_html=True,
    )
    f1, f2, f3 = st.columns([1.2, 1.6, 1.4])
    all_sevs = ["Kritik", "Yüksek", "Orta", "Düşük"]
    present_sevs = [s for s in all_sevs if any(e.severity == s for e in rep.errors)]
    sel_sevs = f1.multiselect("Önem Derecesi", present_sevs, default=present_sevs, key=f"ef_sev_{key}")

    all_types = list(dict.fromkeys(e.error_type for e in rep.errors))
    sel_types = f2.multiselect("Hata Türü", all_types, default=all_types, key=f"ef_typ_{key}")

    all_cols = list(dict.fromkeys(e.column for e in rep.errors))
    sel_cols = f3.multiselect("İlgili Sütun", all_cols, default=all_cols, key=f"ef_col_{key}")

    filtered = [
        e for e in rep.errors
        if e.severity in sel_sevs and e.error_type in sel_types and e.column in sel_cols
    ]

    # Özet Tablo + Dağılım Grafiği
    c_tbl, c_fig = st.columns([1.55, 1.0])
    with c_tbl:
        if filtered:
            sub_df = pd.DataFrame([
                {
                    "Önem": e.severity,
                    "Hata Türü": e.error_type,
                    "İlgili Sütun": e.column,
                    "Etkilenen Kayıt": e.affected_count,
                    "Güven (%)": f"%{e.confidence}",
                    "Önerilen Çözüm": e.suggested_fix,
                }
                for e in filtered
            ])
            st.dataframe(sub_df, width="stretch", hide_index=True, height=340)
        else:
            st.info("Seçilen filtre kriterlerine uyan hata bulunmuyor.")
    with c_fig:
        fig = make_error_severity_chart(rep)
        if fig is not None:
            st.plotly_chart(fig, width="stretch", key=f"err_sev_chart_{key}_{ver}", config={"displaylogo": False})

    if not filtered:
        return

    # TEK TEK HATA İNCELEME & DÜZELTME ÖNCESİ / SONRASI KARŞILAŞTIRMA
    st.markdown(
        '<div class="section-hdr"><h3>🔬 Tek Tek Hata İnceleme & Düzeltme Öncesi / Sonrası Karşılaştırma</h3>'
        '<span>Satır bazında etki önizlemesi ve onaylı düzeltme</span></div>',
        unsafe_allow_html=True,
    )

    labels_map = {
        e.id: f"[{e.severity}] {e.error_type} — {e.column} ({fmt_int(e.affected_count)} kayıt • Güven %{e.confidence})"
        for e in filtered
    }
    picked_id = st.selectbox(
        "İncelenecek ve düzeltilecek hatayı seçin",
        list(labels_map.keys()),
        format_func=lambda eid: labels_map[eid],
        key=f"err_pick_{key}_{ver}",
    )
    sel_err = next(e for e in filtered if e.id == picked_id)

    # Seçili Hata Detay Kartı
    mode_tag = (
        '<span class="badge bad">🛑 Kullanıcı Onayı Gerekli (Veri Siler / Değiştirir)</span>'
        if sel_err.destructive
        else '<span class="badge ok">✅ Güvenli Otomatik Düzeltme</span>'
        if sel_err.fix_op
        else '<span class="badge warn">🔎 Manuel İnceleme Önerilir</span>'
    )
    st.markdown(
        f'<div class="card">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px">'
        f'<div>{severity_badge(sel_err.severity)} {mode_tag} '
        f'<b style="font-size:15.5px;color:#F8FAFC">{html.escape(sel_err.error_type)}</b> '
        f'<span style="color:#22D3EE">({html.escape(sel_err.column)})</span></div>'
        f'<div style="font-size:13px;color:#94A3B8">Etkilenen: <b style="color:#F8FAFC">{fmt_int(sel_err.affected_count)}</b> • '
        f'Otomatik Düzeltme Güveni: <b style="color:#22D3EE">%{sel_err.confidence}</b></div>'
        f'</div>'
        f'<p style="color:#E2E8F0;margin-bottom:4px"><b>💡 Önerilen Çözüm:</b> {html.escape(sel_err.suggested_fix)}</p>'
        + (f'<p style="font-size:12px;color:#94A3B8">Detay: {html.escape(sel_err.detail)}</p>' if sel_err.detail else "")
        + '</div>',
        unsafe_allow_html=True,
    )

    # Düzeltme Öncesi ve Sonrası Karşılaştırma Tablosu
    prev_df = preview_error_fix(df, sel_err, max_rows=150)
    t_cmp, t_raw = st.tabs([
        f"🔄 Düzeltme Öncesi ve Sonrası Karşılaştırma ({len(prev_df)} örnek satır)",
        f"📋 Etkilenen Orijinal Satırlar ({len(sel_err.row_indices)} satır)",
    ])
    with t_cmp:
        if prev_df.empty:
            st.info("Bu hata grubu için hücre önizlemesi bulunmuyor.")
        else:
            st.dataframe(prev_df, width="stretch", hide_index=True, height=300)
    with t_raw:
        if sel_err.row_indices:
            valid_idx = [i for i in sel_err.row_indices[:500] if 0 <= i < len(df)]
            raw_sub = df.iloc[valid_idx].copy()
            raw_sub.insert(0, "Excel_Satırı", [i + 2 for i in valid_idx])
            show_df(raw_sub, height=300)
        else:
            st.info("Bu kural tüm sütun başlığı düzeyindedir; satır alt kümesi yoktur.")

    # Tekil Düzeltme Onay ve Uygulama Alanı
    if sel_err.fix_op:
        confirm_single = True
        if sel_err.destructive:
            st.warning(
                "⚠️ Bu düzeltme işlemi mevcut değerleri değiştirebilir veya satır/sütun kaldırabilir. "
                "Kaldırılan veriler **karantinada saklanır** ve **Geri Al** butonuyla geri döndürülebilir."
            )
            confirm_single = st.checkbox(
                "Bu hatanın düzeltilmesini ve etkilenen verilerin karantina güvencesiyle güncellenmesini onaylıyorum",
                key=f"conf_single_{key}_{ver}_{sel_err.id}",
            )

        def _apply_single_err(cur_key=key, cur_df=df, target_err=sel_err, ok_flag=confirm_single):
            res = apply_error_fixes(cur_df, [target_err], confirm_destructive=ok_flag)
            _record_clean_result(cur_key, res, f"Hata Düzeltme: {target_err.error_type} ({target_err.column})")

        st.button(
            f"✅ Seçili Hatayı Şimdi Düzelt ({sel_err.error_type} — {sel_err.column})",
            type="primary",
            disabled=not confirm_single,
            on_click=_apply_single_err,
            key=f"btn_fix_single_{key}_{ver}_{sel_err.id}",
        )
    else:
        st.info(
            "ℹ️ Bu sorun türü (ör. zorunlu alanda eksik iş verisi) uydurma veri üretmemek adına "
            "otomatik doldurulmaz. **Veri Analizi → Veri Düzenleme** veya **Otomatik Temizleme** ekranından uygun yöntemi seçebilirsiniz."
        )
