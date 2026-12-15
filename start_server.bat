@echo off
title VeriText AI v4 Server (FastAPI + CUDA FP16 + 8 Hybrid Models EN/VI)
echo ======================================================================
echo   KHOI DONG VERITEXT AI v4 SERVER - DO AN CHUYEN NGANH (CHU DE 6)
echo   Song ngu EN/VI: 8 mo hinh Hybrid v4 + EasyOCR (CUDA FP16 ^<= 1.80 GB)
echo   Showcase: http://localhost:8000/  ^|  Workspace: /workspace
echo ======================================================================
echo.

cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo [!] LOI: Khong tim thay moi truong ao venv!
    pause
    exit /b 1
)

echo [*] Dang khoi dong server va nap 8 mo hinh Hybrid v4 (CUDA FP16 / CPU), vui long cho (~25-35s)...
cd backend
..\venv\Scripts\python.exe run_server.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [!] Co loi xay ra khi chay server.
    pause
)
