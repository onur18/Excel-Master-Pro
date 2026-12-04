"""Otomatik veri temizleme motoru.

Tasarım ilkeleri
* Hiçbir silme işlemi onaysız uygulanmaz (``destructive=True`` öneriler açık onay ister).
* Silinen satır/sütunlar ve değere çevrilemeyen hücreler karantinada (geri alınabilir) tutulur.
* Her işlem ``OperationLog`` içine yazılır.
* Emin olunmayan düzeltmeler (düşük güven) önerilir, otomatik seçilmez.
"""
from __future__ import annotations

import re
import shutil
import uuid
from dataclasses import dataclass, field, asdict
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

import config
from core.anomaly_detector import iqr_bounds, iqr_outlier_mask
from core.column_detector import (ColumnType, detect_all, find_bad_column_names, find_similar_columns)
from utils.helpers import (ascii_fold, clean_text_value, detect_currency, duplicated_mask,
                           excel_serial_to_datetime, is_percent_series, is_text_dtype, make_unique,
                           normalize_column_name, parse_dates, parse_numbers, tr_lower, tr_title,
                           tr_upper)
from utils.logger import OperationLog, get_logger
from utils.validators import email_mask, normalize_phone_value, phone_mask

log = get_logger("cleaning")

MISSING_TOKENS = {"#n/a", "#n/a!", "#div/0!", "#ref!", "#value!", "#name?", "#null!", "#num!",
                  "n/a", "na", "nan", "null", "none", "#yok", "-", "--", "---", "nil", "belirtilmemiş",
                  "belirtilmemis", "bilinmiyor"}
ERROR_TOKENS = {t for t in MISSING_TOKENS if t.startswith("#")}


# ------------------------------------------------------------------ veri yapıları
@dataclass
class OpOutcome:
    affected: int = 0
    detail: str = ""
    removed_rows: pd.DataFrame | None = None
    removed_cols: pd.DataFrame | None = None
    lost_cells: pd.DataFrame | None = None
    skipped: bool = False


@dataclass
class Suggestion:
    id: str
    op: str
    title: str
    detail: str
    column: str | None
    confidence: float
    destructive: bool
    affected: int
    params: dict = field(default_factory=dict)
    category: str = "Biçim"
    examples: list[tuple[str, str]] = field(default_factory=list)

    @property
    def auto(self) -> bool:
        return self.confidence >= 0.9 and not self.destructive


@dataclass
class CleaningResult:
    df: pd.DataFrame
    log: OperationLog
    removed_rows: pd.DataFrame = field(default_factory=pd.DataFrame)
    removed_cols: dict[str, pd.Series] = field(default_factory=dict)
    lost_cells: pd.DataFrame = field(default_factory=pd.DataFrame)
    applied: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    rows_before: int = 0
    cols_before: int = 0
    cells_changed: int = 0

    @property
    def rows_removed(self) -> int:
        return self.rows_before - len(self.df)

    @property
    def cleaned_total(self) -> int:
        return self.cells_changed + self.rows_removed + max(0, self.cols_before - self.df.shape[1])


# ------------------------------------------------------------------ yardımcılar
def backup_original(src: str | Path, name: str) -> Path:
    """Yüklenen dosyanın değiştirilmeyen kopyasını saklar."""
    dst = config.ORIGINALS_DIR / f"{pd.Timestamp.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}_{Path(name).name}"
    shutil.copy2(src, dst)
    try:
        dst.chmod(0o444)
    except Exception:
        pass
    return dst


def _str_op(s: pd.Series, f: Callable[[pd.Series], pd.Series]) -> pd.Series:
    """Yalnızca str hücrelere fonksiyon uygular (karışık tipli sütunlarda güvenli)."""
    if pd.api.types.is_string_dtype(s) and s.dtype != object:
        return f(s)
    mask = s.map(lambda v: isinstance(v, str))
    out = s.astype(object).copy()
    if mask.any():
        out[mask] = f(s[mask].astype(str)).astype(object)
    return out


def _clean_series(s: pd.Series) -> pd.Series:
    return _str_op(s, lambda x: x.str.replace("\u00a0", " ", regex=False)
                   .str.replace("\u200b", "", regex=False)
                   .str.replace(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", regex=True)
                   .str.replace(r"\s+", " ", regex=True).str.strip())


def _changed_mask(before: pd.Series, after: pd.Series) -> pd.Series:
    b = before.astype(object).where(before.notna(), None)
    a = after.astype(object).where(after.notna(), None)
    return ~((b == a) | (before.isna() & after.isna()))


def _keep_attrs(src: pd.DataFrame, dst: pd.DataFrame) -> pd.DataFrame:
    dst.attrs = dict(src.attrs)
    return dst


def _set_format(df: pd.DataFrame, col: str, **kw) -> None:
    fm = dict(df.attrs.get("formats", {}))
    fm[str(col)] = {**fm.get(str(col), {}), **kw}
    df.attrs["formats"] = fm


def infer_dayfirst(s: pd.Series) -> tuple[bool, bool]:
    """(dayfirst, ambiguous) — gg/aa mı aa/gg mı? Belirsizse Türkiye varsayılanı."""
    t = s.dropna().astype(str).str.extract(r"^\s*(\d{1,2})[./\-](\d{1,2})[./\-]\d{2,4}")
    t = t.dropna().astype(int)
    if t.empty:
        return config.DAYFIRST, False
    first_gt = (t[0] > 12).any()
    second_gt = (t[1] > 12).any()
    if first_gt and not second_gt:
        return True, False
    if second_gt and not first_gt:
        return False, False
    if first_gt and second_gt:
        return config.DAYFIRST, True      # karışık: hücre bazlı çözülür
    return config.DAYFIRST, True


# ------------------------------------------------------------------ işlemler
def op_normalize_missing(df, column=None, **_):
    cols = [column] if column else [c for c in df.columns if is_text_dtype(df[c])]
    total = 0
    df = df.copy()
    for c in cols:
        s = df[c]
        key = _str_op(s, lambda x: x.str.strip().str.lower()).astype(object)
        mask = key.map(lambda v: isinstance(v, str) and v in MISSING_TOKENS)
        n = int(mask.sum())
        if n:
            df[c] = s.astype(object).where(~mask, np.nan)
            total += n
    return df, OpOutcome(total, f"{total} hücredeki hata/boşluk belirteci (#N/A, #DIV/0!, null, - ...) boş hücreye çevrildi")


def op_trim_whitespace(df, column, **_):
    df = df.copy()
    before = df[column]
    after = _clean_series(before)
    n = int(_changed_mask(before, after).sum())
    df[column] = after
    return df, OpOutcome(n, f"'{column}': {n} hücredeki fazladan boşluk temizlendi")


def op_unify_categories(df, column, mapping=None, **_):
    """Aynı anlama gelen farklı yazımları (büyük/küçük harf, Türkçe karakter, yazım hatası) birleştirir."""
    df = df.copy()
    s = _clean_series(df[column])
    if mapping is None:
        mapping = build_exact_mapping(s)
    mp = {k: v for k, v in mapping.items() if k != v}
    new = s.astype(object).map(lambda v: mp.get(v, v) if isinstance(v, str) else v)
    n = int(_changed_mask(df[column], new).sum())
    df[column] = new
    return df, OpOutcome(n, f"'{column}': {len(mp)} farklı yazım standart biçime birleştirildi ({n} hücre)")


def op_fix_case(df, column, mode="title", **_):
    df = df.copy()
    before = df[column]
    fn = {"title": tr_title, "upper": tr_upper, "lower": tr_lower}[mode]
    after = _str_op(_clean_series(before), lambda x: x.map(fn))
    n = int(_changed_mask(before, after).sum())
    df[column] = after
    return df, OpOutcome(n, f"'{column}': {n} hücre {mode} biçimine çevrildi (Türkçe karakterler korundu)")


def op_convert_numeric(df, column, **_):
    df = df.copy()
    s = df[column]
    st_low = s.astype(str).str.strip().str.lower()
    is_miss_tok = s.notna() & st_low.isin(MISSING_TOKENS)
    s_clean = s.where(~is_miss_tok, np.nan)
    num, _r = parse_numbers(s_clean)
    nonempty = s_clean.notna() & (s_clean.astype(str).str.strip() != "")
    failed = nonempty & num.isna()
    pct, cur = is_percent_series(s), detect_currency(s)
    if pct:
        has_pct = s.astype(str).str.contains("%", na=False)
        num = num.where(~(has_pct | (num.abs() > 1)), num / 100)
        _set_format(df, column, percent=True)
    if cur:
        _set_format(df, column, currency=cur)
    if num.notna().any() and bool((num.dropna() == num.dropna().round()).all()) and not num.isna().any() and not pct:
        num = num.astype("int64")
    lost = None
    if failed.any():
        lost = pd.DataFrame({"Satır": np.flatnonzero(failed.to_numpy()) + 2, "Sütun": str(column),
                             "Eski değer": s[failed].astype(str).to_numpy(), "Neden": "Sayıya çevrilemedi"})
    df[column] = num
    n = int(nonempty.sum())
    d = f"'{column}': {n} hücre sayısal türe çevrildi"
    if cur:
        d += f" (para birimi: {cur})"
    if pct:
        d += " (yüzde → oran)"
    if lost is not None:
        d += f"; {len(lost)} hücre çevrilemedi, boş bırakıldı (karantinada saklandı)"
    return df, OpOutcome(n, d, lost_cells=lost)


def op_convert_date(df, column, dayfirst=None, excel_serial=False, **_):
    df = df.copy()
    s = df[column]
    if excel_serial and pd.api.types.is_numeric_dtype(s):
        d = excel_serial_to_datetime(s)
        nonempty = s.notna()
    else:
        if dayfirst is None:
            dayfirst, _a = infer_dayfirst(s)
        st_low = s.astype(str).str.strip().str.lower()
        s_clean = s.where(~(s.notna() & st_low.isin(MISSING_TOKENS)), np.nan)
        d, _r = parse_dates(s_clean, dayfirst=dayfirst)
        nonempty = s_clean.notna() & (s_clean.astype(str).str.strip() != "")
    failed = nonempty & d.isna()
    lost = None
    if failed.any():
        lost = pd.DataFrame({"Satır": np.flatnonzero(failed.to_numpy()) + 2, "Sütun": str(column),
                             "Eski değer": s[failed].astype(str).to_numpy(), "Neden": "Tarihe çevrilemedi"})
    df[column] = d
    _set_format(df, column, date=True)
    n = int(nonempty.sum())
    det = f"'{column}': {n} hücre tek tarih biçimine (GG.AA.YYYY) standartlaştırıldı"
    if lost is not None:
        det += f"; {len(lost)} hücre çevrilemedi, boş bırakıldı (karantinada saklandı)"
    return df, OpOutcome(n, det, lost_cells=lost)


def op_convert_boolean(df, column, **_):
    from core.column_detector import BOOL_TRUE, BOOL_FALSE
    df = df.copy()
    low = df[column].astype(str).str.strip().str.lower()
    out = pd.Series(pd.NA, index=df.index, dtype="boolean")
    out[low.isin(BOOL_TRUE)] = True
    out[low.isin(BOOL_FALSE)] = False
    n = int(out.notna().sum())
    df[column] = out
    return df, OpOutcome(n, f"'{column}': {n} hücre Doğru/Yanlış (boolean) türüne çevrildi")


def op_standardize_phone(df, column, **_):
    df = df.copy()
    before = df[column]
    conv = before.map(lambda v: normalize_phone_value(v) if pd.notna(v) else None)
    after = before.astype(object).where(conv.isna(), conv)
    n = int(_changed_mask(before, after).sum())
    df[column] = after
    bad = int((before.notna() & conv.isna()).sum())
    return df, OpOutcome(n, f"'{column}': {n} telefon +90 5XX XXX XX XX biçimine çevrildi; {bad} geçersiz numara değiştirilmedi")


def op_normalize_email(df, column, **_):
    df = df.copy()
    before = df[column]
    after = _str_op(_clean_series(before), lambda x: x.str.lower())
    n = int(_changed_mask(before, after).sum())
    df[column] = after
    bad = int((after.notna() & ~email_mask(after)).sum())
    return df, OpOutcome(n, f"'{column}': {n} e-posta küçük harfe çevrilip kırpıldı; {bad} geçersiz adres değiştirilmedi")


def op_invalid_to_blank(df, column, kind="email", **_):
    df = df.copy()
    s = df[column]
    mask = s.notna() & ~(email_mask(s) if kind == "email" else phone_mask(s))
    removed = pd.DataFrame({"Satır": np.flatnonzero(mask.to_numpy()) + 2, "Sütun": str(column),
                            "Eski değer": s[mask].astype(str).to_numpy(), "Neden": f"Geçersiz {kind}"})
    df[column] = s.astype(object).where(~mask, np.nan)
    return df, OpOutcome(int(mask.sum()), f"'{column}': {int(mask.sum())} geçersiz {kind} değeri boşaltıldı", lost_cells=removed)


def op_fix_column_names(df, column=None, mapping=None, **_):
    names = [normalize_column_name(c, i) for i, c in enumerate(df.columns)] if mapping is None \
        else [mapping.get(c, c) for c in df.columns]
    names = make_unique(names)
    changed = sum(1 for a, b in zip(df.columns, names) if str(a) != b)
    out = df.copy()
    out.columns = names
    fm = out.attrs.get("formats")
    if fm:
        ren = {str(a): b for a, b in zip(df.columns, names)}
        out.attrs["formats"] = {ren.get(k, k): v for k, v in fm.items()}
    return out, OpOutcome(changed, f"{changed} sütun adı düzeltildi")


def op_remove_empty_rows(df, column=None, **_):
    mask = df.isna().all(axis=1)
    for c in df.columns:
        if is_text_dtype(df[c]):
            pass
    blank_str = pd.Series(True, index=df.index)
    for c in df.columns:
        s = df[c]
        blank_str &= s.isna() | (s.astype(str).str.strip() == "")
    mask = blank_str
    removed = df[mask].copy()
    removed.insert(0, "Orijinal_Satır", np.flatnonzero(mask.to_numpy()) + 2)
    return _keep_attrs(df, df[~mask].reset_index(drop=True)), OpOutcome(int(mask.sum()), f"{int(mask.sum())} tamamen boş satır kaldırıldı", removed_rows=removed)


def op_remove_empty_columns(df, column=None, **_):
    cols = [c for c in df.columns if (df[c].isna() | (df[c].astype(str).str.strip() == "")).all()] if column is None else [column]
    removed = df[cols].copy() if cols else None
    return _keep_attrs(df, df.drop(columns=cols)), OpOutcome(len(cols), f"{len(cols)} tamamen boş sütun kaldırıldı: {', '.join(map(str, cols))}", removed_cols=removed)


def op_drop_column(df, column, **_):
    return _keep_attrs(df, df.drop(columns=[column])), OpOutcome(1, f"'{column}' sütunu kaldırıldı", removed_cols=df[[column]].copy())


def op_drop_duplicates(df, column=None, subset=None, **_):
    mask = duplicated_mask(df, subset=subset)
    removed = df[mask].copy()
    removed.insert(0, "Orijinal_Satır", np.flatnonzero(mask.to_numpy()) + 2)
    return _keep_attrs(df, df[~mask].reset_index(drop=True)), OpOutcome(int(mask.sum()), f"{int(mask.sum())} yinelenen satır kaldırıldı (ilk kayıt korundu)", removed_rows=removed)


def op_fill_missing(df, column, method="median", value=None, **_):
    df = df.copy()
    s = df[column]
    miss = s.isna() | (is_text_dtype(s) and (s.astype(str).str.strip() == "") & s.notna())
    n = int(miss.sum())
    if n == 0:
        return df, OpOutcome(0, f"'{column}': eksik değer yok", skipped=True)
    if method in ("mean", "median"):
        num = s if pd.api.types.is_numeric_dtype(s) else parse_numbers(s)[0]
        if num.notna().sum() == 0:
            return df, OpOutcome(0, f"'{column}': sayısal olmadığı için {method} ile doldurulamadı", skipped=True)
        fill = num.mean() if method == "mean" else num.median()
        if pd.api.types.is_integer_dtype(s):
            fill = round(fill)
        df[column] = num.where(~num.isna(), fill) if not pd.api.types.is_numeric_dtype(s) else s.fillna(fill)
        det = f"'{column}': {n} eksik hücre {method} ({fill:.4g}) ile dolduruldu"
    elif method == "mode":
        m = s.dropna()
        if m.empty:
            return df, OpOutcome(0, f"'{column}': mod bulunamadı", skipped=True)
        fill = m.mode().iloc[0]
        df[column] = s.where(~miss, fill) if not is_text_dtype(s) else s.astype(object).where(~miss, fill)
        det = f"'{column}': {n} eksik hücre mod ('{fill}') ile dolduruldu"
    elif method in ("ffill", "bfill"):
        df[column] = getattr(s.astype(object).where(~miss, np.nan), method)()
        df[column] = df[column].infer_objects()
        det = f"'{column}': {n} eksik hücre {'önceki' if method == 'ffill' else 'sonraki'} değerle dolduruldu"
    elif method == "constant":
        fill = "Bilinmiyor" if value is None else value
        df[column] = s.astype(object).where(~miss, fill) if not pd.api.types.is_numeric_dtype(s) else s.fillna(fill)
        det = f"'{column}': {n} eksik hücre '{fill}' ile dolduruldu"
    else:
        raise ValueError(f"Bilinmeyen doldurma yöntemi: {method}")
    return df, OpOutcome(n, det)


def op_clip_outliers(df, column, factor=config.OUTLIER_IQR_FACTOR, **_):
    df = df.copy()
    s = df[column]
    b = iqr_bounds(s, factor)
    if b is None:
        return df, OpOutcome(0, f"'{column}': sınır hesaplanamadı", skipped=True)
    mask = (s < b[0]) | (s > b[1])
    lost = pd.DataFrame({"Satır": np.flatnonzero(mask.to_numpy()) + 2, "Sütun": str(column),
                         "Eski değer": s[mask].astype(str).to_numpy(), "Neden": "Aykırı değer sınıra çekildi"})
    clipped = s.clip(b[0], b[1])
    df[column] = clipped
    return df, OpOutcome(int(mask.sum()), f"'{column}': {int(mask.sum())} aykırı değer [{b[0]:.4g}, {b[1]:.4g}] aralığına çekildi", lost_cells=lost)


def op_fix_nonpositive(df, column, allow_zero: bool = True, action: str = "nan", **_):
    df = df.copy()
    s = df[column]
    num = s if pd.api.types.is_numeric_dtype(s) else parse_numbers(s)[0]
    mask = (num < 0) if allow_zero else (num <= 0)
    mask = mask.fillna(False)
    n = int(mask.sum())
    if n == 0:
        return df, OpOutcome(0, f"'{column}': geçersiz negatif/sıfır değer yok", skipped=True)
    lost = pd.DataFrame({"Satır": np.flatnonzero(mask.to_numpy()) + 2, "Sütun": str(column),
                         "Eski değer": s[mask].astype(str).to_numpy(),
                         "Neden": "Negatif değer düzeltildi" if allow_zero else "Sıfır/negatif fiyat düzeltildi"})
    if action == "abs":
        df[column] = num.abs() if pd.api.types.is_numeric_dtype(s) else s.where(~mask, num.abs())
        det = f"'{column}': {n} negatif değer mutlak değere çevrildi (eski değerler karantinada)"
    elif action == "zero":
        df[column] = num.where(~mask, 0) if pd.api.types.is_numeric_dtype(s) else s.where(~mask, 0)
        det = f"'{column}': {n} negatif değer sıfırlandı (eski değerler karantinada)"
    else:
        df[column] = s.astype(float).where(~mask, np.nan) if pd.api.types.is_numeric_dtype(s) else s.astype(object).where(~mask, np.nan)
        det = f"'{column}': {n} geçersiz değer boşaltıldı (eski değerler karantinada)"
    return df, OpOutcome(n, det, lost_cells=lost)


def op_swap_dates(df, column, end_column: str, **_):
    df = df.copy()
    a = df[column] if pd.api.types.is_datetime64_any_dtype(df[column]) else parse_dates(df[column])[0]
    b = df[end_column] if pd.api.types.is_datetime64_any_dtype(df[end_column]) else parse_dates(df[end_column])[0]
    mask = (a > b).fillna(False)
    n = int(mask.sum())
    if n == 0:
        return df, OpOutcome(0, "Ters tarih aralığı yok", skipped=True)
    lost = pd.DataFrame({"Satır": np.flatnonzero(mask.to_numpy()) + 2, "Sütun": f"{column} ↔ {end_column}",
                         "Eski değer": (df.loc[mask, column].astype(str) + " > " + df.loc[mask, end_column].astype(str)).to_numpy(),
                         "Neden": "Başlangıç > Bitiş tarihi yer değiştirildi"})
    orig_a = df.loc[mask, column].copy()
    df.loc[mask, column] = df.loc[mask, end_column].to_numpy()
    df.loc[mask, end_column] = orig_a.to_numpy()
    return df, OpOutcome(n, f"'{column}' ↔ '{end_column}': {n} satırda ters tarih aralığı düzeltildi", lost_cells=lost)


def op_recalc_product(df, column, col_a: str, col_b: str, **_):
    df = df.copy()
    a = df[col_a] if pd.api.types.is_numeric_dtype(df[col_a]) else parse_numbers(df[col_a])[0]
    b = df[col_b] if pd.api.types.is_numeric_dtype(df[col_b]) else parse_numbers(df[col_b])[0]
    tot = df[column] if pd.api.types.is_numeric_dtype(df[column]) else parse_numbers(df[column])[0]
    expected = (a * b).round(2)
    tol = np.maximum(0.05, expected.abs() * 0.01)
    mask = (a.notna() & b.notna() & tot.notna() & ((tot - expected).abs() > tol))
    n = int(mask.sum())
    if n == 0:
        return df, OpOutcome(0, f"'{column}': çarpım tutarsızlığı yok", skipped=True)
    lost = pd.DataFrame({"Satır": np.flatnonzero(mask.to_numpy()) + 2, "Sütun": str(column),
                         "Eski değer": df.loc[mask, column].astype(str).to_numpy(),
                         "Neden": f"{col_a} × {col_b} formülüyle yeniden hesaplandı"})
    if pd.api.types.is_numeric_dtype(df[column]):
        df[column] = df[column].astype(float)
        df.loc[mask, column] = expected[mask]
    else:
        df[column] = df[column].astype(object)
        df.loc[mask, column] = expected[mask].astype(object)
    return df, OpOutcome(n, f"'{column}': {n} satırda {col_a} × {col_b} tutarı yeniden hesaplandı", lost_cells=lost)


OPS: dict[str, Callable] = {
    "normalize_missing": op_normalize_missing, "trim": op_trim_whitespace,
    "unify_categories": op_unify_categories, "fix_case": op_fix_case,
    "convert_numeric": op_convert_numeric, "convert_date": op_convert_date,
    "convert_boolean": op_convert_boolean, "standardize_phone": op_standardize_phone,
    "normalize_email": op_normalize_email, "invalid_to_blank": op_invalid_to_blank,
    "fix_column_names": op_fix_column_names, "remove_empty_rows": op_remove_empty_rows,
    "remove_empty_columns": op_remove_empty_columns, "drop_column": op_drop_column,
    "drop_duplicates": op_drop_duplicates, "fill_missing": op_fill_missing,
    "clip_outliers": op_clip_outliers, "fix_nonpositive": op_fix_nonpositive,
    "swap_dates": op_swap_dates, "recalc_product": op_recalc_product,
}
# Uygulama sırası (önce biçim, sonra tür, sonra silme, en son doldurma)
ORDER = ["fix_column_names", "normalize_missing", "trim", "unify_categories", "fix_case",
         "convert_numeric", "convert_date", "convert_boolean", "standardize_phone", "normalize_email",
         "invalid_to_blank", "fix_nonpositive", "swap_dates", "recalc_product",
         "remove_empty_rows", "remove_empty_columns", "drop_duplicates",
         "drop_column", "fill_missing", "clip_outliers"]
DESTRUCTIVE_OPS = {"remove_empty_rows", "remove_empty_columns", "drop_duplicates", "drop_column",
                   "invalid_to_blank", "clip_outliers", "fix_nonpositive", "swap_dates", "recalc_product"}


def apply_operation(df: pd.DataFrame, op: str, column: str | None = None, **params) -> tuple[pd.DataFrame, OpOutcome]:
    if op not in OPS:
        raise ValueError(f"Bilinmeyen işlem: {op}")
    out, outcome = OPS[op](df, column, **params)
    if not out.attrs and df.attrs:
        out.attrs = dict(df.attrs)
    return out, outcome


# ------------------------------------------------------------------ kategori birleştirme yardımcıları
def _norm_key(v: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", ascii_fold(tr_lower(v)))


def build_exact_mapping(s: pd.Series) -> dict[str, str]:
    """Anahtar (harf büyüklüğü/Türkçe karakter/noktalama duyarsız) aynı olan yazımları en sık biçimde toplar."""
    vc = s.dropna()
    vc = vc[vc.map(lambda v: isinstance(v, str))].value_counts()
    groups: dict[str, list[tuple[str, int]]] = {}
    for v, c in vc.items():
        k = _norm_key(v)
        if k:
            groups.setdefault(k, []).append((v, int(c)))
    mp = {}
    for items in groups.values():
        if len(items) > 1:
            canon = max(
                items,
                key=lambda t: (
                    t[1],
                    any(ch in "çğıöşüÇĞİÖŞÜ" for ch in t[0]),
                    t[0] == tr_title(t[0]),
                    t[0] == t[0].strip(),
                ),
            )[0]
            for v, _c in items:
                mp[v] = canon
    return mp


def build_fuzzy_mapping(s: pd.Series, cutoff: float = config.FUZZY_MATCH_CUTOFF, max_unique: int = 400) -> dict[str, str]:
    """Yazım hatası olasılığı olan nadir değerleri sık değere eşler (yalnızca öneri)."""
    vc = s.dropna()
    vc = vc[vc.map(lambda v: isinstance(v, str))].value_counts()
    if len(vc) > max_unique or len(vc) < 2:
        return {}
    exact = build_exact_mapping(s)
    canon_counts = {}
    for v, c in vc.items():
        canon_counts[exact.get(v, v)] = canon_counts.get(exact.get(v, v), 0) + int(c)
    items = sorted(canon_counts.items(), key=lambda t: -t[1])
    mp: dict[str, str] = {}
    for i, (rare, rc) in enumerate(items):
        if len(rare) < 4 or rare.isdigit():
            continue
        for freq, fc in items[:i]:
            if rc * 3 > fc or freq in mp:
                continue
            if SequenceMatcher(None, _norm_key(rare), _norm_key(freq)).ratio() >= cutoff and _norm_key(rare) != _norm_key(freq):
                mp[rare] = freq
                break
    return mp


# ------------------------------------------------------------------ motor
class CleaningEngine:
    """Öneri üretir ve onaylanan önerileri uygular."""

    def suggest(self, df: pd.DataFrame, types: dict[str, ColumnType] | None = None) -> list[Suggestion]:
        sug: list[Suggestion] = []
        types = types or detect_all(df)
        n_rows = len(df)
        k = 0

        def add(op, title, detail, column, conf, destructive, affected, category, examples=None, **params):
            nonlocal k
            k += 1
            sug.append(Suggestion(f"s{k}", op, title, detail, column, conf, destructive or op in DESTRUCTIVE_OPS,
                                  int(affected), params, category, examples or []))

        if n_rows == 0 or df.shape[1] == 0:
            return sug

        # --- sütun adları
        bad = find_bad_column_names(df)
        if bad:
            ex = [(str(b["column"]), b["suggestion"]) for b in bad[:3]]
            add("fix_column_names", "Bozuk sütun adlarını düzelt",
                f"{len(bad)} sütun adında sorun var (boşluk, özel karakter, anlamsız ad).", None, 0.9, False,
                len(bad), "Sütun", ex)

        # --- hata belirteçleri
        tok = 0
        for c in df.columns:
            if is_text_dtype(df[c]):
                low = _str_op(df[c], lambda x: x.str.strip().str.lower()).astype(object)
                tok += int(low.map(lambda v: isinstance(v, str) and v in MISSING_TOKENS).sum())
        if tok:
            err_tok = sum(int(_str_op(df[c], lambda x: x.str.strip().str.lower()).astype(object)
                              .map(lambda v: isinstance(v, str) and v in ERROR_TOKENS).sum())
                          for c in df.columns if is_text_dtype(df[c]))
            add("normalize_missing", "Hata/boşluk belirteçlerini boş hücreye çevir",
                f"{tok} hücre #N/A, #DIV/0!, null, '-' gibi belirteç içeriyor ({err_tok} Excel hata değeri).",
                None, 0.95 if err_tok else 0.8, False, tok, "Hatalı hücre")

        # --- boş satır / sütun
        blank = pd.Series(True, index=df.index)
        for c in df.columns:
            blank &= df[c].isna() | (df[c].astype(str).str.strip() == "")
        if blank.any():
            add("remove_empty_rows", "Tamamen boş satırları kaldır", f"{int(blank.sum())} satır tamamen boş.",
                None, 0.99, True, int(blank.sum()), "Silme")
        empty_cols = [c for c in df.columns if types[c].kind == "empty"]
        if empty_cols:
            add("remove_empty_columns", "Tamamen boş sütunları kaldır",
                f"{len(empty_cols)} sütun hiç veri içermiyor: {', '.join(map(str, empty_cols[:6]))}",
                None, 0.99, True, len(empty_cols), "Silme")

        # --- sütun bazlı
        for c in df.columns:
            t = types[c]
            s = df[c]
            if t.kind == "empty":
                continue
            if is_text_dtype(s):
                cl = _clean_series(s)
                n_ws = int(_changed_mask(s, cl).sum())
                if n_ws:
                    ex = [(str(a), str(b)) for a, b in zip(s[_changed_mask(s, cl)].head(3), cl[_changed_mask(s, cl)].head(3))]
                    add("trim", f"'{c}': fazladan boşlukları temizle", f"{n_ws} hücrede baştaki/sondaki/çift boşluk.",
                        c, 0.99, False, n_ws, "Metin", ex, )
            if t.convertible_to == "numeric":
                sample = s.dropna().head(2000).to_frame(c)
                res = op_convert_numeric(sample, c)
                lost_n = 0 if res[1].lost_cells is None else len(res[1].lost_cells)
                total_lost = int(round(lost_n / max(1, len(sample)) * s.notna().sum()))
                before_after = [(str(a), str(b)) for a, b in zip(sample[c].head(3), res[0][c].head(3))]
                lbl = {"currency": "para birimi", "percent": "yüzde"}.get(t.kind, "sayı")
                add("convert_numeric", f"'{c}': metni sayıya çevir ({lbl})",
                    f"Sütun metin olarak saklanıyor ama değerlerin %{t.details.get('parse_ratio', 1) * 100:.0f}'i sayısal."
                    + (f" Çevrilemeyen yaklaşık {total_lost} hücre boş kalacak (onay gerekir)." if lost_n else ""),
                    c, 0.95 if not lost_n else 0.7, bool(lost_n), int(s.notna().sum()), "Tür", before_after)
            elif t.convertible_to == "date":
                dayfirst, ambiguous = infer_dayfirst(s) if not pd.api.types.is_numeric_dtype(s) else (True, False)
                serial = bool(t.details.get("excel_serial"))
                sample = s.dropna().head(2000).to_frame(c)
                res = op_convert_date(sample, c, dayfirst=dayfirst, excel_serial=serial)
                lost_n = 0 if res[1].lost_cells is None else len(res[1].lost_cells)
                ex = [(str(a), pd.Timestamp(b).strftime("%d.%m.%Y") if pd.notna(b) else "boş")
                      for a, b in zip(sample[c].head(3), res[0][c].head(3))]
                conf = 0.93 if not ambiguous else 0.8
                add("convert_date", f"'{c}': tarih formatını standartlaştır",
                    "Tarihler metin/karışık biçimde saklanıyor."
                    + (" Gün/ay sırası belirsiz; GG/AA varsayıldı (onaylayın)." if ambiguous else "")
                    + (f" Çevrilemeyen ~{lost_n} hücre boş kalacak." if lost_n else ""),
                    c, conf if not lost_n else 0.7, bool(lost_n), int(s.notna().sum()), "Tür", ex,
                    dayfirst=dayfirst, excel_serial=serial)
            elif t.convertible_to == "boolean":
                add("convert_boolean", f"'{c}': Evet/Hayır değerlerini boolean yap", "Sütun yalnızca evet/hayır türü değerler içeriyor.",
                    c, 0.75, False, int(s.notna().sum()), "Tür")
            elif t.kind == "mixed":
                add("convert_numeric", f"'{c}': karışık sütunu sayıya çevir (çevrilemeyenler boşalır)",
                    f"Sayısal ve metinsel değerler karışık; ~{t.details.get('bad_values', '?')} hücre çevrilemeyecek ve boş kalacak.",
                    c, 0.5, True, int(s.notna().sum()), "Tür")

            if t.kind == "phone":
                conv = s.map(lambda v: normalize_phone_value(v) if pd.notna(v) else None)
                n_ch = int((conv.notna() & (conv != s.astype(object))).sum())
                bad_n = int((s.notna() & conv.isna()).sum())
                if n_ch:
                    ex = [(str(a), str(b)) for a, b in zip(s[conv.notna()].head(3), conv[conv.notna()].head(3))]
                    add("standardize_phone", f"'{c}': telefonları standart biçime çevir",
                        f"{n_ch} numara +90 5XX XXX XX XX biçimine çevrilir; {bad_n} geçersiz numara dokunulmadan kalır.",
                        c, 0.9, False, n_ch, "Doğrulama", ex)
                if bad_n:
                    add("invalid_to_blank", f"'{c}': geçersiz telefonları boşalt", f"{bad_n} geçersiz telefon.",
                        c, 0.4, True, bad_n, "Doğrulama", kind="phone")
            if t.kind == "email":
                low = _str_op(_clean_series(s), lambda x: x.str.lower())
                n_ch = int(_changed_mask(s, low).sum())
                bad_n = int((low.notna() & ~email_mask(low)).sum())
                if n_ch:
                    add("normalize_email", f"'{c}': e-postaları küçük harfe çevir/kırp", f"{n_ch} adres değişir; {bad_n} geçersiz adres dokunulmaz.",
                        c, 0.95, False, n_ch, "Doğrulama")
                if bad_n:
                    add("invalid_to_blank", f"'{c}': geçersiz e-postaları boşalt", f"{bad_n} geçersiz e-posta biçimi.",
                        c, 0.4, True, bad_n, "Doğrulama", kind="email")

            if t.kind in ("category", "text") and is_text_dtype(s):
                cl = _clean_series(s)
                if t.kind == "category":
                    exact = build_exact_mapping(cl)
                    if exact:
                        n_ch = int(cl.map(lambda v: isinstance(v, str) and v in exact and exact[v] != v).sum())
                        ex = [(a, b) for a, b in list(exact.items()) if a != b][:3]
                        add("unify_categories", f"'{c}': tutarsız yazımları birleştir",
                            f"{len([1 for a, b in exact.items() if a != b])} farklı yazım (büyük/küçük harf, Türkçe karakter, boşluk) standartlaşır ({n_ch} hücre).",
                            c, 0.9, False, n_ch, "Kategori", ex, mapping=exact)
                    fz = build_fuzzy_mapping(cl)
                    if fz:
                        n_ch = int(cl.map(lambda v: isinstance(v, str) and v in fz).sum())
                        add("unify_categories", f"'{c}': olası yazım hatalarını birleştir (öneri)",
                            "Benzer ancak farklı yazılmış nadir değerler: " + ", ".join(f"{a}→{b}" for a, b in list(fz.items())[:4]),
                            c, 0.65, False, n_ch, "Kategori", list(fz.items())[:3],
                            mapping={**build_exact_mapping(cl), **fz})
                if re.search(r"(?i)^(ad|adı|adi|isim|soyad|soyadı|soyadi|ad soyad|şehir|sehir|il|ilçe|ilce|name|city|müşteri|musteri)", str(c)):
                    t2 = cl.dropna().astype(str)
                    bad_case = int((t2 != t2.map(tr_title)).sum()) if len(t2) else 0
                    if bad_case > 0.05 * max(1, len(t2)):
                        ex = [(a, tr_title(a)) for a in t2[t2 != t2.map(tr_title)].head(3)]
                        add("fix_case", f"'{c}': Baş Harfleri Büyüt", f"{bad_case} değer 'Baş Harf Büyük' biçiminde değil.",
                            c, 0.92, False, bad_case, "Metin", ex, mode="title")

            # eksik değerler
            miss = int(s.isna().sum())
            if miss and t.kind != "empty":
                pct = miss / n_rows
                if pct >= 0.6:
                    add("drop_column", f"'{c}': %{pct * 100:.0f} eksik sütunu kaldır (öneri)",
                        "Sütunun büyük kısmı boş; bilgi değeri düşük olabilir.", c, 0.4, True, 1, "Silme")
                elif t.kind in ("numeric", "integer", "currency", "percent") or (t.convertible_to == "numeric"):
                    x = s if pd.api.types.is_numeric_dtype(s) else parse_numbers(s)[0]
                    skew = abs(x.skew()) if x.notna().sum() > 2 else 0
                    outp = iqr_outlier_mask(x).mean() if x.notna().sum() > 4 else 0
                    method = "median" if (skew > 1 or outp > 0.05 or t.kind == "integer") else "mean"
                    add("fill_missing", f"'{c}': {miss} eksik değeri {'medyan' if method == 'median' else 'ortalama'} ile doldur",
                        f"Dağılım {'çarpık/aykırı değerli olduğu için medyan' if method == 'median' else 'dengeli olduğu için ortalama'} önerilir.",
                        c, 0.8 if pct < 0.05 else 0.65, False, miss, "Eksik veri", method=method)
                elif t.kind in ("category", "boolean") or (t.kind == "text" and s.nunique() < 50):
                    add("fill_missing", f"'{c}': {miss} eksik değeri mod ile doldur", "En sık değerle doldurulur.",
                        c, 0.6, False, miss, "Eksik veri", method="mode")
                elif t.kind in ("text", "phone", "email", "id"):
                    add("fill_missing", f"'{c}': {miss} eksik değere 'Bilinmiyor' yaz", "Boş hücreler etiketlenir.",
                        c, 0.5, False, miss, "Eksik veri", method="constant", value="Bilinmiyor")

            if t.kind in ("numeric", "integer", "currency") and pd.api.types.is_numeric_dtype(s) and s.nunique() >= 5:
                m = iqr_outlier_mask(s)
                if 0 < m.sum() <= 0.05 * n_rows:
                    add("clip_outliers", f"'{c}': {int(m.sum())} aykırı değeri sınıra çek (öneri)",
                        "IQR sınırları dışındaki değerler sınıra çekilir (orijinal değerler karantinada saklanır).",
                        c, 0.4, True, int(m.sum()), "Aykırı değer")

        # --- yinelenen satırlar
        dm = duplicated_mask(df)
        if dm.any():
            add("drop_duplicates", "Yinelenen satırları kaldır", f"{int(dm.sum())} satır birebir tekrar (ilk kayıt korunur).",
                None, 0.95, True, int(dm.sum()), "Silme")

        # --- kopya sütunlar
        for sc in find_similar_columns(df):
            if "birebir aynı" in sc["reason"] or "kopya" in sc["reason"]:
                add("drop_column", f"'{sc['b']}': '{sc['a']}' ile aynı sütunu kaldır", sc["reason"], sc["b"], 0.85, True,
                    1, "Silme")
        return sug

    # -------------------------------------------------------------- uygulama
    def apply(self, df: pd.DataFrame, suggestions: list[Suggestion], confirm_destructive: bool = False,
              progress: Callable[[float, str], None] | None = None) -> CleaningResult:
        oplog = OperationLog()
        res = CleaningResult(df=df.copy(), log=oplog, rows_before=len(df), cols_before=df.shape[1])
        res.df.attrs = dict(df.attrs)
        ordered = sorted(suggestions, key=lambda s: ORDER.index(s.op) if s.op in ORDER else 99)
        removed_parts, lost_parts = [], []
        for i, s in enumerate(ordered):
            if progress:
                progress(i / max(1, len(ordered)), s.title)
            if s.destructive and not confirm_destructive:
                res.skipped.append(f"{s.title} (onay verilmediği için atlandı)")
                oplog.add(s.op, s.column or "", "ONAY VERİLMEDİ — atlandı", 0)
                continue
            if s.column is not None and s.column not in res.df.columns and s.op != "fix_column_names":
                # sütun adı değişmiş olabilir
                res.skipped.append(f"{s.title} (sütun artık yok)")
                continue
            try:
                new_df, out = OPS[s.op](res.df, s.column, **s.params)
                if not new_df.attrs and res.df.attrs:
                    new_df.attrs = dict(res.df.attrs)
                if s.op == "fix_column_names" and "formats" in new_df.attrs:
                    pass
            except Exception as e:  # hatayı sessizce geçiştirme
                log.error("Temizleme işlemi başarısız: %s (%s)", s.op, type(e).__name__)
                res.skipped.append(f"{s.title} — HATA: {type(e).__name__}: {str(e)[:100]}")
                oplog.add(s.op, s.column or "", f"HATA: {type(e).__name__}: {str(e)[:100]}", 0)
                continue
            res.df = new_df
            if out.skipped:
                res.skipped.append(f"{s.title}: {out.detail}")
                continue
            oplog.add(s.op, s.column or "(tüm tablo)", out.detail, out.affected)
            res.applied.append(s.title)
            if out.removed_rows is not None and len(out.removed_rows):
                r = out.removed_rows.copy()
                r.insert(0, "Silinme_Nedeni", s.title)
                removed_parts.append(r)
            if out.removed_cols is not None:
                for c in out.removed_cols.columns:
                    res.removed_cols[str(c)] = out.removed_cols[c]
            if out.lost_cells is not None and len(out.lost_cells):
                lost_parts.append(out.lost_cells)
            if s.op not in DESTRUCTIVE_OPS or s.op in ("invalid_to_blank", "clip_outliers"):
                res.cells_changed += out.affected
        if removed_parts:
            res.removed_rows = pd.concat(removed_parts, ignore_index=True, sort=False)
        if lost_parts:
            res.lost_cells = pd.concat(lost_parts, ignore_index=True)
        if progress:
            progress(1.0, "Temizleme tamamlandı")
        return res
