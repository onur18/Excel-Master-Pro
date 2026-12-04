"""Veri Önizleme sayfası: akıllı sütun algılama, filtreli tablo görüntüleyici, sütun türleri ve başlık yönetimi."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core.data_transformer import TransformError, demote_header_to_row, promote_row_to_header
from ui.common import page_header, render_smart_column_panel, require_data, show_df
from ui.state import active_key, get_analysis, ws
from utils.helpers import fmt_int


def render() -> None:
    page_header(
        "Veri Önizleme",
        "Yüklenen tabloyu inceleyin, arayın, akıllı sütun başlığı tahminlerini yönetin ve algılanan veri türlerini denetleyin.",
    )
    if require_data() is None:
        return

    w = ws()
    key = active_key()
    df = w.tables[key]
    src = w.sources.get(key, {})

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Toplam Satır", fmt_int(len(df)))
    c2.metric("Toplam Sütun", fmt_int(df.shape[1]))
    c3.metric("Boş Hücre", fmt_int(int(df.isna().sum().sum())))
    c4.metric("Aktif Sayfa", src.get("sheet", "-"))

    # İsimsiz / geçici başlıklı sütunlar varsa Akıllı Sütun Algılama panelini göster
    render_smart_column_panel(key, compact=False)

    t1, t2, t3, t4 = st.tabs([
        "📋 Veri İnceleme & Arama",
        "🧬 Sütun Türleri ve Profilleri",
        "🛠️ Başlık Satırı & Tablo Yönetimi",
        "ℹ️ Dosya & Yedek Bilgisi",
    ])

    with t1:
        default_cols = list(df.columns)[:30] if df.shape[1] > 30 else list(df.columns)
        cols = st.multiselect("Gösterilecek sütunlar", list(df.columns), default=default_cols, key=f"prev_cols_{key}")
        m_col1, m_col2, m_col3 = st.columns([1.4, 1.2, 1.8])
        mode = m_col1.radio("Görünüm", ["İlk satırlar", "Son satırlar", "Rastgele örnek"], horizontal=True, key=f"prev_mode_{key}")
        n = m_col2.slider("Satır sayısı", 10, 1000, 100, 10, key=f"prev_n_{key}")
        q = m_col3.text_input("🔎 Tüm sütunlarda ara", "", key=f"prev_q_{key}")

        view = df[cols] if cols else df
        if q.strip():
            mask = pd.Series(False, index=view.index)
            for c in view.columns:
                mask |= view[c].astype(str).str.contains(q, case=False, regex=False, na=False)
            view = view[mask]
            st.caption(f"🔎 {fmt_int(len(view))} eşleşen satır bulundu.")

        if mode == "İlk satırlar":
            view = view.head(n)
        elif mode == "Son satırlar":
            view = view.tail(n)
        elif len(view):
            view = view.sample(min(n, len(view)), random_state=1)
        show_df(view, height=460)

    with t2:
        with st.spinner("Sütun türleri analiz ediliyor..."):
            an = get_analysis(key)
        rows = []
        for c, t in an.types.items():
            p = an.profiles[c]
            rows.append({
                "Sütun": str(c),
                "Algılanan Tür": t.kind,
                "Saklanan Tür": t.dtype,
                "Güven": f"%{t.confidence * 100:.0f}",
                "Eksik (%)": round(p["eksik_oran"], 1),
                "Benzersiz": p["benzersiz"],
                "Önerilen Dönüşüm": f"→ {t.convertible_to}" if t.convertible_to else ("Karışık değerler" if t.kind == "mixed" else "Uygun"),
            })
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    with t3:
        st.markdown(
            '<div class="card"><h4>🛠️ Başlık Satırı Düzeltme Araçları</h4>'
            '<p>Otomatik başlık satırı algılamasını manuel olarak değiştirmek isterseniz aşağıdaki geri alınabilir araçları kullanabilirsiniz.</p></div>',
            unsafe_allow_html=True,
        )
        col_a, col_b = st.columns(2)
        with col_a:
            pos = st.number_input("Başlık yapılacak veri satırı (1 = ilk veri satırı)", 1, max(1, len(df)), 1, key=f"prom_pos_{key}")

            def _do_promote(cur_key=key, cur_df=df, rpos=int(pos)):
                try:
                    w.update(cur_key, promote_row_to_header(cur_df, rpos - 1), "Başlık satırı yükseltildi")
                    w.logs[cur_key].add("başlık_yükselt", "", f"{rpos}. veri satırı başlık yapıldı", rpos, "düzenleme")
                except TransformError as err:
                    st.session_state["prev_hdr_err"] = str(err)

            st.button("⬆️ Seçili Satırı Başlık Yap", on_click=_do_promote, key=f"btn_promote_{key}")
            if hdr_err := st.session_state.pop("prev_hdr_err", None):
                st.error(hdr_err)

        with col_b:
            st.write("")
            st.write("")

            def _do_demote(cur_key=key, cur_df=df):
                w.update(cur_key, demote_header_to_row(cur_df), "Başlık veriye çevrildi")
                w.logs[cur_key].add("başlık_indir", "", "Mevcut başlık ilk veri satırı yapıldı", 1, "düzenleme")

            st.button("⬇️ Mevcut Başlığı İlk Veri Satırına Çevir", on_click=_do_demote, key=f"btn_demote_{key}")

        st.divider()
        ok_rm = st.checkbox(
            "Bu tabloyu çalışma alanından kaldırmak istediğimi onaylıyorum (orijinal dosya yedeği korunur)",
            key=f"rm_ok_{key}",
        )

        def _do_remove_tbl(cur_key=key):
            w.remove(cur_key)

        st.button("🗑️ Aktif Tabloyu Çalışma Alanından Kaldır", disabled=not ok_rm, on_click=_do_remove_tbl, key=f"btn_rm_{key}")

    with t4:
        st.write(
            f"**Dosya Adı:** {src.get('file', '-')}  \n"
            f"**Yükleme Tarihi:** {src.get('uploaded_at', '-')}  \n"
            f"**Çalışma Sayfası / Tablo:** {src.get('sheet', '-')}  \n"
            f"**Okuma Motoru:** {src.get('method', '-')}"
        )
        for wmsg in src.get("warnings", []):
            st.warning(wmsg)
        if src.get("backup"):
            st.caption(f"🔒 Orijinal dosya yedeği: `{src['backup']}`")
        st.write("**Derin Bellek Kullanımı:**", f"{df.memory_usage(deep=True).sum() / 1024 / 1024:.2f} MB")
