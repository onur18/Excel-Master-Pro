"""Dosya Karşılaştırma bileşeni."""
from __future__ import annotations

import streamlit as st

from core.data_transformer import TransformError
from core.file_comparator import compare_dataframes, match_columns, merge_files, suggest_key
from exporters.excel_exporter import diff_report_bytes
from ui.common import kpi_cards, page_header, show_df
from ui.state import session_dir, ws
from ui.upload import ingest_path
from utils import history
from utils.helpers import fmt_int
from utils.validators import safe_filename


def render(embedded: bool = False) -> None:
    if not embedded:
        page_header(
            "Dosya Karşılaştırma",
            "İki tabloyu karşılaştırın: ortak sütunlar, farklı/eksik kayıtlar ve değişen hücreler. Fark raporu Excel olarak indirilebilir.",
        )
    w = ws()
    with st.expander("➕ Karşılaştırma için ek dosya yükle"):
        f = st.file_uploader(
            "Dosya",
            key="cmp_upl",
            type=[e.lstrip(".") for e in ["xlsx", "xls", "xlsm", "csv", "tsv", "ods", "txt", "json", "parquet"]],
        )
        if f is not None and st.session_state.get("cmp_last") != (f.name, f.size):
            st.session_state["cmp_last"] = (f.name, f.size)
            p = session_dir() / f"cmp_{safe_filename(f.name)}"
            p.write_bytes(f.getbuffer())
            out = ingest_path(p, f.name)
            if out["result"].ok:
                st.success(f"{f.name} yüklendi ({len(out['keys'])} tablo).")
            else:
                for e in out["result"].errors:
                    st.error(e)

    keys = list(w.tables)
    if len(keys) < 2:
        st.info("Karşılaştırma için en az 2 tablo gerekir. Yukarıdan veya üst alandaki **📂 Dosya Yükle / Değiştir** bölümünden ikinci bir dosya yükleyin.")
        return
    c1, c2 = st.columns(2)
    ka = c1.selectbox("Tablo A (referans)", keys, index=0, key="cmp_ka")
    kb = c2.selectbox("Tablo B (karşılaştırılan)", keys, index=1 if len(keys) > 1 else 0, key="cmp_kb")
    if ka == kb:
        st.warning("Farklı iki tablo seçin.")
        return
    A, B = w.tables[ka], w.tables[kb]
    cmap = match_columns(A, B)
    common_a = [cmap[c] for c in B.columns if c in cmap]
    st.write(f"**Ortak sütunlar ({len(common_a)}):** {', '.join(map(str, common_a)) or '—'}")
    if not common_a:
        st.error("Ortak sütun bulunamadı; karşılaştırma yapılamaz.")
        return
    sug = suggest_key(A, B, cmap)
    key_cols = st.multiselect(
        "Anahtar sütun(lar) (kayıtları eşleştirmek için)",
        common_a,
        default=sug or [],
        help="Her kaydı benzersiz tanımlayan sütun (ör. Sipariş No). Boş bırakılırsa tüm sütunların birebir eşleşmesine bakılır.",
    )
    if sug:
        st.caption(f"💡 Önerilen anahtar: {sug[0]} (her iki tabloda da benzersiz)")
    if st.button("🔍 Karşılaştır", type="primary"):
        try:
            with st.spinner("Karşılaştırılıyor..."):
                res = compare_dataframes(A, B, key_cols or None, ka.split(" › ")[0][:20], kb.split(" › ")[0][:20])
            st.session_state["cmp_res"] = (ka, kb, res)
            history.record("Karşılaştırma", f"{ka} ↔ {kb}", str(res.summary()), len(A), len(B))
        except (ValueError, TransformError) as e:
            st.error(str(e))
    stored = st.session_state.get("cmp_res")
    if not stored or stored[0] != ka or stored[1] != kb:
        return
    res = stored[2]
    s = res.summary()
    kpi_cards([
        {
            "label": "Ortak Sütun",
            "value": s["Ortak sütun"],
            "sub": "A'ya özgü " + str(s["Yalnız A'da sütun"]) + " • B'ye özgü " + str(s["Yalnız B'de sütun"]),
            "svg": "columns",
        },
        {
            "label": "Yalnız A'da Kayıt",
            "value": fmt_int(s["Yalnız A'da kayıt"]),
            "sub": "B'de yok",
            "tone": "warn" if s["Yalnız A'da kayıt"] else "good",
            "svg": "database",
        },
        {
            "label": "Yalnız B'de Kayıt",
            "value": fmt_int(s["Yalnız B'de kayıt"]),
            "sub": "A'da yok",
            "tone": "warn" if s["Yalnız B'de kayıt"] else "good",
            "svg": "database",
        },
        {
            "label": "Değişen Hücre",
            "value": fmt_int(s["Değişen hücre"]),
            "sub": f"{fmt_int(s['Değişen kayıt'])} kayıtta",
            "tone": "bad" if s["Değişen hücre"] else "good",
            "svg": "alert",
        },
    ])
    for n in res.notes:
        st.info(n)
    t1, t2, t3, t4, t5 = st.tabs(["Değişen Hücreler", "Yalnız A'da", "Yalnız B'de", "Sütun Farkları", "Birleştir / Rapor"])
    with t1:
        if res.key:
            show_df(res.changed_cells, 380) if len(res.changed_cells) else st.success("Ortak kayıtlarda değişen hücre yok.")
            if len(res.changed_cells):
                st.dataframe(res.changed_cells.groupby("Sütun").size().reset_index(name="Değişen hücre"), hide_index=True, width="stretch")
        else:
            st.info("Değişen hücre analizi için anahtar sütun seçin.")
    with t2:
        show_df(res.only_in_a, 340) if len(res.only_in_a) else st.success("A'daki tüm kayıtlar B'de var.")
    with t3:
        show_df(res.only_in_b, 340) if len(res.only_in_b) else st.success("B'deki tüm kayıtlar A'da var.")
    with t4:
        st.write("**Yalnız A'da olan sütunlar:**", ", ".join(map(str, res.only_in_a_columns)) or "—")
        st.write("**Yalnız B'de olan sütunlar:**", ", ".join(map(str, res.only_in_b_columns)) or "—")
    with t5:
        st.download_button(
            "📥 Fark Raporunu İndir (Excel)",
            diff_report_bytes(res),
            "fark_raporu.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
        )
        st.divider()
        st.markdown("**Tabloları birleştir**")
        dd = st.checkbox("Yinelenen satırları kaldır", key="cmp_dd")
        if st.button("A + B birleştir ve yeni tablo olarak kaydet"):
            from ui.editing import _save_as_new

            _save_as_new("A+B Birleşik", merge_files({ka: A, kb: B}, dedupe=dd), "Dosya birleştirme")
