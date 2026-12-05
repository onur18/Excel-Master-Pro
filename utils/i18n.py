"""Çok dilli arayüz ve raporlama altyapısı (Türkçe / English).

Mimari
------
* Kaynak kodda metinler Türkçe yazılmıştır (varsayılan dil). İngilizce modda Streamlit bileşenleri,
  Plotly grafikleri, kurumsal dashboard yorumları ve dışa aktarılan raporlar dinamik olarak
  akıcı İngilizceye çevrilir.
* Kullanıcı verisi (tablo hücreleri ve gerçek veri sütunu adları) ASLA değiştirilmez.
* Sol menünün en altında versiyon bilgisinin yanında kompakt TR / EN segment anahtarı sunulur;
  seçim oturum boyunca ve ``?lang=en`` sorgu parametresinde korunur.
"""
from __future__ import annotations

import functools
import html as _html
import inspect
import re
from typing import Any, Callable

from utils import (
    i18n_glossary_core,
    i18n_glossary_engine,
    i18n_glossary_ui_a,
    i18n_glossary_ui_b,
)

DEFAULT_LANG = "tr"
LANGS: dict[str, dict[str, str]] = {
    "tr": {"name": "Türkçe", "short": "TR", "native": "Türkçe", "html": "tr"},
    "en": {"name": "English", "short": "EN", "native": "English", "html": "en"},
}

_ALPHA = "A-Za-zÇĞİÖŞÜçğıöşüÂâÎîÛû"


def _parse(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in raw.splitlines():
        line = line.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#") or " => " not in line:
            continue
        tr_s, en_s = line.split(" => ", 1)
        tr_s, en_s = tr_s.strip(), en_s.strip()
        if tr_s and tr_s not in out:
            out[tr_s] = en_s
    return out


EXACT_ONLY: dict[str, str] = _parse(i18n_glossary_engine.EXACT_ONLY_RAW)

FULL_GLOSSARY: dict[str, str] = {}
for _mod in (i18n_glossary_engine, i18n_glossary_ui_a, i18n_glossary_ui_b, i18n_glossary_core):
    for _k, _v in _parse(_mod.RAW).items():
        FULL_GLOSSARY.setdefault(_k, _v)
for _k, _v in EXACT_ONLY.items():
    FULL_GLOSSARY.setdefault(_k, _v)
FULL_GLOSSARY.setdefault("Dosya Yükle", "Upload File")
FULL_GLOSSARY.setdefault("Çalışma Alanı", "Workspace")
FULL_GLOSSARY.setdefault("Veri Dosyanızı Yükleyin", "Upload Your Data File")

# Alt-dize (cümle içi) sözlüğü: tek kelimelik sütun benzeri isimleri hariç tutar!
PHRASE_GLOSSARY: dict[str, str] = {
    k: v
    for k, v in FULL_GLOSSARY.items()
    if k not in EXACT_ONLY and (" " in k or not re.fullmatch(rf"[{_ALPHA}]+", k))
}

OPTION_EXTRA: dict[str, str] = {
    **EXACT_ONLY,
    "Formül": "Formula",
    "Sabit değer": "Constant value",
    "Artan": "Ascending",
    "Azalan": "Descending",
    "VE": "AND",
    "VEYA": "OR",
    "Böl": "Split",
    "Sırala": "Sort",
    "Birleştir": "Merge",
    "Sil": "Delete",
    "Yeniden adlandır": "Rename",
    "içerir": "contains",
    "içermez": "does not contain",
    "ile başlar": "starts with",
    "ile biter": "ends with",
    "boş": "empty",
    "dolu": "filled",
    "listede": "in list",
    "Diğer": "Other",
    "(boş)": "(empty)",
    "(Boş)": "(Empty)",
    "(Kayıt Sayısı)": "(Record Count)",
    "(Tüm Tablo)": "(Entire Table)",
    "İlk satırlar": "First rows",
    "Son satırlar": "Last rows",
    "Rastgele örnek": "Random sample",
}

AGG_OPTIONS: dict[str, str] = {
    "Toplam": "Sum",
    "Ortalama": "Average",
    "Medyan": "Median",
    "Adet": "Count",
    "Min": "Min",
    "Maks": "Max",
    "Benzersiz": "Distinct",
    "Std": "Std Dev",
    "Kayıt Sayısı": "Record Count",
}

_compiled_phrases: tuple[re.Pattern, dict[str, str]] | None = None


def _key_pattern(key: str) -> str:
    pat = re.escape(key)
    if key[0].isalpha():
        pat = rf"(?<![{_ALPHA}0-9_]){pat}"
    if key[-1].isalpha():
        pat = rf"{pat}(?![{_ALPHA}0-9_])"
    return pat


def _get_compiled_phrases() -> tuple[re.Pattern, dict[str, str]]:
    global _compiled_phrases
    if _compiled_phrases is None:
        keys = sorted(PHRASE_GLOSSARY, key=len, reverse=True)
        pattern = re.compile("|".join(_key_pattern(k) for k in keys))
        _compiled_phrases = (pattern, PHRASE_GLOSSARY)
    return _compiled_phrases


_PCT_COMMA = re.compile(r"%(\d+),(\d+)")
_PCT_DOT = re.compile(r"%(\d+\.\d+)")
_PCT_INT = re.compile(r"%(\d+)(?![\d,.])")
_LEAD_TRAIL_RE = re.compile(rf"^([^{_ALPHA}0-9('\"`\[%+\-▲▼]*)(.*?)([\s:]*)$", flags=re.S)
_BOLD_SEG_RE = re.compile(r"\*\*([^*\n]+)\*\*")
_SKIP_HTML_BLOCK_RE = re.compile(r"(<style\b[^>]*>.*?</style>|<svg\b[^>]*>.*?</svg>)", flags=re.I | re.S)
_HTML_TAG_RE = re.compile(r"(<[^>]+>)")


def _post_en(s: str) -> str:
    s = _PCT_COMMA.sub(lambda m: f"{m.group(1)}.{m.group(2)}%", s)
    s = _PCT_DOT.sub(lambda m: f"{m.group(1)}%", s)
    s = _PCT_INT.sub(lambda m: f"{m.group(1)}%", s)
    return s


def _translate_single_line(line: str) -> str:
    if not line or not line.strip():
        return line
    ws_l = line[: len(line) - len(line.lstrip())]
    ws_r = line[len(line.rstrip()) :]
    core_line = line.strip()

    # 1. Tam eşleşme (başındaki emoji / ikon koruyarak)
    if core_line in FULL_GLOSSARY:
        return ws_l + _post_en(FULL_GLOSSARY[core_line]) + ws_r
    m_lt = _LEAD_TRAIL_RE.match(core_line)
    if m_lt:
        lead, mid, trail = m_lt.group(1), m_lt.group(2), m_lt.group(3)
        if mid in FULL_GLOSSARY:
            return ws_l + lead + _post_en(FULL_GLOSSARY[mid]) + trail + ws_r

    # 2. Dinamik regex şablonları (tam satır)
    for rx, repl in i18n_glossary_engine.REGEX_PATTERNS:
        if rx.search(core_line):
            converted = rx.sub(repl, core_line)
            return ws_l + _post_en(converted) + ws_r

    # 3. Markdown kalın (**...**) alt parçalarını önce kendi içinde çevir
    work = core_line
    if "**" in work:
        work = _BOLD_SEG_RE.sub(lambda bm: f"**{_translate_single_line(bm.group(1))}**", work)

    # 4. Çok kelimeli güvenli deyim sözlüğü
    pattern, table = _get_compiled_phrases()
    work = pattern.sub(lambda m: table[m.group(0)], work)
    return ws_l + _post_en(work) + ws_r


def _translate_plain_block(text: str) -> str:
    if "\n" not in text:
        return _translate_single_line(text)
    return "\n".join(_translate_single_line(ln) for ln in text.split("\n"))


def _translate_html_aware(s: str) -> str:
    """HTML/CSS/SVG bloklarını bozmadan yalnızca metin düğümlerini çevirir."""
    out_blocks: list[str] = []
    for block in _SKIP_HTML_BLOCK_RE.split(s):
        if not block:
            continue
        low = block.lstrip()[:6].lower()
        if low.startswith("<style") or low.startswith("<svg"):
            out_blocks.append(block)
            continue
        parts = _HTML_TAG_RE.split(block)
        for idx, part in enumerate(parts):
            if idx % 2 == 1 or not part or not part.strip():
                out_blocks.append(part)
            else:
                had_entity = "&" in part and ";" in part
                unesc = _html.unescape(part)
                tr_part = _translate_plain_block(unesc)
                if had_entity or "<" in s:
                    tr_part = _html.escape(tr_part, quote=False)
                out_blocks.append(tr_part)
    return "".join(out_blocks)


@functools.lru_cache(maxsize=32000)
def _translate_en(s: str) -> str:
    if "<" in s and ">" in s and _HTML_TAG_RE.search(s):
        return _translate_html_aware(s)
    return _translate_plain_block(s)


# --------------------------------------------------------------------------- dil durumu
_RUNTIME_LANG = DEFAULT_LANG


def get_lang() -> str:
    try:
        import streamlit as st

        lang = st.session_state.get("lang")
        if lang in LANGS:
            return lang
    except Exception:
        pass
    return _RUNTIME_LANG


def set_runtime_lang(lang: str) -> None:
    """Oturum dışı kod (dışa aktarma, sayı biçimi) için geçerli dili kaydeder."""
    global _RUNTIME_LANG
    _RUNTIME_LANG = lang if lang in LANGS else DEFAULT_LANG
    try:
        from utils import helpers

        helpers.NUM_LANG = _RUNTIME_LANG
    except Exception:
        pass


def tr_text(s: Any, lang: str | None = None) -> Any:
    """Cümle/parça düzeyinde çeviri. Türkçe modda metni aynen döndürür."""
    if not isinstance(s, str) or not s:
        return s
    lang = lang or get_lang()
    if lang != "en":
        return s
    return _translate_en(s)


def tr_option(s: Any, lang: str | None = None, agg: bool = False) -> Any:
    """Seçenek etiketi için yalnızca UI seçeneklerini çevirir (kullanıcı sütun adlarına dokunmaz)."""
    if not isinstance(s, str) or not s:
        return s
    lang = lang or get_lang()
    if lang != "en":
        return s
    if s in OPTION_EXTRA:
        return OPTION_EXTRA[s]
    if agg and s in AGG_OPTIONS:
        return AGG_OPTIONS[s]
    # Hata Dedektörü vb. dinamik seçenek satırları
    for rx, repl in i18n_glossary_engine.REGEX_PATTERNS:
        if rx.search(s):
            return _post_en(rx.sub(repl, s))
    m = re.match(rf"^([^{_ALPHA}0-9]*)(.*?)$", s, flags=re.S)
    prefix, core = (m.group(1), m.group(2)) if m else ("", s)
    if agg and core in AGG_OPTIONS:
        return prefix + AGG_OPTIONS[core]
    if core in OPTION_EXTRA:
        return prefix + OPTION_EXTRA[core]
    if core in PHRASE_GLOSSARY and (" " in core or len(core) > 12):
        return prefix + PHRASE_GLOSSARY[core]
    return s


def t(tr_s: str, en_s: str | None = None) -> str:
    """Kod içinde iki dilli metin gerektiğinde: ``t("Merhaba", "Hello")``."""
    if get_lang() == "en":
        return en_s if en_s is not None else _translate_en(tr_s)
    return tr_s


# --------------------------------------------------------------------------- Kompakt Sidebar Alt Dil Anahtarı
LANG_CSS = """
<style>
.sb-footer-ver{
  font-family:'JetBrains Mono',monospace;
  font-size:11px;
  font-variant-numeric:tabular-nums;
  color:#71717A;
  line-height:26px;
  white-space:nowrap;
}
.st-key-lang_btn_tr button,
.st-key-lang_btn_en button{
  min-height:26px !important;
  height:26px !important;
  padding:0 8px !important;
  font-family:'JetBrains Mono',monospace !important;
  font-size:11px !important;
  font-weight:600 !important;
  letter-spacing:.04em !important;
  border-radius:6px !important;
}
.st-key-lang_btn_tr button[kind="primary"],
.st-key-lang_btn_en button[kind="primary"],
.st-key-lang_btn_tr button[data-testid="stBaseButton-primary"],
.st-key-lang_btn_en button[data-testid="stBaseButton-primary"]{
  background:#FAFAFA !important;
  border:1px solid #FAFAFA !important;
  color:#09090B !important;
}
.st-key-lang_btn_tr button[kind="primary"] p,
.st-key-lang_btn_tr button[kind="primary"] span,
.st-key-lang_btn_tr button[kind="primary"] div,
.st-key-lang_btn_en button[kind="primary"] p,
.st-key-lang_btn_en button[kind="primary"] span,
.st-key-lang_btn_en button[kind="primary"] div,
.st-key-lang_btn_tr button[data-testid="stBaseButton-primary"] p,
.st-key-lang_btn_tr button[data-testid="stBaseButton-primary"] span,
.st-key-lang_btn_tr button[data-testid="stBaseButton-primary"] div,
.st-key-lang_btn_en button[data-testid="stBaseButton-primary"] p,
.st-key-lang_btn_en button[data-testid="stBaseButton-primary"] span,
.st-key-lang_btn_en button[data-testid="stBaseButton-primary"] div{
  color:#09090B !important;
}
</style>
"""


def init_language() -> str:
    """Oturumda dili başlatır (``?lang=`` sorgu parametresi desteklenir)."""
    import streamlit as st

    if st.session_state.get("lang") not in LANGS:
        q = None
        try:
            q = st.query_params.get("lang")
        except Exception:
            pass
        st.session_state["lang"] = q if q in LANGS else DEFAULT_LANG
    lang = st.session_state["lang"]
    set_runtime_lang(lang)
    return lang


def set_language(code: str) -> None:
    """Aktif dili değiştirir ve sorgu parametresini günceller."""
    import streamlit as st

    if code not in LANGS:
        return
    st.session_state["lang"] = code
    set_runtime_lang(code)
    try:
        st.query_params["lang"] = code
    except Exception:
        pass


def render_sidebar_footer(version: str) -> None:
    """Sol menünün en alt satırına versiyon bilgisi yanında kompakt TR / EN anahtarı çizer."""
    import streamlit as st

    cur = get_lang()
    c_ver, c_tr, c_en = st.columns([1.4, 0.85, 0.85], gap="small")
    with c_ver:
        st.markdown(f'<div class="sb-footer-ver">v{version}</div>', unsafe_allow_html=True)
    with c_tr:
        st.button(
            "TR",
            key="lang_btn_tr",
            type="primary" if cur == "tr" else "secondary",
            width="stretch",
            help="Türkçe",
            on_click=set_language,
            args=("tr",),
        )
    with c_en:
        st.button(
            "EN",
            key="lang_btn_en",
            type="primary" if cur == "en" else "secondary",
            width="stretch",
            help="English",
            on_click=set_language,
            args=("en",),
        )


def render_language_selector() -> None:
    """Geriye dönük uyumluluk için alt segment dil seçicisini çağırır."""
    import config

    render_sidebar_footer(config.APP_VERSION)


# --------------------------------------------------------------------------- tablo başlıkları
HDR_KEYS = {
    "Önem", "Hata Türü", "İlgili Sütun", "Etkilenen Kayıt", "Güven (%)", "Önerilen Çözüm", "Algılanan Tür",
    "Saklanan Tür", "Güven", "Eksik (%)", "Benzersiz", "Önerilen Dönüşüm", "Mevcut Sütun", "Önerilen Başlık",
    "Uygula", "Analiz Gerekçesi", "Örnek Değerler", "Orijinal Sütun", "Hedef Ortak Sütun", "Eşleşme Nedeni",
    "Dosya Adı", "Durum", "Sayfa", "Kayıt Sayısı", "Tespit Edilen Hata", "Temizlenen Öğe", "Kalite (Önce)",
    "Kalite (Sonra)", "Açıklama", "Hata Örnekleri", "Güven Puanı (%)", "Düzeltme Öncesi", "Düzeltme Sonrası",
    "Excel Satırı", "Sorun", "Neden", "Öneri", "Bileşen", "Puan", "Maks", "Maksimum", "Başarı %", "Sütun A",
    "Sütun B", "Benzerlik", "Dolu Hücre", "Eksik Hücre", "Eksik Oran (%)", "Biçim/Tür Hatası", "Aykırı Değer",
    "İstatistik", "Alt sınır", "Üst sınır", "Oran %", "Bütünlük Kuralı", "Detay", "Std Sapma", "Dolu Adet",
    "Mevcut ad", "Yeni ad", "Önizleme", "Korelasyon (r)", "Sütun", "Değer", "Adet", "Aykırı", "Ortalama",
    "Medyan", "Kalite Puanı", "Sütun Türü", "Sütun Sayısı", "Sütun adı", "Kritik", "Zaman", "İşlem", "Kategori",
    "Etkilenen", "Tablo", "Satır", "Eski değer",
}
HDR_EXTRA = {
    "Sayfa": "Sheets", "Sütun": "Column", "Değer": "Value", "Adet": "Count", "Aykırı": "Outliers",
    "Maks": "Max", "Maksimum": "Max", "Ortalama": "Mean", "Medyan": "Median", "Kayıt Sayısı": "Record Count",
    "Eksik (%)": "Missing (%)", "Benzersiz": "Unique", "Mevcut ad": "Current name", "Yeni ad": "New name",
    "Kalite Puanı": "Quality Score", "Önem": "Severity", "Güven": "Confidence", "Puan": "Score",
    "Uygula": "Apply", "Durum": "Status", "Detay": "Detail", "Neden": "Reason", "Öneri": "Suggestion",
    "Açıklama": "Description", "Sorun": "Issue", "Bileşen": "Component", "İstatistik": "Statistic",
    "Zaman": "Time", "İşlem": "Operation", "Kategori": "Category", "Etkilenen": "Affected", "Tablo": "Table",
    "Satır": "Row", "Eski değer": "Previous value",
}
CELL_COLS = {
    "Durum", "Önem", "Hata Türü", "Önerilen Çözüm", "Analiz Gerekçesi", "Eşleşme Nedeni", "Sorun", "Neden",
    "Öneri", "Açıklama", "Bütünlük Kuralı", "Detay", "Önerilen Dönüşüm", "Düzeltme Sonrası", "Düzeltme Öncesi",
    "Algılanan Tür", "Bileşen", "İstatistik", "İşlem", "Kategori",
}


def _hdr_label(col: str) -> str:
    return HDR_EXTRA.get(col) or FULL_GLOSSARY.get(col) or _translate_en(col)


def _is_ui_table(df) -> bool:
    cols = [c for c in getattr(df, "columns", []) if isinstance(c, str)]
    if not cols or len(cols) != len(df.columns):
        return False
    hits = sum(1 for c in cols if c in HDR_KEYS)
    if len(cols) == 1:
        return cols[0] in ("Önizleme", "Bilgi")
    return hits >= 2 and hits / len(cols) >= 0.6


# --------------------------------------------------------------------------- plotly
def _tr_title(obj) -> None:
    try:
        txt = obj.title.text
        if isinstance(txt, str) and txt:
            obj.title.text = tr_text(txt)
    except Exception:
        pass


def translate_figure(fig, lang: str | None = None):
    """Plotly şekli üzerindeki başlık/eksen/ek açıklama metinlerini (yerinde) çevirir."""
    lang = lang or get_lang()
    if lang != "en" or fig is None or not hasattr(fig, "layout"):
        return fig
    try:
        L = fig.layout
        _tr_title(L)
        for name in list(L):
            if isinstance(name, str) and (name.startswith("xaxis") or name.startswith("yaxis") or name == "legend"):
                _tr_title(L[name])
        for ann in L.annotations or ():
            if isinstance(ann.text, str):
                ann.text = tr_text(ann.text)
        for tr_ in fig.data:
            nm = getattr(tr_, "name", None)
            if isinstance(nm, str) and nm in ("Normal", "Aykırı", "Eğilim Doğrusu", "Gözlem", "Normal Referans", "Ortalama", "Medyan"):
                tr_.name = tr_text(nm)
            if tr_.type == "heatmap" and tr_.x is not None:
                xs = list(tr_.x)
                if xs and all(isinstance(v, str) for v in xs):
                    tr_.x = [FULL_GLOSSARY.get(v, v) for v in xs]
            if tr_.type == "bar" and getattr(tr_, "orientation", None) == "h" and tr_.y is not None:
                ys = list(tr_.y)
                if ys and all(isinstance(v, str) for v in ys):
                    tr_.y = [tr_text(v) if v in FULL_GLOSSARY or v in EXACT_ONLY else v for v in ys]
            if tr_.type == "pie" and tr_.labels is not None:
                tr_.labels = ["Other" if v == "Diğer" else v for v in tr_.labels]
    except Exception:
        pass
    return fig


def localize_dashboard(d, lang: str | None = None):
    """Dashboard nesnesinin KPI, yorum ve grafik metinlerini (yerinde) çevirir."""
    lang = lang or get_lang()
    if lang != "en" or d is None:
        return d
    try:
        d.title = tr_text(d.title, lang)
        for k in d.kpis:
            for f in ("label", "sub", "delta"):
                if isinstance(k.get(f), str):
                    k[f] = tr_text(k[f], lang)
        for ins in d.insights:
            ins["text"] = tr_text(ins.get("text", ""), lang)
        for cat in getattr(d, "top_categories", []) or []:
            if cat.get("metric") == "Kayıt":
                cat["metric"] = "Records"
        d.notes = [tr_text(n, lang) for n in d.notes]
        for ch in d.charts:
            ch.title = tr_text(ch.title, lang)
            ch.description = tr_text(ch.description, lang)
            ch.insight = tr_text(ch.insight, lang)
            translate_figure(ch.fig, lang)
    except Exception:
        pass
    return d


# --------------------------------------------------------------------------- Streamlit katmanı
_PATCHED = False

_TEXT_PARAMS: dict[str, tuple[str, ...]] = {
    "markdown": ("body", "help"), "caption": ("body", "help"), "text": ("body", "help"),
    "title": ("body", "help"), "header": ("body", "help"), "subheader": ("body", "help"),
    "info": ("body",), "warning": ("body",), "error": ("body",), "success": ("body",), "toast": ("body",),
    "button": ("label", "help"), "download_button": ("label", "help"), "link_button": ("label", "help"),
    "checkbox": ("label", "help"), "toggle": ("label", "help"),
    "radio": ("label", "help"), "selectbox": ("label", "help", "placeholder"),
    "multiselect": ("label", "help", "placeholder"), "select_slider": ("label", "help"),
    "segmented_control": ("label", "help"), "pills": ("label", "help"),
    "text_input": ("label", "help", "placeholder"), "text_area": ("label", "help", "placeholder"),
    "number_input": ("label", "help", "placeholder"), "slider": ("label", "help"),
    "date_input": ("label", "help"), "time_input": ("label", "help"), "file_uploader": ("label", "help"),
    "metric": ("label", "help"), "expander": ("label",), "popover": ("label", "help"),
    "progress": ("text",), "status": ("label",), "form_submit_button": ("label", "help"),
}
_OPTION_WIDGETS = ("radio", "selectbox", "multiselect", "select_slider", "segmented_control", "pills")
_LANG_BTN_KEYS = {"lang_btn_tr", "lang_btn_en"}


def _param_positions(func: Callable) -> dict[str, int]:
    try:
        params = [p for p in inspect.signature(func).parameters if p != "self"]
    except (TypeError, ValueError):
        return {}
    return {name: i for i, name in enumerate(params)}


def _wrap_text_method(name: str, orig: Callable, params: tuple[str, ...]) -> Callable:
    pos = _param_positions(orig)
    is_option = name in _OPTION_WIDGETS

    @functools.wraps(orig)
    def wrapper(self, *args, **kwargs):
        if get_lang() != "en":
            return orig(self, *args, **kwargs)
        wkey = kwargs.get("key")
        if wkey in _LANG_BTN_KEYS:
            return orig(self, *args, **kwargs)

        args = list(args)
        label_tr = None
        for p in params:
            i = pos.get(p)
            if i is not None and i < len(args) and isinstance(args[i], str):
                if p in ("label", "body"):
                    label_tr = args[i]
                args[i] = tr_text(args[i])
            elif p in kwargs and isinstance(kwargs[p], str):
                if p in ("label", "body"):
                    label_tr = kwargs[p]
                kwargs[p] = tr_text(kwargs[p])

        if is_option:
            is_agg = bool(label_tr) and (
                label_tr.strip() in ("İşlev", "Özetleme İşlevi") or label_tr.strip().endswith("için işlev")
            )
            ff_i = pos.get("format_func")
            user_ff = None
            if ff_i is not None and ff_i < len(args):
                user_ff = args[ff_i]
            elif "format_func" in kwargs:
                user_ff = kwargs["format_func"]
            if user_ff is not None and user_ff is not str:
                def new_ff(o, _f=user_ff):
                    r = _f(o)
                    return tr_text(r) if isinstance(r, str) else r
            else:
                def new_ff(o, _agg=is_agg):
                    return tr_option(o, agg=_agg) if isinstance(o, str) else str(o)
            if ff_i is not None and ff_i < len(args):
                args[ff_i] = new_ff
            else:
                kwargs["format_func"] = new_ff
        return orig(self, *args, **kwargs)

    return wrapper


def _wrap_tabs(orig: Callable) -> Callable:
    @functools.wraps(orig)
    def wrapper(self, tabs, *args, **kwargs):
        if get_lang() == "en":
            tabs = [tr_text(x) if isinstance(x, str) else x for x in tabs]
        return orig(self, tabs, *args, **kwargs)

    return wrapper


def _wrap_write(orig: Callable) -> Callable:
    @functools.wraps(orig)
    def wrapper(self, *args, **kwargs):
        if get_lang() == "en":
            args = tuple(tr_text(a) if isinstance(a, str) else a for a in args)
        return orig(self, *args, **kwargs)

    return wrapper


def _localize_table(df, kwargs: dict, editable: bool):
    """UI tablolarının başlıklarını (column_config etiketi) ve açıklama hücrelerini çevirir."""
    import pandas as pd
    import streamlit as st

    if not isinstance(df, pd.DataFrame) or not _is_ui_table(df):
        return df, kwargs
    kwargs = dict(kwargs)
    cc = dict(kwargs.get("column_config") or {})
    for c in df.columns:
        if c in HDR_KEYS and c not in cc:
            cc[c] = st.column_config.Column(label=_hdr_label(c))
    kwargs["column_config"] = cc
    cell_cols = [c for c in df.columns if c in CELL_COLS and not pd.api.types.is_numeric_dtype(df[c])]
    if cell_cols and not editable:
        df = df.copy()
        for c in cell_cols:
            df[c] = df[c].map(lambda v: tr_text(v) if isinstance(v, str) else v)
    elif cell_cols and editable:
        disabled_cols = set(kwargs.get("disabled") or ())
        ro_cols = [c for c in cell_cols if c in disabled_cols]
        if ro_cols:
            df = df.copy()
            for c in ro_cols:
                df[c] = df[c].map(lambda v: tr_text(v) if isinstance(v, str) else v)
    return df, kwargs


def _wrap_dataframe(orig: Callable, editable: bool) -> Callable:
    @functools.wraps(orig)
    def wrapper(self, data=None, *args, **kwargs):
        if get_lang() == "en":
            try:
                data, kwargs = _localize_table(data, kwargs, editable)
            except Exception:
                pass
        return orig(self, data, *args, **kwargs)

    return wrapper


def _wrap_plotly(orig: Callable) -> Callable:
    @functools.wraps(orig)
    def wrapper(self, figure_or_data, *args, **kwargs):
        if get_lang() == "en":
            translate_figure(figure_or_data)
        return orig(self, figure_or_data, *args, **kwargs)

    return wrapper


def _wrap_spinner(orig: Callable) -> Callable:
    @functools.wraps(orig)
    def wrapper(text="In progress...", *args, **kwargs):
        if get_lang() == "en" and isinstance(text, str):
            text = tr_text(text)
        return orig(text, *args, **kwargs)

    return wrapper


def patch_streamlit() -> None:
    """Streamlit metin çağrılarını dil duyarlı hale getirir (idempotent)."""
    global _PATCHED
    if _PATCHED:
        return
    import streamlit as st
    from streamlit.delta_generator import DeltaGenerator

    main_dg = st._main
    for name, params in _TEXT_PARAMS.items():
        orig = getattr(DeltaGenerator, name, None)
        if orig is None:
            continue
        setattr(DeltaGenerator, name, _wrap_text_method(name, orig, params))
    for name, wrapper_factory in (
        ("tabs", _wrap_tabs), ("write", _wrap_write), ("plotly_chart", _wrap_plotly),
    ):
        orig = getattr(DeltaGenerator, name, None)
        if orig is not None:
            setattr(DeltaGenerator, name, wrapper_factory(orig))
    for name, editable in (("dataframe", False), ("data_editor", True)):
        orig = getattr(DeltaGenerator, name, None)
        if orig is not None:
            setattr(DeltaGenerator, name, _wrap_dataframe(orig, editable))

    for name in list(_TEXT_PARAMS) + ["tabs", "write", "plotly_chart", "dataframe", "data_editor"]:
        if hasattr(DeltaGenerator, name) and hasattr(st, name):
            try:
                setattr(st, name, getattr(main_dg, name))
            except Exception:
                pass
    if hasattr(st, "spinner"):
        st.spinner = _wrap_spinner(st.spinner)
    _PATCHED = True
