"""EXCEL MASTER PRO - merkezi yapılandırma."""
from __future__ import annotations

from pathlib import Path

APP_NAME = "EXCEL MASTER PRO"
APP_VERSION = "2.1.0"

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"
ORIGINALS_DIR = OUTPUT_DIR / "originals"      # yüklenen dosyaların değişmez kopyaları
EXPORTS_DIR = OUTPUT_DIR / "exports"
LOGS_DIR = OUTPUT_DIR / "logs"
TEMP_DIR = OUTPUT_DIR / ".tmp"
HISTORY_DB = OUTPUT_DIR / "history.db"
SAMPLES_DIR = BASE_DIR / "samples"

for _d in (OUTPUT_DIR, ORIGINALS_DIR, EXPORTS_DIR, LOGS_DIR, TEMP_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# --- Dosya desteği ---------------------------------------------------------
SUPPORTED_EXTENSIONS = {
    ".xlsx", ".xls", ".xlsm", ".csv", ".tsv", ".ods", ".txt", ".json", ".parquet",
}
MAX_UPLOAD_MB = 500

# --- Performans ------------------------------------------------------------
LARGE_FILE_MB = 25                 # bu boyutun üstü "büyük dosya" kabul edilir
CSV_CHUNK_ROWS = 200_000
MAX_ROWS_IN_MEMORY = 3_000_000     # bunun üstünde dosya örneklenir
ANALYSIS_SAMPLE_ROWS = 200_000     # ağır analizlerde (korelasyon, IsolationForest) örneklem
CHART_SAMPLE_ROWS = 20_000         # scatter vb. grafiklerde örneklem

# --- Temizleme -------------------------------------------------------------
OUTLIER_IQR_FACTOR = 1.5
OUTLIER_Z_THRESHOLD = 3.5
EMPTY_COLUMN_THRESHOLD = 1.0       # %100 boş sütun
CATEGORY_MAX_UNIQUE_RATIO = 0.5
CATEGORY_MAX_UNIQUE = 100
FUZZY_MATCH_CUTOFF = 0.88
DAYFIRST = True                    # gg/aa/yyyy (Türkiye varsayılanı)

# --- Arayüz (Modern SaaS BI Renk Sistemi) ----------------------------------
PALETTE = {
    "bg": "#070E1B",
    "navy": "#0A1426",
    "navy_light": "#111F36",
    "card": "#101D33",
    "card_alt": "#152642",
    "border": "#1E3456",
    "blue": "#3B82F6",
    "blue_light": "#22D3EE",
    "turquoise": "#06B6D4",
    "text": "#F1F5F9",
    "muted": "#94A3B8",
    "good": "#10B981",
    "warn": "#F59E0B",
    "bad": "#EF4444",
    "critical": "#F43F5E",
    "purple": "#8B5CF6",
}
CHART_COLORS = [
    "#3B82F6", "#06B6D4", "#10B981", "#8B5CF6", "#F59E0B",
    "#EC4899", "#EF4444", "#22D3EE", "#14B8A6", "#6366F1",
]

MENU_ITEMS = [
    "Genel Bakış",
    "Veri Önizleme",
    "Veri Kalitesi",
    "Hata Dedektörü",
    "Otomatik Temizleme",
    "Veri Analizi",
    "Grafikler",
    "Raporlama",
    "Toplu İşlem",
    "İşlem Geçmişi",
    "Ayarlar",
]
