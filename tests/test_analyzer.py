"""Veri analizi, dönüştürme, karşılaştırma, dashboard ve dışa aktarma modülleri testleri."""
from __future__ import annotations

import io

import numpy as np
import pandas as pd
import pytest

from core.anomaly_detector import check_integrity, detect_outliers, find_invalid_cells, isolation_forest_outliers
from core.column_detector import detect_all, find_bad_column_names, find_similar_columns
from core.data_analyzer import analyze
from core.data_profiler import column_report_text
from core import data_transformer as T
from core.file_comparator import compare_dataframes, merge_files, suggest_key, match_columns
from core.file_reader import read_file
from dashboard.dashboard_builder import build_dashboard
from exporters.csv_exporter import to_csv_bytes
from exporters.excel_exporter import diff_report_bytes, export_excel
from exporters.html_exporter import dashboard_to_html
from exporters.pdf_exporter import export_pdf
from tests.sample_factory import sales_frame


def test_full_analysis_and_column_profiles():
    df = sales_frame(300, seed=42)
    df.loc[0:9, "Adet"] = np.nan
    df = pd.concat([df, df.iloc[:5]], ignore_index=True)

    an = analyze(df)
    assert an.overview["rows"] == 305
    assert an.overview["cols"] == 10
    assert an.overview["duplicates"] == 5
    assert an.overview["missing_cells"] == 15
    assert 0 <= an.quality["score"] <= 100
    assert an.quality["grade"] in {"A", "B", "C", "D", "F"}
    assert not an.correlation.empty
    assert any(c["a"] == "Birim Fiyat" or c["b"] == "Toplam" for c in an.top_correlations)

    prof = an.profiles["Toplam"]
    assert "sayısal" in prof
    assert prof["sayısal"]["min"] <= prof["sayısal"]["medyan"] <= prof["sayısal"]["max"]
    rep_txt = column_report_text(prof)
    assert "SÜTUN: Toplam" in rep_txt


def test_similar_and_bad_columns_and_integrity():
    df = pd.DataFrame({
        "ID": [1, 1, 2, 3, 4, 5],
        "Müşteri Adı": ["A", "B", "C", "D", "E", "F"],
        "Customer": ["A", "B", "C", "D", "E", "F"],
        "Unnamed: 3": [None] * 6,
        "Başlangıç Tarihi": ["2024-05-10"] * 6,
        "Bitiş Tarihi": ["2024-05-01"] * 6,
        "Yaş": [25, -3, 150, 30, 40, 22],
    })
    types = detect_all(df)
    bad = find_bad_column_names(df)
    assert any(b["column"] == "Unnamed: 3" for b in bad)

    sim = find_similar_columns(df)
    assert any({s["a"], s["b"]} == {"Müşteri Adı", "Customer"} for s in sim)

    inv = find_invalid_cells(df, types)
    assert len(inv) >= 2  # negatif yaş ve >120 yaş

    integ = check_integrity(df, types)
    issues = {i["issue"] for i in integ}
    assert "Tarih tutarsızlığı" in issues
    assert "Tamamen boş sütun" in issues


def test_outliers_and_isolation_forest():
    rng = np.random.default_rng(0)
    df = pd.DataFrame({
        "X": np.append(rng.normal(100, 5, 98), [500, -200]),
        "Y": np.append(rng.normal(50, 3, 98), [300, -100]),
    })
    outs = detect_outliers(df, method="iqr")
    assert outs["X"]["count"] >= 2
    outs_z = detect_outliers(df, method="z")
    assert outs_z["X"]["count"] >= 2
    iso = isolation_forest_outliers(df, contamination=0.03)
    assert iso is not None and iso.iloc[-2:].all()


def test_data_transformer_operations():
    df = sales_frame(60, seed=8)
    # Yeni formül sütunu
    df2 = T.add_column(df, "KDV_Dahil", formula="ROUND([Toplam] * 1.20, 2)")
    assert np.allclose(df2["KDV_Dahil"], (df["Toplam"] * 1.20).round(2))

    # Güvenlik: zararlı ifadeler reddedilmeli
    with pytest.raises(T.TransformError):
        T.evaluate_formula(df, "__import__('os').system('echo x')")

    # Sütun birleştir ve böl
    df3 = T.merge_columns(df, ["Şehir", "Kategori"], "Şehir_Kat", sep=" - ")
    assert " - " in df3["Şehir_Kat"].iloc[0]
    df4 = T.split_column(df3, "Şehir_Kat", sep=" - ", max_parts=2, new_names=["S1", "K1"])
    assert (df4["S1"] == df["Şehir"]).all()

    # Filtre, sırala, grupla, pivot
    flt = T.filter_dataframe(df, [{"column": "Adet", "op": ">", "value": "10"}])
    assert (flt["Adet"] > 10).all()
    srt = T.sort_dataframe(df, ["Toplam"], ascending=False)
    assert srt["Toplam"].is_monotonic_decreasing
    grp = T.group_dataframe(df, ["Kategori"], {"Toplam": "Toplam", "Adet": "Ortalama"})
    assert len(grp) == df["Kategori"].nunique()
    piv = T.pivot_table(df, index=["Şehir"], columns=["Kategori"], values="Toplam", aggfunc="Toplam")
    assert "Genel Toplam" in piv["Şehir"].values

    # DuckDB SQL ve güvenlik kilidi
    sql_res = T.run_sql(df, "SELECT Kategori, SUM(Toplam) AS Ciro FROM tablo GROUP BY 1 ORDER BY 2 DESC")
    assert len(sql_res) == df["Kategori"].nunique()
    with pytest.raises(T.TransformError):
        T.run_sql(df, "COPY tablo TO 'x.csv'")


def test_file_comparator_and_merge():
    a = sales_frame(40, seed=12)
    b = a.copy()
    b.loc[3, "Adet"] = int(b.loc[3, "Adet"]) + 5       # değişen hücre
    b = b.drop(index=10).reset_index(drop=True)         # B'de eksik kayıt
    extra = a.iloc[[0]].copy()
    extra["Sipariş No"] = 999999
    b = pd.concat([b, extra], ignore_index=True)        # yalnız B'de kayıt
    b["Ek_Sütun"] = "test"

    cmap = match_columns(a, b)
    key = suggest_key(a, b, cmap)
    assert key == ["Sipariş No"]

    res = compare_dataframes(a, b, key=key, name_a="Eski", name_b="Yeni")
    assert len(res.only_in_a) == 1
    assert len(res.only_in_b) == 1
    assert len(res.changed_cells) == 1
    assert res.only_in_b_columns == ["Ek_Sütun"]

    diff_xlsx = diff_report_bytes(res)
    assert len(diff_xlsx) > 1000

    merged = merge_files({"Eski": a, "Yeni": b}, dedupe=True)
    assert len(merged) >= len(a)


def test_dashboard_and_all_exporters(samples):
    df = sales_frame(150, seed=99)
    an = analyze(df)
    dash = build_dashboard(df, an, title="Test Dashboard", cleaned_total=12)
    assert len(dash.kpis) == 6
    assert len(dash.charts) >= 5
    for ch in dash.charts:
        assert ch.title and ch.description and ch.insight

    # HTML çıktısı
    html_str = dashboard_to_html(dash, "satis.xlsx")
    assert "<!DOCTYPE html>" in html_str and "Test Dashboard" in html_str

    # Excel çıktısı (geri okunabilir olmalı)
    xlsx_bytes = export_excel(df, an)
    sheets = pd.read_excel(io.BytesIO(xlsx_bytes), sheet_name=None)
    assert "Veri" in sheets and "Kalite Raporu" in sheets
    assert len(sheets["Veri"]) == 150

    # PDF çıktısı
    pdf_bytes = export_pdf(df, an, "satis.xlsx", cleaned_total=12)
    assert pdf_bytes.startswith(b"%PDF")

    # CSV formül enjeksiyonu güvenliği
    inj_df = next(iter(read_file(samples["injection"]).sheets.values()))
    csv_bytes, changed = to_csv_bytes(inj_df)
    text = csv_bytes.decode("utf-8-sig")
    assert changed == 3
    assert "'=HYPERLINK" in text and "'+SUM" in text and "'@cmd" in text
    assert "\n-5" in text or ";-5" in text  # negatif sayı bozulmamalı
