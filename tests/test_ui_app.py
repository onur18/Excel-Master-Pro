"""Streamlit arayüzü uçtan uca (AppTest) Phase 2 doğrulama testleri."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from streamlit.testing.v1 import AppTest

import config
from ui.reports import build_zip_bytes

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def test_streamlit_all_11_pages_and_phase2_workflows():
    at = AppTest.from_file(APP_PATH, default_timeout=90)
    at.run()
    assert not at.exception, at.exception
    at.run()
    assert not at.exception, at.exception

    assert len(at.sidebar.radio) == 0
    sb_md = "\n".join(m.value for m in at.sidebar.markdown)
    assert sb_md.count("WORKSPACE") == 1
    assert sb_md.count("DATA ENGINE") == 1
    assert sb_md.count("OPERATIONS") == 1
    assert "dropzone-hdr" not in "\n".join(m.value for m in at.markdown)

    # 1. Genel Bakış (Boş durum): örnek satış verisini yükle butonu tabloyu çalışma alanına eklemeli
    load_btns = [b for b in at.button if "Örnek satış verisini yükle" in b.label]
    assert load_btns, "Genel Bakış ekranında örnek veri yükleme butonu bulunamadı"
    load_btns[0].click()
    at.run()
    assert not at.exception, at.exception
    assert len(at.session_state["workspace"].tables) == 1

    # 2. Yeni 11 menü sayfasının tamamını dolaş; hiçbirinde exception veya st.error oluşmamalı
    assert len(config.MENU_ITEMS) == 11
    for menu_name in config.MENU_ITEMS:
        at.button(key=f"nav_btn_{config.MENU_ITEMS.index(menu_name)}").click()
        at.run()
        assert not at.exception, f"{menu_name} sayfasında exception: {at.exception}"
        assert not at.error, f"{menu_name} sayfasında st.error: {[e.value for e in at.error]}"

    # 3. Hata Dedektörü sayfasında güvenli otomatik düzeltmeleri çalıştır
    at.button(key=f"nav_btn_{config.MENU_ITEMS.index('Hata Dedektörü')}").click()
    at.run()
    safe_fix_btns = [b for b in at.button if "Tüm Güvenli Hataları Otomatik Düzelt" in b.label]
    assert safe_fix_btns
    if not safe_fix_btns[0].disabled:
        safe_fix_btns[0].click()
        at.run()
        assert not at.exception and not at.error

    # 4. Otomatik Temizleme sayfasında seçili güvenli işlemleri uygula
    at.button(key=f"nav_btn_{config.MENU_ITEMS.index('Otomatik Temizleme')}").click()
    at.run()
    apply_btns = [b for b in at.button if "Seçili işlemleri uygula" in b.label]
    if apply_btns and not apply_btns[0].disabled:
        apply_btns[0].click()
        at.run()
        assert not at.exception and not at.error

    # 5. Raporlama sayfasında tek tuşla Profesyonel Rapor Oluştur ve ZIP arşivini doğrula
    at.button(key=f"nav_btn_{config.MENU_ITEMS.index('Raporlama')}").click()
    at.run()
    rep_btns = [b for b in at.button if "Profesyonel Rapor Oluştur" in b.label]
    assert rep_btns
    rep_btns[0].click()
    at.run()
    assert not at.exception and not at.error
    assert "reports" in at.session_state
    rep_dict = at.session_state["reports"][2]
    for expected_key in ("pdf", "html", "xlsx", "quality", "ops", "csv"):
        assert expected_key in rep_dict
        assert len(rep_dict[expected_key][0]) > 100
    zip_data = build_zip_bytes(rep_dict)
    with zipfile.ZipFile(io.BytesIO(zip_data), "r") as zf:
        assert len(zf.namelist()) == 6

    # 6. Toplu İşlem sayfasında 3 örnek şube dosyasını hazırla ve MOD 1'i çalıştır
    at.button(key=f"nav_btn_{config.MENU_ITEMS.index('Toplu İşlem')}").click()
    at.run()
    prep_btns = [b for b in at.button if "3 Örnek Şube Dosyasını Hazırla" in b.label]
    assert prep_btns
    prep_btns[0].click()
    at.run()
    assert not at.exception and not at.error

    m1_btns = [b for b in at.button if "Toplu Temizleme ve Raporlamayı Başlat" in b.label]
    assert m1_btns
    m1_btns[0].click()
    at.run()
    assert not at.exception and not at.error
    assert "batch_last_result" in at.session_state
    batch_res = at.session_state["batch_last_result"]
    assert batch_res is not None
    assert batch_res.succeeded_files == 3
    assert batch_res.failed_files == 0
