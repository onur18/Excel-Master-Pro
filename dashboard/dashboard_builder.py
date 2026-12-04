"""Dashboard bileşenlerini (KPI, Akıllı Analiz Yorumları, Kategori Özeti, Grafikler) bir araya getirir."""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from core.data_analyzer import AnalysisResult
from dashboard.chart_generator import ChartSpec, generate_charts, prepare, _primary_measure, _agg_for
from dashboard.kpi_generator import build_kpis
from utils.helpers import fmt_int, fmt_num


@dataclass
class Dashboard:
    title: str
    kpis: list[dict]
    charts: list[ChartSpec] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    insights: list[dict] = field(default_factory=list)
    top_categories: list[dict] = field(default_factory=list)


def generate_smart_insights(
    df: pd.DataFrame,
    analysis: AnalysisResult,
    error_report=None,
    prev_analysis: AnalysisResult | None = None,
) -> list[dict]:
    """Gerçek veri istatistiklerine dayalı kurumsal analiz yorumları üretir."""
    out: list[dict] = []
    ov = analysis.overview
    q = analysis.quality
    rows = ov["rows"]
    if rows == 0:
        return [{"level": "warn", "text": "Veri setinde analiz edilecek kayıt bulunmuyor."}]

    # 1. Önceki durumla karşılaştırma (temizleme yapıldıysa)
    if prev_analysis is not None:
        diff_q = float(q["score"]) - float(prev_analysis.quality["score"])
        if diff_q >= 0.5:
            out.append({
                "level": "good",
                "text": (
                    f"Uygulanan temizleme işlemleriyle veri kalite puanı "
                    f"{fmt_num(prev_analysis.quality['score'], 1)} seviyesinden {fmt_num(q['score'], 1)}/100 seviyesine yükseldi."
                ),
            })

    # 2. Eksik veri analizi yorumu
    miss_pct = float(ov["missing_pct"])
    if miss_pct >= 20.0:
        worst_c = max(analysis.profiles.items(), key=lambda kv: kv[1]["eksik_oran"])[0] if analysis.profiles else ""
        out.append({
            "level": "bad",
            "text": (
                f"Veri setinde %{miss_pct:.1f} eksik veri bulunuyor (en yüksek '{worst_c}' sütununda). "
                f"Bu durum analiz sonuçlarının güvenilirliğini etkileyebilir."
            ).replace(".", ",", 1),
        })
    elif miss_pct >= 2.0:
        worst_c, wp = max(analysis.profiles.items(), key=lambda kv: kv[1]["eksik_oran"])
        out.append({
            "level": "warn",
            "text": (
                f"Veri setinde toplam %{miss_pct:.1f} ({fmt_int(ov['missing_cells'])} hücre) eksik veri tespit edildi; "
                f"eksiklik en çok '{worst_c}' (%{wp['eksik_oran']:.1f}) alanında yoğunlaşıyor."
            ).replace(".", ","),
        })
    elif miss_pct == 0:
        out.append({
            "level": "good",
            "text": "Veri setinde boş hücre bulunmuyor (%100 veri tamlığı sağlandı).",
        })

    # 3. Kategori / satış yoğunlaşması yorumu
    prep = prepare(df, analysis.types)
    mcol = _primary_measure(prep.measures)
    if prep.cats:
        ccol = next(iter(prep.cats))
        if mcol:
            agg, _ = _agg_for(mcol)
            grp = pd.DataFrame({"c": prep.cats[ccol], "m": prep.measures[mcol]}).dropna().groupby("c")["m"].agg(agg).sort_values(ascending=False)
            if len(grp) >= 2 and grp.sum() > 0:
                share = float(grp.iloc[0] / grp.sum() * 100)
                if share >= 35:
                    out.append({
                        "level": "info",
                        "text": (
                            f"{mcol} hacminin büyük bölümü (%{share:.1f}) '{grp.index[0]}' ({ccol}) kategorisinde yoğunlaşıyor."
                        ).replace(".", ","),
                    })
                else:
                    out.append({
                        "level": "info",
                        "text": (
                            f"'{ccol}' kırılımında en yüksek {mcol} katkısı %{share:.1f} pay ile '{grp.index[0]}' grubuna ait."
                        ).replace(".", ","),
                    })
        else:
            vc = prep.cats[ccol].value_counts()
            if len(vc) >= 2:
                share = float(vc.iloc[0] / vc.sum() * 100)
                out.append({
                    "level": "info",
                    "text": f"Kayıtların %{share:.1f}'lik bölümü '{vc.index[0]}' ({ccol}) kategorisinde toplanıyor.".replace(".", ","),
                })

    # 4. Aykırı / olağan dışı yüksek değerler yorumu
    if analysis.outliers:
        top_out_col, top_out = max(analysis.outliers.items(), key=lambda kv: kv[1]["count"])
        if top_out["count"] > 0:
            p_num = analysis.profiles.get(top_out_col, {}).get("sayısal", {})
            max_v = fmt_num(p_num.get("max", 0)) if p_num else ""
            out.append({
                "level": "warn",
                "text": (
                    f"'{top_out_col}' sütununda olağan dışı uç değerler ({fmt_int(top_out['count'])} aykırı kayıt"
                    + (f", maks: {max_v}" if max_v else "")
                    + ") tespit edildi."
                ),
            })

    # 5. Yinelenen kayıtlar ve Hata Dedektörü özeti
    if ov["duplicates"] > 0:
        dup_pct = ov["duplicates"] / max(1, rows) * 100
        out.append({
            "level": "warn" if dup_pct < 5 else "bad",
            "text": f"Tabloda {fmt_int(ov['duplicates'])} adet birebir yinelenen kayıt (%{dup_pct:.1f}) bulundu; toplamlarda çift sayıma yol açabilir.".replace(".", ","),
        })

    if error_report is not None and error_report.errors:
        sc = error_report.severity_counts
        if sc["Kritik"] or sc["Yüksek"]:
            out.append({
                "level": "bad" if sc["Kritik"] else "warn",
                "text": (
                    f"Hata Dedektörü {sc['Kritik']} kritik ve {sc['Yüksek']} yüksek öncelikli kural ihlali saptadı "
                    f"(toplam {fmt_int(error_report.total_affected)} etkilenen öğe)."
                ),
            })

    # 6. Güçlü korelasyon yorumu
    if analysis.top_correlations:
        tc = analysis.top_correlations[0]
        if abs(tc["r"]) >= 0.65:
            out.append({
                "level": "info",
                "text": f"'{tc['a']}' ile '{tc['b']}' arasında {tc['güç']} {tc['yön']} korelasyon (r = {fmt_num(tc['r'])}) mevcut.",
            })

    return out[:6]


def extract_top_categories(df: pd.DataFrame, analysis: AnalysisResult) -> list[dict]:
    """Genel Bakış kartı için en önemli kategorik sütunun yüzde dağılımını hesaplar."""
    prep = prepare(df, analysis.types)
    if not prep.cats:
        return []
    ccol = next(iter(prep.cats))
    mcol = _primary_measure(prep.measures)
    if mcol and _agg_for(mcol)[0] == "sum":
        grp = pd.DataFrame({"c": prep.cats[ccol], "m": prep.measures[mcol]}).dropna().groupby("c")["m"].sum().sort_values(ascending=False)
        tot = float(grp.sum()) or 1.0
        return [
            {"column": ccol, "metric": mcol, "name": str(k), "value": fmt_num(v, 0), "pct": round(float(v / tot * 100), 1)}
            for k, v in grp.head(5).items()
        ]
    vc = prep.cats[ccol].value_counts()
    tot = float(vc.sum()) or 1.0
    return [
        {"column": ccol, "metric": "Kayıt", "name": str(k), "value": fmt_int(int(v)), "pct": round(float(v / tot * 100), 1)}
        for k, v in vc.head(5).items()
    ]


def build_dashboard(
    df: pd.DataFrame,
    analysis: AnalysisResult,
    title: str = "Veri Dashboard",
    cleaned_total: int = 0,
    *,
    error_report=None,
    prev_analysis: AnalysisResult | None = None,
    prev_error_count: int | None = None,
) -> Dashboard:
    err_cnt = error_report.total_affected if error_report is not None else None
    err_grps = error_report.total_groups if error_report is not None else None
    kpis = build_kpis(
        analysis,
        cleaned_total,
        error_count=err_cnt,
        error_groups=err_grps,
        prev_analysis=prev_analysis,
        prev_error_count=prev_error_count,
    )
    charts = generate_charts(df, analysis.types, error_report=error_report)
    insights = generate_smart_insights(df, analysis, error_report=error_report, prev_analysis=prev_analysis)
    top_cats = extract_top_categories(df, analysis)
    notes = []
    if analysis.sampled:
        notes.append("Büyük veri modu aktif: ağır istatistikler ve grafikler temsili örneklem üzerinden hesaplandı.")
    if not charts:
        notes.append("Bu veri seti için otomatik grafik üretilebilecek yeterli sayısal/kategorik/tarih sütunu bulunamadı.")
    return Dashboard(title, kpis, charts, notes, insights, top_cats)
