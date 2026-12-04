"""İşlem Geçmişi sayfası."""
from __future__ import annotations

import streamlit as st

from ui.common import page_header
from ui.state import ws
from utils import history


def render() -> None:
    page_header("İşlem Geçmişi", "Bu oturumdaki ayrıntılı denetim günlüğü ve kalıcı işlem geçmişi.")
    w = ws()
    t1, t2 = st.tabs(["🧾 Bu Oturum (Ayrıntılı Günlük)", "🗄️ Kalıcı İşlem Geçmişi"])
    with t1:
        if not w.tables:
            st.info("Henüz açık bir veri tablosu bulunmuyor.")
        for key, lg in w.logs.items():
            df = lg.to_dataframe()
            with st.expander(f"{key} — {len(df)} kayıt", expanded=len(w.tables) == 1):
                if df.empty:
                    st.caption("İşlem kaydı yok.")
                else:
                    st.dataframe(df, width="stretch", hide_index=True)
                    st.download_button(
                        "📥 İşlem Günlüğünü CSV İndir",
                        df.to_csv(index=False, sep=";").encode("utf-8-sig"),
                        f"islem_gunlugu_{abs(hash(key)) % 10000}.csv",
                        "text/csv",
                        key=f"lg_{key}",
                    )
    with t2:
        h = history.list_history(1000)
        if h.empty:
            st.info("Kayıtlı geçmiş bulunmuyor.")
        else:
            q = st.text_input("🔎 Geçmişte ara", key="hist_search")
            if q:
                h = h[h.apply(lambda r: q.lower() in " ".join(map(str, r.values)).lower(), axis=1)]
            st.dataframe(h, width="stretch", hide_index=True)
