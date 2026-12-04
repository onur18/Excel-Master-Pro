"""Otomatik Hata Dedektörü Modülü (Phase 2).

13 temel veri kalitesi ve iş kuralı hata sınıfını tespit eder, önem derecesine
(Kritik / Yüksek / Orta / Düşük) göre sınıflandırır, düzeltme öncesi-sonrası
karşılaştırma üretir ve kullanıcı onayı kurallarına uyarak güvenli düzeltme uygular.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

import config
from core.anomaly_detector import iqr_bounds, iqr_outlier_mask
from core.cleaning_engine import (
    CleaningEngine,
    CleaningResult,
    MISSING_TOKENS,
    Suggestion,
    apply_operation,
    build_exact_mapping,
    build_fuzzy_mapping,
    infer_dayfirst,
    _clean_series,
)
from core.column_detector import (
    ColumnType,
    detect_all,
    find_bad_column_names,
    infer_column_names,
    is_placeholder_column_name,
)
from utils.helpers import (
    ascii_fold,
    duplicated_mask,
    fmt_num,
    is_text_dtype,
    normalize_column_name,
    parse_dates,
    parse_numbers,
    tr_lower,
)
from utils.validators import email_mask, normalize_phone_value, phone_mask

SEVERITY_RANK = {"Kritik": 0, "Yüksek": 1, "Orta": 2, "Düşük": 3}

_MANDATORY_CRITICAL_RE = re.compile(
    r"(?i)(^|[\s_])(id|no|kod|code|sipariş\s*no|siparis\s*no|fatura\s*no|tc|kimlik|tarih|date|toplam|tutar|fiyat|price|amount)($|[\s_])"
)
_MANDATORY_HIGH_RE = re.compile(
    r"(?i)(müşteri|musteri|customer|ad\s*soyad|isim|ürün|urun|product|kategori|category|e-?posta|email)"
)
_STOCK_RE = re.compile(r"(?i)(stok|stock|envanter|inventory|mevcut|bakiye\s*adet|adet|miktar|quantity|qty)")
_PRICE_RE = re.compile(r"(?i)(fiyat|price|birim\s*fiyat|unit\s*price|tutar|amount|ücret|ucret|maaş|maas|salary|bedel|toplam|total|ciro)")
_DATE_COL_RE = re.compile(r"(?i)(tarih|date|zaman|time|doğum|dogum|vade|başlangıç|baslangic|bitiş|bitis)")
_EMAIL_COL_RE = re.compile(r"(?i)(e-?posta|email|e_mail|mail)")
_PHONE_COL_RE = re.compile(r"(?i)(telefon|tel|phone|gsm|cep|mobil)")
_CUSTOMER_KEY_RE = re.compile(r"(?i)(müşteri\s*no|musteri\s*no|customer\s*id|tc|kimlik|vergi\s*no)")
_CUSTOMER_NAME_RE = re.compile(r"(?i)^(müşteri|musteri|müşteri\s*adı|musteri\s*adi|customer|customer\s*name|ad\s*soyad|isim|cari|cari\s*adı)$")
_ORDER_ID_RE = re.compile(r"(?i)(sipariş\s*no|siparis\s*no|order\s*id|order\s*no|fatura\s*no|işlem\s*no|islem\s*no)")
_QTY_ONLY_RE = re.compile(r"(?i)^(adet|miktar|quantity|qty|satış\s*adedi|satis\s*adedi)$")
_UNIT_PRICE_RE = re.compile(r"(?i)^(birim\s*fiyat|birim_fiyat|fiyat|unit\s*price|price)$")
_TOTAL_ONLY_RE = re.compile(r"(?i)^(toplam|toplam\s*tutar|toplam_tutar|tutar|total|total\s*amount|amount)$")
_DISCOUNT_RE = re.compile(r"(?i)(indirim|iskonto|discount|kdv|vergi|tax)")


@dataclass
class DetectedError:
    id: str
    error_type: str                 # 13 hata türünden biri
    column: str                     # İlgili sütun adı (veya çoklu sütun)
    affected_count: int             # Etkilenen kayıt/öğe sayısı
    severity: str                   # "Kritik" | "Yüksek" | "Orta" | "Düşük"
    suggested_fix: str              # Önerilen çözüm açıklaması
    confidence: int                 # 0 - 100 otomatik düzeltme güven puanı
    examples: list[dict] = field(default_factory=list)   # [{"satır": 4, "mevcut": "...", "önerilen": "..."}]
    row_indices: list[int] = field(default_factory=list) # 0-tabanlı satır indeksleri
    detail: str = ""
    fix_op: str | None = None
    fix_column: str | None = None
    fix_params: dict = field(default_factory=dict)
    destructive: bool = False


@dataclass
class ErrorReport:
    errors: list[DetectedError] = field(default_factory=list)

    @property
    def total_groups(self) -> int:
        return len(self.errors)

    @property
    def total_affected(self) -> int:
        return int(sum(e.affected_count for e in self.errors))

    @property
    def severity_counts(self) -> dict[str, int]:
        counts = {"Kritik": 0, "Yüksek": 0, "Orta": 0, "Düşük": 0}
        for e in self.errors:
            counts[e.severity] = counts.get(e.severity, 0) + 1
        return counts

    @property
    def critical_or_high_count(self) -> int:
        return sum(1 for e in self.errors if e.severity in ("Kritik", "Yüksek"))

    def to_dataframe(self) -> pd.DataFrame:
        if not self.errors:
            return pd.DataFrame(columns=[
                "Önem", "Hata Türü", "İlgili Sütun", "Etkilenen Kayıt",
                "Hata Örnekleri", "Önerilen Çözüm", "Güven Puanı (%)",
            ])
        rows = []
        for e in self.errors:
            ex_str = " | ".join(
                f"Satır {x['satır']}: {x['mevcut']} → {x['önerilen']}" if x.get("önerilen") is not None
                else f"Satır {x['satır']}: {x['mevcut']}"
                for x in e.examples[:3]
            )
            rows.append({
                "Önem": e.severity,
                "Hata Türü": e.error_type,
                "İlgili Sütun": e.column,
                "Etkilenen Kayıt": e.affected_count,
                "Hata Örnekleri": ex_str,
                "Önerilen Çözüm": e.suggested_fix,
                "Güven Puanı (%)": f"%{e.confidence}",
            })
        return pd.DataFrame(rows)


def _date_format_bucket(val: str) -> str:
    s = val.strip()
    if re.match(r"^\d{4}-\d{1,2}-\d{1,2}", s):
        return "YYYY-AA-GG"
    if re.match(r"^\d{1,2}\.\d{1,2}\.\d{2,4}", s):
        return "GG.AA.YYYY"
    if re.match(r"^\d{1,2}/\d{1,2}/\d{2,4}", s):
        return "GG/AA/YYYY"
    if re.match(r"^\d{1,2}-\d{1,2}-\d{2,4}", s):
        return "GG-AA-YYYY"
    if re.search(r"[A-Za-zÇĞİÖŞÜçğıöşü]{3,}", s):
        return "Metin Aylı"
    return "Diğer"


def _make_examples(indices: np.ndarray | list[int], before_fn, after_fn, limit: int = 4) -> list[dict]:
    out = []
    for idx in list(indices)[:limit]:
        i = int(idx)
        out.append({
            "satır": i + 2,
            "mevcut": str(before_fn(i))[:60],
            "önerilen": str(after_fn(i))[:60],
        })
    return out


def detect_errors(df: pd.DataFrame, types: dict[str, ColumnType] | None = None) -> ErrorReport:
    """Veri setindeki tüm hataları tarar ve önem derecesine göre sıralı ErrorReport döndürür."""
    if df is None or len(df) == 0 or df.shape[1] == 0:
        return ErrorReport([])

    types = types or detect_all(df)
    errors: list[DetectedError] = []
    seq = 0

    def push(
        error_type: str,
        column: str,
        affected_count: int,
        severity: str,
        suggested_fix: str,
        confidence: int,
        examples: list[dict],
        row_indices: list[int] | np.ndarray,
        detail: str = "",
        fix_op: str | None = None,
        fix_column: str | None = None,
        fix_params: dict | None = None,
        destructive: bool = False,
    ) -> None:
        nonlocal seq
        if affected_count <= 0:
            return
        seq += 1
        r_idx = [int(x) for x in list(row_indices)[:5000]]
        errors.append(DetectedError(
            id=f"err_{seq}",
            error_type=error_type,
            column=str(column),
            affected_count=int(affected_count),
            severity=severity,
            suggested_fix=suggested_fix,
            confidence=int(np.clip(confidence, 0, 100)),
            examples=examples,
            row_indices=r_idx,
            detail=detail,
            fix_op=fix_op,
            fix_column=fix_column,
            fix_params=fix_params or {},
            destructive=destructive,
        ))

    n_rows = len(df)
    inferred_guesses = {g.column: g for g in infer_column_names(df, types)}

    # ------------------------------------------------- 11. Bozuk sütun isimleri
    bad_cols = find_bad_column_names(df)
    if bad_cols:
        col_mapping = {}
        ex_list = []
        has_unknown = False
        low_conf = False
        for b in bad_cols:
            orig_c = b["column"]
            g = inferred_guesses.get(str(orig_c))
            if g and g.suggested_name and g.status == "auto_ready":
                target = g.suggested_name
            else:
                if g and g.status == "unknown":
                    has_unknown = True
                elif g and g.status == "needs_confirmation":
                    low_conf = True
                target = b["suggestion"]
            col_mapping[orig_c] = target
            if len(ex_list) < 4:
                note = target if target != str(orig_c) else (
                    f"{g.suggested_name} (? onay gerekli)" if (g and g.suggested_name) else f"{orig_c} (başlık bilinmiyor)"
                )
                ex_list.append({"satır": 1, "mevcut": str(orig_c), "önerilen": note})
        conf_score = 60 if (has_unknown or low_conf) else 92
        fix_msg = (
            "Bozuk karakterleri/boşlukları temizle ve yüksek güvenli içerik tahminlerini uygula "
            "(bilinmeyen başlıklarda geçici ad korunur)."
        )
        push(
            "Bozuk sütun isimleri",
            ", ".join(str(b["column"]) for b in bad_cols[:4]) + ("..." if len(bad_cols) > 4 else ""),
            len(bad_cols),
            "Orta" if any("anlamsız/otomatik ad" in b["problems"] for b in bad_cols) else "Düşük",
            fix_msg,
            conf_score,
            ex_list,
            [],
            detail="; ".join(f"{b['column']}: {', '.join(b['problems'])}" for b in bad_cols[:6]),
            fix_op="fix_column_names",
            fix_column=None,
            fix_params={"mapping": col_mapping},
            destructive=False,
        )

    # ------------------------------------------------- Sütun bazlı kontroller
    for col in df.columns:
        col_s = str(col)
        t = types[col]
        s = df[col]
        if t.kind == "empty":
            push(
                "Eksik zorunlu alanlar",
                col_s,
                n_rows,
                "Orta",
                f"Tamamen boş '{col_s}' sütununu onayınızla kaldırın veya veri kaynağını kontrol edin.",
                95,
                [{"satır": 2, "mevcut": "(Boş)", "önerilen": "Sütunu kaldır"}],
                list(range(min(n_rows, 200))),
                detail="Sütundaki tüm hücreler boş.",
                fix_op="remove_empty_columns",
                fix_column=col,
                destructive=True,
            )
            continue

        # Boş / eksik maskesi (#N/A vb. dahil)
        if is_text_dtype(s) or s.dtype == object:
            stripped = s.astype(object).where(s.notna(), "").astype(str).str.strip()
            miss_tok_mask = s.notna() & stripped.str.lower().isin(MISSING_TOKENS)
            empty_mask = s.isna() | (stripped == "") | miss_tok_mask
        else:
            miss_tok_mask = pd.Series(False, index=df.index)
            empty_mask = s.isna()
        nonempty = ~empty_mask

        # --- 1. Yanlış tarih formatları
        is_date_col = (t.kind == "date") or (bool(_DATE_COL_RE.search(col_s)) and not pd.api.types.is_numeric_dtype(s))
        if is_date_col and not pd.api.types.is_datetime64_any_dtype(s):
            dayfirst, ambig = infer_dayfirst(s) if not pd.api.types.is_numeric_dtype(s) else (True, False)
            parsed_dt, _ = parse_dates(s.where(~miss_tok_mask, np.nan), dayfirst=dayfirst)
            bad_dt_mask = nonempty & parsed_dt.isna()
            if bad_dt_mask.any():
                idx = np.flatnonzero(bad_dt_mask.to_numpy())
                ex = _make_examples(idx, lambda i: s.iloc[i], lambda _i: "Boş / Geçerli Tarih")
                push(
                    "Yanlış tarih formatları",
                    col_s,
                    int(bad_dt_mask.sum()),
                    "Kritik" if _MANDATORY_CRITICAL_RE.search(col_s) else "Yüksek",
                    f"'{col_s}' sütunundaki geçersiz tarih ifadelerini düzeltin veya standart GG.AA.YYYY biçimine dönüştürün.",
                    72,
                    ex,
                    idx,
                    detail="Tarihe dönüştürülemeyen metin/hatalı gün-ay değerleri bulundu.",
                    fix_op="convert_date",
                    fix_column=col,
                    fix_params={"dayfirst": dayfirst, "excel_serial": bool(t.details.get("excel_serial"))},
                    destructive=True,
                )
            # Karışık tarih formatları (ör. 2024-02-01 ve 01.02.2024 aynı sütunda)
            valid_dt_mask = nonempty & parsed_dt.notna()
            if valid_dt_mask.sum() >= 2:
                buckets = s[valid_dt_mask].astype(str).map(_date_format_bucket)
                if buckets.nunique() >= 2:
                    dom_fmt = "GG.AA.YYYY"
                    non_std = valid_dt_mask & (s.astype(str).map(_date_format_bucket) != dom_fmt)
                    target_idx = np.flatnonzero((non_std if non_std.any() else valid_dt_mask).to_numpy())
                    ex = _make_examples(
                        target_idx,
                        lambda i: s.iloc[i],
                        lambda i: parsed_dt.iloc[i].strftime("%d.%m.%Y") if pd.notna(parsed_dt.iloc[i]) else "Boş",
                    )
                    push(
                        "Yanlış tarih formatları",
                        col_s,
                        int(non_std.sum() or valid_dt_mask.sum()),
                        "Orta",
                        f"Karışık tarih yazımlarını ({', '.join(buckets.unique()[:3])}) tek standart GG.AA.YYYY biçiminde birleştir.",
                        93 if not ambig else 82,
                        ex,
                        target_idx,
                        detail=f"Aynı sütunda {buckets.nunique()} farklı tarih yazım biçimi tespit edildi.",
                        fix_op="convert_date",
                        fix_column=col,
                        fix_params={"dayfirst": dayfirst, "excel_serial": bool(t.details.get("excel_serial"))},
                        destructive=bool(bad_dt_mask.any()),
                    )

        # --- 2. Hatalı e-posta adresleri
        is_email_col = (t.kind == "email") or bool(_EMAIL_COL_RE.search(col_s))
        if is_email_col and (is_text_dtype(s) or s.dtype == object):
            cleaned_em = _clean_series(s).astype(object).map(lambda v: v.lower() if isinstance(v, str) else v)
            bad_em = nonempty & ~email_mask(cleaned_em)
            case_em = nonempty & email_mask(cleaned_em) & (s.astype(str) != cleaned_em.astype(str))
            if bad_em.any():
                idx = np.flatnonzero(bad_em.to_numpy())
                ex = _make_examples(idx, lambda i: s.iloc[i], lambda _i: "(Boşalt / Düzelt)")
                push(
                    "Hatalı e-posta adresleri",
                    col_s,
                    int(bad_em.sum()),
                    "Yüksek",
                    "Geçersiz e-posta adreslerini düzeltin veya onay vererek boşaltıp karantinaya alın.",
                    65,
                    ex,
                    idx,
                    detail="RFC e-posta söz dizimine uymayan (@ veya alan adı eksik) kayıtlar.",
                    fix_op="invalid_to_blank",
                    fix_column=col,
                    fix_params={"kind": "email"},
                    destructive=True,
                )
            if case_em.any():
                idx = np.flatnonzero(case_em.to_numpy())
                ex = _make_examples(idx, lambda i: s.iloc[i], lambda i: cleaned_em.iloc[i])
                push(
                    "Hatalı e-posta adresleri",
                    col_s,
                    int(case_em.sum()),
                    "Düşük",
                    "E-posta adreslerindeki büyük harf ve boşlukları standart küçük harfe dönüştür.",
                    96,
                    ex,
                    idx,
                    detail="Büyük harf veya kenar boşluğu içeren geçerli e-posta adresleri.",
                    fix_op="normalize_email",
                    fix_column=col,
                    destructive=False,
                )

        # --- 3. Geçersiz telefon numaraları
        is_phone_col = (t.kind == "phone") or bool(_PHONE_COL_RE.search(col_s))
        if is_phone_col:
            norm_ph = s.map(lambda v: normalize_phone_value(v) if pd.notna(v) else None)
            bad_ph = nonempty & norm_ph.isna()
            unstd_ph = nonempty & norm_ph.notna() & (s.astype(str).str.strip() != norm_ph.astype(str))
            if bad_ph.any():
                idx = np.flatnonzero(bad_ph.to_numpy())
                ex = _make_examples(idx, lambda i: s.iloc[i], lambda _i: "(Geçersiz — Boşalt)")
                push(
                    "Geçersiz telefon numaraları",
                    col_s,
                    int(bad_ph.sum()),
                    "Yüksek",
                    "Eksik haneli veya geçersiz telefon numaralarını inceleyin ya da onayınızla boşaltın.",
                    60,
                    ex,
                    idx,
                    detail="10 haneli Türkiye telefon biçimine dönüştürülemeyen değerler.",
                    fix_op="invalid_to_blank",
                    fix_column=col,
                    fix_params={"kind": "phone"},
                    destructive=True,
                )
            if unstd_ph.any():
                idx = np.flatnonzero(unstd_ph.to_numpy())
                ex = _make_examples(idx, lambda i: s.iloc[i], lambda i: norm_ph.iloc[i])
                push(
                    "Geçersiz telefon numaraları",
                    col_s,
                    int(unstd_ph.sum()),
                    "Orta",
                    "Telefon numaralarını '+90 5XX XXX XX XX' kurumsal biçimine standartlaştır.",
                    94,
                    ex,
                    idx,
                    detail="Farklı ayraç/ülke kodu ile yazılmış telefon numaraları.",
                    fix_op="standardize_phone",
                    fix_column=col,
                    destructive=False,
                )

        # Sayısal değer dizisi (gerekirse parse ederek)
        num_vals = None
        if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            num_vals = s.astype(float)
        elif t.kind in ("numeric", "integer", "currency", "percent", "mixed") or _STOCK_RE.search(col_s) or _PRICE_RE.search(col_s):
            parsed_n, r_n = parse_numbers(s.where(~miss_tok_mask, np.nan))
            if r_n >= 0.4:
                num_vals = parsed_n

        # --- 5. Negatif stok miktarları
        if num_vals is not None and _STOCK_RE.search(col_s) and not _PRICE_RE.search(col_s):
            neg_stock = (num_vals < 0).fillna(False)
            if neg_stock.any():
                idx = np.flatnonzero(neg_stock.to_numpy())
                is_pure_stock = bool(re.search(r"(?i)stok|stock|envanter|inventory|mevcut", col_s))
                ex = _make_examples(idx, lambda i: s.iloc[i], lambda i: abs(float(num_vals.iloc[i])))
                push(
                    "Negatif stok miktarları",
                    col_s,
                    int(neg_stock.sum()),
                    "Kritik" if is_pure_stock else "Yüksek",
                    f"'{col_s}' sütunundaki negatif miktarları işaret hatasıysa mutlak değere çevirin veya boşaltın (onay gerekir).",
                    75,
                    ex,
                    idx,
                    detail="Stok/miktar alanında 0'dan küçük değer olamaz.",
                    fix_op="fix_nonpositive",
                    fix_column=col,
                    fix_params={"allow_zero": True, "action": "abs"},
                    destructive=True,
                )

        # --- 6. Beklenmeyen fiyat değerleri
        if num_vals is not None and _PRICE_RE.search(col_s):
            bad_price = (num_vals <= 0).fillna(False)
            if bad_price.any():
                idx = np.flatnonzero(bad_price.to_numpy())
                has_neg = bool((num_vals < 0).any())
                ex = _make_examples(idx, lambda i: s.iloc[i], lambda _i: "Boş (Karantina)")
                push(
                    "Beklenmeyen fiyat değerleri",
                    col_s,
                    int(bad_price.sum()),
                    "Kritik" if has_neg else "Yüksek",
                    f"'{col_s}' sütunundaki sıfır veya negatif fiyat/tutar değerlerini inceleyip onayınızla temizleyin.",
                    78,
                    ex,
                    idx,
                    detail="Fiyat/tutar alanında sıfır veya negatif değer tespit edildi.",
                    fix_op="fix_nonpositive",
                    fix_column=col,
                    fix_params={"allow_zero": False, "action": "nan"},
                    destructive=True,
                )
            else:
                pos_vals = num_vals[num_vals > 0].dropna()
                if len(pos_vals) >= 10:
                    med = float(pos_vals.median())
                    if med > 0:
                        spike = (num_vals > med * 25).fillna(False)
                        if spike.any():
                            idx = np.flatnonzero(spike.to_numpy())
                            b_iqr = iqr_bounds(pos_vals)
                            hi_b = b_iqr[1] if b_iqr else med * 10
                            ex = _make_examples(idx, lambda i: fmt_num(num_vals.iloc[i]), lambda _i: f"≤ {fmt_num(hi_b)}")
                            push(
                                "Beklenmeyen fiyat değerleri",
                                col_s,
                                int(spike.sum()),
                                "Orta",
                                f"Medyanın ({fmt_num(med)}) 25 katını aşan olağan dışı fiyatları kontrol edin.",
                                58,
                                ex,
                                idx,
                                detail="Birim/ondalık kayması kaynaklı olabilecek aşırı yüksek fiyat.",
                                fix_op="clip_outliers" if pd.api.types.is_numeric_dtype(s) else None,
                                fix_column=col,
                                destructive=True,
                            )

        # --- 7. Eksik zorunlu alanlar
        miss_n = int(empty_mask.sum())
        if miss_n > 0:
            is_crit = bool(_MANDATORY_CRITICAL_RE.search(col_s)) or t.kind == "id"
            is_high = bool(_MANDATORY_HIGH_RE.search(col_s))
            miss_pct = miss_n / n_rows * 100
            if is_crit or is_high or miss_pct >= 5.0:
                sev = "Kritik" if (is_crit and miss_pct >= 2) else "Yüksek" if (is_crit or is_high or miss_pct >= 25) else "Orta"
                idx = np.flatnonzero(empty_mask.to_numpy())
                if t.kind in ("numeric", "integer", "currency", "percent") or t.convertible_to == "numeric":
                    nv = num_vals if num_vals is not None else parse_numbers(s)[0]
                    fill_v = float(nv.median()) if nv.notna().any() else 0.0
                    fill_lbl = f"Medyan ({fmt_num(fill_v)})"
                    f_op, f_params = "fill_missing", {"method": "median"}
                    conf = 78 if not is_crit else 62
                elif t.kind in ("category", "boolean") and s.dropna().nunique() > 0:
                    mode_v = str(s.dropna().mode().iloc[0])
                    fill_lbl = f"Mod ('{mode_v}')"
                    f_op, f_params = "fill_missing", {"method": "mode"}
                    conf = 70
                else:
                    fill_lbl = "'Bilinmiyor'"
                    f_op, f_params = ("normalize_missing", {}) if (is_crit and t.kind in ("id", "date")) else ("fill_missing", {"method": "constant", "value": "Bilinmiyor"})
                    conf = 55
                ex = _make_examples(idx, lambda i: s.iloc[i] if pd.notna(s.iloc[i]) else "(Boş)", lambda _i: fill_lbl)
                push(
                    "Eksik zorunlu alanlar",
                    col_s,
                    miss_n,
                    sev,
                    f"'{col_s}' alanında %{miss_pct:.1f} eksik veri var ({miss_n} kayıt); {fill_lbl} ile doldurun veya kaynak kaydı tamamlayın.",
                    conf,
                    ex,
                    idx,
                    detail=f"Eksik oran: %{miss_pct:.1f}.",
                    fix_op=f_op,
                    fix_column=col,
                    fix_params=f_params,
                    destructive=False,
                )

        # --- 8. Tutarsız kategoriler
        if t.kind == "category" and (is_text_dtype(s) or s.dtype == object):
            cl = _clean_series(s)
            exact_mp = build_exact_mapping(cl)
            diff_mp = {k: v for k, v in exact_mp.items() if k != v}
            if diff_mp:
                cat_mask = cl.map(lambda v: isinstance(v, str) and v in diff_mp)
                # Ayrıca kenar boşluğu farkı olup aynı kategoriye düşenleri de ekle
                raw_diff = s.notna() & (s.astype(str) != cl.map(lambda v: exact_mp.get(v, v) if isinstance(v, str) else v).astype(str)) & cat_mask
                use_mask = raw_diff if raw_diff.any() else cat_mask
                idx = np.flatnonzero(use_mask.to_numpy())
                ex = _make_examples(idx, lambda i: repr(str(s.iloc[i])).strip("'"), lambda i: exact_mp.get(cl.iloc[i], cl.iloc[i]))
                push(
                    "Tutarsız kategoriler",
                    col_s,
                    int(use_mask.sum()),
                    "Orta",
                    f"Büyük/küçük harf, Türkçe karakter ve boşluk farkıyla ayrılan {len(diff_mp)} kategori yazımını birleştir.",
                    93,
                    ex,
                    idx,
                    detail=", ".join(f"'{a}' → '{b}'" for a, b in list(diff_mp.items())[:4]),
                    fix_op="unify_categories",
                    fix_column=col,
                    fix_params={"mapping": exact_mp},
                    destructive=False,
                )
            fuzzy_mp = build_fuzzy_mapping(cl)
            if fuzzy_mp:
                fz_mask = cl.map(lambda v: isinstance(v, str) and v in fuzzy_mp)
                idx = np.flatnonzero(fz_mask.to_numpy())
                ex = _make_examples(idx, lambda i: s.iloc[i], lambda i: fuzzy_mp.get(cl.iloc[i], cl.iloc[i]))
                push(
                    "Tutarsız kategoriler",
                    col_s,
                    int(fz_mask.sum()),
                    "Düşük",
                    "Yazım hatası olabilecek nadir kategori adlarını standart kategoriyle birleştirin (onay önerilir).",
                    68,
                    ex,
                    idx,
                    detail=", ".join(f"'{a}' → '{b}'" for a, b in list(fuzzy_mp.items())[:4]),
                    fix_op="unify_categories",
                    fix_column=col,
                    fix_params={"mapping": {**exact_mp, **fuzzy_mp}},
                    destructive=False,
                )

        # --- 9. Sayısal sütunlarda metin değerleri
        if not pd.api.types.is_numeric_dtype(s) and t.kind in ("mixed", "numeric", "integer", "currency", "percent"):
            raw_nonempty = s.notna() & (s.astype(str).str.strip() != "")
            parsed_raw, _ = parse_numbers(s.where(~miss_tok_mask, np.nan))
            text_in_num = raw_nonempty & (parsed_raw.isna() | miss_tok_mask)
            if text_in_num.any():
                idx = np.flatnonzero(text_in_num.to_numpy())
                only_tokens = bool((text_in_num == (raw_nonempty & miss_tok_mask)).all())
                ex = _make_examples(idx, lambda i: s.iloc[i], lambda _i: "Boş (NaN)" if only_tokens else "Boş (Karantinaya Al)")
                push(
                    "Sayısal sütunlarda metin değerleri",
                    col_s,
                    int(text_in_num.sum()),
                    "Orta" if only_tokens else "Yüksek",
                    (f"'{col_s}' içindeki #N/A, '-' gibi belirteçleri boş hücreye çevirip sütunu sayısallaştırın."
                     if only_tokens else
                     f"'{col_s}' sayısal sütunundaki metin ifadelerini onayınızla karantinaya alıp sütunu sayısal türe dönüştürün."),
                    90 if only_tokens else 64,
                    ex,
                    idx,
                    detail="Sayısal hesaplamaları engelleyen metin veya Excel hata belirteçleri.",
                    fix_op="normalize_missing" if only_tokens else "convert_numeric",
                    fix_column=col,
                    destructive=not only_tokens,
                )

        # --- 12. Veri tipi uyumsuzlukları
        if t.convertible_to in ("numeric", "boolean") and not pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            idx = np.flatnonzero(nonempty.to_numpy())
            if t.convertible_to == "numeric":
                p_num, _ = parse_numbers(s.where(~miss_tok_mask, np.nan))
                valid_num = nonempty & p_num.notna()
                v_idx = np.flatnonzero(valid_num.to_numpy())
                if len(v_idx):
                    lbl = {"currency": "para birimi", "percent": "yüzde/oran"}.get(t.kind, "sayısal")
                    ex = _make_examples(v_idx, lambda i: f"'{s.iloc[i]}' (metin)", lambda i: fmt_num(p_num.iloc[i]))
                    has_loss = bool((nonempty & p_num.isna()).any())
                    push(
                        "Veri tipi uyumsuzlukları",
                        col_s,
                        int(valid_num.sum()),
                        "Orta",
                        f"Metin olarak saklanan '{col_s}' sütununu gerçek {lbl} veri tipine dönüştür.",
                        95 if not has_loss else 72,
                        ex,
                        v_idx,
                        detail=f"Sütun '{t.dtype}' tipinde ancak değerlerin %{t.details.get('parse_ratio', 1) * 100:.0f}'i {lbl}.",
                        fix_op="convert_numeric",
                        fix_column=col,
                        destructive=has_loss,
                    )
            else:
                ex = _make_examples(idx, lambda i: s.iloc[i], lambda _i: "True / False")
                push(
                    "Veri tipi uyumsuzlukları",
                    col_s,
                    int(nonempty.sum()),
                    "Düşük",
                    f"'{col_s}' sütunundaki Evet/Hayır metinlerini mantıksal (Boolean) veri tipine dönüştür.",
                    88,
                    ex,
                    idx,
                    detail="Mantıksal değerler metin olarak saklanıyor.",
                    fix_op="convert_boolean",
                    fix_column=col,
                    destructive=False,
                )

        # --- 10. Aykırı değerler (IQR)
        if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s) and t.kind != "id" and s.nunique() >= 5:
            if not re.search(r"(?i)(^|[\s_])(id|no|kod|code|sıra|sira)($|[\s_])", col_s):
                bounds = iqr_bounds(s)
                if bounds is not None:
                    lo, hi = bounds
                    out_mask = ((s < lo) | (s > hi)).fillna(False)
                    if out_mask.any():
                        idx = np.flatnonzero(out_mask.to_numpy())
                        out_pct = out_mask.sum() / max(1, s.notna().sum()) * 100
                        ex = _make_examples(
                            idx,
                            lambda i: fmt_num(s.iloc[i]),
                            lambda i: fmt_num(np.clip(float(s.iloc[i]), lo, hi)),
                        )
                        push(
                            "Aykırı değerler",
                            col_s,
                            int(out_mask.sum()),
                            "Yüksek" if out_pct >= 8 else "Orta" if out_pct >= 2 else "Düşük",
                            f"Normal IQR aralığı [{fmt_num(lo)}, {fmt_num(hi)}] dışındaki değerleri inceleyin veya onayınızla sınıra çekin.",
                            58,
                            ex,
                            idx,
                            detail=f"Dolu değerlerin %{out_pct:.1f}'i IQR sınırları dışında.",
                            fix_op="clip_outliers",
                            fix_column=col,
                            destructive=True,
                        )

    # ------------------------------------------------- 4. Yinelenen müşteri kayıtları
    full_dup = duplicated_mask(df)
    if full_dup.any():
        idx = np.flatnonzero(full_dup.to_numpy())
        first_col = df.columns[0]
        ex = _make_examples(idx, lambda i: f"{first_col}={df.iloc[i, 0]}", lambda _i: "Tekrarı kaldır (ilk kayıt korunur)")
        push(
            "Yinelenen müşteri kayıtları",
            "(Tüm Tablo)",
            int(full_dup.sum()),
            "Yüksek",
            "Birebir tekrar eden kayıtları onayınızla kaldırın (silinen satırlar karantinada saklanır).",
            96,
            ex,
            idx,
            detail=f"{int(full_dup.sum())} satır tüm sütunlarıyla birebir tekrar ediyor.",
            fix_op="drop_duplicates",
            fix_column=None,
            destructive=True,
        )

    # Müşteri kimliği / müşteri adı bazlı kısmi yineleme kontrolü
    has_order_col = any(_ORDER_ID_RE.search(str(c)) for c in df.columns)
    cust_key_cols = [
        c for c in df.columns
        if _CUSTOMER_KEY_RE.search(str(c)) or (not has_order_col and (
            _CUSTOMER_NAME_RE.match(str(c).strip()) or types[c].kind in ("email", "phone")
        ))
    ]
    for ck in cust_key_cols[:2]:
        s_ck = df[ck]
        valid_ck = s_ck.notna() & (s_ck.astype(str).str.strip() != "")
        norm_ck = s_ck.astype(str).map(lambda v: ascii_fold(tr_lower(v.strip())))
        ck_dup = valid_ck & norm_ck.duplicated(keep="first") & ~full_dup
        if ck_dup.any():
            idx = np.flatnonzero(ck_dup.to_numpy())
            ex = _make_examples(idx, lambda i: s_ck.iloc[i], lambda _i: "Mükerrer müşteri kaydını birleştir/kaldır")
            push(
                "Yinelenen müşteri kayıtları",
                str(ck),
                int(ck_dup.sum()),
                "Kritik" if _CUSTOMER_KEY_RE.search(str(ck)) else "Yüksek",
                f"'{ck}' alanında aynı müşteriye ait mükerrer kayıtlar bulundu; birleştirme veya tekilleştirme için inceleyin.",
                82,
                ex,
                idx,
                detail=f"'{ck}' anahtarında {int(ck_dup.sum())} tekrarlayan müşteri kaydı tespit edildi.",
                fix_op="drop_duplicates",
                fix_column=str(ck),
                fix_params={"subset": [ck]},
                destructive=True,
            )

    # Sipariş No gibi tekil olması gereken işlem numarası tekrarı
    for ok_col in [c for c in df.columns if _ORDER_ID_RE.search(str(c))][:1]:
        s_ok = df[ok_col]
        ok_dup = s_ok.notna() & s_ok.duplicated(keep="first") & ~full_dup
        if ok_dup.any():
            idx = np.flatnonzero(ok_dup.to_numpy())
            ex = _make_examples(idx, lambda i: s_ok.iloc[i], lambda _i: "Tekil sipariş numarası kontrolü")
            push(
                "Yinelenen müşteri kayıtları",
                str(ok_col),
                int(ok_dup.sum()),
                "Kritik",
                f"Tekil olması gereken '{ok_col}' sütununda mükerrer kayıt numaraları var; onayınızla tekilleştirin.",
                85,
                ex,
                idx,
                detail=f"'{ok_col}' sütununda {int(ok_dup.sum())} mükerrer numara.",
                fix_op="drop_duplicates",
                fix_column=str(ok_col),
                fix_params={"subset": [ok_col]},
                destructive=True,
            )

    # ------------------------------------------------- 13. Mantıksal tutarsızlıklar
    # 13a. Başlangıç Tarihi > Bitiş Tarihi (veya Sipariş Tarihi > Teslim/Sevk Tarihi)
    start_cols = [c for c in df.columns if re.search(r"(?i)(başlangıç|baslangic|start|başlama|sipariş\s*tarihi|siparis\s*tarihi)", str(c))]
    end_cols = [c for c in df.columns if re.search(r"(?i)(bitiş|bitis|end|teslim|sevk|kapanış|kapanis)", str(c))]
    for sc in start_cols[:1]:
        for ec in end_cols[:1]:
            if sc == ec:
                continue
            da = df[sc] if pd.api.types.is_datetime64_any_dtype(df[sc]) else parse_dates(df[sc])[0]
            db = df[ec] if pd.api.types.is_datetime64_any_dtype(df[ec]) else parse_dates(df[ec])[0]
            bad_order = (da > db).fillna(False)
            if bad_order.any():
                idx = np.flatnonzero(bad_order.to_numpy())
                ex = _make_examples(
                    idx,
                    lambda i: f"{df[sc].iloc[i]} > {df[ec].iloc[i]}",
                    lambda i: f"{df[ec].iloc[i]} → {df[sc].iloc[i]}",
                )
                push(
                    "Mantıksal tutarsızlıklar",
                    f"{sc} ↔ {ec}",
                    int(bad_order.sum()),
                    "Kritik",
                    f"'{sc}' tarihinin '{ec}' tarihinden sonra olduğu {int(bad_order.sum())} kayıtta tarihleri kontrol edin veya yer değiştirin.",
                    84,
                    ex,
                    idx,
                    detail=f"Başlangıç tarihi bitiş tarihinden büyük ({sc} > {ec}).",
                    fix_op="swap_dates",
                    fix_column=sc,
                    fix_params={"end_column": ec},
                    destructive=True,
                )

    # 13b. Adet × Birim Fiyat ≠ Toplam aritmetik tutarsızlığı (indirim/vergi sütunu yoksa)
    has_disc = any(_DISCOUNT_RE.search(str(c)) for c in df.columns)
    if not has_disc:
        qty_c = next((c for c in df.columns if _QTY_ONLY_RE.match(str(c).strip())), None)
        prc_c = next((c for c in df.columns if _UNIT_PRICE_RE.match(str(c).strip())), None)
        tot_c = next((c for c in df.columns if _TOTAL_ONLY_RE.match(str(c).strip()) and c != prc_c), None)
        if qty_c is not None and prc_c is not None and tot_c is not None:
            qa = df[qty_c] if pd.api.types.is_numeric_dtype(df[qty_c]) else parse_numbers(df[qty_c])[0]
            pb = df[prc_c] if pd.api.types.is_numeric_dtype(df[prc_c]) else parse_numbers(df[prc_c])[0]
            tc = df[tot_c] if pd.api.types.is_numeric_dtype(df[tot_c]) else parse_numbers(df[tot_c])[0]
            expected = (qa * pb).round(2)
            valid_3 = qa.notna() & pb.notna() & tc.notna()
            if valid_3.sum() >= 3:
                tol = np.maximum(0.05, expected.abs() * 0.01)
                match_ratio = float(((tc - expected).abs()[valid_3] <= tol[valid_3]).mean())
                mismatch = valid_3 & ((tc - expected).abs() > tol)
                # Sütunlar gerçekten çarpım ilişkisine sahipse (çoğunluk eşleşiyor veya klasik Adet*Birim Fiyat)
                if mismatch.any() and (match_ratio >= 0.4 or len(df) <= 50):
                    idx = np.flatnonzero(mismatch.to_numpy())
                    ex = _make_examples(
                        idx,
                        lambda i: f"{fmt_num(tc.iloc[i])} ({fmt_num(qa.iloc[i])}×{fmt_num(pb.iloc[i])})",
                        lambda i: fmt_num(expected.iloc[i]),
                    )
                    push(
                        "Mantıksal tutarsızlıklar",
                        f"{tot_c} ({qty_c} × {prc_c})",
                        int(mismatch.sum()),
                        "Kritik",
                        f"'{tot_c}' değerinin '{qty_c} × {prc_c}' çarpımıyla uyuşmadığı {int(mismatch.sum())} satırı onayınızla yeniden hesaplayın.",
                        88,
                        ex,
                        idx,
                        detail=f"{qty_c} × {prc_c} ≠ {tot_c} aritmetik farkı tespit edildi.",
                        fix_op="recalc_product",
                        fix_column=tot_c,
                        fix_params={"col_a": qty_c, "col_b": prc_c},
                        destructive=True,
                    )

    # 13c. Yaş aralığı (<0 veya >120) ve Oran/Yüzde sınır aşımı (>100 veya <0)
    for col in df.columns:
        col_s = str(col)
        s = df[col]
        nv = s.astype(float) if (pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)) else parse_numbers(s)[0]
        if re.search(r"(?i)^(yaş|yas|age)$", col_s.strip()) and nv.notna().any():
            bad_age = ((nv < 0) | (nv > 120)).fillna(False)
            if bad_age.any():
                idx = np.flatnonzero(bad_age.to_numpy())
                ex = _make_examples(idx, lambda i: s.iloc[i], lambda _i: "Boş (Geçersiz Yaş)")
                push(
                    "Mantıksal tutarsızlıklar",
                    col_s,
                    int(bad_age.sum()),
                    "Kritik",
                    "0–120 aralığı dışındaki mantıksız yaş değerlerini onayınızla boşaltın veya düzeltin.",
                    90,
                    ex,
                    idx,
                    detail="Negatif veya 120'den büyük yaş değeri.",
                    fix_op="fix_nonpositive" if (nv < 0).any() and not (nv > 120).any() else "clip_outliers",
                    fix_column=col,
                    destructive=True,
                )
        if re.search(r"(?i)(oran|yüzde|yuzde|indirim\s*oranı|kdv\s*oranı|percent)", col_s):
            # 0-1 ölçeğinde mi 0-100 ölçeğinde mi?
            if nv.notna().any():
                max_med = float(nv.dropna().abs().median())
                upper_lim = 1.0 if (max_med <= 1.0 and float(nv.dropna().max()) <= 2.0 and not s.astype(str).str.contains("%").any()) else 100.0
                bad_pct = ((nv < 0) | (nv > upper_lim)).fillna(False)
                if bad_pct.any():
                    idx = np.flatnonzero(bad_pct.to_numpy())
                    ex = _make_examples(idx, lambda i: s.iloc[i], lambda i: fmt_num(np.clip(float(nv.iloc[i]), 0, upper_lim)))
                    push(
                        "Mantıksal tutarsızlıklar",
                        col_s,
                        int(bad_pct.sum()),
                        "Yüksek",
                        f"'{col_s}' sütununda [0, {int(upper_lim)}] sınırını aşan oran/yüzde değerlerini düzeltin.",
                        76,
                        ex,
                        idx,
                        detail=f"Oran sütununda 0 altı veya %{int(upper_lim)} üstü değer.",
                        fix_op="fix_nonpositive" if (nv < 0).any() else None,
                        fix_column=col,
                        destructive=True,
                    )

    errors.sort(key=lambda e: (SEVERITY_RANK.get(e.severity, 9), -e.affected_count))
    return ErrorReport(errors)


def preview_error_fix(df: pd.DataFrame, error: DetectedError, max_rows: int = 100) -> pd.DataFrame:
    """Seçilen hata için satır bazında Düzeltme Öncesi ve Düzeltme Sonrası karşılaştırma tablosu üretir."""
    if error.fix_op == "fix_column_names":
        mp = error.fix_params.get("mapping", {})
        rows = []
        for i, c in enumerate(df.columns):
            new_c = mp.get(c, normalize_column_name(c, i))
            if str(c) != str(new_c) or is_placeholder_column_name(c):
                rows.append({
                    "Excel Satırı": 1,
                    "Sütun": str(c),
                    "Düzeltme Öncesi": str(c),
                    "Düzeltme Sonrası": str(new_c),
                    "Durum": "Başlık Güncellenir" if str(c) != str(new_c) else "Geçici Başlık Korunur",
                })
        return pd.DataFrame(rows)

    indices = [i for i in error.row_indices if 0 <= i < len(df)][:max_rows]
    if not indices:
        return pd.DataFrame([
            {
                "Excel Satırı": ex.get("satır", "-"),
                "Sütun": error.column,
                "Düzeltme Öncesi": ex.get("mevcut", ""),
                "Düzeltme Sonrası": ex.get("önerilen", ""),
                "Durum": "Önizleme",
            }
            for ex in error.examples
        ])

    if error.fix_op in ("drop_duplicates", "remove_empty_rows"):
        rows = []
        disp_col = error.fix_column if (error.fix_column and error.fix_column in df.columns) else df.columns[0]
        for idx in indices:
            rows.append({
                "Excel Satırı": idx + 2,
                "Sütun": str(disp_col),
                "Düzeltme Öncesi": str(df[disp_col].iloc[idx])[:80],
                "Düzeltme Sonrası": "(Satır Kaldırılır — Karantinada Saklanır)",
                "Durum": "Onay Gerekli (Silme)",
            })
        return pd.DataFrame(rows)

    if error.fix_op in ("remove_empty_columns", "drop_column"):
        return pd.DataFrame([{
            "Excel Satırı": "Tüm Sütun",
            "Sütun": error.column,
            "Düzeltme Öncesi": f"{len(df)} boş hücre",
            "Düzeltme Sonrası": "(Sütun Kaldırılır — Karantinada Saklanır)",
            "Durum": "Onay Gerekli (Silme)",
        }])

    # Hücre bazlı düzeltmeyi alt küme üzerinde simüle et
    col = error.fix_column if (error.fix_column and error.fix_column in df.columns) else (
        error.column if error.column in df.columns else None
    )
    if col is not None and error.fix_op is not None:
        try:
            sim_df, _ = apply_operation(df, error.fix_op, col, **error.fix_params)
            rows = []
            for idx in indices:
                b_val = df[col].iloc[idx]
                a_val = sim_df[col].iloc[idx]
                b_str = "(Boş)" if pd.isna(b_val) else str(b_val)
                if isinstance(a_val, pd.Timestamp) and pd.notna(a_val):
                    a_str = a_val.strftime("%d.%m.%Y")
                elif pd.isna(a_val):
                    a_str = "(Boş)"
                elif isinstance(a_val, (float, np.floating)):
                    a_str = fmt_num(a_val)
                else:
                    a_str = str(a_val)
                rows.append({
                    "Excel Satırı": idx + 2,
                    "Sütun": str(col),
                    "Düzeltme Öncesi": b_str[:80],
                    "Düzeltme Sonrası": a_str[:80],
                    "Durum": "Onay Gerekli" if error.destructive else "Güvenli Otomatik Düzeltme",
                })
            return pd.DataFrame(rows)
        except Exception:
            pass

    disp_c = col or df.columns[0]
    return pd.DataFrame([
        {
            "Excel Satırı": idx + 2,
            "Sütun": str(disp_c),
            "Düzeltme Öncesi": str(df[disp_c].iloc[idx])[:80],
            "Düzeltme Sonrası": error.examples[0]["önerilen"] if error.examples else "İnceleme Gerekli",
            "Durum": "Manuel / Kural İncelemesi",
        }
        for idx in indices
    ])


def error_to_suggestion(error: DetectedError) -> Suggestion | None:
    """DetectedError nesnesini CleaningEngine tarafından çalıştırılabilir Suggestion'a dönüştürür."""
    if not error.fix_op:
        return None
    return Suggestion(
        id=error.id,
        op=error.fix_op,
        title=f"[{error.error_type}] {error.column}",
        detail=error.suggested_fix,
        column=error.fix_column,
        confidence=error.confidence / 100.0,
        destructive=error.destructive,
        affected=error.affected_count,
        params=dict(error.fix_params),
        category=error.error_type,
        examples=[(str(x.get("mevcut", "")), str(x.get("önerilen", ""))) for x in error.examples[:3]],
    )


def apply_error_fixes(
    df: pd.DataFrame,
    errors: list[DetectedError],
    confirm_destructive: bool = False,
) -> CleaningResult:
    """Seçilen hataların düzeltmelerini CleaningEngine üzerinden güvenle uygular."""
    sugs = [s for e in errors if (s := error_to_suggestion(e)) is not None]
    return CleaningEngine().apply(df, sugs, confirm_destructive=confirm_destructive)
