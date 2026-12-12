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

"%PY_EXE%" -m unittest discover -s tests -v
if errorlevel 1 (
    echo.
    echo [FAILED] Some tests failed.
) else (
    echo.
    echo [SUCCESS] All GridPulse tests passed!
)
if "%~1"=="--nopause" exit /b %errorlevel%
pause
