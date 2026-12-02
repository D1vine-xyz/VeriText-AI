@echo off
title VeriText AI Server (FastAPI + CUDA GPU + Bilingual EN/VI)
echo ======================================================================
echo   KHOI DONG VERITEXT AI SERVER - DO AN CHUYEN NGANH (CHU DE 6)
echo   Song ngu EN/VI: Ensemble 3 PLMs + PhoBERT v2 + EasyOCR (CUDA FP16)
echo   Showcase: http://localhost:8000/  ^|  Workspace: /workspace
echo ======================================================================
echo.

cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo [!] LOI: Khong tim thay moi truong ao venv!
    pause
    exit /b 1
)

echo [*] Dang khoi dong server va nap 4 mo hinh (CUDA GPU / CPU), vui long cho...
cd backend
..\venv\Scripts\python.exe run_server.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [!] Co loi xay ra khi chay server.
    pause
)
