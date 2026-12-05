"""Ortak SaaS BI UI bileşenleri: kurumsal koyu lacivert tema, Üst Alan (Topbar), KPI kartları, Akıllı Sütun Algılama paneli."""
from __future__ import annotations

import html
from typing import Callable

import pandas as pd
import streamlit as st

import config
from core.cleaning_engine import apply_operation
from core.column_detector import infer_column_names
from ui.state import active_df, active_key, get_analysis, session_dir, ws
from utils import history, i18n
from utils.helpers import fmt_int
from utils.validators import safe_filename

SVG_ICONS = {
    "database": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#3B82F6" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/><path d="M3 12c0 1.66 4 3 9 3s9-1.34 9-3"/></svg>',
    "columns": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#22D3EE" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/><path d="M15 3v18"/></svg>',
    "missing": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#F59E0B" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v4"/><path d="M12 16h.01"/></svg>',
    "duplicate": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#8B5CF6" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
    "alert": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#EF4444" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    "shield": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#10B981" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/></svg>',
}

CSS = """
<style>
:root{
  --bg:#070E1B;
  --navy:#0A1426;
  --navy2:#101D33;
  --navy3:#152642;
  --blue:#3B82F6;
  --cyan:#06B6D4;
  --cyan-lt:#22D3EE;
  --text:#F1F5F9;
  --muted:#94A3B8;
  --line:#1E3456;
  --good:#10B981;
  --warn:#F59E0B;
  --bad:#EF4444;
  --crit:#F43F5E;
}
.stApp{
  background:radial-gradient(1300px 620px at 82% -8%, rgba(29,78,216,0.22) 0%, rgba(6,182,212,0.08) 32%, #070E1B 68%);
  color:var(--text);
}
.block-container{padding-top:1.35rem !important;padding-bottom:2.4rem !important;max-width:1540px}

/* Sol Menü (Sidebar) */
section[data-testid="stSidebar"]{
  background:linear-gradient(180deg,#081120 0%,#0A1426 100%);
  border-right:1px solid var(--line);
}
section[data-testid="stSidebar"] .stRadio>div{gap:3px}
section[data-testid="stSidebar"] .stRadio label{
  padding:9px 13px;border-radius:11px;width:100%;transition:all .16s ease;
  border:1px solid transparent;
}
section[data-testid="stSidebar"] .stRadio label:hover{
  background:rgba(59,130,246,.12);border-color:rgba(59,130,246,.22);
}
section[data-testid="stSidebar"] .stRadio label:has(input:checked){
  background:linear-gradient(90deg,rgba(59,130,246,.28),rgba(6,182,212,.18));
  border:1px solid rgba(34,211,238,.45);
  box-shadow:0 4px 16px rgba(6,182,212,.16);
}
section[data-testid="stSidebar"] .stRadio label:has(input:checked) p{color:#FFFFFF !important;font-weight:600}
section[data-testid="stSidebar"] .stRadio label>div:first-child{display:none}

/* Marka Başlığı */
.brand{display:flex;align-items:center;gap:11px;padding:4px 4px 14px}
.brand .logo{
  width:40px;height:40px;border-radius:11px;
  background:linear-gradient(135deg,#2563EB 0%,#06B6D4 100%);
  display:flex;align-items:center;justify-content:center;
  font-size:16px;font-weight:800;color:#fff;letter-spacing:.5px;
  box-shadow:0 6px 18px rgba(6,182,212,.32);
}
.brand b{font-size:15.5px;letter-spacing:.4px;color:#F8FAFC}
.brand small{display:block;color:var(--muted);font-size:11px;margin-top:1px}

/* Üst Alan (Topbar) */
.emp-topbar{
  background:linear-gradient(180deg,rgba(16,29,51,.92),rgba(11,21,38,.92));
  border:1px solid var(--line);
  border-radius:15px;
  padding:12px 18px;
  margin-bottom:14px;
  display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px;
  box-shadow:0 8px 24px rgba(0,0,0,.22);
}
.tb-group{display:flex;align-items:center;gap:18px;flex-wrap:wrap}
.tb-item{display:flex;flex-direction:column}
.tb-lbl{font-size:10.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:600}
.tb-val{font-size:13.5px;font-weight:600;color:#F8FAFC;display:flex;align-items:center;gap:6px}
.tb-dot{width:8px;height:8px;border-radius:50%;background:#10B981;box-shadow:0 0 8px #10B981;display:inline-block}
.tb-dot.idle{background:#64748B;box-shadow:none}

/* Sayfa Başlığı */
.page-title{margin:0 0 3px;font-size:25px;font-weight:700;letter-spacing:-.02em;color:#F8FAFC}
.page-sub{color:var(--muted);margin:0 0 16px;font-size:13.5px}

/* Modern SaaS KPI Kartları */
.kpi-grid{
  display:grid;
  grid-template-columns:repeat(6,minmax(0,1fr));
  gap:13px;
  margin:4px 0 18px;
}
.kpi{
  background:linear-gradient(165deg,#132441 0%,#0D192E 100%);
  border:1px solid var(--line);
  border-radius:16px;
  padding:16px 17px;
  box-shadow:0 10px 26px rgba(0,0,0,.26);
  position:relative;
  overflow:hidden;
  transition:transform .16s ease, border-color .16s ease;
}
.kpi:hover{transform:translateY(-2px);border-color:rgba(34,211,238,.42)}
.kpi-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:6px}
.kpi .l{color:#94A3B8;font-size:12.5px;font-weight:600;letter-spacing:.01em}
.kpi-ico{
  width:34px;height:34px;border-radius:10px;
  background:rgba(30,52,86,.55);border:1px solid rgba(59,130,246,.2);
  display:flex;align-items:center;justify-content:center;
}
.kpi .v{font-size:27px;font-weight:800;margin:2px 0 5px;letter-spacing:-.025em;line-height:1.15}
.kpi-foot{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;min-height:20px}
.kpi .s{color:var(--muted);font-size:11.5px}
.kpi.good .v{color:#10B981}
.kpi.warn .v{color:#F59E0B}
.kpi.bad .v{color:#EF4444}
.kpi.blue .v{color:#60A5FA}
.kpi.cyan .v{color:#22D3EE}
.kpi-delta{
  display:inline-flex;align-items:center;padding:2px 8px;border-radius:99px;
  font-size:11px;font-weight:700;letter-spacing:.01em;
}
.kpi-delta.good{background:rgba(16,185,129,.16);color:#34D399;border:1px solid rgba(16,185,129,.3)}
.kpi-delta.bad{background:rgba(239,68,68,.16);color:#F87171;border:1px solid rgba(239,68,68,.3)}
.kpi-delta.info{background:rgba(59,130,246,.16);color:#93C5FD;border:1px solid rgba(59,130,246,.3)}
.kpi-bar{height:4px;background:rgba(148,163,184,.12);border-radius:99px;margin-top:10px;overflow:hidden}
.kpi-bar>div{height:100%;border-radius:99px;background:linear-gradient(90deg,#3B82F6,#06B6D4)}
.kpi.good .kpi-bar>div{background:linear-gradient(90deg,#059669,#34D399)}
.kpi.warn .kpi-bar>div{background:linear-gradient(90deg,#D97706,#FBBF24)}
.kpi.bad .kpi-bar>div{background:linear-gradient(90deg,#DC2626,#F87171)}

/* Kartlar & Paneller */
.card{
  background:linear-gradient(180deg,#112038 0%,#0C172A 100%);
  border:1px solid var(--line);
  border-radius:16px;
  padding:18px 20px;
  margin-bottom:14px;
  box-shadow:0 8px 22px rgba(0,0,0,.2);
}
.card h4{margin:0 0 6px;color:#F8FAFC;font-size:15.5px}
.card p{color:var(--muted);margin:0;font-size:13px}
.section-hdr{
  display:flex;align-items:center;justify-content:space-between;
  margin:10px 0 10px;padding-bottom:6px;border-bottom:1px solid rgba(30,52,86,.75);
}
.section-hdr h3{margin:0;font-size:16.5px;font-weight:700;color:#F8FAFC}
.section-hdr span{font-size:12px;color:var(--muted)}

/* Grafik Kartları & Analiz Yorumları */
.chart-card{
  background:linear-gradient(180deg,#101D33 0%,#0C1628 100%);
  border:1px solid var(--line);
  border-radius:16px;
  padding:15px 17px 12px;
  margin-bottom:6px;
}
.chart-title{font-weight:700;font-size:15.5px;color:#F8FAFC;margin:2px 0 2px}
.chart-desc{color:var(--muted);font-size:12px;margin-bottom:4px}
.insight{
  background:linear-gradient(90deg,rgba(6,182,212,.12),rgba(59,130,246,.06));
  border-left:3px solid var(--cyan);
  padding:9px 13px;border-radius:8px;font-size:12.8px;margin:-2px 0 16px;color:#E2E8F0;
}

/* Akıllı Yorum Satırları */
.ins-row{
  display:flex;align-items:flex-start;gap:10px;
  background:rgba(15,25,45,.7);border:1px solid rgba(30,52,86,.85);
  border-radius:11px;padding:10px 13px;margin-bottom:8px;font-size:13px;color:#E2E8F0;
}
.ins-dot{width:9px;height:9px;border-radius:50%;margin-top:5px;flex-shrink:0}
.ins-dot.good{background:#10B981;box-shadow:0 0 8px rgba(16,185,129,.6)}
.ins-dot.warn{background:#F59E0B;box-shadow:0 0 8px rgba(245,158,11,.6)}
.ins-dot.bad{background:#EF4444;box-shadow:0 0 8px rgba(239,68,68,.6)}
.ins-dot.info{background:#22D3EE;box-shadow:0 0 8px rgba(34,211,238,.6)}

/* Kategori İlerleme Çubukları */
.cat-item{margin-bottom:11px}
.cat-top{display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:4px;color:#E2E8F0}
.cat-track{height:6px;background:rgba(148,163,184,.13);border-radius:99px;overflow:hidden}
.cat-fill{height:100%;border-radius:99px;background:linear-gradient(90deg,#3B82F6,#22D3EE)}

/* Rozetler (Severity Pills) */
.badge{display:inline-block;padding:2.5px 10px;border-radius:99px;font-size:11px;font-weight:700;margin-right:6px;letter-spacing:.02em}
.badge.ok{background:rgba(16,185,129,.18);color:#34D399;border:1px solid rgba(16,185,129,.35)}
.badge.warn{background:rgba(245,158,11,.18);color:#FBBF24;border:1px solid rgba(245,158,11,.35)}
.badge.bad{background:rgba(239,68,68,.18);color:#F87171;border:1px solid rgba(239,68,68,.35)}
.badge.crit{background:rgba(244,63,94,.22);color:#FB7185;border:1px solid rgba(244,63,94,.45)}
.badge.info{background:rgba(6,182,212,.18);color:#22D3EE;border:1px solid rgba(6,182,212,.35)}

/* Yönetişim / Uyarı Tablosu */
.gov-table{width:100%;border-collapse:collapse;font-size:12.8px}
.gov-table th{text-align:left;padding:10px 12px;color:#94A3B8;font-weight:600;border-bottom:1px solid var(--line);font-size:11.5px;text-transform:uppercase;letter-spacing:.04em}
.gov-table td{padding:10px 12px;border-bottom:1px solid rgba(30,52,86,.55);color:#E2E8F0}
.gov-table tr:hover td{background:rgba(59,130,246,.06)}

/* Streamlit Bileşen İnce Ayarları */
div[data-testid="stMetric"]{
  background:linear-gradient(180deg,#112038,#0C172A);
  border:1px solid var(--line);padding:12px 16px;border-radius:14px;
}
.stButton>button,.stDownloadButton>button{
  border-radius:10px;border:1px solid var(--line);font-weight:600;transition:all .15s ease;
}
.stButton>button:hover,.stDownloadButton>button:hover{border-color:#22D3EE}
.stButton>button[kind="primary"],.stDownloadButton>button[kind="primary"]{
  background:linear-gradient(90deg,#2563EB 0%,#0891B2 100%);
  border:none;color:#fff;box-shadow:0 4px 14px rgba(6,182,212,.28);
}
.hero{
  padding:32px 36px;border-radius:20px;
  background:linear-gradient(125deg,#0F213E 0%,#133463 55%,#0C2D48 100%);
  border:1px solid rgba(34,211,238,.28);margin-bottom:20px;
  box-shadow:0 14px 36px rgba(0,0,0,.3);
}
.hero h1{margin:0 0 8px;font-size:31px;letter-spacing:-.02em}
.hero p{color:#CBD5E1;margin:0;max-width:780px;font-size:14.5px;line-height:1.55}

@media (max-width:1280px){.kpi-grid{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media (max-width:768px){
  .kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
  .page-title{font-size:21px}.kpi .v{font-size:21px}.hero{padding:22px}.hero h1{font-size:23px}
}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS + i18n.LANG_CSS, unsafe_allow_html=True)


def navigate_to(page: str, **state_updates) -> Callable[[], None]:
    """Buton on_click için güvenli menü geçiş geri çağrısı üretir."""
    def _cb() -> None:
        for k, v in state_updates.items():
            st.session_state[k] = v
        if page in config.MENU_ITEMS:
            st.session_state["nav_page"] = page
    return _cb


def page_header(title: str, subtitle: str = "") -> None:
    st.markdown(
        f'<h1 class="page-title">{html.escape(title)}</h1>'
        f'<p class="page-sub">{html.escape(subtitle)}</p>',
        unsafe_allow_html=True,
    )


def kpi_cards(kpis: list[dict]) -> None:
    cols_count = min(7, max(1, len(kpis)))
    grid_style = f"grid-template-columns:repeat({cols_count},minmax(0,1fr));" if cols_count != 6 else ""
    cards = []
    for k in kpis:
        tone = k.get("tone", "blue")
        svg_key = k.get("svg", "")
        ico_html = SVG_ICONS.get(svg_key) or html.escape(str(k.get("icon", "📊")))
        delta = k.get("delta")
        delta_tone = k.get("delta_tone", "info")
        delta_html = f'<span class="kpi-delta {delta_tone}">{html.escape(str(delta))}</span>' if delta else ""
        prog = k.get("progress")
        bar_html = (
            f'<div class="kpi-bar"><div style="width:{min(100.0, max(4.0, float(prog))):.0f}%"></div></div>'
            if prog is not None else ""
        )
        cards.append(
            f'<div class="kpi {tone}">'
            f'<div class="kpi-head"><div class="l">{html.escape(str(k["label"]))}</div>'
            f'<div class="kpi-ico">{ico_html}</div></div>'
            f'<div class="v">{html.escape(str(k["value"]))}</div>'
            f'<div class="kpi-foot"><span class="s">{html.escape(str(k.get("sub", "")))}</span>{delta_html}</div>'
            f'{bar_html}'
            f'</div>'
        )
    st.markdown(f'<div class="kpi-grid" style="{grid_style}">{"".join(cards)}</div>', unsafe_allow_html=True)


def badge(text: str, kind: str = "info") -> str:
    return f'<span class="badge {kind}">{html.escape(text)}</span>'


def severity_badge(severity: str) -> str:
    mp = {"Kritik": "crit", "Yüksek": "bad", "Orta": "warn", "Düşük": "info"}
    return badge(severity, mp.get(severity, "info"))


def load_sample_dataset() -> None:
    """Gerçekçi veri kalitesi sorunları içeren örnek kurumsal satış verisi oluşturup yükler."""
    from exporters.excel_exporter import export_excel
    from tests.sample_factory import sales_frame
    from ui.upload import ingest_path

    df = sales_frame(1500, seed=21)
    df.loc[5:30, "Şehir"] = df.loc[5:30, "Şehir"].str.upper()
    df.loc[40:60, "Kategori"] = df.loc[40:60, "Kategori"].str.lower() + " "
    df.loc[df.sample(60, random_state=1).index, "Adet"] = None
    df = pd.concat([df, df.sample(25, random_state=2)], ignore_index=True)
    p = session_dir() / "ornek_satis.xlsx"
    p.write_bytes(export_excel(df, sheet_name="Satışlar"))
    ingest_path(p, "ornek_satis.xlsx")


def render_topbar() -> None:
    """ÜST ALAN: Dosya adı, Yükleme tarihi, Aktif çalışma sayfası, Dosya değiştirme alanı ve Rapor oluşturma butonu."""
    from ui.upload import ingest_path

    w = ws()
    key = active_key()
    src = w.sources.get(key, {}) if key else {}
    fname = src.get("file", "Henüz dosya yüklenmedi")
    up_date = src.get("uploaded_at", "—")
    sheet = src.get("sheet", "—")
    dot_cls = "" if key else "idle"

    cur_lang = i18n.get_lang()
    flag_svg = i18n.FLAG_SVG.get(cur_lang, "")
    lang_short = i18n.LANGS.get(cur_lang, {}).get("short", "TR")

    tb_main, tb_lang = st.columns([4.35, 1.45], gap="small")
    with tb_main:
        st.markdown(
            f'<div class="emp-topbar" style="margin-bottom:8px">'
            f'<div class="tb-group">'
            f'<div class="tb-item"><span class="tb-lbl">Dosya Adı</span>'
            f'<span class="tb-val"><span class="tb-dot {dot_cls}"></span>{html.escape(str(i18n.tr_text(fname)))}</span></div>'
            f'<div class="tb-item"><span class="tb-lbl">Yükleme Tarihi</span>'
            f'<span class="tb-val">{html.escape(str(up_date))}</span></div>'
            f'<div class="tb-item"><span class="tb-lbl">Aktif Çalışma Sayfası</span>'
            f'<span class="tb-val" style="color:#22D3EE">{html.escape(str(sheet))}</span></div>'
            f'</div>'
            f'<div class="tb-item" style="text-align:right">'
            f'<span class="tb-lbl">Platform Durumu</span>'
            f'<span class="tb-val" style="font-size:12px;color:#94A3B8">🔒 Yerel Güvenli İşleme • {len(w.tables)} Tablo Açık '
            f'<span class="tb-lang-pill">{flag_svg} {lang_short}</span></span>'
            f'</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with tb_lang:
        st.markdown(
            '<div style="font-size:10.5px;text-transform:uppercase;letter-spacing:.07em;color:#94A3B8;'
            'font-weight:700;margin:2px 0 5px;text-align:center">🌐 Dil / Language</div>',
            unsafe_allow_html=True,
        )
        i18n.render_topbar_language_selector()

    # Etkileşimli Üst Kontrol Satırı: Aktif Sayfa Seçici | Dosya Değiştir / Yükle | Rapor Oluştur Butonu
    c_sel, c_up, c_rep = st.columns([2.2, 2.3, 1.3])
    with c_sel:
        if w.tables:
            keys = list(w.tables)
            if w.active not in keys:
                w.active = keys[0]
            if st.session_state.get("topbar_tbl_select") != w.active:
                st.session_state["topbar_tbl_select"] = w.active

            def _on_topbar_tbl_change() -> None:
                picked_val = st.session_state.get("topbar_tbl_select")
                if picked_val in ws().tables:
                    ws().active = picked_val

            st.selectbox(
                "Aktif Çalışma Sayfası / Tablo",
                keys,
                key="topbar_tbl_select",
                label_visibility="collapsed",
                on_change=_on_topbar_tbl_change,
            )
        else:
            st.caption("📂 Başlamak için sağdan bir Excel dosyası yükleyin veya örnek veriyi açın.")
    with c_up:
        with st.expander("📂 Dosya Yükle / Değiştir", expanded=False):
            exts = sorted(e.lstrip(".") for e in config.SUPPORTED_EXTENSIONS)
            up_files = st.file_uploader(
                "Yeni Excel / CSV / Parquet dosyası seçin",
                type=exts,
                accept_multiple_files=True,
                key="topbar_uploader",
            )
            done = st.session_state.setdefault("processed_uploads", set())
            for f in up_files or []:
                sig = (f.name, f.size, getattr(f, "file_id", ""))
                if sig in done:
                    continue
                done.add(sig)
                p = session_dir() / f"{len(done)}_{safe_filename(f.name)}"
                p.write_bytes(f.getbuffer())
                out = ingest_path(p, f.name)
                if out["result"].ok:
                    st.success(f"✅ {f.name} yüklendi ({len(out['keys'])} sayfa).")
                else:
                    for err in out["result"].errors:
                        st.error(err)
            if st.button("⚡ Örnek Satış Verisi Yükle", key="topbar_sample_btn", on_click=load_sample_dataset, width="stretch"):
                pass
    with c_rep:
        st.button(
            "📑 Rapor Oluştur",
            key="topbar_report_cta",
            type="primary",
            disabled=not bool(w.tables),
            width="stretch",
            on_click=navigate_to("Raporlama", auto_build_report=True),
        )


def render_smart_column_panel(key: str, compact: bool = False) -> None:
    """AKILLI SÜTUN ALGILAMA: Sütun_1 / boş başlıklı sütunlar için içerikten ad tahmini ve onay paneli."""
    w = ws()
    df = w.tables[key]
    an = get_analysis(key)
    guesses = infer_column_names(df, an.types)
    if not guesses:
        return

    high = [g for g in guesses if g.status == "auto_ready"]
    mid = [g for g in guesses if g.status == "needs_confirmation"]
    unk = [g for g in guesses if g.status == "unknown"]

    with st.expander(
        f"🧠 Akıllı Sütun Algılama: {len(guesses)} sütunda eksik/geçici başlık tespit edildi "
        f"({len(high)} yüksek güvenli tahmin, {len(mid)} onay bekleyen, {len(unk)} bilinmeyen)",
        expanded=not compact,
    ):
        if unk:
            st.info(
                f"ℹ️ **{len(unk)} sütunda** gerçek başlık içeriğinden kesin olarak çıkarılamadı "
                f"({', '.join(g.column for g in unk[:5])}). Kurallarımız gereği **uydurma isim üretilmedi**; "
                "geçici sütun adları korundu. Dilerseniz aşağıdan kendiniz adlandırabilirsiniz."
            )
        rows = []
        for g in guesses:
            durum_lbl = (
                "✅ Yüksek Güven"
                if g.status == "auto_ready"
                else "⚠️ Onay Gerekli (Düşük/Orta Güven)"
                if g.status == "needs_confirmation"
                else "🔒 Bilinmiyor (Geçici Ad Korundu)"
            )
            rows.append({
                "Mevcut Sütun": g.column,
                "Önerilen Başlık": g.suggested_name or g.column,
                "Uygula": g.status == "auto_ready",
                "Güven (%)": int(round(g.confidence * 100)),
                "Durum": durum_lbl,
                "Analiz Gerekçesi": g.reason,
                "Örnek Değerler": ", ".join(g.sample_values[:3]),
            })
        ed = st.data_editor(
            pd.DataFrame(rows),
            hide_index=True,
            width="stretch",
            key=f"smart_col_ed_{key}_{w.versions.get(key, 0)}_{'c' if compact else 'f'}",
            disabled=["Mevcut Sütun", "Güven (%)", "Durum", "Analiz Gerekçesi", "Örnek Değerler"],
        )

        def _apply_col_renames(cur_key=key, edited_df=ed):
            cur_df = w.tables[cur_key]
            mp = {}
            for r in edited_df.to_dict("records"):
                if r.get("Uygula") and str(r.get("Önerilen Başlık", "")).strip():
                    mp[r["Mevcut Sütun"]] = str(r["Önerilen Başlık"]).strip()
            if not mp:
                return
            new_df, out = apply_operation(cur_df, "fix_column_names", mapping=mp)
            new_df.attrs = dict(cur_df.attrs)
            # Adlandırılan sütunları missing_headers listesinden çıkar
            rem_miss = [c for c in cur_df.attrs.get("missing_headers", []) if c not in mp]
            new_df.attrs["missing_headers"] = rem_miss
            w.update(cur_key, new_df, "Akıllı sütun adlandırma")
            w.logs[cur_key].add("akıllı_sütun_adı", "", out.detail, out.affected, "sütun")
            history.record("Akıllı sütun adlandırma", w.sources[cur_key].get("file", cur_key), out.detail, len(cur_df), len(new_df))

        st.button(
            "✅ Seçili Sütun İsimlerini Uygula",
            key=f"apply_smart_col_{key}_{'c' if compact else 'f'}",
            type="primary",
            on_click=_apply_col_renames,
        )


def require_data() -> pd.DataFrame | None:
    """Aktif tablo yoksa kullanıcıyı yönlendiren bilgi kartı gösterir ve None döner."""
    df = active_df()
    if df is None:
        st.info(
            "Henüz aktif bir veri tablosu yok. Üst alandaki **📂 Dosya Yükle / Değiştir** bölümünden veya "
            "**Genel Bakış** ekranından Excel dosyanızı yükleyebilirsiniz."
        )
        return None
    return df


def table_selector(label: str = "Aktif tablo", key: str = "tbl_select", sidebar: bool = False) -> str | None:
    w = ws()
    if not w.tables:
        return None
    keys = list(w.tables)
    if w.active not in keys:
        w.active = keys[0]
    if st.session_state.get(key) != w.active:
        st.session_state[key] = w.active

    def _on_tbl_change(k: str = key) -> None:
        val = st.session_state.get(k)
        if val in ws().tables:
            ws().active = val

    box = st.sidebar if sidebar else st
    sel = box.selectbox(label, keys, key=key, on_change=_on_tbl_change)
    return sel


def show_df(df: pd.DataFrame, height: int = 420, max_rows: int = 2000) -> None:
    """Büyük tabloları tarayıcıyı kilitlemeden gösterir."""
    if len(df) > max_rows:
        st.caption(f"Performans için ilk {max_rows:,} satır gösteriliyor (toplam {len(df):,}).".replace(",", "."))
    st.dataframe(df.head(max_rows), width="stretch", height=height)


def progress_ctx(text: str = "İşleniyor..."):
    bar = st.progress(0.0, text=text)

    def cb(frac: float, msg: str = "") -> None:
        bar.progress(min(max(frac, 0.0), 1.0), text=msg or text)
    return bar, cb
