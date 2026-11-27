@echo off
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
    set "PYEXE=%CD%\.venv\Scripts\python.exe"
) else (
    set "PYEXE=python"
)
set "PYTHONPATH=%CD%\src"
set "DEFAULT_BKP=%USERPROFILE%\Sony_a6700_Backups"
echo ============================================================
echo   Sony a6700 -- 4-Layer 100%% Read-Only Camera Backup
echo   Default output: %DEFAULT_BKP%
echo ============================================================
"%PYEXE%" -I -B -m a6700_suite backup --output-dir "%DEFAULT_BKP%"
echo.
pause
