@echo off
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
    set "PYEXE=%CD%\.venv\Scripts\python.exe"
) else (
    set "PYEXE=python"
)
set "PYTHONPATH=%CD%\src"
"%PYEXE%" -I -B -m a6700_suite doctor
echo.
pause
