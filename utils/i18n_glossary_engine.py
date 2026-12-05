"""Türkçe → İngilizce sözlük (Bölüm D: temizleme motoru, sütun/dosya okuyucu, dışa aktarıcılar ve dinamik şablonlar)."""
from __future__ import annotations

import re

# Yalnızca tek başına etiket/başlık/buton olduğunda çevrilecek tek kelimelik terimler
# (Cümle içinde veya kullanıcı veri sütunu adlarında alt-dize olarak ASLA değiştirilmez!)
EXACT_ONLY_RAW = """
Satır => Rows
Sütun => Columns
Toplam => Total
Adet => Count
Değer => Value
Ortalama => Mean
Medyan => Median
Maks => Max
Min => Min
Std => Std
Tür => Type
Kayıt => Records
Eksik => Missing
Dolu => Filled
Boş => Empty
Aykırı => Outliers
Benzersiz => Unique
Diğer => Other
Örnek => Example
Güven => Confidence
Önem => Severity
Etkilenen => Affected
Etk. => Aff.
Durum => Status
Detay => Detail
Neden => Reason
Öneri => Suggestion
Açıklama => Description
Sorun => Issue
Sorunlar => Issues
Bileşen => Component
Sayfa => Sheet
Tablo => Table
Grafik => Chart
Analiz => Analysis
Kodlama => Encoding
Yöntem => Method
İşlem => Operation
Böl => Split
Sırala => Sort
Birleştir => Merge
Sil => Delete
Filtre => Filter
Formül => Formula
Grupla => Group
Pivot => Pivot
Yön => Direction
İşlev => Function
İşleç => Operator
Ayırıcı => Separator
Önizleme => Preview
Tamlık => Completeness
Geçerlilik => Validity
Kritik => Critical
Yüksek => High
Orta => Medium
Düşük => Low
Başarılı => Successful
Hatalı => Failed
Özet => Summary
Gözlem => Observation
Frekans => Frequency
İstatistik => Statistic
Sekme => Tab
Metin => Text
Kategori => Category
Doğrulama => Validation
Silme => Deletion
Uygula => Apply
Puan => Score
Zaman => Time
Metrik => Metric
Maksimum => Maximum
Not => Grade
Tümü => All
seç => select
Mükemmel => Excellent
İyi => Good
Sağlıklı => Healthy
İyileştirilebilir => Improvable
Uygun => Suitable
Normal => Normal
Eşik => Threshold
Alan => Field
Kapsam => Scope
Payı => Share
Dosya => File
Kaynak => Source
Sıfır => Zero
Negatif => Negative
Artan => Ascending
Azalan => Descending
VE => AND
VEYA => OR
"""

RAW = """
# ---- cleaning_engine, column_detector, file_reader, anomaly_detector, exporters ----
Bozuk sütun adlarını düzelt => Fix broken column names
Hata/boşluk belirteçlerini boş hücreye çevir => Convert error/missing markers to empty cells
Hatalı hücre => Invalid cell
Tamamen boş satırları kaldır => Remove completely empty rows
Tamamen boş sütunları kaldır => Remove completely empty columns
Yinelenen satırları kaldır => Remove duplicate rows
Temizleme tamamlandı => Cleaning completed
Eksik veri => Missing data
Aykırı değer => Outlier
Sütunun büyük kısmı boş; bilgi değeri düşük olabilir. => Most of the column is empty; its information value may be low.
IQR sınırları dışındaki değerler sınıra çekilir (orijinal değerler karantinada saklanır). => Values outside IQR limits are clipped to the bounds (original values are kept in quarantine).
ONAY VERİLMEDİ — atlandı => NOT APPROVED — skipped
(onay verilmediği için atlandı) => (skipped because approval was not given)
(sütun artık yok) => (column no longer exists)
(tüm tablo) => (entire table)
(Tüm Tablo) => (Entire Table)
Sayıya çevrilemedi => Could not convert to number
Tarihe çevrilemedi => Could not convert to date
Aykırı değer sınıra çekildi => Outlier clipped to bound
Negatif değer düzeltildi => Negative value fixed
Sıfır/negatif fiyat düzeltildi => Zero/negative price fixed
Başlangıç > Bitiş tarihi yer değiştirildi => Swapped Start > End dates
Ters tarih aralığı yok => No inverted date range
Tarihler metin/karışık biçimde saklanıyor. => Dates are stored as text or mixed formats.
Gün/ay sırası belirsiz; GG/AA varsayıldı (onaylayın). => Day/month order is ambiguous; DD/MM was assumed (please confirm).
Sütun yalnızca evet/hayır türü değerler içeriyor. => Column contains only yes/no style values.
En sık değerle doldurulur. => Filled with the most frequent value.
Boş hücreler etiketlenir. => Empty cells are labeled.
Dağılım çarpık/aykırı değerli olduğu için medyan önerilir. => Median is recommended because the distribution is skewed or contains outliers.
Dağılım dengeli olduğu için ortalama önerilir. => Mean is recommended because the distribution is balanced.
Sütun içeriğinden kesin bir anlam çıkarılamadı; uydurma isim üretilmedi, geçici sütun adı korundu. => No definitive meaning could be inferred from column content; no fake name was invented, temporary column name kept.
Sütun tamamen boş; başlık tahmin edilemedi. => Column is completely empty; header could not be inferred.
Değerler standart e-posta adresi yapısında (@ ve alan adı). => Values match standard e-mail format (@ and domain).
Değerler Türkiye telefon numarası biçimiyle eşleşiyor. => Values match Turkish phone number format.
Değerler 11 haneli kimlik numarası biçiminde. => Values match 11-digit national ID format.
Hücre içeriği tarih/zaman değerlerinden oluşuyor. => Cell content consists of date/time values.
Değerler yüzde (%) işareti ve oran yapısında. => Values contain percentage (%) symbols and ratio structure.
Değerler yalnızca cinsiyet ifadelerinden oluşuyor. => Values consist solely of gender labels.
Değerler mantıksal (Evet/Hayır, Doğru/Yanlış) yapıda. => Values are in boolean (Yes/No, True/False) format.
Değerler işlem/sipariş durumu etiketlerinden oluşuyor. => Values consist of transaction/order status labels.
Standart önekli alfasayısal kod yapısı tespit edildi. => Standard prefixed alphanumeric code pattern detected.
Hücreler iki/üç kelimeli kişi adı yapısında görünüyor (onay önerilir). => Cells look like two/three-word person names (approval recommended).
Tekil tam sayı kimlik değerleri tespit edildi (onay önerilir). => Unique integer identifier values detected (approval recommended).
Ardışık artan tekil tam sayılar (1, 2, 3...) tespit edildi. => Sequential increasing unique integers (1, 2, 3...) detected.
Pozitif ondalıklı sayısal dağılım tutar/fiyat olabileceğini gösteriyor (onay gerekli). => Positive decimal numeric distribution suggests amount/price (approval required).
Küçük pozitif tam sayılar miktar/adet olabileceğini gösteriyor (onay gerekli). => Small positive integers suggest quantity/count (approval required).
adlar yalnızca büyük/küçük harf, Türkçe karakter veya boşluk farkıyla aynı => names differ only by case, Turkish characters or whitespace
içerikleri neredeyse aynı => contents are nearly identical
içerikleri birebir aynı (kopya sütun) => contents are identical (duplicate column)
anlamsız/otomatik ad => meaningless/auto-generated name
fazladan boşluk => extra whitespace
satır sonu/sekme karakteri => newline/tab character
özel karakter => special character
yinelenen sütun adı => duplicate column name
boş ad => empty name
Dosyada başlık satırı tespit edilemedi; geçici sütun adları (Sutun_1...) atandı. => No header row detected in file; temporary column names (Sutun_1...) were assigned.
Dosya aslında HTML tablosu içeriyor; HTML olarak okundu. => File actually contains an HTML table; read as HTML.
Dosya doğrulanıyor... => Validating file...
Dosya okunuyor... => Reading file...
Dosya okundu ancak içinde veri bulunamadı (tamamen boş). => File read successfully, but no data was found inside (completely empty).
Okuma tamamlandı => Reading completed
Bellek yetersiz: dosya çok büyük. Daha küçük parçalara bölmeyi deneyin. => Out of memory: file is too large. Try splitting it into smaller parts.
Polars ile hızlı okuma... => Fast reading with Polars...
Bellek koruması: dosyanın yalnızca ilk satırları okundu. => Memory guard: only the first rows of the file were read.
Tablo yapısı çözülemedi; her satır tek sütun olarak okundu. => Table structure could not be resolved; each line was read as a single column.
Dosya Excel uzantılı ama metin içeriyor; CSV olarak okundu. => File has an Excel extension but contains plain text; read as CSV.
Bir sayfada birden fazla tablo algılandı ve ayrı tablolar olarak ayrıldı. => Multiple tables were detected on a single sheet and split into separate tables.
Dosya geçerli bir ZIP/OOXML paketi değil (bozuk olabilir). => File is not a valid ZIP/OOXML package (may be corrupted).
Dosya 0 bayt (tamamen boş). => File is 0 bytes (completely empty).
Dosya şüpheli derecede yüksek sıkıştırma oranına sahip (zip-bomb riski); reddedildi. => File has a suspiciously high compression ratio (zip-bomb risk); rejected.
Dosyada VBA makrosu bulundu. Makrolar çalıştırılmaz, yalnızca veriler okunur. => VBA macros detected in file. Macros are never executed; only data is read.
Dosyada harici bağlantılar var; bağlantılar takip edilmez. => File contains external links; links are not followed.
Uzantı XLSX/ODS ama içerik eski OLE biçimi (XLS veya şifreli dosya). Alternatif okuyucu denenecek. => Extension is XLSX/ODS but content is legacy OLE format (XLS or encrypted). Trying fallback reader.
Uzantı ile dosya içeriği uyuşmuyor; metin olarak okunmaya çalışılacak. => Extension and file content mismatch; attempting to read as text.
Uzantı XLS ama içerik XLSX paketi; uygun okuyucu otomatik seçilecek. => Extension is XLS but content is an XLSX package; selecting appropriate reader automatically.
Dosya içeriği ikili (binary) görünüyor; metin tabanlı bir veri dosyası değil. => File content appears binary; not a text-based data file.
Uzantı XLS ama içerik metin/HTML olabilir; alternatif okuyucu denenecek. => Extension is XLS but content may be text/HTML; trying fallback reader.
Uzantı Parquet ama içerik Parquet biçiminde değil. => Extension is Parquet but content is not in Parquet format.
Uzantı metin tabanlı ama içerik ikili bir dosya biçimi; uzantı sahte olabilir. => Extension is text-based but content is binary; extension may be spoofed.
Uzantı JSON ama içerik JSON biçiminde başlamıyor. => Extension is JSON but content does not start as valid JSON.
Sayısal sütunda sayı olmayan değer => Non-numeric value in numeric column
Negatif değer olması beklenmeyen sütun => Unexpected negative value in column
Gerçekçi olmayan yaş değeri => Unrealistic age value
Boş tablo => Empty table
Tabloda hiç satır yok. => Table has no rows.
Tamamen boş satırlar => Completely empty rows
Yinelenen satırlar => Duplicate rows
Tarih sütununda tarih olmayan değer => Non-date value in date column
Tamamen boş sütun => Completely empty column
Oran 100'ü aşıyor => Ratio exceeds 100
Geçersiz e-posta biçimi => Invalid e-mail format
Tekrarlanan kimlik değeri => Duplicate identifier value
Sabit değerli sütun => Constant-value column
Geçersiz telefon numarası => Invalid phone number
Tarih tutarsızlığı => Date inconsistency
Yeni sütun adları benzersiz olmalı (yinelenen ad var). => New column names must be unique (duplicate name found).
Birleştirmek için en az 2 sütun seçin. => Select at least 2 columns to merge.
Yeni sütun adı boş olamaz. => New column name cannot be empty.
Ayırıcı boş olamaz. => Separator cannot be empty.
Formül boş. => Formula is empty.
Formül çok uzun. => Formula is too long.
Sıralama için en az bir sütun seçin. => Select at least one column to sort.
Gruplama için en az bir sütun seçin. => Select at least one column to group by.
En az bir özet (sütun + işlev) seçin. => Select at least one aggregation (column + function).
Pivot için satır (index) sütunu seçin. => Select a row (index) column for the pivot table.
Birleştirmek için en az 2 tablo gerekir. => At least 2 tables are required to merge.
Yalnızca tek bir SELECT/WITH sorgusuna izin verilir. => Only a single SELECT/WITH query is allowed.
Bu SQL işlevleri güvenlik nedeniyle engellendi. => These SQL functions are blocked for security reasons.
Geçersiz satır numarası. => Invalid row number.
Formül sözdizimi hatalı. => Invalid formula syntax.
Desteklenmeyen sabit. => Unsupported constant.
Desteklenmeyen karşılaştırma. => Unsupported comparison.
Genel Toplam => Grand Total
# ---- PDF / HTML / Excel Exporter ----
• İnteraktif BI Dashboard => • Interactive BI Dashboard
— Veriler yerel ortamda güvenle işlenmiştir. => — Data processed securely in your local environment.
Analiz yorumu bulunmuyor. => No analysis comments available.
Kategorik dağılım alanı bulunmuyor. => No categorical distribution column available.
Kategori Özeti => Category Summary
✨ Akıllı Analiz Yorumları => ✨ Smart Analysis Comments
🛡️ Tespit Edilen Veri Kalitesi Uyarıları => 🛡️ Detected Data Quality Alerts
Başarı Oranı (%) => Success Rate (%)
Veri Kalitesi Boyut Başarı Oranları => Data Quality Dimension Success Rates
Sütun Bazında Eksik Veri Dağılımı => Column-Level Missing Data Distribution
Sayısal Değişkenler Korelasyon Matrisi => Numeric Variables Correlation Matrix
Sayısal değişkenler arasında yüksek düzeyli (|r| ≥ 0,5) doğrusal ilişki gözlenmemiştir. => No strong linear correlation (|r| ≥ 0.5) was observed among numeric variables.
Yönetici Özeti ve Öne Çıkan Bulgular => Executive Summary & Key Findings
Rapor Bölümü => Report Section
1. Dosya Bilgileri ve KPI Kartları => 1. File Metadata & KPI Cards
Kaynak üst verileri, bellek/boyut yapısı ve 6 temel performans göstergesi => Source metadata, memory/dimension structure and 6 key performance indicators
2. Veri Kalite Puanı ve Eksik Veri Analizi => 2. Data Quality Score & Missing Data Analysis
6 kalite bileşeni kırılımı ve sütun bazlı boş hücre analizi => 6 quality component breakdown and column-level empty cell analysis
3. Otomatik Hata Dedektörü ve Aykırı Değer Analizi => 3. Automated Error Detector & Outlier Analysis
Kritik/Yüksek/Orta/Düşük hata grupları ve IQR anomali sınırları => Critical/High/Medium/Low error groups and IQR anomaly bounds
4. İstatistiksel Analiz ve Korelasyonlar => 4. Statistical Analysis & Correlations
Çeyreklikler, ortalama/medyan/çarpıklık ve değişken ilişkileri => Quartiles, mean/median/skewness and variable relationships
5. Görsel Analiz Grafikleri ve Yorumları => 5. Visual Analytics Charts & Commentary
Otomatik üretilen grafikler ve veri tabanlı analitik yorumlar => Auto-generated charts and data-driven analytical commentary
6. Temizleme Öncesi/Sonrası Karşılaştırma ve Değerlendirme => 6. Before/After Cleaning Comparison & Assessment
İyileştirme kazanımları, işlem geçmişi ve uzman önerileri => Improvement gains, operation log and expert recommendations
1. Dosya Bilgileri => 1. File Information
Çalışma Sayfası / Tablo: => Worksheet / Table:
Dosya Adı: => File Name:
Yükleme Tarihi: => Upload Date:
Okuma Motoru: => Reading Engine:
Derin Bellek Kullanımı: => Deep Memory Usage:
Çalışma Sayfası => Worksheet
Rapor Üretim Zamanı => Report Generated At
Satır × Sütun => Rows × Columns
Bellek Kullanımı => Memory Usage
Sayısal Sütun Sayısı => Numeric Column Count
Algılanan Tür Dağılımı => Detected Type Distribution
2. Temel Performans Göstergeleri (KPI Kartları) => 2. Key Performance Indicators (KPI Cards)
3. Veri Kalite Puanı ve Alt Bileşenler => 3. Data Quality Score & Sub-Components
Kalite Boyutu => Quality Dimension
Alınan Puan => Score Achieved
Maksimum Puan => Max Score
4. Eksik Veri Analizi => 4. Missing Data Analysis
5. Otomatik Hata Dedektörü Analizi => 5. Automated Error Detector Analysis
6. Aykırı Değer (Outlier) Analizi => 6. Outlier Analysis
7. İstatistiksel Analiz => 7. Statistical Analysis
8. Görsel Analiz Grafikleri ve Analitik Yorumlar => 8. Visual Analytics Charts & Analytical Commentary
9. Temizleme Öncesi ve Sonrası Karşılaştırma => 9. Before & After Cleaning Comparison
10. Genel Değerlendirme ve Uzman Önerileri => 10. Overall Evaluation & Expert Recommendations
Temizleme Öncesi (İlk Durum) => Before Cleaning (Initial)
Temizleme Sonrası (Güncel) => After Cleaning (Current)
Net Değişim / Kazanım => Net Change / Gain
Toplam Kayıt Sayısı => Total Record Count
Toplam Sütun Sayısı => Total Column Count
Eksik Hücre Sayısı => Missing Cell Count
Yinelenen Kayıt Sayısı => Duplicate Record Count
Tespit Edilen Hata / Sorun => Detected Errors / Issues
Toplam Temizlenen / Düzeltilen Öğe => Total Cleaned / Fixed Items
Eksik veri oranı yüksek sütunlarda veri toplama doğrulama kurallarını (zorunlu alan kontrolü) sıkılaştırın. => Tighten data-entry validation rules (mandatory field checks) on columns with high missingness.
Mevcut veri kalitesi standartlarını korumak için periyodik veri yüklemelerinde aynı doğrulama kurallarını sürdürün. => Maintain the same validation rules during periodic data loads to preserve current data quality standards.
Veri Kalitesi Alt Boyut Analizi => Data Quality Sub-Dimension Analysis
Eksik Veri Dağılım Grafiği => Missing Data Distribution Chart
— Veri Analiz Raporu => — Data Analysis Report
Orta / İyileştirilebilir => Fair / Improvable
Kritik İnceleme Gerekli => Critical Review Needed
VERİ KALİTE PUANI => DATA QUALITY SCORE
KALİTE NOTU => QUALITY GRADE
TOPLAM KAYIT => TOTAL RECORDS
TESPİT EDİLEN HATA => DETECTED ERRORS
Sütun Adı => Column Name
Eksik Oranı (%) => Missing Ratio (%)
Etki Değerlendirmesi => Impact Assessment
Kritik (Yüksek Kayıp) => Critical (High Loss)
Orta (Doldurma Önerilir) => Medium (Imputation Recommended)
Veri setindeki hiçbir sütunda eksik (boş) hücre bulunmamaktadır (%100 veri tamlığı). => No column in the dataset contains missing (empty) cells (100% data completeness).
Hata Dedektörü herhangi bir veri hatası veya iş kuralı ihlali tespit etmedi. => Error Detector did not find any data errors or business-rule violations.
Aykırı Kayıt => Outlier Records
Aykırı Oranı (%) => Outlier Ratio (%)
IQR Alt Sınır => IQR Lower Bound
IQR Üst Sınır => IQR Upper Bound
Sayısal sütunlarda IQR (1,5×) sınırlarını aşan aykırı değer tespit edilmedi. => No outliers exceeding IQR (1.5×) bounds were detected in numeric columns.
Dolu Kayıt => Filled Records
En Sık Değer => Most Frequent Value
Öne Çıkan Değişken Korelasyonları => Key Variable Correlations
Değişken A => Variable A
Değişken B => Variable B
İlişki Gücü ve Yönü => Correlation Strength & Direction
Uygulanan İşlem Geçmişi Özeti => Summary of Applied Operations
• Kurumsal Veri Analiz Raporu => • Enterprise Data Analysis Report
• KURUMSAL VERİ ZEKÂSI => • ENTERPRISE DATA INTELLIGENCE
PROFESYONEL VERİ ANALİZ => PROFESSIONAL DATA ANALYSIS
VE KALİTE RAPORU => & QUALITY REPORT
Kaynak Dosya: => Source File:
Aktif Çalışma Sayfası: => Active Worksheet:
Rapor Tarihi: => Report Date:
Ana Tablo => Main Table
Grafik Yorumu: => Chart Commentary:
Puan Bileşenleri => Score Components
Sütun Analizi => Column Analysis
Bütünlük Sorunları => Integrity Issues
Veri kalitesi puanı => Data quality score
Boş hücre % => Empty cells %
Yinelenen satır => Duplicate rows
Aykırı değer (toplam) => Outliers (total)
En sık değer => Most frequent value
EXCEL MASTER PRO Çıktısı => EXCEL MASTER PRO Export
Otomatik oluşturuldu => Automatically generated
Yapılan İşlemler => Applied Operations
Silinen Satırlar => Removed Rows
Silinen Satırlar (karantina — geri alma için) => Removed Rows (quarantine — for undo)
Değiştirilen/Boşaltılan Hücrelerin Eski Değerleri => Previous Values of Modified/Cleared Cells
Kalite Raporu => Quality Report
Eski değer => Previous value
"""

# ---------------------------------------------------------------------------
# DİNAMİK TÜRKÇE ŞABLONLAR → AKICI İNGİLİZCE (SOV -> SVO) DÖNÜŞÜM KURALLARI
# ---------------------------------------------------------------------------
_FREQ_MAP = {"Aylık": "Monthly", "Günlük": "Daily", "Saatlik": "Hourly", "aylık": "monthly", "günlük": "daily", "saatlik": "hourly"}
_AGG_MAP = {"Toplam": "Total", "Ortalama": "Mean", "toplam": "total", "ortalama": "mean"}
_STR_MAP = {"çok güçlü": "very strong", "güçlü": "strong", "orta düzeyde": "moderate", "orta": "moderate", "zayıf": "weak"}
_DIR_MAP = {"pozitif": "positive", "negatif": "negative"}
_SEV_MAP = {"Kritik": "Critical", "Yüksek": "High", "Orta": "Medium", "Düşük": "Low"}


def _num_en(val: str) -> str:
    """Türkçe %12,4 veya 12,4 sayı gösterimini İngilizce ondalık noktaya çevirir (binlik ayracı bozmadan)."""
    if re.fullmatch(r"-?\d+,\d{1,2}", val):
        return val.replace(",", ".")
    return val


REGEX_PATTERNS: list[tuple[re.Pattern, object]] = [
    # --- Dashboard Smart Insights (dashboard_builder.py) ---
    (
        re.compile(r"^Uygulanan temizleme işlemleriyle veri kalite puanı ([\d.,]+) seviyesinden ([\d.,]+)/100 seviyesine yükseldi\.$"),
        lambda m: f"Applied cleaning operations raised the data quality score from {_num_en(m.group(1))} to {_num_en(m.group(2))}/100.",
    ),
    (
        re.compile(r"^Veri setinde %([\d.,]+) eksik veri bulunuyor \(en yüksek '(.+?)' sütununda\)\. Bu durum analiz sonuçlarının güvenilirliğini etkileyebilir\.$"),
        lambda m: f"The dataset contains {_num_en(m.group(1))}% missing data (highest in column '{m.group(2)}'). This may impact the reliability of analysis results.",
    ),
    (
        re.compile(r"^Veri setinde toplam %([\d.,]+) \(([\d.,]+) hücre\) eksik veri tespit edildi; eksiklik en çok '(.+?)' \(%([\d.,]+)\) alanında yoğunlaşıyor\.$"),
        lambda m: f"A total of {_num_en(m.group(1))}% ({m.group(2)} cells) missing data was detected; missingness is most concentrated in '{m.group(3)}' ({_num_en(m.group(4))}%).",
    ),
    (
        re.compile(r"^(.+?) hacminin büyük bölümü \(%([\d.,]+)\) '(.+?)' \((.+?)\) kategorisinde yoğunlaşıyor[.,]$"),
        lambda m: f"A large share ({_num_en(m.group(2))}%) of {m.group(1)} is concentrated in the '{m.group(3)}' ({m.group(4)}) category.",
    ),
    (
        re.compile(r"^'(.+?)' kırılımında en yüksek (.+?) katkısı %([\d.,]+) pay ile '(.+?)' grubuna ait[.,]$"),
        lambda m: f"In the '{m.group(1)}' breakdown, '{m.group(4)}' contributes the highest {m.group(2)} with a {_num_en(m.group(3))}% share.",
    ),
    (
        re.compile(r"^Kayıtların %([\d.,]+)'lik bölümü '(.+?)' \((.+?)\) kategorisinde toplanıyor[.,]$"),
        lambda m: f"{_num_en(m.group(1))}% of records fall under the '{m.group(2)}' ({m.group(3)}) category.",
    ),
    (
        re.compile(r"^'(.+?)' sütununda olağan dışı uç değerler \(([\d.,]+) aykırı kayıt(?:, maks: ([\d.,\-]+))?\) tespit edildi[.,]$"),
        lambda m: f"Unusual extreme values were detected in column '{m.group(1)}' ({m.group(2)} outlier records" + (f", max: {m.group(3)}" if m.group(3) else "") + ").",
    ),
    (
        re.compile(r"^Tabloda ([\d.,]+) adet birebir yinelenen kayıt \(%([\d.,]+)\) bulundu; toplamlarda çift sayıma yol açabilir[.,]$"),
        lambda m: f"{m.group(1)} exact duplicate records ({_num_en(m.group(2))}%) were found in the table, which may cause double counting in totals.",
    ),
    (
        re.compile(r"^Hata Dedektörü (\d+) kritik ve (\d+) yüksek öncelikli kural ihlali saptadı \(toplam ([\d.,]+) etkilenen öğe\)\.$"),
        lambda m: f"Error Detector identified {m.group(1)} critical and {m.group(2)} high-priority rule violations ({m.group(3)} affected items in total).",
    ),
    (
        re.compile(r"^'(.+?)' ile '(.+?)' arasında (çok güçlü|güçlü|orta|zayıf) (pozitif|negatif) korelasyon \(r = ([\d.,\-]+)\) mevcut\.$"),
        lambda m: f"There is a {_STR_MAP.get(m.group(3), m.group(3))} {_DIR_MAP.get(m.group(4), m.group(4))} correlation between '{m.group(1)}' and '{m.group(2)}' (r = {_num_en(m.group(5))}).",
    ),

    # --- Chart Generator Titles, Descriptions & Insights (chart_generator.py) ---
    (
        re.compile(r"^Kümülatif (.+?) Trendi \((Aylık|Günlük|Saatlik)\)$"),
        lambda m: f"Cumulative {m.group(1)} Trend ({_FREQ_MAP[m.group(2)]})",
    ),
    (
        re.compile(r"^(Aylık|Günlük|Saatlik) (Toplam|Ortalama) (.+?) \(Alan\)$"),
        lambda m: f"{_FREQ_MAP[m.group(1)]} {_AGG_MAP[m.group(2)]} {m.group(3)} (Area)",
    ),
    (
        re.compile(r"^(Aylık|Günlük|Saatlik) (Toplam|Ortalama) (.+?) Trendi$"),
        lambda m: f"{_FREQ_MAP[m.group(1)]} {_AGG_MAP[m.group(2)]} {m.group(3)} Trend",
    ),
    (
        re.compile(r"^(.+?) sütununa göre (.+?) değerinin (birikimli toplamı|ortalaması) zaman içindeki gelişimi\.$"),
        lambda m: f"Over-time progression of the {'cumulative sum' if 'birikimli' in m.group(3) else 'average'} of {m.group(2)} by {m.group(1)}.",
    ),
    (
        re.compile(r"^Dönem sonunda (kümülatif toplam|değer) ([\d.,\-]+) seviyesine ulaştı\.$"),
        lambda m: f"By the end of the period, the {'cumulative total' if 'kümülatif' in m.group(1) else 'value'} reached {m.group(2)}.",
    ),
    (
        re.compile(r"^(.+?) bazında (aylık|günlük|saatlik) (toplam|ortalama) (.+?) performansı\.$"),
        lambda m: f"{_FREQ_MAP[m.group(2)].capitalize()} {_AGG_MAP[m.group(3)]} {m.group(4)} performance by {m.group(1)}.",
    ),
    (
        re.compile(r"^Zirve dönem ([\d.]+) \(([\d.,\-]+)\), en düşük dönem ([\d.]+) \(([\d.,\-]+)\)\.\s*(?:İlk dönemden son döneme %([\d.,]+) (artış|azalış) gerçekleşti\.)?$"),
        lambda m: f"Peak period: {m.group(1)} ({m.group(2)}), lowest period: {m.group(3)} ({m.group(4)})."
        + (f" Changed by {_num_en(m.group(5))}% ({'increase' if m.group(6) == 'artış' else 'decrease'}) from first to last period." if m.group(5) else ""),
    ),
    (
        re.compile(r"^En yüksek değer ([\d.]+) \(([\d.,\-]+)\)\.\s*(?:İlk dönemden son döneme %([\d.,]+) (artış|azalış) gerçekleşti\.)?$"),
        lambda m: f"Peak value on {m.group(1)} ({m.group(2)})."
        + (f" Changed by {_num_en(m.group(3))}% ({'increase' if m.group(4) == 'artış' else 'decrease'}) from first to last period." if m.group(3) else ""),
    ),
    (
        re.compile(r"^(.+?) Bazında (Toplam|Ortalama) (.+?) Performansı$"),
        lambda m: f"{_AGG_MAP[m.group(2)]} {m.group(3)} Performance by {m.group(1)}",
    ),
    (
        re.compile(r"^(Toplam|Ortalama) (.+?)$"),
        lambda m: f"{_AGG_MAP[m.group(1)]} {m.group(2)}",
    ),
    (
        re.compile(r"^(.+?) Kategori Dağılımı$"),
        lambda m: f"{m.group(1)} Category Distribution",
    ),
    (
        re.compile(r"^(.+?) kırılımında performans karşılaştırması \(ilk (\d+)\)\.$"),
        lambda m: f"Performance comparison across {m.group(1)} (top {m.group(2)}).",
    ),
    (
        re.compile(r"^Lider kategori '(.+?)' \(([\d.,\-]+)\) toplamın %([\d.,]+)'ini oluşturuyor; en düşük '(.+?)'\.$"),
        lambda m: f"Leading category '{m.group(1)}' ({m.group(2)}) accounts for {_num_en(m.group(3))}% of the total; lowest is '{m.group(4)}'.",
    ),
    (
        re.compile(r"^(.+?) Pay Dağılımı( \(Donut\))?$"),
        lambda m: f"{m.group(1)} Share Distribution{m.group(2) or ''}",
    ),
    (
        re.compile(r"^(.+?) kategorilerinin toplam kayıt içindeki oransal ağırlığı\.$"),
        lambda m: f"Proportional share of {m.group(1)} categories across total records.",
    ),
    (
        re.compile(r"^'(.+?)' %([\d.,]+) pay ile ilk sırada yer alıyor; toplam (\d+) benzersiz kategori mevcut\.$"),
        lambda m: f"'{m.group(1)}' ranks first with a {_num_en(m.group(2))}% share; {m.group(3)} unique categories in total.",
    ),
    (
        re.compile(r"^(.+?) Dağılım Histogramı$"),
        lambda m: f"{m.group(1)} Distribution Histogram",
    ),
    (
        re.compile(r"^(.+?) sayısal değerlerinin yoğunluk dağılımı\.$"),
        lambda m: f"Density distribution of numeric values in {m.group(1)}.",
    ),
    (
        re.compile(r"^Dağılım (sağa çarpık \(yüksek uç değerler mevcut\)|sola çarpık|dengeli/simetriğe yakın)\. Ortalama: ([\d.,\-]+) • Medyan: ([\d.,\-]+) • Std: ([\d.,\-]+)\.$"),
        lambda m: (
            f"Distribution is {'right-skewed (high extreme values present)' if m.group(1).startswith('sağa') else 'left-skewed' if m.group(1).startswith('sola') else 'balanced / near-symmetric'}. "
            f"Mean: {m.group(2)} • Median: {m.group(3)} • Std: {m.group(4)}."
        ),
    ),
    (
        re.compile(r"^(.+?) Kırılımında (.+?) Kutu Grafiği(?: \(Box Plot\))?$"),
        lambda m: f"{m.group(2)} Box Plot by {m.group(1)}",
    ),
    (
        re.compile(r"^(.+?) Kutu Grafiği$"),
        lambda m: f"{m.group(1)} Box Plot",
    ),
    (
        re.compile(r"^Kategorilere göre (.+?) medyan, çeyreklik aralık ve aykırı değer karşılaştırması\.$"),
        lambda m: f"Median, interquartile range and outlier comparison of {m.group(1)} by category.",
    ),
    (
        re.compile(r"^En yüksek medyan '(.+?)' \(([\d.,\-]+)\), en düşük '(.+?)' \(([\d.,\-]+)\)\.$"),
        lambda m: f"Highest median: '{m.group(1)}' ({m.group(2)}), lowest: '{m.group(3)}' ({m.group(4)}).",
    ),
    (
        re.compile(r"^(.+?) [↔×] (.+?) İlişki Analizi(?: \(Scatter\))?$"),
        lambda m: f"{m.group(1)} vs {m.group(2)} Correlation Scatter",
    ),
    (
        re.compile(r"^Pearson korelasyonu r = ([\d.,\-]+) \((çok güçlü|güçlü|orta düzeyde|zayıf) (pozitif|negatif) ilişki\)\.$"),
        lambda m: f"Pearson correlation r = {_num_en(m.group(1))} ({_STR_MAP[m.group(2)]} {_DIR_MAP[m.group(3)]} relationship).",
    ),
    (
        re.compile(r"^En güçlü doğrusal ilişki '(.+?)' ile '(.+?)' sütunları arasında \(r = ([\d.,\-]+)\)\.$"),
        lambda m: f"Strongest linear correlation is between '{m.group(1)}' and '{m.group(2)}' (r = {_num_en(m.group(3))}).",
    ),
    (
        re.compile(r"^(.+?) × (.+?) Çapraz Yoğunluk Matrisi$"),
        lambda m: f"{m.group(1)} × {m.group(2)} Cross-Density Matrix",
    ),
    (
        re.compile(r"^En yoğun kesişim: '(.+?)' × '(.+?)' \(([\d.,]+) kayıt\)\.$"),
        lambda m: f"Densest intersection: '{m.group(1)}' × '{m.group(2)}' ({m.group(3)} records).",
    ),
    (
        re.compile(r"^Dönemsel (.+?) Performans Matrisi \((Toplam|Ortalama) (.+?)\)$"),
        lambda m: f"Periodic {m.group(1)} Performance Matrix ({_AGG_MAP[m.group(2)]} {m.group(3)})",
    ),
    (
        re.compile(r"^(.+?) kırılımında aylık (toplam|ortalama) (.+?) yoğunluğu\.$"),
        lambda m: f"Monthly {_AGG_MAP[m.group(2)]} {m.group(3)} intensity across {m.group(1)}.",
    ),
    (
        re.compile(r"^Zirve hücre: '(.+?)' – (.+?) \(([\d.,\-]+)\)\.$"),
        lambda m: f"Peak cell: '{m.group(1)}' – {m.group(2)} ({m.group(3)}).",
    ),
    (
        re.compile(r"^En yüksek anomali yoğunluğu '(.+?)' sütununda \(([\d.,]+) kayıt, %([\d.,]+)\)\.$"),
        lambda m: f"Highest anomaly concentration is in column '{m.group(1)}' ({m.group(2)} records, {_num_en(m.group(3))}%).",
    ),
    (
        re.compile(r"^(.+?) — Olağan Dışı Değer Noktaları$"),
        lambda m: f"{m.group(1)} — Unusual Value Points",
    ),
    (
        re.compile(r"^Beklenen aralık \[(.+?), (.+?)\]; sınır dışı ([\d.,]+) kayıt saptandı\.$"),
        lambda m: f"Expected IQR range [{m.group(1)}, {m.group(2)}]; {m.group(3)} out-of-range records detected.",
    ),
    (
        re.compile(r"^(💡\s*)?En yüksek eksik veri oranı '(.+?)' sütununda \(%([\d.,]+)\)\.$"),
        lambda m: f"{m.group(1) or ''}Highest missing data ratio is in column '{m.group(2)}' ({_num_en(m.group(3))}%).",
    ),
    (
        re.compile(r"^Zaman Serisi Kayıt Hacmi \((.+?)\)$"),
        lambda m: f"Time-Series Record Volume ({m.group(1)})",
    ),
    (
        re.compile(r"^En yoğun dönem ([\d.]+) \(([\d.,]+) kayıt\)\.$"),
        lambda m: f"Busiest period: {m.group(1)} ({m.group(2)} records).",
    ),
    (
        re.compile(r"^Toplam ([\d.,]+) etkilenen öğe; en kritik başlık: '(.+?)' \((.+?)\)\.$"),
        lambda m: f"{m.group(1)} total affected items; top issue: '{m.group(2)}' ({m.group(3)}).",
    ),

    # --- KPI Subtitles & Deltas (kpi_generator.py & quality.py) ---
    (
        re.compile(r"^([\d.,]+) MB bellek alanı$"),
        lambda m: f"{_num_en(m.group(1))} MB memory footprint",
    ),
    (
        re.compile(r"^(\d+) sayısal • (\d+) diğer$"),
        lambda m: f"{m.group(1)} numeric • {m.group(2)} other",
    ),
    (
        re.compile(r"^([\d.,]+) boş hücre$"),
        lambda m: f"{m.group(1)} empty cells",
    ),
    (
        re.compile(r"^([\d.,]+) dolu hücre$"),
        lambda m: f"{m.group(1)} filled cells",
    ),
    (
        re.compile(r"^%([\d.,]+) tekrar(?: oranı)?$"),
        lambda m: f"{_num_en(m.group(1))}% duplicate rate",
    ),
    (
        re.compile(r"^(\d+) (?:farklı )?kural ihlali$"),
        lambda m: f"{m.group(1)} rule violations",
    ),
    (
        re.compile(r"^(\d+) sayısal sütunda$"),
        lambda m: f"across {m.group(1)} numeric columns",
    ),
    (
        re.compile(r"^([\d.,]+) öğe temizlendi$"),
        lambda m: f"{m.group(1)} items cleaned",
    ),
    (
        re.compile(r"^(?:Not|Seviye): ([A-F]) \((.+?)\)$"),
        lambda m: f"Grade: {m.group(1)} ({ {'Mükemmel': 'Excellent', 'İyi': 'Good', 'Orta': 'Fair', 'Zayıf': 'Weak', 'Kritik': 'Critical'}.get(m.group(2), m.group(2)) })",
    ),
    (
        re.compile(r"^([▲▼]\s*\+?[\d.,\-]+) (kayıt|sütun|puan|hata|öğe)$"),
        lambda m: f"{_num_en(m.group(1))} { {'kayıt': 'rows', 'sütun': 'cols', 'puan': 'pts', 'hata': 'errors', 'öğe': 'items'}[m.group(2)] }",
    ),
    (
        re.compile(r"^([+\-]?[\d.,]+) (puan|öğe|kayıt|sütun|hücre)$"),
        lambda m: f"{_num_en(m.group(1))} { {'puan': 'pts', 'öğe': 'items', 'kayıt': 'rows', 'sütun': 'cols', 'hücre': 'cells'}[m.group(2)] }",
    ),

    # --- Cleaning Engine Suggestions & Outcomes (cleaning_engine.py) ---
    (
        re.compile(r"^'(.+?)': fazladan boşlukları temizle$"),
        lambda m: f"'{m.group(1)}': trim extra whitespace",
    ),
    (
        re.compile(r"^(\d+) hücrede baştaki/sondaki/çift boşluk\.$"),
        lambda m: f"Leading, trailing or double spaces in {m.group(1)} cells.",
    ),
    (
        re.compile(r"^'(.+?)': metni sayıya çevir \((para birimi|yüzde|sayı)\)$"),
        lambda m: f"'{m.group(1)}': convert text to numeric ({ {'para birimi': 'currency', 'yüzde': 'percentage', 'sayı': 'number'}[m.group(2)] })",
    ),
    (
        re.compile(r"^Sütun metin olarak saklanıyor ama değerlerin %(\d+)'i sayısal\.(?: Çevrilemeyen yaklaşık (\d+) hücre boş kalacak \(onay gerekir\)\.)?$"),
        lambda m: f"Stored as text, while {m.group(1)}% of values are numeric."
        + (f" ~{m.group(2)} unparseable cells will become empty (approval required)." if m.group(2) else ""),
    ),
    (
        re.compile(r"^'(.+?)': tarih formatını standartlaştır$"),
        lambda m: f"'{m.group(1)}': standardize date format",
    ),
    (
        re.compile(r"^'(.+?)': Evet/Hayır değerlerini boolean yap$"),
        lambda m: f"'{m.group(1)}': convert Yes/No values to boolean",
    ),
    (
        re.compile(r"^'(.+?)': karışık sütunu sayıya çevir \(çevrilemeyenler boşalır\)$"),
        lambda m: f"'{m.group(1)}': convert mixed column to numeric (unparseable cells cleared)",
    ),
    (
        re.compile(r"^Sayısal ve metinsel değerler karışık; ~(.+?) hücre çevrilemeyecek ve boş kalacak\.$"),
        lambda m: f"Numeric and text values are mixed; ~{m.group(1)} cells cannot be converted and will be cleared.",
    ),
    (
        re.compile(r"^'(.+?)': telefonları standart biçime çevir$"),
        lambda m: f"'{m.group(1)}': standardize phone numbers",
    ),
    (
        re.compile(r"^(\d+) numara \+90 5XX XXX XX XX biçimine çevrilir; (\d+) geçersiz numara dokunulmadan kalır\.$"),
        lambda m: f"{m.group(1)} numbers will be formatted as +90 5XX XXX XX XX; {m.group(2)} invalid numbers remain untouched.",
    ),
    (
        re.compile(r"^'(.+?)': geçersiz telefonları boşalt$"),
        lambda m: f"'{m.group(1)}': clear invalid phone numbers",
    ),
    (
        re.compile(r"^(\d+) geçersiz telefon\.$"),
        lambda m: f"{m.group(1)} invalid phone numbers.",
    ),
    (
        re.compile(r"^'(.+?)': e-postaları küçük harfe çevir/kırp$"),
        lambda m: f"'{m.group(1)}': lowercase & trim e-mails",
    ),
    (
        re.compile(r"^(\d+) adres değişir; (\d+) geçersiz adres dokunulmaz\.$"),
        lambda m: f"{m.group(1)} addresses will be normalized; {m.group(2)} invalid addresses remain untouched.",
    ),
    (
        re.compile(r"^'(.+?)': geçersiz e-postaları boşalt$"),
        lambda m: f"'{m.group(1)}': clear invalid e-mail addresses",
    ),
    (
        re.compile(r"^(\d+) geçersiz e-posta biçimi\.$"),
        lambda m: f"{m.group(1)} invalid e-mail formats.",
    ),
    (
        re.compile(r"^'(.+?)': tutarsız yazımları birleştir$"),
        lambda m: f"'{m.group(1)}': unify inconsistent category spellings",
    ),
    (
        re.compile(r"^(\d+) farklı yazım \(büyük/küçük harf, Türkçe karakter, boşluk\) standartlaşır \((\d+) hücre\)\.$"),
        lambda m: f"{m.group(1)} spelling variants (case, Turkish characters, spacing) will be unified ({m.group(2)} cells).",
    ),
    (
        re.compile(r"^'(.+?)': olası yazım hatalarını birleştir \(öneri\)$"),
        lambda m: f"'{m.group(1)}': merge likely typos (suggestion)",
    ),
    (
        re.compile(r"^Benzer ancak farklı yazılmış nadir değerler: (.+)$"),
        lambda m: f"Rare values with similar spellings: {m.group(1)}",
    ),
    (
        re.compile(r"^'(.+?)': Baş Harfleri Büyüt$"),
        lambda m: f"'{m.group(1)}': Convert to Title Case",
    ),
    (
        re.compile(r"^(\d+) değer 'Baş Harf Büyük' biçiminde değil\.$"),
        lambda m: f"{m.group(1)} values are not in Title Case.",
    ),
    (
        re.compile(r"^'(.+?)': %(\d+) eksik sütunu kaldır \(öneri\)$"),
        lambda m: f"'{m.group(1)}': remove {m.group(2)}% empty column (suggestion)",
    ),
    (
        re.compile(r"^'(.+?)': (\d+) eksik değeri (medyan|ortalama|mod) ile doldur$"),
        lambda m: f"'{m.group(1)}': fill {m.group(2)} missing values with { {'medyan': 'median', 'ortalama': 'mean', 'mod': 'mode'}[m.group(3)] }",
    ),
    (
        re.compile(r"^'(.+?)': (\d+) eksik değere '(.+?)' yaz$"),
        lambda m: f"'{m.group(1)}': fill {m.group(2)} missing values with '{m.group(3)}'",
    ),
    (
        re.compile(r"^'(.+?)': (\d+) aykırı değeri sınıra çek \((?:öneri|suggestion)\)$"),
        lambda m: f"'{m.group(1)}': clip {m.group(2)} outliers to IQR bounds (suggestion)",
    ),
    (
        re.compile(r"^(\d+) satır birebir tekrar \(ilk (?:kayıt|records) korunur\)\.$"),
        lambda m: f"{m.group(1)} exact duplicate rows (first record is kept).",
    ),
    (
        re.compile(r"^(\d+) sütun adında sorun var \(boşluk, özel karakter, anlamsız ad\)\.$"),
        lambda m: f"{m.group(1)} column names have formatting issues (spaces, special characters, placeholder names).",
    ),
    (
        re.compile(r"^(\d+) hücre #N/A, #DIV/0!, null, '-' gibi belirteç içeriyor \((\d+) Excel hata değeri\)\.$"),
        lambda m: f"{m.group(1)} cells contain markers like #N/A, #DIV/0!, null, '-' ({m.group(2)} Excel error tokens).",
    ),
    (
        re.compile(r"^(\d+) satır tamamen boş\.$"),
        lambda m: f"{m.group(1)} rows are completely empty.",
    ),
    (
        re.compile(r"^(\d+) sütun hiç veri içermiyor: (.+)$"),
        lambda m: f"{m.group(1)} columns contain no data: {m.group(2)}",
    ),
    (
        re.compile(r"^'(.+?)': '(.+?)' ile aynı sütunu kaldır$"),
        lambda m: f"'{m.group(1)}': remove duplicate of column '{m.group(2)}'",
    ),
    (
        re.compile(r"^(Metin|Kategori|Eksik veri|Aykırı değer|Doğrulama|Silme|Tür|Sütun|Hatalı hücre) \((\d+)\)$"),
        lambda m: f"{ {'Metin': 'Text', 'Kategori': 'Category', 'Eksik veri': 'Missing Data', 'Aykırı değer': 'Outliers', 'Doğrulama': 'Validation', 'Silme': 'Removal', 'Tür': 'Data Type', 'Sütun': 'Columns', 'Hatalı hücre': 'Invalid Cells'}[m.group(1)] } ({m.group(2)})",
    ),

    # --- Error Detector Suggested Fixes, Details & Dropdown Labels (error_detector.py) ---
    (
        re.compile(r"^\[(Kritik|Yüksek|Orta|Düşük)\] (.+?) — (.+?) \(([\d.,]+) kayıt • Güven %(\d+)\)$"),
        lambda m: (
            f"[{_SEV_MAP[m.group(1)]}] "
            f"{ {'Yanlış tarih formatları': 'Wrong date formats', 'Hatalı e-posta adresleri': 'Invalid e-mail addresses', 'Geçersiz telefon numaraları': 'Invalid phone numbers', 'Yinelenen müşteri kayıtları': 'Duplicate customer records', 'Negatif stok miktarları': 'Negative stock quantities', 'Beklenmeyen fiyat değerleri': 'Unexpected price values', 'Eksik zorunlu alanlar': 'Missing mandatory fields', 'Tutarsız kategoriler': 'Inconsistent categories', 'Sayısal sütunlarda metin değerleri': 'Text values in numeric columns', 'Aykırı değerler': 'Outliers', 'Bozuk sütun isimleri': 'Broken column names', 'Veri tipi uyumsuzlukları': 'Data type mismatches', 'Mantıksal tutarsızlıklar': 'Logical inconsistencies'}.get(m.group(2), m.group(2)) } — "
            f"{'(Entire Table)' if m.group(3) == '(Tüm Tablo)' else m.group(3)} "
            f"({m.group(4)} records • Confidence {m.group(5)}%)"
        ),
    ),
    (
        re.compile(r"^Büyük/küçük harf, Türkçe karakter ve boşluk farkıyla ayrılan (\d+) kategori yazımını birleştir\.$"),
        lambda m: f"Unify {m.group(1)} category spellings differing by case, Turkish characters and spacing.",
    ),
    (
        re.compile(r"^Normal IQR aralığı \[(.+?), (.+?)\] dışındaki değerleri inceleyin veya onayınızla sınıra çekin\.$"),
        lambda m: f"Review values outside the normal IQR range [{m.group(1)}, {m.group(2)}] or clip them with your approval.",
    ),
    (
        re.compile(r"^Dolu değerlerin %([\d.,]+)'i IQR sınırları dışında\.$"),
        lambda m: f"{_num_en(m.group(1))}% of non-empty values fall outside IQR bounds.",
    ),
    (
        re.compile(r"^([\d.,]+) satır tüm sütunlarıyla birebir tekrar ediyor\.$"),
        lambda m: f"{m.group(1)} rows are exact duplicates across all columns.",
    ),
    (
        re.compile(r"^'(.+?)' sütunundaki geçersiz tarih ifadelerini düzeltin veya standart GG\.AA\.YYYY biçimine dönüştürün\.$"),
        lambda m: f"Fix invalid date strings in column '{m.group(1)}' or convert them to standard DD.MM.YYYY format.",
    ),
    (
        re.compile(r"^Karışık tarih yazımlarını \((.+?)\) tek standart GG\.AA\.YYYY biçiminde birleştir\.$"),
        lambda m: f"Unify mixed date notations ({m.group(1)}) into a single standard DD.MM.YYYY format.",
    ),
    (
        re.compile(r"^Aynı sütunda (\d+) farklı tarih yazım biçimi tespit edildi\.$"),
        lambda m: f"{m.group(1)} different date formats were detected in the same column.",
    ),
    (
        re.compile(r"^'(.+?)' sütunundaki negatif miktarları işaret hatasıysa mutlak değere çevirin veya boşaltın \(onay gerekir\)\.$"),
        lambda m: f"Convert negative quantities in '{m.group(1)}' to absolute values if sign error, or clear them (approval required).",
    ),
    (
        re.compile(r"^'(.+?)' sütunundaki sıfır veya negatif fiyat/tutar değerlerini inceleyip onayınızla temizleyin\.$"),
        lambda m: f"Review zero or negative price/amount values in '{m.group(1)}' and clean them with your approval.",
    ),
    (
        re.compile(r"^Medyanın \(([\d.,\-]+)\) 25 katını aşan olağan dışı fiyatları kontrol edin\.$"),
        lambda m: f"Check unusual prices exceeding 25× the median ({m.group(1)}).",
    ),
    (
        re.compile(r"^'(.+?)' alanında %([\d.,]+) eksik veri var \(([\d.,]+) kayıt\); (.+?) ile doldurun veya kaynak kaydı tamamlayın\.$"),
        lambda m: f"'{m.group(1)}' has {_num_en(m.group(2))}% missing data ({m.group(3)} records); fill using {m.group(4)} or complete the source record.",
    ),
    (
        re.compile(r"^'(.+?)' sayısal sütunundaki metin ifadelerini onayınızla karantinaya alıp sütunu sayısal türe dönüştürün\.$"),
        lambda m: f"Quarantine text values in numeric column '{m.group(1)}' with your approval and convert to numeric.",
    ),
    (
        re.compile(r"^'(.+?)' içindeki #N/A, '-' gibi belirteçleri boş hücreye çevirip sütunu sayısallaştırın\.$"),
        lambda m: f"Convert markers such as #N/A and '-' in '{m.group(1)}' to empty cells and convert to numeric.",
    ),
    (
        re.compile(r"^Metin olarak saklanan '(.+?)' sütununu gerçek (.+?) veri tipine dönüştür\.$"),
        lambda m: f"Convert text-stored column '{m.group(1)}' to native { {'para birimi': 'currency', 'yüzde/oran': 'percentage/ratio', 'sayısal': 'numeric', 'tarih': 'date'}.get(m.group(2), m.group(2)) } type.",
    ),
    (
        re.compile(r"^Sütun '(.+?)' tipinde ancak değerlerin %(\d+)'i (.+?)\.$"),
        lambda m: f"Column is stored as '{m.group(1)}', while {m.group(2)}% of values are {m.group(3)}.",
    ),
    (
        re.compile(r"^'(.+?)' sütunundaki Evet/Hayır metinlerini mantıksal \(Boolean\) veri tipine dönüştür\.$"),
        lambda m: f"Convert Yes/No text in '{m.group(1)}' to boolean (True/False) type.",
    ),
    (
        re.compile(r"^'(.+?)' tarihinin '(.+?)' tarihinden sonra olduğu ([\d.,]+) kayıtta tarihleri kontrol edin veya yer değiştirin\.$"),
        lambda m: f"Check or swap dates in {m.group(3)} records where '{m.group(1)}' is later than '{m.group(2)}'.",
    ),
    (
        re.compile(r"^Başlangıç tarihi bitiş tarihinden büyük \((.+?) > (.+?)\)\.$"),
        lambda m: f"Start date is later than end date ({m.group(1)} > {m.group(2)}).",
    ),
    (
        re.compile(r"^'(.+?)' değerinin '(.+?)' çarpımıyla uyuşmadığı ([\d.,]+) satırı onayınızla yeniden hesaplayın\.$"),
        lambda m: f"Recalculate {m.group(3)} rows where '{m.group(1)}' does not match '{m.group(2)}' with your approval.",
    ),
    (
        re.compile(r"^(.+?) ≠ (.+?) aritmetik farkı tespit edildi\.$"),
        lambda m: f"Arithmetic mismatch {m.group(1)} ≠ {m.group(2)} detected.",
    ),
    (
        re.compile(r"^'(.+?)' sütununda \[0, (.+?)\] sınırını aşan oran/yüzde değerlerini düzeltin\.$"),
        lambda m: f"Fix ratio/percentage values in '{m.group(1)}' outside the [0, {m.group(2)}] range.",
    ),
    (
        re.compile(r"^Tekil olması gereken '(.+?)' sütununda mükerrer kayıt numaraları var; onayınızla tekilleştirin\.$"),
        lambda m: f"Unique identifier column '{m.group(1)}' contains duplicate IDs; deduplicate with your approval.",
    ),
    (
        re.compile(r"^'(.+?)' alanında aynı müşteriye ait mükerrer kayıtlar bulundu; birleştirme veya tekilleştirme için inceleyin\.$"),
        lambda m: f"Duplicate records for the same customer were found in '{m.group(1)}'; review for merging or deduplication.",
    ),
    (
        re.compile(r"^Tamamen boş '(.+?)' sütununu onayınızla kaldırın veya veri kaynağını kontrol edin\.$"),
        lambda m: f"Remove completely empty column '{m.group(1)}' with your approval or check the data source.",
    ),

    # --- Column Detector & File Reader Dynamic Notes ---
    (
        re.compile(r"^Değerler para birimi \((.+?)\) sembolü/biçimi içeriyor\.$"),
        lambda m: f"Values contain currency ({m.group(1)}) symbol/format.",
    ),
    (
        re.compile(r"^Değerlerin %(\d+)'i Türkiye il adlarıyla eşleşiyor\.$"),
        lambda m: f"{m.group(1)}% of values match province/city names.",
    ),
    (
        re.compile(r"^Değerlerin %(\d+)'i il adlarıyla eşleşiyor \(kullanıcı onayı önerilir\)\.$"),
        lambda m: f"{m.group(1)}% of values match city names (user approval recommended).",
    ),
    (
        re.compile(r"^Değerlerin %(\d+)'i ülke adlarıyla eşleşiyor\.$"),
        lambda m: f"{m.group(1)}% of values match country names.",
    ),
    (
        re.compile(r"^'(.+?)' önekli standart kayıt kodları tespit edildi\.$"),
        lambda m: f"Standard record codes with prefix '{m.group(1)}' detected.",
    ),
    (
        re.compile(r"^Başlık satırı ilk satırda değil; otomatik algılandı: (.+)$"),
        lambda m: f"Header row is not on the first row; auto-detected at: {m.group(1)}",
    ),
    (
        re.compile(r"^Çok satırlı \(gruplu\) başlık algılandı ve birleştirildi: (.+)$"),
        lambda m: f"Multi-row (grouped) header detected and merged: {m.group(1)}",
    ),
    (
        re.compile(r"^Bazı sütunlarda gerçek başlık bulunamadı; geçici sütun adları korundu: (.+)$"),
        lambda m: f"True header not found for some columns; temporary column names kept: {m.group(1)}",
    ),
    (
        re.compile(r"^Boş sayfalar atlandı: (.+)$"),
        lambda m: f"Empty sheets skipped: {m.group(1)}",
    ),

    # --- UI Dynamic Labels (overview, preview, cleaning, reports, history, batch) ---
    (
        re.compile(r"^(?:🏆\s*)?Öne Çıkan (.+)$"),
        lambda m: f"Top {m.group(1)}",
    ),
    (
        re.compile(r"^(.+?) Payı$"),
        lambda m: f"{m.group(1)} Share",
    ),
    (
        re.compile(r"^Veri türüne göre otomatik seçilen ilk (\d+) grafik \(toplam (\d+)\)$"),
        lambda m: f"Top {m.group(1)} charts auto-selected by data type ({m.group(2)} total)",
    ),
    (
        re.compile(r"^(?:📈\s*)?Tüm Grafikleri ve Özel Grafik Stüdyosunu Aç \((\d+) Grafik\)$"),
        lambda m: f"Open All Charts & Custom Chart Studio ({m.group(1)} Charts)",
    ),
    (
        re.compile(r"^Toplam (\d+) hata grubundan ilk 8 tanesi gösteriliyor\. Tümü ve tek tek düzeltme için \*\*Hata Dedektörü\*\* menüsünü açın\.$"),
        lambda m: f"Showing top 8 of {m.group(1)} error groups. Open **Error Detector** to inspect and fix all items individually.",
    ),
    (
        re.compile(r"^(?:ℹ️\s*)?Dosya Yapısı ve Okuma Notları \((\d+) bildirim\)$"),
        lambda m: f"File Structure & Reading Notes ({m.group(1)} notices)",
    ),
    (
        re.compile(r"^(?:🛡️\s*)?Hataları İncele \((\d+)\)$"),
        lambda m: f"Inspect Errors ({m.group(1)})",
    ),
    (
        re.compile(r"^(?:⚡\s*)?Tüm Güvenli Hataları Otomatik Düzelt \((\d+) grup\)$"),
        lambda m: f"Auto-Fix All Safe Errors ({m.group(1)} groups)",
    ),
    (
        re.compile(r"^(?:🔄\s*)?Düzeltme Öncesi ve Sonrası Karşılaştırma \((\d+) örnek satır\)$"),
        lambda m: f"Before & After Fix Comparison ({m.group(1)} sample rows)",
    ),
    (
        re.compile(r"^(?:📋\s*)?Etkilenen Orijinal Satırlar \((\d+) satır\)$"),
        lambda m: f"Affected Original Rows ({m.group(1)} rows)",
    ),
    (
        re.compile(r"^(?:✅\s*)?Seçili Hatayı Şimdi Düzelt \((.+?) — (.+?)\)$"),
        lambda m: (
            f"Fix Selected Error Now ("
            f"{ {'Yanlış tarih formatları': 'Wrong date formats', 'Hatalı e-posta adresleri': 'Invalid e-mail addresses', 'Geçersiz telefon numaraları': 'Invalid phone numbers', 'Yinelenen müşteri kayıtları': 'Duplicate customer records', 'Negatif stok miktarları': 'Negative stock quantities', 'Beklenmeyen fiyat değerleri': 'Unexpected price values', 'Eksik zorunlu alanlar': 'Missing mandatory fields', 'Tutarsız kategoriler': 'Inconsistent categories', 'Sayısal sütunlarda metin değerleri': 'Text values in numeric columns', 'Aykırı değerler': 'Outliers', 'Bozuk sütun isimleri': 'Broken column names', 'Veri tipi uyumsuzlukları': 'Data type mismatches', 'Mantıksal tutarsızlıklar': 'Logical inconsistencies'}.get(m.group(1), m.group(1)) } — "
            f"{'(Entire Table)' if m.group(2) == '(Tüm Tablo)' else m.group(2)})"
        ),
    ),
    (
        re.compile(r"^Performans için ilk ([\d.,]+) satır gösteriliyor \(toplam ([\d.,]+)\)\.$"),
        lambda m: f"Showing first {m.group(1)} rows for performance ({m.group(2)} total).",
    ),
    (
        re.compile(r"^(?:🔎\s*)?([\d.,]+) eşleşen satır bulundu\.$"),
        lambda m: f"{m.group(1)} matching rows found.",
    ),
    (
        re.compile(r"^(.+?) — (\d+) kayıt$"),
        lambda m: f"{m.group(1)} — {m.group(2)} records",
    ),
    (
        re.compile(r"^(\d+) Sütun$"),
        lambda m: f"{m.group(1)} Columns",
    ),
    (
        re.compile(r"^(\d+) sütun$"),
        lambda m: f"{m.group(1)} columns",
    ),
    (
        re.compile(r"^(?:📦\s*)?Tüm Raporları Tek ZIP Dosyasında İndir \(([\d.,]+ KB)\)$"),
        lambda m: f"Download All Reports as a Single ZIP ({m.group(1)})",
    ),
    (
        re.compile(r"^(?:📦\s*)?Tüm Toplu İşlem Çıktılarını Tek ZIP Dosyasında İndir \(([\d.,]+ KB)\)$"),
        lambda m: f"Download All Batch Outputs as a Single ZIP ({m.group(1)})",
    ),
    (
        re.compile(r"^(?:📥\s*)?İndir \(([\d.,]+ KB)\)$"),
        lambda m: f"Download ({m.group(1)})",
    ),
    (
        re.compile(r"^(?:🧠\s*)?Akıllı Sütun Algılama: (\d+) sütunda eksik/geçici başlık tespit edildi \((\d+) yüksek güvenli tahmin, (\d+) onay bekleyen, (\d+) bilinmeyen\)$"),
        lambda m: f"Smart Column Detection: {m.group(1)} missing/placeholder headers detected ({m.group(2)} high-confidence, {m.group(3)} awaiting approval, {m.group(4)} unknown)",
    ),
    (
        re.compile(r"^(?:🔒\s*)?Yerel Güvenli İşleme • (\d+) Tablo Açık$"),
        lambda m: f"Local Secure Processing • {m.group(1)} Tables Open",
    ),
]
