"""Veri Düzenleme bileşeni: sütun/satır işlemleri, formül, filtre, grup, pivot, birleştirme, SQL, hücre düzenleyici."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from core import data_transformer as T
from ui.common import page_header, require_data, show_df, table_selector
from ui.state import active_key, ws
from utils import history
from utils.helpers import fmt_int


def _commit(key: str, new_df: pd.DataFrame, op: str, detail: str, affected: int = 0, removed: pd.DataFrame | None = None) -> None:
    w = ws()
    before = len(w.tables[key])
    new_df.attrs = {**w.tables[key].attrs, **new_df.attrs}
    w.update(key, new_df, op)
    w.logs[key].add(op, "", detail, affected, "düzenleme")
    if removed is not None and len(removed):
        r = removed.copy()
        r.insert(0, "Silinme_Nedeni", op)
        w.removed[key] = pd.concat([w.removed[key], r], ignore_index=True, sort=False)
    history.record(op, w.sources[key].get("file", key), detail, before, len(new_df))
    st.session_state["edit_msg"] = f"✅ {detail}"
    st.rerun()


def _save_as_new(name: str, df: pd.DataFrame, origin: str) -> None:
    w = ws()
    key = name
    i = 2
    while key in w.tables:
        key = f"{name} ({i})"
        i += 1
    w.add(key, df, {"file": "(oluşturuldu)", "sheet": key, "method": origin, "warnings": [], "backup": ""})
    w.logs[key].add("tablo_oluştur", "", f"{origin} ile oluşturuldu ({len(df)} satır)", len(df), "düzenleme")
    history.record("Yeni tablo", key, f"{origin}: {len(df)} satır × {df.shape[1]} sütun", 0, len(df))
    st.session_state["edit_msg"] = f"✅ '{key}' adlı yeni tablo çalışma alanına eklendi ve aktif yapıldı."
    st.rerun()


def render(embedded: bool = False) -> None:
    if not embedded:
        page_header(
            "Veri Düzenleme",
            "Sütunları ve satırları düzenleyin; formül, filtre, gruplama, pivot ve SQL ile yeni görünümler oluşturun. Her işlem geri alınabilir.",
        )
    if require_data() is None:
        return
    w = ws()
    key = active_key() if embedded else table_selector("Düzenlenecek tablo", key="edit_tbl")
    df = w.tables[key]
    if msg := st.session_state.pop("edit_msg", None):
        st.success(msg)

    def _undo_edit(cur_key=key):
        lbl = w.undo_last(cur_key)
        if lbl:
            w.logs[cur_key].add("geri_al", "", f"'{lbl}' geri alındı", 0, "sistem")

    top1, top2, top3 = st.columns([1, 1, 4])
    top1.metric("Satır", fmt_int(len(df)))
    top2.metric("Sütun", fmt_int(df.shape[1]))
    top3.button("↩️ Son düzenlemeyi geri al", disabled=not w.undo.get(key), on_click=_undo_edit, key=f"undo_ed_{key}")

    tabs = st.tabs([
        "🧱 Sütunlar",
        "➕ Formül / Yeni Sütun",
        "🔎 Filtre",
        "↕️ Sırala",
        "👥 Grupla",
        "🧮 Pivot",
        "🔗 Birleştir",
        "🦆 SQL",
        "✏️ Hücre Düzenle",
    ])

    # ------------------------------------------------------------ sütunlar
    with tabs[0]:
        sub = st.radio("İşlem", ["Yeniden adlandır", "Sırala", "Birleştir", "Böl", "Sil"], horizontal=True)
        if sub == "Yeniden adlandır":
            ed = st.data_editor(
                pd.DataFrame({"Mevcut ad": [str(c) for c in df.columns], "Yeni ad": [str(c) for c in df.columns]}),
                disabled=["Mevcut ad"],
                hide_index=True,
                width="stretch",
                key=f"ren_{key}_{w.versions[key]}",
            )
            if st.button("Adları uygula", type="primary"):
                mapping = {a: b for a, b in zip(ed["Mevcut ad"], ed["Yeni ad"]) if a != b}
                try:
                    if not mapping:
                        st.info("Değişiklik yok.")
                    else:
                        _commit(key, T.rename_columns(df, mapping), "sütun_adı_değiştir", f"{len(mapping)} sütun yeniden adlandırıldı", len(mapping))
                except T.TransformError as e:
                    st.error(str(e))
        elif sub == "Sırala":
            order = st.multiselect("Sütun sırası (seçtikleriniz başa gelir)", list(df.columns))
            if st.button("Sırayı uygula", type="primary", disabled=not order):
                _commit(key, T.reorder_columns(df, order), "sütun_sırala", f"Sütun sırası değiştirildi ({len(order)} sütun öne alındı)", len(order))
        elif sub == "Birleştir":
            cols = st.multiselect("Birleştirilecek sütunlar", list(df.columns), key="mc_cols")
            c1, c2 = st.columns(2)
            nn = c1.text_input("Yeni sütun adı", "Birleşik")
            sep = c2.text_input("Ayırıcı", " ")
            drop = st.checkbox("Kaynak sütunları kaldır (silinen sütunlar karantinada saklanır)")
            if st.button("Birleştir", type="primary"):
                try:
                    new = T.merge_columns(df, cols, nn, sep, drop)
                    _commit(key, new, "sütun_birleştir", f"{', '.join(cols)} → '{nn}'", len(df))
                except T.TransformError as e:
                    st.error(str(e))
        elif sub == "Böl":
            col = st.selectbox("Bölünecek sütun", list(df.columns))
            c1, c2 = st.columns(2)
            sep = c1.text_input("Ayırıcı", " ", key="sp_sep")
            parts = c2.number_input("Parça sayısı", 2, 10, 2)
            names = st.text_input("Yeni sütun adları (virgülle, boş bırakılırsa otomatik)", "")
            keep = st.checkbox("Kaynak sütunu koru", True)
            if st.button("Böl", type="primary"):
                try:
                    nm = [n.strip() for n in names.split(",") if n.strip()] or None
                    if nm and len(nm) != parts:
                        raise T.TransformError(f"{int(parts)} ad girmelisiniz.")
                    _commit(key, T.split_column(df, col, sep, int(parts), nm, keep), "sütun_böl", f"'{col}' {int(parts)} parçaya bölündü", len(df))
                except T.TransformError as e:
                    st.error(str(e))
        else:
            cols = st.multiselect("Silinecek sütunlar", list(df.columns), key="dc_cols")
            ok = st.checkbox("Seçili sütunların silinmesini onaylıyorum (geri alınabilir, orijinal yedeklidir)")
            if st.button("Sütunları sil", type="primary", disabled=not (cols and ok)):
                try:
                    _commit(key, T.drop_columns(df, cols), "sütun_sil", f"{len(cols)} sütun silindi: {', '.join(cols)}", len(cols))
                except T.TransformError as e:
                    st.error(str(e))

    # ------------------------------------------------------------ formül
    with tabs[1]:
        st.markdown(
            'Sütunları **[Sütun Adı]** biçiminde yazın. Örnek: `[Adet] * [Birim Fiyat] * 1.2`, '
            '`IF([Toplam] > 1000, "Yüksek", "Normal")`, `ROUND([Toplam] / [Adet], 2)`, `YEAR([Tarih])`. '
            'Desteklenen: `+ - * / ^ %`, karşılaştırma, `AND/OR`, '
            '`IF, ROUND, ABS, SQRT, LOG, EXP, MIN, MAX, SUM, AVERAGE, UPPER, LOWER, LEN, CONCAT, YEAR, MONTH, DAY`.'
        )
        st.caption("Güvenlik: formüller Python/Excel kodu olarak çalıştırılmaz; yalnızca beyaz listedeki işlemler hesaplanır.")
        name = st.text_input("Yeni sütun adı", "Yeni_Sütun")
        mode = st.radio("Değer türü", ["Formül", "Sabit değer"], horizontal=True)
        if mode == "Formül":
            fx = st.text_input("Formül", "")
            if fx:
                try:
                    prev = T.evaluate_formula(df.head(200), fx)
                    st.dataframe(pd.DataFrame({"Önizleme": prev.head(8)}), width="stretch")
                except T.TransformError as e:
                    st.error(str(e))
            if st.button("Sütunu ekle", type="primary", disabled=not fx):
                try:
                    _commit(key, T.add_column(df, name, formula=fx), "yeni_sütun", f"'{name}' = {fx}", len(df))
                except T.TransformError as e:
                    st.error(str(e))
        else:
            cv = st.text_input("Sabit değer", "")
            if st.button("Sütunu ekle", type="primary", key="addconst"):
                try:
                    _commit(key, T.add_column(df, name, constant=cv), "yeni_sütun", f"'{name}' sabit değerle eklendi", len(df))
                except T.TransformError as e:
                    st.error(str(e))

    # ------------------------------------------------------------ filtre
    with tabs[2]:
        n = st.number_input("Koşul sayısı", 1, 5, 1)
        logic = st.radio("Koşullar arası", ["VE", "VEYA"], horizontal=True)
        conds = []
        for i in range(int(n)):
            c1, c2, c3 = st.columns([2, 1.3, 2])
            col = c1.selectbox("Sütun", list(df.columns), key=f"fc{i}")
            op = c2.selectbox("İşleç", T.FILTER_OPS, key=f"fo{i}")
            val = c3.text_input("Değer", key=f"fv{i}", disabled=op in ("boş", "dolu"))
            conds.append({"column": col, "op": op, "value": val})
        active_conds = [c for c in conds if c["op"] in ("boş", "dolu") or str(c.get("value", "")).strip() != ""]
        if not active_conds:
            st.caption("Filtrelemek için yukarıya bir koşul değeri girin (veya 'boş'/'dolu' işleçlerini seçin).")
        else:
            try:
                flt = T.filter_dataframe(df, active_conds, logic)
                st.info(f"Filtre sonucu: **{fmt_int(len(flt))}** / {fmt_int(len(df))} satır")
                show_df(flt.head(200), 280)
                c1, c2 = st.columns(2)
                if c1.button("Yeni tablo olarak kaydet (güvenli)", type="primary"):
                    _save_as_new(f"{key} • filtre", flt.reset_index(drop=True), "Filtre")
                ok = c2.checkbox(f"Mevcut tabloyu filtrele ({fmt_int(len(df) - len(flt))} satır dışarıda kalır; karantinada saklanır)")
                if c2.button("Mevcut tabloya uygula", disabled=not ok):
                    removed = df.drop(index=flt.index)
                    rm = removed.copy()
                    rm.insert(0, "Orijinal_Satır", np.flatnonzero(df.index.isin(removed.index)) + 2)
                    _commit(key, flt.reset_index(drop=True), "filtrele", f"Filtre uygulandı: {len(df) - len(flt)} satır çıkarıldı", len(df) - len(flt), rm)
            except T.TransformError as e:
                st.error(str(e))

    # ------------------------------------------------------------ sırala
    with tabs[3]:
        by = st.multiselect("Sıralama sütunları (öncelik sırasıyla)", list(df.columns))
        asc = st.radio("Yön", ["Artan", "Azalan"], horizontal=True) == "Artan"
        if st.button("Sırala", type="primary", disabled=not by):
            try:
                _commit(key, T.sort_dataframe(df, by, asc).reset_index(drop=True), "sırala", f"{', '.join(by)} sütun(lar)a göre {'artan' if asc else 'azalan'} sıralandı", len(df))
            except T.TransformError as e:
                st.error(str(e))

    # ------------------------------------------------------------ grupla
    with tabs[4]:
        by = st.multiselect("Gruplama sütunları", list(df.columns), key="g_by")
        num_cols = [c for c in df.columns if c not in by]
        agg_cols = st.multiselect("Özetlenecek sütunlar", num_cols, key="g_cols")
        aggs = {}
        for c in agg_cols:
            aggs[c] = st.selectbox(f"'{c}' için işlev", list(T.AGG_FUNCS), key=f"gf_{c}")
        if st.button("Gruplamayı hesapla", type="primary", disabled=not (by and aggs)):
            try:
                st.session_state["group_res"] = T.group_dataframe(df, by, aggs)
            except Exception as e:
                st.error(f"Gruplama hatası: {e}")
        if (gr := st.session_state.get("group_res")) is not None:
            show_df(gr, 300)
            if st.button("Sonucu yeni tablo olarak kaydet", key="g_save"):
                st.session_state.pop("group_res", None)
                _save_as_new(f"{key} • grup", gr, "Gruplama")

    # ------------------------------------------------------------ pivot
    with tabs[5]:
        c1, c2 = st.columns(2)
        idx = c1.multiselect("Satırlar", list(df.columns), key="p_idx")
        cols = c2.multiselect("Sütunlar (isteğe bağlı)", [c for c in df.columns if c not in idx], key="p_cols")
        c3, c4 = st.columns(2)
        val = c3.selectbox("Değer sütunu", list(df.columns), key="p_val")
        fn = c4.selectbox("İşlev", list(T.AGG_FUNCS), key="p_fn")
        if st.button("Pivot oluştur", type="primary", disabled=not idx):
            try:
                st.session_state["pivot_res"] = T.pivot_table(df, idx, cols, val, fn)
            except Exception as e:
                st.error(f"Pivot hatası: {e}")
        if (pr := st.session_state.get("pivot_res")) is not None:
            show_df(pr, 320)
            if st.button("Pivotu yeni tablo olarak kaydet", key="p_save"):
                st.session_state.pop("pivot_res", None)
                _save_as_new(f"{key} • pivot", pr, "Pivot")

    # ------------------------------------------------------------ birleştir
    with tabs[6]:
        st.caption("Aynı yapıdaki sayfaları veya farklı dosyalardan gelen benzer tabloları alt alta birleştirir. Gelişmiş sütun eşleştirme için **Toplu İşlem** menüsünü de kullanabilirsiniz.")
        picks = st.multiselect("Birleştirilecek tablolar", list(w.tables), default=[key] if key in w.tables else [])
        add_src = st.checkbox("Kaynak sütunu ekle", True)
        dd = st.checkbox("Birleştirme sonrası yinelenen satırları kaldır")
        if len(picks) >= 2:
            try:
                merged, rep = T.merge_sheets({p: w.tables[p] for p in picks}, "Kaynak" if add_src else None)
                st.write(f"**Ortak sütun:** {len(rep['ortak'])} • **Toplam satır:** {fmt_int(len(merged))}")
                for n_, extra in rep["tek"].items():
                    if extra:
                        st.warning(f"'{n_}' tablosuna özgü sütunlar (diğerlerinde boş kalacak): {', '.join(map(str, extra))}")
                if dd:
                    from utils.helpers import duplicated_mask

                    cols_ = [c for c in merged.columns if c != "Kaynak"]
                    merged = merged[~duplicated_mask(merged, subset=cols_)].reset_index(drop=True)
                    st.caption(f"Yinelenenler çıkarıldıktan sonra: {fmt_int(len(merged))} satır")
                show_df(merged.head(100), 260)
                if st.button("Birleştirilmiş tabloyu kaydet", type="primary"):
                    _save_as_new("Birleştirilmiş", merged, "Birleştirme")
            except T.TransformError as e:
                st.error(str(e))
        else:
            st.info("En az 2 tablo seçin. Başka dosyaları üst alandaki **📂 Dosya Yükle / Değiştir** bölümünden ekleyebilirsiniz.")

    # ------------------------------------------------------------ SQL
    with tabs[7]:
        st.caption("DuckDB ile SQL: tablo adı `tablo`. Yalnızca tek bir SELECT/WITH sorgusu çalışır; dosya/ağ erişimi kapalıdır.")
        q = st.text_area("SQL sorgusu", "SELECT * FROM tablo LIMIT 100", height=110)
        if st.button("Sorguyu çalıştır", type="primary"):
            try:
                st.session_state["sql_res"] = T.run_sql(df, q)
            except T.TransformError as e:
                st.error(str(e))
        if (sr := st.session_state.get("sql_res")) is not None:
            st.write(f"{fmt_int(len(sr))} satır")
            show_df(sr, 300)
            if st.button("Sonucu yeni tablo olarak kaydet", key="sql_save"):
                st.session_state.pop("sql_res", None)
                _save_as_new(f"{key} • sql", sr, "SQL")

    # ------------------------------------------------------------ hücre düzenle
    with tabs[8]:
        st.caption("Hücreleri doğrudan düzenleyin. Satır eklenmez/silinmez; yalnızca hücre değerleri değişir.")
        c1, c2 = st.columns(2)
        start = c1.number_input("Başlangıç satırı", 1, max(1, len(df)), 1)
        cnt = c2.number_input("Satır sayısı (en fazla 500)", 1, 500, min(50, max(1, len(df))))
        sub = df.iloc[int(start) - 1 : int(start) - 1 + int(cnt)]
        edited = st.data_editor(sub, num_rows="fixed", width="stretch", key=f"cell_{key}_{w.versions[key]}_{int(start)}_{int(cnt)}")
        if st.button("Hücre değişikliklerini uygula", type="primary"):
            new = df.copy()
            changed = 0
            for c in sub.columns:
                a, b = sub[c], edited[c]
                diff = ~((a == b) | (a.isna() & b.isna()))
                if diff.any():
                    new[c] = new[c].astype(object) if not pd.api.types.is_numeric_dtype(new[c]) and not pd.api.types.is_datetime64_any_dtype(new[c]) else new[c]
                    new.loc[sub.index[diff.to_numpy()], c] = b[diff.to_numpy()]
                    changed += int(diff.sum())
            if changed:
                _commit(key, new, "hücre_düzenle", f"{changed} hücre elle düzenlendi", changed)
            else:
                st.info("Değişiklik yok.")
