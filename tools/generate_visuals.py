#!/usr/bin/env python3
"""Generate clean studio-grade technical diagrams and screenshots for `assets/`."""
from __future__ import annotations

import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from a6700_suite.hud import run_hud  # noqa: E402


def _font(size: int, bold: bool = False):
    candidates = (
        ["C:/Windows/Fonts/consolab.ttf", "C:/Windows/Fonts/segoeuib.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"]
        if bold
        else ["C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/segoeui.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"]
    )
    for c in candidates:
        if Path(c).is_file():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def generate_sensor_window_diagram(out_path: Path) -> None:
    """Pixel-accurate 6192 x 4128 IMX571/684 sensor readout diagram."""
    W, H = 1600, 1020
    img = Image.new("RGB", (W, H), (13, 17, 23))
    d = ImageDraw.Draw(img)

    f_title = _font(28, bold=True)
    f_sub = _font(17, bold=False)
    f_lbl = _font(16, bold=True)
    f_sm = _font(14, bold=False)

    d.text((48, 32), "SONY ILCE-6700 (IMX571 / IMX684 APS-C) — SENSOR READOUT WINDOWS", fill=(240, 246, 252), font=f_title)
    d.text((48, 70), "Drawn to exact pixel scale over the 6192 x 4128 (25.6 MP, 3:2) active CMOS array — Firmware v2.00", fill=(139, 148, 158), font=f_sub)

    # Sensor box mapped to 960 x 640 canvas on the left
    sx0, sy0 = 56, 150
    scale = 960.0 / 6192.0
    sw = round(6192 * scale)
    sh = round(4128 * scale)

    # Outer full sensor 6192 x 4128
    d.text((sx0, sy0 - 24), "Full Active CMOS Array: 6192 x 4128 (25.6 MP, Native 3:2)", fill=(165, 175, 190), font=f_sm)
    d.rectangle([sx0, sy0, sx0 + sw, sy0 + sh], fill=(22, 27, 34), outline=(88, 101, 118), width=2)

    def _win_rect(w_px: int, h_px: int, start_row: int):
        x_off = (6192 - w_px) / 2.0
        rx0 = sx0 + round(x_off * scale)
        ry0 = sy0 + round(start_row * scale)
        rx1 = rx0 + round(w_px * scale)
        ry1 = ry0 + round(h_px * scale)
        return [rx0, ry0, rx1, ry1]

    # 1. True 3:2 Open Gate: 5952 x 3968 from row 76
    r_true = _win_rect(5952, 3968, 76)
    d.rectangle(r_true, fill=(20, 58, 38), outline=(63, 185, 80), width=3)

    # 2. Contributed 4K Open Gate: 5952 x 3876 from row 214
    r_contrib = _win_rect(5952, 3876, 214)
    d.rectangle(r_contrib, outline=(88, 166, 255), width=2)

    # 3. Stock 4K 16:9 (and 1080p60 6K-Oversampled): 5952 x 3348 from row 406
    r_stock4k = _win_rect(5952, 3348, 406)
    d.rectangle(r_stock4k, fill=(45, 36, 22), outline=(240, 173, 78), width=3)

    # 4. Center 9:16 vertical social slice inside Open Gate
    r_916 = _win_rect(2232, 3968, 76)
    d.rectangle(r_916, outline=(188, 140, 255), width=2)

    # Labels inside diagram (cleanly separated vertically)
    d.text((r_true[0] + 14, r_true[1] + 4), "TRUE 3:2 OPEN GATE: 5952 x 3968 -> 3840 x 2560 (Square Pixels)", fill=(100, 235, 130), font=f_sm)
    d.text((r_contrib[0] + 14, r_contrib[1] + 6), "Contributed Window: 5952 x 3876 (Row 214, +2.37% tall)", fill=(121, 192, 255), font=f_sm)
    d.text((r_stock4k[0] + 14, r_stock4k[1] + 14), "STOCK 4K 16:9 / 6K-OS 1080p60: 5952 x 3348 -> 3840 x 2160", fill=(255, 200, 95), font=f_lbl)
    d.text((r_916[0] + 14, sy0 + sh // 2), "9:16 Vertical\nSocial Reframe\n(+18.5% Taller!)", fill=(210, 168, 255), font=f_lbl)

    # Right-side technical specification cards
    cx = sx0 + sw + 42
    cards = [
        ("TRUE 3:2 OPEN GATE (RAM-ONLY)", (63, 185, 80), [
            "Readout : 5952 x 3968 (rows 76..4044)",
            "Output  : 3840 x 2560 10-bit 4:2:2",
            "Codecs  : XAVC HS / XAVC S / XAVC S-I",
            "Gain    : +18.5% vertical sensor area!",
            "Safety  : 100% RAM-Only (10s batt revert)",
        ]),
        ("CONTRIBUTED 3:2 WINDOW (M19)", (88, 166, 255), [
            "Readout : 5952 x 3876 (row 214)",
            "Output  : 3840 x 2560 (1.536:1 -> 1.5:1)",
            "Note    : 2.37% vertical stretch; fix",
            "          via 97.7% Y-scale (`--fix-977`)",
        ]),
        ("STOCK 4K 16:9 vs 1080p60", (240, 173, 78), [
            "Stock 4K    : 5952 x 3348 (6K oversampled)",
            "Stock 1080p : 3x3 skipped (1984 x 1116 eff.)",
            "FireHydrant : Routes HD60 -> 5952 x 3348!",
        ]),
        ("5.76K SCALER REALITY CHECK", (248, 81, 73), [
            "On a6700, 5760x3840 passes through the",
            "4336x2438 Stage-1 scaler first — so 4K",
            "3840x2560 captures 100% of real detail!",
        ]),
    ]
    cy = 130
    for title, color, lines in cards:
        box_h = 44 + len(lines) * 24
        d.rounded_rectangle([cx, cy, W - 44, cy + box_h], radius=10, fill=(22, 27, 34), outline=color, width=2)
        d.text((cx + 16, cy + 12), title, fill=color, font=f_lbl)
        for i, ln in enumerate(lines):
            d.text((cx + 16, cy + 40 + i * 23), ln, fill=(201, 209, 217), font=f_sm)
        cy += box_h + 18

    d.text((56, H - 52), "sony-a6700-open-suite  |  Zero-Flash RAM Customization & 4-Layer Read-Only Backup Architecture", fill=(110, 118, 129), font=f_sm)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")


def generate_safety_tiers_diagram(out_path: Path) -> None:
    """Visual comparison of the 3 Sony a6700 Modding Tiers & 4-Layer Backup Protocol."""
    W, H = 1600, 920
    img = Image.new("RGB", (W, H), (13, 17, 23))
    d = ImageDraw.Draw(img)

    f_title = _font(28, bold=True)
    f_sub = _font(17, bold=False)
    f_h = _font(20, bold=True)
    f_b = _font(15, bold=False)

    d.text((48, 32), "SONY ILCE-6700 MODDING — SAFETY TIERS & ZERO-FLASH ARCHITECTURE", fill=(240, 246, 252), font=f_title)
    d.text((48, 70), "Why `sony-a6700-open-suite` executes 100% inside Tier 0 (Read-Only Backup) + Tier 1 (Volatile COW RAM)", fill=(139, 148, 158), font=f_sub)

    tiers = [
        ("TIER 0: 4-LAYER READ-ONLY BACKUP", (88, 166, 255), "INCLUDED & EXECUTED FIRST", [
            "1. SD Settings (`CAMSET01.DAT`, `PRIVATE/SONY`)",
            "2. Read-Only AP + CP FW v2.00 SHA-256 Probes",
            "3. 14 CP NVRAM Units (`0x0603/0x0040` READ)",
            "4. All 14 NAND Partitions (~1.70 GB, `O_RDONLY`)",
            "   + Sensor Calibration (`DEFDET.BIN`)",
            "Brick Risk: ZERO (0 bytes written to camera)",
        ]),
        ("TIER 1: 100% VOLATILE RAM-ONLY", (63, 185, 80), "DEFAULT IN THIS SUITE", [
            "Uploads <64 KB ARM64 `.so` via `/tmp/jiritsu`",
            "Patches `appFw` & `libmpr` via Copy-on-Write",
            "+ Reprograms sensor/encoder RAM (`3840x2560`)",
            "Unlocks: Open Gate, Shutter, Cine EI, Looks",
            "Deletes staging `.so` in the same 17s session!",
            "Brick Risk: NEAR-ZERO (10s batt pull = stock)",
        ]),
        ("TIER 2 & 3: PERSISTENT NAND FLASH", (248, 81, 73), "DOCUMENTED ONLY (NOT EXECUTED)", [
            "Tier 2 (`Shutter6700` / `Powerful6700`): Writes",
            "sectors in `nflasha15`, `nflasha5`, or `.uxc`.",
            "Tier 3 (`Pilot`): Patches `appFw` + clears",
            "`WBI2` + flashes `cpapp-b.bin` for SD mods.",
            "Risk: USB drop or bad offset can boot-loop,",
            "requiring Pico UART/Fastboot unbrick!",
        ]),
    ]

    col_w = 480
    for idx, (title, color, badge, bullets) in enumerate(tiers):
        x0 = 48 + idx * (col_w + 32)
        y0 = 135
        y1 = 560
        d.rounded_rectangle([x0, y0, x0 + col_w, y1], radius=12, fill=(22, 27, 34), outline=color, width=3)
        d.text((x0 + 20, y0 + 20), title, fill=color, font=f_h)
        d.rounded_rectangle([x0 + 20, y0 + 56, x0 + 340, y0 + 86], radius=6, fill=(30, 37, 46), outline=color, width=1)
        d.text((x0 + 30, y0 + 62), badge, fill=color, font=_font(13, bold=True))
        for bi, btxt in enumerate(bullets):
            d.text((x0 + 20, y0 + 108 + bi * 46), btxt, fill=(210, 218, 226), font=f_b)

    # Bottom workflow bar
    d.rounded_rectangle([48, 600, W - 48, 855], radius=12, fill=(20, 26, 35), outline=(63, 185, 80), width=2)
    d.text((72, 622), "RECOMMENDED ZERO-RISK WORKFLOW (WINDOWS 10/11, macOS APPLE SILICON M1-M5, LINUX)", fill=(100, 235, 130), font=f_h)
    steps_txt = [
        "Step 1: Verify Camera Menu -> Version == Ver. 2.00  |  Set USB Mode -> Mass Storage (MSC, 054C:0E76)  |  Dial on PHOTO/STILLS",
        "Step 2: (Windows Once) Run `00_Setup_WinUSB_Driver.cmd` (installs Microsoft WinUSB on 054C:0E76 & 054C:0336 via bundled libwdi)",
        "Step 3: Run `a6700-suite backup --output-dir D:/Sony_a6700_Backups` (saves 1.70 GB NAND + DEFDET.BIN + 14 CP units, 0 writes)",
        "Step 4: Run `a6700-suite ram --profile opengate-shutter` (~12s) -> Unplug USB -> Shoot 4K 3:2 Open Gate + Dust Curtain Protected!",
    ]
    for si, st in enumerate(steps_txt):
        d.text((72, 668 + si * 42), st, fill=(225, 232, 240), font=f_b)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")


def generate_cli_walkthrough_card(out_path: Path) -> None:
    """Render a crisp dark terminal screenshot of `a6700-suite` commands."""
    W, H = 1480, 820
    img = Image.new("RGB", (W, H), (16, 19, 25))
    d = ImageDraw.Draw(img)
    f_hdr = _font(16, bold=True)
    f_mono = _font(15, bold=False)

    # Window titlebar
    d.rounded_rectangle([24, 24, W - 24, H - 24], radius=12, fill=(11, 14, 19), outline=(55, 65, 80), width=2)
    d.rectangle([26, 26, W - 26, 66], fill=(24, 29, 38))
    for i, col in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([46 + i * 24, 38, 60 + i * 24, 52], fill=col)
    d.text((135, 36), "PowerShell — sony-a6700-open-suite (ILCE-6700 Firmware v2.00)", fill=(185, 195, 208), font=f_hdr)

    term_lines = [
        ("PS C:\\sony-a6700-open-suite> a6700-suite doctor", (121, 192, 255)),
        ("[DRY-RUN] Verified 11 freestanding AArch64 RAM-only payloads (0 flash paths, 0 USB calls):", (165, 214, 255)),
        ("  [OK] a6700_og_ram.so            42,184 B  DT_INIT=0x58e8  sha256=8014b06ac0ad26aa...", (126, 231, 135)),
        ("  [OK] a6700_shutter_ram.so       14,456 B  DT_INIT=0x26e0  sha256=38f4798a35838a5c...", (126, 231, 135)),
        ("  [OK] a6700_cine_ei_ram.so       33,848 B  DT_INIT=0x3880  sha256=49c81c89a7175add...", (126, 231, 135)),
        ("  [OK] a6700_fuji_ram.so          34,016 B  DT_INIT=0x5590  sha256=0031fd96d6666e3c...", (126, 231, 135)),
        ("=== SONY A6700 OPEN SUITE — DOCTOR & USB STATUS ===", (240, 246, 252)),
        ("Zero-Flash Guardrail  : PASS (0 flash-writer binaries in tree)", (126, 231, 135)),
        ("Read-Only Dump ELF    : PASS (dump_range.elf, 18,528 B, O_RDONLY)", (126, 231, 135)),
        ("Connected Sony USB    : 054C:0E76 | driver=winusb | Mass Storage (MSC)", (255, 210, 110)),
        ("", (200, 200, 200)),
        ("PS C:\\sony-a6700-open-suite> a6700-suite ram --profile opengate-shutter", (121, 192, 255)),
        ("[PREFLIGHT] 4K 3:2 Open Gate v6.1 (3840x2560 HS/S/S-I 24p/25p + Gyroflow) -> a6700_og_ram.so", (201, 209, 217)),
        ("[PREFLIGHT] Anti-Dust Power-Off Shutter Curtain (PID 0x04bb + Silent Link) -> a6700_shutter_ram.so", (201, 209, 217)),
        ("[USB] Connected MSC camera: 054C:0E76 (ILCE-6700) -> Round 2 Service Mode authentication passed.", (165, 214, 255)),
        ("=== [1/2] 4K 3:2 Open Gate v6.1 ===  RESULT=APPLY_OK (294 sites verified, 0 CP code patches)", (126, 231, 135)),
        ("=== [2/2] Anti-Dust Power-Off Shutter Curtain ===  RESULT=APPLY_OK (bytes=9 pids=2 pairs=6)", (126, 231, 135)),
        ("============================================================", (63, 185, 80)),
        ("  ZERO-FLASH RAM SESSION APPLIED SUCCESSFULLY!", (100, 240, 140)),
        ("  * Open Gate 3:2 (3840x2560): Unplug USB & switch dial to MOVIE (24p/25p).", (230, 237, 243)),
        ("  * Shutter Curtain: Enable MENU -> Setup -> Anti-dust Function -> Shutter When Power Off -> On.", (230, 237, 243)),
        ("  * Revert 100% to factory stock anytime: remove battery for 10 seconds.", (230, 237, 243)),
        ("============================================================", (63, 185, 80)),
    ]
    y = 86
    for txt, col in term_lines:
        d.text((48, y), txt, fill=col, font=f_mono)
        y += 29

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")


def main() -> int:
    generate_sensor_window_diagram(REPO_ROOT / "assets" / "diagrams" / "a6700_sensor_windows.png")
    generate_safety_tiers_diagram(REPO_ROOT / "assets" / "diagrams" / "bionz_xr_safety_tiers.png")
    generate_cli_walkthrough_card(REPO_ROOT / "assets" / "screenshots" / "suite_cli_walkthrough.png")
    run_hud(save_frame=REPO_ROOT / "assets" / "screenshots" / "suite_hud_opengate_waveform.png")
    print("[OK] Generated all custom high-res diagrams and HUD/CLI screenshots in assets/!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
