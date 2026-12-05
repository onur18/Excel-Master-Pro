"""Veri içeriğine göre otomatik, önceliklendirilmiş BI grafik seçimi ve üretimi (Plotly).

Yalnızca yüklenen verinin gerçek değerlerinden grafik üretilir; anlamsız grafikler (tek değerli
sütun, kimlik sütunu, aşırı yüksek kardinalite vb.) atlanır. En önemli iş zekâsı grafikleri
üstte yer alacak şekilde önceliklendirilir ve her grafik veri tabanlı analiz yorumu taşır.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

import config
from core.anomaly_detector import iqr_bounds
from core.column_detector import ColumnType, detect_all
from utils.helpers import fmt_int, fmt_num, parse_dates, parse_numbers, sample_df

C = config.CHART_COLORS
P = config.PALETTE
MEASURE_HINT = re.compile(
    r"(?i)toplam|tutar|satış|satis|ciro|gelir|revenue|amount|total|sales|fiyat|price|maaş|maas|salary|ücret|ucret|bedel|kar|profit"
)
SUM_HINT = re.compile(
    r"(?i)toplam|tutar|satış|satis|ciro|gelir|revenue|amount|total|sales|adet|miktar|quantity|kar|profit|bedel"
)
ID_HINT = re.compile(r"(?i)(^|[\s_])(id|no|kod|code|numara|sıra|sira)($|[\s_])|^id$")


@dataclass
class ChartSpec:
    id: str
    kind: str
    title: str
    description: str
    insight: str
    fig: go.Figure
    priority: int = 50


def _style(fig: go.Figure, height: int = 360) -> go.Figure:
    fig.update_layout(
        template="plotly_dark",
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#111114",
        font=dict(family="Inter, 'Segoe UI', system-ui, sans-serif", color="#FAFAFA", size=12),
        margin=dict(l=38, r=22, t=28, b=38),
        colorway=C,
        legend=dict(
            bgcolor="rgba(0,0,0,0)",
            font=dict(size=11.5, color="#A1A1AA"),
        ),
        hoverlabel=dict(
            bgcolor="#18181B",
            bordercolor="#27272A",
            font=dict(color="#FAFAFA", size=12, family="'JetBrains Mono', monospace"),
        ),
    )
    fig.update_xaxes(
        gridcolor="#1C1C20",
        linecolor="#222226",
        zeroline=False,
        tickfont=dict(color="#8E8E93", size=11, family="'JetBrains Mono', monospace"),
    )
    fig.update_yaxes(
        gridcolor="#1C1C20",
        linecolor="#222226",
        zeroline=False,
        tickfont=dict(color="#8E8E93", size=11, family="'JetBrains Mono', monospace"),
    )
    return fig


@dataclass
class Prepared:
    dates: dict[str, pd.Series]
    measures: dict[str, pd.Series]
    cats: dict[str, pd.Series]
    n: int


def prepare(df: pd.DataFrame, types: dict[str, ColumnType] | None = None) -> Prepared:
    """Grafik için sütunları türlerine göre (orijinali değiştirmeden) ayrıştırır."""
    types = types or detect_all(df)
    dates, measures, cats = {}, {}, {}
    for c in df.columns:
        if str(c) in ("Kaynak_Sayfa",):
            continue
        t = types.get(c)
        if t is None or (t.kind in ("empty", "email", "phone", "text", "id") and t.kind != "boolean"):
            continue
        s = df[c]
        if t.kind == "date":
            d = s if pd.api.types.is_datetime64_any_dtype(s) else parse_dates(s)[0]
            if d.notna().sum() > 3 and d.nunique() > 2:
                dates[str(c)] = d
        elif t.kind in ("numeric", "integer", "currency", "percent", "mixed"):
            if ID_HINT.search(str(c)):
                continue
            n = s if pd.api.types.is_numeric_dtype(s) else parse_numbers(s)[0]
            if n.notna().sum() > 3 and n.nunique() > 2:
                measures[str(c)] = n
        elif t.kind in ("category", "boolean"):
            if s.nunique(dropna=True) >= 2:
                cats[str(c)] = s.astype(object).where(s.notna(), "(boş)").astype(str)
    for c in df.columns:
        if str(c) in measures and df[c].nunique() <= 8 and pd.api.types.is_numeric_dtype(df[c]) and len(df) > 50:
            cats.setdefault(str(c), df[c].astype(str))
            measures.pop(str(c), None)
    return Prepared(dates, measures, cats, len(df))


def _primary_measure(m: dict[str, pd.Series]) -> str | None:
    if not m:
        return None
    for name in m:
        if MEASURE_HINT.search(name):
            return name
    return next(iter(m))


def _agg_for(name: str) -> tuple[str, str]:
    return ("sum", "Toplam") if SUM_HINT.search(name) else ("mean", "Ortalama")


def _pct(x: float) -> str:
    return f"%{x:.1f}".replace(".", ",")


# ------------------------------------------------------------------ BI özel göstergeler
def make_quality_gauge(score: float, grade: str, prev_score: float | None = None) -> go.Figure:
    """0-100 yarım daire kurumsal Veri Kalite Puanı göstergesi."""
    bar_color = "#10B981" if score >= 80 else "#F59E0B" if score >= 60 else "#EF4444"
    mode = "gauge+number+delta" if (prev_score is not None and abs(score - prev_score) >= 0.1) else "gauge+number"
    ind_kw = dict(
        mode=mode,
        value=float(score),
        number=dict(suffix=f"  ({grade})", font=dict(size=28, color="#FAFAFA", family="'JetBrains Mono', monospace")),
        gauge=dict(
            axis=dict(range=[0, 100], tickwidth=1, tickcolor="#27272A", tickvals=[0, 50, 65, 80, 90, 100]),
            bar=dict(color=bar_color, thickness=0.30),
            bgcolor="#111114",
            borderwidth=1,
            bordercolor="#222226",
            steps=[
                dict(range=[0, 50], color="rgba(239, 68, 68, 0.14)"),
                dict(range=[50, 65], color="rgba(245, 158, 11, 0.14)"),
                dict(range=[65, 80], color="rgba(161, 161, 170, 0.14)"),
                dict(range=[80, 100], color="rgba(16, 185, 129, 0.16)"),
            ],
            threshold=dict(line=dict(color="#FAFAFA", width=2), thickness=0.8, value=float(score)),
        ),
    )
    if mode.endswith("delta"):
        ind_kw["delta"] = dict(
            reference=float(prev_score),
            increasing=dict(color="#10B981"),
            decreasing=dict(color="#EF4444"),
            valueformat=".1f",
        )
    fig = go.Figure(go.Indicator(**ind_kw))
    fig.update_layout(
        template="plotly_dark",
        height=230,
        margin=dict(l=24, r=24, t=22, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, 'Segoe UI', sans-serif", color="#FAFAFA"),
    )
    return fig


def make_column_quality_heatmap(df: pd.DataFrame, analysis) -> go.Figure | None:
    """Sütun × Veri Kalitesi Boyutu (Tamlık, Geçerlilik, Tutarlılık, Aykırı Düzeyi) ısı matrisi."""
    if df.empty or df.shape[1] == 0:
        return None
    cols = list(df.columns)[:14]
    n_rows = max(1, len(df))
    inv_by_col = (
        analysis.invalid_cells.groupby("Sütun").size().to_dict()
        if not analysis.invalid_cells.empty else {}
    )
    dims = ["Tamlık", "Geçerlilik", "Tür Uyumu", "Aykırı Düzeyi", "Genel Sağlık"]
    z_rows, text_rows, y_labels = [], [], []
    for c in cols:
        p = analysis.profiles.get(c, {})
        t = analysis.types.get(c)
        completeness = max(0.0, 100.0 - float(p.get("eksik_oran", 0.0)))
        inv_cnt = int(inv_by_col.get(str(c), 0))
        validity = max(0.0, 100.0 - min(100.0, inv_cnt / n_rows * 100.0 * 2.5))
        consistency = 45.0 if (t and t.kind == "mixed") else (72.0 if (t and t.convertible_to) else 100.0)
        out_info = analysis.outliers.get(c)
        outlier_health = max(0.0, 100.0 - float(out_info["pct"]) * 2.0) if out_info else 100.0
        overall = completeness * 0.35 + validity * 0.30 + consistency * 0.20 + outlier_health * 0.15
        vals = [round(completeness, 1), round(validity, 1), round(consistency, 1), round(outlier_health, 1), round(overall, 1)]
        z_rows.append(vals)
        text_rows.append([f"%{v:.1f}".replace(".", ",") for v in vals])
        y_labels.append(str(c)[:24])

    fig = go.Figure(go.Heatmap(
        z=z_rows,
        x=dims,
        y=y_labels,
        zmin=40,
        zmax=100,
        colorscale=[
            [0.0, "#EF4444"],
            [0.45, "#F59E0B"],
            [0.75, "#06B6D4"],
            [1.0, "#10B981"],
        ],
        text=text_rows,
        texttemplate="%{text}",
        textfont=dict(size=11, color="#FFFFFF"),
        hovertemplate="<b>%{y}</b> — %{x}: <b>%{z:.1f}%</b><extra></extra>",
        xgap=3,
        ygap=3,
        showscale=False,
    ))
    fig.update_layout(yaxis=dict(autorange="reversed"))
    return _style(fig, height=max(260, 42 * len(cols) + 70))


def make_error_severity_chart(error_report) -> go.Figure | None:
    """Hata Dedektörü sonuçlarından hata türü dağılım grafiği üretir."""
    if error_report is None or not error_report.errors:
        return None
    df_e = pd.DataFrame([
        {"Tür": e.error_type, "Kayıt": e.affected_count, "Önem": e.severity}
        for e in error_report.errors
    ])
    grp = df_e.groupby("Tür", as_index=False)["Kayıt"].sum().sort_values("Kayıt", ascending=True).tail(10)
    fig = go.Figure(go.Bar(
        x=grp["Kayıt"],
        y=grp["Tür"],
        orientation="h",
        marker=dict(
            color=grp["Kayıt"],
            colorscale=[[0, "#06B6D4"], [0.5, "#F59E0B"], [1.0, "#EF4444"]],
            cornerradius=5,
        ),
        text=[fmt_int(v) for v in grp["Kayıt"]],
        textposition="outside",
    ))
    fig.update_layout(xaxis_title="Etkilenen Kayıt / Öğe", coloraxis_showscale=False)
    return _style(fig, height=max(260, 34 * len(grp) + 80))


# ------------------------------------------------------------------ tekil grafikler
def _time_line(p: Prepared, dcol: str, mcol: str, area: bool = False) -> ChartSpec | None:
    d, m = p.dates[dcol], p.measures[mcol]
    tmp = pd.DataFrame({"d": d, "m": m}).dropna()
    if len(tmp) < 5:
        return None
    span = (tmp["d"].max() - tmp["d"].min()).days
    if span < 1:
        return None
    freq, flabel = ("M", "Aylık") if span > 60 else ("D", "Günlük") if span > 7 else ("h", "Saatlik")
    agg, alabel = _agg_for(mcol)
    if freq == "M":
        key = tmp["d"].dt.to_period("M").dt.to_timestamp()
    elif freq == "D":
        key = tmp["d"].dt.normalize()
    else:
        key = tmp["d"].dt.floor("h")
    g = tmp.groupby(key)["m"].agg(agg).sort_index()
    if len(g) < 3:
        return None
    if area:
        y = g.cumsum() if agg == "sum" else g
        title = f"Kümülatif {mcol} Trendi ({flabel})" if agg == "sum" else f"{flabel} {alabel} {mcol} (Alan)"
        fig = go.Figure(go.Scatter(
            x=g.index, y=y.values, mode="lines", fill="tozeroy",
            fillcolor="rgba(6, 182, 212, 0.18)",
            line=dict(color=P["turquoise"], width=2.5), name=mcol,
        ))
        desc = f"{dcol} sütununa göre {mcol} değerinin {'birikimli toplamı' if agg == 'sum' else 'ortalaması'} zaman içindeki gelişimi."
        insight = f"Dönem sonunda {'kümülatif toplam' if agg == 'sum' else 'değer'} {fmt_num(y.iloc[-1], 0)} seviyesine ulaştı."
        kind, prio = "area", 22
    else:
        title = f"{flabel} {alabel} {mcol} Trendi"
        fig = go.Figure(go.Scatter(
            x=g.index, y=g.values, mode="lines+markers",
            fill="tozeroy", fillcolor="rgba(59, 130, 246, 0.12)",
            line=dict(color=P["blue"], width=2.8),
            marker=dict(size=6, color="#22D3EE", line=dict(width=1.5, color="#0A1426")),
            name=mcol,
        ))
        desc = f"{dcol} bazında {flabel.lower()} {alabel.lower()} {mcol} performansı."
        peak, low = g.idxmax(), g.idxmin()
        first, last = g.iloc[0], g.iloc[-1]
        chg = (last - first) / abs(first) * 100 if first else float("nan")
        insight = (
            f"Zirve dönem {peak:%m.%Y} ({fmt_num(g.max(), 0)}), en düşük dönem {low:%m.%Y} ({fmt_num(g.min(), 0)}). "
            if freq == "M" else f"En yüksek değer {peak:%d.%m.%Y} ({fmt_num(g.max(), 0)}). "
        )
        if np.isfinite(chg):
            yon = "artış" if chg >= 0 else "azalış"
            insight += f"İlk dönemden son döneme {_pct(abs(chg))} {yon} gerçekleşti."
        kind, prio = "line", 10
    fig.update_layout(xaxis_title=dcol, yaxis_title=f"{alabel} {mcol}")
    return ChartSpec(f"{kind}_{dcol}_{mcol}", kind, title, desc, insight, _style(fig), priority=prio)


def _category_bar(p: Prepared, ccol: str, mcol: str | None, priority: int = 12) -> ChartSpec | None:
    cat = p.cats[ccol]
    if mcol:
        agg, alabel = _agg_for(mcol)
        g = pd.DataFrame({"c": cat, "m": p.measures[mcol]}).dropna().groupby("c")["m"].agg(agg).sort_values(ascending=False)
        ylab, title = f"{alabel} {mcol}", f"{ccol} Bazında {alabel} {mcol} Performansı"
    else:
        g = cat.value_counts()
        ylab, title = "Kayıt Sayısı", f"{ccol} Kategori Dağılımı"
    g = g.head(12)
    if len(g) < 2:
        return None
    fig = go.Figure(go.Bar(
        x=g.index.astype(str),
        y=g.values,
        marker=dict(
            color=g.values,
            colorscale=[[0.0, "#1D4ED8"], [0.55, "#3B82F6"], [1.0, "#06B6D4"]],
            cornerradius=6,
        ),
        text=[fmt_num(v, 0) for v in g.values],
        textposition="outside",
    ))
    fig.update_layout(xaxis_title=ccol, yaxis_title=ylab, coloraxis_showscale=False)
    share = g.iloc[0] / g.sum() * 100 if g.sum() else 0
    insight = f"Lider kategori '{g.index[0]}' ({fmt_num(g.iloc[0], 0)}) toplamın {_pct(share)}'ini oluşturuyor; en düşük '{g.index[-1]}'."
    return ChartSpec(f"bar_{ccol}_{mcol}", "bar", title, f"{ccol} kırılımında performans karşılaştırması (ilk {len(g)}).", insight, _style(fig), priority=priority)


def _pie(p: Prepared, ccol: str, donut: bool = True, priority: int = 16) -> ChartSpec | None:
    vc = p.cats[ccol].value_counts()
    if len(vc) < 2:
        return None
    top = vc.head(8)
    if len(vc) > 8:
        top = pd.concat([top, pd.Series({"Diğer": vc.iloc[8:].sum()})])
    fig = go.Figure(go.Pie(
        labels=top.index.astype(str),
        values=top.values,
        hole=0.62 if donut else 0.0,
        textinfo="percent",
        textposition="inside",
        marker=dict(colors=C, line=dict(color=P["navy"], width=2)),
    ))
    if donut:
        fig.add_annotation(
            text=f"<b>{fmt_int(int(top.sum()))}</b><br><span style='font-size:11px;color:#94A3B8'>Toplam</span>",
            x=0.5, y=0.5, showarrow=False, font=dict(size=16, color="#F8FAFC"),
        )
    fig.update_layout(showlegend=True, legend=dict(orientation="v", yanchor="middle", y=0.5))
    lead = top.index[0]
    kind = "donut" if donut else "pie"
    return ChartSpec(
        f"{kind}_{ccol}", kind,
        f"{ccol} Pay Dağılımı" + (" (Donut)" if donut else ""),
        f"{ccol} kategorilerinin toplam kayıt içindeki oransal ağırlığı.",
        f"'{lead}' {_pct(top.iloc[0] / top.sum() * 100)} pay ile ilk sırada yer alıyor; toplam {len(vc)} benzersiz kategori mevcut.",
        _style(fig),
        priority=priority,
    )


def _hist(p: Prepared, mcol: str, priority: int = 26) -> ChartSpec | None:
    x = p.measures[mcol].dropna()
    if len(x) < 8 or x.nunique() < 4:
        return None
    lo, hi = x.quantile(0.005), x.quantile(0.995)
    xr = x[(x >= lo) & (x <= hi)] if hi > lo else x
    counts, edges = np.histogram(xr, bins=min(36, max(8, int(np.sqrt(len(xr))))))
    centers = (edges[:-1] + edges[1:]) / 2
    fig = go.Figure(go.Bar(
        x=centers, y=counts, marker=dict(color="#3B82F6", line=dict(width=0)),
        width=(edges[1] - edges[0]) * 0.92,
    ))
    fig.add_vline(x=float(x.median()), line_dash="dash", line_color="#22D3EE", annotation_text="Medyan")
    fig.add_vline(x=float(x.mean()), line_dash="dot", line_color="#F59E0B", annotation_text="Ortalama")
    fig.update_layout(xaxis_title=mcol, yaxis_title="Kayıt Frekansı", bargap=0.04)
    skew = x.skew()
    shape = "sağa çarpık (yüksek uç değerler mevcut)" if skew > 1 else "sola çarpık" if skew < -1 else "dengeli/simetriğe yakın"
    return ChartSpec(
        f"hist_{mcol}", "histogram", f"{mcol} Dağılım Histogramı",
        f"{mcol} sayısal değerlerinin yoğunluk dağılımı.",
        f"Dağılım {shape}. Ortalama: {fmt_num(x.mean())} • Medyan: {fmt_num(x.median())} • Std: {fmt_num(x.std())}.",
        _style(fig),
        priority=priority,
    )


def _box_by_cat(p: Prepared, ccol: str, mcol: str) -> ChartSpec | None:
    tmp = pd.DataFrame({"c": p.cats[ccol], "m": p.measures[mcol]}).dropna()
    top = tmp["c"].value_counts().head(8).index
    tmp = sample_df(tmp[tmp["c"].isin(top)], config.CHART_SAMPLE_ROWS)
    if len(top) < 2 or len(tmp) < 10:
        return None
    fig = px.box(tmp, x="c", y="m", color="c", color_discrete_sequence=C, points="outliers")
    fig.update_layout(showlegend=False, xaxis_title=ccol, yaxis_title=mcol)
    med = tmp.groupby("c")["m"].median().sort_values(ascending=False)
    return ChartSpec(
        f"box_{ccol}_{mcol}", "box", f"{ccol} Kırılımında {mcol} Kutu Grafiği (Box Plot)",
        f"Kategorilere göre {mcol} medyan, çeyreklik aralık ve aykırı değer karşılaştırması.",
        f"En yüksek medyan '{med.index[0]}' ({fmt_num(med.iloc[0])}), en düşük '{med.index[-1]}' ({fmt_num(med.iloc[0 if len(med) == 1 else -1])}).",
        _style(fig),
        priority=28,
    )


def _box_numeric(p: Prepared) -> ChartSpec | None:
    cols = list(p.measures)[:6]
    if not cols:
        return None
    fig = go.Figure()
    for i, c in enumerate(cols):
        x = sample_df(p.measures[c].dropna().to_frame("v"), config.CHART_SAMPLE_ROWS)["v"]
        fig.add_trace(go.Box(y=x, name=c, marker_color=C[i % len(C)], boxpoints="outliers"))
    fig.update_layout(showlegend=False, yaxis_title="Değer")
    return ChartSpec(
        "box_numeric", "box", "Sayısal Değişkenler Kutu Grafiği (Box Plot)",
        "Sayısal sütunların çeyreklik yayılımı ve uç noktaları.",
        "Kutu bıyık sınırlarının dışındaki noktalar potansiyel aykırı değerleri temsil eder.",
        _style(fig),
        priority=30,
    )


def _scatter(p: Prepared, a: str, b: str, r: float, color_cat: str | None) -> ChartSpec | None:
    tmp = pd.DataFrame({"x": p.measures[a], "y": p.measures[b]})
    if color_cat:
        tmp["c"] = p.cats[color_cat]
        top = tmp["c"].value_counts().head(6).index
        tmp["c"] = tmp["c"].where(tmp["c"].isin(top), "Diğer")
    tmp = sample_df(tmp.dropna(subset=["x", "y"]), config.CHART_SAMPLE_ROWS)
    if len(tmp) < 10:
        return None
    fig = px.scatter(
        tmp, x="x", y="y", color="c" if color_cat else None,
        opacity=0.72, color_discrete_sequence=C,
        labels={"x": a, "y": b, "c": color_cat or ""},
    )
    try:
        k, b0 = np.polyfit(tmp["x"].astype(float), tmp["y"].astype(float), 1)
        xs = np.array([tmp["x"].min(), tmp["x"].max()], dtype=float)
        fig.add_trace(go.Scatter(x=xs, y=k * xs + b0, mode="lines", name="Eğilim Doğrusu", line=dict(color="#22D3EE", dash="dash", width=2)))
    except Exception:
        pass
    yon = "pozitif" if r > 0 else "negatif"
    guc = "çok güçlü" if abs(r) >= .8 else "güçlü" if abs(r) >= .6 else "orta düzeyde" if abs(r) >= .4 else "zayıf"
    return ChartSpec(
        f"scatter_{a}_{b}", "scatter", f"{a} ↔ {b} İlişki Analizi (Scatter)",
        f"İki sayısal değişken arasındaki doğrusal eğilim ve dağılım.",
        f"Pearson korelasyonu r = {fmt_num(r)} ({guc} {yon} ilişki).",
        _style(fig),
        priority=32,
    )


def _corr_heatmap(p: Prepared) -> ChartSpec | None:
    cols = list(p.measures)[:14]
    if len(cols) < 2:
        return None
    mat = pd.DataFrame({c: p.measures[c] for c in cols})
    mat = sample_df(mat, config.ANALYSIS_SAMPLE_ROWS)
    corr = mat.corr()
    fig = go.Figure(go.Heatmap(
        z=corr.values, x=corr.columns, y=corr.columns, zmin=-1, zmax=1,
        colorscale=[[0.0, "#EF4444"], [0.5, "#0F1D35"], [1.0, "#06B6D4"]],
        text=np.round(corr.values, 2), texttemplate="%{text}",
        hovertemplate="%{x} × %{y}: %{z:.2f}<extra></extra>",
        xgap=2, ygap=2,
    ))
    fig.update_layout(yaxis=dict(autorange="reversed"))
    iu = np.triu_indices(len(cols), 1)
    vals = corr.values[iu]
    if len(vals) and np.isfinite(vals).any():
        k = int(np.nanargmax(np.abs(vals)))
        a, b = cols[iu[0][k]], cols[iu[1][k]]
        ins = f"En güçlü doğrusal ilişki '{a}' ile '{b}' sütunları arasında (r = {fmt_num(vals[k])})."
    else:
        ins = "Sayısal değişkenler arasında belirgin doğrusal korelasyon saptanmadı."
    return ChartSpec(
        "corr_matrix", "heatmap", "Korelasyon Matrisi",
        "Sayısal değişkenler arasındaki Pearson korelasyon katsayıları (−1 ile +1).",
        ins, _style(fig, 390), priority=34,
    )


def _cat_heatmap(p: Prepared, a: str, b: str) -> ChartSpec | None:
    ta, tb = p.cats[a], p.cats[b]
    topa, topb = ta.value_counts().head(10).index, tb.value_counts().head(10).index
    ct = pd.crosstab(ta, tb).loc[topa, topb]
    if ct.shape[0] < 2 or ct.shape[1] < 2:
        return None
    fig = go.Figure(go.Heatmap(
        z=ct.values, x=ct.columns.astype(str), y=ct.index.astype(str),
        colorscale=[[0, "#0A1426"], [0.5, "#1D4ED8"], [1, "#22D3EE"]],
        text=ct.values, texttemplate="%{text}", xgap=2, ygap=2,
    ))
    fig.update_layout(xaxis_title=b, yaxis_title=a, yaxis=dict(autorange="reversed"))
    idx = np.unravel_index(np.argmax(ct.values), ct.shape)
    return ChartSpec(
        f"heat_{a}_{b}", "heatmap", f"{a} × {b} Çapraz Yoğunluk Matrisi",
        "İki kategorik boyutun kesişim kayıt sayıları.",
        f"En yoğun kesişim: '{ct.index[idx[0]]}' × '{ct.columns[idx[1]]}' ({int(ct.values[idx])} kayıt).",
        _style(fig), priority=42,
    )


def _month_cat_heatmap(p: Prepared, dcol: str, ccol: str, mcol: str) -> ChartSpec | None:
    tmp = pd.DataFrame({"d": p.dates[dcol], "c": p.cats[ccol], "m": p.measures[mcol]}).dropna()
    if (tmp["d"].max() - tmp["d"].min()).days < 60:
        return None
    top = tmp["c"].value_counts().head(10).index
    tmp = tmp[tmp["c"].isin(top)]
    agg, alabel = _agg_for(mcol)
    pv = tmp.assign(ay=tmp["d"].dt.to_period("M").astype(str)).pivot_table(index="c", columns="ay", values="m", aggfunc=agg)
    if pv.shape[0] < 2 or pv.shape[1] < 3:
        return None
    fig = go.Figure(go.Heatmap(
        z=pv.values, x=pv.columns, y=pv.index.astype(str),
        colorscale=[[0, "#0A1426"], [0.5, "#2563EB"], [1, "#06B6D4"]],
        hovertemplate="%{y} / %{x}: %{z:,.0f}<extra></extra>", xgap=2, ygap=2,
    ))
    fig.update_layout(xaxis_title="Dönem (Ay)", yaxis_title=ccol, yaxis=dict(autorange="reversed"))
    return ChartSpec(
        f"heat_{dcol}_{ccol}", "heatmap", f"Dönemsel {ccol} Performans Matrisi ({alabel} {mcol})",
        f"{ccol} kırılımında aylık {alabel.lower()} {mcol} yoğunluğu.",
        f"Zirve hücre: '{pv.stack().idxmax()[0]}' – {pv.stack().idxmax()[1]} ({fmt_num(pv.stack().max(), 0)}).",
        _style(fig), priority=38,
    )


def _outlier_charts(df_measures: dict[str, pd.Series]) -> list[ChartSpec]:
    rows = []
    for c, s in df_measures.items():
        b = iqr_bounds(s)
        if b is None:
            continue
        n = int(((s < b[0]) | (s > b[1])).sum())
        if n:
            rows.append((c, n, n / s.notna().sum() * 100))
    if not rows:
        return []
    rows.sort(key=lambda r: -r[2])
    out = []
    fig = go.Figure(go.Bar(
        x=[r[0] for r in rows[:12]], y=[r[2] for r in rows[:12]],
        marker=dict(color="#F59E0B", cornerradius=5),
        text=[f"{r[1]}" for r in rows[:12]], textposition="outside",
    ))
    fig.update_layout(xaxis_title="Sütun", yaxis_title="Aykırı Değer Oranı (%)")
    out.append(ChartSpec(
        "outlier_summary", "outlier", "Aykırı Değer (Anomali) Dağılımı",
        "IQR (1,5×) sınırlarını aşan olağan dışı değerlerin sütunlara göre oranı.",
        f"En yüksek anomali yoğunluğu '{rows[0][0]}' sütununda ({rows[0][1]} kayıt, {_pct(rows[0][2])}).",
        _style(fig), priority=45,
    ))
    c = rows[0][0]
    s = sample_df(df_measures[c].dropna().to_frame("v"), config.CHART_SAMPLE_ROWS)["v"]
    b = iqr_bounds(df_measures[c])
    is_out = (s < b[0]) | (s > b[1])
    fig2 = go.Figure()
    fig2.add_trace(go.Scatter(x=s.index[~is_out], y=s[~is_out], mode="markers", name="Normal", marker=dict(color="#3B82F6", size=5, opacity=.6)))
    fig2.add_trace(go.Scatter(x=s.index[is_out], y=s[is_out], mode="markers", name="Aykırı", marker=dict(color="#EF4444", size=8, symbol="diamond")))
    fig2.add_hline(y=b[1], line_dash="dash", line_color="#F59E0B")
    fig2.add_hline(y=b[0], line_dash="dash", line_color="#F59E0B")
    fig2.update_layout(xaxis_title="Kayıt İndeksi", yaxis_title=c)
    out.append(ChartSpec(
        f"outlier_{c}", "outlier", f"{c} — Olağan Dışı Değer Noktaları",
        "Kırmızı elmas noktalar normal IQR bandının dışındaki kayıtları gösterir.",
        f"Beklenen aralık [{fmt_num(b[0])}, {fmt_num(b[1])}]; sınır dışı {int(is_out.sum())} kayıt saptandı.",
        _style(fig2), priority=48,
    ))
    return out


def _missing_chart(df: pd.DataFrame) -> ChartSpec | None:
    miss = df.isna().mean().mul(100)
    miss = miss[miss > 0].sort_values(ascending=False).head(15)
    if miss.empty:
        return None
    fig = go.Figure(go.Bar(
        x=miss.values, y=miss.index.astype(str), orientation="h",
        marker=dict(
            color=miss.values,
            colorscale=[[0, "#06B6D4"], [0.4, "#F59E0B"], [1.0, "#EF4444"]],
            cornerradius=5,
        ),
        text=[f"%{v:.1f}".replace(".", ",") for v in miss.values], textposition="outside",
    ))
    fig.update_layout(xaxis_title="Eksik Veri Oranı (%)", yaxis=dict(autorange="reversed"), coloraxis_showscale=False)
    return ChartSpec(
        "missing", "bar", "Veri Kalitesi: Sütun Bazlı Eksik Veri Dağılımı",
        "Boş hücre içeren sütunların yüzdesel eksiklik dağılımı.",
        f"En yüksek eksik veri oranı '{miss.index[0]}' sütununda ({_pct(miss.iloc[0])}).",
        _style(fig), priority=44,
    )


# ------------------------------------------------------------------ ana giriş
def generate_charts(
    df: pd.DataFrame,
    types: dict[str, ColumnType] | None = None,
    max_charts: int = 24,
    error_report=None,
) -> list[ChartSpec]:
    """Dosya içeriğine uygun grafikleri otomatik seçer ve önem sırasına göre döndürür."""
    if len(df) < 2 or df.shape[1] == 0:
        return []
    p = prepare(df, types)
    charts: list[ChartSpec] = []

    def add(c: ChartSpec | None) -> None:
        if c is not None:
            charts.append(c)

    mcol = _primary_measure(p.measures)
    dcol = next(iter(p.dates), None)
    cats = sorted(p.cats, key=lambda c: (p.cats[c].nunique() > 12, p.cats[c].nunique()))

    if dcol and mcol:
        add(_time_line(p, dcol, mcol))
        add(_time_line(p, dcol, mcol, area=True))
        others = [m for m in p.measures if m != mcol][:1]
        for m in others:
            ch = _time_line(p, dcol, m)
            if ch:
                ch.priority = 24
                add(ch)
    elif dcol:
        d = p.dates[dcol].dropna()
        span = (d.max() - d.min()).days
        if span > 1:
            g = d.dt.to_period("M" if span > 60 else "D").value_counts().sort_index()
            g.index = g.index.to_timestamp()
            if len(g) >= 3:
                fig = go.Figure(go.Scatter(
                    x=g.index, y=g.values, mode="lines+markers",
                    fill="tozeroy", fillcolor="rgba(59, 130, 246, 0.14)",
                    line=dict(color=C[0], width=2.5),
                ))
                fig.update_layout(xaxis_title=dcol, yaxis_title="Kayıt Sayısı")
                add(ChartSpec(
                    "ts_count", "line", f"Zaman Serisi Kayıt Hacmi ({dcol})",
                    "Tarih sütununa göre dönemsel kayıt yoğunluğu.",
                    f"En yoğun dönem {g.idxmax():%d.%m.%Y} ({int(g.max())} kayıt).",
                    _style(fig), priority=14,
                ))

    if cats:
        add(_category_bar(p, cats[0], mcol, priority=12))
        c_don = next((c for c in cats if 2 <= p.cats[c].nunique() <= 10), cats[0])
        add(_pie(p, c_don, donut=True, priority=16))
        if len(cats) > 1:
            add(_category_bar(p, cats[1], mcol, priority=20))
            if 2 <= p.cats[cats[1]].nunique() <= 7 and cats[1] != c_don:
                add(_pie(p, cats[1], donut=False, priority=36))

    for i_m, m in enumerate(list(p.measures)[:3]):
        add(_hist(p, m, priority=25 + i_m * 4))

    if cats and mcol:
        add(_box_by_cat(p, cats[0], mcol))
    elif p.measures:
        add(_box_numeric(p))

    if len(p.measures) >= 2:
        names = list(p.measures)[:15]
        mat = sample_df(pd.DataFrame({c: p.measures[c] for c in names}), config.ANALYSIS_SAMPLE_ROWS).corr()
        pairs = []
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                v = mat.iloc[i, j]
                if pd.notna(v) and abs(v) >= 0.3 and abs(v) < 0.9999:
                    pairs.append((abs(v), v, names[i], names[j]))
        for _a, v, a, b in sorted(pairs, reverse=True)[:2]:
            add(_scatter(p, a, b, float(v), cats[0] if cats and p.cats[cats[0]].nunique() <= 6 else None))
        if len(names) >= 3 or pairs:
            add(_corr_heatmap(p))

    if len(cats) >= 2:
        add(_cat_heatmap(p, cats[0], cats[1]))
    if dcol and cats and mcol:
        add(_month_cat_heatmap(p, dcol, cats[0], mcol))

    add(_missing_chart(df))
    if error_report is not None and getattr(error_report, "errors", None):
        err_fig = make_error_severity_chart(error_report)
        if err_fig is not None:
            top_e = error_report.errors[0]
            add(ChartSpec(
                "error_dist", "bar", "Veri Kalitesi: Tespit Edilen Hata Dağılımı",
                "Hata Dedektörü tarafından saptanan sorun türlerinin etkilenen kayıt sayıları.",
                f"Toplam {fmt_int(error_report.total_affected)} etkilenen öğe; en kritik başlık: '{top_e.error_type}' ({top_e.column}).",
                err_fig, priority=43,
            ))

    for c in _outlier_charts(p.measures):
        add(c)

    charts.sort(key=lambda c: c.priority)
    return charts[:max_charts]
