"""Ana Sayfa."""
from __future__ import annotations

import streamlit as st

import config
from ui.common import kpi_cards, page_header
from ui.state import active_key, ws
from utils import history
from utils.helpers import fmt_int


def _load_sample() -> None:
    from tests.sample_factory import sales_frame
    import io
    from exporters.excel_exporter import export_excel
    from ui.state import session_dir
    from ui.upload import ingest_path
    df = sales_frame(1500, seed=21)
    # gerçekçi kirlilik ekle: boşluk, kategori tutarsızlığı, eksik, yinelenen
    df.loc[5:30, "Şehir"] = df.loc[5:30, "Şehir"].str.upper()
    df.loc[40:60, "Kategori"] = df.loc[40:60, "Kategori"].str.lower() + " "
    df.loc[df.sample(60, random_state=1).index, "Adet"] = None
    df = __import__("pandas").concat([df, df.sample(25, random_state=2)], ignore_index=True)
    p = session_dir() / "ornek_satis.xlsx"
    p.write_bytes(export_excel(df, sheet_name="Satışlar"))
    ingest_path(p, "ornek_satis.xlsx")


def render() -> None:
    st.markdown(f'<div class="hero"><h1>📊 {config.APP_NAME}</h1><p>Excel verilerinizi otomatik analiz edin, güvenle temizleyin, dönüştürün ve '
                'profesyonel raporlara dönüştürün. Tüm işlemler yerel bilgisayarınızda yapılır — verileriniz hiçbir dış servise gönderilmez.</p></div>',
                unsafe_allow_html=True)
    w = ws()
    tot_rows = sum(len(d) for d in w.tables.values())
    kpi_cards([
        {"label": "Yüklü tablo", "value": len(w.tables), "sub": "çalışma alanında", "icon": "🗂️"},
        {"label": "Toplam satır", "value": fmt_int(tot_rows), "sub": "tüm tablolar", "icon": "📄"},
        {"label": "Yapılan işlem", "value": sum(len(l) for l in w.logs.values()), "sub": "işlem günlüğünde", "icon": "🧾"},
        {"label": "Aktif tablo", "value": (active_key() or "—")[:22], "sub": "üzerinde çalışılan", "icon": "🎯"},
    ])
    c1, c2 = st.columns([3, 2])
    with c1:
        st.subheader("Nasıl çalışır?")
        steps = [("1️⃣ Yükle", "Dosyanızı sürükleyip bırakın. Başlık satırı, birden fazla tablo ve kodlama otomatik algılanır."),
                 ("2️⃣ İncele", "Veri önizleme ve otomatik kalite analizi ile sorunları görün."),
                 ("3️⃣ Temizle", "Önerileri seçin; silme gibi geri dönüşsüz işlemler yalnızca onayınızla uygulanır."),
                 ("4️⃣ Analiz et", "Dashboard ve istatistiksel analiz verinizin içeriğine göre otomatik oluşur."),
                 ("5️⃣ Raporla", "Excel, CSV, PDF ve HTML çıktılarını tek tuşla alın.")]
        for t, d in steps:
            st.markdown(f'<div class="card" style="padding:12px 16px;margin-bottom:8px"><b>{t}</b> — <span style="color:#8FA3BF">{d}</span></div>', unsafe_allow_html=True)
    with c2:
        st.subheader("Hızlı başlangıç")
        st.markdown('<div class="card"><h4>🚀 Örnek veriyle dene</h4><p>Türkçe karakterli, eksik ve yinelenen kayıtlar içeren '
                    'örnek bir satış dosyası oluşturup yükler.</p></div>', unsafe_allow_html=True)
        if st.button("Örnek satış verisini yükle", type="primary", width='stretch'):
            with st.spinner("Örnek veri hazırlanıyor..."):
                _load_sample()
            st.success("Örnek veri yüklendi. Soldaki menüden devam edebilirsiniz.")
            st.rerun()
        st.markdown('<div class="card"><h4>🛡️ Güvenlik</h4><p>Orijinal dosyalar yedeklenir • makrolar çalıştırılmaz • '
                    'CSV çıktısı formül enjeksiyonuna karşı korunur • veriler dışarı gönderilmez.</p></div>', unsafe_allow_html=True)
    h = history.list_history(5)
    if len(h):
        st.subheader("Son işlemler")
        st.dataframe(h[["Zaman", "Dosya", "İşlem", "Özet"]], width='stretch', hide_index=True)
