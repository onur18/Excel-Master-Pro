"""Gelişmiş dosya okuma motoru.

* XLSX/XLSM/XLS/ODS/CSV/TSV/TXT/JSON/Parquet
* Birleştirilmiş hücre, boş satır/sütun, kaydırılmış başlık, çok satırlı başlık, çoklu tablo algılama
* Hata durumunda alternatif okuma yöntemleri; asla çökmez (hatalar ReadResult içinde döner)
* Büyük CSV için polars / chunk tabanlı okuma
"""
from __future__ import annotations

import csv
import io
import json
import re
import warnings as _warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

import config
from core.file_validator import validate_file, ValidationResult
from utils.helpers import make_unique, clean_text_value
from utils.logger import get_logger
from utils.validators import EMAIL_RE, normalize_phone_value

log = get_logger("file_reader")
ProgressFn = Callable[[float, str], None]

_DATE_CELL_RE = re.compile(
    r"^\d{1,4}[./\-]\d{1,2}[./\-]\d{1,4}([ T]\d{1,2}:\d{2}(:\d{2})?)?$"
    r"|^\d{1,2}\s+(ocak|şubat|subat|mart|nisan|mayıs|mayis|haziran|temmuz|ağustos|agustos|"
    r"eylül|eylul|ekim|kasım|kasim|aralık|aralik)\s+\d{2,4}$",
    re.IGNORECASE,
)


@dataclass
class ReadResult:
    filename: str
    sheets: dict[str, pd.DataFrame] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)
    validation: ValidationResult | None = None
    method: str = ""
    sampled: bool = False
    total_rows: int | None = None

    @property
    def ok(self) -> bool:
        return bool(self.sheets) and not self.errors

    @property
    def empty(self) -> bool:
        return not self.sheets


# ------------------------------------------------------------------ yapı algılama
def _blank_to_nan(raw: pd.DataFrame) -> pd.DataFrame:
    def conv(v):
        if isinstance(v, str) and clean_text_value(v) == "":
            return np.nan
        return v
    out = raw.map(conv) if hasattr(raw, "map") else raw.applymap(conv)
    return out.astype(object).where(out.notna(), np.nan)


def _runs(mask: np.ndarray, min_gap: int) -> list[tuple[int, int]]:
    """True değerlerin aralıklarını döndürür; min_gap'ten küçük boşluklar birleştirilir. [start, end)"""
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return []
    runs, start, prev = [], int(idx[0]), int(idx[0])
    for i in idx[1:]:
        i = int(i)
        if i - prev - 1 >= min_gap:
            runs.append((start, prev + 1))
            start = i
        prev = i
    runs.append((start, prev + 1))
    return runs


def split_tables(raw: pd.DataFrame) -> list[pd.DataFrame]:
    """Ham ızgarayı birbirinden ≥2 boş satır / ≥2 boş sütun ile ayrılmış tablolara böler."""
    raw = _blank_to_nan(raw)
    notna = raw.notna().to_numpy()
    tables = []
    for r0, r1 in _runs(notna.any(axis=1), min_gap=2):
        block = notna[r0:r1]
        for c0, c1 in _runs(block.any(axis=0), min_gap=2):
            sub = raw.iloc[r0:r1, c0:c1]
            sub_mask = sub.notna().to_numpy()
            # ucundaki tamamen boş sütun/satırları kırp
            rows = np.flatnonzero(sub_mask.any(axis=1))
            cols = np.flatnonzero(sub_mask.any(axis=0))
            if rows.size == 0 or cols.size == 0:
                continue
            sub = sub.iloc[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
            sub.attrs["origin"] = (r0 + int(rows[0]), c0 + int(cols[0]))
            tables.append(sub)
    return tables


def _is_numberlike(v) -> bool:
    if isinstance(v, (int, float, np.number, bool)):
        return True
    if isinstance(v, (pd.Timestamp,)) or hasattr(v, "year"):
        return True
    if not isinstance(v, str):
        return False
    s = v.strip()
    if not s:
        return False
    if bool(re.fullmatch(r"[\s\d.,%₺$€\-+/:()]+", s)) and any(ch.isdigit() for ch in s):
        return True
    if EMAIL_RE.match(s) or _DATE_CELL_RE.match(s) or normalize_phone_value(s) is not None:
        return True
    return False


def detect_header_row(table: pd.DataFrame, max_scan: int = 25) -> int | None:
    """Başlık satırının indeksini (tablo içinde, 0 tabanlı) döndürür; yoksa None."""
    width = table.shape[1]
    n = min(max_scan, len(table))
    best = None
    best_score = -1.0
    for i in range(n):
        row = table.iloc[i].dropna()
        if len(row) == 0:
            continue
        vals = [clean_text_value(str(v)) for v in row]
        if any(EMAIL_RE.match(s) or _DATE_CELL_RE.match(s) or normalize_phone_value(s) is not None for s in vals):
            continue
        if np.mean([len(s) for s in vals]) > 55:
            continue
        fill = len(row) / width
        text_ratio = float(np.mean([not _is_numberlike(v) for v in row]))
        uniq = row.astype(str).str.strip().str.lower().nunique() / len(row)
        fill_ok = True if width == 1 else (fill >= 0.5 and len(row) >= 2)
        if not (fill_ok and text_ratio >= 0.8 and uniq >= 0.6):
            continue
        if i + 1 >= len(table) and width > 1:
            continue
        # Aday başlık satırındaki değerler alt satırlarda veri olarak tekrar ediyorsa aslında veridir
        if i + 2 < len(table):
            below = table.iloc[i + 1:min(len(table), i + 35)]
            rep_hits = 0
            for col_idx in range(width):
                hv = table.iloc[i, col_idx]
                if pd.isna(hv):
                    continue
                hs = clean_text_value(str(hv)).lower()
                col_vals = below.iloc[:, col_idx].dropna().map(lambda x: clean_text_value(str(x)).lower())
                if len(col_vals) >= 2 and (col_vals == hs).any():
                    rep_hits += 1
            if rep_hits >= max(1, int(np.ceil(len(row) * 0.5))):
                continue
        # Alt satırda sayı/tarih/veri geçişi varsa ekstra puan
        next_data_bonus = 0.0
        if i + 1 < len(table):
            nxt = table.iloc[i + 1].dropna()
            if len(nxt):
                next_data_bonus = 0.25 * float(np.mean([_is_numberlike(v) for v in nxt]))
        score = fill * 0.45 + text_ratio * 0.30 + uniq * 0.25 + next_data_bonus - i * 0.015
        if best is None:
            best = i
            best_score = score
            # İlk satır zaten çok güçlü bir başlıksa taramayı erken bitir
            if fill >= 0.75 and uniq >= 0.9 and text_ratio >= 0.95:
                break
        elif score > best_score + 0.12:
            best = i
            best_score = score
    return best


def detect_multirow_header(table: pd.DataFrame, primary_row: int | None) -> list[int]:
    """Çok satırlı (üst grup + alt başlık) başlık yapısını değerlendirir."""
    if primary_row is None or table.shape[1] < 2:
        return [] if primary_row is None else [primary_row]
    width = table.shape[1]
    # Durum 1: primary_row'un hemen üstünde birleştirilmiş grup başlığı satırı (ör. "Müşteri | Müşteri | Satış | Satış")
    if primary_row >= 1:
        prev = table.iloc[primary_row - 1]
        prev_nn = prev.dropna()
        if len(prev_nn) >= 2:
            prev_text = float(np.mean([not _is_numberlike(v) for v in prev_nn]))
            prev_uniq = prev_nn.astype(str).str.strip().str.lower().nunique()
            # Afiş/rapor başlığı değil (en az 2 farklı grup etiketi var) ama alt satır kadar tekil değil
            if prev_text >= 0.85 and 2 <= prev_uniq < width:
                return [primary_row - 1, primary_row]
    # Durum 2: primary_row kısmi grup başlığı ve hemen altındaki satır alt başlık, onun altı ise veri
    if primary_row + 2 < len(table):
        cur_nn = table.iloc[primary_row].dropna()
        sub_nn = table.iloc[primary_row + 1].dropna()
        dat_nn = table.iloc[primary_row + 2].dropna()
        if len(cur_nn) >= 2 and len(sub_nn) >= max(2, int(width * 0.6)) and len(dat_nn) >= 1:
            cur_uniq = cur_nn.astype(str).str.strip().str.lower().nunique()
            sub_text = float(np.mean([not _is_numberlike(v) for v in sub_nn]))
            sub_uniq = sub_nn.astype(str).str.strip().str.lower().nunique() / len(sub_nn)
            dat_num = float(np.mean([_is_numberlike(v) for v in dat_nn]))
            if cur_uniq < len(cur_nn) and sub_text >= 0.9 and sub_uniq >= 0.7 and dat_num >= 0.25:
                return [primary_row, primary_row + 1]
    return [primary_row]


def _combine_header_cells(top_val, bot_val, idx: int) -> tuple[str, bool]:
    """İki başlık satırındaki hücreleri anlamlı tek başlıkta birleştirir. (isim, eksik_mi)"""
    t = "" if pd.isna(top_val) else clean_text_value(str(top_val))
    b = "" if pd.isna(bot_val) else clean_text_value(str(bot_val))
    if re.fullmatch(r"(?i)unnamed[:_ ]*\d*.*", t):
        t = ""
    if re.fullmatch(r"(?i)unnamed[:_ ]*\d*.*", b):
        b = ""
    if t and b:
        if t.lower() == b.lower():
            return b, False
        return f"{t} - {b}", False
    if b:
        return b, False
    if t:
        return t, False
    return f"Sutun_{idx + 1}", True


def table_to_frame(table: pd.DataFrame, header_row: int | None) -> pd.DataFrame:
    missing_headers: list[str] = []
    header_rows = detect_multirow_header(table, header_row)
    if not header_rows:
        df = table.copy()
        cols = [f"Sutun_{i + 1}" for i in range(df.shape[1])]
        df.columns = cols
        missing_headers = list(cols)
        header_mode = "none"
    elif len(header_rows) == 2:
        r_top, r_bot = header_rows
        names = []
        missing_idx = []
        for i in range(table.shape[1]):
            nm, is_miss = _combine_header_cells(table.iloc[r_top, i], table.iloc[r_bot, i], i)
            names.append(nm)
            if is_miss:
                missing_idx.append(i)
        uniq_names = make_unique(names)
        missing_headers = [uniq_names[i] for i in missing_idx]
        df = table.iloc[r_bot + 1:].copy()
        df.columns = uniq_names
        header_mode = "multirow"
    else:
        h = header_rows[0]
        hdr = table.iloc[h]
        names = []
        missing_idx = []
        for i, v in enumerate(hdr):
            txt = "" if pd.isna(v) else clean_text_value(str(v))
            if not txt or re.fullmatch(r"(?i)unnamed[:_ ]*\d*.*", txt):
                names.append(f"Sutun_{i + 1}")
                missing_idx.append(i)
            else:
                names.append(txt)
        uniq_names = make_unique(names)
        missing_headers = [uniq_names[i] for i in missing_idx]
        df = table.iloc[h + 1:].copy()
        df.columns = uniq_names
        header_mode = "single"
    df = df.reset_index(drop=True).infer_objects()
    df.attrs["missing_headers"] = missing_headers
    df.attrs["header_mode"] = header_mode
    df.attrs["header_rows"] = header_rows
    return df


def _is_banner_block(t: pd.DataFrame) -> bool:
    """Rapor başlığı / üst bilgi bloğu mu? (<=3 satır, başlıksız ve her satırda en fazla 1 benzersiz değer)."""
    if len(t) > 3 or detect_header_row(t) is not None:
        return False
    return all(t.iloc[r].nunique(dropna=True) <= 1 for r in range(len(t)))


def raw_to_frames(raw: pd.DataFrame, sheet_name: str) -> tuple[dict[str, pd.DataFrame], list[dict]]:
    frames, infos = {}, []
    tables = split_tables(raw)
    if len(tables) > 1:
        non_banners = [t for t in tables if not _is_banner_block(t)]
        if non_banners:
            tables = non_banners
    for k, t in enumerate(tables, 1):
        h = detect_header_row(t)
        df = table_to_frame(t, h)
        if df.empty and df.shape[1] == 0:
            continue
        name = sheet_name if len(tables) == 1 else f"{sheet_name} #{k}"
        frames[name] = df
        r0, c0 = t.attrs.get("origin", (0, 0))
        h_rows = df.attrs.get("header_rows", [])
        infos.append({
            "table": name,
            "header_row": None if h is None else r0 + h + 1,
            "header_rows": [r0 + r + 1 for r in h_rows],
            "header_mode": df.attrs.get("header_mode", "single"),
            "missing_headers": list(df.attrs.get("missing_headers", [])),
            "first_col": c0 + 1,
            "rows": len(df),
            "cols": df.shape[1],
        })
    return frames, infos


# ------------------------------------------------------------------ Excel okuyucuları
def _grid_from_openpyxl(path: Path, progress: ProgressFn | None) -> dict[str, pd.DataFrame]:
    import openpyxl
    big = path.stat().st_size > config.LARGE_FILE_MB * 1024 * 1024 // 5
    with _warnings.catch_warnings():
        _warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(path, read_only=big, data_only=True, keep_vba=False)
    out = {}
    sheets = wb.worksheets
    for si, ws in enumerate(sheets):
        if progress:
            progress(0.1 + 0.6 * si / max(1, len(sheets)), f"Sayfa okunuyor: {ws.title}")
        if getattr(ws, "sheet_state", "visible") != "visible":
            pass  # gizli sayfalar da okunur
        if big:
            try:
                ws.reset_dimensions()
            except Exception:
                pass
        rows = [list(r) for r in ws.iter_rows(min_row=1, min_col=1, values_only=True)]
        width = max((len(r) for r in rows), default=0)
        if width == 0:
            out[ws.title] = pd.DataFrame()
            continue
        rows = [r + [None] * (width - len(r)) for r in rows]
        grid = pd.DataFrame(rows, dtype=object)
        if not big:
            try:
                for mr in list(ws.merged_cells.ranges):
                    v = ws.cell(mr.min_row, mr.min_col).value
                    if v is None:
                        continue
                    grid.iloc[mr.min_row - 1:mr.max_row, mr.min_col - 1:mr.max_col] = v
            except Exception as e:
                log.warning("Birleştirilmiş hücreler doldurulamadı: %s", type(e).__name__)
        out[ws.title] = grid
    try:
        wb.close()
    except Exception:
        pass
    return out


def _grid_from_pandas(path: Path, engine: str | None) -> dict[str, pd.DataFrame]:
    with _warnings.catch_warnings():
        _warnings.simplefilter("ignore")
        sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=object, engine=engine)
    return {k: v for k, v in sheets.items()}


def _read_excel_like(path: Path, kind_ext: str, progress: ProgressFn | None,
                     res: ReadResult, detected: str) -> dict[str, pd.DataFrame]:
    attempts: list[tuple[str, Callable[[], dict]]] = []
    if detected == "zip" and kind_ext != ".ods":
        attempts.append(("openpyxl", lambda: _grid_from_openpyxl(path, progress)))
        attempts.append(("pandas/openpyxl", lambda: _grid_from_pandas(path, "openpyxl")))
    if detected == "zip" and kind_ext == ".ods":
        attempts.append(("pandas/odf", lambda: _grid_from_pandas(path, "odf")))
    if detected == "ole" or kind_ext == ".xls":
        attempts.append(("xlrd", lambda: _grid_from_pandas(path, "xlrd")))
    if kind_ext == ".ods" and detected != "zip":
        attempts.append(("pandas/odf", lambda: _grid_from_pandas(path, "odf")))
    attempts.append(("pandas/auto", lambda: _grid_from_pandas(path, None)))

    errs = []
    for name, fn in attempts:
        try:
            grids = fn()
            res.method = name
            if errs:
                res.warnings.append(f"Birincil okuyucu başarısız oldu, '{name}' ile okundu.")
            return grids
        except Exception as e:
            errs.append(f"{name}: {type(e).__name__}: {str(e)[:120]}")
    # HTML tablosu (bazı .xls dosyaları aslında HTML'dir)
    try:
        tables = pd.read_html(io.StringIO(path.read_text(encoding="utf-8", errors="ignore")))
        if tables:
            res.method = "html"
            res.warnings.append("Dosya aslında HTML tablosu içeriyor; HTML olarak okundu.")
            return {f"Tablo{i + 1}": t.astype(object) for i, t in enumerate(tables)}
    except Exception:
        pass
    res.errors.append("Excel dosyası okunamadı. Dosya bozuk, şifreli veya desteklenmeyen bir yapıda olabilir. "
                      "Denenen yöntemler: " + " | ".join(errs))
    return {}


# ------------------------------------------------------------------ Metin / CSV
def detect_encoding(sample: bytes) -> str:
    if sample.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if sample.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    try:
        sample.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        import chardet
        guess = chardet.detect(sample)
        enc = (guess.get("encoding") or "").lower()
        if enc and guess.get("confidence", 0) > 0.6:
            if enc in ("iso-8859-1", "windows-1252", "ascii") or "8859-9" in enc or "1254" in enc:
                return "cp1254"  # Türkçe içerikte en olası kodlama
            return enc
    except Exception:
        pass
    return "cp1254"


def detect_delimiter(text_sample: str, ext: str) -> str | None:
    if ext == ".tsv":
        return "\t"
    lines = [l for l in text_sample.splitlines() if l.strip()][:50]
    if not lines:
        return None
    best, best_score = None, 0.0
    for d in [",", ";", "\t", "|"]:
        counts = [len(next(csv.reader([l], delimiter=d))) for l in lines]
        if max(counts) < 2:
            continue
        mode = max(set(counts), key=counts.count)
        consistency = counts.count(mode) / len(counts)
        score = consistency * (1 + min(mode, 20) / 20)
        if consistency >= 0.6 and score > best_score:
            best, best_score = d, score
    return best


def _csv_pandas(path: Path, enc: str, sep: str | None, res: ReadResult,
                progress: ProgressFn | None, large: bool) -> pd.DataFrame:
    kw = dict(sep=sep, encoding=enc, dtype=None, skip_blank_lines=True)
    if sep is None:
        kw.update(sep="\u0001", engine="python")
    if large:
        chunks, rows = [], 0
        for ch in pd.read_csv(path, chunksize=config.CSV_CHUNK_ROWS, low_memory=False, **kw):
            chunks.append(ch)
            rows += len(ch)
            if progress:
                progress(min(0.9, 0.2 + rows / 5_000_000), f"{rows:,} satır okundu...".replace(",", "."))
            if rows >= config.MAX_ROWS_IN_MEMORY:
                res.sampled = True
                res.warnings.append(f"Bellek koruması: yalnızca ilk {rows:,} satır okundu.".replace(",", "."))
                break
        return pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()
    try:
        return pd.read_csv(path, low_memory=False, **kw)
    except pd.errors.ParserError:
        bad: list = []
        df = pd.read_csv(path, engine="python", on_bad_lines=lambda l: bad.append(1) or None, **{**kw, "dtype": None})
        if bad:
            res.warnings.append(f"{len(bad)} bozuk satır (sütun sayısı uyumsuz) atlandı. Orijinal dosya korunuyor.")
        return df


def _read_text_table(path: Path, ext: str, progress: ProgressFn | None, res: ReadResult) -> dict[str, pd.DataFrame]:
    with open(path, "rb") as f:
        sample = f.read(300_000)
    enc = detect_encoding(sample)
    try:
        text = sample.decode(enc, errors="replace")
    except LookupError:
        enc, text = "cp1254", sample.decode("cp1254", errors="replace")
    sep = detect_delimiter(text, ext)
    res.meta.update(encoding=enc, delimiter=repr(sep) if sep else "yok (tek sütun)")
    large = path.stat().st_size > config.LARGE_FILE_MB * 1024 * 1024
    res.method = f"csv/{enc}"

    df = None
    if large and enc in ("utf-8", "utf-8-sig") and sep:
        try:
            import polars as pl
            if progress:
                progress(0.2, "Polars ile hızlı okuma...")
            pdf = pl.read_csv(path, separator=sep, infer_schema_length=50_000, n_rows=config.MAX_ROWS_IN_MEMORY,
                              ignore_errors=False, truncate_ragged_lines=False, encoding="utf8")
            df = pdf.to_pandas()
            res.method = "polars"
            if len(df) >= config.MAX_ROWS_IN_MEMORY:
                res.sampled = True
                res.warnings.append("Bellek koruması: dosyanın yalnızca ilk satırları okundu.")
        except Exception as e:
            res.warnings.append(f"Polars okuması başarısız ({type(e).__name__}); chunk tabanlı okumaya geçildi.")
    errs = []
    if df is None:
        for e_try in dict.fromkeys([enc, "utf-8", "cp1254", "latin-1"]):
            try:
                df = _csv_pandas(path, e_try, sep, res, progress, large)
                if e_try != enc:
                    res.warnings.append(f"Kodlama '{enc}' başarısız oldu, '{e_try}' kullanıldı.")
                    res.meta["encoding"] = e_try
                break
            except Exception as e:
                errs.append(f"{e_try}: {type(e).__name__}")
    if df is None:
        # son çare: satırları tek sütun olarak al
        try:
            lines = path.read_text(encoding=enc, errors="replace").splitlines()
            df = pd.DataFrame({"Satir": [l for l in lines if l.strip()]})
            res.warnings.append("Tablo yapısı çözülemedi; her satır tek sütun olarak okundu. " + "; ".join(errs))
        except Exception as e:
            res.errors.append(f"Metin dosyası okunamadı: {type(e).__name__}")
            return {}
    if df.empty and df.shape[1] == 0:
        return {}
    # Başlık yoksa algıla (ilk satır veri hücresi gibi görünüyorsa veri satırına indir)
    raw_cols = [clean_text_value(str(c)) for c in df.columns]
    non_unnamed = [re.sub(r"\.\d+$", "", c) for c in raw_cols if not re.fullmatch(r"(?i)unnamed[:_ ]*\d*.*", c)]
    if non_unnamed and np.mean([_is_numberlike(c) for c in non_unnamed]) >= 0.5:
        first_vals = [np.nan if re.fullmatch(r"(?i)unnamed[:_ ]*\d*.*", c) else re.sub(r"\.\d+$", "", c) for c in raw_cols]
        top_row = pd.DataFrame([first_vals], columns=[f"Sutun_{i + 1}" for i in range(df.shape[1])])
        body = df.copy()
        body.columns = top_row.columns
        df = pd.concat([top_row, body], ignore_index=True).infer_objects()
        df.attrs["missing_headers"] = list(df.columns)
        df.attrs["header_mode"] = "none"
        res.warnings.append("Dosyada başlık satırı tespit edilemedi; geçici sütun adları (Sutun_1...) atandı.")
    else:
        cleaned_cols = []
        miss_idx = []
        for i, c in enumerate(raw_cols):
            if not c or re.fullmatch(r"(?i)unnamed[:_ ]*\d*.*", c):
                cleaned_cols.append(f"Sutun_{i + 1}")
                miss_idx.append(i)
            else:
                cleaned_cols.append(c)
        uniq = make_unique(cleaned_cols)
        df.columns = uniq
        df.attrs["missing_headers"] = [uniq[i] for i in miss_idx]
        df.attrs["header_mode"] = "single"
    res.total_rows = len(df)
    return {path.stem[:31] or "Veri": df}


# ------------------------------------------------------------------ JSON / Parquet
def _read_json(path: Path, res: ReadResult) -> dict[str, pd.DataFrame]:
    errs = []
    for label, fn in (
        ("pandas.read_json", lambda: pd.read_json(path, encoding="utf-8")),
        ("json_normalize", lambda: _json_normalize(path)),
        ("jsonlines", lambda: pd.read_json(path, lines=True, encoding="utf-8")),
    ):
        try:
            df = fn()
            if isinstance(df, pd.DataFrame) and df.shape[1] > 0:
                res.method = label
                return {path.stem[:31] or "Veri": df.reset_index(drop=True)}
        except Exception as e:
            errs.append(f"{label}: {type(e).__name__}")
    res.errors.append("JSON okunamadı (geçersiz yapı olabilir): " + "; ".join(errs))
    return {}


def _json_normalize(path: Path) -> pd.DataFrame:
    with open(path, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
    if isinstance(data, dict):
        for v in data.values():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return pd.json_normalize(v)
        return pd.json_normalize(data)
    return pd.json_normalize(data)


def _read_parquet(path: Path, res: ReadResult) -> dict[str, pd.DataFrame]:
    try:
        import pyarrow.parquet as pq
        pf = pq.ParquetFile(path)
        total = pf.metadata.num_rows
        res.total_rows = total
        if total > config.MAX_ROWS_IN_MEMORY:
            batches, rows = [], 0
            for b in pf.iter_batches(batch_size=config.CSV_CHUNK_ROWS):
                batches.append(b.to_pandas())
                rows += len(batches[-1])
                if rows >= config.MAX_ROWS_IN_MEMORY:
                    break
            res.sampled = True
            res.warnings.append(f"Bellek koruması: {total:,} satırın ilk {rows:,} satırı okundu.".replace(",", "."))
            df = pd.concat(batches, ignore_index=True)
        else:
            df = pf.read().to_pandas()
        res.method = "pyarrow"
        return {path.stem[:31] or "Veri": df}
    except Exception as e:
        res.errors.append(f"Parquet okunamadı: {type(e).__name__}: {str(e)[:150]}")
        return {}


# ------------------------------------------------------------------ Ana giriş
def read_file(path: str | Path, original_name: str | None = None,
              progress: ProgressFn | None = None) -> ReadResult:
    """Dosyayı güvenle okur. Asla exception fırlatmaz; sorunlar ReadResult içinde bildirilir."""
    path = Path(path)
    res = ReadResult(filename=original_name or path.name)
    try:
        if progress:
            progress(0.02, "Dosya doğrulanıyor...")
        val = validate_file(path, original_name)
        res.validation = val
        res.warnings.extend(val.warnings)
        res.meta.update(size_bytes=val.size_bytes, kind=val.detected_kind, macros=val.has_macros)
        if not val.ok:
            res.errors.extend(val.errors)
            return res
        ext = val.extension
        if progress:
            progress(0.08, "Dosya okunuyor...")

        frames: dict[str, pd.DataFrame] = {}
        if ext in (".xlsx", ".xlsm", ".xls", ".ods"):
            if val.detected_kind == "text":
                frames = _read_text_table(path, ".csv", progress, res)
                if frames:
                    res.warnings.append("Dosya Excel uzantılı ama metin içeriyor; CSV olarak okundu.")
            else:
                grids = _read_excel_like(path, ext, progress, res, val.detected_kind)
                infos, empty_sheets = [], []
                for i, (sname, grid) in enumerate(grids.items()):
                    if progress:
                        progress(0.7 + 0.25 * i / max(1, len(grids)), f"Yapı analiz ediliyor: {sname}")
                    if grid.empty:
                        empty_sheets.append(sname)
                        continue
                    fr, inf = raw_to_frames(grid, str(sname)[:31])
                    if not fr:
                        empty_sheets.append(sname)
                    frames.update(fr)
                    infos.extend(inf)
                res.meta["tables"] = infos
                res.meta["sheet_names"] = list(grids.keys())
                if empty_sheets:
                    res.warnings.append("Boş sayfalar atlandı: " + ", ".join(map(str, empty_sheets)))
                multi = [i for i in infos if "#" in i["table"]]
                if multi:
                    res.warnings.append("Bir sayfada birden fazla tablo algılandı ve ayrı tablolar olarak ayrıldı.")
                shifted = [i for i in infos if i["header_row"] and i["header_row"] > 1]
                if shifted:
                    res.warnings.append("Başlık satırı ilk satırda değil; otomatik algılandı: " +
                                        ", ".join(f"{i['table']} (satır {i['header_row']})" for i in shifted))
                multirow = [i for i in infos if i.get("header_mode") == "multirow"]
                if multirow:
                    res.warnings.append("Çok satırlı (gruplu) başlık algılandı ve birleştirildi: " +
                                        ", ".join(f"{i['table']} (satırlar {i['header_rows']})" for i in multirow))
                miss_tbls = [i for i in infos if i.get("missing_headers")]
                if miss_tbls:
                    res.warnings.append("Bazı sütunlarda gerçek başlık bulunamadı; geçici sütun adları korundu: " +
                                        ", ".join(f"{i['table']} ({len(i['missing_headers'])} sütun)" for i in miss_tbls))
        elif ext in (".csv", ".tsv", ".txt"):
            frames = _read_text_table(path, ext, progress, res)
        elif ext == ".json":
            frames = _read_json(path, res)
        elif ext == ".parquet":
            frames = _read_parquet(path, res)

        frames = {k: v for k, v in frames.items() if v.shape[1] > 0}
        if not frames and not res.errors:
            res.warnings.append("Dosya okundu ancak içinde veri bulunamadı (tamamen boş).")
        res.sheets = frames
        if res.total_rows is None:
            res.total_rows = int(sum(len(f) for f in frames.values()))
        if progress:
            progress(1.0, "Okuma tamamlandı")
    except MemoryError:
        res.errors.append("Bellek yetersiz: dosya çok büyük. Daha küçük parçalara bölmeyi deneyin.")
    except Exception as e:
        log.exception("Beklenmeyen okuma hatası: %s", type(e).__name__)
        res.errors.append(f"Beklenmeyen hata: {type(e).__name__}: {str(e)[:200]}")
    return res
