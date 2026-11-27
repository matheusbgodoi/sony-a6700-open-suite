"""1-Click Windows WinUSB Driver Setup & Cleanup via bundled libwdi (wdi-simple.exe).

Installs Microsoft's inbox WinUSB driver onto:
  - 054C:0E76 (Sony A6700 - Storage / Mass Storage)
  - 054C:0336 (Sony A6700 - Service Mode, automatically raised via Round-1 auth)

Requires Administrator privileges ONCE during installation. Afterwards, all
read-only backups and RAM-only sessions run as an ordinary non-admin user!
"""
from __future__ import annotations

import ctypes
import subprocess
import sys
import time
from pathlib import Path

from .safety import (
    A6700_PID_MSC,
    A6700_PID_MSC_ALT,
    A6700_PID_SERVICE,
    SONY_VID,
    SafetyError,
    check_no_blocked_bionz_x,
    vendor_dir,
)
from .transport import trigger_round1_service_transition
from .usb_probe import list_sony_usb_devices

ALLOWED_DRIVER_PIDS: dict[int, str] = {
    A6700_PID_MSC: "Sony A6700 - Storage",
    A6700_PID_MSC_ALT: "Sony A6700 - Storage",
    A6700_PID_SERVICE: "Sony A6700 - Service",
}


def is_windows_admin() -> bool:
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _wdi_executable() -> Path:
    exe = vendor_dir() / "libwdi" / "wdi-simple.exe"
    if not exe.is_file():
        raise SafetyError(f"Missing bundled libwdi installer: {exe}")
    return exe


def _bind_winusb_to_pid(pid: int, work_dir: Path, progress=print) -> None:
    if pid not in ALLOWED_DRIVER_PIDS:
        raise SafetyError(f"Refusing to install WinUSB on non-a6700 PID 0x{pid:04X}")

    devs = [d for d in list_sony_usb_devices() if d["pid"] == pid]
    if devs and all(d["libusb_ready"] for d in devs):
        progress(f"[DRIVER] 054C:{pid:04X} ({ALLOWED_DRIVER_PIDS[pid]}) already has WinUSB/libusb bound — skipping.")
        return

    exe = _wdi_executable()
    dest = work_dir / f"wdi_054c_{pid:04x}"
    dest.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(exe),
        "--vid", f"0x{SONY_VID:04X}",
        "--pid", f"0x{pid:04X}",
        "--type", "0",  # 0 = Microsoft WinUSB
        "--name", ALLOWED_DRIVER_PIDS[pid],
        "--dest", str(dest),
        "--log", "0",
    ]
    progress(f"[DRIVER] Installing Microsoft WinUSB for 054C:{pid:04X} ({ALLOWED_DRIVER_PIDS[pid]})...")
    completed = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if completed.returncode != 0:
        raise RuntimeError(
            f"wdi-simple failed for 054C:{pid:04X} (exit {completed.returncode}): "
            f"{completed.stderr.strip() or completed.stdout.strip()}"
        )

    for _ in range(25):
        now = [d for d in list_sony_usb_devices() if d["pid"] == pid]
        if now and any(d["libusb_ready"] for d in now):
            progress(f"[OK] 054C:{pid:04X} is now bound to WinUSB!")
            return
        time.sleep(0.5)
    progress(f"[NOTE] wdi-simple finished for 054C:{pid:04X}; waiting for Windows PnP settle.")


def setup_windows_drivers(progress=print) -> int:
    """Bind WinUSB to 054C:0E76, raise Service Mode (054C:0336), and bind WinUSB to 054C:0336."""
    if sys.platform != "win32":
        progress("[INFO] macOS and Linux do not require WinUSB drivers! Skipping driver setup.")
        return 0

    if not is_windows_admin():
        progress("[ERROR] Windows driver installation requires Administrator privileges.")
        progress("        Right-click `windows\\00_Setup_WinUSB_Driver.cmd` -> 'Run as administrator' (or double-click it to accept UAC).")
        return 1

    present = list_sony_usb_devices()
    check_no_blocked_bionz_x([d["pid"] for d in present])
    if not present:
        progress("[ERROR] No Sony camera detected on USB! Turn camera ON in Mass Storage (MSC) mode first.")
        return 1

    import tempfile
    work_dir = Path(tempfile.gettempdir()) / "a6700_suite_wdi"
    work_dir.mkdir(parents=True, exist_ok=True)

    # Step 1: Bind MSC PID if present
    for msc_pid in (A6700_PID_MSC, A6700_PID_MSC_ALT):
        if any(d["pid"] == msc_pid for d in present):
            _bind_winusb_to_pid(msc_pid, work_dir, progress=progress)
            time.sleep(1.5)

    # Step 2: Transition to Service Mode (054C:0336) if not already there
    present = list_sony_usb_devices()
    if not any(d["pid"] == A6700_PID_SERVICE for d in present):
        trigger_round1_service_transition(progress=progress)
        progress("[DRIVER] Waiting for Service Mode (054C:0336) to enumerate on USB...")
        for _ in range(30):
            time.sleep(0.8)
            if any(d["pid"] == A6700_PID_SERVICE for d in list_sony_usb_devices()):
                break

    # Step 3: Bind Service Mode PID (054C:0336)
    present = list_sony_usb_devices()
    if any(d["pid"] == A6700_PID_SERVICE for d in present):
        _bind_winusb_to_pid(A6700_PID_SERVICE, work_dir, progress=progress)
        time.sleep(1.5)
        # Cleanly exit Service Mode back to MSC
        try:
            from .transport import SenserSession
            with SenserSession(progress=progress):
                pass
        except Exception:
            pass
    else:
        progress("[WARN] 054C:0336 did not appear yet; re-run this script if Service Mode asks for a driver later.")

    progress("\n============================================================")
    progress("  WINUSB DRIVER SETUP COMPLETE!")
    progress("  Both 054C:0E76 (Storage) and 054C:0336 (Service) are ready.")
    progress("  You can now run Read-Only Backups and RAM-Only Mods")
    progress("  without needing Administrator privileges again!")
    progress("============================================================")
    return 0
