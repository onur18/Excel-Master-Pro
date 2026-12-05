"""EXCEL MASTER PRO — Kurumsal SaaS Veri Analiz, Temizleme ve İş Zekâsı Platformu.

Çalıştırma:  streamlit run app.py
"""
from __future__ import annotations

import streamlit as st

import config

st.set_page_config(
    page_title=config.APP_NAME,
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

from ui import (  # noqa: E402
    analysis,
    batch,
    cleaning,
    common,
    dashboard,
    error_detector,
    history as history_page,
    overview,
    preview,
    quality,
    reports,
    settings,
)
from ui.state import active_key, get_analysis, ws  # noqa: E402
from utils import i18n  # noqa: E402
from utils.helpers import fmt_int, fmt_num  # noqa: E402
from utils.logger import get_logger  # noqa: E402

log = get_logger("app")

ICONS = {
    "Genel Bakış": "💠",
    "Veri Önizleme": "👁️",
    "Veri Kalitesi": "🎯",
    "Hata Dedektörü": "🛡️",
    "Otomatik Temizleme": "🧹",
    "Veri Analizi": "📐",
    "Grafikler": "📊",
    "Raporlama": "📑",
    "Toplu İşlem": "📦",
    "İşlem Geçmişi": "🕘",
    "Ayarlar": "⚙️",
}

PAGES = {
    "Genel Bakış": overview.render,
    "Veri Önizleme": preview.render,
    "Veri Kalitesi": quality.render,
    "Hata Dedektörü": error_detector.render,
    "Otomatik Temizleme": cleaning.render,
    "Veri Analizi": analysis.render,
    "Grafikler": dashboard.render,
    "Raporlama": reports.render,
    "Toplu İşlem": batch.render,
    "İşlem Geçmişi": history_page.render,
    "Ayarlar": settings.render,
}


def main() -> None:
    i18n.patch_streamlit()
    i18n.init_language()
    common.inject_css()
    settings.apply_runtime_settings()

    with st.sidebar:
        st.markdown(
            f'<div class="brand">'
            f'<div class="logo">EM</div>'
            f'<div><b>{config.APP_NAME}</b><small>Kurumsal Veri Zekâsı & BI</small></div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        i18n.render_language_selector()
        page = st.radio(
            "Sol Menü",
            config.MENU_ITEMS,
            format_func=lambda p: f"{ICONS.get(p, '•')}  {p}",
            label_visibility="collapsed",
            key="nav_page",
        )
        st.divider()
        w = ws()
        akey = active_key()
        if akey and akey in w.tables:
            df = w.tables[akey]
            an = get_analysis(akey)
            st.caption("AKTİF ÇALIŞMA ALANI")
            st.markdown(
                f"**{w.sources[akey].get('file', akey)}**  \n"
                f"<span style='font-size:12px;color:#94A3B8'>"
                f"{fmt_int(len(df))} satır × {df.shape[1]} sütun • "
                f"Kalite: <b style='color:#22D3EE'>{fmt_num(an.quality['score'], 1)}/100</b>"
                f"</span>",
                unsafe_allow_html=True,
            )
        else:
            st.caption("Henüz tablo yüklenmedi")
        st.caption(f"v{config.APP_VERSION} • 🔒 %100 Yerel Veri Güvenliği")

    try:
        common.render_topbar()
        PAGES[page]()
    except Exception as e:  # uygulama çökmesin; hata kullanıcıya gösterilsin (hassas veri içermeden)
        log.exception("Sayfa hatası (%s): %s", page, type(e).__name__)
        st.error(f"Bu sayfada beklenmeyen bir hata oluştu: **{type(e).__name__}** — {str(e)[:200]}")
        st.caption(
            "Hata ayrıntıları output/logs/app.log dosyasına (hassas veriler maskelenerek) yazıldı. "
            "İşleminizi geri alabilir veya farklı bir tablo deneyebilirsiniz."
        )


main()
