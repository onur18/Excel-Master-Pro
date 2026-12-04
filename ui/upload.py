"""Excel Yükle sayfası: güvenli yükleme, doğrulama, okuma ve çalışma alanına ekleme."""
from __future__ import annotations

from pathlib import Path

import streamlit as st

import config
from core.cleaning_engine import backup_original
from core.data_transformer import TransformError, demote_header_to_row, promote_row_to_header
from core.file_reader import read_file
from ui.common import page_header, progress_ctx, show_df, table_selector
from ui.state import session_dir, ws
from utils import history
from utils.helpers import fmt_int, format_bytes
from utils.logger import get_logger
from utils.validators import safe_filename

log = get_logger("ui.upload")


def ingest_path(path: Path, display_name: str) -> dict:
    """Bir dosyayı okuyup çalışma alanına ekler. Sonuç özetini döndürür (UI dışından da çağrılabilir)."""
    w = ws()
    bar, cb = progress_ctx(f"{display_name} okunuyor...")
    res = read_file(path, display_name, progress=cb)
    bar.empty()
    backup = None
    try:
        backup = backup_original(path, display_name)
    except Exception as e:
        log.error("Orijinal yedeği alınamadı: %s", type(e).__name__)
        res.warnings.append("Orijinal dosyanın yedeği alınamadı (disk izni?).")
    added = []
    for sheet, df in res.sheets.items():
        key = f"{display_name} › {sheet}"
        if key in w.tables:
            key = f"{key} ({len(w.tables) + 1})"
        w.add(key, df, {"file": display_name, "sheet": sheet, "backup": str(backup) if backup else "",
                        "method": res.method, "warnings": list(res.warnings), "meta": res.meta})
        w.logs[key].add("dosya_yükle", sheet, f"{display_name} okundu ({res.method}); {len(df)} satır, {df.shape[1]} sütun", len(df), "sistem")
        added.append(key)
        history.record("Dosya yüklendi", display_name, f"{sheet}: {len(df)} satır × {df.shape[1]} sütun", 0, len(df))
    if res.errors:
        history.record("Okuma hatası", display_name, " | ".join(res.errors)[:500])
    st.session_state.setdefault("read_results", {})[display_name] = res
    return {"result": res, "keys": added}


def render() -> None:
    page_header("Excel Yükle", "XLSX, XLS, XLSM, ODS, CSV, TSV, TXT, JSON ve Parquet dosyalarını yükleyin. Orijinal dosyanız değiştirilmeden yedeklenir.")
    exts = sorted(e.lstrip(".") for e in config.SUPPORTED_EXTENSIONS)
    files = st.file_uploader("Dosyaları sürükleyip bırakın veya seçin", type=exts, accept_multiple_files=True,
                             help=f"En fazla {config.MAX_UPLOAD_MB} MB. Dosyalar yalnızca bu bilgisayarda işlenir; hiçbir dış servise gönderilmez.")
    done = st.session_state.setdefault("processed_uploads", set())
    for f in files or []:
        sig = (f.name, f.size, getattr(f, "file_id", ""))
        if sig in done:
            continue
        done.add(sig)
        safe = safe_filename(f.name)
        path = session_dir() / f"{len(done)}_{safe}"
        path.write_bytes(f.getbuffer())
        with st.spinner(f"{f.name} işleniyor..."):
            out = ingest_path(path, f.name)
        if out["result"].ok:
            st.success(f"✅ {f.name}: {len(out['keys'])} tablo yüklendi.")
        elif out["result"].errors:
            st.error(f"❌ {f.name} okunamadı.")

    results = st.session_state.get("read_results", {})
    if not results:
        st.markdown('<div class="card"><h4>Başlamak için dosya yükleyin</h4><p>Birden fazla çalışma sayfası, birleştirilmiş hücreler, '
                    'kaydırılmış başlıklar ve aynı sayfadaki birden fazla tablo otomatik algılanır.</p></div>', unsafe_allow_html=True)
        return

    st.subheader("Yükleme raporu")
    for name, res in results.items():
        icon = "✅" if res.ok else "❌" if res.errors else "⚠️"
        with st.expander(f"{icon} {name} — {len(res.sheets)} tablo • {format_bytes(res.meta.get('size_bytes', 0))} • yöntem: {res.method or '-'}",
                         expanded=bool(res.errors) or len(results) == 1):
            for e in res.errors:
                st.error(e)
            if res.errors:
                st.markdown("**Ne yapabilirsiniz?**\n- Dosyayı Excel'de açıp `Farklı Kaydet → XLSX/CSV` ile yeniden kaydedin.\n"
                            "- Dosya şifreliyse şifreyi kaldırın.\n- Dosya çok büyükse CSV/Parquet olarak dışa aktarıp yükleyin.")
            for wmsg in res.warnings:
                st.warning(wmsg)
            if res.meta.get("macros"):
                st.info("🛡️ Dosyadaki makrolar **çalıştırılmadı**.")
            meta_bits = [f"{k}: {v}" for k, v in res.meta.items() if k in ("encoding", "delimiter")]
            if meta_bits:
                st.caption(" • ".join(meta_bits))
            if res.sampled:
                st.warning("Dosya çok büyük olduğu için kısmen yüklendi (bellek koruması).")
            for t in res.meta.get("tables", []):
                st.caption(f"📄 {t['table']}: {fmt_int(t['rows'])} satır × {t['cols']} sütun • başlık satırı: {t['header_row'] or 'yok (otomatik adlandırıldı)'}")
            if res.empty and not res.errors:
                st.info("Dosyada işlenebilir veri bulunamadı.")

    w = ws()
    if w.tables:
        st.divider()
        st.subheader("Çalışma alanı")
        key = table_selector("Düzenlenecek tablo", key="upload_tbl")
        df = w.tables[key]
        c1, c2, c3 = st.columns(3)
        c1.metric("Satır", fmt_int(len(df)))
        c2.metric("Sütun", fmt_int(df.shape[1]))
        c3.metric("Bellek", f"{df.memory_usage(deep=False).sum() / 1024 / 1024:.1f} MB")
        show_df(df.head(50), height=260)
        with st.expander("🛠️ Başlık satırı yanlış algılandıysa düzelt"):
            st.caption("Başlık satırını yanlış buldu mu? Aşağıdaki işlemlerle düzeltin (geri alınabilir).")
            col_a, col_b = st.columns(2)
            with col_a:
                pos = st.number_input("Başlık yapılacak veri satırı (1 = ilk veri satırı)", 1, max(1, len(df)), 1)
                if st.button("Bu satırı başlık yap", key="promote"):
                    try:
                        w.update(key, promote_row_to_header(df, int(pos) - 1), "Başlık değişti")
                        w.logs[key].add("başlık_yükselt", "", f"{int(pos)}. veri satırı başlık yapıldı", int(pos), "düzenleme")
                        st.rerun()
                    except TransformError as e:
                        st.error(str(e))
            with col_b:
                st.write("")
                st.write("")
                if st.button("Mevcut başlığı veri satırına çevir", key="demote"):
                    w.update(key, demote_header_to_row(df), "Başlık veriye çevrildi")
                    w.logs[key].add("başlık_indir", "", "Başlık ilk veri satırı yapıldı", 1, "düzenleme")
                    st.rerun()
        with st.expander("🗑️ Tabloyu çalışma alanından kaldır"):
            ok = st.checkbox("Bu tabloyu kaldırmak istediğimi onaylıyorum (orijinal dosya yedeği korunur)", key="rm_ok")
            if st.button("Tabloyu kaldır", disabled=not ok):
                w.remove(key)
                st.rerun()
