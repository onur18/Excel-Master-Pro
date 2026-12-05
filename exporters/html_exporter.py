"""Dashboard'u tek dosyalık, çevrimdışı çalışan kurumsal SaaS BI HTML raporu olarak dışa aktarır."""
from __future__ import annotations

import copy
import html
from datetime import datetime

import plotly.io as pio

import config
from dashboard.dashboard_builder import Dashboard
from utils import i18n

CSS = """
*{box-sizing:border-box}
body{margin:0;font-family:Inter,'Segoe UI',system-ui,sans-serif;background:radial-gradient(1200px 600px at 80% -5%,#132748 0%,#070E1B 60%);color:#F1F5F9;line-height:1.5}
header{padding:26px 40px;background:rgba(10,20,38,.92);border-bottom:1px solid #1E3456;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:14px}
.brand-row{display:flex;align-items:center;gap:14px}
.logo-box{width:42px;height:42px;border-radius:12px;background:linear-gradient(135deg,#3B82F6,#06B6D4);display:flex;align-items:center;justify-content:center;font-size:20px;font-weight:700;color:#fff;box-shadow:0 6px 20px rgba(6,182,212,.3)}
h1{margin:0;font-size:23px;letter-spacing:-.02em}
header p{margin:3px 0 0;color:#94A3B8;font-size:13px}
.meta-pill{background:#101D33;border:1px solid #1E3456;padding:7px 14px;border-radius:99px;font-size:12.5px;color:#22D3EE;font-weight:600}
.wrap{padding:26px 40px;max-width:1460px;margin:auto}
.kpis{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:14px;margin-bottom:22px}
.kpi{background:linear-gradient(180deg,#12223C 0%,#0D192E 100%);border:1px solid #1E3456;border-radius:15px;padding:16px 18px;box-shadow:0 8px 24px rgba(0,0,0,.28)}
.kpi-top{display:flex;justify-content:space-between;align-items:center;color:#94A3B8;font-size:12.5px;font-weight:500}
.kpi .v{font-size:26px;font-weight:700;margin:8px 0 4px;letter-spacing:-.02em}
.kpi .s{color:#94A3B8;font-size:11.5px;display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap}
.good .v{color:#10B981}.warn .v{color:#F59E0B}.bad .v{color:#EF4444}.blue .v{color:#3B82F6}.cyan .v{color:#22D3EE}
.delta{padding:2px 8px;border-radius:99px;font-size:11px;font-weight:600}
.delta.good{background:rgba(16,185,129,.16);color:#34D399}
.delta.bad{background:rgba(239,68,68,.16);color:#F87171}
.delta.info{background:rgba(59,130,246,.16);color:#60A5FA}
.bar-bg{height:4px;background:rgba(148,163,184,.14);border-radius:99px;margin-top:10px;overflow:hidden}
.bar-fill{height:100%;border-radius:99px;background:linear-gradient(90deg,#3B82F6,#06B6D4)}
.bento{display:grid;grid-template-columns:1.3fr 1fr;gap:18px;margin-bottom:22px}
.panel{background:linear-gradient(180deg,#101D33 0%,#0C172A 100%);border:1px solid #1E3456;border-radius:16px;padding:18px 20px}
.panel h3{margin:0 0 12px;font-size:15.5px;color:#F8FAFC;display:flex;align-items:center;gap:8px}
.ins-item{display:flex;gap:10px;align-items:flex-start;padding:9px 11px;border-radius:10px;background:rgba(15,23,42,.55);border:1px solid rgba(30,52,86,.7);margin-bottom:8px;font-size:13px}
.dot{width:9px;height:9px;border-radius:50%;margin-top:6px;flex-shrink:0}
.dot.good{background:#10B981}.dot.warn{background:#F59E0B}.dot.bad{background:#EF4444}.dot.info{background:#22D3EE}
.cat-row{margin-bottom:10px}
.cat-head{display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:4px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;margin-bottom:22px}
.card{background:linear-gradient(180deg,#101D33 0%,#0C172A 100%);border:1px solid #1E3456;border-radius:16px;padding:18px}
.card h3{margin:0 0 4px;font-size:16px}.card .d{color:#94A3B8;font-size:12.5px;margin-bottom:8px}
.ins{background:rgba(6,182,212,.09);border-left:3px solid #06B6D4;padding:9px 13px;border-radius:6px;font-size:12.8px;margin-top:8px;color:#E2E8F0}
table.gov{width:100%;border-collapse:collapse;font-size:12.5px}
table.gov th{text-align:left;padding:10px;color:#94A3B8;border-bottom:1px solid #1E3456;font-weight:600}
table.gov td{padding:9px 10px;border-bottom:1px solid rgba(30,52,86,.55)}
.sev{padding:2px 9px;border-radius:99px;font-size:11px;font-weight:700}
.sev-Kritik,.sev-Critical{background:rgba(244,63,94,.2);color:#FB7185}
.sev-Yüksek,.sev-High{background:rgba(239,68,68,.18);color:#F87171}
.sev-Orta,.sev-Medium{background:rgba(245,158,11,.18);color:#FBBF24}
.sev-Düşük,.sev-Low{background:rgba(6,182,212,.18);color:#22D3EE}
footer{padding:24px;text-align:center;color:#64748B;font-size:12px;border-top:1px solid rgba(30,52,86,.5);margin-top:16px}
@media(max-width:1100px){.kpis{grid-template-columns:repeat(3,1fr)}.bento,.grid{grid-template-columns:1fr}}
@media(max-width:640px){.kpis{grid-template-columns:repeat(2,1fr)}.wrap,header{padding:16px}}
"""


def dashboard_to_html(d: Dashboard, source_name: str = "", *, error_report=None, analysis=None, lang: str | None = None) -> str:
    lang = lang or i18n.get_lang()
    is_en = lang == "en"
    _t = lambda s: str(i18n.tr_text(s, lang))

    if is_en:
        d = copy.copy(d)
        d.kpis = [dict(k) for k in d.kpis]
        d.insights = [dict(ins) for ins in d.insights]
        d.charts = [copy.copy(ch) for ch in d.charts]
        i18n.localize_dashboard(d, lang)

    kpi_html_parts = []
    for k in d.kpis:
        delta_html = (
            f'<span class="delta {k.get("delta_tone", "info")}">{html.escape(str(k["delta"]))}</span>'
            if k.get("delta") else ""
        )
        prog = float(k.get("progress", 75.0))
        kpi_html_parts.append(
            f'<div class="kpi {k.get("tone", "blue")}">'
            f'<div class="kpi-top"><span>{html.escape(k["label"])}</span><span>{k.get("icon", "")}</span></div>'
            f'<div class="v">{html.escape(str(k["value"]))}</div>'
            f'<div class="s"><span>{html.escape(str(k.get("sub", "")))}</span>{delta_html}</div>'
            f'<div class="bar-bg"><div class="bar-fill" style="width:{min(100.0, max(4.0, prog)):.0f}%"></div></div>'
            f'</div>'
        )
    kp = "".join(kpi_html_parts)

    # Akıllı analiz yorumları + Üst kategoriler
    bento_html = ""
    if d.insights or d.top_categories:
        ins_rows = "".join(
            f'<div class="ins-item"><span class="dot {i.get("level", "info")}"></span><span>{html.escape(i["text"])}</span></div>'
            for i in d.insights
        ) or f'<div class="ins-item"><span class="dot info"></span><span>{_t("Analiz yorumu bulunmuyor.")}</span></div>'
        pct_fmt = (lambda p: f"{p:.1f}%") if is_en else (lambda p: f"%{p:.1f}")
        cat_rows = "".join(
            f'<div class="cat-row"><div class="cat-head"><span><b>{html.escape(c["name"])}</b></span>'
            f'<span style="color:#22D3EE">{pct_fmt(c["pct"])} ({html.escape(c["value"])})</span></div>'
            f'<div class="bar-bg"><div class="bar-fill" style="width:{min(100.0, c["pct"]):.1f}%"></div></div></div>'
            for c in d.top_categories
        ) or f'<p style="color:#94A3B8;font-size:13px">{_t("Kategorik dağılım alanı bulunmuyor.")}</p>'
        if d.top_categories:
            col_e = html.escape(d.top_categories[0]["column"])
            cat_title = f"Top Categories ({col_e})" if is_en else f"Öne Çıkan Kategoriler ({col_e})"
        else:
            cat_title = _t("Kategori Özeti")
        bento_html = (
            f'<div class="bento">'
            f'<div class="panel"><h3>{_t("✨ Akıllı Analiz Yorumları")}</h3>{ins_rows}</div>'
            f'<div class="panel"><h3>📌 {cat_title}</h3>{cat_rows}</div>'
            f'</div>'
        )

    cards = []
    for i, c in enumerate(d.charts):
        div = pio.to_html(
            c.fig,
            include_plotlyjs=True if i == 0 else False,
            full_html=False,
            config={"displaylogo": False, "responsive": True},
        )
        cards.append(
            f'<div class="card"><h3>{html.escape(c.title)}</h3>'
            f'<div class="d">{html.escape(c.description)}</div>'
            f'{div}'
            f'<div class="ins">💡 {html.escape(c.insight)}</div></div>'
        )

    err_html = ""
    if error_report is not None and getattr(error_report, "errors", None):
        trs = "".join(
            f'<tr><td><span class="sev sev-{html.escape(_t(e.severity))}">{html.escape(_t(e.severity))}</span></td>'
            f'<td><b>{html.escape(_t(e.error_type))}</b></td>'
            f'<td>{html.escape(e.column)}</td>'
            f'<td>{e.affected_count}</td>'
            f'<td>{html.escape(_t(e.suggested_fix))}</td>'
            f'<td>{f"{e.confidence}%" if is_en else f"%{e.confidence}"}</td></tr>'
            for e in error_report.errors[:12]
        )
        hdr_row = (
            "<tr><th>Severity</th><th>Error Type</th><th>Column</th><th>Records</th><th>Suggested Fix</th><th>Confidence</th></tr>"
            if is_en
            else "<tr><th>Önem</th><th>Hata Türü</th><th>Sütun</th><th>Kayıt</th><th>Önerilen Çözüm</th><th>Güven</th></tr>"
        )
        err_html = (
            f'<div class="panel" style="margin-top:6px"><h3>{_t("🛡️ Tespit Edilen Veri Kalitesi Uyarıları")}</h3>'
            f'<table class="gov"><thead>{hdr_row}</thead>'
            f'<tbody>{trs}</tbody></table></div>'
        )

    notes = "".join(f"<p style='color:#94A3B8;font-size:13px'>ℹ️ {html.escape(n)}</p>" for n in d.notes)
    src_lbl = "Source" if is_en else "Kaynak"
    pill_lbl = "Interactive BI Dashboard" if is_en else "İnteraktif BI Dashboard"
    foot_lbl = "Data processed securely in your local environment." if is_en else "Veriler yerel ortamda güvenle işlenmiştir."
    html_lang = "en" if is_en else "tr"
    return (
        f'<!DOCTYPE html><html lang="{html_lang}"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{html.escape(d.title)}</title><style>{CSS}</style></head><body>'
        f'<header><div class="brand-row"><div class="logo-box">EM</div>'
        f'<div><h1>{html.escape(d.title)}</h1>'
        f'<p>{src_lbl}: {html.escape(source_name)} • {datetime.now():%d.%m.%Y %H:%M}</p></div></div>'
        f'<div class="meta-pill">{config.APP_NAME} v{config.APP_VERSION} • {pill_lbl}</div></header>'
        f'<div class="wrap"><div class="kpis">{kp}</div>{notes}{bento_html}'
        f'<div class="grid">{"".join(cards)}</div>{err_html}</div>'
        f'<footer>{config.APP_NAME} v{config.APP_VERSION} — {foot_lbl}</footer></body></html>'
    )
