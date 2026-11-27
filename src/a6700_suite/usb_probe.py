"""Cross-platform Sony USB enumeration, driver inspection, and SD card discovery.

On Windows, queries SetupAPI via ctypes (no administrator privileges required)
so devices are visible even before WinUSB is bound. Also provides a fresh
libusb-1.0 backend factory for Windows, macOS, and Linux.
"""
from __future__ import annotations

import ctypes
import os
import re
import string
import sys
from pathlib import Path

from .safety import (
    A6700_PID_MSC,
    A6700_PID_MSC_ALT,
    A6700_PID_MTP,
    A6700_PID_PC_REMOTE,
    A6700_PID_POWERED_OFF,
    A6700_PID_SERVICE,
    BIONZ_X_BLOCKED_PIDS,
    SONY_VID,
    check_no_blocked_bionz_x,
)

PID_DESCRIPTIONS: dict[int, str] = {
    A6700_PID_POWERED_OFF: "Powered OFF / USB Bus-Powered Charging (or post-service reset)",
    A6700_PID_MSC: "Mass Storage (MSC) — Primary Mode for Backup & RAM Mods",
    A6700_PID_MSC_ALT: "Mass Storage (MSC Alternate PID)",
    A6700_PID_MTP: "Media Transfer Protocol (MTP) — Switch to Mass Storage in Camera Menu",
    A6700_PID_PC_REMOTE: "PC Remote (PTP / SDIO) — Used for Tethered Multi-Exposure",
    A6700_PID_SERVICE: "Sony Service / Jiritsu Mode (Senser Authenticated)",
}

WINUSB_SERVICES = frozenset({"winusb", "libusb0", "libusbk"})


def resolve_libusb1_path() -> str | None:
    """Locate libusb-1.0 shared library via libusb-package or system paths."""
    try:
        import libusb_package

        lib_path = libusb_package.get_library_path()
        if lib_path and Path(lib_path).is_file():
            return str(lib_path)
    except Exception:
        pass

    candidates = [
        Path(sys.executable).parent / "libusb-1.0.dll",
        Path("/opt/homebrew/lib/libusb-1.0.dylib"),
        Path("/usr/local/lib/libusb-1.0.dylib"),
        Path("/usr/lib/x86_64-linux-gnu/libusb-1.0.so.0"),
        Path("/usr/lib/aarch64-linux-gnu/libusb-1.0.so.0"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


_FRESH_BACKEND_REFS: list = []


def get_fresh_libusb_backend():
    """Return an uncached PyUSB libusb1 backend so newly enumerated PIDs are seen."""
    import usb.backend.libusb1 as libusb1

    lib_path = resolve_libusb1_path()
    backend = libusb1.get_backend(find_library=(lambda _: lib_path) if lib_path else None)
    if backend is None:
        return None
    # Force a fresh libusb_context so Windows driver swaps / 0x0336 transitions are detected
    try:
        if getattr(libusb1, "_lib", None) is not None:
            fresh = libusb1._LibUSB(libusb1._lib)
            _FRESH_BACKEND_REFS.append(fresh)
            return fresh
    except Exception:
        pass
    return backend


def _windows_setupapi_sony_devices() -> list[dict]:
    """Enumerate present Sony (VID_054C) USB devices on Windows using SetupAPI."""
    if sys.platform != "win32":
        return []

    from ctypes import wintypes

    setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
    DIGCF_PRESENT = 0x00000002
    DIGCF_ALLCLASSES = 0x00000004
    SPDRP_HARDWAREID = 0x00000001
    SPDRP_SERVICE = 0x00000004
    SPDRP_FRIENDLYNAME = 0x0000000C
    SPDRP_DEVICEDESC = 0x00000000

    class SP_DEVINFO_DATA(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("ClassGuid", ctypes.c_byte * 16),
            ("DevInst", wintypes.DWORD),
            ("Reserved", ctypes.c_void_p),
        ]

    setupapi.SetupDiGetClassDevsW.argtypes = [
        ctypes.c_void_p, wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD
    ]
    setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    setupapi.SetupDiEnumDeviceInfo.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(SP_DEVINFO_DATA)
    ]
    setupapi.SetupDiEnumDeviceInfo.restype = wintypes.BOOL
    setupapi.SetupDiGetDeviceRegistryPropertyW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(SP_DEVINFO_DATA),
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    setupapi.SetupDiGetDeviceRegistryPropertyW.restype = wintypes.BOOL
    setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

    hdev = setupapi.SetupDiGetClassDevsW(None, "USB", None, DIGCF_PRESENT | DIGCF_ALLCLASSES)
    invalid = ctypes.c_void_p(-1).value
    if not hdev or hdev == invalid:
        return []

    def _get_prop(dev_info: SP_DEVINFO_DATA, prop_id: int) -> str:
        buf = ctypes.create_unicode_buffer(1024)
        reg_type = wintypes.DWORD()
        req = wintypes.DWORD()
        ok = setupapi.SetupDiGetDeviceRegistryPropertyW(
            hdev, ctypes.byref(dev_info), prop_id, ctypes.byref(reg_type),
            buf, ctypes.sizeof(buf), ctypes.byref(req)
        )
        if not ok:
            return ""
        return buf.value.strip()

    results: list[dict] = []
    seen_pids: set[tuple[int, str]] = set()
    try:
        idx = 0
        while True:
            info = SP_DEVINFO_DATA()
            info.cbSize = ctypes.sizeof(SP_DEVINFO_DATA)
            if not setupapi.SetupDiEnumDeviceInfo(hdev, idx, ctypes.byref(info)):
                break
            idx += 1
            hwid = _get_prop(info, SPDRP_HARDWAREID)
            match = re.search(r"VID_054C&PID_([0-9A-Fa-f]{4})", hwid, re.IGNORECASE)
            if not match:
                continue
            # Skip secondary composite HID child interfaces if root parent already recorded
            pid = int(match.group(1), 16)
            service = _get_prop(info, SPDRP_SERVICE).lower()
            key = (pid, service)
            if key in seen_pids:
                continue
            seen_pids.add(key)
            name = _get_prop(info, SPDRP_FRIENDLYNAME) or _get_prop(info, SPDRP_DEVICEDESC)
            results.append({
                "vid": SONY_VID,
                "pid": pid,
                "vid_pid": f"054C:{pid:04X}",
                "name": name,
                "service": service or "(no driver)",
                "libusb_ready": service in WINUSB_SERVICES,
                "mode_description": BIONZ_X_BLOCKED_PIDS.get(
                    pid, PID_DESCRIPTIONS.get(pid, "Unknown Sony USB Device")
                ),
                "blocked_bionz_x": pid in BIONZ_X_BLOCKED_PIDS,
            })
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hdev)
    return results


def list_sony_usb_devices() -> list[dict]:
    """Return all connected Sony (0x054C) USB devices across Windows, macOS, and Linux."""
    if sys.platform == "win32":
        return _windows_setupapi_sony_devices()

    import usb.core

    backend = get_fresh_libusb_backend()
    devices = list(usb.core.find(find_all=True, idVendor=SONY_VID, backend=backend) or [])
    rows: list[dict] = []
    for dev in devices:
        pid = int(dev.idProduct)
        rows.append({
            "vid": SONY_VID,
            "pid": pid,
            "vid_pid": f"054C:{pid:04X}",
            "name": f"Sony USB 054C:{pid:04X}",
            "service": "libusb",
            "libusb_ready": True,
            "mode_description": BIONZ_X_BLOCKED_PIDS.get(
                pid, PID_DESCRIPTIONS.get(pid, "Unknown Sony USB Device")
            ),
            "blocked_bionz_x": pid in BIONZ_X_BLOCKED_PIDS,
        })
    return rows


def find_mounted_sony_sd_cards() -> list[dict]:
    """Locate mounted removable Sony SD card volumes (before WinUSB hides MSC)."""
    cards: list[dict] = []
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        DRIVE_REMOVABLE = 2
        bitmask = kernel32.GetLogicalDrives()
        for idx, letter in enumerate(string.ascii_uppercase):
            if not (bitmask & (1 << idx)):
                continue
            root = Path(f"{letter}:\\")
            if kernel32.GetDriveTypeW(str(root)) != DRIVE_REMOVABLE:
                continue
            private_sony = root / "PRIVATE" / "SONY"
            avf_info = root / "AVF_INFO"
            if private_sony.is_dir() or avf_info.is_dir():
                camsets = [str(p) for p in root.rglob("CAMSET*") if p.is_file()]
                cards.append({
                    "root": str(root),
                    "has_private_sony": private_sony.is_dir(),
                    "has_avf_info": avf_info.is_dir(),
                    "camset_files": camsets,
                })
    elif sys.platform == "darwin":
        vols = Path("/Volumes")
        if vols.is_dir():
            for child in vols.iterdir():
                if (child / "PRIVATE" / "SONY").is_dir() or (child / "AVF_INFO").is_dir():
                    camsets = [str(p) for p in child.rglob("CAMSET*") if p.is_file()]
                    cards.append({
                        "root": str(child),
                        "has_private_sony": (child / "PRIVATE" / "SONY").is_dir(),
                        "has_avf_info": (child / "AVF_INFO").is_dir(),
                        "camset_files": camsets,
                    })
    return cards


def probe_environment_and_usb() -> dict:
    """Comprehensive read-only status snapshot without sending any USB packets."""
    devices = list_sony_usb_devices()
    pids = [d["pid"] for d in devices]
    bionz_x_error = None
    try:
        check_no_blocked_bionz_x(pids)
    except Exception as exc:
        bionz_x_error = str(exc)

    libusb_path = resolve_libusb1_path()
    is_admin = False
    if sys.platform == "win32":
        try:
            is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            is_admin = False
    else:
        is_admin = os.geteuid() == 0 if hasattr(os, "geteuid") else False

    msc_devs = [d for d in devices if d["pid"] in (A6700_PID_MSC, A6700_PID_MSC_ALT)]
    svc_devs = [d for d in devices if d["pid"] == A6700_PID_SERVICE]
    off_devs = [d for d in devices if d["pid"] == A6700_PID_POWERED_OFF]

    next_action = "Ready!"
    if bionz_x_error:
        next_action = bionz_x_error
    elif not devices:
        next_action = (
            "No Sony USB device found. Connect camera with a USB-C data cable, power ON, "
            "and set MENU -> Setup -> USB -> USB Connection Mode -> Mass Storage."
        )
    elif off_devs and not msc_devs and not svc_devs:
        next_action = (
            "Camera detected at 054C:096F (Powered OFF / Charging). Turn the camera power "
            "switch ON and select Mass Storage (MSC)."
        )
    elif sys.platform == "win32" and msc_devs and not any(d["libusb_ready"] for d in msc_devs):
        next_action = (
            "Camera connected in Mass Storage (054C:0E76) with standard Windows USBSTOR driver. "
            "Run windows\\00_Setup_WinUSB_Driver.cmd once (as Administrator) to bind WinUSB."
        )

    return {
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "is_admin": is_admin,
        "libusb_path": libusb_path,
        "libusb_available": libusb_path is not None,
        "sony_devices": devices,
        "mounted_sd_cards": find_mounted_sony_sd_cards(),
        "bionz_x_guard_ok": bionz_x_error is None,
        "next_action": next_action,
    }
