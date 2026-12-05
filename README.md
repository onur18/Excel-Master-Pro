[![CI](https://github.com/onur18/Excel-Master-Pro/actions/workflows/ci.yml/badge.svg)](https://github.com/onur18/Excel-Master-Pro/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/onur18/Excel-Master-Pro?color=22D3EE&label=Release)](https://github.com/onur18/Excel-Master-Pro/releases)
[![License: MIT](https://img.shields.io/github/license/onur18/Excel-Master-Pro?color=10B981)](https://github.com/onur18/Excel-Master-Pro/blob/main/LICENSE)
[![Live Demo](https://img.shields.io/badge/Live%20Demo-Interactive%20BI-06B6D4?logo=googlechrome&logoColor=white)](https://onur18.github.io/Excel-Master-Pro/demo.html)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-App-FF4B4B?logo=streamlit&logoColor=white)
![Languages](https://img.shields.io/badge/UI-EN%20%7C%20TR-3B82F6)
![Privacy](https://img.shields.io/badge/Privacy-100%25%20Local--First-0F172A)

## Live Demo
[Open the sample interactive dashboard](https://onur18.github.io/Excel-Master-Pro/demo.html)


---

# 📊 EXCEL MASTER PRO (v2.1.0 — Enterprise SaaS BI & Data Intelligence Platform)

**EXCEL MASTER PRO** is an enterprise-grade data processing platform that automatically analyzes complex, messy, and large-scale Excel and tabular datasets, detects 13 distinct business rule and data quality errors, cleans records safely with user confirmation, merges multiple files via intelligent column mapping, and exports client-ready **Professional PDF & Interactive BI HTML** report packages in a single click.

---

## ✨ Key Features (Phase 1 + Phase 2)

### 1. Enterprise SaaS Business Intelligence (BI) Dashboard Architecture (`ui/overview.py`, `ui/common.py`, `dashboard/`, `utils/i18n.py`)
- **Bilingual Interface (`EN / TR` Switcher & URL Routing):** Instant one-click switching between English (`🇬🇧 EN`) and Turkish (`🇹🇷 TR`) across the navigation sidebar, persistent topbar, onboarding flow, smart column detection headers, and executive overview — supporting `?lang=en` and `?lang=tr` URL query parameters for direct localized sharing.
- **Modern Dark Navy & Turquoise SaaS Interface:** Built following enterprise Business Intelligence (Power BI / Tableau / Modern SaaS Analytics) design standards with dark navy (`#070E1B` / `#101D33`) card layouts, electric blue and turquoise accents, SVG-icon KPI cards, and responsive grids.
- **11-Module Left Sidebar:** `Overview`, `Data Preview`, `Data Quality`, `Error Detector`, `Auto-Cleaning`, `Data Analysis`, `Charts`, `Reporting`, `Batch Processing`, `Action History`, `Settings`.
- **Persistent Topbar:** Displays active file name, upload timestamp, worksheet selector, quick file swap/upload trigger, and a one-click **Generate Report** action button.
- **6 Before/After Comparative KPI Cards:** `Total Records`, `Total Columns`, `Missing Data Rate`, `Duplicate Records`, `Detected Errors`, and `Data Quality Score (0–100)` — complete with pre- and post-cleaning delta badges.
- **Smart Analytical Insights & Prioritized Charts:** Goes beyond raw metrics by generating data-driven executive commentary on completeness, category concentration, statistical outliers, and error clusters alongside tailored two-column visualizations.

### 2. Advanced File Ingestion & Smart Column Detection (`core/file_reader.py`, `core/column_detector.py`)
- **Supported Formats:** `XLSX`, `XLS`, `XLSM`, `ODS`, `CSV`, `TSV`, `TXT`, `JSON`, `Parquet`.
- **Smart Header & Column Inference:**
  - Automatically resolves shifted headers (not located on the first row), merged cells, and **two-tier (parent group + sub-header) Excel headers**.
  - Assigns temporary identifiers (`Col_1`, `Col_2`, ...) to headerless files without dropping the first data row, inferring semantic column types (`Email`, `Phone`, `National ID`, `Date`, `City`, `Country`, `Gender`, `Status`, `Order/Customer ID`, `Full Name`, `Amount`, `Quantity`) from cell contents.
  - Prompts the user for confirmation whenever prediction confidence is low; **never hallucinates or fabricates column names when true headers are unknown**, preserving temporary names and notifying the user.

### 3. Automated Error Detector (`core/error_detector.py`, `ui/error_detector.py`)
Automatically scans datasets across 13 core data quality and business rule error classes:
1. Malformed date formats
2. Invalid email addresses
3. Invalid phone numbers
4. Duplicate customer records
5. Negative stock quantities
6. Unexpected price values (`<= 0`)
7. Missing required fields
8. Inconsistent categories (casing, whitespace, and typo variants)
9. Text values in numeric columns
10. Statistical outliers (`IQR`)
11. Corrupted or malformed column names
12. Data type mismatches
13. Logical inconsistencies (`Start Date > End Date`, `Quantity × Unit Price ≠ Total Amount`, invalid age or percentage values)

- Displays **Severity Level (`Critical` / `High` / `Medium` / `Low`)**, affected record count, sample values, recommended remediation, and an **Auto-Fix Confidence Score (`0–100%`)** for every detected issue.
- Provides a row-level **Before & After Comparison** preview; destructive actions (row deletion or overwriting) are never executed without explicit user approval.

### 4. One-Click Professional Report Generation (`ui/reports.py`, `exporters/`)
Client-ready deliverables generated in a single batch when clicking **"Generate Professional Report"**:
- **Professional PDF Analysis Report (`.pdf`):** Cover page, file metadata, KPI cards, data quality score, missing value analysis, error detector breakdown, outlier analysis, statistical summary, high-resolution charts, chart commentary, pre/post-cleaning comparison, and overall evaluation (with full UTF-8 / Turkish character support).
- **Interactive HTML Dashboard (`.html`):** Self-contained, offline-capable SaaS BI visual analytics report.
- **Cleaned Excel Workbook (`.xlsx`):** Formatted output featuring conditional formatting, auto-filters, frozen header panes, quality summary, audit log, and quarantine sheets.
- **Data Quality Report (`.xlsx`)**, **Action History (`.xlsx`)**, **Injection-Safe CSV (`.csv`)**, and a **Single-File ZIP Package (`.zip`)**.

### 5. Multi-Excel Batch Processing (`core/batch_processor.py`, `ui/batch.py`)
- **MODE 1 (Clean & Report Separately):** Analyzes and safely cleans multiple files individually, generating dedicated Excel + HTML + PDF reports for each workbook.
- **MODE 2 (Smart Map & Merge into Master Table):** Automatically aligns synonymous columns across disparate files (`müşteri_adı`, `müşteri adı`, `Customer Name` → `Customer Name`), merging them into a unified table upon user confirmation while preserving source lineage (`Source_File`).
- **Fault Isolation:** A corrupted or unreadable file never halts processing for the rest of the batch; all outputs are delivered via a summary dashboard and a consolidated **ZIP** archive.

---

## 🗂️ Project Architecture

```text
excel_master_pro/
├── app.py                     # Main Streamlit entry point (EN/TR switcher, 11-module sidebar + Topbar)
├── config.py                  # Centralized SaaS BI configuration and color palette
├── requirements.txt           # Python dependencies
├── run.bat                    # Windows one-click setup & launch script
├── core/
│   ├── file_reader.py         # Multi-format, multi-row/shifted-header ingestion engine
│   ├── file_validator.py      # Extension, magic-byte, zip-bomb, and macro validation
│   ├── column_detector.py     # Type inference, content-based header detection & canonical mapping
│   ├── error_detector.py      # 13-rule Automated Error Detector & Before/After preview
│   ├── cleaning_engine.py     # Recommendation, approval, quarantine & undo-safe cleaning engine
│   ├── batch_processor.py     # Multi-file MODE 1 & MODE 2 batch processing engine
│   ├── anomaly_detector.py    # IQR, MAD Z-score, Isolation Forest & integrity checks
│   ├── data_profiler.py       # Column-level statistical and structural profiler
│   ├── data_analyzer.py       # Data quality scoring and correlation analysis
│   ├── data_transformer.py    # Column operations, safe AST formulas, pivot & DuckDB SQL
│   └── file_comparator.py     # Two-table/file comparison and diff analysis
├── dashboard/
│   ├── kpi_generator.py       # 6 core KPI card generator with Before/After delta tracking
│   ├── chart_generator.py     # Priority-ranked BI charts, gauges & quality heatmaps
│   └── dashboard_builder.py   # Smart analytical insights, category shares & dashboard assembler
├── exporters/
│   ├── pdf_exporter.py        # 12-section enterprise PDF analysis report generator
│   ├── html_exporter.py       # Standalone interactive SaaS BI HTML dashboard exporter
│   ├── excel_exporter.py      # Formatted XlsxWriter workbook & diff report exporter
│   └── csv_exporter.py        # Formula-injection-protected CSV exporter
├── ui/                        # 11 localized Streamlit page modules, shared Topbar/CSS & session state
├── utils/
│   ├── i18n.py                # Centralized English/Turkish (EN/TR) localization & URL query routing
│   ├── helpers.py             # Number, date, and formatting utilities
│   ├── validators.py          # Input sanitization & safe filename guards
│   ├── logger.py              # PII-masked application logging
│   └── history.py             # SQLite action history persistence
└── tests/                     # Comprehensive Phase 1 + Phase 2 Pytest test suite
```

---

## 🚀 Installation & Running

### Windows (One-Click)
```bat
run.bat
```

### Manual Setup & Launch
```bash
pip install -r requirements.txt
streamlit run app.py
```

### Running Tests
```bash
python -m pytest -v
```

---

## 🛡️ Security & Data Integrity Principles
- Uploaded files are processed **100% locally** on your machine; no data is ever transmitted to external networks.
- Original files remain untouched and are automatically backed up under `output/originals/`.
- No rows or columns are deleted without explicit user approval; modified or removed records are preserved in quarantine and can be restored anytime via **Undo**.
- VBA macros inside `.xlsm` workbooks are automatically detected and strictly blocked from execution.
