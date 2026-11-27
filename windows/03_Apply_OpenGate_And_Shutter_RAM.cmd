@echo off
rem 1-Plug Zero-Flash RAM Combo: 4K 3:2 Open Gate + Anti-Dust Power-Off Shutter Curtain
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
    set "PYEXE=%CD%\.venv\Scripts\python.exe"
) else (
    set "PYEXE=python"
)
set "PYTHONPATH=%CD%\src"
"%PYEXE%" -I -B -m a6700_suite ram --profile opengate-shutter
echo.
pause
