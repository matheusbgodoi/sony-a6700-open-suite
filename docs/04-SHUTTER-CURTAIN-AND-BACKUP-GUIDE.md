# 04 — Anti-Dust Shutter Curtain (`Shutter When Power Off`) & 4-Layer Backup Protocol

<p align="center">
  <img src="../assets/diagrams/shutter_curtain_explained.svg" width="640" alt="Shutter Open vs Closed Illustration">
</p>

## 1. Why Is `Shutter When Power Off` Missing on Stock a6700?
A common misconception online is that theFX30 has a sensor-protector shutter while the a6700 doesn't—in reality:
- The **FX30** has **no mechanical shutter at all** (cinema electronic-shutter body).
- Full-frame bodies like the **A7 IV**, **A7C II**, and **FX2** expose **`MENU → Setup → Setup Option → Anti-dust Function → Shutter When Power Off`**.
- Your **Sony α6700 (`ILCE-6700`) has both the physical mechanical focal-plane shutter AND the complete native Sony software implementation inside `appFw.so` (`PID 0x04bb` + silent-shutter link `0x06b2`)**—Sony simply set 9 model-permission bytes to `0x00` to segment the APS-C body from the A7 IV!

---

## 2. Two Ways to Unlock `Shutter When Power Off`

### Option A (Default in This Suite): 100% Zero-Flash RAM-Only (`--modules shutter` / `--profile opengate-shutter`)
- `a6700_shutter_ram.so` verifies stock `appFw.so` (`89,027,992 B`), patches the 9 `.rodata` / `PT_LOAD[1]` menu permission bytes via Copy-on-Write (`mprotect`), sets `PID 0x04bb` and `0x06b2` to `1` in the live `0x138BD888` support map, and safely decrements the 6 `.bss` exclusion counters by 1.
- **Pros:** **Zero NAND flash writes (`0` brick risk).** Stacks in the exact same ~12-second USB plug-in as Open Gate! While active, turning the camera power switch `OFF` closes the mechanical shutter curtain over the sensor so you can swap lenses in dusty outdoor environments cleanly.
- **Limitation:** Because it lives in volatile AP-RAM, **removing the battery resets `appFw.so` back to stock** until your next USB/OTG injection.

### Option B (External Tool Reference): Minimal 30-Byte Persistent Unlock (`Dant5/ShutterUnlock-a6700`)
If you ever decide you want `Shutter When Power Off` to stay permanently in your menu across battery pulls without re-injecting:
- **[Dant5/ShutterUnlock-a6700](https://github.com/Dant5/ShutterUnlock-a6700)** is a dedicated, hardened English Windows GUI fork of `Powerful6700-Windows` that modifies **only 30 static flag bytes across 22 sectors** on `/dev/nflasha15` and `/dev/nflasha5` (`WBI2`), with 5 pre-flight checks and an automatic `.a6700backup`.
- **Risk Awareness:** Even a 30-byte NAND write carries non-zero risk if USB power drops mid-transaction. Always complete our **4-Layer Read-Only Backup** below *before* considering any Tier 2 persistent tool!

<p align="center">
  <img src="../assets/screenshots/shutter6700_english_precheck.png" width="680" alt="Shutter6700 English 5-Stage Precheck">
</p>

> [!WARNING]
> **Physical Mechanical Shutter Precautions (Applies to All Cameras with Anti-Dust Shutter Enabled):**
> 1. **Always attach a lens cap or body cap in sunlight:** An uncapped lens pointing at the sun acts as a magnifying glass and can warp or burn closed mechanical shutter blades in seconds!
> 2. **Never touch or blast the closed blades:** Mechanical shutter curtains are delicate ultra-lightweight blades—never touch them with fingers, swabs, or high-pressure air cans.

---

## 3. Complete 4-Layer Camera Backup Protocol (`a6700-suite backup`)

Before experimenting with any customization, `a6700-suite backup --output-dir <PATH>` creates a complete, cryptographically hashed forensic backup of your camera with **`0` writes**:

| Layer | Folder Created | Contents & Purpose |
|---|---|---|
| **Layer 1** | `01_SD_Card_Settings/` | Copies `PRIVATE/SONY`, `AVF_INFO`, and any `CAMSET01.DAT` user settings saved via `MENU → Setup → Reset/Save Settings → Save/Load Settings`. |
| **Layer 2** | `02_ReadOnly_FW200_Verification/` | Runs `a6700_probe_ro.so` and `a6700_og_probe_ro.so` to record your camera's stock Firmware `2.00` library hashes, memory layout, and feature states. |
| **Layer 3** | `03_CP_NVRAM_Units/` | Reads all 14 documented Coprocessor NVRAM units (`0x02A40000`..`0x02A40011`, including Creative Look Chroma `0x02A40001` and Color Matrix `0x02A4000D`) via read-only `AdjustControl` (`0x0603/0x0040`) + `cp_units_manifest.json`. |
| **Layer 4** | `04_NAND_Partitions/` & `05_Unique_Sensor_Calibration_nflasha2/` | Uses `dump_range.elf` (`openat` strictly `O_RDONLY`, zero write syscalls) to dump all **14 internal NAND partitions (`nflasha1`..`nflasha18`, `~1.70 GB`)** in resumable `512 KiB` chunks with SHA-256 sidecars, and automatically extracts **`DEFDET.BIN` (your sensor's unique factory pixel-defect calibration!)**, `BACKUP.BIN`, `PSD.BIN`, and `CXD90057.DTB` from `nflasha2`! |

### Honest Recovery Boundary: What Software Backups Can & Cannot Do
- **If the camera boots and reaches USB Mass Storage (`054C:0E76`):** Having exact copies of `BACKUP.BIN`, CP NVRAM units, `.uxc` files, and partition images enables targeted software restoration.
- **If someone uses an external flash tool that corrupts `/dev/nflasha15` (`appFw.so`) or boot sectors so the camera black-screens before USB enumerates:** Software over USB-C **cannot** talk to a dead `appFw` process. Low-level recovery of a non-booting body requires **Raspberry Pi Pico hardware `serialboot` / `Fastboot` injection** (`xyzhangxin/sony-a6700-powerful/源码/`, `Pico-v2.uf2` wired to internal UART/boot pads) or Sony service repair. **That is the #1 reason `sony-a6700-open-suite` operates 100% in volatile RAM!**
