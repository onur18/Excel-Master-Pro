"""Test senaryoları için örnek dosya üreticisi.

Kullanım:  python -m tests.sample_factory   (samples/ klasörüne yazar)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

import config

CITIES = ["İstanbul", "Ankara", "İzmir", "Bursa", "Çanakkale", "Şanlıurfa", "Eskişehir", "Gaziantep"]
FIRST = ["Ayşe", "Mehmet", "Fatma", "Mustafa", "Zeynep", "Ömer", "Şule", "Çağlar", "Gülşen", "İbrahim", "Ümit", "Hüseyin"]
LAST = ["Yılmaz", "Kaya", "Demir", "Çelik", "Şahin", "Öztürk", "Aydın", "Özdemir", "Arslan", "Doğan", "Koç", "Kurt"]
CATS = ["Elektronik", "Giyim", "Gıda", "Mobilya", "Kırtasiye"]


def sales_frame(n: int = 500, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.to_datetime("2023-01-01") + pd.to_timedelta(rng.integers(0, 700, n), unit="D")
    qty = rng.integers(1, 20, n)
    price = rng.gamma(4, 50, n).round(2)
    return pd.DataFrame({
        "Sipariş No": np.arange(1000, 1000 + n),
        "Tarih": dates,
        "Müşteri": [f"{rng.choice(FIRST)} {rng.choice(LAST)}" for _ in range(n)],
        "Şehir": rng.choice(CITIES, n),
        "Kategori": rng.choice(CATS, n, p=[.3, .25, .2, .15, .1]),
        "Adet": qty,
        "Birim Fiyat": price,
        "Toplam": (qty * price).round(2),
        "E-posta": [f"musteri{i}@ornek.com" for i in range(n)],
        "Telefon": [f"05{rng.integers(30, 60)}{rng.integers(1000000, 9999999)}" for _ in range(n)],
    })


def create_all(out_dir: Path | None = None, large_rows: int = 120_000) -> dict[str, Path]:
    out = Path(out_dir or config.SAMPLES_DIR)
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {}
    rng = np.random.default_rng(3)

    # 1) tamamen boş Excel
    import openpyxl
    wb = openpyxl.Workbook(); p = out / "01_bos.xlsx"; wb.save(p); files["bos"] = p

    # 2) tek sütunlu
    p = out / "02_tek_sutun.xlsx"
    pd.DataFrame({"İsim": [f"{a} {b}" for a, b in zip(FIRST, LAST)]}).to_excel(p, index=False); files["tek_sutun"] = p

    # 3) 100.000+ satır
    p = out / "03_buyuk_120k.xlsx"
    big = sales_frame(large_rows, seed=11)
    big.to_excel(p, index=False, engine="xlsxwriter"); files["buyuk"] = p
    p = out / "03_buyuk_500k.csv"
    pd.concat([big] * 4, ignore_index=True).to_csv(p, index=False, encoding="utf-8"); files["buyuk_csv"] = p

    # 4) bozuk başlıklı: başlık 4. satırda, birleştirilmiş başlık, anlamsız adlar
    p = out / "04_bozuk_baslik.xlsx"
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Rapor"
    ws["A1"] = "2024 SATIŞ RAPORU"; ws.merge_cells("A1:E1")
    ws["A2"] = "Hazırlayan: Muhasebe"
    ws.append([]); ws.append([])
    for r in (["  Ürün  Adı ", None, "Kategori\n", "Adet", "Fiyat (₺)"],):
        ws.append(r)
    for i in range(30):
        ws.append([f"Ürün {i}", None, CATS[i % 5], i + 1, 10.5 * (i + 1)])
    ws.merge_cells("C6:C8")   # birleştirilmiş veri hücresi
    wb.save(p); files["bozuk_baslik"] = p

    # 5) eksik hücreli
    p = out / "05_eksik.xlsx"
    df = sales_frame(200, 5)
    for c in ["Adet", "Birim Fiyat", "Şehir", "Kategori"]:
        df.loc[rng.choice(200, 25, replace=False), c] = np.nan
    df.to_excel(p, index=False); files["eksik"] = p

    # 6) yinelenen kayıtlı
    p = out / "06_yinelenen.xlsx"
    df = sales_frame(100, 6)
    pd.concat([df, df.sample(15, random_state=1)], ignore_index=True).to_excel(p, index=False); files["yinelenen"] = p

    # 7) farklı tarih formatları
    p = out / "07_tarih_formatlari.xlsx"
    pd.DataFrame({"Tarih": ["01.02.2024", "2024-02-03", "15/03/2024", "4 Nisan 2024", "05-05-2024", "2024/06/06", "7.7.24", ""],
                  "Tutar": [10, 20, 30, 40, 50, 60, 70, 80]}).to_excel(p, index=False); files["tarih"] = p

    # 8) çok sayfalı
    p = out / "08_cok_sayfa.xlsx"
    with pd.ExcelWriter(p, engine="xlsxwriter") as w:
        sales_frame(60, 1).to_excel(w, sheet_name="Ocak", index=False)
        sales_frame(80, 2).to_excel(w, sheet_name="Şubat", index=False)
        sales_frame(70, 3).to_excel(w, sheet_name="Mart", index=False)
        pd.DataFrame().to_excel(w, sheet_name="Boş Sayfa")
    files["cok_sayfa"] = p

    # 9) Türkçe karakter + tutarsız kategoriler + telefon/e-posta
    p = out / "09_turkce_kirli.xlsx"
    pd.DataFrame({
        "ad soyad": ["ayşe  YILMAZ", " Mehmet Kaya", "FATMA ÇELİK", "ömer şahin", "Zeynep Öztürk ", "ÇAĞLAR DEMİR"],
        "Şehir": ["istanbul", "İstanbul", "ISTANBUL ", "Ankara", "ankara", "Izmir"],
        "Telefon": ["0532 111 22 33", "+90 (533) 222-33-44", "5441112233", "123", "0555 444 33 22", "05061112233"],
        "E-Posta": ["Ayse@Ornek.com", "mehmet@ornek", "FATMA@ORNEK.COM", "omer@ornek.com", "zeynep.ornek.com", "caglar@ornek.com"],
        "Maaş": ["₺12.500,50", "₺9.800,00", "15.200,75 TL", "8.000", "11.000,00", "#N/A"],
        "Oran": ["%12", "%15,5", "%8", "%20", "%10", "%11"],
    }).to_excel(p, index=False); files["turkce"] = p

    # 10) sayısal/metinsel karışık
    p = out / "10_karisik_tip.xlsx"
    pd.DataFrame({"Değer": [1, "2", "üç", 4.5, "5,5", None, "yedi", 8, 9, "10"],
                  "Not": ["a", 1, "b", 2, "c", 3, "d", 4, "e", 5]}).to_excel(p, index=False); files["karisik"] = p

    # ek: aynı sayfada iki tablo
    p = out / "11_iki_tablo.xlsx"
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Raporlar"
    ws.append(["Ürün", "Adet"]);
    for i in range(5): ws.append([f"U{i}", i + 1])
    ws.append([]); ws.append([]); ws.append([])
    ws.append(["Bölge", "Ciro", "Hedef"])
    for i in range(4): ws.append([f"B{i}", 100 * (i + 1), 90 * (i + 1)])
    wb.save(p); files["iki_tablo"] = p

    # diğer biçimler
    df = sales_frame(80, 9)
    p = out / "12_cp1254.csv"; df.to_csv(p, index=False, sep=";", encoding="cp1254"); files["cp1254"] = p
    p = out / "13_veri.tsv"; df.to_csv(p, index=False, sep="\t"); files["tsv"] = p
    p = out / "14_veri.json"; p.write_text(df.head(30).to_json(orient="records", force_ascii=False, date_format="iso"), encoding="utf-8"); files["json"] = p
    p = out / "15_veri.parquet"; df.to_parquet(p); files["parquet"] = p
    p = out / "16_veri.txt"; df.head(20).to_csv(p, index=False, sep="|"); files["txt"] = p
    p = out / "16b_veri.ods"; df.head(25).to_excel(p, index=False, engine="odf"); files["ods"] = p
    p = out / "17_bozuk.xlsx"; p.write_bytes(b"PK\x03\x04bu gercek bir xlsx degil"); files["bozuk"] = p
    p = out / "18_formul_enjeksiyon.csv"
    pd.DataFrame({"Ad": ["=HYPERLINK(\"http://x\",\"t\")", "+SUM(1,1)", "@cmd", "Normal"], "Sayı": [-5, 3, 4, 5]}).to_csv(p, index=False); files["injection"] = p
    return files


if __name__ == "__main__":
    for k, v in create_all().items():
        print(f"{k:14s} {v}")
