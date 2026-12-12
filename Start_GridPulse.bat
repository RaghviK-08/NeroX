@echo off
setlocal
cd /d "%~dp0"

set "PY_EXE="
if exist "%LOCALAPPDATA%\Python\pythoncore-3.15-64\python.exe" set "PY_EXE=%LOCALAPPDATA%\Python\pythoncore-3.15-64\python.exe"
if "%PY_EXE%"=="" where py >nul 2>nul && set "PY_EXE=py"
if "%PY_EXE%"=="" where python >nul 2>nul && set "PY_EXE=python"

if "%PY_EXE%"=="" (
    echo [ERROR] Python was not found on this PC.
    pause
    exit /b 1
)

echo Starting GridPulse Local City Brain...
echo Opening http://127.0.0.1:8000 in your browser...
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8000"
"%PY_EXE%" run.py
pause
