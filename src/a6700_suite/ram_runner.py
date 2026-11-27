"""1-Plug Zero-Flash Volatile RAM-Only Customization Runner for Sony ILCE-6700 (FW v2.00).

Applies verified freestanding AArch64 `.so` RAM patches inside a single held
Jiritsu session (no manual USB unplug/replug between steps) and deletes all
staging files from `/tmp/jiritsu/` before disconnecting.

Cold boot (pulling the battery for ~10 seconds) reverts 100% of AP and CP RAM to factory stock.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .safety import repo_root, vendor_dir, verify_all_ram_payloads, verify_jiritsu_elf
from .transport import SenserSession

MODULES: dict[str, tuple[str, str]] = {
    "probe": ("Read-Only AP-RAM & FW v2.00 Safety Probe", "a6700_probe_ro.so"),
    "og-probe": ("Read-Only CP-RAM & Sensor/Encoder Probe", "a6700_og_probe_ro.so"),
    "open-gate": ("4K 3:2 Open Gate v6.1 (3840x2560 HS/S/S-I 24p/25p + Gyroflow)", "a6700_og_ram.so"),
    "shutter": ("Anti-Dust Power-Off Shutter Curtain (PID 0x04bb + Silent Link)", "a6700_shutter_ram.so"),
    "cine-ei": ("FX30 Cine EI v2.2 (Base ISO 800 / 2500 + LUT Monitoring)", "a6700_cine_ei_ram.so"),
    "fl23": ("Sony FX2 FL2 (onto IN) & FL3 (onto SH) Creative Looks", "a6700_fl23_ram.so"),
    "fuji": ("4 Hardware Fujifilm Film Sims (FL=CC, VV2=CN, IN=NN, SH=Eterna)", "a6700_fuji_ram.so"),
    "exposure": ("FX30 Flexible Exposure Mode (Video Independent Auto/Manual)", "a6700_exposure_ram.so"),
    "ftp": ("Native Wi-Fi FTP Transfer Menu + Playback FTP Action", "a6700_ftp_ram.so"),
    "pro-pack": ("Pro Pack All-in-One (Shutter Curtain + Flexible Exposure + FTP)", "a6700_features_ram.so"),
    "restore-looks": ("Factory-Stock Creative Look Table & Cache Scrubber", "a6700_cc_restore_stock.so"),
}

COMBO_PROFILES: dict[str, dict] = {
    "opengate-shutter": {
        "description": "4K 3:2 Open Gate + Power-Off Anti-Dust Shutter Curtain (100% RAM-Only)",
        "steps": ["open-gate", "shutter"],
    },
    "cinema-fx2": {
        "description": "4K 3:2 Open Gate + Cine EI v2.2 + FX2 FL2/FL3 + Power-Off Shutter Curtain",
        "steps": ["open-gate", "cine-ei", "fl23", "shutter"],
    },
    "cinema-fuji": {
        "description": "4K 3:2 Open Gate + Cine EI v2.2 + 4 Fujifilm Film Sims + Power-Off Shutter Curtain",
        "steps": ["open-gate", "cine-ei", "fuji", "shutter"],
    },
}


def _load_pinned_map() -> dict[str, str]:
    manifest = vendor_dir() / "ram_payloads" / "manifest.json"
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    return {m["file"]: m["sha256"] for m in doc["modules"]}


def print_operator_guidance(module_keys: list[str], reports: list[str], progress=print) -> None:
    combined = "\n".join(reports)
    if (
        "dmm_57f_already_divided" in combined
        or "sizetbl_guards_uninitialized" in combined
        or "PRE_FAIL csdrvparam" in combined
        or "RESULT=ABORT" in combined
    ):
        progress(
            "\n[HINT] Camera memory/CP tables were not in cold-boot PHOTO/STILLS stock state (WBI2 hibernation).\n"
            "       Fix: Unplug USB -> Power OFF -> REMOVE BATTERY FOR 10 SECONDS -> reinsert battery ->\n"
            "       ensure Still/Movie dial is on PHOTO/STILLS -> power ON -> reconnect USB Mass Storage -> run again."
        )
        return

    if "restore-looks" in module_keys and "RESULT=RESTORE_STOCK_OK" in combined:
        progress(
            "\n[NEXT] Unplug USB, flip camera power switch OFF normally once (flushes clean stock\n"
            "       Creative Look tables), then pull battery for 10s -> 100% factory stock!"
        )
        return

    progress("\n============================================================")
    progress("  ZERO-FLASH RAM SESSION APPLIED SUCCESSFULLY!")
    if "open-gate" in module_keys:
        progress("  * Open Gate 3:2 (3840x2560): Unplug USB, switch dial to MOVIE")
        progress("    (XAVC HS 4K, XAVC S 4K, or XAVC S-I 4K at 24p NTSC / 25p PAL).")
        progress("    Note: 4K 50p/60p remains 100% stock 16:9.")
    if "shutter" in module_keys or "pro-pack" in module_keys:
        progress("  * Anti-Dust Shutter Curtain: Enable in MENU -> Setup -> Setup Option ->")
        progress("    Anti-dust Function -> Shutter When Power Off -> On.")
        progress("    (Keep lens/body cap on in direct sunlight! Resets if battery is pulled.)")
    if "cine-ei" in module_keys:
        progress("  * Cine EI: Available under MENU -> Shooting -> Image Quality -> Log Shooting.")
        progress("    (Remember to set Log Shooting -> Off before pulling battery to revert cleanly.)")
    if "fl23" in module_keys:
        progress("  * FX2 Creative Looks: Select Creative Look `IN` for FL2 or `SH` for FL3.")
    if "fuji" in module_keys:
        progress("  * Fujifilm Sims: FL=Classic Chrome, VV2=Classic Neg, IN=Nostalgic Neg, SH=Eterna.")
    progress("  * To revert 100% to factory stock anytime: remove battery for 10 seconds.")
    progress("============================================================")


def run_dry_verification(progress=print) -> list[dict]:
    """Offline check of all 11 RAM-only .so modules (zero USB calls)."""
    verified = verify_all_ram_payloads()
    progress(f"[DRY-RUN] Verified {len(verified)} freestanding AArch64 RAM-only payloads (0 flash paths, 0 USB calls):")
    for item in verified:
        progress(
            f"  [OK] {item['file']:26s} {item['bytes']:6,d} B  DT_INIT={item['dt_init']}  sha256={item['sha256'][:16]}..."
        )
    return verified


def run_clean_jiritsu(progress=print) -> list[str]:
    with SenserSession(progress=progress) as session:
        removed = session.clean_jiritsu_workspace()
        if removed:
            progress(f"[CLEAN] Removed leftover /tmp/jiritsu files: {removed}")
        else:
            progress("[OK] /tmp/jiritsu workspace is already clean.")
        return removed


def execute_ram_steps(step_keys: list[str], log_dir: Path | None = None, progress=print) -> list[str]:
    """Verify and execute one or more RAM-only modules sequentially in ONE USB session."""
    if not step_keys:
        raise ValueError("No RAM module steps specified")
    pinned = _load_pinned_map()
    payload_folder = vendor_dir() / "ram_payloads"

    prepared: list[tuple[str, str, bytes]] = []
    for key in step_keys:
        if key not in MODULES:
            raise ValueError(f"Unknown RAM module key: {key!r}")
        title, fname = MODULES[key]
        so_path = payload_folder / fname
        info = verify_jiritsu_elf(so_path, expected_sha256=pinned[fname])
        progress(f"[PREFLIGHT] {title} -> {fname} ({info['bytes']:,} B, sha256={info['sha256'][:12]}...)")
        prepared.append((key, title, so_path.read_bytes()))

    logs_folder = log_dir or (repo_root() / "logs")
    logs_folder.mkdir(parents=True, exist_ok=True)
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    reports: list[str] = []

    with SenserSession(progress=progress) as session:
        cleaned = session.clean_jiritsu_workspace()
        if cleaned:
            progress(f"[CLEAN] Cleared leftover /tmp/jiritsu files: {cleaned}")
        for idx, (key, title, blob) in enumerate(prepared, start=1):
            progress(f"\n=== [{idx}/{len(prepared)}] {title} ===")
            report_text = session.run_ram_module(blob)
            reports.append(report_text)
            log_file = logs_folder / f"{ts}_{idx:02d}_{key}.txt"
            log_file.write_text(report_text, encoding="utf-8")
            progress("----- CAMERA REPORT -----")
            progress(report_text.rstrip())
            progress("-------------------------")

            is_probe = key in ("probe", "og-probe")
            if not is_probe:
                ok_markers = (
                    "RESULT=APPLY_OK",
                    "RESULT=ALREADY_APPLIED",
                    "RESULT=NOTHING_TO_DO",
                    "RESULT=RESTORE_STOCK_OK",
                )
                if not any(m in report_text for m in ok_markers):
                    print_operator_guidance(step_keys, reports, progress=progress)
                    raise RuntimeError(
                        f"Step {idx}/{len(prepared)} ({key}) aborted safely without applying. See {log_file}"
                    )

    if any(k not in ("probe", "og-probe") for k in step_keys):
        print_operator_guidance(step_keys, reports, progress=progress)
    return reports
