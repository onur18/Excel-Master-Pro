"""Excel Master Pro MCP Server (Claude Desktop / Cursor uyumlu).

Çalıştırma:
    python -m excel_master.mcp_server
veya:
    excel-master-mcp
"""
from __future__ import annotations

import json
from pathlib import Path

try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:  # pragma: no cover - mcp 1.x fallback
    from mcp.server.fastmcp import FastMCP

from excel_master import api

mcp = FastMCP("Excel Master Pro")


@mcp.tool()
def inspect_spreadsheet(file_path: str) -> str:
    """Inspect an Excel, CSV, TSV, JSON, ODS or Parquet spreadsheet.

    Detects column schema, calculates the 0-100 data quality score, and scans all
    13 data quality & business-rule checks (invalid dates, emails, phones, negative stock,
    outliers, duplicates, missing mandatory fields, type mismatches, logical contradictions)
    with affected row indices and sample fixes. Returns a compact JSON string.
    """
    report = api.inspect(file_path)
    return json.dumps(report, ensure_ascii=False)


@mcp.tool()
def clean_spreadsheet(
    file_path: str,
    output_path: str,
    rules: list[str] | None = None,
) -> str:
    """Repair data quality errors in a spreadsheet and save the cleaned file to output_path.

    Optional `rules` can filter specific operations or categories (e.g. ["drop_duplicates", "trim"]).
    When omitted, safe and high-confidence repairs are applied automatically.
    Returns a JSON string with before/after quality score delta, row counts, and operation log.
    """
    cleaned_df, summary = api.clean(file_path, rules=rules, auto_only=False)
    saved = api._save_dataframe(cleaned_df, Path(output_path), lang="en")
    summary["output_path"] = str(saved)
    return json.dumps(summary, ensure_ascii=False)


@mcp.tool()
def merge_spreadsheets(file_paths: list[str], output_path: str) -> str:
    """Merge multiple spreadsheets with differing column names into one unified workbook.

    Uses intelligent semantic column alignment (e.g. customer_name / musteri_adi / Customer Name),
    preserves source file lineage (`Kaynak_Dosya`), cleans values prior to stacking, and saves
    the unified table to output_path. Returns a JSON merge summary.
    """
    _, summary = api.merge(file_paths, output_path=output_path)
    return json.dumps(summary, ensure_ascii=False)


@mcp.tool()
def generate_bi_report(
    file_path: str,
    output_path: str,
    format: str = "html",
    lang: str = "en",
) -> str:
    """Generate an executive BI report (HTML dashboard, PDF analysis report, Excel or CSV).

    `format` accepts "html", "pdf", "xlsx", or "csv". `lang` accepts "en" or "tr".
    Returns a JSON string containing the output file path and byte size.
    """
    fmt = format.strip().lower()
    if fmt not in ("html", "pdf", "xlsx", "csv"):
        raise ValueError(f"Unsupported format '{format}'. Expected one of: html, pdf, xlsx, csv.")
    out_p = api.export_report(file_path, output_path, format=fmt, lang=lang)  # type: ignore[arg-type]
    return json.dumps(
        {
            "status": "ok",
            "output_path": str(out_p),
            "format": fmt,
            "lang": lang,
            "size_bytes": out_p.stat().st_size,
        },
        ensure_ascii=False,
    )


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
