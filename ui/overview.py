"""Genel Bakış sayfası: Kurumsal SaaS İş Zekâsı Komuta Merkezi (KPI, Kalite Göstergesi, Akıllı Yorumlar, Öncelikli Grafikler, Yönetişim Uyarıları)."""
from __future__ import annotations

import html

import streamlit as st

import config
from dashboard.chart_generator import make_quality_gauge
from ui.common import (
    kpi_cards,
    load_sample_dataset,
    navigate_to,
    page_header,
    render_smart_column_panel,
    severity_badge,
)
from ui.dashboard import get_dashboard, render_chart_grid
from ui.state import (
    active_key,
    get_analysis,
    get_error_report,
    get_original_analysis,
    session_dir,
    ws,
)
from ui.upload import ingest_path
from utils import i18n
from utils.helpers import fmt_int
from utils.validators import safe_filename


def _render_onboarding() -> None:
    st.markdown(
        f'<div class="hero">'
        f'<h1>📊 {config.APP_NAME} — Kurumsal Veri Zekâsı Platformu</h1>'
        f'<p>Karmaşık Excel, CSV ve Parquet dosyalarınızı otomatik analiz edin; kaydırılmış/eksik başlıkları ve '
        f'13 farklı iş kuralı hatasını tespit edin, onay kontrollü motorla güvenle temizleyin ve tek tuşla '
        f'müşteriye teslim edilebilir PDF & İnteraktif HTML raporlar üretin.</p>'
        f'</div>',
        unsafe_allow_html=True,
    )

    c_up, c_demo = st.columns([1.45, 1.0])
    with c_up:
        st.markdown(
            '<div class="card"><h4>📤 Veri Dosyanızı Yükleyin</h4>'
            '<p>XLSX, XLS, XLSM, CSV, TSV, ODS, TXT, JSON ve Parquet desteklenir. '
            'Orijinal dosyanız değiştirilmeden yerel kasada yedeklenir; veriler asla dış ağa çıkmaz.</p></div>',
            unsafe_allow_html=True,
        )
        exts = sorted(e.lstrip(".") for e in config.SUPPORTED_EXTENSIONS)
        files = st.file_uploader(
            "Dosyaları buraya sürükleyip bırakın veya seçin",
            type=exts,
            accept_multiple_files=True,
            key="overview_uploader",
        )
        done = st.session_state.setdefault("processed_uploads", set())
        loaded_any = False
        for f in files or []:
            sig = (f.name, f.size, getattr(f, "file_id", ""))
            if sig in done:
                continue
            done.add(sig)
            p = session_dir() / f"{len(done)}_{safe_filename(f.name)}"
            p.write_bytes(f.getbuffer())
            with st.spinner(f"{f.name} analiz ediliyor..."):
                out = ingest_path(p, f.name)
            if out["result"].ok:
                loaded_any = True
            else:
                for err in out["result"].errors:
                    st.error(err)
        if loaded_any:
            st.rerun()

    with c_demo:
        st.markdown(
            '<div class="card"><h4>⚡ Hızlı Başlangıç & Toplu İşlem</h4>'
            '<p>Platformun tüm BI panellerini, Hata Dedektörünü, Akıllı Sütun Algılamayı ve PDF raporlamayı '
            'gerçekçi kurumsal satış verisiyle anında deneyimleyin.</p></div>',
            unsafe_allow_html=True,
        )
        st.button(
            "🚀 Örnek satış verisini yükle",
            type="primary",
            width="stretch",
            on_click=load_sample_dataset,
            key="overview_sample_btn",
        )
        st.write("")
        st.button(
            "📦 Çoklu Excel Toplu İşlem Modülünü Aç",
            width="stretch",
            on_click=navigate_to("Toplu İşlem"),
            key="overview_batch_btn",
        )

    st.write("")
    f1, f2, f3, f4 = st.columns(4)
    features = [
        ("🧠 Akıllı Sütun Algılama", "Kaydırılmış ve çok satırlı başlıkları çözer; isimsiz sütunları içerikten güven puanıyla tahmin eder."),
        ("🛡️ 13 Kural Hata Dedektörü", "Tarih, e-posta, telefon, negatif stok, fiyat, kategori ve mantıksal çelişkileri önem derecesiyle yakalar."),
        ("🧹 Güvenli Otomatik Temizleme", "Orijinal dosyayı korur; silinen satırları ve eski hücre değerlerini karantinada saklar, geri alma sunar."),
        ("📑 Tek Tuş Müşteri Raporu", "12 bölümlü Türkçe PDF analiz raporu, interaktif BI HTML dashboard ve biçimli Excel paketini ZIP olarak üretir."),
    ]
    for col, (title, desc) in zip((f1, f2, f3, f4), features):
        with col:
            st.markdown(f'<div class="card"><h4>{title}</h4><p>{desc}</p></div>', unsafe_allow_html=True)


def render() -> None:
    key = active_key()
    if key is None:
        _render_onboarding()
        return

    w = ws()
    df = w.tables[key]
    src = w.sources.get(key, {})
    ver = w.versions.get(key, 0)

    page_header(
        "Genel Bakış",
        "Kurumsal İş Zekâsı Komuta Merkezi — Veri kalitesi, akıllı analiz yorumları, öncelikli grafikler ve hata yönetişimi.",
    )

    # Okuma uyarıları (birleştirilmiş hücre, kaydırılmış/çoklu başlık vb.)
    warns = src.get("warnings", [])
    if warns:
        with st.expander(f"ℹ️ Dosya Yapısı ve Okuma Notları ({len(warns)} bildirim)", expanded=False):
            for wmsg in warns:
                st.warning(wmsg)

    # AKILLI SÜTUN ALGILAMA (eksik veya Sütun_1 gibi geçici başlık varsa otomatik görünür)
    render_smart_column_panel(key, compact=True)

    with st.spinner("Kurumsal dashboard göstergeleri hesaplanıyor..."):
        an = get_analysis(key)
        err_rep = get_error_report(key)
        d = get_dashboard(key)
        orig_an = get_original_analysis(key) if ver > 0 else None

    # 1. ALTI ANA KPI KARTI (Önce/Sonra Delta Rozetli)
    kpi_cards(d.kpis)

    # 2. ÜÇ SÜTUNLU BENTO YÖNETİCİ PANELİ (Kalite Göstergesi | Akıllı Analiz Yorumları | Kategori & Rapor Özeti)
    b1, b2, b3 = st.columns([1.05, 1.38, 1.02])

    with b1:
        st.markdown(
            '<div class="section-hdr"><h3>🎯 Veri Kalite Puanı</h3><span>0–100 Endeks</span></div>',
            unsafe_allow_html=True,
        )
        prev_sc = orig_an.quality["score"] if orig_an is not None else None
        gauge_fig = make_quality_gauge(an.quality["score"], an.quality["grade"], prev_score=prev_sc)
        st.plotly_chart(gauge_fig, width="stretch", key=f"ov_gauge_{key}_{ver}", config={"displayModeBar": False})

        comps = an.quality.get("components", {})
        comp_bars = []
        for cname, cval in list(comps.items())[:4]:
            pct = float(cval["oran"])
            comp_bars.append(
                f'<div class="cat-item" style="margin-bottom:7px">'
                f'<div class="cat-top"><span>{html.escape(cname)}</span><b>%{pct:.0f}</b></div>'
                f'<div class="cat-track"><div class="cat-fill" style="width:{min(100.0, max(3.0, pct)):.0f}%"></div></div>'
                f'</div>'
            )
        if comp_bars:
            st.markdown("".join(comp_bars), unsafe_allow_html=True)
        st.button(
            "🔎 Veri Kalitesi Detayları",
            key="ov_goto_quality",
            width="stretch",
            on_click=navigate_to("Veri Kalitesi"),
        )

    with b2:
        st.markdown(
            '<div class="section-hdr"><h3>💡 Akıllı Analiz Yorumları</h3><span>Gerçek Veriye Dayalı</span></div>',
            unsafe_allow_html=True,
        )
        ins_html = "".join(
            f'<div class="ins-row"><span class="ins-dot {html.escape(ins["level"])}"></span>'
            f'<div>{html.escape(ins["text"])}</div></div>'
            for ins in d.insights
        )
        st.markdown(ins_html, unsafe_allow_html=True)

        ac1, ac2 = st.columns(2)
        ac1.button(
            f"🛡️ Hataları İncele ({err_rep.total_groups})",
            key="ov_goto_errors",
            width="stretch",
            on_click=navigate_to("Hata Dedektörü"),
        )
        ac2.button(
            "🧹 Otomatik Temizleme",
            key="ov_goto_clean",
            type="primary",
            width="stretch",
            on_click=navigate_to("Otomatik Temizleme"),
        )

    with b3:
        if d.top_categories:
            cat_col = d.top_categories[0]["column"]
            cat_metric = d.top_categories[0]["metric"]
            st.markdown(
                f'<div class="section-hdr"><h3>🏆 Öne Çıkan {html.escape(cat_col)}</h3>'
                f'<span>{html.escape(cat_metric)} Payı</span></div>',
                unsafe_allow_html=True,
            )
            bars_html = "".join(
                f'<div class="cat-item">'
                f'<div class="cat-top"><span>{html.escape(c["name"])}</span>'
                f'<span><b>%{c["pct"]:.1f}</b> <small style="color:#94A3B8">({html.escape(c["value"])})</small></span></div>'
                f'<div class="cat-track"><div class="cat-fill" style="width:{min(100.0, max(4.0, c["pct"])):.0f}%"></div></div>'
                f'</div>'
                for c in d.top_categories
            )
            st.markdown(f'<div class="card" style="padding:15px 17px">{bars_html}</div>', unsafe_allow_html=True)
        else:
            st.markdown(
                '<div class="section-hdr"><h3>📐 Veri Yapısı Özeti</h3><span>Sütun Türleri</span></div>',
                unsafe_allow_html=True,
            )
            tc = an.overview.get("type_counts", {})
            tot_c = max(1, df.shape[1])
            t_bars = "".join(
                f'<div class="cat-item">'
                f'<div class="cat-top"><span>{html.escape(str(tk))}</span><b>{tv} sütun</b></div>'
                f'<div class="cat-track"><div class="cat-fill" style="width:{min(100.0, tv / tot_c * 100):.0f}%"></div></div>'
                f'</div>'
                for tk, tv in list(tc.items())[:5]
            )
            st.markdown(f'<div class="card" style="padding:15px 17px">{t_bars}</div>', unsafe_allow_html=True)

        st.markdown(
            '<div class="card" style="padding:14px 16px;border-color:rgba(34,211,238,.35)">'
            '<h4>📑 Yönetici Rapor Paketi</h4>'
            '<p style="margin-bottom:4px">PDF analiz raporu, interaktif HTML, temiz Excel ve kalite karnesini tek pakette üretin.</p>'
            '</div>',
            unsafe_allow_html=True,
        )
        st.button(
            "🚀 Profesyonel Rapor Oluştur",
            key="ov_build_report",
            type="primary",
            width="stretch",
            on_click=navigate_to("Raporlama", auto_build_report=True),
        )

    # 3. İKİ SÜTUNLU DENGELİ AKILLI GRAFİK ALANI (En Önemli Grafikler Üstte)
    if d.charts:
        st.markdown(
            f'<div class="section-hdr"><h3>📊 Öncelikli Analitik Grafikler</h3>'
            f'<span>Veri türüne göre otomatik seçilen ilk {min(6, len(d.charts))} grafik (toplam {len(d.charts)})</span></div>',
            unsafe_allow_html=True,
        )
        render_chart_grid(d.charts[:6], key_prefix=f"ov_{key}_{ver}", cols_n=2)
        if len(d.charts) > 6:
            st.button(
                f"📈 Tüm Grafikleri ve Özel Grafik Stüdyosunu Aç ({len(d.charts)} Grafik)",
                key="ov_all_charts",
                on_click=navigate_to("Grafikler"),
            )

    # 4. SON TESPİT EDİLEN VERİ KALİTESİ VE YÖNETİŞİM UYARILARI TABLOSU
    st.markdown(
        '<div class="section-hdr"><h3>🛡️ Veri Kalitesi ve Hata Dedektörü Uyarıları</h3>'
        '<span>Önem Derecesine Göre Sıralı</span></div>',
        unsafe_allow_html=True,
    )
    if not err_rep.errors:
        st.success("✅ Veri setinde aktif hata veya iş kuralı ihlali tespit edilmedi.")
    else:
        trs = []
        for e in err_rep.errors[:8]:
            raw_after = i18n.tr_text(str(e.examples[0].get("önerilen", ""))) if (e.examples and e.examples[0].get("önerilen") is not None) else None
            ex_txt = (
                f"{e.examples[0].get('mevcut', '')} → {raw_after}"
                if raw_after is not None
                else (str(e.examples[0].get("mevcut", "")) if e.examples else "—")
            )
            fix_txt = str(i18n.tr_text(e.suggested_fix))
            err_type_txt = str(i18n.tr_text(e.error_type))
            trs.append(
                f"<tr>"
                f"<td>{severity_badge(e.severity)}</td>"
                f"<td><b>{html.escape(err_type_txt)}</b></td>"
                f"<td style='color:#22D3EE;font-weight:600'>{html.escape(e.column)}</td>"
                f"<td>{fmt_int(e.affected_count)}</td>"
                f"<td style='color:#94A3B8'>{html.escape(ex_txt[:58])}</td>"
                f"<td>{html.escape(fix_txt[:82])}</td>"
                f"<td><b>%{e.confidence}</b></td>"
                f"</tr>"
            )
        st.markdown(
            f'<div class="card" style="padding:12px 16px;overflow-x:auto">'
            f'<table class="gov-table">'
            f'<thead><tr><th>Önem</th><th>Hata Türü</th><th>İlgili Sütun</th><th>Etkilenen</th>'
            f'<th>Örnek</th><th>Önerilen Çözüm</th><th>Güven</th></tr></thead>'
            f'<tbody>{"".join(trs)}</tbody></table></div>',
            unsafe_allow_html=True,
        )
        if len(err_rep.errors) > 8:
            st.caption(f"Toplam {len(err_rep.errors)} hata grubundan ilk 8 tanesi gösteriliyor. Tümü ve tek tek düzeltme için **Hata Dedektörü** menüsünü açın.")
