"""EXCEL MASTER PRO — Kurumsal Veri Analiz, Temizleme ve İş Zekâsı Platformu.

Çalıştırma:  streamlit run app.py
"""
from __future__ import annotations

import html

import streamlit as st

import config

st.set_page_config(
    page_title=config.APP_NAME,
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
            f'<div><b>{config.APP_NAME}</b><small>{html.escape(str(i18n.tr_text("Kurumsal Veri Zekâsı & BI")))}</small></div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        page = common.render_sidebar_nav()
        st.divider()
        w = ws()
        akey = active_key()
        if akey and akey in w.tables:
            df = w.tables[akey]
            an = get_analysis(akey)
            fname = html.escape(str(w.sources[akey].get("file", akey)))
            st.markdown(
                f'<div class="sb-meta">'
                f'<div class="sb-meta-lbl">{html.escape(str(i18n.tr_text("AKTİF ÇALIŞMA ALANI")))}</div>'
                f'<div class="sb-meta-file">{fname}</div>'
                f'<div class="sb-meta-num">{fmt_int(len(df))} x {df.shape[1]} · {fmt_num(an.quality["score"], 1)}/100</div>'
                f'</div>',
                unsafe_allow_html=True,
            )
        else:
            st.caption("Henüz tablo yüklenmedi")

        i18n.render_sidebar_footer(config.APP_VERSION)

    try:
        common.render_topbar(page)
        PAGES[page]()
    except Exception as e:  # uygulama çökmesin; hata kullanıcıya gösterilsin (hassas veri içermeden)
        log.exception("Sayfa hatası (%s): %s", page, type(e).__name__)
        st.error(f"Bu sayfada beklenmeyen bir hata oluştu: **{type(e).__name__}** — {str(e)[:200]}")
        st.caption(
            "Hata ayrıntıları output/logs/app.log dosyasına (hassas veriler maskelenerek) yazıldı. "
            "İşleminizi geri alabilir veya farklı bir tablo deneyebilirsiniz."
        )


main()
