"""Yükleme güvenliği: uzantı + içerik (magic byte) doğrulaması, makro ve zip-bomb tespiti.

Makrolar ASLA çalıştırılmaz; dosyalar yalnızca veri olarak okunur.
"""
from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import config
from utils.validators import safe_filename

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_MAGIC = b"PK\x03\x04"
PARQUET_MAGIC = b"PAR1"
MAX_UNCOMPRESSED_MB = 4096
MAX_COMPRESSION_RATIO = 300


@dataclass
class ValidationResult:
    ok: bool = True
    name: str = ""
    extension: str = ""
    detected_kind: str = ""          # zip | ole | parquet | json | text | empty
    size_bytes: int = 0
    has_macros: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _inspect_zip(path: Path, res: ValidationResult) -> None:
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            total = sum(i.file_size for i in zf.infolist())
            comp = max(1, sum(i.compress_size for i in zf.infolist()))
            if total > MAX_UNCOMPRESSED_MB * 1024 * 1024 or total / comp > MAX_COMPRESSION_RATIO and total > 50 * 1024 * 1024:
                res.errors.append("Dosya şüpheli derecede yüksek sıkıştırma oranına sahip (zip-bomb riski); reddedildi.")
            if any(n.lower().endswith("vbaproject.bin") for n in names):
                res.has_macros = True
                res.warnings.append("Dosyada VBA makrosu bulundu. Makrolar çalıştırılmaz, yalnızca veriler okunur.")
            if any("externallinks" in n.lower() for n in names):
                res.warnings.append("Dosyada harici bağlantılar var; bağlantılar takip edilmez.")
    except zipfile.BadZipFile:
        res.errors.append("Dosya geçerli bir ZIP/OOXML paketi değil (bozuk olabilir).")


def validate_file(path: str | Path, original_name: str | None = None) -> ValidationResult:
    path = Path(path)
    name = safe_filename(original_name or path.name)
    res = ValidationResult(name=name, extension=Path(name).suffix.lower())
    try:
        res.size_bytes = path.stat().st_size
        if res.extension not in config.SUPPORTED_EXTENSIONS:
            res.errors.append(f"Desteklenmeyen uzantı: '{res.extension or '(yok)'}'. "
                              f"Desteklenenler: {', '.join(sorted(config.SUPPORTED_EXTENSIONS))}")
        if res.size_bytes == 0:
            res.detected_kind = "empty"
            res.errors.append("Dosya 0 bayt (tamamen boş).")
        elif res.size_bytes > config.MAX_UPLOAD_MB * 1024 * 1024:
            res.errors.append(f"Dosya boyutu sınırı aşıldı (en fazla {config.MAX_UPLOAD_MB} MB).")
        if res.errors:
            res.ok = False
            return res

        with open(path, "rb") as f:
            head = f.read(4096)
        if head.startswith(ZIP_MAGIC):
            res.detected_kind = "zip"
            _inspect_zip(path, res)
        elif head.startswith(OLE_MAGIC):
            res.detected_kind = "ole"
        elif head.startswith(PARQUET_MAGIC):
            res.detected_kind = "parquet"
        else:
            stripped = head.lstrip(b"\xef\xbb\xbf \t\r\n")
            res.detected_kind = "json" if stripped[:1] in (b"{", b"[") else "text"
            if head.count(b"\x00") > len(head) * 0.3 and not head.startswith((b"\xff\xfe", b"\xfe\xff")):
                res.errors.append("Dosya içeriği ikili (binary) görünüyor; metin tabanlı bir veri dosyası değil.")

        ext, kind = res.extension, res.detected_kind
        if not res.errors:
            if ext in (".xlsx", ".xlsm", ".ods") and kind != "zip":
                if kind == "ole":
                    res.warnings.append("Uzantı XLSX/ODS ama içerik eski OLE biçimi (XLS veya şifreli dosya). "
                                        "Alternatif okuyucu denenecek.")
                else:
                    res.warnings.append("Uzantı ile dosya içeriği uyuşmuyor; metin olarak okunmaya çalışılacak.")
            elif ext == ".xls" and kind == "zip":
                res.warnings.append("Uzantı XLS ama içerik XLSX paketi; uygun okuyucu otomatik seçilecek.")
            elif ext == ".xls" and kind == "text":
                res.warnings.append("Uzantı XLS ama içerik metin/HTML olabilir; alternatif okuyucu denenecek.")
            elif ext == ".parquet" and kind != "parquet":
                res.errors.append("Uzantı Parquet ama içerik Parquet biçiminde değil.")
            elif ext in (".csv", ".tsv", ".txt") and kind in ("zip", "ole", "parquet"):
                res.errors.append("Uzantı metin tabanlı ama içerik ikili bir dosya biçimi; uzantı sahte olabilir.")
            elif ext == ".json" and kind not in ("json",):
                res.errors.append("Uzantı JSON ama içerik JSON biçiminde başlamıyor.")
        res.ok = not res.errors
    except Exception as e:  # doğrulama asla çökmemeli
        res.ok = False
        res.errors.append(f"Doğrulama sırasında hata: {type(e).__name__}")
    return res


def validate_json_text(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except Exception:
        return False
