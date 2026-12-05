"""Tests for Public Python SDK (excel_master), Typer CLI and FastMCP server."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

import excel_master
from excel_master import clean, export_report, inspect, merge
from excel_master.cli import app as cli_app
from excel_master.mcp_server import (
    clean_spreadsheet,
    generate_bi_report,
    inspect_spreadsheet,
    merge_spreadsheets,
)
from exporters.excel_exporter import export_excel


def _dirty_df() -> pd.DataFrame:
    df = pd.DataFrame({
        "Sipariş No": ["SP-101", "SP-102", "SP-103", "SP-101"],
        "Tarih": ["12.03.2025", "14/03/2025", "2025-03-16", "12.03.2025"],
        "E-posta": ["ALICE@firma.com ", "gecersiz@@", "bob@firma.com", "ALICE@firma.com "],
        "Kategori": ["Elektronik", "elektronik ", "Giyim", "Elektronik"],
        "Stok": [12, -5, 20, 12],
        "Adet": [2, 1, 3, 2],
        "Birim Fiyat": [100.0, 250.0, 50.0, 100.0],
        "Toplam Tutar": [200.0, 250.0, 150.0, 200.0],
    })
    return df


def _clean_df() -> pd.DataFrame:
    return pd.DataFrame({
        "Sipariş No": ["SP-101", "SP-102", "SP-103", "SP-104"],
        "Tarih": pd.to_datetime(["2025-03-12", "2025-03-13", "2025-03-14", "2025-03-15"]),
        "Kategori": ["Elektronik", "Giyim", "Gıda", "Mobilya"],
        "Adet": [2, 3, 4, 5],
        "Birim Fiyat": [100.0, 150.0, 200.0, 250.0],
    })


def test_sdk_inspect_clean_merge_and_export(tmp_path: Path):
    dirty_xlsx = tmp_path / "dirty.xlsx"
    dirty_xlsx.write_bytes(export_excel(_dirty_df(), sheet_name="Veri"))

    rep = inspect(dirty_xlsx)
    json.dumps(rep)  # JSON-serializable check
    assert rep["overview"]["rows"] == 4
    assert rep["quality"]["score"] <= 100.0
    assert rep["errors"]["total_groups"] >= 1
    assert rep["errors"]["critical_or_high_count"] >= 1

    cleaned_df, clean_rep = clean(dirty_xlsx, auto_only=False)
    json.dumps(clean_rep)
    assert len(cleaned_df) == 3  # 1 exact duplicate removed
    assert clean_rep["rows_before"] == 4
    assert clean_rep["rows_after"] == 3
    assert clean_rep["quality_after"] >= clean_rep["quality_before"]

    # Rules filter test
    _, only_trim = clean(_dirty_df(), rules=["trim"])
    assert all("boşluk" in op["İşlem"] or op["İşlem"] == "trim" for op in only_trim["operations"])

    # Merge two files with differing column names
    f1 = tmp_path / "branch1.xlsx"
    f2 = tmp_path / "branch2.xlsx"
    merged_out = tmp_path / "merged.xlsx"
    f1.write_bytes(export_excel(pd.DataFrame({"müşteri_adı": ["Ali", "Veli"], "adet": [1, 2]})))
    f2.write_bytes(export_excel(pd.DataFrame({"Customer Name": ["Ayşe", "Fatma"], "Quantity": [3, 4]})))

    merged_df, m_rep = merge([f1, f2], output_path=merged_out)
    json.dumps(m_rep)
    assert merged_out.is_file()
    assert len(merged_df) == 4
    assert "Kaynak_Dosya" in merged_df.columns
    assert "Müşteri Adı" in merged_df.columns

    # Export formats
    html_p = export_report(cleaned_df, tmp_path / "rep.html", format="html", lang="en")
    pdf_p = export_report(cleaned_df, tmp_path / "rep.pdf", format="pdf", lang="en")
    xlsx_p = export_report(cleaned_df, tmp_path / "rep.xlsx", format="xlsx", lang="en")
    csv_p = export_report(cleaned_df, tmp_path / "rep.csv", format="csv", lang="en")
    assert "<html lang=\"en\"" in html_p.read_text(encoding="utf-8").lower()
    assert pdf_p.read_bytes().startswith(b"%PDF-")
    assert xlsx_p.read_bytes().startswith(b"PK")
    assert len(csv_p.read_bytes()) > 10


def test_sdk_works_without_streamlit_installed(monkeypatch, tmp_path: Path):
    """SDK headless modda streamlit yüklü olmadan sorunsuz çalışmalı."""
    monkeypatch.setitem(sys.modules, "streamlit", None)
    rep = excel_master.inspect(_clean_df())
    assert rep["overview"]["rows"] == 4
    cleaned_df, _ = excel_master.clean(_clean_df(), auto_only=True)
    assert len(cleaned_df) == 4
    out_csv = excel_master.export_report(cleaned_df, tmp_path / "headless.csv", format="csv", lang="en")
    assert out_csv.is_file()


def test_cli_check_fix_and_merge(tmp_path: Path):
    runner = CliRunner()
    dirty_xlsx = tmp_path / "cli_dirty.xlsx"
    clean_xlsx = tmp_path / "cli_clean.xlsx"
    fixed_out = tmp_path / "cli_fixed.xlsx"
    dirty_xlsx.write_bytes(export_excel(_dirty_df()))
    clean_xlsx.write_bytes(export_excel(_clean_df()))

    # Critical/High errors -> exit code 1 + valid JSON
    res_dirty = runner.invoke(cli_app, ["check", str(dirty_xlsx), "--json"])
    assert res_dirty.exit_code == 1
    parsed = json.loads(res_dirty.stdout)
    assert parsed["errors"]["critical_or_high_count"] >= 1

    # Clean file -> exit code 0
    res_clean = runner.invoke(cli_app, ["check", str(clean_xlsx)])
    assert res_clean.exit_code == 0

    # fix with HTML report
    res_fix = runner.invoke(
        cli_app,
        ["fix", str(dirty_xlsx), "-o", str(fixed_out), "--report", "html", "--lang", "en"],
    )
    assert res_fix.exit_code == 0, res_fix.stdout
    assert fixed_out.is_file()
    assert (tmp_path / "cli_fixed_report.html").is_file()

    # merge command
    f1 = tmp_path / "m1.xlsx"
    f2 = tmp_path / "m2.xlsx"
    m_out = tmp_path / "m_out.xlsx"
    f1.write_bytes(export_excel(pd.DataFrame({"müşteri_adı": ["Ali"], "fiyat": [10]})))
    f2.write_bytes(export_excel(pd.DataFrame({"Customer Name": ["Veli"], "Price": [20]})))
    res_merge = runner.invoke(cli_app, ["merge", str(f1), str(f2), "-o", str(m_out)])
    assert res_merge.exit_code == 0, res_merge.stdout
    assert m_out.is_file()


def test_mcp_server_tools_return_valid_json(tmp_path: Path):
    dirty_xlsx = tmp_path / "mcp_dirty.xlsx"
    cleaned_xlsx = tmp_path / "mcp_cleaned.xlsx"
    report_html = tmp_path / "mcp_report.html"
    merged_xlsx = tmp_path / "mcp_merged.xlsx"
    dirty_xlsx.write_bytes(export_excel(_dirty_df()))

    j_insp = json.loads(inspect_spreadsheet(str(dirty_xlsx)))
    assert j_insp["overview"]["rows"] == 4
    assert "errors" in j_insp

    j_clean = json.loads(clean_spreadsheet(str(dirty_xlsx), str(cleaned_xlsx)))
    assert cleaned_xlsx.is_file()
    assert j_clean["rows_after"] == 3

    f1 = tmp_path / "s1.xlsx"
    f2 = tmp_path / "s2.xlsx"
    f1.write_bytes(export_excel(pd.DataFrame({"müşteri_adı": ["A"], "adet": [1]})))
    f2.write_bytes(export_excel(pd.DataFrame({"Customer Name": ["B"], "Quantity": [2]})))
    j_merge = json.loads(merge_spreadsheets([str(f1), str(f2)], str(merged_xlsx)))
    assert merged_xlsx.is_file()
    assert j_merge["total_rows"] == 2

    j_rep = json.loads(generate_bi_report(str(cleaned_xlsx), str(report_html), format="html", lang="en"))
    assert report_html.is_file()
    assert j_rep["status"] == "ok"
    assert j_rep["size_bytes"] > 500
