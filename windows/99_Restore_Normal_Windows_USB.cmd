@echo off
rem 1-Click Restore Default Windows USB Mass Storage (USBSTOR) for Sony a6700
rem Removes custom WinUSB INF for 054C:0E76 so Windows Explorer mounts your SD card drive letter again!
cd /d "%~dp0.."

net session >nul 2>&1
if %errorLevel% neq 0 (
    echo Requesting Administrator privileges to restore Windows USBSTOR driver...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

if exist ".venv\Scripts\python.exe" (
    set "PYEXE=%CD%\.venv\Scripts\python.exe"
) else (
    set "PYEXE=python"
)

set "PYTHONPATH=%CD%\src"
"%PYEXE%" -I -B -m a6700_suite driver-restore
echo.
pause
