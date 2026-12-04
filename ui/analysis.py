"""Veri Analizi sayfası: İstatistiksel Analiz, Veri Düzenleme (Formül/Pivot/SQL) ve İki Dosya Karşılaştırma stüdyosu."""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.data_analyzer import compute_correlation, top_correlation_pairs
from core.data_profiler import column_report_text
from dashboard.chart_generator import _style
from ui import comparison, editing
from ui.common import page_header, require_data
from ui.state import active_key, get_analysis, ws
from utils.helpers import fmt_int, fmt_num, numeric_columns


def _render_statistical_analysis() -> None:
    if require_data() is None:
        return
    key = active_key()
    df = ws().tables[key]
    with st.spinner("İstatistiksel analiz hesaplanıyor..."):
        an = get_analysis(key)
    if an.sampled:
        st.info("Büyük veri modu: ağır istatistikler temsili örneklem üzerinden hesaplandı.")

    t1, t2, t3, t4 = st.tabs(["📑 Sütun Profili", "🔢 Sayısal Özet", "🔗 Korelasyon Matrisi", "🧪 Normallik & Dağılım Testi"])

    with t1:
        col = st.selectbox("İncelenecek sütun", list(df.columns), key=f"an_col_{key}")
        p = an.profiles[col]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Algılanan Tür", p["tür"])
        c2.metric("Dolu Hücre", fmt_int(p["dolu"]))
        c3.metric("Eksik Hücre", f"{fmt_int(p['eksik'])} (%{p['eksik_oran']:.1f})")
        c4.metric("Benzersiz Değer", fmt_int(p["benzersiz"]))
        if p["sorunlar"]:
            for s in p["sorunlar"]:
                st.warning(s)
        else:
            st.success("Bu sütunda yapısal sorun tespit edilmedi.")

        if "sayısal" in p:
            n = p["sayısal"]
            st.dataframe(
                pd.DataFrame({
                    "İstatistik": ["Min", "Q1 (%25)", "Medyan", "Ortalama", "Q3 (%75)", "Maks", "Std Sapma", "Toplam", "Çarpıklık", "Basıklık", "Sıfır Adedi", "Negatif Adedi", "Aykırı Değer"],
                    "Değer": [n["min"], n["q1"], n["medyan"], n["ortalama"], n["q3"], n["max"], n["std"], n["toplam"], n["çarpıklık"], n["basıklık"], n["sıfır"], n["negatif"], n["aykırı"]],
                }),
                hide_index=True,
                width="stretch",
            )
        if "tarih" in p:
            t = p["tarih"]
            st.write(f"**Tarih Aralığı:** {t['min']:%d.%m.%Y} → {t['max']:%d.%m.%Y} ({t['aralık_gün']} gün, {t['benzersiz_gün']} benzersiz gün)")
        if "metin" in p:
            st.json(p["metin"])
        if p["en_sık"]:
            st.markdown("**En Sık Tekrar Eden Değerler**")
            st.dataframe(pd.DataFrame(p["en_sık"]), hide_index=True, width="stretch")
        with st.expander("Metin Raporu Önizlemesi"):
            st.code(column_report_text(p))
        st.download_button(
            "📥 Tüm Sütun Profillerini İndir (TXT)",
            "\n\n".join(column_report_text(q) for q in an.profiles.values()).encode("utf-8"),
            "sutun_raporlari.txt",
            "text/plain",
        )

    with t2:
        num = numeric_columns(df)
        if not num:
            st.info("Tabloda sayısal sütun bulunmuyor.")
        else:
            rows = []
            for c in num:
                n = an.profiles[c].get("sayısal")
                if n:
                    rows.append({
                        "Sütun": c,
                        "Dolu Adet": an.profiles[c]["dolu"],
                        "Min": n["min"],
                        "Maks": n["max"],
                        "Ortalama": n["ortalama"],
                        "Medyan": n["medyan"],
                        "Std Sapma": n["std"],
                        "Q1": n["q1"],
                        "Q3": n["q3"],
                        "Aykırı": n["aykırı"],
                    })
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        conv = [c for c, t in an.types.items() if t.convertible_to == "numeric"]
        if conv:
            st.info(
                "Metin olarak saklanan ancak sayısal içeriğe sahip sütunlar: "
                + ", ".join(map(str, conv))
                + ". **Hata Dedektörü** veya **Otomatik Temizleme** ile sayısal türe dönüştürebilirsiniz."
            )

    with t3:
        method = st.radio("Korelasyon Yöntemi", ["pearson", "spearman", "kendall"], horizontal=True)
        corr = (
            compute_correlation(df, method)
            if method != "kendall"
            else compute_correlation(df.sample(min(len(df), 5000), random_state=1), "kendall")
        )
        if corr.empty:
            st.info("Korelasyon matrisi için en az 2 (sabit olmayan) sayısal sütun gerekir.")
        else:
            fig = go.Figure(go.Heatmap(
                z=corr.values,
                x=corr.columns.astype(str),
                y=corr.columns.astype(str),
                zmin=-1,
                zmax=1,
                colorscale=[[0.0, "#EF4444"], [0.5, "#0F1E36"], [1.0, "#06B6D4"]],
                text=np.round(corr.values, 2),
                texttemplate="%{text}",
                xgap=2,
                ygap=2,
            ))
            fig.update_layout(yaxis=dict(autorange="reversed"))
            st.plotly_chart(_style(fig, 460), width="stretch")
            pairs = top_correlation_pairs(corr, 0.3)
            if pairs:
                st.dataframe(
                    pd.DataFrame(pairs).rename(columns={"a": "Sütun A", "b": "Sütun B", "r": "Korelasyon (r)"}),
                    hide_index=True,
                    width="stretch",
                )
            else:
                st.info("|r| ≥ 0,30 düzeyinde doğrusal/monoton ilişki bulunamadı.")

    with t4:
        num = [c for c in numeric_columns(df) if df[c].nunique() > 8]
        if not num:
            st.info("Normallik testi için yeterli çeşitlilikte sayısal sütun yok.")
        else:
            c = st.selectbox("Sayısal sütun seçin", num, key=f"norm_col_{key}")
            x = df[c].dropna().astype(float)
            x = x.sample(min(len(x), 5000), random_state=1)
            from scipy import stats

            if len(x) >= 8:
                stat, pval = stats.normaltest(x)
                st.write(f"**D'Agostino–Pearson Normallik Testi:** test istatistiği = {fmt_num(stat)}, p-değeri = {pval:.4g}")
                st.success(
                    "Dağılım normal kabul edilebilir (p ≥ 0,05)."
                    if pval >= 0.05
                    else "Dağılım normalden anlamlı biçimde sapıyor (p < 0,05); medyan ve çeyreklik tabanlı analizler daha güvenilirdir."
                )
                qq = stats.probplot(x, dist="norm")
                fig = go.Figure(go.Scatter(x=qq[0][0], y=qq[0][1], mode="markers", name="Gözlem", marker=dict(color="#3B82F6", size=6)))
                fig.add_trace(go.Scatter(x=qq[0][0], y=qq[1][1] + qq[1][0] * qq[0][0], mode="lines", name="Normal Referans", line=dict(color="#22D3EE", width=2)))
                fig.update_layout(xaxis_title="Teorik Kantiller", yaxis_title="Örneklem Kantilleri", title=f"{c} — Q-Q Normallik Grafiği")
                st.plotly_chart(_style(fig), width="stretch")
            else:
                st.info("Test için en az 8 dolu sayısal gözlem gerekir.")


def render() -> None:
    page_header(
        "Veri Analizi ve Dönüştürme Stüdyosu",
        "İstatistiksel analiz, korelasyon testleri, güvenli formül motoru, pivot tablo, DuckDB SQL sorguları ve iki dosya karşılaştırma araçları.",
    )
    m1, m2, m3 = st.tabs([
        "📐 İstatistiksel Analiz & Korelasyon",
        "🛠️ Veri Düzenleme, Formül, Pivot & SQL",
        "⚖️ İki Dosya Karşılaştırma",
    ])
    with m1:
        _render_statistical_analysis()
    with m2:
        editing.render(embedded=True)
    with m3:
        comparison.render(embedded=True)
