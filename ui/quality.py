"""Veri Kalitesi sayfası: 6 boyutlu kalite karnesi, Sütun × Kalite Isı Haritası, eksik veri ve bütünlük analizi."""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from dashboard.chart_generator import (
    _missing_chart,
    make_column_quality_heatmap,
    make_quality_gauge,
)
from ui.common import kpi_cards, navigate_to, page_header, require_data
from ui.state import active_key, get_analysis, get_error_report, get_original_analysis, ws
from utils.helpers import fmt_int, fmt_num


def render() -> None:
    page_header(
        "Veri Kalitesi",
        "Kurumsal veri sağlığı endeksi, 6 boyutlu kalite bileşenleri, sütun bazlı kalite ısı haritası ve eksiklik denetimi.",
    )
    if require_data() is None:
        return

    w = ws()
    key = active_key()
    df = w.tables[key]
    ver = w.versions.get(key, 0)

    with st.spinner("Veri kalitesi boyutları analiz ediliyor..."):
        an = get_analysis(key)
        err_rep = get_error_report(key)
        orig_an = get_original_analysis(key) if ver > 0 else None

    ov = an.overview
    q = an.quality
    score = float(q["score"])
    comps = q.get("components", {})

    # Önce / Sonra karşılaştırma rozetleri
    q_delta = None
    q_dtone = "info"
    miss_delta = None
    miss_dtone = "info"
    if orig_an is not None:
        dq = score - float(orig_an.quality["score"])
        if abs(dq) >= 0.1:
            q_delta = f"{'+' if dq > 0 else ''}{fmt_num(dq, 1)} puan"
            q_dtone = "good" if dq > 0 else "bad"
        dm = float(ov["missing_pct"]) - float(orig_an.overview["missing_pct"])
        if abs(dm) >= 0.01:
            miss_delta = f"{'+' if dm > 0 else ''}%{dm:.2f}".replace(".", ",")
            miss_dtone = "good" if dm < 0 else "bad"

    tamlik_oran = comps.get("Tamlık (eksiksizlik)", comps.get("Tamlık", {})).get("oran", 100.0)
    dup_pct = ov["duplicates"] / max(1, ov["rows"]) * 100.0
    out_total = sum(v["count"] for v in an.outliers.values())

    kpi_cards([
        {
            "label": "Veri Kalite Puanı",
            "value": f"{fmt_num(score, 1)}/100",
            "sub": f"Kalite Sınıfı: {q['grade']}",
            "tone": "good" if score >= 80 else "warn" if score >= 60 else "bad",
            "svg": "shield",
            "delta": q_delta,
            "delta_tone": q_dtone,
            "progress": score,
        },
        {
            "label": "Veri Tamlığı",
            "value": f"%{tamlik_oran:.1f}".replace(".", ","),
            "sub": f"{fmt_int(ov['rows'] * max(1, ov['cols']) - ov['missing_cells'])} dolu hücre",
            "tone": "good" if tamlik_oran >= 95 else "warn" if tamlik_oran >= 80 else "bad",
            "svg": "database",
            "progress": tamlik_oran,
        },
        {
            "label": "Eksik Veri Oranı",
            "value": f"%{ov['missing_pct']:.2f}".replace(".", ","),
            "sub": f"{fmt_int(ov['missing_cells'])} boş hücre",
            "tone": "good" if ov["missing_pct"] == 0 else "warn" if ov["missing_pct"] < 10 else "bad",
            "svg": "missing",
            "delta": miss_delta,
            "delta_tone": miss_dtone,
            "progress": max(4.0, 100.0 - ov["missing_pct"] * 2),
        },
        {
            "label": "Yinelenen Kayıt",
            "value": fmt_int(ov["duplicates"]),
            "sub": f"%{dup_pct:.2f} tekrar".replace(".", ","),
            "tone": "good" if ov["duplicates"] == 0 else "warn",
            "svg": "duplicate",
            "progress": max(4.0, 100.0 - dup_pct * 4),
        },
        {
            "label": "Hata Dedektörü Bulgusu",
            "value": fmt_int(err_rep.total_affected),
            "sub": f"{err_rep.total_groups} kural ihlali",
            "tone": "good" if err_rep.total_affected == 0 else "bad" if err_rep.critical_or_high_count else "warn",
            "svg": "alert",
            "progress": 100.0 if err_rep.total_affected == 0 else 45.0,
        },
        {
            "label": "Aykırı Değer (IQR)",
            "value": fmt_int(out_total),
            "sub": f"{len(an.outliers)} sayısal sütunda",
            "tone": "good" if out_total == 0 else "warn",
            "svg": "columns",
            "progress": 100.0 if out_total == 0 else 65.0,
        },
    ])

    # Üst Bölüm: Sol = Yarım Daire Gauge, Sağ = 6 Kalite Boyutu İlerleme Çubukları
    c_left, c_right = st.columns([1.0, 1.45])
    with c_left:
        st.markdown(
            '<div class="section-hdr"><h3>🏅 Genel Kalite Endeksi</h3><span>A–F Derecelendirme</span></div>',
            unsafe_allow_html=True,
        )
        prev_sc = orig_an.quality["score"] if orig_an is not None else None
        st.plotly_chart(
            make_quality_gauge(score, q["grade"], prev_score=prev_sc),
            width="stretch",
            key=f"qual_gauge_{key}_{ver}",
            config={"displayModeBar": False},
        )
        b1, b2 = st.columns(2)
        b1.button("🛡️ Hata Dedektörü", width="stretch", on_click=navigate_to("Hata Dedektörü"), key="qual_to_err")
        b2.button("🧹 Otomatik Temizleme", type="primary", width="stretch", on_click=navigate_to("Otomatik Temizleme"), key="qual_to_cln")

    with c_right:
        st.markdown(
            '<div class="section-hdr"><h3>📊 Kalite Puanı Bileşenleri</h3><span>Ağırlıklı Puan Kırılımı</span></div>',
            unsafe_allow_html=True,
        )
        comp_html = []
        for name, info in comps.items():
            pct = float(info["oran"])
            bar_col = "#10B981" if pct >= 85 else "#06B6D4" if pct >= 70 else "#F59E0B" if pct >= 50 else "#EF4444"
            comp_html.append(
                f'<div class="cat-item" style="margin-bottom:13px">'
                f'<div class="cat-top"><span><b>{html.escape(name)}</b></span>'
                f'<span><b>{info["puan"]} / {info["maks"]}</b> puan <small style="color:#94A3B8">(%{pct:.1f})</small></span></div>'
                f'<div class="cat-track" style="height:8px">'
                f'<div style="height:100%;width:{min(100.0, max(3.0, pct)):.0f}%;background:{bar_col};border-radius:99px"></div>'
                f'</div></div>'
            )
        st.markdown(f'<div class="card">{"".join(comp_html)}</div>', unsafe_allow_html=True)

    # Orta Bölüm: Sütun × Kalite Boyutu Isı Haritası
    st.markdown(
        '<div class="section-hdr"><h3>🗺️ Sütun × Veri Kalitesi Boyutu Isı Haritası</h3>'
        '<span>Tamlık • Geçerlilik • Tür Uyumu • Aykırı Düzeyi • Genel Sağlık (%)</span></div>',
        unsafe_allow_html=True,
    )
    hm_fig = make_column_quality_heatmap(df, an)
    if hm_fig is not None:
        st.plotly_chart(hm_fig, width="stretch", key=f"qual_hm_{key}_{ver}", config={"displaylogo": False})

    # Alt Bölüm: Sekmeli Sütun Eksiklik Tablosu & Bütünlük Kontrolleri
    t1, t2, t3 = st.tabs(["🕳️ Sütun Bazlı Eksik Veri & Sağlık Tablosu", "📉 Eksik Veri Grafiği", "🧱 Veri Bütünlüğü Bulguları"])

    with t1:
        inv_by_col = an.invalid_cells.groupby("Sütun").size().to_dict() if not an.invalid_cells.empty else {}
        col_rows = []
        for c in df.columns:
            p = an.profiles[c]
            t = an.types[c]
            out_c = an.outliers.get(c, {}).get("count", 0)
            col_rows.append({
                "Sütun": str(c),
                "Algılanan Tür": t.kind,
                "Dolu Hücre": p["dolu"],
                "Eksik Hücre": p["eksik"],
                "Eksik Oran (%)": round(p["eksik_oran"], 2),
                "Benzersiz": p["benzersiz"],
                "Biçim/Tür Hatası": int(inv_by_col.get(str(c), 0)),
                "Aykırı Değer": int(out_c),
                "Durum": "Kritik Eksiklik" if p["eksik_oran"] >= 50 else "İyileştirilebilir" if (p["eksik"] > 0 or inv_by_col.get(str(c), 0) > 0) else "Sağlıklı",
            })
        st.dataframe(
            pd.DataFrame(col_rows).sort_values(["Eksik Oran (%)", "Biçim/Tür Hatası"], ascending=False),
            width="stretch",
            hide_index=True,
        )

    with t2:
        m_spec = _missing_chart(df)
        if m_spec is None:
            st.success("🎉 Tablonun hiçbir sütununda eksik hücre bulunmuyor (%100 tamlık).")
        else:
            st.plotly_chart(m_spec.fig, width="stretch", key=f"qual_miss_fig_{key}", config={"displaylogo": False})
            st.markdown(f'<div class="insight">💡 {html.escape(m_spec.insight)}</div>', unsafe_allow_html=True)

    with t3:
        if an.integrity:
            st.dataframe(
                pd.DataFrame(an.integrity).rename(columns={"severity": "Önem", "issue": "Bütünlük Kuralı", "detail": "Açıklama"}),
                width="stretch",
                hide_index=True,
            )
        else:
            st.success("✅ Çoklu sütun ve veri bütünlüğü kontrollerinde çelişki bulunmadı.")
