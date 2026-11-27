@echo off
rem 1-Click Windows WinUSB Driver Installer for Sony a6700 (054C:0E76 & 054C:0336)
rem Automatically requests Administrator privileges via UAC if double-clicked!
cd /d "%~dp0.."

net session >nul 2>&1
if %errorLevel% neq 0 (
    echo Requesting Administrator privileges to bind Microsoft WinUSB driver...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

if exist ".venv\Scripts\python.exe" (
    set "PYEXE=%CD%\.venv\Scripts\python.exe"
) else (
    set "PYEXE=python"
)

set "PYTHONPATH=%CD%\src"
"%PYEXE%" -I -B -m a6700_suite driver-setup
echo.
pause
