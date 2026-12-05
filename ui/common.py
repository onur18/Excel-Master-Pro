"""Ortak kurumsal arayüz bileşenleri (Obsidian & Zinc): CSS sistemi, monokrom SVG ikonlar, breadcrumb topbar, KPI kartları ve Akıllı Sütun Algılama."""
from __future__ import annotations

import base64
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

# 15x15 / 16x16 monokrom Lucide-stili (1.5px stroke) SVG ikonlar
SVG_ICONS = {
    "database": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#A1A1AA" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/><path d="M3 12c0 1.66 4 3 9 3s9-1.34 9-3"/></svg>',
    "columns": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#A1A1AA" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/><path d="M15 3v18"/></svg>',
    "missing": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#A1A1AA" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v4"/><path d="M12 16h.01"/></svg>',
    "duplicate": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#A1A1AA" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
    "alert": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#A1A1AA" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    "shield": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#A1A1AA" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/></svg>',
    "spark": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#A1A1AA" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3Z"/></svg>',
    "file": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#A1A1AA" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/></svg>',
    "layers": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#A1A1AA" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>',
    "upload": '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#A1A1AA" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>',
}

SIDEBAR_SECTIONS: list[tuple[str, list[str]]] = [
    ("WORKSPACE", ["Genel Bakış", "Veri Önizleme", "Veri Kalitesi"]),
    ("DATA ENGINE", ["Hata Dedektörü", "Otomatik Temizleme", "Veri Analizi", "Grafikler"]),
    ("OPERATIONS", ["Raporlama", "Toplu İşlem", "İşlem Geçmişi", "Ayarlar"]),
]

_NAV_SVG_PATHS: list[str] = [
    # 0: Genel Bakış (layout-dashboard)
    '<rect width="7" height="9" x="3" y="3" rx="1"/><rect width="7" height="5" x="14" y="3" rx="1"/><rect width="7" height="9" x="14" y="12" rx="1"/><rect width="7" height="5" x="3" y="16" rx="1"/>',
    # 1: Veri Önizleme (table)
    '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M3 9h18"/><path d="M3 15h18"/><path d="M9 3v18"/>',
    # 2: Veri Kalitesi (check-circle)
    '<circle cx="12" cy="12" r="9"/><path d="m9 12 2 2 4-4"/>',
    # 3: Hata Dedektörü (shield-alert)
    '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="M12 8v4"/><path d="M12 16h.01"/>',
    # 4: Otomatik Temizleme (sparkles)
    '<path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3Z"/>',
    # 5: Veri Analizi (activity)
    '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    # 6: Grafikler (bar-chart-2)
    '<line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/>',
    # 7: Raporlama (file-text)
    '<path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/>',
    # 8: Toplu İşlem (layers)
    '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
    # 9: İşlem Geçmişi (clock)
    '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 14"/>',
    # 10: Ayarlar (sliders-horizontal)
    '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>',
]


def _sidebar_nav_icon_css() -> str:
    rules: list[str] = []
    for idx, inner in enumerate(_NAV_SVG_PATHS):
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 24 24" '
            'fill="none" stroke="#FFFFFF" stroke-width="1.5" '
            f'stroke-linecap="round" stroke-linejoin="round">{inner}</svg>'
        )
        b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
        uri = f'url("data:image/svg+xml;base64,{b64}")'
        rules.append(
            f'section[data-testid="stSidebar"] div.st-key-nav_btn_{idx} div[data-testid="stButton"] button::before{{'
            f"-webkit-mask-image:{uri};mask-image:{uri};"
            f"}}"
        )
    return "\n".join(rules)


CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

:root{
  --bg:#09090B;
  --sb:#0C0C0E;
  --card:#111114;
  --card-hover:#16161A;
  --elev:#18181B;
  --line:#222226;
  --line-strong:#2E2E34;
  --text:#FAFAFA;
  --text-dim:#E4E4E7;
  --muted:#8E8E93;
  --subtle:#52525B;
  --good:#10B981;
  --warn:#F59E0B;
  --bad:#EF4444;
  --crit:#F43F5E;
  --accent:#3B82F6;
  --mono:'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,monospace;
  --sans:'Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
}

html,body,.stApp{
  background-color:var(--bg) !important;
  background-image:none !important;
  color:var(--text);
  font-family:var(--sans);
}
.block-container{
  padding-top:1.1rem !important;
  padding-bottom:2.2rem !important;
  max-width:1480px;
}

/* ---------------- Bespoke Sidebar (Linear / Raycast) ---------------- */
section[data-testid="stSidebar"]{
  background-color:var(--sb) !important;
  background-image:none !important;
  border-right:1px solid var(--line) !important;
}
section[data-testid="stSidebar"] [data-testid="stSidebarContent"]{
  padding-top:1rem !important;
}
.brand{
  display:flex;align-items:center;gap:10px;
  padding:2px 6px 12px;margin-bottom:4px;
  border-bottom:1px solid var(--line);
}
.brand .logo{
  width:28px;height:28px;border-radius:6px;
  background:#FAFAFA;color:#09090B;
  display:flex;align-items:center;justify-content:center;
  font-family:var(--mono);font-size:11.5px;font-weight:700;letter-spacing:-.02em;
  flex-shrink:0;
}
.brand b{font-size:13.5px;font-weight:600;letter-spacing:-.01em;color:#FAFAFA;display:block;line-height:1.2}
.brand small{display:block;color:var(--subtle);font-size:11px;margin-top:1px}

/* Sol Menü: Linear / Raycast 3 Bölüm Başlığı + Monokrom SVG İkonlu st.button Navigasyonu */
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"]{
  gap:2px !important;
}
section[data-testid="stSidebar"] div[data-testid="stMarkdown"],
section[data-testid="stSidebar"] div[data-testid="stMarkdownContainer"]{
  margin-top:0 !important;
  margin-bottom:0 !important;
  padding-top:0 !important;
  padding-bottom:0 !important;
}
.sb-sec-hdr,
.nav-section-title{
  display:block !important;
  font-size:10.5px;
  font-weight:600;
  letter-spacing:.08em;
  text-transform:uppercase;
  color:#52525B;
  margin-top:14px !important;
  margin-bottom:10px !important;
  padding-bottom:2px !important;
  padding-left:10px !important;
  padding-right:8px !important;
  line-height:1.4 !important;
  user-select:none;
}
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"]{
  margin:0 !important;
  padding:0 !important;
  transform:none !important;
  top:auto !important;
}
section[data-testid="stSidebar"] div[data-testid="stButton"]{
  margin:2px 0 !important;
  padding:0 !important;
  transform:none !important;
  top:auto !important;
}
section[data-testid="stSidebar"] div[data-testid="stButton"] button{
  display:flex !important;
  align-items:center !important;
  justify-content:flex-start !important;
  gap:9px !important;
  text-align:left !important;
  width:100% !important;
  min-height:34px !important;
  height:34px !important;
  max-height:34px !important;
  margin:0 !important;
  padding:0 10px !important;
  box-sizing:border-box !important;
  transform:none !important;
  top:auto !important;
}
section[data-testid="stSidebar"] div[data-testid="stButton"] button div,
section[data-testid="stSidebar"] div[data-testid="stButton"] button p,
section[data-testid="stSidebar"] div[data-testid="stButton"] button span{
  display:flex !important;
  align-items:center !important;
  justify-content:flex-start !important;
  text-align:left !important;
  flex:1 1 auto !important;
  min-width:0 !important;
  margin:0 !important;
  padding:0 !important;
}
/* 15x15px Monokrom İkon (yalnızca nav_btn_* menü satırlarında; TR/EN dil butonları hariç) */
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button::before{
  content:"";
  display:inline-block;
  width:15px !important;
  height:15px !important;
  min-width:15px !important;
  flex:0 0 15px !important;
  background-color:currentColor !important;
  -webkit-mask-repeat:no-repeat;
  mask-repeat:no-repeat;
  -webkit-mask-size:15px 15px;
  mask-size:15px 15px;
  -webkit-mask-position:center;
  mask-position:center;
  opacity:0.85;
}
section[data-testid="stSidebar"] .st-key-lang_btn_tr div[data-testid="stButton"] button::before,
section[data-testid="stSidebar"] .st-key-lang_btn_en div[data-testid="stButton"] button::before{
  content:none !important;
  display:none !important;
}
/* Pasif Menü Butonu */
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button{
  background-color:transparent !important;
  border:1px solid transparent !important;
  border-left:2px solid transparent !important;
  border-radius:6px !important;
  color:#A1A1AA !important;
  font-size:13px !important;
  font-weight:500 !important;
  box-shadow:none !important;
}
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button div,
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button p,
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button span{
  color:#A1A1AA !important;
  font-size:13px !important;
  font-weight:500 !important;
}
/* Pasif Menü Butonu Hover (#121215 zemin + #FAFAFA metin) */
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button:hover{
  background-color:#121215 !important;
  border:1px solid transparent !important;
  border-left:2px solid transparent !important;
  color:#FAFAFA !important;
}
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button:hover::before{
  opacity:1;
}
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button:hover div,
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button:hover p,
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button:hover span{
  color:#FAFAFA !important;
}
/* Aktif Menü Butonu (kind="primary") */
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button[kind="primary"],
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button[kind="primary"]:hover,
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button[data-testid="stBaseButton-primary"],
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button[data-testid="stBaseButton-primary"]:hover{
  background-color:#18181B !important;
  border:1px solid #27272A !important;
  border-left:2px solid #FAFAFA !important;
  border-radius:6px !important;
  color:#FAFAFA !important;
  min-height:34px !important;
  height:34px !important;
  max-height:34px !important;
  margin:0 !important;
  padding:0 10px !important;
  box-sizing:border-box !important;
  box-shadow:none !important;
  transform:none !important;
  top:auto !important;
}
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button[kind="primary"]::before,
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button[data-testid="stBaseButton-primary"]::before{
  opacity:1;
}
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button[kind="primary"] div,
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button[kind="primary"] p,
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button[kind="primary"] span,
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button[data-testid="stBaseButton-primary"] div,
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button[data-testid="stBaseButton-primary"] p,
section[data-testid="stSidebar"] div[class*="st-key-nav_btn_"] div[data-testid="stButton"] button[data-testid="stBaseButton-primary"] span{
  color:#FAFAFA !important;
  font-weight:600 !important;
}
/* Alt Dil Seçici (TR / EN) Butonlarını Kendi Kapsayıcısında Ortalı Tut */
section[data-testid="stSidebar"] .st-key-lang_btn_tr div[data-testid="stButton"] button,
section[data-testid="stSidebar"] .st-key-lang_btn_en div[data-testid="stButton"] button{
  justify-content:center !important;
  text-align:center !important;
  gap:0 !important;
  padding:0 8px !important;
  min-height:26px !important;
  height:26px !important;
}
section[data-testid="stSidebar"] .st-key-lang_btn_tr div[data-testid="stButton"] button div,
section[data-testid="stSidebar"] .st-key-lang_btn_tr div[data-testid="stButton"] button p,
section[data-testid="stSidebar"] .st-key-lang_btn_tr div[data-testid="stButton"] button span,
section[data-testid="stSidebar"] .st-key-lang_btn_en div[data-testid="stButton"] button div,
section[data-testid="stSidebar"] .st-key-lang_btn_en div[data-testid="stButton"] button p,
section[data-testid="stSidebar"] .st-key-lang_btn_en div[data-testid="stButton"] button span{
  justify-content:center !important;
  text-align:center !important;
  padding:0 !important;
}

/* Sidebar Aktif Tablo Özeti */
.sb-meta{
  background:var(--card);border:1px solid var(--line);border-radius:6px;
  padding:8px 10px;margin-top:6px;margin-bottom:8px;
}
.sb-meta-lbl{font-size:10px;letter-spacing:.08em;text-transform:uppercase;color:#52525B;font-weight:600;margin-bottom:3px}
.sb-meta-file{font-size:12px;font-weight:500;color:#E4E4E7;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sb-meta-num{font-family:var(--mono);font-variant-numeric:tabular-nums;font-size:11px;color:var(--muted);margin-top:3px}

/* ---------------- Minimalist Breadcrumb Topbar ---------------- */
.bc-bar{
  display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;
  padding:4px 0 10px;
  border-bottom:1px solid var(--line);
  margin-bottom:14px;
}
.bc-left{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.bc-crumb{font-size:13px;font-weight:500;color:var(--muted);display:flex;align-items:center;gap:7px}
.bc-crumb b{color:var(--text);font-weight:600}
.bc-sep{color:#3F3F46}
.bc-status{
  display:inline-flex;align-items:center;gap:7px;
  padding:3px 9px;border-radius:6px;
  background:var(--card);border:1px solid var(--line);
  font-size:12px;color:var(--text-dim);
}
.bc-dot{width:7px;height:7px;border-radius:50%;background:#10B981;display:inline-block}
.bc-dot.idle{background:#52525B}
.bc-mono{font-family:var(--mono);font-variant-numeric:tabular-nums;font-size:11.5px;color:var(--muted)}

/* ---------------- Sayfa Başlığı ---------------- */
.page-title{margin:0 0 3px;font-size:21px;font-weight:600;letter-spacing:-.025em;color:var(--text)}
.page-sub{color:var(--muted);margin:0 0 14px;font-size:13px;line-height:1.45}

/* ---------------- KPI Kartları (Keskin Obsidian & Zinc) ---------------- */
.kpi-grid{
  display:grid;
  grid-template-columns:repeat(6,minmax(0,1fr));
  gap:10px;
  margin:2px 0 16px;
}
.kpi{
  background:var(--card);
  border:1px solid var(--line);
  border-radius:8px;
  padding:13px 14px;
  transition:background .12s ease,border-color .12s ease;
}
.kpi:hover{background:var(--card-hover);border-color:var(--line-strong)}
.kpi-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:6px}
.kpi .l{color:var(--muted);font-size:12px;font-weight:500}
.kpi-ico{
  width:26px;height:26px;border-radius:6px;
  background:#18181B;border:1px solid var(--line);
  display:flex;align-items:center;justify-content:center;
}
.kpi .v{
  font-family:var(--mono);font-variant-numeric:tabular-nums;
  font-size:23px;font-weight:600;margin:2px 0 6px;
  letter-spacing:-.03em;line-height:1.15;color:var(--text);
}
.kpi.good .v{color:#10B981}
.kpi.warn .v{color:#F59E0B}
.kpi.bad .v{color:#EF4444}
.kpi.blue .v{color:#FAFAFA}
.kpi.cyan .v{color:#E4E4E7}
.kpi-foot{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;min-height:18px}
.kpi .s{color:var(--muted);font-size:11.5px;font-family:var(--mono);font-variant-numeric:tabular-nums}
.kpi-delta{
  display:inline-flex;align-items:center;padding:1px 6px;border-radius:4px;
  font-family:var(--mono);font-variant-numeric:tabular-nums;
  font-size:10.5px;font-weight:600;
}
.kpi-delta.good{background:rgba(16,185,129,.14);color:#34D399;border:1px solid rgba(16,185,129,.28)}
.kpi-delta.bad{background:rgba(239,68,68,.14);color:#F87171;border:1px solid rgba(239,68,68,.28)}
.kpi-delta.info{background:#18181B;color:#A1A1AA;border:1px solid var(--line)}
.kpi-bar{height:2px;background:#1C1C20;border-radius:2px;margin-top:9px;overflow:hidden}
.kpi-bar>div{height:100%;border-radius:2px;background:#52525B}
.kpi.good .kpi-bar>div{background:#10B981}
.kpi.warn .kpi-bar>div{background:#F59E0B}
.kpi.bad .kpi-bar>div{background:#EF4444}

/* ---------------- Kartlar, Bölüm Başlıkları ve Teknik Izgara ---------------- */
.card{
  background:var(--card);
  border:1px solid var(--line);
  border-radius:8px;
  padding:14px 16px;
  margin-bottom:12px;
  transition:background .12s ease,border-color .12s ease;
}
.card:hover{background:var(--card-hover)}
.card h4{margin:0 0 5px;color:var(--text);font-size:14px;font-weight:600;letter-spacing:-.01em}
.card p{color:var(--muted);margin:0;font-size:12.8px;line-height:1.5}

/* Tek Kutu Kesikli Dropzone (st.file_uploader) */
[data-testid="stFileUploader"] label p{
  font-size:13.5px !important;
  font-weight:600 !important;
  color:#FAFAFA !important;
}
[data-testid="stFileUploaderDropzone"],
[data-testid="stFileUploader"] section{
  background:#0C0C0E !important;
  border:1px dashed #2E2E34 !important;
  border-radius:8px !important;
  padding:28px 20px !important;
  transition:background .15s ease,border-color .15s ease !important;
}
[data-testid="stFileUploaderDropzone"]:hover,
[data-testid="stFileUploader"] section:hover{
  background:#111114 !important;
  border-color:#52525B !important;
}
[data-testid="stFileUploaderDropzone"] button,
[data-testid="stFileUploader"] section button{
  background:#18181B !important;
  border:1px solid #27272A !important;
  color:#E4E4E7 !important;
  border-radius:6px !important;
}

.cap-grid{
  display:grid;
  grid-template-columns:repeat(4,minmax(0,1fr));
  gap:10px;
  margin-top:8px;
}
.cap-card{
  background:var(--card);
  border:1px solid var(--line);
  border-radius:8px;
  padding:14px 15px;
  display:flex;flex-direction:column;justify-content:flex-start;
  min-height:112px;
}
.cap-card:hover{background:var(--card-hover);border-color:var(--line-strong)}
.cap-top{display:flex;align-items:center;gap:8px;margin-bottom:6px;color:#FAFAFA;font-size:13px;font-weight:600}
.cap-card p{margin:0;font-size:12.3px;color:var(--muted);line-height:1.48}

.section-hdr{
  display:flex;align-items:center;justify-content:space-between;
  margin:10px 0 9px;padding-bottom:6px;border-bottom:1px solid var(--line);
}
.section-hdr h3{margin:0;font-size:14px;font-weight:600;color:var(--text);letter-spacing:-.01em}
.section-hdr span{font-size:11.5px;color:var(--muted);font-family:var(--mono)}

/* Grafik Kartları & Analiz Yorumları */
.chart-card{
  background:var(--card);
  border:1px solid var(--line);
  border-radius:8px 8px 0 0;
  padding:12px 14px 8px;
  margin-bottom:0;
}
.chart-title{font-weight:600;font-size:14px;color:var(--text);margin:0 0 2px}
.chart-desc{color:var(--muted);font-size:12px;margin-bottom:2px}
.insight{
  background:#111114;
  border:1px solid var(--line);
  border-left:2px solid #52525B;
  padding:8px 12px;border-radius:6px;font-size:12.5px;margin:2px 0 14px;color:var(--text-dim);
}

/* Akıllı Yorum Satırları */
.ins-row{
  display:flex;align-items:flex-start;gap:10px;
  background:var(--card);border:1px solid var(--line);
  border-radius:6px;padding:9px 12px;margin-bottom:7px;font-size:12.8px;color:var(--text-dim);
}
.ins-dot{width:7px;height:7px;border-radius:50%;margin-top:6px;flex-shrink:0}
.ins-dot.good{background:#10B981}
.ins-dot.warn{background:#F59E0B}
.ins-dot.bad{background:#EF4444}
.ins-dot.info{background:#A1A1AA}

/* Kategori İlerleme Çubukları */
.cat-item{margin-bottom:10px}
.cat-top{display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:4px;color:var(--text-dim)}
.cat-top b,.cat-top small{font-family:var(--mono);font-variant-numeric:tabular-nums}
.cat-track{height:4px;background:#1C1C20;border-radius:3px;overflow:hidden}
.cat-fill{height:100%;border-radius:3px;background:#E4E4E7}

/* Rozetler */
.badge{
  display:inline-block;padding:2px 8px;border-radius:4px;
  font-family:var(--mono);font-variant-numeric:tabular-nums;
  font-size:11px;font-weight:500;margin-right:6px;
}
.badge.ok{background:rgba(16,185,129,.12);color:#34D399;border:1px solid rgba(16,185,129,.25)}
.badge.warn{background:rgba(245,158,11,.12);color:#FBBF24;border:1px solid rgba(245,158,11,.25)}
.badge.bad{background:rgba(239,68,68,.12);color:#F87171;border:1px solid rgba(239,68,68,.25)}
.badge.crit{background:rgba(244,63,94,.16);color:#FB7185;border:1px solid rgba(244,63,94,.32)}
.badge.info{background:#18181B;color:#A1A1AA;border:1px solid var(--line)}

/* Yönetişim / Hata Tablosu */
.gov-table{width:100%;border-collapse:collapse;font-size:12.5px}
.gov-table th{
  text-align:left;padding:8px 10px;color:var(--muted);font-weight:500;
  border-bottom:1px solid var(--line);font-size:11px;text-transform:uppercase;letter-spacing:.05em;
}
.gov-table td{
  padding:9px 10px;border-bottom:1px solid #1C1C20;color:var(--text-dim);
  font-variant-numeric:tabular-nums;
}
.gov-table tr:hover td{background:#16161A}

/* ---------------- Streamlit Kontrolleri & Yüksek Kontrast Butonlar ---------------- */
div[data-testid="stMetric"]{
  background:var(--card);
  border:1px solid var(--line);
  padding:10px 14px;border-radius:8px;
}
div[data-testid="stMetricValue"]{
  font-family:var(--mono);font-variant-numeric:tabular-nums;color:var(--text);
}
.stButton>button,.stDownloadButton>button,div[data-testid="stPopover"]>button{
  border-radius:6px !important;
  background:#18181B !important;
  border:1px solid #27272A !important;
  color:#E4E4E7 !important;
  font-size:13px !important;
  font-weight:500 !important;
  min-height:34px !important;
  transition:background .12s ease,border-color .12s ease !important;
}
.stButton>button:hover,.stDownloadButton>button:hover,div[data-testid="stPopover"]>button:hover{
  background:#222226 !important;
  border-color:#3F3F46 !important;
  color:#FAFAFA !important;
}
button[kind="primary"],
button[data-testid="stBaseButton-primary"],
.stButton>button[kind="primary"],
.stDownloadButton>button[kind="primary"]{
  background:#FAFAFA !important;
  border:1px solid #FAFAFA !important;
  color:#09090B !important;
  font-weight:600 !important;
  box-shadow:none !important;
}
button[kind="primary"] p,
button[kind="primary"] span,
button[kind="primary"] div,
button[data-testid="stBaseButton-primary"] p,
button[data-testid="stBaseButton-primary"] span,
button[data-testid="stBaseButton-primary"] div,
.stButton>button[kind="primary"] *,
.stDownloadButton>button[kind="primary"] *{
  color:#09090B !important;
}
.stButton>button[kind="primary"]:hover,.stDownloadButton>button[kind="primary"]:hover{
  background:#E4E4E7 !important;
  border-color:#E4E4E7 !important;
}
.stButton>button:disabled,.stDownloadButton>button:disabled{
  opacity:0.42 !important;
}

div[data-testid="stExpander"]{
  background:var(--card) !important;
  border:1px solid var(--line) !important;
  border-radius:8px !important;
}
div[data-testid="stTabs"] button[role="tab"]{
  font-size:13px;font-weight:500;color:var(--muted);
}
div[data-testid="stTabs"] button[aria-selected="true"]{
  color:#FAFAFA !important;
}
div[data-testid="stDataFrame"]{
  border:1px solid var(--line);border-radius:8px;overflow:hidden;
}

@media (max-width:1280px){
  .kpi-grid{grid-template-columns:repeat(3,minmax(0,1fr))}
  .cap-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media (max-width:768px){
  .kpi-grid,.cap-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
  .page-title{font-size:18px}.kpi .v{font-size:19px}
}
""" + _sidebar_nav_icon_css() + "\n</style>\n"


def inject_css() -> None:
    st.markdown(CSS + i18n.LANG_CSS, unsafe_allow_html=True)


def render_sidebar_nav() -> str:
    """Sol menüyü 3 kategori başlığı ve monokrom ikonlu st.button öğeleriyle çizer."""
    cur = st.session_state.get("nav_page")
    if cur not in config.MENU_ITEMS:
        cur = config.MENU_ITEMS[0]
        st.session_state["nav_page"] = cur

    for sec_title, items in SIDEBAR_SECTIONS:
        st.markdown(f'<div class="sb-sec-hdr nav-section-title">{sec_title}</div>', unsafe_allow_html=True)
        for item in items:
            idx = config.MENU_ITEMS.index(item)
            st.button(
                item,
                key=f"nav_btn_{idx}",
                type="primary" if item == cur else "secondary",
                use_container_width=True,
                on_click=navigate_to(item),
            )

    active_idx = config.MENU_ITEMS.index(cur)
    st.markdown(
        f"<style>"
        f'section[data-testid="stSidebar"] div.st-key-nav_btn_{active_idx} div[data-testid="stButton"] button,'
        f'section[data-testid="stSidebar"] div.st-key-nav_btn_{active_idx} div[data-testid="stButton"] button:hover{{'
        f"background-color:#18181B !important;"
        f"border:1px solid #27272A !important;"
        f"border-left:2px solid #FAFAFA !important;"
        f"border-radius:6px !important;"
        f"color:#FAFAFA !important;"
        f"min-height:34px !important;"
        f"height:34px !important;"
        f"max-height:34px !important;"
        f"margin:0 !important;"
        f"padding:0 10px !important;"
        f"box-sizing:border-box !important;"
        f"transform:none !important;"
        f"top:auto !important;"
        f"}}"
        f'section[data-testid="stSidebar"] div.st-key-nav_btn_{active_idx} div[data-testid="stButton"] button::before{{'
        f"opacity:1 !important;"
        f"}}"
        f'section[data-testid="stSidebar"] div.st-key-nav_btn_{active_idx} div[data-testid="stButton"] button div,'
        f'section[data-testid="stSidebar"] div.st-key-nav_btn_{active_idx} div[data-testid="stButton"] button p,'
        f'section[data-testid="stSidebar"] div.st-key-nav_btn_{active_idx} div[data-testid="stButton"] button span{{'
        f"color:#FAFAFA !important;"
        f"font-weight:600 !important;"
        f"}}"
        f"</style>",
        unsafe_allow_html=True,
    )
    return cur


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
        ico_html = SVG_ICONS.get(svg_key, SVG_ICONS["database"])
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


def render_topbar(current_page: str = "Genel Bakış") -> None:
    """Minimalist Breadcrumb Topbar: solda Workspace / Aktif Sayfa + dosya durumu, sağda sadece 2 sade aksiyon."""
    from ui.upload import ingest_path

    w = ws()
    key = active_key()
    src = w.sources.get(key, {}) if key else {}
    fname = src.get("file", i18n.tr_text("Henüz dosya yüklenmedi"))
    dot_cls = "" if key else "idle"
    dims_txt = (
        f"{fmt_int(len(w.tables[key]))} x {w.tables[key].shape[1]}"
        if key and key in w.tables
        else "0 x 0"
    )
    ws_lbl = i18n.tr_text("Çalışma Alanı")
    page_lbl = i18n.tr_text(current_page)

    c_left, c_up, c_rep = st.columns([4.1, 1.05, 1.05], gap="small")
    with c_left:
        st.markdown(
            f'<div class="bc-bar">'
            f'<div class="bc-left">'
            f'<div class="bc-crumb"><span>{html.escape(str(ws_lbl))}</span><span class="bc-sep">/</span><b>{html.escape(str(page_lbl))}</b></div>'
            f'<div class="bc-status"><span class="bc-dot {dot_cls}"></span>'
            f'<span>{html.escape(str(fname))}</span>'
            f'<span class="bc-mono">{dims_txt}</span></div>'
            f'</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        if len(w.tables) > 1:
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

    with c_up:
        with st.popover("Dosya Yükle", width="stretch"):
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
                    st.success(f"{f.name} yüklendi ({len(out['keys'])} sayfa).")
                else:
                    for err in out["result"].errors:
                        st.error(err)
            st.button(
                "Örnek Satış Verisi Yükle",
                key="topbar_sample_btn",
                on_click=load_sample_dataset,
                width="stretch",
            )

    with c_rep:
        st.button(
            "Rapor Oluştur",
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
        f"Akıllı Sütun Algılama: {len(guesses)} sütunda eksik/geçici başlık tespit edildi "
        f"({len(high)} yüksek güvenli tahmin, {len(mid)} onay bekleyen, {len(unk)} bilinmeyen)",
        expanded=not compact,
    ):
        if unk:
            st.info(
                f"**{len(unk)} sütunda** gerçek başlık içeriğinden kesin olarak çıkarılamadı "
                f"({', '.join(g.column for g in unk[:5])}). Kurallarımız gereği **uydurma isim üretilmedi**; "
                "geçici sütun adları korundu. Dilerseniz aşağıdan kendiniz adlandırabilirsiniz."
            )
        rows = []
        for g in guesses:
            durum_lbl = (
                "Yüksek Güven"
                if g.status == "auto_ready"
                else "Onay Gerekli (Düşük/Orta Güven)"
                if g.status == "needs_confirmation"
                else "Bilinmiyor (Geçici Ad Korundu)"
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
            rem_miss = [c for c in cur_df.attrs.get("missing_headers", []) if c not in mp]
            new_df.attrs["missing_headers"] = rem_miss
            w.update(cur_key, new_df, "Akıllı sütun adlandırma")
            w.logs[cur_key].add("akıllı_sütun_adı", "", out.detail, out.affected, "sütun")
            history.record("Akıllı sütun adlandırma", w.sources[cur_key].get("file", cur_key), out.detail, len(cur_df), len(new_df))

        st.button(
            "Seçili Sütun İsimlerini Uygula",
            key=f"apply_smart_col_{key}_{'c' if compact else 'f'}",
            type="primary",
            on_click=_apply_col_renames,
        )


def require_data() -> pd.DataFrame | None:
    """Aktif tablo yoksa kullanıcıyı yönlendiren bilgi kartı gösterir ve None döner."""
    df = active_df()
    if df is None:
        st.info(
            "Henüz aktif bir veri tablosu yok. Üst bardaki **Dosya Yükle** menüsünden veya "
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
