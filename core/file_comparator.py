"""İki Excel/CSV tablosunu karşılaştırma: ortak sütunlar, farklı/eksik kayıtlar, değişen hücreler."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from utils.helpers import ascii_fold, tr_lower, duplicated_mask


@dataclass
class ComparisonResult:
    name_a: str
    name_b: str
    common_columns: list[str]
    only_in_a_columns: list[str]
    only_in_b_columns: list[str]
    key: list[str] | None
    only_in_a: pd.DataFrame            # B'de olmayan kayıtlar
    only_in_b: pd.DataFrame            # A'da olmayan kayıtlar
    changed_cells: pd.DataFrame        # Anahtar, Sütun, A değeri, B değeri
    changed_rows: int = 0
    identical_rows: int = 0
    duplicates_key_a: int = 0
    duplicates_key_b: int = 0
    column_map: dict[str, str] = field(default_factory=dict)   # B adı -> A adı
    notes: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        return {"Ortak sütun": len(self.common_columns), "Yalnız A'da sütun": len(self.only_in_a_columns),
                "Yalnız B'de sütun": len(self.only_in_b_columns), "Yalnız A'da kayıt": len(self.only_in_a),
                "Yalnız B'de kayıt": len(self.only_in_b), "Değişen kayıt": self.changed_rows,
                "Değişen hücre": len(self.changed_cells), "Aynı kayıt": self.identical_rows}

    def report_frames(self) -> dict[str, pd.DataFrame]:
        s = pd.DataFrame({"Metrik": list(self.summary().keys()), "Değer": list(self.summary().values())})
        return {"Özet": s, f"Yalnız {self.name_a}"[:31]: self.only_in_a, f"Yalnız {self.name_b}"[:31]: self.only_in_b,
                "Değişen Hücreler": self.changed_cells,
                "Sütun Farkları": pd.DataFrame({
                    "Yalnız A'da": pd.Series(self.only_in_a_columns, dtype=object),
                    "Yalnız B'de": pd.Series(self.only_in_b_columns, dtype=object)})}


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", ascii_fold(tr_lower(str(name))))


def match_columns(a: pd.DataFrame, b: pd.DataFrame) -> dict[str, str]:
    """B sütunlarını A sütunlarına eşler (harf/boşluk/Türkçe karakter duyarsız). {b_adı: a_adı}"""
    amap = {}
    for c in a.columns:
        amap.setdefault(_norm(c), c)
    return {c: amap[_norm(c)] for c in b.columns if _norm(c) in amap}


def suggest_key(a: pd.DataFrame, b: pd.DataFrame, cmap: dict[str, str]) -> list[str] | None:
    """Her iki tabloda da benzersiz olan ilk ortak sütunu anahtar önerir."""
    for bc, ac in cmap.items():
        if a[ac].notna().all() and b[bc].notna().all() and a[ac].is_unique and b[bc].is_unique:
            return [ac]
    return None


def _norm_val(s: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_datetime64_any_dtype(s):
        return s
    return s.astype(object).map(lambda v: v.strip() if isinstance(v, str) else v)


def _same(x: pd.Series, y: pd.Series) -> pd.Series:
    both_na = x.isna() & y.isna()
    try:
        if pd.api.types.is_numeric_dtype(x) and pd.api.types.is_numeric_dtype(y):
            eq = np.isclose(x.astype(float), y.astype(float), rtol=1e-9, atol=1e-9, equal_nan=False)
            return pd.Series(eq, index=x.index) | both_na
    except Exception:
        pass
    return (x.astype(str) == y.astype(str)) | both_na


def compare_dataframes(a: pd.DataFrame, b: pd.DataFrame, key: list[str] | None = None,
                       name_a: str = "A", name_b: str = "B", max_changes: int = 200_000) -> ComparisonResult:
    cmap = match_columns(a, b)                      # b -> a adı
    common = [cmap[c] for c in b.columns if c in cmap]
    only_a = [c for c in a.columns if c not in common]
    only_b = [c for c in b.columns if c not in cmap]
    notes = []
    if not common:
        raise ValueError("İki tabloda ortak sütun bulunamadı; karşılaştırma yapılamaz.")
    b2 = b.rename(columns=cmap)
    b2 = b2.loc[:, ~b2.columns.duplicated()]
    A = a[common].copy().apply(_norm_val)
    B = b2[common].copy().apply(_norm_val)
    empty = pd.DataFrame(columns=list(a.columns))

    if not key:
        # Anahtarsız: satır içeriği (çoklu küme) karşılaştırması
        notes.append("Anahtar sütun seçilmedi: kayıtlar tüm ortak sütunların birebir eşleşmesiyle karşılaştırıldı.")
        As, Bs = A.astype(str), B.astype(str)
        As["__h"] = pd.util.hash_pandas_object(As, index=False).to_numpy()
        Bs["__h"] = pd.util.hash_pandas_object(Bs, index=False).to_numpy()
        As["__n"] = As.groupby("__h").cumcount()
        Bs["__n"] = Bs.groupby("__h").cumcount()
        ka = set(zip(As["__h"], As["__n"]))
        kb = set(zip(Bs["__h"], Bs["__n"]))
        in_b = pd.Series([k in kb for k in zip(As["__h"], As["__n"])], index=A.index)
        in_a = pd.Series([k in ka for k in zip(Bs["__h"], Bs["__n"])], index=B.index)
        ra = a[~in_b.to_numpy()].copy()
        rb = b[~in_a.to_numpy()].copy()
        ra.insert(0, "Satır", np.flatnonzero(~in_b.to_numpy()) + 2)
        rb.insert(0, "Satır", np.flatnonzero(~in_a.to_numpy()) + 2)
        return ComparisonResult(name_a, name_b, common, only_a, only_b, None, ra, rb,
                                pd.DataFrame(columns=["Anahtar", "Sütun", f"{name_a} değeri", f"{name_b} değeri"]),
                                0, int(in_b.sum()), 0, 0, cmap, notes)

    for k in key:
        if k not in common:
            raise ValueError(f"Anahtar sütun her iki dosyada da bulunmalı: {k}")
    dup_a = int(A.duplicated(subset=key).sum())
    dup_b = int(B.duplicated(subset=key).sum())
    if dup_a or dup_b:
        notes.append(f"Anahtarda yinelenen değerler var (A: {dup_a}, B: {dup_b}); her anahtarın ilk kaydı karşılaştırıldı.")
    Ak = A.drop_duplicates(subset=key).copy()
    Bk = B.drop_duplicates(subset=key).copy()
    # anahtar tiplerini hizala
    for k in key:
        if Ak[k].dtype != Bk[k].dtype:
            Ak[k], Bk[k] = Ak[k].astype(str).str.strip(), Bk[k].astype(str).str.strip()
    merged = Ak.merge(Bk, on=key, how="outer", suffixes=("__A", "__B"), indicator=True)
    left_only = merged["_merge"] == "left_only"
    right_only = merged["_merge"] == "right_only"
    both = merged[merged["_merge"] == "both"]
    # Yalnız-A / Yalnız-B kayıtlarını orijinal tablolardan al
    key_a = A[key].astype(str).agg("\x1f".join, axis=1) if len(key) > 1 else A[key[0]].astype(str)
    key_b = B[key].astype(str).agg("\x1f".join, axis=1) if len(key) > 1 else B[key[0]].astype(str)
    ra = a[~key_a.isin(set(key_b))].copy()
    rb = b[~key_b.isin(set(key_a))].copy()

    changes = []
    changed_row_mask = pd.Series(False, index=both.index)
    for c in [c for c in common if c not in key]:
        x, y = both[f"{c}__A"], both[f"{c}__B"]
        diff = ~_same(x, y)
        if diff.any():
            changed_row_mask |= diff
            d = pd.DataFrame({
                "Anahtar": both.loc[diff, key].astype(str).agg(" | ".join, axis=1),
                "Sütun": c, f"{name_a} değeri": x[diff].astype(str).to_numpy(),
                f"{name_b} değeri": y[diff].astype(str).to_numpy()})
            changes.append(d)
        if sum(len(x) for x in changes) > max_changes:
            notes.append(f"Değişiklik sayısı çok fazla; ilk {max_changes:,} hücre listelendi.".replace(",", "."))
            break
    ch = pd.concat(changes, ignore_index=True) if changes else \
        pd.DataFrame(columns=["Anahtar", "Sütun", f"{name_a} değeri", f"{name_b} değeri"])
    return ComparisonResult(name_a, name_b, common, only_a, only_b, key, ra, rb, ch,
                            int(changed_row_mask.sum()), int((~changed_row_mask).sum()), dup_a, dup_b, cmap, notes)


def merge_files(frames: dict[str, pd.DataFrame], dedupe: bool = False) -> pd.DataFrame:
    """Benzer yapıdaki tabloları alt alta birleştirir (kaynak sütunuyla)."""
    from core.data_transformer import merge_sheets
    out, _ = merge_sheets(frames, source_col="Kaynak")
    if dedupe:
        cols = [c for c in out.columns if c != "Kaynak"]
        out = out[~duplicated_mask(out, subset=cols)].reset_index(drop=True)
    return out
