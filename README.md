# Sony α6700 Open Suite (`ILCE-6700` · Firmware `v2.00`)

<p align="center">
  <img src="assets/diagrams/a6700_sensor_windows.png" width="900" alt="Sony ILCE-6700 Sensor Readout Windows Diagram">
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0--only-blue.svg" alt="License: GPL-3.0-only"></a>
  <img src="https://img.shields.io/badge/Target-Sony%20ILCE--6700%20(FW%20v2.00)-success.svg" alt="Target: Sony ILCE-6700 FW v2.00">
  <img src="https://img.shields.io/badge/Safety-100%25%20Zero--Flash%20RAM%20%2B%20O__RDONLY%20Backup-brightgreen.svg" alt="100% Zero-Flash">
  <img src="https://img.shields.io/badge/Platforms-Windows%20%7C%20macOS%20(Apple%20Silicon)%20%7C%20Linux-informational.svg" alt="Platforms">
</p>

**The unified, 100% English zero-flash customization toolkit, 4-layer read-only NAND/NVRAM backup engine, framing HUD, and complete engineering reference for the Sony Alpha 6700 (`ILCE-6700`, Firmware `v2.00`).**

Historically, the November 2026 Sony BIONZ XR research wave has been scattered across Chinese reverse-engineering notes (`FireHydrant`, `Pilot`, `Powerful6700`), French/English lab tools (`Sony-Open-Gate-Lab`), and separate RAM-only Open Gate forks (`ArcaneLantern`, `Mehanna98`)—often requiring incompatible USB drivers (`WinUSB` vs. `libusb-win32`) or mixing safe volatile RAM tweaks with risky internal NAND flashers.

**`sony-a6700-open-suite` brings everything together behind one strict safety rule: ZERO permanent flash writes.**
- **Zero flash-writer binaries** (`writer.elf`, `flash_write.elf`, `pilot_ap_flash.so`, `cpdelta.so`) exist anywhere in this repository—enforced automatically by unit tests and `a6700-suite doctor`.
- **Unified USB Stack:** One single Microsoft `WinUSB` binding on Windows (or zero drivers on macOS Apple Silicon M1–M5 & Linux) powers **both** full 14-partition read-only camera backups and 1-plug volatile RAM customization combos.
- **Instant Factory Revert:** Every runtime feature executes in volatile Linux Copy-on-Write (`MAP_PRIVATE` COW) RAM or coprocessor RAM. **Removing the battery for 10 seconds restores 100% factory stock state.**

---

## Visual Tour

<table>
  <tr>
    <td width="50%">
      <img src="assets/screenshots/gyroflow_3x2_opengate_proof.jpg" width="100%" alt="3840x2560 Open Gate in Gyroflow">
      <p align="center"><b>True 3:2 Open Gate (<code>3840 × 2560</code>)</b><br>10-bit 4:2:2 XAVC HS / S / S-I with synced <code>18.76 ms</code> Gyroflow IBIS telemetry</p>
    </td>
    <td width="50%">
      <img src="assets/screenshots/suite_hud_opengate_waveform.png" width="100%" alt="Open Gate 3:2 + 16:9 + 9:16 Framing HUD">
      <p align="center"><b>Simultaneous 3:2 + 16:9 + 9:16 Framing HUD</b><br>Live UVC/HDMI monitor with S-Log3 <code>94 IRE</code> highlight clip waveform</p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="assets/screenshots/suite_cli_walkthrough.png" width="100%" alt="CLI Walkthrough">
      <p align="center"><b>1-Plug Zero-Flash RAM Profiles</b><br>Stack Open Gate + Anti-Dust Shutter Curtain + Cine EI + Film Sims in ~17s</p>
    </td>
    <td width="50%">
      <img src="assets/diagrams/bionz_xr_safety_tiers.png" width="100%" alt="BIONZ XR Safety Tiers">
      <p align="center"><b>3-Tier Risk Model & 4-Layer Backup</b><br>Why Tier 0 (<code>O_RDONLY</code> Backup) + Tier 1 (COW RAM) keeps brick risk near zero</p>
    </td>
  </tr>
</table>

---

## Master Matrix: Every Possible Sony a6700 Customization (FW `v2.00`)

| # | Feature / Enhancement | Executed by This Suite? | Architecture & Safety Tier | Status & Real-World Notes |
|---|---|---|---|---|
| **1** | **4K 3:2 Open Gate (`3840 × 2560`, 10-bit 4:2:2)** | **Yes** (`--modules open-gate`) | **Tier 1: 100% RAM-Only** | **Verified.** Full `5952 × 3968` 3:2 readout across XAVC HS, XAVC S, and XAVC S-I (24p NTSC / 25p PAL), 3:2 rear LCD preview, synced Gyroflow (`18.76 ms`). 4K 50p/60p stays stock 16:9. |
| **2** | **Power-Off Anti-Dust Shutter Curtain** | **Yes** (`--modules shutter`) | **Tier 1: 100% RAM-Only** *(Tier 2 30B persistent documented)* | **Verified.** Unlocks `MENU → Setup → Setup Option → Anti-dust Function → Shutter When Power Off` (`PID 0x04bb` + silent-mode link `0x06b2`). Closes mechanical shutter on power-off to block sensor dust during lens swaps! |
| **3** | **FX30 Cine EI & Cine EI Quick** | **Yes** (`--modules cine-ei`) | **Tier 1: 100% RAM-Only** | **Verified.** Unlocks Dual Base ISO `800 / 2500` + Exposure Index ladder + LUT monitoring under `Log Shooting`. Idempotent re-run guard. |
| **4** | **Sony FX2 `FL2` & `FL3` Creative Looks** | **Yes** (`--modules fl23`) | **Tier 1: 100% RAM-Only** | **Verified.** Maps authentic Sony FX2 `FL2` onto `IN` and `FL3` onto `SH` for both Stills and Movie (avoids the brick risk of 3-layer persistent flash ports). |
| **5** | **4 Hardware Fujifilm Film Simulations** | **Yes** (`--modules fuji`) | **Tier 1: 100% RAM-Only** | **Verified.** Full 3-layer ISP Tone Curve + Chroma + `48×6` Color Matrix (`FL`=Classic Chrome, `VV2`=Classic Neg, `IN`=Nostalgic Neg, `SH`=Eterna) + 1-click stock cache scrubber (`restore-looks`). |
| **6** | **FX30 Flexible Exposure Mode** | **Yes** (`--modules exposure`) | **Tier 1: 100% RAM-Only** | **Verified.** Independent Auto/Manual toggle for Iris, Shutter Speed, and ISO in Movie mode. |
| **7** | **4-Layer Full Camera Backup (`~1.70 GB`)** | **Yes** (`a6700-suite backup`) | **Tier 0: 100% Read-Only (`O_RDONLY`)** | **Verified.** Backs up SD `CAMSET`, FW `2.00` state, 14 CP NVRAM units, all 14 internal NAND partitions (`nflasha1..18`), and extracts unique per-sensor factory calibration (`DEFDET.BIN` & `BACKUP.BIN`). |
| **8** | **Open Gate Multi-Aspect HUD & FFmpeg Suite** | **Yes** (`hud` / `post`) | **Tier 0: Host-Only (0 Camera Writes)** | **Verified.** Live `3:2 + 16:9 + 9:16` framing guides + `94 IRE` S-Log3 waveform, plus 1-pass ProRes/H.264 social cropper & lossless 3:2 remux. |
| **9** | **Native Wi-Fi FTP Transfer Menu** | **Yes** (`--modules ftp`) | **Tier 1: 100% RAM-Only** | **Known Sony Firmware Quirk:** Sony's stock `sequence_ftp_transfer` stalls after photo #1 (`PRIVATE/SONY/FTPNSEND.DAT` queue lock). Full forensic fix in [docs/02](docs/02-INTERNALS-PARTITIONS-CINE-EI-FL23-FTP.md). |
| **10** | **True 6K-Oversampled 1080p 60p (`5952×3348` → HD60)** | **Documented Reference** ([docs/06](docs/06-EXPERIMENTAL-VIDEO-MODS-AND-IMPACTS.md)) | **Research / Tier 3 (`Pilot`)** | Replaces stock 3×3 line-skipped `1984×1116` with full 6K readout + Bayer/PSF/SPC distortion fix (`133 B`). Documented with thermal & CP RTOS risk analysis. |
| **11** | **6K 16:9 Internal Video (`5760 × 3240` @ 24–50p)** | **Documented Reference** ([docs/06](docs/06-EXPERIMENTAL-VIDEO-MODS-AND-IMPACTS.md)) | **Tier 3 (`Pilot` + `cp-install`)** | Requires persistent `appFw.so` boot hook + `cpapp-b.bin` flash patch; documented as experimental reference. |
| **12** | **2K 3:2 Open Gate (`1920 × 1280` @ 24–60p)** | **Documented Reference** ([docs/06](docs/06-EXPERIMENTAL-VIDEO-MODS-AND-IMPACTS.md)) | **Tier 3 (`Pilot`)** | Hot-switchable HD 3:2 mode documented in [docs/06](docs/06-EXPERIMENTAL-VIDEO-MODS-AND-IMPACTS.md). |
| **13** | **Hardware Anamorphic De-Squeeze (`1.3x`–`2.0x`)** | **Documented Reference** ([docs/06](docs/06-EXPERIMENTAL-VIDEO-MODS-AND-IMPACTS.md)) | **Tier 3 (`Pilot` `pilot_desqueeze.so`)** | Unlocks hidden FX30 VDF hardware scaler across 7 squeeze ratios for both 16:9 and 3:2 Open Gate on LCD/EVF/HDMI. |
| **14** | **In-Camera EVF/LCD Scopes & Focal Length (`mm`) HUD** | **Documented Reference** ([docs/06](docs/06-EXPERIMENTAL-VIDEO-MODS-AND-IMPACTS.md)) | **Tier 3 (`Pilot` `pilot_canvas.so`)** | 10 Hz RGB Parade, Luma Waveform, Histogram & zoom focal-length OSD widget. *(Use `a6700-suite hud` for zero-mod HDMI/UVC monitoring!)* |
| **15** | **SD Card V60/V90 Speed Limit Bypass (XAVC S-I on V30)** | **Documented Reference** ([docs/06](docs/06-EXPERIMENTAL-VIDEO-MODS-AND-IMPACTS.md)) | **Research (`libmpr.so+0x0E3F0C`)** | 20-byte gatekeeper patch; **excluded from 1-click execution** because thermal slowdowns on slow V30 cards overflow buffers and truncate clips. |
| **16** | **Electronic Shutter Sound & Custom `.WAV` Effects** | **Documented Reference** ([docs/07](docs/07-ECOSYSTEM-COMPARISON-AND-AUDIT.md)) | **Tier 2 (`Powerful6700`)** | Persistent NAND resource modification; documented with safety caveats. |

---

## Quick Start

### Prerequisites (Check on Camera First!)
1. **Firmware Version MUST be `Ver. 2.00`:** Check `MENU → Setup (Toolbox) → Setup Option → Version`. *(All tools verify exact SHA-256 hashes and abort with `0` writes on any other firmware).*
2. **Battery >= 80%** (especially before running a full 1.70 GB read-only NAND backup).
3. **USB Mode = Mass Storage (MSC):** Set `MENU → Setup → USB → USB Connection Mode → Mass Storage`.
4. **Cold Boot on PHOTO/STILLS before Open Gate:** Remove battery for 10s, reinsert, set the Still/Movie/S&Q dial to **Photo (Stills)**, power ON, and plug in a USB-C data cable directly to a motherboard USB port.

### Installation (Windows 10/11, macOS Apple Silicon M1–M5, Linux)

```bash
git clone https://github.com/matheusbgodoi/sony-a6700-open-suite.git
cd sony-a6700-open-suite

python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\pip install -e ".[dev]"
# macOS / Linux:
# ./.venv/bin/pip install -e ".[dev]"

# Verify all 11 RAM payloads, read-only dump ELF, zero-flash tree, and live USB status:
a6700-suite doctor
```

### Step 1 (Windows Once Only): 1-Click `WinUSB` Driver Setup
On Windows, double-click **`windows\00_Setup_WinUSB_Driver.cmd`** (accepts standard Windows UAC once). It uses bundled `libwdi` (`wdi-simple.exe`) to bind Microsoft's signed `WinUSB` driver to **both** `054C:0E76` (Storage) and `054C:0336` (Service Mode).
- **macOS (M1–M5 / Intel):** **No drivers needed!** Simply run `./macos/a6700_open_suite.command` (prompts for `sudo` so macOS detaches its built-in MSC driver temporarily).

### Step 2: Run Your Complete 4-Layer Read-Only Backup (`0` Writes!)
Back up your SD settings, Firmware `2.00` verification logs, all 14 Coprocessor NVRAM units, all 14 internal NAND partitions (`~1.70 GB`), and your camera's **irreplaceable factory sensor calibration (`DEFDET.BIN` & `BACKUP.BIN`)** to a private folder outside Git:

```powershell
# Full 14-partition backup (~1.70 GB, ~5-7 minutes, resumable, SHA-256 verified):
a6700-suite backup --output-dir D:\Sony_a6700_Backups\initial_stock_backup

# Or fast essential backup (11 calibration/boot/CP/kernel partitions, ~327 MB in ~80s):
a6700-suite backup --output-dir D:\Sony_a6700_Backups\essential_backup --essential-only
```
> [!CAUTION]
> **Never share or upload your backup folder publicly!** `nflasha2` contains your specific sensor's factory dead-pixel/defect calibration map (`DEFDET.BIN`) and device identifiers.

### Step 3: Unlock 4K 3:2 Open Gate + Anti-Dust Shutter Curtain in RAM (~12s!)
Double-click **`windows\03_Apply_OpenGate_And_Shutter_RAM.cmd`** (or run via CLI):

```powershell
# Dream Combo #1: 4K 3:2 Open Gate + Power-Off Anti-Dust Shutter Curtain
a6700-suite ram --profile opengate-shutter

# Dream Combo #2: Open Gate + FX30 Cine EI (Base ISO 800/2500) + FX2 FL2/FL3 + Shutter Curtain
a6700-suite ram --profile cinema-fx2

# Dream Combo #3: Open Gate + Cine EI + 4 Hardware Fujifilm Film Sims + Shutter Curtain
a6700-suite ram --profile cinema-fuji
```

Once `ZERO-FLASH RAM SESSION APPLIED SUCCESSFULLY!` appears:
1. **Unplug USB-C.**
2. Enable the dust curtain in **`MENU → Setup → Setup Option → Anti-dust Function → Shutter When Power Off → On`**.
3. Flip the Still/Movie dial to **Movie** (`XAVC HS 4K`, `XAVC S 4K`, or `XAVC S-I 4K` at **24p NTSC / 25p PAL**) and shoot **true `3840 × 2560` 10-bit 4:2:2 Open Gate**!
4. **To return 100% to factory stock at any time:** Remove the battery for 10 seconds. *(If you used Cine EI, switch `Log Shooting → Off` first; if you used Fuji/FL2/3 looks and want factory Creative Looks back, run `a6700-suite ram --modules restore-looks`, power off normally once, then pull battery for 10s).*

---

## Post-Production & Multi-Aspect Delivery (`3:2` + `16:9` + `9:16`)

1. **Gyroflow Stabilization First:** Always open raw `.MP4` clips from `PRIVATE/M4ROOT/CLIP/` directly in **Gyroflow** *before* running FFmpeg—Sony's `rtmd` gyroscope/IBIS metadata is synced at `18.76 ms` readout time!
2. **Simultaneous Master + YouTube + Reels/Shorts Export:**
   ```powershell
   a6700-suite post M0001.MP4 --multi-crop-dir .\deliverables --prores
   ```
3. **Live Framing & S-Log3 `94 IRE` Waveform HUD:**
   ```powershell
   a6700-suite hud --demo          # Interactive synthetic 3:2 test scene
   a6700-suite hud --source 0      # Live HDMI / UVC capture card feed
   ```

---

## Complete Documentation Library (`docs/`)

| Chapter | Contents |
|---|---|
| **[01 — How BIONZ XR Modding Works & Safety Tiers](docs/01-HOW-IT-WORKS-AND-SAFETY-TIERS.md)** | USB PIDs (`096F`/`0E76`/`0E78`/`0336`), two-round Senser auth, `/tmp/jiritsu/libJit.so`, Linux `MAP_PRIVATE` Copy-on-Write vs. NAND flash. |
| **[02 — Internals, 14 NAND Partitions, Cine EI, FL2/FL3 & FTP Forensics](docs/02-INTERNALS-PARTITIONS-CINE-EI-FL23-FTP.md)** | Full forensic map of `nflasha1..18`, `WBI2` hibernation, `/setting/BACKUP.BIN` (`BK4`), `DEFDET.BIN`, Cine EI 3-layer internals, FL2/FL3, and the `FTPNSEND.DAT` stall fix. |
| **[03 — Open Gate 3:2 Deep Dive (`3840×2560` vs `5.76K`)](docs/03-OPEN-GATE-DEEP-DIVE.md)** | Exact `5952×3968` vs contributed `5952×3876` (2.37% stretch), why `L19` reboots while `M19` is rock-solid, and why `5.76K` on a6700 is an upscale of the `4336×2438` stage-1 scaler. |
| **[04 — Shutter When Power Off & 4-Layer Backup Protocol](docs/04-SHUTTER-CURTAIN-AND-BACKUP-GUIDE.md)** | Mechanical anti-dust curtain (`PID 0x04bb`), RAM-only vs. 30-byte persistent `Shutter6700` comparison, sunlight safety, and Raspberry Pi Pico hardware recovery. |
| **[05 — Windows, macOS (Apple Silicon M1–M5) & Android OTG Setup](docs/05-PLATFORM-SETUP-WIN-MAC-ANDROID.md)** | Step-by-step setup, restoring normal Windows Explorer `USBSTOR` SD card drive letters, macOS `sudo` handover, and pocket field injection from Android USB-C. |
| **[06 — Experimental Video Mods & Impact Analysis (`FireHydrant` & `Pilot`)](docs/06-EXPERIMENTAL-VIDEO-MODS-AND-IMPACTS.md)** | Full English engineering reference for **1080p60 6K-Oversampling**, **6K30**, **2K Open Gate**, **Hardware Anamorphic De-Squeeze**, **Live View Waveforms**, and **V30 Speed Bypass**—plus why they carry thermal/buffer/CP risks. |
| **[07 — Ecosystem Audit & Credits](docs/07-ECOSYSTEM-COMPARISON-AND-AUDIT.md)** | Side-by-side code review of all 8 Sony a6700 open-source projects, licenses, and contributors. |
| **[08 — Pre-Flight Safety Checklist & Recovery Matrix](docs/08-SAFETY-CHECKLIST-AND-RECOVERY.md)** | 60-second pre-shoot checklist, clean factory revert steps (`Cine EI`, `restore-looks`, `99_Restore_Normal_Windows_USB.cmd`), and sunlight precautions. |

---

## License, Credits & Disclaimer

Licensed under **GNU General Public License v3.0 only (`GPL-3.0-only`)** — see [LICENSE](LICENSE), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), and [IMAGE_CREDITS.md](IMAGE_CREDITS.md). Zero proprietary Sony firmware binaries are distributed in this repository.

Huge thanks to the open-source researchers whose work made this ecosystem possible: **ArcaneLantern**, **@resaviews / @resaviewsgit**, **Mehanna98**, **Himpq (`FireHydrant` & `Pilot`)**, **xyzhangxin (`sony-a6700-powerful`)**, **wanghm105 (`Powerful6700-Windows`)**, **Dant5 (`ShutterUnlock-a6700`)**, **RebornTGW (`Sony-Open-Gate-Lab`)**, and **ma1co (`Sony-PMCA-RE` & `fwtool.py`)**.

> [!WARNING]
> **Independent Unofficial Project.** Not affiliated with, endorsed by, or supported by Sony Corporation. Modifying runtime camera memory or operating diagnostic interfaces is performed strictly at your own risk and may affect manufacturer warranty coverage. Never use experimental camera configurations on irreplaceable paid productions without prior field testing.
