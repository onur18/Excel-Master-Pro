"""Toplu Excel Dosyası İşleme Motoru (Phase 2 — Bölüm 4).

* MOD 1: Birden fazla dosyayı ayrı ayrı analiz eder, güvenli şekilde temizler ve raporlar.
* MOD 2: Farklı adlandırılmış eşdeğer sütunları (ör. müşteri_adı / müşteri adı / Customer Name)
         akıllı eşleştirme ile hizalar, kullanıcı onayından sonra kaynak dosya adını koruyarak
         ortak bir Excel tablosunda birleştirir.
* Hata izolasyonu: Bir dosyadaki okuma/işleme hatası diğer dosyaların işlenmesini ASLA durdurmaz.
"""
from __future__ import annotations

import io
import re
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable

import pandas as pd

import config
from core.cleaning_engine import CleaningEngine, backup_original
from core.column_detector import canonical_column_concept, detect_all
from core.data_analyzer import analyze
from core.error_detector import detect_errors
from core.file_reader import ReadResult, read_file
from exporters.excel_exporter import export_excel
from utils.helpers import ascii_fold, make_unique, tr_lower, tr_title
from utils.logger import get_logger
from utils.validators import safe_filename

log = get_logger("batch_processor")
ProgressFn = Callable[[float, str], None]


@dataclass
class BatchFileItem:
    filename: str
    status: str                         # "Başarılı" | "Hatalı"
    sheets_read: int = 0
    rows: int = 0
    cols: int = 0
    cleaned_records: int = 0
    detected_errors: int = 0
    quality_before: float = 0.0
    quality_after: float = 0.0
    message: str = ""


@dataclass
class BatchInspection:
    """Birleştirme (MOD 2) öncesinde dosyaların okunmuş tabloları ve önerilen sütun eşleştirmesi."""
    frames: dict[str, pd.DataFrame] = field(default_factory=dict)          # table_id -> df
    file_map: dict[str, tuple[str, str]] = field(default_factory=dict)     # table_id -> (filename, sheet)
    proposals: list[dict] = field(default_factory=list)
    file_errors: dict[str, str] = field(default_factory=dict)              # filename -> hata mesajı
    total_files: int = 0


@dataclass
class BatchResult:
    mode: str                           # "mode1" | "mode2"
    total_files: int = 0
    succeeded_files: int = 0
    failed_files: int = 0
    total_rows: int = 0
    cleaned_records: int = 0
    detected_errors: int = 0
    elapsed_seconds: float = 0.0
    file_summaries: list[BatchFileItem] = field(default_factory=list)
    merged_df: pd.DataFrame | None = None
    artifacts: dict[str, bytes] = field(default_factory=dict)              # zip içi dosya_yolu -> bytes

    def summary_dataframe(self) -> pd.DataFrame:
        if not self.file_summaries:
            return pd.DataFrame()
        return pd.DataFrame([
            {
                "Dosya Adı": f.filename,
                "Durum": f.status,
                "Sayfa": f.sheets_read,
                "Kayıt Sayısı": f.rows,
                "Sütun": f.cols,
                "Tespit Edilen Hata": f.detected_errors,
                "Temizlenen Öğe": f.cleaned_records,
                "Kalite (Önce)": round(f.quality_before, 1),
                "Kalite (Sonra)": round(f.quality_after, 1),
                "Açıklama": f.message,
            }
            for f in self.file_summaries
        ])

    def build_zip(self) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for arc_name, payload in self.artifacts.items():
                if payload:
                    zf.writestr(arc_name, payload)
        return buf.getvalue()


def _fold_alnum(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", ascii_fold(tr_lower(str(name))))


def _compatible_kinds(k1: str, k2: str) -> bool:
    if k1 == k2 or "empty" in (k1, k2):
        return True
    num_g = {"numeric", "integer", "currency", "percent", "mixed"}
    txt_g = {"text", "category", "email", "phone", "id"}
    if k1 in num_g and k2 in num_g:
        return True
    if k1 in txt_g and k2 in txt_g:
        return True
    return False


def propose_batch_column_mapping(frames: dict[str, pd.DataFrame]) -> list[dict]:
    """Birden fazla tablodaki benzer/eş anlamlı sütunları tespit edip ortak sütun eşleştirmesi önerir.

    Örnek: ``müşteri_adı``, ``müşteri adı``, ``Customer Name`` -> ``Müşteri Adı``.
    """
    if not frames:
        return []

    # Ortak grup havuzu: [{key, label, folded, kind, members}]
    groups: list[dict] = []
    proposals: list[dict] = []

    for tbl_name, df in frames.items():
        types = detect_all(df)
        for col in df.columns:
            col_s = str(col)
            folded = _fold_alnum(col_s)
            concept_key, concept_label = canonical_column_concept(col_s)
            ckind = types[col].kind if col in types else "text"

            matched_group = None
            conf = 100
            reason = "Doğrudan aynı sütun adı"

            # 1. Birebir katlanmış eşleşme (müşteri_adı == müşteri adı == Musteri Adi)
            for g in groups:
                if folded and g["folded"] == folded:
                    matched_group = g
                    conf = 98 if g["raw_first"] != col_s else 100
                    reason = "Birebir ad eşleşmesi" if g["raw_first"] == col_s else "Boşluk / büyük-küçük harf / Türkçe karakter eşleşmesi"
                    break

            # 2. Kavramsal / çok dilli eş anlamlı eşleşme (müşteri_adı <-> Customer Name)
            if matched_group is None and concept_key is not None:
                for g in groups:
                    if g["concept_key"] == concept_key and _compatible_kinds(g["kind"], ckind):
                        matched_group = g
                        conf = 92
                        reason = f"Eş anlamlı kavram eşleşmesi ({concept_key})"
                        break

            # 3. Bulanık (fuzzy) ad benzerliği + veri türü uyumu
            if matched_group is None and len(folded) >= 4:
                best_ratio, best_g = 0.0, None
                for g in groups:
                    if not _compatible_kinds(g["kind"], ckind):
                        continue
                    r = SequenceMatcher(None, folded, g["folded"]).ratio()
                    if r >= 0.85 and r > best_ratio:
                        best_ratio, best_g = r, g
                if best_g is not None:
                    matched_group = best_g
                    conf = int(round(best_ratio * 100))
                    reason = f"Yüksek yazım benzerliği (%{conf})"

            if matched_group is None:
                # Yeni grup oluştur; standart kavram etiketi varsa okunabilir ortak ad olarak kullan
                canonical_target = concept_label if concept_label else (
                    tr_title(col_s.replace("_", " ").strip()) if "_" in col_s else col_s.strip()
                )
                # Aynı hedef ad başka grupta varsa tekilleştir
                existing_targets = {g["target"] for g in groups}
                if canonical_target in existing_targets:
                    canonical_target = f"{canonical_target} ({col_s})"
                matched_group = {
                    "concept_key": concept_key,
                    "folded": folded,
                    "raw_first": col_s,
                    "target": canonical_target,
                    "kind": ckind,
                }
                groups.append(matched_group)
                if concept_label and ascii_fold(tr_lower(concept_label)) != ascii_fold(tr_lower(col_s)):
                    conf = 94
                    reason = f"Standart alan algılandı ({concept_label})"

            proposals.append({
                "Tablo": tbl_name,
                "Orijinal Sütun": col_s,
                "Hedef Ortak Sütun": matched_group["target"],
                "Güven (%)": conf,
                "Eşleşme Nedeni": reason,
                "Veri Türü": ckind,
            })

    return proposals


def inspect_batch_files(
    file_entries: list[tuple[Path, str]],
    progress: ProgressFn | None = None,
) -> BatchInspection:
    """Toplu dosyaları hata izolasyonuyla okur ve MOD 2 için sütun eşleştirme önerilerini hazırlar."""
    insp = BatchInspection(total_files=len(file_entries))
    for idx, (path, disp_name) in enumerate(file_entries):
        if progress:
            progress(idx / max(1, len(file_entries)), f"Okunuyor: {disp_name}")
        try:
            res: ReadResult = read_file(path, disp_name)
            if not res.ok:
                err_txt = " | ".join(res.errors) if res.errors else "Dosyada okunabilir tablo bulunamadı."
                insp.file_errors[disp_name] = err_txt
                continue
            try:
                backup_original(path, disp_name)
            except Exception:
                pass
            for sname, df in res.sheets.items():
                tid = disp_name if len(res.sheets) == 1 else f"{disp_name} › {sname}"
                if tid in insp.frames:
                    tid = f"{tid} ({len(insp.frames) + 1})"
                insp.frames[tid] = df
                insp.file_map[tid] = (disp_name, sname)
        except Exception as e:
            log.exception("Toplu dosya inceleme hatası (%s): %s", disp_name, type(e).__name__)
            insp.file_errors[disp_name] = f"{type(e).__name__}: {str(e)[:160]}"
    insp.proposals = propose_batch_column_mapping(insp.frames)
    if progress:
        progress(1.0, "İnceleme tamamlandı")
    return insp


def _clean_frame(df: pd.DataFrame, confirm_destructive: bool) -> tuple[pd.DataFrame, int, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    engine = CleaningEngine()
    sugs = engine.suggest(df)
    chosen = [s for s in sugs if s.auto or (confirm_destructive and s.destructive and s.confidence >= 0.85)]
    if not chosen:
        return df.copy(), 0, pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    res = engine.apply(df, chosen, confirm_destructive=confirm_destructive)
    return res.df, res.cleaned_total, res.log.to_dataframe(), res.removed_rows, res.lost_cells


def run_batch_mode1(
    file_entries: list[tuple[Path, str]],
    confirm_destructive: bool = False,
    include_pdf: bool = True,
    progress: ProgressFn | None = None,
) -> BatchResult:
    """MOD 1: Her dosyayı hata izolasyonuyla ayrı ayrı temizler ve bireysel raporlarını üretir."""
    t0 = time.perf_counter()
    batch = BatchResult(mode="mode1", total_files=len(file_entries))
    engine_stamp = datetime.now().strftime("%Y%m%d_%H%M")

    for idx, (path, disp_name) in enumerate(file_entries):
        if progress:
            progress(idx / max(1, len(file_entries)), f"İşleniyor ({idx + 1}/{len(file_entries)}): {disp_name}")
        try:
            res = read_file(path, disp_name)
            if not res.ok:
                msg = " | ".join(res.errors) if res.errors else "Dosyada veri bulunamadı."
                batch.failed_files += 1
                batch.file_summaries.append(BatchFileItem(disp_name, "Hatalı", message=msg))
                continue
            try:
                backup_original(path, disp_name)
            except Exception:
                pass

            file_rows, file_cols, file_cleaned, file_errs = 0, 0, 0, 0
            q_befores, q_afters = [], []
            safe_stem = safe_filename(Path(disp_name).stem)[:45] or f"dosya_{idx + 1}"

            for s_i, (sname, orig_df) in enumerate(res.sheets.items()):
                orig_an = analyze(orig_df)
                err_rep = detect_errors(orig_df, orig_an.types)
                cleaned_df, cl_total, log_df, rem_rows, lost_cells = _clean_frame(orig_df, confirm_destructive)
                after_an = analyze(cleaned_df)
                after_err = detect_errors(cleaned_df, after_an.types)

                file_rows += len(cleaned_df)
                file_cols = max(file_cols, cleaned_df.shape[1])
                file_cleaned += cl_total
                file_errs += err_rep.total_affected
                q_befores.append(orig_an.quality["score"])
                q_afters.append(after_an.quality["score"])

                sub_tag = "" if len(res.sheets) == 1 else f"_{safe_filename(sname)[:20]}"
                folder = f"{safe_stem}{sub_tag}"

                xlsx_b = export_excel(cleaned_df, after_an, log_df, rem_rows, lost_cells, sheet_name=sname[:31] or "Veri")
                batch.artifacts[f"{folder}/{safe_stem}{sub_tag}_temiz_{engine_stamp}.xlsx"] = xlsx_b

                from dashboard.dashboard_builder import build_dashboard
                from exporters.html_exporter import dashboard_to_html

                dash = build_dashboard(
                    cleaned_df, after_an,
                    title=f"{disp_name} ({sname})",
                    cleaned_total=cl_total,
                    error_report=after_err,
                    prev_analysis=orig_an,
                    prev_error_count=err_rep.total_affected,
                )
                html_b = dashboard_to_html(dash, f"{disp_name} › {sname}", error_report=after_err, analysis=after_an).encode("utf-8")
                batch.artifacts[f"{folder}/{safe_stem}{sub_tag}_dashboard_{engine_stamp}.html"] = html_b

                if include_pdf:
                    from exporters.pdf_exporter import export_pdf

                    pdf_b = export_pdf(
                        cleaned_df, after_an, f"{disp_name} › {sname}",
                        op_log=log_df, cleaned_total=cl_total,
                        orig_df=orig_df, orig_analysis=orig_an, error_report=after_err,
                    )
                    batch.artifacts[f"{folder}/{safe_stem}{sub_tag}_rapor_{engine_stamp}.pdf"] = pdf_b

            batch.succeeded_files += 1
            batch.total_rows += file_rows
            batch.cleaned_records += file_cleaned
            batch.detected_errors += file_errs
            batch.file_summaries.append(BatchFileItem(
                filename=disp_name,
                status="Başarılı",
                sheets_read=len(res.sheets),
                rows=file_rows,
                cols=file_cols,
                cleaned_records=file_cleaned,
                detected_errors=file_errs,
                quality_before=float(sum(q_befores) / max(1, len(q_befores))),
                quality_after=float(sum(q_afters) / max(1, len(q_afters))),
                message=f"{len(res.sheets)} sayfa temizlendi ve raporlandı.",
            ))
        except Exception as e:
            log.exception("MOD 1 dosya hatası (%s): %s", disp_name, type(e).__name__)
            batch.failed_files += 1
            batch.file_summaries.append(BatchFileItem(disp_name, "Hatalı", message=f"{type(e).__name__}: {str(e)[:160]}"))

    # Toplu işlem özet Excel dosyasını ZIP köküne ekle
    summ_df = batch.summary_dataframe()
    if not summ_df.empty:
        batch.artifacts[f"Toplu_Islem_Ozeti_{engine_stamp}.xlsx"] = export_excel(summ_df, sheet_name="Özet")

    batch.elapsed_seconds = round(time.perf_counter() - t0, 2)
    if progress:
        progress(1.0, "Toplu işlem tamamlandı")
    return batch


def run_batch_mode2(
    inspection: BatchInspection,
    approved_mapping: list[dict] | pd.DataFrame,
    clean_before_merge: bool = True,
    confirm_destructive: bool = False,
    include_pdf: bool = True,
    progress: ProgressFn | None = None,
    include_reports: bool = True,
) -> BatchResult:
    """MOD 2: Kullanıcı onaylı sütun eşleştirmesi ile tabloları hizalar, Kaynak_Dosya ekler ve birleştirir."""
    t0 = time.perf_counter()
    batch = BatchResult(mode="mode2", total_files=inspection.total_files)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")

    # Okuma aşamasında hata veren dosyaları özete işle (diğer dosyalar durmaz!)
    for bad_file, err_msg in inspection.file_errors.items():
        batch.failed_files += 1
        batch.file_summaries.append(BatchFileItem(bad_file, "Hatalı", message=err_msg))

    map_df = approved_mapping if isinstance(approved_mapping, pd.DataFrame) else pd.DataFrame(approved_mapping)
    # {(Tablo, Orijinal Sütun): Hedef Ortak Sütun}
    col_lookup: dict[tuple[str, str], str] = {}
    if not map_df.empty:
        for row in map_df.to_dict("records"):
            tgt = str(row.get("Hedef Ortak Sütun") or row.get("Orijinal Sütun") or "").strip()
            if tgt:
                col_lookup[(str(row["Tablo"]), str(row["Orijinal Sütun"]))] = tgt

    aligned_parts: list[pd.DataFrame] = []
    per_file_stats: dict[str, dict] = {}
    items_list = list(inspection.frames.items())

    for idx, (tid, raw_df) in enumerate(items_list):
        fname, sname = inspection.file_map.get(tid, (tid, "Veri"))
        if progress:
            progress(0.1 + 0.65 * idx / max(1, len(items_list)), f"Hizalanıyor: {tid}")
        try:
            orig_an = analyze(raw_df)
            err_rep = detect_errors(raw_df, orig_an.types)
            if clean_before_merge:
                work_df, cl_total, _ldf, _rem, _lost = _clean_frame(raw_df, confirm_destructive)
            else:
                work_df, cl_total = raw_df.copy(), 0
            after_an = analyze(work_df)

            # Onaylanan sütun eşleştirmesini uygula (aynı hedefe düşen sütunlar varsa soldan sağa birleştir)
            renamed_cols: dict[str, pd.Series] = {}
            for c in work_df.columns:
                target_name = col_lookup.get((tid, str(c)), col_lookup.get((tid, str(c).strip()), str(c)))
                if target_name in renamed_cols:
                    renamed_cols[target_name] = renamed_cols[target_name].combine_first(work_df[c])
                else:
                    renamed_cols[target_name] = work_df[c]

            aligned = pd.DataFrame(renamed_cols)
            aligned.insert(0, "Kaynak_Sayfa", sname)
            aligned.insert(0, "Kaynak_Dosya", fname)
            aligned_parts.append(aligned)

            st_entry = per_file_stats.setdefault(fname, {
                "sheets": 0, "rows": 0, "cols": 0, "cleaned": 0, "errors": 0, "qb": [], "qa": []
            })
            st_entry["sheets"] += 1
            st_entry["rows"] += len(aligned)
            st_entry["cols"] = max(st_entry["cols"], aligned.shape[1])
            st_entry["cleaned"] += cl_total
            st_entry["errors"] += err_rep.total_affected
            st_entry["qb"].append(orig_an.quality["score"])
            st_entry["qa"].append(after_an.quality["score"])
        except Exception as e:
            log.exception("MOD 2 tablo işleme hatası (%s): %s", tid, type(e).__name__)
            batch.failed_files += 1
            batch.file_summaries.append(BatchFileItem(fname, "Hatalı", message=f"{type(e).__name__}: {str(e)[:160]}"))

    for fname, st_d in per_file_stats.items():
        batch.succeeded_files += 1
        batch.total_rows += st_d["rows"]
        batch.cleaned_records += st_d["cleaned"]
        batch.detected_errors += st_d["errors"]
        batch.file_summaries.append(BatchFileItem(
            filename=fname,
            status="Başarılı",
            sheets_read=st_d["sheets"],
            rows=st_d["rows"],
            cols=st_d["cols"],
            cleaned_records=st_d["cleaned"],
            detected_errors=st_d["errors"],
            quality_before=float(sum(st_d["qb"]) / max(1, len(st_d["qb"]))),
            quality_after=float(sum(st_d["qa"]) / max(1, len(st_d["qa"]))),
            message="Sütunlar eşleştirildi ve ortak tabloya eklendi.",
        ))

    if aligned_parts:
        if progress:
            progress(0.82, "Ortak tablo ve raporlar oluşturuluyor...")
        merged = pd.concat(aligned_parts, ignore_index=True, sort=False)
        merged.columns = make_unique([str(c) for c in merged.columns])
        batch.merged_df = merged
        merged_an = analyze(merged)
        merged_err = detect_errors(merged, merged_an.types)

        map_sheet = {"Sütun Eşleştirme": map_df} if not map_df.empty else None
        batch.artifacts[f"Birlestirilmis_Veri_{stamp}.xlsx"] = export_excel(
            merged, merged_an, sheet_name="Birleşik_Veri", extra_sheets=map_sheet
        )
        if include_reports:
            from dashboard.dashboard_builder import build_dashboard
            from exporters.html_exporter import dashboard_to_html

            dash = build_dashboard(
                merged, merged_an,
                title="Birleştirilmiş Veri Dashboard",
                cleaned_total=batch.cleaned_records,
                error_report=merged_err,
            )
            batch.artifacts[f"Birlestirilmis_Dashboard_{stamp}.html"] = dashboard_to_html(
                dash, f"{batch.succeeded_files} Dosya Birleşimi", error_report=merged_err, analysis=merged_an
            ).encode("utf-8")
            if include_pdf:
                from exporters.pdf_exporter import export_pdf

                batch.artifacts[f"Birlestirilmis_Analiz_Raporu_{stamp}.pdf"] = export_pdf(
                    merged, merged_an, f"{batch.succeeded_files} Dosya Ortak Tablo",
                    cleaned_total=batch.cleaned_records, error_report=merged_err,
                )

    summ_df = batch.summary_dataframe()
    if not summ_df.empty:
        batch.artifacts[f"Toplu_Islem_Ozeti_{stamp}.xlsx"] = export_excel(summ_df, sheet_name="Özet")

    batch.elapsed_seconds = round(time.perf_counter() - t0, 2)
    if progress:
        progress(1.0, "Birleştirme tamamlandı")
    return batch
