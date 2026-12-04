@echo off
chcp 65001 >nul
title EXCEL MASTER PRO
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [HATA] Python bulunamadi. Lutfen Python 3.11+ kurun: https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Sanal ortam olusturuluyor...
    python -m venv .venv
)
call ".venv\Scripts\activate.bat"

if not exist ".venv\.deps_ok" (
    echo [2/3] Bagimliliklar kuruluyor ^(ilk calistirmada birkac dakika surebilir^)...
    python -m pip install --upgrade pip >nul
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [HATA] Bagimliliklar kurulamadi. Internet baglantinizi kontrol edin.
        pause
        exit /b 1
    )
    echo ok> ".venv\.deps_ok"
)

echo [3/3] Uygulama baslatiliyor... Tarayicinizda http://localhost:8501 acilacak.
streamlit run app.py --server.headless=false --browser.gatherUsageStats=false
pause
