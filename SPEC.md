# Engineering Specification — `sony-a6700-open-suite`

## 1. Goal & Scope
Provide a single, auditable, 100% English open-source suite and comprehensive technical reference for the **Sony Alpha 6700 (`ILCE-6700`, Firmware `v2.00`)** that unifies the fragmented BIONZ XR research ecosystem while enforcing a strict **Zero-Flash Safety Boundary**.

## 2. Hard Safety & Privacy Requirements
1. **Zero Permanent Flash Writes:** No executable code path or bundled binary in this repository may write to internal camera NAND partitions (`/dev/nflash*`), coprocessor flash (`/cp/cpapp-b.bin`), persistent settings (`/setting/BACKUP.BIN`), or `/usr/lib/appFw.so` on disk. Flash-writing binaries (`writer.elf`, `flash_write.elf`, `pilot_ap_flash.so`, `cpdelta.so`) must never be bundled.
2. **Pre-Flight Cryptographic Verification:**
   - Every bundled AArch64 `.so` / `.elf` payload must be verified against its pinned SHA-256 digest, ELF64 little-endian `ET_DYN` / `EM_AARCH64` structure, size `< 65,536` bytes (`MAX_JIRITSU_BLOB`), `DT_NEEDED == 0`, and scanned to ensure no forbidden flash write paths exist in its binary payload before any USB contact occurs.
   - Read-only `dump_range.elf` must be verified against `vendor/readonly_dump/native/dump_manifest.json` (`18,528` bytes, `O_RDONLY` only).
3. **Incompatible Body Guardrail:** Before opening any Sony USB session, connected USB devices with `VID 0x054C` must be checked against the known incompatible BIONZ X PID blocklist (`0x0C68`, `0x0C9F`, `0x0C9B`, `0x0C34`, `0x0D0A`) and refused immediately if present.
4. **Same-Session Cleanup:** Every temporary file staged in `/tmp/jiritsu/` (`stage.so`, `libJit.so`, `rampatch.result`, `tmmc.jit`, `tmmc.dat`) must be removed before closing the authenticated USB session.
5. **Strict Personal Data & Firmware Exclusion:** `.gitignore` and CLI defaults must prevent camera serial numbers, `DEFDET.BIN` sensor calibration data, `BACKUP.BIN`, raw NAND dumps (`*.bin`), and `.a6700backup` archives from entering version control. No proprietary Sony firmware binaries may be committed.

## 3. Functional Requirements
1. **Cross-Platform USB Status & Diagnostics (`status` / `doctor`):**
   - Detect Sony USB states (`054C:096F` Bus-Powered/Off, `054C:0E76` Mass Storage, `054C:0E78` PC Remote, `054C:0336` Service Mode), active driver (`WinUSB`, `libusb0`, `USBSTOR`), `libusb-1.0` backend readiness, and payload integrity offline (`--dry-run` / `doctor`).
2. **Unified Windows WinUSB Driver Helper (`driver-setup` / `driver-restore`):**
   - Provide 1-click Windows `WinUSB` installation for `054C:0E76` and `054C:0336` via bundled `libwdi` (`wdi-simple.exe`), plus clean driver uninstallation instructions/script to restore ordinary Windows Explorer SD card access.
   - Load `libusb_package`'s `libusb-1.0` with fresh USB contexts across device re-enumerations so a single `WinUSB` binding works across both backup and RAM-injection workflows.
3. **4-Layer Read-Only Camera Backup (`backup`):**
   - Layer 1: Copy mounted SD card settings (`CAMSET*`, `PRIVATE/SONY`, `AVF_INFO`).
   - Layer 2: Run read-only AP/CP firmware v2.00 compatibility & feature-state probe (`a6700_probe_ro.so` + `a6700_og_probe_ro.so`).
   - Layer 3: Read all 14 documented CP RAM NVRAM units (`0x02A40000`..`0x02A40011`) via read-only `AdjustControl` (`0x0603/0x0040`) with SHA-256 manifest.
   - Layer 4: Dump internal NAND partitions (`nflasha1`..`nflasha18`, ordered critical-first starting with `nflasha2`) via `dump_range.elf` (`O_RDONLY`) with resumable `.part` files, SHA-256 sidecars, and automatic extraction of unique sensor calibration files (`DEFDET.BIN`, `BACKUP.BIN`, `PSD.BIN`, `CXD90057.DTB`) from `nflasha2`.
4. **1-Plug Volatile RAM-Only Customization Runner (`ram`):**
   - Support preset profiles in a single held USB session (zero unplug/replug):
     - `opengate-shutter`: 4K 3:2 Open Gate (`3840x2560`) + Power-Off Anti-Dust Shutter Curtain (`a6700_shutter_ram.so`).
     - `cinema-fx2`: 4K 3:2 Open Gate + Cine EI v2.2 + FX2 FL2/FL3 Looks + Power-Off Shutter Curtain.
     - `cinema-fuji`: 4K 3:2 Open Gate + Cine EI v2.2 + 4 Hardware Fujifilm Film Sims + Power-Off Shutter Curtain.
   - Support individual modules (`open-gate`, `shutter`, `cine-ei`, `fl23`, `fuji`, `exposure`, `ftp`, `pro-pack`, `restore-looks`, `probe`, `og-probe`) and workspace cleanup (`ram --clean`).
5. **Post-Production & Framing HUD (`post` / `hud`):**
   - Provide FFmpeg container remuxing, `ffprobe`/custom `--width`/`--height` resolution support, 97.7% Lanczos vertical aspect-ratio correction, and single-pass H.264 / Apple ProRes (`--prores`) `3:2 + 16:9 + 9:16` deliverable cropping.
   - Provide an Open Gate Framing & 94-IRE S-Log3 Luma Waveform HUD (`hud`) supporting demo mode, headless PNG export (`--save-frame`), image/`.ARW` RAW folders, video files, and UVC/HDMI capture cards without touching camera memory.
6. **Comprehensive English Documentation & Visuals (`README.md` + `docs/01`..`08` + `assets/`):**
   - Document all 16 Sony a6700 customizations in English—including deep translations and thermal/buffer/RTOS risk analyses for experimental `FireHydrant` & `Pilot` features (`1080p60 6K-Oversampling`, `6K30`, `Anamorphic De-Squeeze`, `Pilot Canvas`, `V30 Speed Bypass`)—complete with diagrams and screenshots.
