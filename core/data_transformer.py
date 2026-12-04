"""Tablo dönüştürme: sütun/satır işlemleri, güvenli formül, filtre, grup, pivot, birleştirme, SQL."""
from __future__ import annotations

import ast
import operator
import re
from typing import Iterable

import numpy as np
import pandas as pd

from utils.helpers import is_text_dtype, make_unique, parse_numbers, tr_lower


class TransformError(ValueError):
    """Kullanıcıya gösterilebilecek dönüştürme hatası."""


# ------------------------------------------------------------------ sütun işlemleri
def rename_columns(df: pd.DataFrame, mapping: dict[str, str]) -> pd.DataFrame:
    mapping = {k: v.strip() for k, v in mapping.items() if v and v.strip() and k in df.columns}
    new_names = [mapping.get(c, c) for c in df.columns]
    if len(set(new_names)) != len(new_names):
        raise TransformError("Yeni sütun adları benzersiz olmalı (yinelenen ad var).")
    out = df.rename(columns=mapping)
    out.attrs = dict(df.attrs)
    return out


def reorder_columns(df: pd.DataFrame, order: Iterable[str]) -> pd.DataFrame:
    order = [c for c in order if c in df.columns]
    rest = [c for c in df.columns if c not in order]
    out = df[order + rest]
    out.attrs = dict(df.attrs)
    return out


def drop_columns(df: pd.DataFrame, cols: Iterable[str]) -> pd.DataFrame:
    cols = list(cols)
    miss = [c for c in cols if c not in df.columns]
    if miss:
        raise TransformError(f"Sütun bulunamadı: {', '.join(map(str, miss))}")
    out = df.drop(columns=cols)
    out.attrs = dict(df.attrs)
    return out


def merge_columns(df: pd.DataFrame, cols: list[str], new_name: str, sep: str = " ", drop_sources: bool = False) -> pd.DataFrame:
    if len(cols) < 2:
        raise TransformError("Birleştirmek için en az 2 sütun seçin.")
    if not new_name.strip():
        raise TransformError("Yeni sütun adı boş olamaz.")
    if new_name in df.columns:
        raise TransformError(f"'{new_name}' adlı sütun zaten var.")
    parts = [df[c].astype(object).where(df[c].notna(), "").astype(str).str.strip() for c in cols]
    merged = parts[0]
    for p in parts[1:]:
        merged = merged + np.where((merged != "") & (p != ""), sep, "") + p
    out = df.copy()
    out[new_name] = merged.replace("", np.nan)
    if drop_sources:
        out = out.drop(columns=cols)
    return out


def split_column(df: pd.DataFrame, col: str, sep: str = " ", max_parts: int = 2,
                 new_names: list[str] | None = None, keep_source: bool = True) -> pd.DataFrame:
    if col not in df.columns:
        raise TransformError(f"Sütun bulunamadı: {col}")
    if not sep:
        raise TransformError("Ayırıcı boş olamaz.")
    parts = df[col].astype("object").where(df[col].notna(), None).map(
        lambda v: None if v is None else str(v)).str.split(sep, n=max_parts - 1, expand=True)
    for i in range(max_parts):
        if i not in parts.columns:
            parts[i] = np.nan
    parts = parts[list(range(max_parts))]
    names = new_names or [f"{col}_{i + 1}" for i in range(max_parts)]
    names = make_unique([n for n in names] + list(df.columns))[:max_parts]
    if any(n in df.columns for n in names):
        names = [f"{col}_{i + 1}_yeni" for i in range(max_parts)]
    parts.columns = names
    parts = parts.apply(lambda s: s.str.strip() if is_text_dtype(s) else s)
    out = pd.concat([df.reset_index(drop=True), parts.reset_index(drop=True)], axis=1)
    out.index = df.index
    if not keep_source:
        out = out.drop(columns=[col])
    out.attrs = dict(df.attrs)
    return out


# ------------------------------------------------------------------ güvenli formül
_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_CMPOPS = {ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Lt: operator.lt, ast.LtE: operator.le,
           ast.Eq: operator.eq, ast.NotEq: operator.ne}


def _as_series(v, index) -> pd.Series:
    return v if isinstance(v, pd.Series) else pd.Series(v, index=index)


def _func_table(index):
    def rowwise(fn):
        return lambda *a: fn(pd.concat([_as_series(x, index).astype(float) for x in a], axis=1), axis=1)
    return {
        "ABS": lambda x: np.abs(x), "SQRT": lambda x: np.sqrt(x), "LOG": lambda x, b=None: np.log(x) if b is None else np.log(x) / np.log(b),
        "LN": lambda x: np.log(x), "LOG10": lambda x: np.log10(x), "EXP": lambda x: np.exp(x),
        "ROUND": lambda x, n=0: _as_series(x, index).round(int(n)),
        "FLOOR": lambda x: np.floor(x), "CEIL": lambda x: np.ceil(x),
        "MIN": rowwise(pd.DataFrame.min), "MAX": rowwise(pd.DataFrame.max),
        "SUM": rowwise(pd.DataFrame.sum), "TOPLA": rowwise(pd.DataFrame.sum),
        "AVERAGE": rowwise(pd.DataFrame.mean), "ORTALAMA": rowwise(pd.DataFrame.mean),
        "IF": lambda c, a, b: pd.Series(np.where(_as_series(c, index), _as_series(a, index), _as_series(b, index)), index=index),
        "EGER": lambda c, a, b: pd.Series(np.where(_as_series(c, index), _as_series(a, index), _as_series(b, index)), index=index),
        "UPPER": lambda x: _as_series(x, index).astype(str).str.upper(),
        "LOWER": lambda x: _as_series(x, index).astype(str).str.lower(),
        "LEN": lambda x: _as_series(x, index).astype(str).str.len(),
        "CONCAT": lambda *a: sum((_as_series(x, index).astype(str) for x in a[1:]), _as_series(a[0], index).astype(str)),
        "YEAR": lambda x: pd.to_datetime(x).dt.year, "YIL": lambda x: pd.to_datetime(x).dt.year,
        "MONTH": lambda x: pd.to_datetime(x).dt.month, "AY": lambda x: pd.to_datetime(x).dt.month,
        "DAY": lambda x: pd.to_datetime(x).dt.day, "GUN": lambda x: pd.to_datetime(x).dt.day,
    }


def evaluate_formula(df: pd.DataFrame, expr: str) -> pd.Series:
    """Excel benzeri güvenli formül. Sütunlar [Sütun Adı] ile çağrılır. Örn: [Adet]*[Birim Fiyat]*1.2
    Kod çalıştırılmaz; yalnızca beyaz listedeki aritmetik/mantık düğümleri değerlendirilir."""
    expr = expr.strip().lstrip("=").strip()
    if not expr:
        raise TransformError("Formül boş.")
    if len(expr) > 1000:
        raise TransformError("Formül çok uzun.")
    refs: dict[str, str] = {}

    def sub_ref(m):
        name = m.group(1)
        if name not in df.columns:
            cand = [c for c in df.columns if tr_lower(str(c)) == tr_lower(name)]
            if not cand:
                raise TransformError(f"Formülde bilinmeyen sütun: [{name}]")
            name = cand[0]
        key = f"__c{len(refs)}"
        refs[key] = name
        return key

    expr2 = re.sub(r"\[([^\]]+)\]", sub_ref, expr)
    expr2 = expr2.replace("^", "**").replace("<>", "!=")
    expr2 = re.sub(r"(?<![<>!=])=(?!=)", "==", expr2)
    expr2 = re.sub(r"\bAND\b|\bVE\b", " and ", expr2, flags=re.I)
    expr2 = re.sub(r"\bOR\b|\bVEYA\b", " or ", expr2, flags=re.I)
    try:
        tree = ast.parse(expr2, mode="eval")
    except SyntaxError:
        raise TransformError("Formül sözdizimi hatalı.")
    funcs = _func_table(df.index)

    def num_col(name: str) -> pd.Series:
        s = df[name]
        if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_datetime64_any_dtype(s) or pd.api.types.is_bool_dtype(s):
            return s
        n, ratio = parse_numbers(s)
        return n if ratio >= 0.9 else s

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float, str, bool)):
                return node.value
            raise TransformError("Desteklenmeyen sabit.")
        if isinstance(node, ast.Name):
            if node.id in refs:
                return num_col(refs[node.id])
            if node.id.upper() == "PI":
                return float(np.pi)
            raise TransformError(f"Bilinmeyen ad: {node.id} (sütunları [Sütun Adı] biçiminde yazın)")
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            l, r = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Add) and (isinstance(l, str) or (isinstance(l, pd.Series) and is_text_dtype(l))):
                return _as_series(l, df.index).astype(str) + _as_series(r, df.index).astype(str)
            return _BINOPS[type(node.op)](l, r)
        if isinstance(node, ast.UnaryOp):
            v = ev(node.operand)
            if isinstance(node.op, ast.USub):
                return -v
            if isinstance(node.op, ast.UAdd):
                return v
            if isinstance(node.op, ast.Not):
                return ~_as_series(v, df.index).astype(bool)
        if isinstance(node, ast.Compare):
            left = ev(node.left)
            result = None
            for op, comp in zip(node.ops, node.comparators):
                if type(op) not in _CMPOPS:
                    raise TransformError("Desteklenmeyen karşılaştırma.")
                right = ev(comp)
                part = _CMPOPS[type(op)](left, right)
                result = part if result is None else (result & part)
                left = right
            return result
        if isinstance(node, ast.BoolOp):
            vals = [_as_series(ev(v), df.index).astype(bool) for v in node.values]
            out = vals[0]
            for v in vals[1:]:
                out = (out & v) if isinstance(node.op, ast.And) else (out | v)
            return out
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            fn = funcs.get(node.func.id.upper())
            if fn is None:
                raise TransformError(f"Desteklenmeyen fonksiyon: {node.func.id}")
            return fn(*[ev(a) for a in node.args])
        raise TransformError(f"Formülde izin verilmeyen öğe: {type(node).__name__}")

    try:
        res = ev(tree)
    except TransformError:
        raise
    except Exception as e:
        raise TransformError(f"Formül hesaplanamadı: {type(e).__name__}: {str(e)[:120]}")
    res = _as_series(res, df.index)
    if pd.api.types.is_float_dtype(res):
        res = res.replace([np.inf, -np.inf], np.nan)
    return res


def add_column(df: pd.DataFrame, name: str, formula: str | None = None, constant=None) -> pd.DataFrame:
    if not name.strip():
        raise TransformError("Yeni sütun adı boş olamaz.")
    if name in df.columns:
        raise TransformError(f"'{name}' adlı sütun zaten var.")
    out = df.copy()
    out[name] = evaluate_formula(df, formula) if formula else constant
    return out


# ------------------------------------------------------------------ filtre / sırala / grupla / pivot
FILTER_OPS = ["=", "≠", ">", "≥", "<", "≤", "içerir", "içermez", "ile başlar", "ile biter", "boş", "dolu", "listede"]


def filter_dataframe(df: pd.DataFrame, conditions: list[dict], logic: str = "VE") -> pd.DataFrame:
    """conditions: [{'column','op','value'}]"""
    if not conditions:
        return df
    masks = []
    for cnd in conditions:
        col, op, val = cnd["column"], cnd["op"], cnd.get("value")
        if col not in df.columns:
            raise TransformError(f"Sütun bulunamadı: {col}")
        s = df[col]
        if op in ("boş", "dolu"):
            m = s.isna() | (is_text_dtype(s) & (s.astype(str).str.strip() == "") & s.notna())
            masks.append(m if op == "boş" else ~m)
            continue
        if op in ("içerir", "içermez", "ile başlar", "ile biter", "listede"):
            st = s.astype(str).str.lower()
            v = str(val).lower()
            if op == "içerir":
                m = st.str.contains(re.escape(v), na=False)
            elif op == "içermez":
                m = ~st.str.contains(re.escape(v), na=False)
            elif op == "ile başlar":
                m = st.str.startswith(v, na=False)
            elif op == "ile biter":
                m = st.str.endswith(v, na=False)
            else:
                items = [x.strip().lower() for x in str(val).split(",")]
                m = st.isin(items)
            masks.append(m)
            continue
        if pd.api.types.is_datetime64_any_dtype(s):
            try:
                val = pd.to_datetime(val, dayfirst=True)
            except Exception:
                raise TransformError(f"'{col}' için geçerli bir tarih girin.")
        elif pd.api.types.is_numeric_dtype(s):
            try:
                val = float(str(val).replace(",", "."))
            except Exception:
                raise TransformError(f"'{col}' için sayısal bir değer girin.")
        else:
            val = str(val)
            s = s.astype(str)
        ops = {"=": operator.eq, "≠": operator.ne, ">": operator.gt, "≥": operator.ge, "<": operator.lt, "≤": operator.le}
        if op not in ops:
            raise TransformError(f"Desteklenmeyen işleç: {op}")
        masks.append(ops[op](s, val).fillna(False) if hasattr(ops[op](s, val), "fillna") else ops[op](s, val))
    final = masks[0]
    for m in masks[1:]:
        final = (final & m) if logic == "VE" else (final | m)
    out = df[final]
    out.attrs = dict(df.attrs)
    return out


def sort_dataframe(df: pd.DataFrame, by: list[str], ascending: list[bool] | bool = True) -> pd.DataFrame:
    if not by:
        raise TransformError("Sıralama için en az bir sütun seçin.")
    out = df.sort_values(by=by, ascending=ascending, kind="mergesort", na_position="last")
    out.attrs = dict(df.attrs)
    return out


AGG_FUNCS = {"Toplam": "sum", "Ortalama": "mean", "Medyan": "median", "Adet": "count", "Min": "min",
             "Maks": "max", "Benzersiz": "nunique", "Std": "std"}


def group_dataframe(df: pd.DataFrame, by: list[str], aggs: dict[str, str]) -> pd.DataFrame:
    if not by:
        raise TransformError("Gruplama için en az bir sütun seçin.")
    if not aggs:
        raise TransformError("En az bir özet (sütun + işlev) seçin.")
    spec = {}
    for col, fn in aggs.items():
        fname = AGG_FUNCS.get(fn, fn)
        spec[f"{col} ({fn})"] = pd.NamedAgg(column=col, aggfunc=fname)
    return df.groupby(by, dropna=False).agg(**spec).reset_index()


def pivot_table(df: pd.DataFrame, index: list[str], columns: list[str] | None, values: str, aggfunc: str = "Toplam") -> pd.DataFrame:
    if not index:
        raise TransformError("Pivot için satır (index) sütunu seçin.")
    f = AGG_FUNCS.get(aggfunc, aggfunc)
    if f != "count" and f != "nunique" and not pd.api.types.is_numeric_dtype(df[values]):
        raise TransformError(f"'{values}' sayısal değil; '{aggfunc}' hesaplanamaz.")
    pt = pd.pivot_table(df, index=index, columns=columns or None, values=values, aggfunc=f, margins=True,
                        margins_name="Genel Toplam" if f in ("sum", "count") else "Tümü", dropna=False)
    if isinstance(pt.columns, pd.MultiIndex):
        pt.columns = [" | ".join(map(str, c)) for c in pt.columns]
    return pt.reset_index()


# ------------------------------------------------------------------ birleştirme
def merge_sheets(frames: dict[str, pd.DataFrame], source_col: str | None = "Kaynak") -> tuple[pd.DataFrame, dict]:
    """Sayfaları/dosyaları alt alta birleştirir. Sütunlar ad (harf/boşluk duyarsız) eşleşmesiyle hizalanır."""
    if len(frames) < 2:
        raise TransformError("Birleştirmek için en az 2 tablo gerekir.")
    canon: dict[str, str] = {}
    parts, report = [], {"ortak": [], "tek": {}}
    for name, f in frames.items():
        f2 = f.copy()
        ren = {}
        for c in f2.columns:
            key = re.sub(r"\s+", " ", tr_lower(str(c))).strip()
            canon.setdefault(key, str(c))
            ren[c] = canon[key]
        f2 = f2.rename(columns=ren)
        f2 = f2.loc[:, ~f2.columns.duplicated()]
        if source_col:
            f2[source_col] = name
        parts.append(f2)
    all_cols = [set(p.columns) - {source_col} for p in parts]
    common = set.intersection(*all_cols)
    report["ortak"] = sorted(common)
    for (name, _f), cols in zip(frames.items(), all_cols):
        report["tek"][name] = sorted(cols - common)
    out = pd.concat(parts, ignore_index=True, sort=False)
    if source_col:
        cols = [c for c in out.columns if c != source_col] + [source_col]
        out = out[cols]
    return out, report


# ------------------------------------------------------------------ SQL (DuckDB)
def run_sql(df: pd.DataFrame, sql: str, table_name: str = "tablo", max_rows: int = 1_000_000) -> pd.DataFrame:
    """Yalnızca SELECT/WITH sorgularına izin verir; dosya ve ağ erişimi kapatılır."""
    import duckdb
    s = sql.strip().rstrip(";")
    if not re.match(r"(?is)^\s*(select|with)\b", s) or ";" in s:
        raise TransformError("Yalnızca tek bir SELECT/WITH sorgusuna izin verilir.")
    if re.search(r"(?i)\b(read_csv|read_parquet|read_json|copy|attach|install|load|pragma|export|import|glob)\b", s):
        raise TransformError("Bu SQL işlevleri güvenlik nedeniyle engellendi.")
    con = duckdb.connect(":memory:")
    try:
        con.register(table_name, df)
        con.execute("SET enable_external_access=false")
        try:
            return con.execute(f"SELECT * FROM ({s}) LIMIT {int(max_rows)}").df()
        except Exception as e:
            raise TransformError(f"SQL hatası: {str(e)[:200]}")
    finally:
        con.close()


# ------------------------------------------------------------------ başlık düzeltme
def promote_row_to_header(df: pd.DataFrame, row_pos: int = 0) -> pd.DataFrame:
    """Belirtilen satırı (0 tabanlı konum) başlık yapar; o satıra kadar olan satırlar tablodan çıkar."""
    if not 0 <= row_pos < len(df):
        raise TransformError("Geçersiz satır numarası.")
    names = [str(v).strip() if pd.notna(v) and str(v).strip() else f"Sutun_{i + 1}" for i, v in enumerate(df.iloc[row_pos])]
    out = df.iloc[row_pos + 1:].reset_index(drop=True).copy()
    out.columns = make_unique(names)
    return out.infer_objects()


def demote_header_to_row(df: pd.DataFrame) -> pd.DataFrame:
    """Mevcut başlıkları ilk veri satırı yapar ve Sutun_n adları verir."""
    top = pd.DataFrame([list(df.columns)], columns=df.columns)
    out = pd.concat([top.astype(object), df.astype(object)], ignore_index=True)
    out.columns = [f"Sutun_{i + 1}" for i in range(df.shape[1])]
    return out.infer_objects()
