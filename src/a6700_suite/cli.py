"""Unified English CLI & Entry Points for `sony-a6700-open-suite`."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import __version__
from .backup import run_full_readonly_backup
from .driver_win import restore_windows_drivers, setup_windows_drivers
from .hud import run_hud
from .post import build_multi_aspect_command, build_remux_command, run_ffmpeg_action
from .ram_runner import (
    COMBO_PROFILES,
    MODULES,
    execute_ram_steps,
    run_clean_jiritsu,
    run_dry_verification,
)
from .safety import verify_pmca_pin, verify_readonly_dump_elf, verify_repo_zero_flash_tree
from .usb_probe import probe_environment_and_usb


def cmd_doctor(as_json: bool = False) -> int:
    """Run complete offline zero-USB integrity checks + passive USB bus probe."""
    verify_repo_zero_flash_tree()
    pmca_commit = verify_pmca_pin()
    _, dump_info = verify_readonly_dump_elf()
    ram_modules = run_dry_verification(progress=(lambda _: None) if as_json else print)
    usb_state = probe_environment_and_usb()

    report = {
        "suite_version": __version__,
        "zero_flash_tree_verified": True,
        "pmca_pinned_commit": pmca_commit,
        "readonly_dump_elf": dump_info,
        "ram_payloads_verified": len(ram_modules),
        "environment": usb_state,
    }
    if as_json:
        print(json.dumps(report, indent=2))
    else:
        print("\n=== SONY A6700 OPEN SUITE — DOCTOR & USB STATUS ===")
        print(f"Suite Version         : {__version__}")
        print(f"Zero-Flash Guardrail  : PASS (0 flash-writer binaries in tree)")
        print(f"Read-Only Dump ELF    : PASS ({dump_info['file']}, {dump_info['bytes']:,} B, O_RDONLY)")
        print(f"Pinned Sony-PMCA-RE   : PASS ({pmca_commit[:12]})")
        print(f"Libusb-1.0 Backend    : {'READY (' + str(usb_state['libusb_path']) + ')' if usb_state['libusb_available'] else 'MISSING'}")
        print(f"Mounted Sony SD Cards : {len(usb_state['mounted_sd_cards'])}")
        if usb_state["sony_devices"]:
            print("Connected Sony USB    :")
            for d in usb_state["sony_devices"]:
                print(f"  * {d['vid_pid']} | driver={d['service']} | {d['mode_description']}")
        else:
            print("Connected Sony USB    : (none detected)")
        print(f"Recommended Next Step : {usb_state['next_action']}")
    return 0 if usb_state["bionz_x_guard_ok"] and usb_state["libusb_available"] else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="a6700-suite",
        description="Sony Alpha 6700 (ILCE-6700 FW v2.00) Zero-Flash RAM Customization & 4-Layer Read-Only Backup Suite",
    )
    sub = p.add_subparsers(dest="subcommand", required=True)

    # 1. doctor & status (aliases)
    for name in ("doctor", "status"):
        doc_p = sub.add_parser(name, help="Verify offline payload SHA-256s, zero-flash tree, and current USB status")
        doc_p.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    # 2. driver-setup & driver-restore (Windows)
    sub.add_parser("driver-setup", help="Install Microsoft WinUSB onto 054C:0E76 and 054C:0336 (Windows Admin once)")
    sub.add_parser("driver-restore", help="Restore default Windows USB Mass Storage (USBSTOR) SD card drive access")

    # 3. backup (4-Layer Read-Only)
    bkp_p = sub.add_parser("backup", help="Run 4-Layer 100% Read-Only Camera Backup (SD + FW Check + 14 CP Units + 14 NAND Partitions)")
    bkp_p.add_argument("--output-dir", required=True, type=Path, help="Destination folder OUTSIDE git repository (e.g. D:/Sony_a6700_Backups/run1)")
    bkp_p.add_argument("--essential-only", action="store_true", help="Back up the 11 fast calibration/boot/CP/kernel partitions (~327 MB, ~80s) and skip large WBI/usr volumes")

    # 4. ram (Zero-Flash RAM-Only Modules & Combos)
    ram_p = sub.add_parser("ram", help="Run 100% RAM-Only Zero-Flash features or 1-plug combo profiles")
    rg = ram_p.add_mutually_exclusive_group(required=True)
    rg.add_argument("--dry-run", action="store_true", help="Verify all 11 RAM-only .so modules offline (zero USB calls)")
    rg.add_argument("--clean", action="store_true", help="Clean any leftover temporary files in /tmp/jiritsu/")
    rg.add_argument("--profile", choices=sorted(COMBO_PROFILES.keys()), help="Run a multi-feature 1-plug RAM combo in one USB session")
    rg.add_argument("--modules", nargs="+", choices=sorted(MODULES.keys()), help="Run one or more specific RAM modules in order")

    # 5. post (FFmpeg Open Gate Helpers)
    post_p = sub.add_parser("post", help="FFmpeg lossless 3:2 remux or single-pass 3:2 + 16:9 + 9:16 social deliverables")
    post_p.add_argument("input", type=Path, help="Source Open Gate .MP4 file")
    post_p.add_argument("--remux", type=Path, help="Output path for lossless 3:2 container remux")
    post_p.add_argument("--multi-crop-dir", type=Path, help="Output directory for 3:2 + 16:9 + 9:16 deliverables")
    post_p.add_argument("--width", type=int, help="Override source video width (auto-detected via ffprobe or 3840)")
    post_p.add_argument("--height", type=int, help="Override source video height (auto-detected via ffprobe or 2560)")
    post_p.add_argument("--fix-977", action="store_true", help="Apply 97.7%% Lanczos vertical height correction (for 5952x3876 clips)")
    post_p.add_argument("--prores", action="store_true", help="Encode multi-crop deliverables as Apple ProRes 422 HQ (.mov)")

    # 6. hud (Framing & S-Log3 Waveform Monitor)
    hud_p = sub.add_parser("hud", help="Open Gate 3:2 + 16:9 + 9:16 Framing Guides & 94-IRE S-Log3 Waveform HUD")
    hud_p.add_argument("--source", help="UVC/HDMI camera index (e.g. 0), video file, or image/.ARW folder path")
    hud_p.add_argument("--demo", action="store_true", help="Run interactive synthetic 3:2 cinema test HUD")
    hud_p.add_argument("--save-frame", type=Path, help="Render a single HUD frame to PNG and exit (headless)")

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.subcommand in ("doctor", "status"):
        return cmd_doctor(as_json=args.json)
    if args.subcommand == "driver-setup":
        return setup_windows_drivers()
    if args.subcommand == "driver-restore":
        return restore_windows_drivers()
    if args.subcommand == "backup":
        run_full_readonly_backup(args.output_dir, essential_only=args.essential_only)
        return 0
    if args.subcommand == "ram":
        if args.dry_run:
            run_dry_verification()
            return 0
        if args.clean:
            run_clean_jiritsu()
            return 0
        steps = COMBO_PROFILES[args.profile]["steps"] if args.profile else args.modules
        execute_ram_steps(steps)
        return 0
    if args.subcommand == "post":
        if args.remux:
            cmd = build_remux_command(args.input, args.remux)
            return run_ffmpeg_action(cmd)
        if args.multi_crop_dir:
            args.multi_crop_dir.mkdir(parents=True, exist_ok=True)
            cmd, _ = build_multi_aspect_command(
                args.input,
                args.multi_crop_dir,
                width=args.width,
                height=args.height,
                fix_977_stretch=args.fix_977,
                prores=args.prores,
            )
            return run_ffmpeg_action(cmd)
        parser.error("Specify either --remux <out.mp4> or --multi-crop-dir <dir>")
    if args.subcommand == "hud":
        return run_hud(source=args.source, demo=args.demo, save_frame=args.save_frame)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
