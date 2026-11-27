# 01 — How Sony BIONZ XR Modding Works & The 3 Safety Tiers

<p align="center">
  <img src="../assets/diagrams/bionz_xr_safety_tiers.png" width="880" alt="Sony ILCE-6700 Safety Tiers">
</p>

Unlike older Android-based Sony BIONZ X cameras (`a6000`–`a6500`, `a7R II`), the **Sony α6700 (`ILCE-6700`)** runs Sony's modern **BIONZ XR** dual-processor architecture:
1. **Application Processor (AP):** 64-bit ARM (`AArch64`) running embedded Linux (`Kernel 4.9.337-scel+`). Hosts menus, UI, USB/Wi-Fi/FTP stacks, MP4 muxing (`/usr/lib/libmpr.so`), and the monolithic ~89 MB main application (`/usr/lib/appFw.so`).
2. **Camera Processor (CP):** 32-bit ARM (`ARM32 Thumb`) running a real-time OS (`TOPPERS/FMP RTOS`, `/cp/cpapp-b.bin`, ~17.8 MB) alongside `av-cam.bin` (`0x401000000` physical carveout). Controls the CMOS sensor registers, SLVS-EC timing, ISP demosaicing/scaling, hardware color matrices, autofocus, and hardware video encoders.

---

## 1. USB Personalities of the Sony a6700 (`VID 0x054C`)

When you plug your ILCE-6700 into a computer via USB-C, its USB Product ID (`PID`) reveals its exact internal state:

| USB `VID:PID` | Mode Name | When It Appears | Used By |
|---|---|---|---|
| `054C:096F` | **USB Bus-Powered Device** (`HIDClass`) | Camera power switch is **OFF** (charging over USB-C), camera is asleep, or right after `STOP_SENSER` resets the USB controller. | Diagnostic detection (`a6700-suite doctor`) |
| `054C:0E76` *(or `047D`)* | **Mass Storage (`MSC`)** | Camera is **ON** with `MENU → Setup → USB → USB Connection Mode → Mass Storage`. | **Primary entry point** for Senser authentication, Read-Only Backups, and RAM-Only Mods |
| `054C:0E77` | **MTP (Media Transfer)** | Camera is **ON** in MTP mode. | Not used — switch camera menu to **Mass Storage** |
| `054C:0E78` | **PC Remote (`PTP/SDIO`)** | Camera is **ON** in PC Remote mode. | Tethered shooting, read-only PTP property inspection, Fujifilm-style Multi-Exposure |
| `054C:0336` | **Sony Service / Jiritsu Mode** | Dynamically enumerates after `054C:0E76` completes Round-1 `START_SENSER` cryptographic authentication. | High-speed `O_RDONLY` partition backup (`dump_range.elf`), CP NVRAM backup, and `<64 KB` RAM `.so` injection |

---

## 2. How Zero-Flash RAM Injection Works (`Jiritsu` + `MAP_PRIVATE` COW)

```mermaid
sequenceDiagram
    participant Host as PC / Mac / Android (USB-C)
    participant MSC as ILCE-6700 MSC (054C:0E76)
    participant SVC as ILCE-6700 Service (054C:0336)
    participant JIT as /lib/libJiritsu.so (in appFw)
    participant RAM as Volatile AP & CP RAM

    Host->>MSC: 1. Round-1 Crypto Auth (START_SENSER)
    MSC-->>SVC: 2. Re-enumerates as 054C:0336
    Host->>SVC: 3. Round-2 Crypto Auth + Open Jiritsu Channel
    Host->>SVC: 4. Write stage.so + Verify SHA-256 Readback
    Host->>JIT: 5. Write /tmp/jiritsu/libJit.so (<64 KiB freestanding AArch64)
    JIT->>RAM: 6. Copy to RAM disk -> dlopen() -> _init() runs!
    RAM->>RAM: 7. Verify FW 2.00 SHA-256 -> Apply mprotect() COW & CP table patches -> Readback check
    RAM-->>SVC: 8. Write /tmp/jiritsu/rampatch.result
    Host->>SVC: 9. Read report + Delete libJit.so, stage.so & result in SAME session!
    Host->>SVC: 10. STOP_SENSER (Camera ready to shoot; NAND Flash 100% untouched!)
```

### Why Nothing Persists in Firmware Flash
1. `/usr/lib/appFw.so` and `/usr/lib/libmpr.so` live on `/dev/nflasha15`, which Linux mounts **read-only (`ro,sync`)** at `/usr`.
2. `appFw` maps those libraries with `MAP_PRIVATE`. When our freestanding AArch64 `.so` calls `mprotect(..., PROT_READ | PROT_WRITE | PROT_EXEC)` and writes to a target address, the Linux kernel allocates a **process-private Copy-on-Write (COW) RAM page**. Neither `/dev/nflasha15` nor the kernel block cache is ever modified!
3. Similarly, Open Gate's sensor window, DMM buffer size, and encoder descriptor patches write strictly to live coprocessor / `av-cam.bin` RAM structures—never to `/cp/cpapp-b.bin` on `nflasha8`.
4. **Power Switch vs. Battery Pull:** Flipping the camera's power switch `OFF` and `ON` enters Sony's fast `WBI2` suspend/hibernation state, so AP Linux state may remain warm; **pulling the NP-FZ100 battery for 10 seconds** performs a true cold boot of both the AArch64 AP and ARM32 CP, wiping 100% of volatile RAM back to factory stock.

---

## 3. Comparing the 3 Customization Tiers

| Criterion | Tier 1: Volatile RAM-Only (`sony-a6700-open-suite`) | Tier 2: Sparse NAND Flag Patching (`Shutter6700` / `Powerful6700`) | Tier 3: Persistent Boot-Hook Framework (`Himpq/Pilot`) |
|---|---|---|---|
| **Touches `/dev/nflash*` or `/cp/cpapp-b.bin`?** | **Never (`0` bytes)** | **Yes** (`nflasha15` + `nflasha5` `WBI2`, or `.uxc` language pack) | **Yes** (`appFw.so` + clears `WBI2` + `/usr/lib/pilot.so` + optional `cpapp-b.bin`) |
| **Survives 10s Battery Pull?** | No (re-apply in ~12s via PC/Mac/Android OTG) | Yes | Yes (loads `/pilot/*.so` from SD card on boot) |
| **What Happens if USB Disconnects Mid-Run?** | Pull battery for 10s → boots 100% stock | **Can cause black screen / boot-loop** (documented in `Powerful6700` README) | `appFw` hook or `cpapp-b.bin` corruption can prevent boot |
| **Recovery Path if Something Goes Wrong** | **10-second battery removal** | Software restore *only* if USB MSC (`0E76`) still boots; otherwise Pico UART hardware teardown | `/pilot/disable` on SD card bypasses AP modules, **not** flashed `cpapp-b.bin` |
