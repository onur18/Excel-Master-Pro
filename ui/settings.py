"""Ayarlar sayfası ve ayar erişimi."""
from __future__ import annotations

import shutil

import streamlit as st

import config
from ui.common import page_header
from utils import history

DEFAULTS = {"csv_sep": ";", "csv_encoding": "utf-8-sig", "csv_decimal": ",", "dayfirst": True,
            "chart_rows": config.CHART_SAMPLE_ROWS, "analysis_rows": config.ANALYSIS_SAMPLE_ROWS}


def get_setting(name: str):
    return st.session_state.setdefault("settings", dict(DEFAULTS)).get(name, DEFAULTS[name])


def apply_runtime_settings() -> None:
    config.DAYFIRST = bool(get_setting("dayfirst"))
    config.CHART_SAMPLE_ROWS = int(get_setting("chart_rows"))
    config.ANALYSIS_SAMPLE_ROWS = int(get_setting("analysis_rows"))


def render() -> None:
    page_header("Ayarlar", "Dışa aktarma, analiz ve gizlilik ayarları.")
    s = st.session_state.setdefault("settings", dict(DEFAULTS))
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("CSV dışa aktarma")
        s["csv_sep"] = st.selectbox("Ayırıcı", [";", ",", "\t", "|"], index=[";", ",", "\t", "|"].index(s["csv_sep"]), format_func=lambda x: {"\t": "Sekme"}.get(x, x))
        s["csv_encoding"] = st.selectbox("Kodlama", ["utf-8-sig", "utf-8", "cp1254"], index=["utf-8-sig", "utf-8", "cp1254"].index(s["csv_encoding"]),
                                         help="utf-8-sig: Excel'de Türkçe karakterler doğru görünür.")
        s["csv_decimal"] = st.selectbox("Ondalık ayracı", [",", "."], index=[",", "."].index(s["csv_decimal"]))
    with c2:
        st.subheader("Analiz")
        s["dayfirst"] = st.toggle("Belirsiz tarihlerde gün/ay sırası (GG/AA/YYYY)", s["dayfirst"], help="Kapalıysa AA/GG/YYYY varsayılır.")
        s["chart_rows"] = st.number_input("Grafiklerde en fazla nokta (örneklem)", 1000, 200_000, int(s["chart_rows"]), 1000)
        s["analysis_rows"] = st.number_input("Ağır analizlerde örneklem satırı", 10_000, 2_000_000, int(s["analysis_rows"]), 10_000,
                                             help="Korelasyon, aykırı değer ve tür algılama bu kadar satır üzerinden yapılır.")
    apply_runtime_settings()
    st.caption("Ayarlar bu oturum için geçerlidir.")
    st.divider()
    st.subheader("Gizlilik ve depolama")
    st.write(f"- Veriler **yalnızca yerelde** işlenir; dış servise gönderilmez, telemetri kapalıdır.\n- Orijinal yedekler: `{config.ORIGINALS_DIR}`\n"
             f"- Dışa aktarımlar: `{config.EXPORTS_DIR}`\n- Geçici dosyalar: `{config.TEMP_DIR}`")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("🧹 Geçici dosyaları temizle"):
            n = 0
            for p in config.TEMP_DIR.iterdir():
                try:
                    shutil.rmtree(p) if p.is_dir() else p.unlink()
                    n += 1
                except Exception as e:
                    st.warning(f"Silinemedi: {p.name} ({type(e).__name__})")
            st.success(f"{n} geçici öğe temizlendi.")
    with c2:
        ok = st.checkbox("İşlem geçmişinin silinmesini onaylıyorum")
        if st.button("🗑️ Geçmişi sil", disabled=not ok):
            st.success(f"{history.clear_history()} kayıt silindi.")
    st.caption(f"{config.APP_NAME} v{config.APP_VERSION}")
