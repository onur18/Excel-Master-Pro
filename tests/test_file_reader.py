"""Dosya okuma motoru testleri — 10 zorunlu senaryo + biçimler + hata yönetimi."""
import time

import pandas as pd
import pytest

from core.file_reader import read_file, detect_header_row, split_tables
from core.file_validator import validate_file


def first(res):
    return next(iter(res.sheets.values()))


def test_empty_excel(samples):
    res = read_file(samples["bos"])
    assert res.sheets == {} and not res.errors          # çökmeden boş olduğunu bildirir
    assert any("boş" in w.lower() for w in res.warnings)


def test_single_column(samples):
    df = first(read_file(samples["tek_sutun"]))
    assert df.shape[1] == 1 and len(df) == 12
    assert df.columns[0] == "İsim"


def test_large_100k_rows(samples):
    t = time.time()
    res = read_file(samples["buyuk"])
    df = first(res)
    assert len(df) == 120_000 and df.shape[1] == 10
    assert pd.api.types.is_datetime64_any_dtype(df["Tarih"])
    assert time.time() - t < 180


def test_large_csv_chunked_or_polars(samples):
    res = read_file(samples["buyuk_csv"])
    df = first(res)
    assert len(df) == 480_000 and not res.errors


def test_broken_header_excel(samples):
    res = read_file(samples["bozuk_baslik"])
    df = first(res)
    # başlık 5. satırda algılanmalı; başlık metinleri temizlenmeli
    assert "Ürün Adı" in df.columns[0].replace("  ", " ") or df.columns[0].startswith("Ürün")
    assert len(df) == 30
    assert any("Başlık satırı" in w for w in res.warnings)
    assert any(t["header_row"] == 5 for t in res.meta["tables"])


def test_missing_cells_excel(samples):
    df = first(read_file(samples["eksik"]))
    assert df["Adet"].isna().sum() == 25


def test_duplicates_excel(samples):
    df = first(read_file(samples["yinelenen"]))
    assert len(df) == 115 and df.duplicated().sum() == 15


def test_mixed_dates_read_as_text(samples):
    df = first(read_file(samples["tarih"]))
    assert len(df) == 8 and "Tarih" in df.columns


def test_multi_sheet_excel(samples):
    res = read_file(samples["cok_sayfa"])
    assert set(res.sheets) == {"Ocak", "Şubat", "Mart"}
    assert any("Boş sayfalar" in w for w in res.warnings)


def test_turkish_characters(samples):
    df = first(read_file(samples["turkce"]))
    assert "ayşe  YILMAZ" in df["ad soyad"].tolist()
    assert "ÇAĞLAR DEMİR" in df["ad soyad"].tolist()


def test_mixed_numeric_text(samples):
    df = first(read_file(samples["karisik"]))
    assert df["Değer"].dtype == object and len(df) == 10


def test_two_tables_same_sheet(samples):
    res = read_file(samples["iki_tablo"])
    assert len(res.sheets) == 2
    a, b = list(res.sheets.values())
    assert list(a.columns) == ["Ürün", "Adet"] and list(b.columns) == ["Bölge", "Ciro", "Hedef"]


def test_cp1254_semicolon_csv(samples):
    res = read_file(samples["cp1254"])
    df = first(res)
    assert df.shape[1] == 10 and "Müşteri" in df.columns
    assert df["Şehir"].isin(["İstanbul", "Çanakkale", "Şanlıurfa", "Eskişehir", "Ankara", "İzmir", "Bursa", "Gaziantep"]).all()


@pytest.mark.parametrize("name", ["tsv", "json", "parquet", "txt", "ods"])
def test_other_formats(samples, name):
    res = read_file(samples[name])
    assert res.ok, res.errors
    assert first(res).shape[1] >= 10


def test_corrupt_file_does_not_crash(samples):
    res = read_file(samples["bozuk"])
    assert res.errors and not res.sheets          # neden kullanıcıya bildirilir


def test_unsupported_extension(tmp_path):
    p = tmp_path / "x.exe"
    p.write_bytes(b"MZ....")
    res = read_file(p)
    assert res.errors and "Desteklenmeyen" in res.errors[0]


def test_fake_extension_detected(tmp_path):
    p = tmp_path / "fake.csv"
    p.write_bytes(b"PK\x03\x04" + b"\x00" * 100)
    v = validate_file(p)
    assert not v.ok


def test_zero_byte_file(tmp_path):
    p = tmp_path / "e.csv"
    p.write_bytes(b"")
    res = read_file(p)
    assert res.errors


def test_text_content_with_xlsx_extension(tmp_path):
    p = tmp_path / "wrong.xlsx"
    p.write_text("a;b\n1;2\n3;4\n", encoding="utf-8")
    res = read_file(p)
    assert res.ok and len(first(res)) == 2


def test_macro_workbook_flagged(tmp_path):
    import zipfile
    from openpyxl import Workbook
    p = tmp_path / "m.xlsx"
    wb = Workbook(); wb.active.append(["a", "b"]); wb.active.append([1, 2]); wb.save(p)
    with zipfile.ZipFile(p, "a") as z:
        z.writestr("xl/vbaProject.bin", b"fake")
    res = read_file(p)
    assert res.meta["macros"] is True and any("makro" in w.lower() for w in res.warnings)


def test_header_detection_helpers():
    raw = pd.DataFrame([["Rapor", None, None], ["Ad", "Yaş", "Şehir"], ["Ali", 3, "X"], ["Veli", 4, "Y"]])
    assert detect_header_row(split_tables(raw)[0]) == 1
