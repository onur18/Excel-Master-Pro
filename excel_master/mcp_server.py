"""Excel Master Pro MCP Server (Claude Desktop / Cursor uyumlu).

Çalıştırma:
    python -m excel_master.mcp_server
veya:
    excel-master-mcp
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:  # pragma: no cover - mcp 1.x fallback
    from mcp.server.fastmcp import FastMCP

try:
    from mcp.types import ToolAnnotations
except ImportError:  # pragma: no cover
    ToolAnnotations = None  # type: ignore[assignment,misc]

from excel_master import api

mcp = FastMCP("Excel Master Pro")


def _tool_kwargs(**hints: bool) -> dict:
    """Build version-safe annotations kwargs for @mcp.tool()."""
    if ToolAnnotations is None:
        return {}
    return {"annotations": ToolAnnotations(**hints)}


@mcp.tool(
    **_tool_kwargs(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def inspect_spreadsheet(file_path: str) -> str:
    """Inspect an Excel, CSV, TSV, JSON, ODS or Parquet spreadsheet without modifying it.

    Detects column schema, calculates the 0-100 data quality score, and scans all
    13 data quality & business-rule checks (invalid dates, emails, phones, negative stock,
    outliers, duplicates, missing mandatory fields, type mismatches, logical contradictions)
    with affected row indices and sample fixes.

    Args:
        file_path: Path to the input spreadsheet (.xlsx, .xls, .csv, .tsv, .json, .ods, or .parquet).

    Returns:
        Compact JSON string containing schema metadata, quality score, and detected issues.
    """
    report = api.inspect(file_path)
    return json.dumps(report, ensure_ascii=False)


@mcp.tool(
    **_tool_kwargs(
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def clean_spreadsheet(
    file_path: str,
    output_path: str,
    rules: list[str] | None = None,
) -> str:
    """Repair data quality errors in a spreadsheet and save the cleaned file to output_path.

    Overwrites any existing file at `output_path`. Optional `rules` can filter specific
    operations or categories (e.g. ["drop_duplicates", "trim"]). When omitted, safe and
    high-confidence repairs are applied automatically.

    Args:
        file_path: Path to the source spreadsheet to clean.
        output_path: Destination path where the cleaned file will be written (overwrites if exists).
        rules: Optional list of specific cleaning rule identifiers to apply; defaults to all safe rules.

    Returns:
        JSON string with before/after quality score delta, row counts, output path, and operation log.
    """
    cleaned_df, summary = api.clean(file_path, rules=rules, auto_only=False)
    saved = api._save_dataframe(cleaned_df, Path(output_path), lang="en")
    summary["output_path"] = str(saved)
    return json.dumps(summary, ensure_ascii=False)


@mcp.tool(
    **_tool_kwargs(
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def merge_spreadsheets(file_paths: list[str], output_path: str) -> str:
    """Merge multiple spreadsheets with differing column names into one unified workbook.

    Uses intelligent semantic column alignment (e.g. customer_name / musteri_adi / Customer Name),
    preserves source file lineage (`Kaynak_Dosya`), cleans values prior to stacking, and saves
    the unified table to `output_path` (overwriting any existing file at that path).

    Args:
        file_paths: List of two or more input spreadsheet paths to align and stack.
        output_path: Destination path for the merged output file (overwrites if exists).

    Returns:
        JSON string summarizing aligned columns, source files, and total merged row count.
    """
    _, summary = api.merge(file_paths, output_path=output_path)
    return json.dumps(summary, ensure_ascii=False)


@mcp.tool(
    **_tool_kwargs(
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def generate_bi_report(
    file_path: str,
    output_path: str,
    format: Literal["html", "pdf", "xlsx", "csv"] = "html",
    lang: Literal["en", "tr"] = "en",
) -> str:
    """Generate an executive BI report (HTML dashboard, PDF analysis report, Excel workbook, or CSV).

    Reads the dataset from `file_path`, computes statistical profiles and KPIs, and writes the
    rendered artifact to `output_path`. Overwrites any existing file at `output_path`.

    Args:
        file_path: Path to the source spreadsheet (.xlsx, .xls, .csv, .tsv, .json, .ods, or .parquet) to analyze.
        output_path: Destination file path where the generated report will be saved (overwrites if exists).
        format: Output report format; must be one of "html", "pdf", "xlsx", or "csv" (defaults to "html").
        lang: Report localization language; "en" for English or "tr" for Turkish (defaults to "en").

    Returns:
        JSON string containing status, resolved `output_path`, `format`, `lang`, and `size_bytes`.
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
