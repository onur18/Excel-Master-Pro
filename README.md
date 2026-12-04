# 📊 Excel Master Pro — Local-First Data Intelligence & Cleaning Platform

**Excel Master Pro** is a privacy-focused, local-first Python data quality and automated reporting platform built for messy spreadsheets and tabular datasets (`XLSX`, `XLS`, `XLSM`, `CSV`, `TSV`, `ODS`, `JSON`, `Parquet`). 

It automatically resolves shifted or multi-row headers, validates records against 13 business rules, applies reversible (undo-safe) cleaning operations with SQLite audit logging, and generates client-ready PDF, interactive HTML, and formatted Excel deliverables in a single click.

![Excel Master Pro Dashboard](assets/dashboard.png)

---

## ✨ Key Features

* **100% Local Processing:** All parsing, validation, and report generation run locally on your machine—sensitive financial or customer spreadsheets never leave your environment.
* **Smart Schema & Header Inference:** Automatically detects shifted or multi-line headers and infers column types (emails, phone numbers, dates, IDs, currencies) with confidence scoring.
* **13-Rule Error Detector:** Scans datasets for formatting anomalies, invalid emails/phones, negative stock/prices, date inconsistencies, and logical conflicts with severity ratios.
* **Safe & Reversible Auto-Cleaning:** Preserves original files while logging every modified cell and quarantined row in a local SQLite audit trail (`history.db`), supporting full rollback/undo.
* **Multi-File Batch Processing:** Process and standardize multiple workbooks simultaneously in batch mode.
* **One-Click Deliverable Bundle (ZIP):** Exports an 11-section structured PDF analysis report, an interactive HTML dashboard, a formatted clean Excel workbook, quality logs, and CSV outputs in one archive.

---

## 🛠️ Tech Stack

* **Language:** Python 3.10+
* **UI & Interactive Dashboard:** Streamlit
* **Data Processing & Validation:** Pandas, OpenPyXL, PyArrow
* **Audit Logging:** SQLite3
* **Reporting & Visualization:** HTML/CSS templates, PDF generation, interactive charts

---

## 🚀 Getting Started

### 1. Clone the repository
```bash
git clone [https://github.com/onur18/excel-master-pro.git](https://github.com/onur18/excel-master-pro.git)
cd excel-master-pro
