@echo off
setlocal enabledelayedexpansion
title LaundryPak - Starting Application
cd /d "%~dp0"

echo ============================================
echo   LaundryPak - Smart Garment Care Server
echo ============================================
echo.

REM Prefer local virtual environment if present
set "PYTHON_CMD="
if exist ".venv\Scripts\python.exe" (
    set "PYTHON_CMD=.venv\Scripts\python.exe"
) else (
    where python >nul 2>nul
    if %errorlevel%==0 (
        set "PYTHON_CMD=python"
    ) else (
        where py >nul 2>nul
        if %errorlevel%==0 (
            set "PYTHON_CMD=py -3"
        )
    )
)

if "%PYTHON_CMD%"=="" (
    echo [ERROR] Python 3 was not found on PATH and no .venv folder exists.
    echo Please install Python 3.10+ from https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

REM Verify Flask is available; install requirements automatically if missing
%PYTHON_CMD% -c "import flask" >nul 2>nul
if not %errorlevel%==0 (
    echo [INFO] Installing dependencies from requirements.txt...
    %PYTHON_CMD% -m pip install -r requirements.txt
    if not %errorlevel%==0 (
        echo [ERROR] Failed to install dependencies.
        pause
        exit /b 1
    )
)

echo [INFO] Starting LaundryPak at http://127.0.0.1:5000
echo [INFO] Press Ctrl+C in this window to stop the server.
echo.

REM Open the browser shortly after the server binds
start "" /b cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:5000"

%PYTHON_CMD% run.py
if not %errorlevel%==0 (
    echo.
    echo [ERROR] Application exited with code %errorlevel%.
    pause
    exit /b %errorlevel%
)

endlocal
