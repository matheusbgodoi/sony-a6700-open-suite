# Chapter 08 — Pre-Flight Safety Checklist & Complete Recovery Matrix

Every executable feature in `sony-a6700-open-suite` operates at **Tier 0 (`O_RDONLY` Backup)** or **Tier 1 (Volatile Linux Copy-on-Write RAM / Coprocessor RAM)**—meaning **zero bytes are written to internal camera NAND flash**. Use this checklist before every session and keep the recovery procedures below handy.

---

## 1. 60-Second Pre-Flight Safety Checklist

- [ ] **Exact Model & Firmware:** Camera is a **Sony α6700 (`ILCE-6700`)** running **Firmware `Ver. 2.00`** (`MENU → Setup → Setup Option → Version`).
- [ ] **No Other Sony Body Connected:** Unplug any BIONZ X camera (`A6400`, `A6600`, `A6100`, `A7 III`, `A7C`) from your computer's USB ports (`safety.py` blocks these automatically).
- [ ] **Battery >= 80%:** Essential before starting a 5–7 minute 1.70 GB 14-partition NAND backup.
- [ ] **Cold Boot on PHOTO/STILLS Mode (Required Before Open Gate):**
  1. Turn the camera OFF and **remove the battery for 10 seconds**.
  2. Reinsert the battery and set the physical **Still / Movie / S&Q** dial to **Photo (Stills)**.
  3. Power ON and verify `MENU → Setup → USB → USB Connection Mode → Mass Storage`.
  4. Connect a high-quality USB-C data cable directly to a motherboard port (avoid unpowered hubs).
- [ ] **Backup Output Folder Outside Git:** Always point `a6700-suite backup --output-dir` to a private drive/folder outside any Git repo (for example `D:\Sony_a6700_Backups\initial_stock_backup`). Never share `DEFDET.BIN` or `BACKUP.BIN` publicly.

---

## 2. Complete Factory Revert & Recovery Matrix

| Scenario | Symptom / State | Exact 100% Clean Revert Procedure |
|---|---|---|
| **Standard RAM Session (`open-gate`, `shutter`, `exposure`, `ftp`)** | You want to return 100% to factory stock firmware behavior. | Power OFF → **remove battery for 10 seconds** → reinsert battery. Linux `MAP_PRIVATE` COW pages and CP RAM vanish completely. |
| **Cine EI (`cine-ei`) Was Used** | You enabled `Log Shooting → Cine EI` or `Cine EI Quick` during your shoot and want to return to stock. | **Before** removing the battery, go to `MENU → Shooting → Image Quality → Log Shooting → Off`. Then power OFF and remove the battery for 10 seconds. *(If you forgot and pulled the battery while `Cine EI` was active, simply re-run `--modules cine-ei` once, switch `Log Shooting → Off`, and pull the battery).* |
| **Fujifilm Sims (`fuji`) or FX2 `FL2/FL3` (`fl23`) Were Used** | Camera powered off normally (`WBI2` hibernation) while custom CP RAM Creative Look matrices were active, caching them in `/setting/BACKUP.BIN`. | Connect USB in Mass Storage and run:<br>`a6700-suite ram --modules restore-looks`<br>Then unplug USB, turn the camera power switch **OFF normally once** (flushes factory-stock Creative Look tables cleanly), and **remove battery for 10 seconds**. |
| **Open Gate Reports `dmm_57f_already_divided`** | Movie mode was entered before connecting USB, so the coprocessor already partitioned DMM pool `0x57f`. | Safe no-op abort (`0` bytes changed). Power OFF → remove battery for 10s → set dial to **Photo (Stills)** → power ON → re-run `a6700-suite ram --profile opengate-shutter`. |
| **Stale `/tmp/jiritsu/` Warning** | Previous USB cable disconnect left `stage.so` or `tmmc.jit` in `/tmp/jiritsu/`. | Run `a6700-suite ram --clean` (deletes temporary workspace files safely in 2 seconds). |
| **Camera Enumerates as `054C:096F` After Session** | Normal post-`STOP_SENSER` USB state where SD card does not mount yet. | Unplug USB-C, power camera OFF → ON (or reconnect USB-C). |
| **Restore Normal Windows Explorer SD Card Drive Letter** | `WinUSB` is bound to `054C:0E76`, hiding the `USBSTOR` drive letter in Explorer. | Either insert the SD card into a dedicated USB 3.0 UHS-II card reader (fastest!), switch camera temporarily to `MTP`, or double-click **`windows\99_Restore_Normal_Windows_USB.cmd`** (`a6700-suite driver-restore` as Admin). |
| **Mechanical Shutter Curtain Sunlight Precaution** | `Shutter When Power Off` is `On`. | Always attach a **body cap or lens cap** when changing lenses outdoors—direct sunlight focused through a fast lens onto delicate mechanical shutter blades can cause thermal damage. |

---

## 3. Optional Hardware Safety Net (For Advanced Researchers Only)

Tier 0 and Tier 1 users **never** need hardware UART access because zero flash partitions are touched. However, if you ever experiment with third-party Tier 3 persistent NAND patches (`Pilot` / `Powerful6700`) on a test body:
- Keep your **Layer 4 Read-Only Backup (`nflasha1..18` + `nflasha2/DEFDET.BIN`)** stored offline in two places (`SHA-256` verified via `FULL_BACKUP_MANIFEST.json`).
- Sony BIONZ XR bodies expose diagnostic `3.3V` / `1.8V` level-shifted UART console pads accessible via a Raspberry Pi Pico (`picoprobe` / USB-CDC UART bridge) for U-Boot/Linux emergency shell recovery if `/usr/lib/appFw.so` is ever corrupted by an external flasher. Keeping this suite strictly **100% RAM-Only** eliminates that failure mode completely.
