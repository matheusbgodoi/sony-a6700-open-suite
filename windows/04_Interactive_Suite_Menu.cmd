@echo off
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
    set "PYEXE=%CD%\.venv\Scripts\python.exe"
) else (
    set "PYEXE=python"
)
set "PYTHONPATH=%CD%\src"

:menu
cls
echo ======================================================================
echo   SONY ALPHA 6700 (FW v2.00) -- ZERO-FLASH OPEN SUITE
echo   100%% Volatile RAM-Only Customizations ^& Read-Only NAND Backups
echo ======================================================================
echo.
echo   [1] Doctor ^& USB Status Check (Zero USB Writes)
echo   [2] Read-Only Camera Probe (Verify Stock FW v2.00 AP + CP RAM)
echo   [3] 1-Plug Combo: Open Gate 4K 3:2 + Power-Off Shutter Curtain
echo   [4] 1-Plug Combo: Open Gate 4K 3:2 + Cine EI + FX2 FL2/FL3 + Shutter
echo   [5] 1-Plug Combo: Open Gate 4K 3:2 + Cine EI + 4 Fuji Sims + Shutter
echo   [6] Open Gate 4K 3:2 Only (3840x2560 HS/S/S-I + Gyroflow)
echo   [7] Power-Off Anti-Dust Shutter Curtain Only (RAM)
echo   [8] Restore Factory-Stock Creative Look Cache
echo   [9] Launch Open Gate Framing ^& 94-IRE Waveform Demo HUD
echo   [C] Clean /tmp/jiritsu/ Staging Workspace
echo   [Q] Quit
echo.
set /p choice="Select an option: "

if /I "%choice%"=="1" "%PYEXE%" -I -B -m a6700_suite doctor & pause & goto menu
if /I "%choice%"=="2" "%PYEXE%" -I -B -m a6700_suite ram --modules probe og-probe & pause & goto menu
if /I "%choice%"=="3" "%PYEXE%" -I -B -m a6700_suite ram --profile opengate-shutter & pause & goto menu
if /I "%choice%"=="4" "%PYEXE%" -I -B -m a6700_suite ram --profile cinema-fx2 & pause & goto menu
if /I "%choice%"=="5" "%PYEXE%" -I -B -m a6700_suite ram --profile cinema-fuji & pause & goto menu
if /I "%choice%"=="6" "%PYEXE%" -I -B -m a6700_suite ram --modules open-gate & pause & goto menu
if /I "%choice%"=="7" "%PYEXE%" -I -B -m a6700_suite ram --modules shutter & pause & goto menu
if /I "%choice%"=="8" "%PYEXE%" -I -B -m a6700_suite ram --modules restore-looks & pause & goto menu
if /I "%choice%"=="9" "%PYEXE%" -I -B -m a6700_suite hud --demo & goto menu
if /I "%choice%"=="C" "%PYEXE%" -I -B -m a6700_suite ram --clean & pause & goto menu
if /I "%choice%"=="Q" exit /b 0
goto menu
