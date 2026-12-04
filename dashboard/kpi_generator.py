"""KPI kartı verileri (yüklenen verinin gerçek metrikleri + önceki durumla karşılaştırma)."""
from __future__ import annotations

from core.data_analyzer import AnalysisResult
from utils.helpers import fmt_int


def _fallback_error_count(analysis: AnalysisResult) -> int:
    return int(
        len(analysis.invalid_cells)
        + len(analysis.integrity)
        + len(analysis.bad_names)
        + sum(o["count"] for o in analysis.outliers.values())
    )


def build_kpis(
    analysis: AnalysisResult,
    cleaned_total: int | None = None,
    *,
    error_count: int | None = None,
    error_groups: int | None = None,
    prev_analysis: AnalysisResult | None = None,
    prev_error_count: int | None = None,
) -> list[dict]:
    """6 kurumsal KPI kartı üretir ve önceki durum varsa değişim rozetlerini (delta) hesaplar."""
    o = analysis.overview
    q = analysis.quality
    miss = float(o["missing_pct"])
    dups = int(o["duplicates"])
    err_n = _fallback_error_count(analysis) if error_count is None else int(error_count)
    score = float(q["score"])

    # Önceki durumla karşılaştırma (temizleme / düzenleme yapıldıysa)
    d_rows = d_cols = d_miss = d_dups = d_errs = d_score = None
    dt_rows = dt_cols = dt_miss = dt_dups = dt_errs = dt_score = "info"

    if prev_analysis is not None:
        po = prev_analysis.overview
        pq = prev_analysis.quality
        p_err = _fallback_error_count(prev_analysis) if prev_error_count is None else int(prev_error_count)

        diff_r = o["rows"] - po["rows"]
        if diff_r != 0:
            d_rows = f"{'▲ +' if diff_r > 0 else '▼ '}{fmt_int(diff_r)} kayıt"
            dt_rows = "info"

        diff_c = o["cols"] - po["cols"]
        if diff_c != 0:
            d_cols = f"{'▲ +' if diff_c > 0 else '▼ '}{diff_c} sütun"
            dt_cols = "info"

        diff_m = miss - float(po["missing_pct"])
        if abs(diff_m) >= 0.01:
            d_miss = f"{'▼ ' if diff_m < 0 else '▲ +'}{abs(diff_m):.2f} puan".replace(".", ",")
            dt_miss = "good" if diff_m < 0 else "bad"

        diff_d = dups - int(po["duplicates"])
        if diff_d != 0:
            d_dups = f"{'▼ ' if diff_d < 0 else '▲ +'}{fmt_int(abs(diff_d))} kayıt"
            dt_dups = "good" if diff_d < 0 else "bad"

        diff_e = err_n - p_err
        if diff_e != 0:
            d_errs = f"{'▼ ' if diff_e < 0 else '▲ +'}{fmt_int(abs(diff_e))} hata"
            dt_errs = "good" if diff_e < 0 else "bad"

        diff_s = score - float(pq["score"])
        if abs(diff_s) >= 0.1:
            d_score = f"{'▲ +' if diff_s > 0 else '▼ '}{diff_s:.1f} puan".replace(".", ",")
            dt_score = "good" if diff_s > 0 else "bad"

    err_sub = (
        f"{error_groups} farklı kural ihlali"
        if error_groups is not None and error_groups > 0
        else ("Kritik/uyarı bulunmadı" if err_n == 0 else (f"{fmt_int(cleaned_total)} öğe temizlendi" if cleaned_total else "inceleme bekliyor"))
    )

    return [
        {
            "label": "Toplam Kayıt",
            "value": fmt_int(o["rows"]),
            "sub": f"{o['memory_mb']:.1f} MB bellek alanı".replace(".", ","),
            "tone": "blue",
            "icon": "📊",
            "svg": "database",
            "delta": d_rows,
            "delta_tone": dt_rows,
            "progress": 100.0 if o["rows"] > 0 else 0.0,
        },
        {
            "label": "Toplam Sütun",
            "value": fmt_int(o["cols"]),
            "sub": f"{o['numeric_cols']} sayısal • {max(0, o['cols'] - o['numeric_cols'])} diğer",
            "tone": "cyan",
            "icon": "🧱",
            "svg": "columns",
            "delta": d_cols,
            "delta_tone": dt_cols,
            "progress": min(100.0, o["numeric_cols"] / max(1, o["cols"]) * 100.0),
        },
        {
            "label": "Eksik Veri Oranı",
            "value": f"%{miss:.2f}".replace(".", ","),
            "sub": f"{fmt_int(o['missing_cells'])} boş hücre",
            "tone": "good" if miss < 2 else "warn" if miss < 10 else "bad",
            "icon": "🕳️",
            "svg": "missing",
            "delta": d_miss,
            "delta_tone": dt_miss,
            "progress": max(0.0, 100.0 - miss),
        },
        {
            "label": "Yinelenen Kayıt",
            "value": fmt_int(dups),
            "sub": f"%{dups / max(1, o['rows']) * 100:.2f} tekrar oranı".replace(".", ","),
            "tone": "good" if dups == 0 else "warn" if dups / max(1, o["rows"]) < 0.05 else "bad",
            "icon": "🧬",
            "svg": "duplicate",
            "delta": d_dups,
            "delta_tone": dt_dups,
            "progress": max(0.0, 100.0 - (dups / max(1, o["rows"]) * 100.0)),
        },
        {
            "label": "Tespit Edilen Hata",
            "value": fmt_int(err_n),
            "sub": err_sub,
            "tone": "good" if err_n == 0 else "warn" if err_n < 15 else "bad",
            "icon": "🛡️",
            "svg": "alert",
            "delta": d_errs,
            "delta_tone": dt_errs,
            "progress": 100.0 if err_n == 0 else max(8.0, 100.0 - min(92.0, err_n / max(1, o["rows"]) * 100.0)),
        },
        {
            "label": "Veri Kalite Puanı",
            "value": f"{score:.0f}/100",
            "sub": f"Seviye: {q['grade']} ({'Mükemmel' if score >= 90 else 'İyi' if score >= 80 else 'Orta' if score >= 65 else 'Riskli'})",
            "tone": "good" if score >= 80 else "warn" if score >= 60 else "bad",
            "icon": "🏅",
            "svg": "shield",
            "delta": d_score,
            "delta_tone": dt_score,
            "progress": score,
        },
    ]
