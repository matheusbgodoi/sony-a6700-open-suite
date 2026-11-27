#!/usr/bin/env bash
# macOS (Apple Silicon M1..M5 & Intel) Zero-Driver Launcher for Sony a6700 Open Suite
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -x ".venv/bin/python" ]; then
    echo "[SETUP] Creating Python virtual environment in .venv ..."
    python3 -m venv .venv
    .venv/bin/pip install --upgrade pip -q
    .venv/bin/pip install -r requirements.txt -q
fi

export PYTHONPATH="$PWD/src"
echo "======================================================================"
echo "  SONY ALPHA 6700 (FW v2.00) -- ZERO-FLASH OPEN SUITE (macOS)"
echo "  Note: Direct USB takeover on macOS prompts for sudo password."
echo "======================================================================"
echo "  1) Doctor & Offline Integrity Check (no sudo)"
echo "  2) 4-Layer Read-Only Full Camera Backup (sudo)"
echo "  3) 1-Plug RAM: Open Gate 4K 3:2 + Power-Off Shutter Curtain (sudo)"
echo "  4) 1-Plug RAM: Open Gate + Cine EI + FX2 FL2/FL3 + Shutter (sudo)"
echo "  5) 1-Plug RAM: Open Gate + Cine EI + 4 Fuji Sims + Shutter (sudo)"
echo "  6) Restore Factory-Stock Creative Look Cache (sudo)"
echo "======================================================================"
read -r -p "Choose [1-6]: " opt

case "$opt" in
  1) .venv/bin/python -I -B -m a6700_suite doctor ;;
  2) sudo PYTHONPATH="$PWD/src" .venv/bin/python -I -B -m a6700_suite backup --output-dir "$HOME/Sony_a6700_Backups" ;;
  3) sudo PYTHONPATH="$PWD/src" .venv/bin/python -I -B -m a6700_suite ram --profile opengate-shutter ;;
  4) sudo PYTHONPATH="$PWD/src" .venv/bin/python -I -B -m a6700_suite ram --profile cinema-fx2 ;;
  5) sudo PYTHONPATH="$PWD/src" .venv/bin/python -I -B -m a6700_suite ram --profile cinema-fuji ;;
  6) sudo PYTHONPATH="$PWD/src" .venv/bin/python -I -B -m a6700_suite ram --modules restore-looks ;;
  *) echo "Cancelled." ;;
esac
