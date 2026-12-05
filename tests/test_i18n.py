"""Çok dilli arayüz (🇹🇷 Türkçe / 🇬🇧 English) ve bayraklı dil seçici testleri."""
from __future__ import annotations

import io
import openpyxl
from pathlib import Path

from streamlit.testing.v1 import AppTest

import config
from utils import i18n


def test_flag_svg_css_and_translation_safety():
    """Sidebar dil segment CSS'i mevcut olmalı ve kullanıcı veri sütun adları cümle içinde bozulmamalı."""
    assert "JetBrains Mono" in i18n.LANG_CSS
    assert ".st-key-lang_btn_tr" in i18n.LANG_CSS
    assert ".st-key-lang_btn_en" in i18n.LANG_CSS

    # Formül ve dinamik analiz cümlelerinde gerçek sütun adları korunmalı
    fx_help = (
        'Sütunları **[Sütun Adı]** biçiminde yazın. Örnek: `[Adet] * [Birim Fiyat] * 1.2`, '
        '`IF([Toplam] > 1000, "Yüksek", "Normal")`, `ROUND([Toplam] / [Adet], 2)`, `YEAR([Tarih])`. '
        'Desteklenen: `+ - * / ^ %`, karşılaştırma, `AND/OR`, '
        '`IF, ROUND, ABS, SQRT, LOG, EXP, MIN, MAX, SUM, AVERAGE, UPPER, LOWER, LEN, CONCAT, YEAR, MONTH, DAY`.'
    )
    en_fx = i18n.tr_text(fx_help, "en")
    assert "[Adet] * [Birim Fiyat]" in en_fx
    assert "Reference columns" in en_fx

    ins = "'Şehir' kırılımında en yüksek Birim Fiyat katkısı %8,2 pay ile 'ANKARA' grubuna ait,"
    en_ins = i18n.tr_text(ins, "en")
    assert "In the 'Şehir' breakdown" in en_ins
    assert "8.2%" in en_ins


def test_topbar_flag_switcher_and_all_11_pages_in_english():
    """Üst bardaki Türk ve İngiliz bayraklı butonlarla dil geçişi ve 11 sayfanın İngilizce çalışması."""
    app_path = str(Path(__file__).resolve().parent.parent / "app.py")
    at = AppTest.from_file(app_path, default_timeout=90)
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["lang"] == "tr"

    # Üst barda her iki bayraklı dil butonu yer almalı
    tr_top = at.button(key="lang_btn_tr")
    en_top = at.button(key="lang_btn_en")
    assert tr_top.label == "TR"
    assert en_top.label == "EN"

    # İngiliz bayraklı butona tıkla -> tüm arayüz İngilizce olmalı
    en_top.click()
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["lang"] == "en"

    assert len(at.sidebar.radio) == 0
    sb_md_en = "\n".join(m.value for m in at.sidebar.markdown)
    assert sb_md_en.count("WORKSPACE") == 1
    assert sb_md_en.count("DATA ENGINE") == 1
    assert sb_md_en.count("OPERATIONS") == 1
    all_md = "\n".join(m.value for m in at.markdown)
    assert "dropzone-hdr" not in all_md
    assert "Workspace" in all_md
    assert "Overview" in all_md
    assert f"v{config.APP_VERSION}" in all_md
    assert at.button(key="topbar_report_cta").label == "Generate Report"

    # Örnek veriyi İngilizce modda yükle
    load_btns = [b for b in at.button if "Load sample sales data" in b.label]
    assert load_btns
    load_btns[0].click()
    at.run()
    assert not at.exception and not at.error

    # 11 menü sayfasının tamamını İngilizce modda gez
    for menu_name in config.MENU_ITEMS:
        at.button(key=f"nav_btn_{config.MENU_ITEMS.index(menu_name)}").click()
        at.run()
        assert not at.exception, f"{menu_name} EN exception: {at.exception}"
        assert not at.error, f"{menu_name} EN error: {[e.value for e in at.error]}"

    # İngilizce modda Profesyonel Rapor Oluştur -> HTML, PDF ve Excel İngilizce üretilmeli
    at.button(key=f"nav_btn_{config.MENU_ITEMS.index('Raporlama')}").click()
    at.run()
    rep_btns = [b for b in at.button if "Generate Professional Report" in b.label]
    assert rep_btns
    rep_btns[0].click()
    at.run()
    assert not at.exception and not at.error

    rep_dict = at.session_state["reports"][2]
    assert "analysis_report" in rep_dict["pdf"][1]
    assert rep_dict["pdf"][0].startswith(b"%PDF-")

    html_out = rep_dict["html"][0].decode("utf-8")
    assert '<html lang="en">' in html_out
    assert "Interactive BI Dashboard" in html_out
    assert "Smart Analysis Comments" in html_out

    wb = openpyxl.load_workbook(io.BytesIO(rep_dict["xlsx"][0]), read_only=True)
    assert "Quality Report" in wb.sheetnames
    wb.close()

    # Türk bayraklı üst bar butonuna tıkla -> Türkçe'ye geri dönmeli
    at.button(key="lang_btn_tr").click()
    at.run()
    assert not at.exception and not at.error
    assert at.session_state["lang"] == "tr"
    assert at.button(key="topbar_report_cta").label == "Rapor Oluştur"
    i18n.set_runtime_lang("tr")
