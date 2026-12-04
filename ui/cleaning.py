"""Otomatik Temizleme sayfası: analiz → öneri → onay → uygula → geri al."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core.anomaly_detector import detect_outliers, isolation_forest_outliers
from core.cleaning_engine import CleaningEngine
from ui.common import badge, kpi_cards, navigate_to, page_header, require_data, show_df
from ui.dashboard import get_dashboard
from ui.state import active_key, get_analysis, ws
from utils import history
from utils.helpers import fmt_int


def render() -> None:
    page_header(
        "Otomatik Veri Temizleme Motoru",
        "Sorunlar yapay zekâ destekli kurallarla tespit edilir. Güvenli düzeltmeler önceden seçilir; veri silen işlemler yalnızca açık onayınızla uygulanır ve karantinada saklanır.",
    )
    if require_data() is None:
        return

    w = ws()
    key = active_key()
    df = w.tables[key]
    with st.spinner("Veri ve temizleme önerileri analiz ediliyor..."):
        an = get_analysis(key)
        dash = get_dashboard(key)

    # Önce / Sonra karşılaştırmalı 6 KPI kartı
    kpi_cards(dash.kpis)

    tabs = st.tabs([
        "🧹 Temizleme Önerileri",
        "⚠️ Hatalı Hücreler",
        "📈 Aykırı Değerler",
        "🔗 Benzer / Bozuk Sütunlar",
        "🧱 Veri Bütünlüğü",
        "🧾 İşlem Günlüğü",
    ])

    # ---------------------------------------------------------------- öneriler
    with tabs[0]:
        engine = CleaningEngine()
        ver = w.versions.get(key, 0)
        cache = st.session_state.setdefault("sug_cache", {})
        if cache.get(key, (None,))[0] != ver:
            with st.spinner("Temizleme önerileri hazırlanıyor..."):
                cache[key] = (ver, engine.suggest(df, an.types))
        sugs = cache[key][1]
        if not sugs:
            st.success("🎉 Otomatik temizleme önerisi bulunmadı; tablo temiz ve standart durumda.")
        else:
            st.caption(
                "✅ Yeşil: yüksek güvenli ve veri silmeyen işlemler (önceden seçili) • "
                "⚠️ Sarı: düşük/orta güvenli öneri • "
                "🛑 Kırmızı: veri siler veya üzerine yazar, açık onayınız gerekir."
            )

            def _select_safe(sugs_list=sugs, k_prefix=f"sg_{key}_{ver}_"):
                for s_item in sugs_list:
                    st.session_state[f"{k_prefix}{s_item.id}"] = s_item.auto

            def _clear_sel(sugs_list=sugs, k_prefix=f"sg_{key}_{ver}_"):
                for s_item in sugs_list:
                    st.session_state[f"{k_prefix}{s_item.id}"] = False

            cA, cB, cC = st.columns([1.2, 1.2, 2.6])
            cA.button("Güvenli olanları seç", on_click=_select_safe, width="stretch")
            cB.button("Seçimi temizle", on_click=_clear_sel, width="stretch")
            cC.button(
                "🛡️ Hata Dedektöründe Satır Bazlı İncele",
                on_click=navigate_to("Hata Dedektörü"),
                width="stretch",
            )

            chosen = []
            cats = list(dict.fromkeys(s.category for s in sugs))
            for cat in cats:
                with st.expander(f"{cat} ({sum(1 for s in sugs if s.category == cat)})", expanded=True):
                    for s in [x for x in sugs if x.category == cat]:
                        k = f"sg_{key}_{ver}_{s.id}"
                        tag = (
                            badge("güvenli", "ok")
                            if s.auto
                            else badge("ONAY GEREKİR", "bad")
                            if s.destructive
                            else badge("öneri", "warn")
                        )
                        c1, c2 = st.columns([0.06, 0.94])
                        on = c1.checkbox("seç", value=s.auto, key=k, label_visibility="collapsed")
                        c2.markdown(
                            f"{tag} **{s.title}** — `{s.affected}` öğe • güven %{s.confidence * 100:.0f}",
                            unsafe_allow_html=True,
                        )
                        c2.caption(s.detail)
                        if s.examples:
                            c2.caption("Örnek: " + "  |  ".join(f"`{a}` → `{b}`" for a, b in s.examples[:3]))
                        if on:
                            chosen.append(s)

            st.divider()
            destructive = [s for s in chosen if s.destructive]
            confirm = False
            if destructive:
                st.warning(
                    f"Seçili {len(destructive)} işlem veri silebilir veya değiştirebilir. "
                    "Silinen satır/sütunlar ve eski hücre değerleri **karantinada saklanır**, "
                    "orijinal dosya yedeklidir ve işlem geri alınabilir."
                )
                confirm = st.checkbox("Veri silme/değiştirme işlemlerini onaylıyorum", key=f"confirm_{key}_{ver}")
            st.write(f"**{len(chosen)}** işlem seçili.")

            def _apply_selected(cur_key=key, cur_df=df, cur_chosen=chosen, cur_confirm=confirm):
                res = engine.apply(cur_df, cur_chosen, confirm_destructive=cur_confirm)
                res.df.attrs = {**cur_df.attrs, **res.df.attrs}
                w.update(cur_key, res.df, "Otomatik temizleme")
                w.logs[cur_key].extend(res.log.entries)
                if len(res.removed_rows):
                    w.removed[cur_key] = pd.concat([w.removed[cur_key], res.removed_rows], ignore_index=True, sort=False)
                if len(res.lost_cells):
                    w.lost[cur_key] = pd.concat([w.lost[cur_key], res.lost_cells], ignore_index=True)
                w.cleaned_totals[cur_key] += res.cleaned_total
                history.record(
                    "Otomatik temizleme",
                    w.sources[cur_key].get("file", cur_key),
                    f"{len(res.applied)} işlem uygulandı, {res.rows_removed} satır silindi",
                    res.rows_before,
                    len(res.df),
                )
                st.session_state["last_clean"] = res

            act1, act2 = st.columns([1.8, 1.4])
            act1.button(
                "▶️ Seçili işlemleri uygula",
                type="primary",
                disabled=not chosen,
                on_click=_apply_selected,
                width="stretch",
            )
            act2.button(
                "📑 Temizleme Sonrası Rapor Oluştur",
                on_click=navigate_to("Raporlama", auto_build_report=True),
                width="stretch",
            )

        last = st.session_state.get("last_clean")
        if last is not None and last.log.entries:
            st.success(
                f"Son temizleme: {len(last.applied)} işlem uygulandı • "
                f"{fmt_int(last.cells_changed)} hücre güncellendi • "
                f"{fmt_int(last.rows_removed)} satır karantinaya alındı."
            )
            for s in last.skipped:
                st.warning(s)

        def _do_undo(cur_key=key):
            lbl = w.undo_last(cur_key)
            w.logs[cur_key].add("geri_al", "", f"'{lbl}' işlemi geri alındı", 0, "sistem")
            st.session_state.pop("last_clean", None)

        def _do_reset(cur_key=key):
            w.reset_to_original(cur_key)
            st.session_state.pop("last_clean", None)

        c1, c2 = st.columns(2)
        c1.button("↩️ Son işlemi geri al", disabled=not w.undo.get(key), on_click=_do_undo)
        with c2:
            ok = st.checkbox("Orijinal haline dönmeyi onaylıyorum", key=f"reset_ok_{key}")
            st.button("♻️ Orijinale döndür", disabled=not ok, on_click=_do_reset)

        if len(w.removed[key]):
            with st.expander(f"🗑️ Karantina: silinen satırlar ({len(w.removed[key])})"):
                show_df(w.removed[key], 240)
        if len(w.lost[key]):
            with st.expander(f"📦 Karantina: değiştirilen hücrelerin eski değerleri ({len(w.lost[key])})"):
                show_df(w.lost[key], 240)

    # ---------------------------------------------------------------- hatalı hücreler
    with tabs[1]:
        inv = an.invalid_cells
        if inv.empty:
            st.success("Tür/biçim uyumsuzluğu olan hücre bulunamadı.")
        else:
            st.write(f"**{fmt_int(len(inv))}** hatalı hücre bulundu (ilk 5.000 listelenir). Satır numaraları Excel satırıdır (başlık = 1).")
            st.dataframe(inv.groupby(["Sütun", "Sorun"]).size().reset_index(name="Adet"), width="stretch", hide_index=True)
            show_df(inv, 320)

    # ---------------------------------------------------------------- aykırı değerler
    with tabs[2]:
        method = st.radio("Yöntem", ["IQR (1,5×)", "Modifiye Z-skoru (MAD)", "Isolation Forest (çok değişkenli)"], horizontal=True)
        if method.startswith("Isolation"):
            with st.spinner("Isolation Forest çalışıyor..."):
                m = isolation_forest_outliers(df, st.slider("Beklenen aykırı oranı", 0.001, 0.1, 0.01, 0.001))
            if m is None:
                st.info("Çok değişkenli analiz için en az 2 sayısal sütun ve 50 satır gerekir.")
            else:
                st.write(f"**{int(m.sum())}** satır çok değişkenli aykırı olarak işaretlendi.")
                show_df(df[m], 300)
        else:
            outs = detect_outliers(df, "iqr" if method.startswith("IQR") else "z")
            if not outs:
                st.info("Aykırı değer analizi yapılabilecek sayısal sütun yok.")
            else:
                summ = pd.DataFrame([
                    {"Sütun": c, "Aykırı": o["count"], "Oran %": round(o["pct"], 2), "Alt sınır": o["lower"], "Üst sınır": o["upper"]}
                    for c, o in outs.items()
                ])
                st.dataframe(summ.sort_values("Aykırı", ascending=False), width="stretch", hide_index=True)
                pick = st.selectbox("Satırları göster", [c for c, o in outs.items() if o["count"]] or ["—"])
                if pick in outs:
                    show_df(df[outs[pick]["mask"]], 300)
                    st.caption("Aykırı değerleri sınıra çekmek için 'Temizleme Önerileri' sekmesindeki öneriyi kullanın (onay gerektirir).")

    # ---------------------------------------------------------------- benzer sütunlar
    with tabs[3]:
        if an.bad_names:
            st.markdown("**Bozuk / anlamsız sütun adları**")
            st.dataframe(
                pd.DataFrame([{"Sütun": b["column"], "Sorun": ", ".join(b["problems"]), "Öneri": b["suggestion"]} for b in an.bad_names]),
                width="stretch",
                hide_index=True,
            )
        if an.similar_columns:
            st.markdown("**Aynı anlama gelebilecek sütunlar**")
            st.dataframe(
                pd.DataFrame([{"Sütun A": s["a"], "Sütun B": s["b"], "Benzerlik": s["score"], "Neden": s["reason"]} for s in an.similar_columns]),
                width="stretch",
                hide_index=True,
            )
            st.caption("Birleştirmek için **Veri Analizi → Veri Düzenleme → Sütunlar → Birleştir** aracını kullanın.")
        if not an.bad_names and not an.similar_columns:
            st.success("Sütun adlarında sorun veya benzer sütun bulunamadı.")

    # ---------------------------------------------------------------- bütünlük
    with tabs[4]:
        if an.integrity:
            st.dataframe(
                pd.DataFrame(an.integrity).rename(columns={"severity": "Önem", "issue": "Sorun", "detail": "Detay"}),
                width="stretch",
                hide_index=True,
            )
        else:
            st.success("Veri bütünlüğü sorunu bulunamadı.")
        st.markdown("**Kalite puanı bileşenleri**")
        st.dataframe(
            pd.DataFrame([{"Bileşen": k, "Puan": v["puan"], "Maks": v["maks"], "Başarı %": v["oran"]} for k, v in an.quality["components"].items()]),
            width="stretch",
            hide_index=True,
        )

    # ---------------------------------------------------------------- günlük
    with tabs[5]:
        log_df = w.logs[key].to_dataframe()
        if log_df.empty:
            st.info("Henüz işlem yapılmadı.")
        else:
            st.dataframe(log_df, width="stretch", hide_index=True)
