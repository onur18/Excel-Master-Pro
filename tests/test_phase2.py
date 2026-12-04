"""Phase 2 kapsamlı modül, doğruluk, hata dedektörü, akıllı sütun algılama, PDF/HTML/ZIP ve toplu işlem testleri."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import openpyxl
import pandas as pd

from core.batch_processor import (
    inspect_batch_files,
    propose_batch_column_mapping,
    run_batch_mode1,
    run_batch_mode2,
)
from core.column_detector import detect_all, infer_column_names
from core.data_analyzer import analyze
from core.error_detector import apply_error_fixes, detect_errors, preview_error_fix
from core.file_reader import read_file
from dashboard.dashboard_builder import build_dashboard
from exporters.excel_exporter import export_excel
from exporters.html_exporter import dashboard_to_html
from exporters.pdf_exporter import export_pdf


# ---------------------------------------------------------------------------
# 1. AKILLI SÜTUN & ÇOK SATIRLI BAŞLIK ALGILAMA TESTLERİ
# ---------------------------------------------------------------------------
def test_multirow_stacked_header_detection(tmp_path: Path):
    """İki satırlı birleştirilmiş grup başlıklarının 'Üst - Alt' biçiminde birleştirildiğini doğrular."""
    p = tmp_path / "cok_satirli_baslik.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Rapor"
    ws.append(["KURUMSAL SATIŞ ÖZET TABLOSU", None, None, None])
    ws.append([None, None, None, None])
    ws.append(["Müşteri Bilgileri", None, "Finansal Metrikler", None])
    ws.merge_cells("A3:B3")
    ws.merge_cells("C3:D3")
    ws.append(["Müşteri Adı", "Şehir", "Adet", "Toplam Tutar"])
    ws.append(["Ayşe Yılmaz", "İstanbul", 4, 4800.0])
    ws.append(["Mehmet Kaya", "Ankara", 2, 2100.0])
    ws.append(["Zeynep Demir", "İzmir", 5, 6250.0])
    ws.append(["Caner Aydın", "Bursa", 1, 950.0])
    wb.save(p)

    res = read_file(p)
    assert res.ok
    df = next(iter(res.sheets.values()))
    cols = list(df.columns)
    assert any("Müşteri Adı" in c for c in cols)
    assert any("Toplam Tutar" in c for c in cols)
    assert len(df) == 4


def test_missing_header_smart_inference_never_invents_fake_names(tmp_path: Path):
    """Başlıksız dosyada içerikten yüksek güvenli adları bulmalı, belirsiz sütuna ASLA uydurma ad üretmemeli."""
    p = tmp_path / "basliksiz_veri.csv"
    lines = [
        "ayse.yilmaz@ornek.com;0532 111 22 33;İstanbul;14.02.2025;X9-AB",
        "mehmet.kaya@firma.com.tr;0533 222 33 44;Ankara;15.02.2025;K2-QQ",
        "zeynep.demir@kurum.org;0542 333 44 55;İzmir;16.02.2025;M7-PL",
        "caner.aydin@test.net;0555 444 55 66;Bursa;17.02.2025;T1-WW",
        "elif.sahin@holding.com;0505 555 66 77;Antalya;18.02.2025;R8-ZZ",
        "burak.celik@sirket.com;0530 666 77 88;Adana;19.02.2025;P4-NN",
    ]
    p.write_text("\n".join(lines), encoding="utf-8")

    res = read_file(p)
    assert res.ok
    df = next(iter(res.sheets.values()))
    # Tüm sütunlar geçici Sutun_X adıyla açılmalı ve ilk veri satırı kaybedilmemeli
    assert len(df) == 6
    assert all(c.startswith("Sutun_") for c in df.columns)

    guesses = infer_column_names(df, detect_all(df))
    by_col = {g.column: g for g in guesses}

    assert by_col["Sutun_1"].suggested_name == "E-posta"
    assert by_col["Sutun_1"].status == "auto_ready"
    assert by_col["Sutun_2"].suggested_name == "Telefon"
    assert by_col["Sutun_3"].suggested_name == "Şehir"
    assert by_col["Sutun_4"].suggested_name == "Tarih"

    # 5. sütun (karmaşık opak kodlar): gerçek anlamı bilinmediği için uydurma isim ÜRETİLMEMELİ
    assert by_col["Sutun_5"].status == "unknown"
    assert by_col["Sutun_5"].suggested_name is None


# ---------------------------------------------------------------------------
# 2. OTOMATİK HATA DEDEKTÖRÜ (13 HATA TÜRÜNÜN TAMAMI + GÜVENLİ DÜZELTME)
# ---------------------------------------------------------------------------
def test_error_detector_all_13_error_types_and_confirmation_gate():
    n = 30
    df = pd.DataFrame({
        "Sipariş No": [f"SP-{1000 + i}" for i in range(n)],
        "Müşteri No": [f"M-{200 + i}" for i in range(n)],
        "Müşteri Adı": [f"Müşteri {i}" for i in range(n)],
        "Başlangıç Tarihi": ["10.03.2025"] * n,
        "Bitiş Tarihi": ["20.03.2025"] * n,
        "E-posta": [f"user{i}@firma.com" for i in range(n)],
        "Telefon": [f"053210010{i:02d}" for i in range(n)],
        "Kategori": ["Elektronik" if i % 2 == 0 else "Mobilya" for i in range(n)],
        "Stok": [50 + i for i in range(n)],
        "Adet": [2 for _ in range(n)],
        "Birim Fiyat": [100.0 for _ in range(n)],
        "Toplam Tutar": [200.0 for _ in range(n)],
        "Puan": [str(10 + (i % 5)) for i in range(n)],       # Sayısal içerikli ama metin saklanan / bozuk hücreli
        "Bütçe Metin": [f"{1000 + i * 10},50 TL" for i in range(n)],  # Veri tipi uyumsuzluğu (metin para birimi)
        "Unnamed: 14": [i for i in range(n)],                # 11. Bozuk sütun ismi
    })

    # 1. Yanlış tarih formatları (geçersiz tarih + karışık biçim)
    df.loc[1, "Başlangıç Tarihi"] = "32.13.2025"
    df.loc[2, "Başlangıç Tarihi"] = "2025/03/12"
    # 2. Hatalı e-posta adresleri
    df.loc[3, "E-posta"] = "gecersiz_eposta@@"
    # 3. Geçersiz telefon numaraları
    df.loc[4, "Telefon"] = "12345"
    # 5. Negatif stok miktarları
    df.loc[5, "Stok"] = -12
    # 6. Beklenmeyen fiyat değerleri
    df.loc[6, "Birim Fiyat"] = -250.0
    # 7. Eksik zorunlu alanlar
    df.loc[7, "Sipariş No"] = None
    # 8. Tutarsız kategoriler
    df.loc[8, "Kategori"] = "elektronik "
    df.loc[9, "Kategori"] = "ELEKTRONİK"
    # 9. Sayısal sütunlarda metin değerleri
    df.loc[10, "Puan"] = "yirmi_bes_hatali"
    # 10. Aykırı değerler (IQR dışı uç değer)
    df.loc[11, "Stok"] = 999_999
    # 13. Mantıksal tutarsızlıklar (Başlangıç > Bitiş + Adet * Birim Fiyat != Toplam Tutar)
    df.loc[12, "Başlangıç Tarihi"] = "28.03.2025"
    df.loc[12, "Bitiş Tarihi"] = "05.03.2025"
    df.loc[13, "Toplam Tutar"] = 9999.0

    # 4. Yinelenen müşteri kayıtları (tam tekrar satır ekle)
    df = pd.concat([df, df.iloc[[0]]], ignore_index=True)

    rep = detect_errors(df)
    found_types = {e.error_type for e in rep.errors}

    expected_13 = {
        "Yanlış tarih formatları",
        "Hatalı e-posta adresleri",
        "Geçersiz telefon numaraları",
        "Yinelenen müşteri kayıtları",
        "Negatif stok miktarları",
        "Beklenmeyen fiyat değerleri",
        "Eksik zorunlu alanlar",
        "Tutarsız kategoriler",
        "Sayısal sütunlarda metin değerleri",
        "Aykırı değerler",
        "Bozuk sütun isimleri",
        "Veri tipi uyumsuzlukları",
        "Mantıksal tutarsızlıklar",
    }
    missing_types = expected_13 - found_types
    assert not missing_types, f"Tespit edilemeyen hata türleri: {missing_types}"

    # Önem dereceleri geçerli kümede olmalı ve sıralı gelmeli
    valid_sevs = {"Kritik", "Yüksek", "Orta", "Düşük"}
    assert {e.severity for e in rep.errors}.issubset(valid_sevs)

    # Düzeltme Öncesi ve Sonrası önizleme çalışmalı
    for err in rep.errors[:6]:
        prev = preview_error_fix(df, err, max_rows=20)
        assert isinstance(prev, pd.DataFrame)
        assert "Düzeltme Öncesi" in prev.columns
        assert "Düzeltme Sonrası" in prev.columns

    # Onaysız çalıştırmada (confirm_destructive=False) hiçbir satır silinmemeli!
    res_safe = apply_error_fixes(df, rep.errors, confirm_destructive=False)
    assert len(res_safe.df) == len(df)
    assert res_safe.rows_removed == 0

    # Açık kullanıcı onayıyla (confirm_destructive=True) yinelenen satır kaldırılıp karantinaya alınmalı
    res_confirmed = apply_error_fixes(df, rep.errors, confirm_destructive=True)
    assert res_confirmed.rows_removed >= 1
    assert len(res_confirmed.removed_rows) >= 1


# ---------------------------------------------------------------------------
# 3. KURUMSAL DASHBOARD, AKILLI YORUMLAR, PDF, HTML VE BÜYÜK VERİ TESTLERİ
# ---------------------------------------------------------------------------
def test_smart_dashboard_insights_pdf_and_html_reports(samples: dict[str, Path]):
    from tests.sample_factory import sales_frame

    orig_df = sales_frame(400, seed=7)
    orig_df.loc[5:20, "Şehir"] = orig_df.loc[5:20, "Şehir"].str.upper()
    orig_df.loc[25:45, "Adet"] = None
    orig_df = pd.concat([orig_df, orig_df.iloc[:12]], ignore_index=True)

    # Ayrıca Türkçe kirli Excel örneğinin de okunup analiz edildiğini doğrula
    tr_res = read_file(samples["turkce"])
    assert tr_res.ok

    orig_an = analyze(orig_df)
    orig_err = detect_errors(orig_df, orig_an.types)

    # Güvenli temizleme sonrası önce/sonra karşılaştırmasını doğrula
    clean_res = apply_error_fixes(orig_df, orig_err.errors, confirm_destructive=True)
    after_df = clean_res.df
    after_an = analyze(after_df)
    after_err = detect_errors(after_df, after_an.types)

    dash = build_dashboard(
        after_df,
        after_an,
        title="Kurumsal Satış Analizi",
        cleaned_total=clean_res.cleaned_total,
        error_report=after_err,
        prev_analysis=orig_an,
        prev_error_count=orig_err.total_affected,
    )
    assert len(dash.kpis) == 6
    kpi_labels = [k["label"] for k in dash.kpis]
    assert kpi_labels == [
        "Toplam Kayıt",
        "Toplam Sütun",
        "Eksik Veri Oranı",
        "Yinelenen Kayıt",
        "Tespit Edilen Hata",
        "Veri Kalite Puanı",
    ]
    assert len(dash.insights) >= 2
    assert len(dash.charts) >= 3
    # Öncelik sırasına göre dizilmiş olmalı
    priorities = [c.priority for c in dash.charts]
    assert priorities == sorted(priorities)

    # Profesyonel PDF raporu (12 bölüm + Türkçe karakter + Önce/Sonra)
    pdf_bytes = export_pdf(
        after_df,
        after_an,
        "kirli_veri.xlsx",
        op_log=clean_res.log.to_dataframe(),
        cleaned_total=clean_res.cleaned_total,
        orig_df=orig_df,
        orig_analysis=orig_an,
        error_report=after_err,
        orig_error_count=orig_err.total_affected,
        uploaded_at="08.11.2026 03:30",
        sheet_name="KirliVeri",
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 15_000

    # İnteraktif SaaS BI HTML çıktısı
    html_str = dashboard_to_html(dash, "kirli_veri.xlsx", error_report=after_err, analysis=after_an)
    assert "<!doctype html>" in html_str.lower()
    assert "Akıllı Analiz Yorumları" in html_str
    assert "plotly" in html_str.lower()


def test_large_excel_120k_rows_phase2_pipeline(samples: dict[str, Path]):
    """120.000 satırlık büyük Excel dosyasında analiz, hata dedektörü ve dashboard bellek dostu çalışmalı."""
    res = read_file(samples["buyuk"])
    assert res.ok
    df = next(iter(res.sheets.values()))
    assert len(df) == 120_000
    an = analyze(df)
    err = detect_errors(df, an.types)
    dash = build_dashboard(df, an, error_report=err)
    assert len(dash.kpis) == 6
    assert len(dash.charts) >= 2


# ---------------------------------------------------------------------------
# 4. ÇOKLU EXCEL TOPLU İŞLEME (MOD 1, MOD 2 EŞLEŞTİRME & HATA İZOLASYONU)
# ---------------------------------------------------------------------------
def test_batch_mode1_mode2_smart_matching_and_fault_isolation(tmp_path: Path):
    f1 = tmp_path / "sube_tr_1.xlsx"
    f2 = tmp_path / "sube_tr_2.xlsx"
    f3 = tmp_path / "branch_en_3.xlsx"
    f_bad = tmp_path / "bozuk_dosya.xlsx"

    df1 = pd.DataFrame({
        "müşteri_adı": ["Ayşe Yılmaz", "Mehmet Kaya"],
        "birim_fiyat": [1200.0, 850.0],
        "adet": [2, 3],
    })
    df2 = pd.DataFrame({
        "müşteri adı": ["Zeynep Demir", "Caner Aydın"],
        "Fiyat": [640.0, 1500.0],
        "Miktar": [5, 1],
    })
    df3 = pd.DataFrame({
        "Customer Name": ["Selin Arslan", "Murat Koç"],
        "Unit Price": [990.0, 2100.0],
        "Quantity": [4, 2],
    })

    f1.write_bytes(export_excel(df1, sheet_name="Satis"))
    f2.write_bytes(export_excel(df2, sheet_name="Satis"))
    f3.write_bytes(export_excel(df3, sheet_name="Sales"))
    f_bad.write_bytes(b"PK\x03\x04bu gercek bir xlsx degil")

    entries = [
        (f1, f1.name),
        (f2, f2.name),
        (f3, f3.name),
        (f_bad, f_bad.name),
    ]

    # --- Sütun Eşleştirme Doğruluğu ---
    proposals = propose_batch_column_mapping({"T1": df1, "T2": df2, "T3": df3})
    prop_df = pd.DataFrame(proposals)
    cust_targets = set(
        prop_df[prop_df["Orijinal Sütun"].isin(["müşteri_adı", "müşteri adı", "Customer Name"])]["Hedef Ortak Sütun"]
    )
    assert cust_targets == {"Müşteri Adı"}, f"Farklı müşteri sütunları aynı hedefte buluşmadı: {cust_targets}"

    # --- MOD 1: Ayrı ayrı temizle & raporla + Hata İzolasyonu ---
    res_m1 = run_batch_mode1(entries, confirm_destructive=False, include_pdf=True)
    assert res_m1.total_files == 4
    assert res_m1.succeeded_files == 3
    assert res_m1.failed_files == 1
    assert res_m1.total_rows == 6
    zip_m1 = res_m1.build_zip()
    with zipfile.ZipFile(io.BytesIO(zip_m1), "r") as zf:
        names = zf.namelist()
        assert any(n.endswith(".pdf") for n in names)
        assert any(n.endswith(".html") for n in names)
        assert any("Toplu_Islem_Ozeti" in n for n in names)

    # --- MOD 2: İncele -> Onayla -> Ortak Tabloda Birleştir + Kaynak_Dosya Koruma ---
    insp = inspect_batch_files(entries)
    assert f_bad.name in insp.file_errors
    assert len(insp.frames) == 3

    res_m2 = run_batch_mode2(insp, approved_mapping=insp.proposals, clean_before_merge=True, include_pdf=True)
    assert res_m2.succeeded_files == 3
    assert res_m2.failed_files == 1
    assert res_m2.merged_df is not None
    assert len(res_m2.merged_df) == 6
    assert "Kaynak_Dosya" in res_m2.merged_df.columns
    assert "Müşteri Adı" in res_m2.merged_df.columns
    assert set(res_m2.merged_df["Kaynak_Dosya"]) == {f1.name, f2.name, f3.name}
    assert res_m2.merged_df["Müşteri Adı"].notna().sum() == 6

    zip_m2 = res_m2.build_zip()
    with zipfile.ZipFile(io.BytesIO(zip_m2), "r") as zf:
        names2 = zf.namelist()
        assert any("Birlestirilmis_Veri" in n for n in names2)
        assert any("Birlestirilmis_Analiz_Raporu" in n for n in names2)
