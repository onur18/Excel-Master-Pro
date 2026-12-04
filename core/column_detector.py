"""Sütun türü algılama, içerikten akıllı sütun adı çıkarımı, bozuk sütun adı ve eş anlamlı sütun tespiti."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import numpy as np
import pandas as pd

import config
from utils.helpers import (ascii_fold, detect_currency, is_percent_series, is_text_dtype, make_unique,
                           parse_dates, parse_numbers, tr_lower, normalize_column_name)
from utils.validators import EMAIL_RE, looks_like_email_column, looks_like_phone_column, normalize_phone_value

BOOL_TRUE = {"evet", "e", "true", "yes", "y", "doğru", "dogru", "var", "1"}
BOOL_FALSE = {"hayır", "hayir", "h", "false", "no", "n", "yanlış", "yanlis", "yok", "0"}

_DATE_PAT = re.compile(r"^\d{1,4}[./\-]\d{1,2}[./\-]\d{1,4}([ T]\d{1,2}:\d{2}(:\d{2}(\.\d+)?)?)?$")
_TEXT_DATE_PAT = re.compile(
    r"(?i)^\d{1,2}\s+(ocak|şubat|subat|mart|nisan|mayıs|mayis|haziran|temmuz|ağustos|agustos|eylül|eylul|ekim|kasım|kasim|aralık|aralik|"
    r"jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*)\s+\d{2,4}")
_DATE_NAME = re.compile(r"(?i)tarih|date|zaman|time|gün|day|doğum|dogum")
_PLACEHOLDER_COL_RE = re.compile(
    r"(?i)^(unnamed[:_\s]*\d*.*|s[uü]tun[_\s]*\d+|ge[cç]ici[_\s]*s[uü]tun[_\s]*\d+|column\s*\d*|kolon\s*\d*|field\s*\d+|f\d+|col_?\d+|alan_?\d+)$"
)

# 81 Türkiye ili (ASCII katlanmış) — içerikten Şehir sütunu tespiti için
TR_PROVINCES = {
    "adana", "adiyaman", "afyon", "afyonkarahisar", "agri", "aksaray", "amasya", "ankara", "antalya",
    "ardahan", "artvin", "aydin", "balikesir", "bartin", "batman", "bayburt", "bilecik", "bingol",
    "bitlis", "bolu", "burdur", "bursa", "canakkale", "cankiri", "corum", "denizli", "diyarbakir",
    "duzce", "edirne", "elazig", "erzincan", "erzurum", "eskisehir", "gaziantep", "giresun",
    "gumushane", "hakkari", "hatay", "igdir", "isparta", "istanbul", "izmir", "kahramanmaras",
    "karabuk", "karaman", "kars", "kastamonu", "kayseri", "kilis", "kirikkale", "kirklareli",
    "kirsehir", "kocaeli", "konya", "kutahya", "malatya", "manisa", "mardin", "mersin", "icel",
    "mugla", "mus", "nevsehir", "nigde", "ordu", "osmaniye", "rize", "sakarya", "samsun", "siirt",
    "sinop", "sivas", "sanliurfa", "sirnak", "tekirdag", "tokat", "trabzon", "tunceli", "usak",
    "van", "yalova", "yozgat", "zonguldak",
}
COUNTRIES = {
    "turkiye", "turkey", "almanya", "germany", "ingiltere", "uk", "united kingdom", "abd", "usa",
    "fransa", "france", "italya", "italy", "ispanya", "spain", "hollanda", "netherlands",
    "belcika", "belgium", "isvicre", "switzerland", "avusturya", "austria", "rusya", "russia",
    "cin", "china", "japonya", "japan", "azerbaycan", "kktc", "yunanistan", "bulgaristan",
}
GENDER_SET = {"erkek", "kadin", "bay", "bayan", "male", "female", "e", "k"}
STATUS_SET = {
    "aktif", "pasif", "onaylandi", "beklemede", "iptal", "tamamlandi", "odendi", "odenmedi",
    "acik", "kapali", "active", "inactive", "pending", "approved", "cancelled", "completed",
    "teslim edildi", "kargoda", "hazirlaniyor",
}


@dataclass
class ColumnType:
    name: str
    kind: str                       # numeric, integer, text, category, date, boolean, email, phone, id, mixed, empty, currency, percent
    dtype: str
    confidence: float = 1.0
    convertible_to: str | None = None   # "numeric" | "date" | "boolean" | None
    details: dict = field(default_factory=dict)

    @property
    def needs_fix(self) -> bool:
        return self.convertible_to is not None


@dataclass
class ColumnNameGuess:
    """Başlığı eksik/anlamsız bir sütun için içerik tabanlı ad tahmini."""
    column: str
    suggested_name: str | None      # Bilinmiyorsa None (uydurma ad üretilmez!)
    confidence: float               # 0.0 - 1.0
    status: str                     # "auto_ready" (>=0.85) | "needs_confirmation" (0.50-0.84) | "unknown" (<0.50)
    reason: str
    sample_values: list[str] = field(default_factory=list)


_MISSING_SET = {"#n/a", "#n/a!", "#div/0!", "#ref!", "#value!", "#name?", "#null!", "#num!",
                "n/a", "na", "nan", "null", "none", "#yok", "-", "--", "---", "nil",
                "belirtilmemiş", "belirtilmemis", "bilinmiyor"}


def is_placeholder_column_name(name: object) -> bool:
    s = str(name).strip()
    return not s or bool(_PLACEHOLDER_COL_RE.fullmatch(s))


def _non_empty(series: pd.Series, limit: int = 5000) -> pd.Series:
    nn = series.dropna()
    if is_text_dtype(nn) or nn.dtype == object:
        st = nn.astype(str).str.strip()
        nn = nn[(st != "") & (~st.str.lower().isin(_MISSING_SET))]
    if len(nn) > limit:
        nn = nn.sample(limit, random_state=1)
    return nn


def detect_column_type(series: pd.Series, name: str | None = None) -> ColumnType:
    name = str(series.name if name is None else name)
    dtype = str(series.dtype)
    nn = _non_empty(series)
    if len(nn) == 0:
        return ColumnType(name, "empty", dtype)
    if pd.api.types.is_bool_dtype(series):
        return ColumnType(name, "boolean", dtype)
    if pd.api.types.is_datetime64_any_dtype(series):
        return ColumnType(name, "date", dtype)
    full_unique = series.nunique(dropna=True)
    ratio_unique = full_unique / max(1, series.notna().sum())

    if pd.api.types.is_numeric_dtype(series):
        vals = nn.astype(float)
        is_int = bool(np.all(np.isfinite(vals)) and np.all(vals == np.floor(vals)))
        if is_int and _DATE_NAME.search(name) and vals.between(20000, 60000).mean() > 0.95:
            return ColumnType(name, "date", dtype, 0.7, "date", {"excel_serial": True})
        if is_int and (re.search(r"(?i)(^|[\s_])(id|no|kod|code)($|[\s_])|\bid$", name) or
                       (ratio_unique > 0.98 and full_unique > 20)) and ratio_unique > 0.95:
            return ColumnType(name, "id", dtype, 0.8)
        return ColumnType(name, "integer" if is_int else "numeric", dtype)

    # --- metin / object ---
    s = nn.astype(str).str.strip()
    py_types = pd.Series([type(v).__name__ for v in nn.head(500)])
    numeric_py = py_types.isin(["int", "float", "int64", "float64"]).mean() if len(py_types) else 0
    if looks_like_email_column(s):
        return ColumnType(name, "email", dtype, 0.95)
    if looks_like_phone_column(s, name):
        return ColumnType(name, "phone", dtype, 0.9)
    low = s.str.lower()
    if low.nunique() <= 4 and set(low.unique()) <= (BOOL_TRUE | BOOL_FALSE) and not set(low.unique()) <= {"0", "1"}:
        return ColumnType(name, "boolean", dtype, 0.9, "boolean")
    # baştaki sıfırlı sabit uzunluklu kodlar (posta kodu, TC vb.) metin kalmalı
    if s.str.fullmatch(r"0\d+").mean() > 0.2:
        return ColumnType(name, "id", dtype, 0.85)
    date_like = s.str.match(_DATE_PAT).mean() + s.str.match(_TEXT_DATE_PAT).mean()
    if date_like >= 0.6:
        dts, r = parse_dates(s)
        if r >= 0.8:
            return ColumnType(name, "date", dtype, round(r, 3), "date", {"parse_ratio": r})
    num, r = parse_numbers(s)
    if r >= 0.95 and len(s) > 0:
        cur, pct = detect_currency(s), is_percent_series(s)
        kind = "currency" if cur else "percent" if pct else "numeric"
        return ColumnType(name, kind, dtype, round(r, 3), "numeric", {"currency": cur, "percent": pct, "parse_ratio": r})
    if 0.5 <= r < 0.95:
        return ColumnType(name, "mixed", dtype, round(r, 3), None,
                          {"numeric_ratio": r, "bad_values": int(round((1 - r) * len(s)))})
    if numeric_py > 0.3 and numeric_py < 0.97:
        return ColumnType(name, "mixed", dtype, 0.6, None, {"numeric_ratio": float(numeric_py)})
    norm_unique = int(s.map(lambda v: ascii_fold(tr_lower(v))).nunique()) if full_unique <= config.CATEGORY_MAX_UNIQUE * 3 else full_unique
    eff_unique = min(full_unique, norm_unique)
    eff_ratio = eff_unique / max(1, series.notna().sum())
    if eff_unique <= config.CATEGORY_MAX_UNIQUE and eff_ratio <= config.CATEGORY_MAX_UNIQUE_RATIO:
        return ColumnType(name, "category", dtype, 0.9)
    if ratio_unique > 0.98 and s.str.len().median() < 40 and not s.str.contains(" ").mean() > 0.3:
        return ColumnType(name, "id", dtype, 0.6)
    return ColumnType(name, "text", dtype, 0.9)


def detect_all(df: pd.DataFrame) -> dict[str, ColumnType]:
    return {c: detect_column_type(df[c], str(c)) for c in df.columns}


# ------------------------------------------------------------------ içerikten akıllı sütun adı tahmini
def _guess_single_column_name(series: pd.Series, ctype: ColumnType) -> tuple[str | None, float, str]:
    nn = _non_empty(series, limit=1000)
    if len(nn) == 0:
        return None, 0.0, "Sütun tamamen boş; başlık tahmin edilemedi."
    s = nn.astype(str).str.strip()
    folded = s.map(lambda v: ascii_fold(tr_lower(v)))

    # 1. E-posta
    if ctype.kind == "email" or s.map(lambda v: bool(EMAIL_RE.match(v))).mean() >= 0.6:
        return "E-posta", 0.96, "Değerler standart e-posta adresi yapısında (@ ve alan adı)."

    # 2. Telefon
    if ctype.kind == "phone" or s.map(lambda v: normalize_phone_value(v) is not None).mean() >= 0.65:
        return "Telefon", 0.94, "Değerler Türkiye telefon numarası biçimiyle eşleşiyor."

    # 3. TC Kimlik No (11 haneli, 0 ile başlamayan sayısal diziler)
    if s.str.fullmatch(r"[1-9]\d{10}").mean() >= 0.8:
        return "TC Kimlik No", 0.89, "Değerler 11 haneli kimlik numarası biçiminde."

    # 4. Tarih
    if ctype.kind == "date":
        return "Tarih", 0.91, "Hücre içeriği tarih/zaman değerlerinden oluşuyor."

    # 5. Para birimi / Yüzde
    if ctype.kind == "currency":
        cur = ctype.details.get("currency") or "Para"
        return f"Tutar ({cur})", 0.90, f"Değerler para birimi ({cur}) sembolü/biçimi içeriyor."
    if ctype.kind == "percent":
        return "Oran (%)", 0.90, "Değerler yüzde (%) işareti ve oran yapısında."

    # 6. Şehir / Ülke / Cinsiyet / Durum (metin sözlükleri)
    city_hit = float(folded.isin(TR_PROVINCES).mean())
    if city_hit >= 0.65:
        return "Şehir", 0.93, f"Değerlerin %{city_hit * 100:.0f}'i Türkiye il adlarıyla eşleşiyor."
    if 0.35 <= city_hit < 0.65:
        return "Şehir", 0.72, f"Değerlerin %{city_hit * 100:.0f}'i il adlarıyla eşleşiyor (kullanıcı onayı önerilir)."

    country_hit = float(folded.isin(COUNTRIES).mean())
    if country_hit >= 0.65:
        return "Ülke", 0.89, f"Değerlerin %{country_hit * 100:.0f}'i ülke adlarıyla eşleşiyor."

    if set(folded.unique()) <= GENDER_SET and len(nn) >= 3:
        return "Cinsiyet", 0.90, "Değerler yalnızca cinsiyet ifadelerinden oluşuyor."

    if ctype.kind == "boolean":
        return "Onay / Durum", 0.74, "Değerler mantıksal (Evet/Hayır, Doğru/Yanlış) yapıda."

    status_hit = float(folded.isin(STATUS_SET).mean())
    if status_hit >= 0.65:
        return "Durum", 0.84, "Değerler işlem/sipariş durumu etiketlerinden oluşuyor."

    # 7. Önekli iş kodları (SIP-001, MUS-10, URN-5, FAT-2024...)
    pref = s.str.extract(r"^([A-Za-zÇĞİÖŞÜçğıöşü]{2,5})[-_/]?\d{2,}$")[0].dropna()
    if len(pref) >= 0.7 * len(s):
        top_p = ascii_fold(tr_lower(pref.mode().iloc[0]))
        code_map = {
            "sip": "Sipariş Kodu", "ord": "Sipariş Kodu",
            "mus": "Müşteri Kodu", "cus": "Müşteri Kodu",
            "urn": "Ürün Kodu", "prd": "Ürün Kodu", "stk": "Stok Kodu", "sku": "Stok Kodu",
            "fat": "Fatura No", "inv": "Fatura No",
            "per": "Personel No", "emp": "Personel No",
        }
        if top_p in code_map:
            return code_map[top_p], 0.87, f"'{pref.mode().iloc[0].upper()}' önekli standart kayıt kodları tespit edildi."
        return "Kayıt Kodu", 0.68, "Standart önekli alfasayısal kod yapısı tespit edildi."

    # 8. Kişi Ad Soyad deseni (2-3 alfabetik kelime, rakam/noktalama yok, yüksek çeşitlilik)
    name_pat = s.str.fullmatch(r"[A-Za-zÇĞİÖŞÜçğıöşü]{2,20}(\s+[A-Za-zÇĞİÖŞÜçğıöşü.]{2,22}){1,2}")
    if float(name_pat.mean()) >= 0.75 and s.nunique() / max(1, len(s)) >= 0.35:
        return "Ad Soyad", 0.76, "Hücreler iki/üç kelimeli kişi adı yapısında görünüyor (onay önerilir)."

    # 9. Sayısal sütunlar: Sıra/Kayıt No mu? Yoksa belirsiz sayı mı?
    if ctype.kind == "id" and pd.api.types.is_numeric_dtype(series):
        vals = pd.to_numeric(nn, errors="coerce").dropna()
        if len(vals) >= 3 and vals.is_monotonic_increasing and (vals.diff().dropna() == 1).mean() >= 0.8:
            return "Sıra No", 0.80, "Ardışık artan tekil tam sayılar (1, 2, 3...) tespit edildi."
        return "Kayıt No", 0.66, "Tekil tam sayı kimlik değerleri tespit edildi (onay önerilir)."

    if pd.api.types.is_numeric_dtype(series) or ctype.convertible_to == "numeric":
        vals = series if pd.api.types.is_numeric_dtype(series) else parse_numbers(nn)[0]
        vals = pd.to_numeric(vals, errors="coerce").dropna()
        if len(vals) >= 5:
            has_decimals = bool((vals != np.floor(vals)).mean() >= 0.25)
            if has_decimals and (vals >= 0).mean() >= 0.95 and vals.median() >= 5:
                return "Tutar / Fiyat", 0.58, "Pozitif ondalıklı sayısal dağılım tutar/fiyat olabileceğini gösteriyor (onay gerekli)."
            if not has_decimals and (vals >= 0).all() and vals.max() <= 1000 and vals.nunique() < len(vals) * 0.7:
                return "Miktar / Adet", 0.56, "Küçük pozitif tam sayılar miktar/adet olabileceğini gösteriyor (onay gerekli)."

    # Gerçek başlık bilinmiyorsa ASLA uydurma isim üretme!
    return None, 0.0, "Sütun içeriğinden kesin bir anlam çıkarılamadı; uydurma isim üretilmedi, geçici sütun adı korundu."


def infer_column_names(df: pd.DataFrame, types: dict[str, ColumnType] | None = None) -> list[ColumnNameGuess]:
    """Başlığı eksik veya anlamsız (Sutun_1, Unnamed vb.) sütunların içeriğinden ad tahmini yapar."""
    types = types or detect_all(df)
    missing_set = set(map(str, df.attrs.get("missing_headers", [])))
    guesses: list[ColumnNameGuess] = []
    existing_folded = {
        ascii_fold(tr_lower(str(c)))
        for c in df.columns
        if not is_placeholder_column_name(c) and str(c) not in missing_set
    }
    used_suggestions: dict[str, int] = {}

    for col in df.columns:
        col_str = str(col)
        if not (is_placeholder_column_name(col_str) or col_str in missing_set):
            continue
        t = types.get(col) or detect_column_type(df[col], col_str)
        sug, conf, reason = _guess_single_column_name(df[col], t)
        samples = [str(v)[:40] for v in _non_empty(df[col], limit=5).head(4).tolist()]
        if sug is not None and conf >= 0.50:
            key = ascii_fold(tr_lower(sug))
            cnt = used_suggestions.get(key, 0) + (1 if key in existing_folded else 0)
            used_suggestions[key] = used_suggestions.get(key, 0) + 1
            final_sug = f"{sug} {cnt + 1}" if cnt >= 1 else sug
            status = "auto_ready" if conf >= 0.85 else "needs_confirmation"
            guesses.append(ColumnNameGuess(col_str, final_sug, round(conf, 2), status, reason, samples))
        else:
            guesses.append(ColumnNameGuess(col_str, None, round(conf, 2), "unknown", reason, samples))
    return guesses


# ------------------------------------------------------------------ sütun adları
def find_bad_column_names(df: pd.DataFrame) -> list[dict]:
    """Bozuk/anlamsız sütun adlarını ve önerilen düzeltmeyi döndürür."""
    issues = []
    inferred_map = {
        g.column: g
        for g in infer_column_names(df)
    }
    for i, c in enumerate(df.columns):
        orig = str(c)
        problems = []
        if is_placeholder_column_name(orig):
            problems.append("anlamsız/otomatik ad")
        if orig != orig.strip() or "  " in orig:
            problems.append("fazladan boşluk")
        if re.search(r"[\r\n\t]", orig):
            problems.append("satır sonu/sekme karakteri")
        if re.search(r"[^\w\s\-%./()]", orig, flags=re.UNICODE):
            problems.append("özel karakter")
        if re.search(r"_\d+$", orig) and orig.rsplit("_", 1)[0] in map(str, df.columns):
            problems.append("yinelenen sütun adı")
        if not orig.strip():
            problems.append("boş ad")
        suggestion = normalize_column_name(orig, i)
        guess = inferred_map.get(orig)
        inferred_name = guess.suggested_name if (guess and guess.suggested_name) else None
        inferred_conf = guess.confidence if guess else 0.0
        if problems:
            issues.append({
                "column": c,
                "problems": problems,
                "suggestion": suggestion,
                "inferred_name": inferred_name,
                "inferred_confidence": inferred_conf,
                "inferred_status": guess.status if guess else "none",
                "index": i,
            })
    return issues


# ------------------------------------------------------------------ eş anlamlı sütunlar
SYNONYMS: dict[str, set[str]] = {
    "date": {"tarih", "date", "tarihi", "datum", "zaman", "time", "siparistarihi", "orderdate", "islem_tarihi", "islemtarihi"},
    "customer": {"musteri", "customer", "client", "alici", "cari", "musteriadi", "customername"},
    "name": {"ad", "adi", "isim", "name", "firstname", "fullname", "adsoyad"},
    "surname": {"soyad", "soyadi", "surname", "lastname"},
    "price": {"fiyat", "price", "birimfiyat", "unitprice", "tutar", "amount", "bedel"},
    "quantity": {"adet", "miktar", "quantity", "qty", "sayi"},
    "stock": {"stok", "stock", "envanter", "inventory", "mevcut", "stokmiktari"},
    "total": {"toplam", "total", "genel", "sum", "geneltoplam", "toplamtutar", "totalamount"},
    "city": {"sehir", "il", "city", "kent", "province"},
    "country": {"ulke", "country"},
    "email": {"eposta", "email", "mail", "epostaadresi", "emailadresi", "emailaddress"},
    "phone": {"telefon", "tel", "phone", "gsm", "cep", "ceptelefonu", "telefonno", "phonenumber"},
    "address": {"adres", "address"},
    "product": {"urun", "product", "mal", "item", "urunadi", "productname"},
    "category": {"kategori", "category", "tur", "grup", "group", "sinif"},
    "id": {"id", "no", "kod", "code", "numara", "sicilno", "siparisno", "orderid", "orderno"},
    "salary": {"maas", "salary", "ucret", "wage"},
    "age": {"yas", "age"},
    "gender": {"cinsiyet", "gender", "sex"},
    "department": {"departman", "bolum", "department", "birim"},
    "sales": {"satis", "sales", "ciro", "revenue"},
    "discount": {"indirim", "iskonto", "discount"},
    "status": {"durum", "statu", "status", "state"},
}
_TOKEN_TO_CONCEPT = {t: k for k, v in SYNONYMS.items() for t in v}

# Çoklu dosya birleştirmede bileşik kavram eşleştirme (ör. müşteri_adı / müşteri adı / Customer Name)
COMPOUND_CANONICAL: list[tuple[set[str], str, str]] = [
    ({"customer", "name"}, "customer_name", "Müşteri Adı"),
    ({"customer", "id"}, "customer_id", "Müşteri No"),
    ({"product", "name"}, "product_name", "Ürün Adı"),
    ({"product", "id"}, "product_id", "Ürün Kodu"),
    ({"name", "surname"}, "full_name", "Ad Soyad"),
    ({"date"}, "date", "Tarih"),
    ({"customer"}, "customer_name", "Müşteri Adı"),
    ({"email"}, "email", "E-posta"),
    ({"phone"}, "phone", "Telefon"),
    ({"city"}, "city", "Şehir"),
    ({"country"}, "country", "Ülke"),
    ({"address"}, "address", "Adres"),
    ({"product"}, "product", "Ürün"),
    ({"category"}, "category", "Kategori"),
    ({"quantity"}, "quantity", "Adet"),
    ({"stock"}, "stock", "Stok"),
    ({"price"}, "price", "Birim Fiyat"),
    ({"total"}, "total", "Toplam"),
    ({"sales"}, "sales", "Satış Tutarı"),
    ({"salary"}, "salary", "Maaş"),
    ({"discount"}, "discount", "İndirim"),
    ({"department"}, "department", "Departman"),
    ({"status"}, "status", "Durum"),
    ({"age"}, "age", "Yaş"),
    ({"gender"}, "gender", "Cinsiyet"),
    ({"id"}, "id", "Kayıt No"),
]


def _name_concepts(name: str) -> set[str]:
    folded = ascii_fold(tr_lower(str(name)))
    tokens = [t for t in re.split(r"[^a-z0-9]+", folded) if t]
    joined = "".join(tokens)
    concepts = {_TOKEN_TO_CONCEPT[t] for t in tokens if t in _TOKEN_TO_CONCEPT}
    if joined in _TOKEN_TO_CONCEPT:
        concepts.add(_TOKEN_TO_CONCEPT[joined])
    return concepts if concepts else {joined}


def canonical_column_concept(name: str) -> tuple[str | None, str | None]:
    """Bir sütun adının ortak kavram anahtarını ve standart Türkçe başlığını döndürür."""
    folded = ascii_fold(tr_lower(str(name)))
    tokens = [t for t in re.split(r"[^a-z0-9]+", folded) if t]
    joined = "".join(tokens)
    # Özel bileşik terimler
    if joined in {"musteriadi", "customername", "musteriisim", "clientname", "cariadi"}:
        return "customer_name", "Müşteri Adı"
    if joined in {"birimfiyat", "birimfiyati", "unitprice"}:
        return "unit_price", "Birim Fiyat"
    if joined in {"siparisno", "sipariskodu", "orderid", "orderno", "ordernumber"}:
        return "order_id", "Sipariş No"
    if joined in {"siparistarihi", "orderdate"}:
        return "order_date", "Sipariş Tarihi"
    if joined in {"urunadi", "productname", "itemname"}:
        return "product_name", "Ürün Adı"
    if joined in {"adsoyad", "adisoyadi", "isimsoyisim", "fullname"}:
        return "full_name", "Ad Soyad"
    concepts = _name_concepts(name)
    for req_set, key, label in COMPOUND_CANONICAL:
        if req_set <= concepts:
            return key, label
    return None, None


def find_similar_columns(df: pd.DataFrame, sample: int = 5000) -> list[dict]:
    """Aynı anlama gelebilecek sütun çiftleri (ad benzerliği, eş anlamlı sözlük, içerik aynılığı)."""
    cols = list(df.columns)
    out = []
    sdf = df if len(df) <= sample else df.sample(sample, random_state=1)
    concepts = {c: _name_concepts(c) for c in cols}
    folded = {c: ascii_fold(tr_lower(str(c))).replace(" ", "").replace("_", "") for c in cols}
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            a, b = cols[i], cols[j]
            reasons, score = [], 0.0
            ratio = SequenceMatcher(None, folded[a], folded[b]).ratio()
            if folded[a] == folded[b]:
                reasons.append("adlar yalnızca büyük/küçük harf, Türkçe karakter veya boşluk farkıyla aynı")
                score = 1.0
            elif concepts[a] & concepts[b] and concepts[a] != {folded[a]}:
                reasons.append(f"eş anlamlı ad ({', '.join(sorted(concepts[a] & concepts[b]))})")
                score = 0.85
            elif ratio >= 0.9:
                reasons.append(f"ad benzerliği %{ratio * 100:.0f}")
                score = ratio
            if score:
                # içerik doğrulaması
                try:
                    va, vb = sdf[a], sdf[b]
                    same = (va.astype(str) == vb.astype(str)).mean()
                    if same > 0.95:
                        reasons.append("içerikleri neredeyse aynı")
                        score = min(1.0, score + 0.1)
                    elif is_text_dtype(va) and is_text_dtype(vb):
                        sa, sb = set(va.dropna().astype(str).str.lower()), set(vb.dropna().astype(str).str.lower())
                        if sa and sb:
                            jac = len(sa & sb) / len(sa | sb)
                            if jac > 0.5:
                                reasons.append(f"değer kümeleri benzer (%{jac * 100:.0f})")
                except Exception:
                    pass
                out.append({"a": a, "b": b, "score": round(score, 2), "reason": "; ".join(reasons)})
                continue
            # adı farklı ama içerik birebir aynı (kopya sütun)
            try:
                if len(sdf) >= 3 and sdf[a].notna().sum() > 0 and (sdf[a].astype(str) == sdf[b].astype(str)).all():
                    out.append({"a": a, "b": b, "score": 0.95, "reason": "içerikleri birebir aynı (kopya sütun)"})
            except Exception:
                pass
    return sorted(out, key=lambda d: -d["score"])
