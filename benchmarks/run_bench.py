"""Excel Master Pro throughput benchmark (read_file + inspect + clean)."""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd

from core.file_reader import read_file
from excel_master import clean, inspect


def _make_dirty_dataset(n_rows: int = 120_000, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    cities = np.array(["İstanbul", "ISTANBUL ", "Ankara", "ankara", "İzmir", "Bursa"])
    cats = np.array(["Elektronik", "elektronik ", "Giyim", "Gıda", "Mobilya"])
    df = pd.DataFrame({
        "Sipariş No": np.arange(1000, 1000 + n_rows),
        "Tarih": pd.date_range("2023-01-01", periods=n_rows, freq="min").strftime("%d.%m.%Y"),
        "Şehir": cities[rng.integers(0, len(cities), size=n_rows)],
        "Kategori": cats[rng.integers(0, len(cats), size=n_rows)],
        "Adet": rng.integers(1, 25, size=n_rows).astype(float),
        "Birim Fiyat": np.round(rng.uniform(40, 3500, size=n_rows), 2),
        "E-posta": [f"Musteri{i % 5000}@Ornek.com" for i in range(n_rows)],
    })
    df.loc[rng.choice(n_rows, size=max(10, n_rows // 40), replace=False), "Adet"] = np.nan
    df["Toplam"] = df["Adet"] * df["Birim Fiyat"]
    return df


def run_benchmark(sample_path: Path | None = None, rows: int = 120_000) -> list[dict]:
    results: list[dict] = []
    if sample_path and sample_path.is_file():
        t0 = time.perf_counter()
        res = read_file(sample_path, sample_path.name)
        dt = time.perf_counter() - t0
        df = next(iter(res.sheets.values()))
        results.append({"step": f"read_file ({sample_path.name})", "rows": len(df), "sec": dt})
    else:
        df = _make_dirty_dataset(rows)

    n = len(df)
    t1 = time.perf_counter()
    rep = inspect(df)
    dt_insp = time.perf_counter() - t1
    results.append({
        "step": f"excel_master.inspect (score={rep['quality']['score']})",
        "rows": n,
        "sec": dt_insp,
    })

    t2 = time.perf_counter()
    cleaned_df, cl_rep = clean(df, auto_only=False)
    dt_clean = time.perf_counter() - t2
    results.append({
        "step": f"excel_master.clean (applied={len(cl_rep['applied'])})",
        "rows": len(cleaned_df),
        "sec": dt_clean,
    })
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Excel Master Pro SDK throughput.")
    parser.add_argument("--rows", type=int, default=120_000, help="Synthetic row count when 120k sample is absent.")
    args = parser.parse_args()

    default_sample = Path(__file__).resolve().parent.parent / "samples" / "03_buyuk_120k.xlsx"
    rows_out = run_benchmark(default_sample if default_sample.is_file() else None, rows=args.rows)

    print("| Step | Rows | Duration (ms) | Duration (s) | Throughput (rows/s) |")
    print("|---|---:|---:|---:|---:|")
    for r in rows_out:
        sec = max(r["sec"], 1e-6)
        ms = sec * 1000.0
        rps = r["rows"] / sec
        print(f"| {r['step']} | {r['rows']:,} | {ms:,.1f} | {sec:.3f} | {rps:,.0f} |")


if __name__ == "__main__":
    main()
