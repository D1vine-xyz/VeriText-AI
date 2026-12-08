@echo off
title VeriText AI Mobile (Expo SDK 58 + React Native)
echo ======================================================================
echo   KHOI DONG VERITEXT AI MOBILE - EXPO GO / ANDROID / IOS
echo   Dong bo thoi gian thuc voi Backend FastAPI (Port 8000)
echo ======================================================================
echo.

cd /d "%~dp0"

if not exist "frontend\mobile\package.json" (
    echo [!] LOI: Khong tim thay thu muc frontend\mobile!
    pause
    exit /b 1
)

if not exist "frontend\mobile\node_modules" (
    echo [!] LOI: Chua cai dat dependencies trong frontend\mobile\node_modules!
    echo [*] Vui long chay lenh sau truoc khi khoi dong:
    echo     cd frontend\mobile ^&^& npm install
    pause
    exit /b 1
)

where adb >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    echo [*] Phat hien ADB. Dang thiet lap USB port forwarding ^(tcp:8000 -^> tcp:8000^)...
    adb reverse tcp:8000 tcp:8000 >nul 2>&1
    if %ERRORLEVEL% EQU 0 (
        echo [v] Da ket noi ADB reverse! Dien thoai Android qua USB co the dung http://localhost:8000
    ) else (
        echo [i] Khong co thiet bi Android qua USB hoac chua bat USB Debugging ^(bo qua ADB reverse^).
    )
) else (
    echo [i] Khong tim thay adb trong PATH ^(dung ket noi Wi-Fi LAN neu test tren dien thoai^).
)

echo.
echo ----------------------------------------------------------------------
echo   HUONG DAN KET NOI EXPO GO:
echo   1. Dam bao da chay start_server.bat ^(Backend FastAPI port 8000^).
echo   2. Neu cam cap USB Android ^(co ADB^): giu Server URL = http://localhost:8000
echo   3. Neu dung Wi-Fi cung mang: nhap IP LAN cua may tinh vao Tab Cai dat
echo      ^(vi du: http://192.168.1.x:8000 - xem IP trong ipconfig / start_server.bat^).
echo ----------------------------------------------------------------------
echo.

cd /d "%~dp0frontend\mobile"
echo [*] Dang khoi dong Metro Bundler ^(npx expo start^)...
call npx expo start

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [!] Expo CLI da dung voi ma loi %ERRORLEVEL%.
    pause
)
