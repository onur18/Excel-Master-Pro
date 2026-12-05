"""Grafikler sayfası: veri türüne göre otomatik seçilen öncelikli BI grafikleri, analitik yorumlar ve özel grafik stüdyosu."""
from __future__ import annotations

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import config
from dashboard.chart_generator import _style
from dashboard.dashboard_builder import build_dashboard
from exporters.html_exporter import dashboard_to_html
from ui.common import kpi_cards, page_header, require_data
from utils import i18n
from ui.state import (
    active_key,
    get_analysis,
    get_error_report,
    get_original_analysis,
    get_original_error_report,
    ws,
)
from utils.helpers import fmt_num, parse_numbers


def get_dashboard(key: str):
    """Aktif tablo için KPI (önce/sonra karşılaştırmalı), akıllı yorumlar ve öncelikli grafikleri üretir."""
    w = ws()
    cache = st.session_state.setdefault("dash_cache", {})
    ver_num = w.versions.get(key, 0)
    cl_tot = w.cleaned_totals.get(key, 0)
    ver_sig = (ver_num, cl_tot, i18n.get_lang())
    if cache.get(key, (None,))[0] == ver_sig:
        return cache[key][1]

    an = get_analysis(key)
    err_rep = get_error_report(key)
    prev_an = get_original_analysis(key) if ver_num > 0 else None
    prev_err = get_original_error_report(key).total_affected if ver_num > 0 else None

    d = build_dashboard(
        w.tables[key],
        an,
        title=f"Analitik Dashboard — {w.sources[key].get('file', key)}",
        cleaned_total=cl_tot,
        error_report=err_rep,
        prev_analysis=prev_an,
        prev_error_count=prev_err,
    )
    i18n.localize_dashboard(d)
    cache[key] = (ver_sig, d)
    return d


def render_chart_grid(charts: list, key_prefix: str, cols_n: int = 2) -> None:
    """Grafikleri dengeli sütun yerleşiminde kurumsal kart ve alt analiz yorumuyla çizer."""
    for i in range(0, len(charts), cols_n):
        cols = st.columns(cols_n)
        for col, ch in zip(cols, charts[i : i + cols_n]):
            with col:
                st.markdown(
                    f'<div class="chart-card">'
                    f'<div class="chart-title">{html.escape(ch.title)}</div>'
                    f'<div class="chart-desc">{html.escape(ch.description)}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                st.plotly_chart(
                    ch.fig,
                    width="stretch",
                    key=f"pc_{key_prefix}_{ch.id}_{i}",
                    config={"displaylogo": False},
                )
                st.markdown(
                    f'<div class="insight">💡 <b>Analiz Yorumu:</b> {html.escape(ch.insight)}</div>',
                    unsafe_allow_html=True,
                )


def _render_custom_chart_studio(df: pd.DataFrame, key: str) -> None:
    st.markdown(
        '<div class="card"><h4>🎨 Özel Grafik Stüdyosu</h4>'
        '<p>Veri setinizdeki gerçek sütunları seçerek kendi karşılaştırma, dağılım veya zaman grafiğinizi oluşturun.</p></div>',
        unsafe_allow_html=True,
    )
    all_cols = list(df.columns)
    if not all_cols:
        st.info("Grafik oluşturmak için sütun bulunamadı.")
        return

    c1, c2, c3, c4 = st.columns(4)
    chart_type = c1.selectbox(
        "Grafik Türü",
        ["Bar (Sütun)", "Çizgi (Trend)", "Donut (Pay)", "Dağılım (Scatter)", "Kutu (Box Plot)", "Histogram"],
        key=f"cust_ct_{key}",
    )
    x_col = c2.selectbox("X Ekseni / Kategori", all_cols, index=0, key=f"cust_x_{key}")
    y_opts = ["(Kayıt Sayısı)"] + all_cols
    y_col = c3.selectbox(
        "Y Ekseni / Değer",
        y_opts,
        index=min(1, len(y_opts) - 1),
        disabled=chart_type == "Histogram",
        key=f"cust_y_{key}",
    )
    agg_fn = c4.selectbox(
        "Özetleme İşlevi",
        ["Toplam", "Ortalama", "Medyan", "Kayıt Sayısı"],
        disabled=chart_type in ("Dağılım (Scatter)", "Kutu (Box Plot)", "Histogram"),
        key=f"cust_agg_{key}",
    )

    fig = None
    if chart_type == "Histogram":
        vals = df[x_col] if pd.api.types.is_numeric_dtype(df[x_col]) else parse_numbers(df[x_col])[0]
        vals = vals.dropna()
        if len(vals) < 2:
            st.warning(f"'{x_col}' sütununda histogram için yeterli sayısal değer bulunamadı.")
            return
        fig = go.Figure(go.Histogram(x=vals, nbinsx=30, marker=dict(color=config.PALETTE["blue"])))
        fig.update_layout(xaxis_title=str(x_col), yaxis_title="Frekans", title=f"{x_col} Dağılım Histogramı")

    elif chart_type == "Dağılım (Scatter)":
        if y_col == "(Kayıt Sayısı)":
            st.info("Dağılım grafiği için sayısal bir Y ekseni sütunu seçin.")
            return
        xv = df[x_col] if pd.api.types.is_numeric_dtype(df[x_col]) else parse_numbers(df[x_col])[0]
        yv = df[y_col] if pd.api.types.is_numeric_dtype(df[y_col]) else parse_numbers(df[y_col])[0]
        tmp = pd.DataFrame({"x": xv, "y": yv}).dropna().head(5000)
        if len(tmp) < 3:
            st.warning("Seçilen iki sütunda eşleşen yeterli sayısal gözlem yok.")
            return
        fig = go.Figure(go.Scatter(
            x=tmp["x"], y=tmp["y"], mode="markers",
            marker=dict(color=config.PALETTE["cyan"], size=7, opacity=0.72),
        ))
        fig.update_layout(xaxis_title=str(x_col), yaxis_title=str(y_col), title=f"{x_col} × {y_col} İlişki Analizi")

    elif chart_type == "Kutu (Box Plot)":
        target_c = x_col if y_col == "(Kayıt Sayısı)" else y_col
        yv = df[target_c] if pd.api.types.is_numeric_dtype(df[target_c]) else parse_numbers(df[target_c])[0]
        if yv.notna().sum() < 4:
            st.warning(f"'{target_c}' sütununda kutu grafiği için yeterli sayısal değer bulunamadı.")
            return
        if y_col != "(Kayıt Sayısı)" and x_col != y_col and df[x_col].nunique(dropna=True) <= 15:
            tmp = pd.DataFrame({"k": df[x_col].astype(str), "v": yv}).dropna()
            fig = go.Figure()
            for i, (k_val, grp) in enumerate(tmp.groupby("k")):
                fig.add_trace(go.Box(y=grp["v"], name=str(k_val), marker_color=config.CHART_COLORS[i % len(config.CHART_COLORS)]))
            fig.update_layout(yaxis_title=str(y_col), title=f"{x_col} Kırılımında {y_col} Kutu Grafiği")
        else:
            fig = go.Figure(go.Box(y=yv.dropna(), name=str(target_c), marker_color=config.PALETTE["blue"]))
            fig.update_layout(yaxis_title=str(target_c), title=f"{target_c} Kutu Grafiği")

    else:
        if y_col == "(Kayıt Sayısı)" or agg_fn == "Kayıt Sayısı":
            grp = df[x_col].astype(object).where(df[x_col].notna(), "(Boş)").astype(str).value_counts().head(20)
            y_label = "Kayıt Sayısı"
        else:
            yv = df[y_col] if pd.api.types.is_numeric_dtype(df[y_col]) else parse_numbers(df[y_col])[0]
            tmp = pd.DataFrame({"k": df[x_col].astype(object).where(df[x_col].notna(), "(Boş)").astype(str), "v": yv}).dropna()
            if tmp.empty:
                st.warning(f"'{y_col}' sütununda özetlenebilecek sayısal değer bulunamadı.")
                return
            fn = {"Toplam": "sum", "Ortalama": "mean", "Medyan": "median"}[agg_fn]
            grp = tmp.groupby("k")["v"].agg(fn).sort_values(ascending=False).head(20)
            y_label = f"{agg_fn} {y_col}"

        if chart_type == "Bar (Sütun)":
            fig = go.Figure(go.Bar(
                x=grp.index.astype(str), y=grp.values,
                marker=dict(color=config.PALETTE["blue"], cornerradius=6),
                text=[fmt_num(v, 0) for v in grp.values], textposition="outside",
            ))
            fig.update_layout(xaxis_title=str(x_col), yaxis_title=y_label)
        elif chart_type == "Çizgi (Trend)":
            grp_sorted = grp.sort_index()
            fig = go.Figure(go.Scatter(
                x=grp_sorted.index.astype(str), y=grp_sorted.values,
                mode="lines+markers", fill="tozeroy",
                fillcolor="rgba(59, 130, 246, 0.14)",
                line=dict(color=config.PALETTE["turquoise"], width=2.8),
            ))
            fig.update_layout(xaxis_title=str(x_col), yaxis_title=y_label)
        else:
            top = grp.head(10)
            fig = go.Figure(go.Pie(
                labels=top.index.astype(str), values=top.values, hole=0.6,
                marker=dict(colors=config.CHART_COLORS, line=dict(color=config.PALETTE["navy"], width=2)),
            ))

    if fig is not None:
        st.plotly_chart(_style(fig, 420), width="stretch", key=f"cust_plot_{key}")


def render() -> None:
    page_header(
        "Grafikler ve Görsel Analiz",
        "Veri türüne uygun olarak otomatik seçilen kurumsal iş zekâsı grafikleri, öncelikli sıralama ve veri tabanlı analiz yorumları.",
    )
    if require_data() is None:
        return
    key = active_key()
    w = ws()
    with st.spinner("Grafikler ve analiz yorumları hazırlanıyor..."):
        d = get_dashboard(key)

    kpi_cards(d.kpis)
    for n in d.notes:
        st.info(n)

    t_auto, t_custom = st.tabs(["📊 Otomatik Akıllı Grafikler", "🎨 Özel Grafik Oluşturucu"])

    with t_auto:
        if not d.charts:
            st.info("Bu tablo için otomatik grafik üretilemedi; 'Özel Grafik Oluşturucu' sekmesini kullanabilirsiniz.")
        else:
            kinds = sorted({c.kind for c in d.charts})
            labels = {
                "line": "Zaman Serisi / Çizgi",
                "area": "Kümülatif Alan",
                "bar": "Kategori / Sütun",
                "pie": "Pasta",
                "donut": "Donut",
                "histogram": "Histogram",
                "box": "Box Plot (Kutu)",
                "scatter": "Scatter (İlişki)",
                "heatmap": "Korelasyon / Isı Matrisi",
                "outlier": "Aykırı Değer (Anomali)",
            }
            f1, f2, f3 = st.columns([3.2, 1.2, 1.4])
            sel = f1.multiselect(
                "Grafik Türü Filtresi",
                kinds,
                default=kinds,
                format_func=lambda k: labels.get(k, k),
            )
            cols_n = f2.radio(
                "Yerleşim Düzeni",
                [2, 1],
                index=0,
                horizontal=True,
                format_func=lambda n: f"{n} Sütun",
            )
            with f3:
                st.write("")
                html_bytes = dashboard_to_html(
                    d,
                    w.sources[key].get("file", key),
                    error_report=get_error_report(key),
                    analysis=get_analysis(key),
                ).encode("utf-8")
                st.download_button(
                    "🌐 HTML Dashboard İndir",
                    html_bytes,
                    "interaktif_dashboard.html",
                    "text/html",
                    type="primary",
                    width="stretch",
                )

            shown = [c for c in d.charts if c.kind in sel]
            render_chart_grid(shown, key_prefix=f"graf_{key}", cols_n=cols_n)

    with t_custom:
        _render_custom_chart_studio(w.tables[key], key)
