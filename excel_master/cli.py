"""Excel Master Pro CLI (excel-master)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from excel_master import api

app = typer.Typer(
    name="excel-master",
    no_args_is_help=True,
    add_completion=False,
    help="Excel Master Pro CLI — inspect, clean, merge and export spreadsheets.",
)
console = Console()


@app.command()
def check(
    file: Path = typer.Argument(..., help="Path to Excel, CSV, TSV, JSON or Parquet file."),
    json_out: bool = typer.Option(False, "--json", help="Emit machine-readable JSON only."),
) -> None:
    """Inspect schema, data quality score and 13 business-rule error checks."""
    try:
        rep = api.inspect(file)
    except Exception as exc:
        if json_out:
            typer.echo(json.dumps({"error": str(exc)}, ensure_ascii=False))
        else:
            console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=2)

    if json_out:
        typer.echo(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        ov = rep["overview"]
        q = rep["quality"]
        errs = rep["errors"]
        score_color = "green" if q["score"] >= 80 else "yellow" if q["score"] >= 60 else "red"
        summary_txt = (
            f"[bold]File:[/bold] {rep['source']}   "
            f"[bold]Shape:[/bold] {ov['rows']:,} x {ov['cols']}   "
            f"[bold]Quality:[/bold] [{score_color}]{q['score']:.1f}/100 ({q['grade']})[/{score_color}]   "
            f"[bold]Missing:[/bold] {ov['missing_pct']:.2f}%   "
            f"[bold]Duplicates:[/bold] {ov['duplicates']}   "
            f"[bold]Affected Items:[/bold] {errs['total_affected']}"
        )
        console.print(Panel(summary_txt, title="Excel Master Pro — Inspection", border_style="cyan"))

        if errs["items"]:
            tbl = Table(title="Detected Errors (13-Rule Engine)", show_lines=False)
            tbl.add_column("Severity", style="bold")
            tbl.add_column("Error Type")
            tbl.add_column("Column", style="cyan")
            tbl.add_column("Affected", justify="right")
            tbl.add_column("Conf.", justify="right")
            tbl.add_column("Suggested Fix")
            sev_styles = {
                "Kritik": "[red]Critical[/red]",
                "Yüksek": "[bright_red]High[/bright_red]",
                "Orta": "[yellow]Medium[/yellow]",
                "Düşük": "[dim]Low[/dim]",
            }
            for item in errs["items"]:
                tbl.add_row(
                    sev_styles.get(item["severity"], item["severity"]),
                    item["error_type"],
                    item["column"],
                    str(item["affected_count"]),
                    f"{item['confidence']}%",
                    item["suggested_fix"][:80],
                )
            console.print(tbl)
        else:
            console.print("[green]No data quality issues or business-rule errors detected.[/green]")

    if rep["errors"]["critical_or_high_count"] > 0:
        raise typer.Exit(code=1)
    raise typer.Exit(code=0)


@app.command()
def fix(
    file: Path = typer.Argument(..., help="Input spreadsheet file."),
    output: Path = typer.Option(..., "-o", "--output", help="Output path for the cleaned file."),
    report: Optional[str] = typer.Option(None, "--report", help="Optional report format: html, pdf, xlsx."),
    lang: str = typer.Option("en", "--lang", help="Output language: en or tr."),
) -> None:
    """Automatically clean a spreadsheet, save to --output and optionally export a BI report."""
    try:
        cleaned_df, rep = api.clean(file, auto_only=False)
        saved_path = api._save_dataframe(cleaned_df, output, lang=lang)
        report_path: Path | None = None
        if report:
            fmt = report.strip().lower()
            if fmt not in ("html", "pdf", "xlsx", "csv"):
                console.print(f"[red]Unsupported report format:[/red] {report}")
                raise typer.Exit(code=2)
            report_path = output.with_name(f"{output.stem}_report.{fmt}")
            report_path = api.export_report(cleaned_df, report_path, format=fmt, lang=lang)
    except typer.Exit:
        raise
    except Exception as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=2)

    tbl = Table(title="Cleaning Summary", show_header=True)
    tbl.add_column("Metric", style="bold")
    tbl.add_column("Before", justify="right")
    tbl.add_column("After", justify="right")
    tbl.add_column("Delta", justify="right", style="cyan")
    tbl.add_row("Rows", str(rep["rows_before"]), str(rep["rows_after"]), f"{rep['rows_after'] - rep['rows_before']:+d}")
    tbl.add_row("Quality Score", f"{rep['quality_before']:.1f}", f"{rep['quality_after']:.1f}", f"{rep['quality_delta']:+.1f}")
    tbl.add_row("Detected Errors", str(rep["errors_before"]), str(rep["errors_after"]), f"{rep['errors_after'] - rep['errors_before']:+d}")
    console.print(tbl)
    console.print(f"[green]Saved cleaned file:[/green] {saved_path}")
    if report_path is not None:
        console.print(f"[green]Saved BI report ({report.upper()}):[/green] {report_path}")


@app.command()
def merge(
    files: list[Path] = typer.Argument(..., help="Input spreadsheet files to align and merge."),
    output: Path = typer.Option(..., "-o", "--output", help="Output path for the merged workbook."),
) -> None:
    """Merge multiple spreadsheets via intelligent cross-file column matching."""
    try:
        _, rep = api.merge(files, output_path=output)
    except Exception as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=2)

    tbl = Table(title="Merge Summary")
    tbl.add_column("File")
    tbl.add_column("Status")
    tbl.add_column("Rows", justify="right")
    tbl.add_column("Quality Before", justify="right")
    tbl.add_column("Quality After", justify="right")
    for fs in rep["file_summaries"]:
        tbl.add_row(
            fs["filename"],
            fs["status"],
            str(fs["rows"]),
            f"{fs['quality_before']:.1f}",
            f"{fs['quality_after']:.1f}",
        )
    console.print(tbl)
    console.print(f"[green]Merged {rep['total_rows']:,} rows x {rep['total_cols']} cols ->[/green] {rep['output_path']}")


@app.command()
def ui(
    port: int = typer.Option(8501, "--port", "-p", help="Port for the Streamlit workspace."),
) -> None:
    """Launch the Excel Master Pro Streamlit web workspace."""
    app_file = Path(__file__).resolve().parent.parent / "app.py"
    if not app_file.is_file():
        console.print(f"[red]Streamlit entrypoint not found:[/red] {app_file}")
        raise typer.Exit(code=1)
    subprocess.run(
        [sys.executable, "-m", "streamlit", "run", str(app_file), "--server.port", str(port)],
        check=False,
    )


@app.command()
def mcp() -> None:
    """Start the Model Context Protocol (MCP) server over stdio."""
    from excel_master.mcp_server import main as run_mcp

    run_mcp()


if __name__ == "__main__":
    app()
