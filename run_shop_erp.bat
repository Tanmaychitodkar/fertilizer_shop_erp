@echo off
title Fertilizer Shop ERP - Local System
color 0A

echo ===================================================
echo     STARTING FERTILIZER SHOP ERP (LOCAL SYSTEM)
echo ===================================================
echo.

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found in .venv!
    echo Please make sure the .venv directory is present.
    pause
    exit /b 1
)

echo [1/3] Running quick system check...
.venv\Scripts\python.exe manage.py check
if %errorlevel% neq 0 (
    echo [ERROR] System check failed. Please check error messages above.
    pause
    exit /b %errorlevel%
)

echo [2/3] Checking database migrations...
.venv\Scripts\python.exe manage.py migrate --noinput

echo [3/3] Opening browser and starting local server...
start http://127.0.0.1:8000/

echo.
echo ===================================================
echo   ERP is now running at: http://127.0.0.1:8000/
echo   Press CTRL + C in this window to stop the server.
echo ===================================================
echo.

.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
pause
