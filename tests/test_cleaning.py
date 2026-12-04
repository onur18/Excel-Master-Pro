"""Yapay zekâ / kural tabanlı veri temizleme motoru testleri."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from core.cleaning_engine import (
    CleaningEngine,
    apply_operation,
    backup_original,
    build_exact_mapping,
    build_fuzzy_mapping,
)
from core.column_detector import detect_all
from core.file_reader import read_file


def _first(res):
    return next(iter(res.sheets.values()))


def test_backup_original_preserves_file(samples):
    src = samples["turkce"]
    orig_bytes = src.read_bytes()
    bak = backup_original(src, "09_turkce_kirli.xlsx")
    assert bak.exists()
    assert bak.read_bytes() == orig_bytes


def test_destructive_operations_require_confirmation(samples):
    df = _first(read_file(samples["yinelenen"]))
    engine = CleaningEngine()
    sugs = engine.suggest(df)
    dup_sugs = [s for s in sugs if s.op == "drop_duplicates"]
    assert len(dup_sugs) == 1
    assert dup_sugs[0].destructive is True

    # Onay verilmeden çalıştırıldığında hiçbir satır silinmemeli
    res_no = engine.apply(df, dup_sugs, confirm_destructive=False)
    assert len(res_no.df) == len(df)
    assert res_no.skipped
    assert res_no.rows_removed == 0

    # Onay verildiğinde yinelenen satırlar silinir ve karantinada saklanır
    res_yes = engine.apply(df, dup_sugs, confirm_destructive=True)
    assert len(res_yes.df) == 100
    assert res_yes.rows_removed == 15
    assert len(res_yes.removed_rows) == 15
    assert len(res_yes.log) >= 1


def test_turkish_characters_and_dirty_data_cleaning(samples):
    df = _first(read_file(samples["turkce"]))
    engine = CleaningEngine()
    sugs = engine.suggest(df)

    # Güvenli (destructive=False) tüm önerileri uygula
    safe_sugs = [s for s in sugs if not s.destructive]
    res = engine.apply(df, safe_sugs, confirm_destructive=False)
    cleaned = res.df

    # Türkçe karakterler korunmalı ve Baş Harfler Büyütülmeli
    names = cleaned["ad soyad"].tolist()
    assert "Ayşe Yılmaz" in names
    assert "Fatma Çelik" in names
    assert "Ömer Şahin" in names
    assert "Çağlar Demir" in names

    # Tutarsız şehir kategorileri birleşmeli (istanbul / İstanbul / ISTANBUL -> tek standart)
    cities = set(cleaned["Şehir"].dropna().tolist())
    assert sum(1 for c in cities if c.lower().replace("i̇", "i") in ("istanbul", "ıstanbul")) == 1

    # Telefonlar standart biçime çevrilmeli, geçersiz "123" silinmeden korunmalı
    phones = cleaned["Telefon"].tolist()
    assert "+90 532 111 22 33" in phones
    assert "+90 533 222 33 44" in phones
    assert "123" in phones

    # E-postalar küçük harfe çevrilmeli
    emails = cleaned["E-Posta"].tolist()
    assert "ayse@ornek.com" in emails
    assert "fatma@ornek.com" in emails

    # Maaş (₺12.500,50 ve #N/A) sayısal türe çevrilmeli
    assert pd.api.types.is_numeric_dtype(cleaned["Maaş"])
    assert np.isclose(cleaned["Maaş"].iloc[0], 12500.50)
    assert pd.isna(cleaned["Maaş"].iloc[5])

    # Oran (%12, %15,5) sayısal orana çevrilmeli
    assert pd.api.types.is_numeric_dtype(cleaned["Oran"])
    assert np.isclose(cleaned["Oran"].iloc[0], 0.12)
    assert np.isclose(cleaned["Oran"].iloc[1], 0.155)


def test_mixed_date_standardization(samples):
    df = _first(read_file(samples["tarih"]))
    engine = CleaningEngine()
    sugs = engine.suggest(df)
    date_sugs = [s for s in sugs if s.op == "convert_date"]
    assert date_sugs
    res = engine.apply(df, date_sugs, confirm_destructive=True)
    dts = res.df["Tarih"]
    assert pd.api.types.is_datetime64_any_dtype(dts)
    assert dts.notna().sum() == 7
    assert dts.iloc[0] == pd.Timestamp("2024-02-01")
    assert dts.iloc[3] == pd.Timestamp("2024-04-04")


def test_empty_rows_and_columns_removal():
    df = pd.DataFrame({
        "A": [1, np.nan, 3, ""],
        "Bos_Sutun": [np.nan, None, "", "   "],
        "B": ["x", np.nan, "z", ""],
    })
    df1, out1 = apply_operation(df, "remove_empty_rows")
    assert len(df1) == 2 and out1.affected == 2
    assert len(out1.removed_rows) == 2

    df2, out2 = apply_operation(df1, "remove_empty_columns")
    assert "Bos_Sutun" not in df2.columns and out2.affected == 1


def test_missing_imputation_methods():
    df = pd.DataFrame({
        "Sayi": [10.0, 20.0, np.nan, 30.0, 1000.0],
        "Kat": ["Elma", "Elma", None, "Armut", "Elma"],
    })
    df_med, _ = apply_operation(df, "fill_missing", "Sayi", method="median")
    assert df_med["Sayi"].isna().sum() == 0
    assert df_med["Sayi"].iloc[2] == 25.0

    df_mean, _ = apply_operation(df, "fill_missing", "Sayi", method="mean")
    assert np.isclose(df_mean["Sayi"].iloc[2], 265.0)

    df_mode, _ = apply_operation(df, "fill_missing", "Kat", method="mode")
    assert df_mode["Kat"].iloc[2] == "Elma"


def test_fix_column_names_and_outliers():
    df = pd.DataFrame({
        "  Bozuk\nAd!! ": [10, 11, 12, 10, 11, 12, 9, 10, 500],
        "Unnamed: 1": [1, 2, 3, 4, 5, 6, 7, 8, 9],
    })
    df2, out = apply_operation(df, "fix_column_names")
    assert df2.columns[0] == "Bozuk Ad"
    assert df2.columns[1] == "Sutun_2"
    assert out.affected == 2

    df3, out_clip = apply_operation(df2, "clip_outliers", "Bozuk Ad")
    assert out_clip.affected == 1
    assert df3["Bozuk Ad"].max() < 500
    assert len(out_clip.lost_cells) == 1


def test_fuzzy_and_exact_category_mappings():
    s = pd.Series(["Elektronik", "elektronik", "ELEKTRONİK", "Elektronk", "Elektronik", "Elektronik", "Giyim", "Giyim", "Giyim", "Giyim"])
    exact = build_exact_mapping(s)
    assert exact["elektronik"] == "Elektronik"
    fz = build_fuzzy_mapping(s)
    assert fz.get("Elektronk") == "Elektronik"


def test_mixed_numeric_text_column_suggestion_requires_confirmation(samples):
    df = _first(read_file(samples["karisik"]))
    types = detect_all(df)
    assert types["Değer"].kind == "mixed"
    sugs = CleaningEngine().suggest(df, types)
    conv = [s for s in sugs if s.column == "Değer" and s.op == "convert_numeric"]
    assert conv and conv[0].destructive is True
    res = CleaningEngine().apply(df, conv, confirm_destructive=True)
    assert pd.api.types.is_numeric_dtype(res.df["Değer"])
    assert len(res.lost_cells) == 2   # "üç" ve "yedi" karantinada
