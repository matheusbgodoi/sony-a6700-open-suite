> [!CAUTION]
> **Research & Impact Reference Only (Not Executed by Default):** The features documented in this volume (1080p60 6K-Oversampling, V30 Speed Gatekeeper Bypass, 6K30, 2K Open Gate, Hardware Anamorphic De-Squeeze, and Pilot Canvas Live Scopes) originate from [Himpq/FireHydrant](https://github.com/Himpq/FireHydrant) and [Himpq/Pilot](https://github.com/Himpq/Pilot). Because they either modify ARM32 Thumb code inside the Coprocessor RTOS (cpapp-b.bin), alter thermal/buffer margins, or require Pilot's persistent NAND boot-hook, **sony-a6700-open-suite intentionally does NOT execute them as 1-click writes**, preserving them here in complete translated engineering detail so you understand every address, benefit, and real-world impact.

<table>
  <tr>
    <td width="33%"><img src="../assets/screenshots/1080p_6k_oversample_vs_stock_vs_4k.png" width="100%" alt="1080p Oversampling Comparison"><p align="center"><b>1080p60: Stock vs. 6K-OS vs. 4K</b></p></td>
    <td width="33%"><img src="../assets/screenshots/anamorphic_desqueeze_liveview.png" width="100%" alt="Hardware Anamorphic De-Squeeze"><p align="center"><b>Hardware VDF Anamorphic De-Squeeze</b></p></td>
    <td width="33%"><img src="../assets/screenshots/liveview_luma_waveform.png" width="100%" alt="Live View Waveform"><p align="center"><b>10 Hz Live View Waveform & Focal HUD</b></p></td>
  </tr>
</table>

# Sony ILCE-6700 (FW 2.00) Video Pipeline Internals, Media Rate Gatekeeper Bypass & Pilot Extension Modules: Technical Reference Guide

This technical reference manual documents the internal video pipeline architecture, memory patches, application processor (AP) and coprocessor (CP) runtime hooks, and Pilot modular extensions for the **Sony ILCE-6700 (Firmware 2.00, BIONZ XR / AArch64 AP + ARM32 Thumb CP RTOS)**.

---

## Table of Contents

1. [1080p 60p 6K-Oversampling Architecture & Implementation (`FireHydrant/1080p_binning`)](#1-1080p-60p-6k-oversampling-architecture--implementation)
   - [1.1 Pipeline Overview & Patch Matrix](#11-pipeline-overview--patch-matrix)
   - [1.2 6K Sensor Readout & ISP Base Alignment](#12-6k-sensor-readout--isp-base-alignment)
   - [1.3 Input Descriptor Slot Selection & PSF Table Routing](#13-input-descriptor-slot-selection--psf-table-routing)
   - [1.4 Routing 1080p into the 4K Processing Pipeline (`GetImgMode`)](#14-routing-1080p-into-the-4k-processing-pipeline-getimgmode)
   - [1.5 In-Camera Lens Distortion Compensation Coordinate Fix (`SyncUtilitySpc`)](#15-in-camera-lens-distortion-compensation-coordinate-fix-syncutilityspc)
   - [1.6 End-to-End 1080p 60p Frame Processing Flow](#16-end-to-end-1080p-60p-frame-processing-flow)
   - [1.7 Real-World Impacts, Thermal/Power Load & CP RTOS Execution Risks](#17-real-world-impacts-thermalpower-load--cp-rtos-execution-risks)
2. [SD Card Video Speed Class (V60/V90) Gatekeeper Bypass (`FireHydrant/bypass_sd_limit`)](#2-sd-card-video-speed-class-v60v90-gatekeeper-bypass)
   - [2.1 Real-World Buffer Overflow, Clip Truncation & CP Freeze Risks](#21-real-world-buffer-overflow-clip-truncation--cp-freeze-risks)
   - [2.2 Official Sony Card Requirements vs. Internal Firmware Thresholds](#22-official-sony-card-requirements-vs-internal-firmware-thresholds)
   - [2.3 Locating the Gatekeeper (`RateCheck::GetMediaTransferRateInh`)](#23-locating-the-gatekeeper-ratecheckgetmediatransferrateinh)
   - [2.4 Internal Dispatch Flow, Format Tables & Fallback Inhibit Logic](#24-internal-dispatch-flow-format-tables--fallback-inhibit-logic)
   - [2.5 20-Byte In-Place ARM64 Patch (`libmpr.so + 0x0E3F0C`)](#25-20-byte-in-place-arm64-patch-libmprso--0x0e3f0c)
   - [2.6 Why MP4 Stream & Container Integrity Remains Intact](#26-why-mp4-stream--container-integrity-remains-intact)
   - [2.7 Persistent Flash Installation (`/dev/nflasha15`) & WBI Snapshot Interaction](#27-persistent-flash-installation-devnflasha15--wbi-snapshot-interaction)
   - [2.8 Direct I/O Card Benchmarking & Operational Boundaries](#28-direct-io-card-benchmarking--operational-boundaries)
3. [Pilot Persistent Framework & Flash Modification Risk Analysis](#3-pilot-persistent-framework--flash-modification-risk-analysis)
   - [3.1 Persistent AP Boot-Hook (`appFw.so` & `WBI2`) vs. Volatile RAM Patching](#31-persistent-ap-boot-hook-appfwso--wbi2-vs-volatile-ram-patching)
   - [3.2 Persistent CP Firmware Flashing (`cp-install` / `cpapp-b.bin`) Risks](#32-persistent-cp-firmware-flashing-cp-install--cpapp-bbin-risks)
4. [Pilot Extension Modules Technical Reference](#4-pilot-extension-modules-technical-reference)
   - [4.1 `pilot_6k.so`: Standalone 6K (5760×3240 23.976p) Internal Recording](#41-pilot_6kso-standalone-6k-57603240-23976p-internal-recording)
   - [4.2 `pilot_video_modes.so`: Unified Hot-Switchable Video Modes](#42-pilot_video_modesso-unified-hot-switchable-video-modes)
   - [4.3 `pilot_desqueeze.so`: Hardware VDF Anamorphic De-Squeeze (Full Ratio & OpenGate)](#43-pilot_desqueezeso-hardware-vdf-anamorphic-de-squeeze-full-ratio--opengate)
   - [4.4 `pilot_canvas.so`: Native Live View OSD Drawing Engine & Real-Time Scopes](#44-pilot_canvasso-native-live-view-osd-drawing-engine--real-time-scopes)

---

## 1. 1080p 60p 6K-Oversampling Architecture & Implementation

When recording standard 1080p 60p video on stock Sony ILCE-6700 firmware, the CMOS image sensor utilizes a line-skipping / pixel-skipping readout mode (`readmode = 0x12`, 3×3 subsampling), reading out an effective area of only `1984×1116` pixels. While this minimizes sensor and ISP power consumption, it discards fine spatial high-frequency detail and introduces aliasing and moiré.

**Engineering Objective:** Force the image sensor in 1080p 60p (`HD60`) mode to adopt the full 6K 1:1 readout (`5952×3348`) normally used in 4K 60p (`4K60`), synchronously update the Image Signal Processor (ISP) input descriptors, Bayer phase alignment, Point Spread Function (PSF) filter tier, and pre-scaler lens distortion compensation coordinates, and finally let the hardware scaler downsample the 6K canvas into the 1080p (`1920×1080` at `59.94p`) hardware encoder.

### 1.1 Pipeline Overview & Patch Matrix

| Stage | Core Function | Target CP Memory Addresses | Patch Size |
| :--- | :--- | :--- | :---: |
| **Input Descriptors & Readout Mode** | Align HD60 input descriptors to 4K60; switch sensor readout from subsampled phase (`0x12`) to 1:1 direct readout (`0x01`) | `0xDC7CA0`, `0xEB4E40`, `0xEB52DC` | `21 B` |
| **Sensor & ISP Base Configuration** | Switch sensor command profile, Bayer color phase, and ISP descriptor slot selector | `0x10CD634`, `0xDC81A8`, `0xDC88EC`, `0x906D80` | `68 B` |
| **Mode Routing (`GetImgMode`)** | Route 1080p Standby / Live View (LV) into the 4K high-quality image processing pipeline (`class 3`) | `0x00B0D978`, `0x00B0D97C` | `8 B` |
| **Distortion Coordinate Adaptation (`SPC`)** | Correct pre-scaling lens distortion compensation dimensions from `1984` to `5952×3348` to prevent geometric tearing | `0x009199C8` | `36 B` |

---

### 1.2 6K Sensor Readout & ISP Base Alignment

To transition from a pixel-skipped readout to a full 6K readout, the sensor register stream and the ISP front-end parameters must be modified in lockstep. Any mismatch between the sensor readout dimensions/phase and the ISP's expectations causes severe color casts (wrong Bayer phase), horizontal mirroring, or frame offset corruption.

#### Switching Sensor Configuration Profile & Bayer Phase
The camera's sensor configuration records are stored in a table starting at `0x10CD634` (record stride `0x14`, active value stored at offset `+0x04`). In stock firmware:
- **HD60** (mode code `0x0B20`, table index `10`) selects **profile 4** (3×3 pixel skipping).
- **4K60** (mode code `0x0820`, table index `2`) selects **profile 1** (6K full readout).

Two synchronization steps are required across the sensor configuration table (referenced by logic at `0x971310`):
1. **Sensor Command Alignment (`63 B`)**: Copy the data from the source column (`+0x01`, corresponding to profile 1) into the active value slot (`+0x04`) across all `63` entries for index 10. Once patched, the 412-byte sensor control command stream generated for HD60 becomes byte-for-byte identical to 4K60.
2. **Bayer Phase Alignment (`4 B`)**: Full 6K readout and 3×3 pixel-skipped readout start on different physical Bayer CFA phases. Full readout uses phase pair `(6, 3)`, whereas subsampled readout uses `(0, 2)`. Copying the two enumeration values from index `2` (4K60) into index `10` (HD60) inside the two phase tables based at `0xDC81A8` and `0xDC88EC` (`4 B` total) restores accurate color demosaicing.

In C pseudocode, this column replacement (`0x971310`) corresponds to:

```c
// HD60 uses idx10 (stock: profile 4, 3x3 skipping); 4K60 uses idx2 (profile 1, 6K full readout).
// Copy source column (src_col = 1) into idx10's active value slot across all 63 records:
for (idx = 0; idx < N; idx++)
    record[idx].profile = profile_table[idx][src_col];   // src_col = 1

// HD60 subsequently generates the exact same 412-byte sensor command stream as 4K60.
// Copy Bayer path/phase enum pair (6, 3) from idx2 to HD60 (4 B total across 0xDC81A8 & 0xDC88EC):
record[HD60].path = record[4K60].path;
```

---

### 1.3 Input Descriptor Slot Selection & PSF Table Routing

After the sensor begins outputting a 6K stream, the ISP must read the matching 6K input descriptor so that downstream optical filtering and Point Spread Function (PSF) sharpening tables select the 6K tier rather than the 2K tier.

At `0x906D80`, the stock firmware uses an immediate offset to select between two descriptor slots:

```armasm
0x906D7C  ldrb.w  r0, [r1, #0x394]     ; Local slot selector
0x906D80  add.w   r3, r1, #0x340       ; Stock Slot A: HD descriptor (width 1992)
0x906D8A  it ne
0x906D8C  addne.w r3, r1, #0x37c       ; Slot B: 4K descriptor (width 5976)
0x906D98  ldrh    r5, [r3, #8]         ; Load descriptor width for PSF tier classification
```

By patching `1 B` at `0x906D80` to change the immediate offset from `#0x340` to `#0x37c`, the ISP unconditionally selects **Slot B** and parses the input stream using the `5976` container width. In C representation (around `0x906D72`):

```c
// Around 0x906D72: Select PSF table tier based on input descriptor width
desc = selector ? obj->slot_b : obj->slot_a;   // Slot B is at offset +0x37C (forced by patch)
if      (desc->width > 7168) table = psf_8k;
else if (desc->width > 5120) table = psf_6k;  // Patched width 5976 lands here (psf_6k)
else if (desc->width > 3584) table = psf_4k;
else if (desc->width > 2560) table = psf_3k;
else                         table = psf_2k;  // Stock HD width 1992 landed here (psf_2k)
```

Furthermore, the input descriptor tables themselves still retain legacy `1984×1116` geometry in the HD60 row (index `10`). To complete the front-end alignment (`21 B` total):
- Synchronize the `20 B` of differing geometry parameters from index `2` (4K60) into index `10` (HD60) across the two input descriptor tables: `12 B` starting at `0xEB4E40` and `8 B` starting at `0xEB52DC`.
- Change `readmode` at `0x00DC7CA0` (`1 B`) from `0x12` (subsampled phase) to `0x01` (1:1 direct readout).

> [!NOTE]
> **Why the 68-byte base patch alone results in a top-left 1/3 crop:** If only the 68-byte sensor/ISP base patch is applied without updating the input descriptors and mode routing, the sensor outputs `5952` horizontal pixels while the mode table selector at `0x7938F4` still looks up key `0x0B20` and fetches the `{1992, 1124}` row from `0x00D3CEAC`. Because $5952 / 1992 \approx 3$, the ISP crops only the top-left one-third of the sensor canvas.

---

### 1.4 Routing 1080p into the 4K Processing Pipeline (`GetImgMode`)

Pipeline mode selection is governed by `GetImgMode` (master entry point `0x4B4670`), which splits into two execution paths according to recording state before converging at `0x4B4D4A`, passing through `GetInfo` (`0x4B5104`) for pipeline classification, and calling `0xB0E10E` (`BuildModeInfo`) to populate `ModeInfo`:
- **Recording (`REC`)**: Takes the branch at `0x4B4434`.
- **Standby & Live View (`LV`)**: Takes the branch at `0xB0D84A`, where the HD mode constants are loaded at `0x00B0D978` and `0x00B0D97C`.

Patching the two 32-bit Thumb-2 immediate move instructions (`8 B` total) in the Standby/LV branch from the HD mode code (`0x0B20`) to the 4K mode code (`0x0820`):

```armasm
0x00B0D978  mov.w r6, #0x0B20   -->   mov.w r6, #0x0820
0x00B0D97C  mov.w r1, #0x0B20   -->   mov.w r1, #0x0820
```

```c
img_mode = (state == REC) ? RecGetMode(ctx, size) : LiveGetMode(ctx, size); // 0x4B4670
// The 8-byte patch modifies only the constants inside LiveGetMode: 0x0B20 -> 0x0820
cls = GetInfo(img_mode, size, state, option);         // 0x4B5104
mode_info = BuildModeInfo(cls, img_mode, size, ...);  // 0xB0E10E
```

#### Why Doesn't This Change the Final Recorded Output Resolution to 4K?
The classification logic in `GetInfo` (`0x4B5104`) inspects only `img_mode` and does not cross-check whether `img_mode` matches the output resolution enum (`size`). An exact value of `0x0820` is classified into **`class 3`** (sharing the high-quality 4K processing pipeline). However, in the `ModeInfo` structure constructed by `0xB0E10E`, 1080p (`size = 5`) and 4K (`size = 3`) differ solely by a flag at offset `+0x6C`—which explicitly declares *"final output is not 4K"*, ensuring the hardware backend downscales and encodes the stream into a `1920×1080` container.

---

### 1.5 In-Camera Lens Distortion Compensation Coordinate Fix (`SyncUtilitySpc`)

In-camera lens distortion compensation is assembled by `SyncUtilitySpc` (`0x00B15450`), which executes **upstream of the hardware downscaler**. When 6K oversampling is enabled for 1080p, the physical frame arriving from the sensor is `5952×3348`, but the upstream width parameter passed into the distortion compensation engine remains the stock 1080p readout width (`1984`).

When the distortion polynomial evaluates the normalized radial distance $r$ for edge pixels using:

$$r = \frac{x}{W / 2}$$

a width $W$ that is roughly $3\times$ too small ($1984$ instead of $5952$) causes the higher-order polynomial terms to massively amplify edge coordinates and overflow. Visually, this manifests as severe arcuate stretching during camera boot and extreme geometric warping whenever in-camera lens distortion compensation is enabled.

**Solution:** Inject a 36-byte width check at the polynomial engine entry wrapper (`0x009199C8`). If the input width at `[r0, #0x60]` is less than or equal to `2048` (`0x800`, identifying the 1080p oversampling path), overwrite the width and height fields in-place with `5952` (`0x1740`) and `3348` (`0xD14`) before tail-calling the core polynomial evaluator at `0x00389D10`. Native 4K and still-photo modes all have widths exceeding `2048` and pass through unmodified:

```armasm
0x009199C8  ldrh.w   r2, [r0, #0x60]     ; Load input Width
0x009199CC  cmp.w    r2, #0x800          ; Compare Width <= 2048 (1080p path check)
0x009199D0  itttt    ls
0x009199D2  movwls   r2, #0x1740         ; Load 5952 (0x1740)
0x009199D6  strhls.w r2, [r0, #0x60]     ; Update Width = 5952
0x009199DA  movwls   r2, #0xd14          ; Load 3348 (0x0D14)
0x009199DE  strhls.w r2, [r0, #0x62]     ; Update Height = 3348
0x009199E2  b.w      #0x00389d10         ; Tail-jump to distortion polynomial evaluator
0x009199E6  nop
0x009199E8  nop
0x009199EA  nop
```

```c
// SyncUtilitySpc (0x00B15450) -> PolyEntry (0x009199C8) -> PolyEval (0x00389D10)
Status PolyEntry(SpcContext *ctx) {
    if (ctx->width <= 2048) {          // 1080p oversampling path
        ctx->width  = 5952;
        ctx->height = 3348;
    }
    return PolyEval(ctx);              // 0x00389D10
}
```

This 36-byte routine fits completely within the original function footprint at `0x009199C8..0x009199EB` without requiring any external code cave.

---

### 1.6 End-to-End 1080p 60p Frame Processing Flow

With all four patches (`21 B + 68 B + 8 B + 36 B = 133 B`) active, a single 1080p 60p frame flows through the camera hardware as follows:
1. **Mode Selection & Routing**: `GetImgMode` (`0x4B4670`) returns `0x0820` during Standby and Live View; `GetInfo` (`0x4B5104`) classifies the pipeline into `class 3`, engaging the 4K high-quality ISP pipeline while `BuildModeInfo` (`0xB0E10E`) preserves `size = 5` (1080p output flag at `+0x6C`).
2. **Sensor & Front-End Readout**: The sensor outputs a full `5952×3348` 6K frame with 1:1 readout (`readmode = 0x01`) and `(6, 3)` Bayer phase via `GetImagerDriveMode` / `ImagerSetMode`. The ISP reads Slot B (`+0x37c`, width `5976`) at `0x906D80` and selects `psf_6k` optical filtering parameters.
3. **Lens Distortion Compensation**: Prior to hardware scaling, `SyncUtilitySpc` (`0x00B15450`) invokes `0x009199C8`, which detects `width <= 2048`, substitutes `5952×3348`, and calls `PolyEval` (`0x00389D10`) so radial distortion polynomials compute normalized coordinates against the true 6K canvas.
4. **Window Cropping, Downscaling & Encoding**: `SyncRCCalc` (`0x4C861C → 0x761D24`) crops the active window with 32-pixel horizontal alignment, and `0xAEC954` populates the hardware drive record. The hardware scaler downsamples the 6K frame to `1920×1080`, and the hardware encoder outputs `59.94p` at stock 1080p bitrates and codec parameters.

---

### 1.7 Real-World Impacts, Thermal/Power Load & CP RTOS Execution Risks

> [!WARNING]
> **Real-World Impacts, Thermal/Power Escalation & Why 1080p 60p 6K-Oversampling is Experimental:**
> 1. **4K60-Equivalent Power & Thermal Dissipation:** Stock 1080p 60p uses 3×3 line/pixel skipping (`1984×1116`, ~2.21 MP/frame, `readmode = 0x12`) specifically to keep CMOS readout current and BIONZ XR ISP front-end clock/power dissipation low. By switching index 10 to profile 1 (`0x10CD634`), `readmode = 0x01` (`0xDC7CA0`), and Slot B (`#0x37c` at `0x906D80`), the sensor and ISP front-end process full `5952×3348` frames (~19.93 MP/frame—**9× more pixels per frame**) at 59.94 fps, plus full 6K PSF convolution (`psf_6k`) and 6K distortion compensation (`SyncUtilitySpc`). Although the backend H.264/HEVC encoder still runs at 1080p bitrates, **front-end sensor readout and ISP pipeline power consumption and heat generation rise to native 4K 60p levels**. Battery drain increases significantly, and continuous long-form recording in warm ambient temperatures can trigger thermal warnings that would never occur in stock 1080p 60p.
> 2. **Live ARM32 Thumb Code Patching in CP RTOS:** Unlike simple parameter table edits, the `GetImgMode` patch (`0x00B0D978`, `0x00B0D97C`), the ISP slot selector patch (`0x906D80`), and the 36-byte `SyncUtilitySpc` conditional wrapper (`0x009199C8 → 0x00389D10`) directly modify executable **ARM32 Thumb-2 instructions** inside the Coprocessor (CP) real-time operating system (RTOS). The CP RTOS lacks user/kernel memory isolation; if a partial write occurs while the ISP interrupt service routine or `SyncUtilitySpc` is executing on a live frame, or if instruction/data caches are out of sync during a hot mode transition, the CP RTOS will immediately fault or deadlock, requiring a physical battery pull.

---

## 2. SD Card Video Speed Class (V60/V90) Gatekeeper Bypass

The Sony ILCE-6700 enforces a software gatekeeper that blocks high-bitrate formats—such as **XAVC S-I 4K / HD (All-Intra)** and **S&Q high-frame-rate modes**—when a V30 SDXC card is inserted, displaying *"Cannot record in this format due to card speed limitations."* Patching `RateCheck::GetMediaTransferRateInh` in `libmpr.so` removes this software admission check so qualified V30 cards with sufficient sustained write throughput can record XAVC S-I.

### 2.1 Real-World Buffer Overflow, Clip Truncation & CP Freeze Risks

> [!CAUTION]
> **Critical Buffer Overflow, Data Loss & CP RTOS Deadlock Risk When Bypassing SD Speed Limits:**
> Bypassing the V60/V90 speed class check removes the camera's safety floor. If an SD card's sustained sequential write speed drops below the required video stream bitrate during recording—for example, due to **NAND thermal throttling** under sustained load, garbage collection stalls, or using a slow card—the camera's internal RAM encoding ring buffer will fill to 100% capacity.
> - **Immediate Failure Mode:** Once the internal buffer overflows, the camera forcibly terminates recording and attempts an emergency MP4 container flush (`Fsys` packet finalization) while dropping all buffered frames that could not be written to the card. simultaneously, **the Coprocessor (CP) layer deadlocks inside the card-writing phase**, leaving the camera UI permanently frozen on the "Writing to card..." screen.
> - **Empirical Hardware Test Case:** When attempting to record **XAVC S-I 4K at 600 Mbps (75 MB/s required)** on a card throttled to a **31 MB/s minimum write speed**, the camera automatically aborted recording at **16 seconds** and froze indefinitely in the card-write state. Even after physically ejecting the SD card, the camera remained locked on the write screen and required a **physical battery removal** to reboot. Inspecting the recovered clip on the SD card revealed that **only 10 seconds of video were saved** (6 seconds of buffered footage were permanently lost). While pulling the battery causes no permanent hardware damage to the camera body itself, the long-term impact of aborted MP4 muxing / incomplete filesystem writes on SD card FAT/exFAT metadata integrity remains an operational risk.

---

### 2.2 Official Sony Card Requirements vs. Internal Firmware Thresholds

#### Official Sony Help Guide Specifications (Proxy Off)

**Standard Recording:**

| File Format | Max Bitrate | Official Card Requirement | Equivalent Write Speed |
| :--- | :---: | :--- | :---: |
| **XAVC S-I 4K** | `600 Mbps` | SDXC V90 or higher | `75 MB/s` |
| **XAVC S-I HD** | `222 Mbps` | SDXC V90 or higher | `28 MB/s` |
| **XAVC HS 4K** | `280 Mbps` | SDXC V60 or higher | `35 MB/s` |
| **XAVC S 4K** | `280 Mbps` | SDXC V60 or higher | `35 MB/s` |
| **XAVC S HD** | `100 Mbps` | SDHC/SDXC U3 or higher | `12.5 MB/s` |

**S&Q (Slow & Quick Motion) Recording (Elevated Bitrates):**

| File Format | Max Bitrate | Official Card Requirement | Equivalent Write Speed |
| :--- | :---: | :--- | :---: |
| **XAVC S-I 4K** | `600 Mbps` | SDXC V90 or higher | `75 MB/s` |
| **XAVC S-I HD** | `445 Mbps` | SDXC V90 or higher | `56 MB/s` |
| **XAVC S 4K** | `560 Mbps` | SDXC V90 or higher | `70 MB/s` |
| **XAVC HS 4K** | `500 Mbps` | SDXC V90 or higher | `63 MB/s` |
| **XAVC S HD** | `500 Mbps` | SDXC V90 or higher | `63 MB/s` |

*(Conversion: $\text{MB/s} = \text{Mbps} / 8$. Video Speed Class ratings denote minimum sustained write speeds: $\text{V30} = 30\text{ MB/s}\ (240\text{ Mbps})$, $\text{V60} = 60\text{ MB/s}\ (480\text{ Mbps})$, $\text{V90} = 90\text{ MB/s}\ (720\text{ Mbps})$).*

#### Actual Internal Firmware Classification & Thresholds
The firmware does not directly consult Sony's published marketing tables. Instead, it queries six internal rate tables using the tuple `(VQuality, fpsClass, tenBitFlag)` to obtain a `rateClass` (`1..6`), and compares the card's reported speed class rate against a hardcoded threshold. Actual bitrates are retrieved via `mpr::pconv::GetVideoBitrate` (`libmpr.so + 0x27649C`, which looks up table `0x2908B8`):

| Format | Mode / Specification | Actual Bitrate | `rateClass` | Firmware Threshold |
| :--- | :--- | :---: | :---: | :---: |
| **XAVC S-I HD** | 1080p 24/30p | `89 Mbps` | `4` | `600 Mbps` |
| **XAVC S-I HD** | 1080p 50/60p | `111 Mbps` | `4` | `600 Mbps` |
| **XAVC S-I HD** | 1080p 100/120p | `185 Mbps` | `4` | `600 Mbps` |
| **XAVC S-I HD** | 1080p High Bitrate | `222 Mbps` | `4` | `600 Mbps` |
| **XAVC S-I 4K** | 4K 24/30p | `240 Mbps` | `4` | `600 Mbps` |
| **XAVC S-I 4K** | 4K 50/60p | `300 Mbps` | `4` | `600 Mbps` |
| **XAVC S-I 4K** | 4K 100/120p | `500 Mbps` | `4` | `600 Mbps` |
| **XAVC S-I 4K** | 4K High Bitrate | `600 Mbps` | `4` | `600 Mbps` |
| **XAVC HS 4K** | Lowest Tier | `30 Mbps` | `1` | `80 Mbps` |
| **XAVC HS 4K** | Mid Tier | `100–200 Mbps` | `2` | `120 Mbps` |
| **XAVC HS 4K** | High Tier | `280 Mbps` | `3` | `400 Mbps` |

Inside `0x0E3F0C`, the six `rateClass` thresholds are expanded as immediate constants (in Mbps):
- `0x50` (`80 Mbps`) / `0x78` (`120 Mbps`) / `0x190` (`400 Mbps`) / `0x258` (`600 Mbps`) / `0x546` (`1350 Mbps`) / `0xA8C` (`2700 Mbps`).
- All 10-bit entries across both Intra tables (`Normal_AVC_Intra_4K` and `Normal_AVC_Intra_FHD`) are assigned to **`rateClass 5`**, which enforces a threshold of **`1350 Mbps` (~`169 MB/s`)**—guaranteeing that only V90 cards (or CFexpress Type A on bodies with dual-format slots) pass.

#### Key Discrepancies Between Official Specs and Firmware Logic
1. **Blanket Intra Class Assignment**: XAVC S-I HD 1080p 30p has an actual bitrate of only `89 Mbps` (~`11.1 MB/s`), and XAVC S-I 4K 24p is `240 Mbps` (`30 MB/s`), both well within the physical sustained write bandwidth (`60–85 MB/s`) of a quality UHS-II / UHS-I SDR104 V30 card. However, Sony assigns the entire XAVC S-I family to `rateClass 4` (`600 Mbps` / `75 MB/s`) or `rateClass 5` (`1350 Mbps` for 10-bit) regardless of the actual frame rate or resolution.
2. **Strict Inequality Boundary (`<`)**: The firmware's comparison is strictly `ok = (threshold < card_rate)`. Even if a card reported exactly `600 Mbps` for a `rateClass 4` mode (`0x258`), `600 < 600` evaluates to `false` and inhibits recording.

---

### 2.3 Locating the Gatekeeper (`RateCheck::GetMediaTransferRateInh`)

Card speed admission is enforced inside the middleware library `/usr/lib/libmpr.so` rather than the UI application layer:

```cpp
// libmpr.so + 0x0E3F0C
int RateCheck::GetMediaTransferRateInh(
    char mediaKey, mpr::movieRecParam param,
    bool& ok, InhBit& inhBit);
```

Across the entire `libmpr.so` binary, there are only **two callers** of this function:
1. `mpr::GetMovieRecStatus` (`0xD6F08`) — Reports media inhibit status upward to the application/UI layer.
2. Recording Main Loop (`0x1092A0`) — Maintains active media slot inhibit flags.

Because there is a single entry point and two call sites with no side channels, patching `RateCheck::GetMediaTransferRateInh` at `0x0E3F0C` cleanly neutralizes all card speed class gates.

---

### 2.4 Internal Dispatch Flow, Format Tables & Fallback Inhibit Logic

At function entry (`0x0E3F0C`), `GetMediaTransferRateInh` first validates the media key:

```text
w4 = mediaKey - 0x41
if (w4 > 0x19) -> return 3, InhBit = 0x400
```

Next, it branches on `param + 0x3C` into either the **S&Q** dispatch path or the **Normal** recording dispatch path. Both dispatchers inspect `param + 0x174` (the File Format Enum) to select one of six format lookup tables:

| Format Enum (`param + 0x174`) | File Format | Internal Lookup Table | Entry Count |
| :---: | :--- | :--- | :---: |
| `0, 2` | XAVC S 4K | `Normal_AVC_Long_4K` | 18 entries |
| `1, 3` | XAVC S HD | `Normal_AVC_Long_FHD` | 16 entries |
| `4` | XAVC HS 8K | `Normal_HEVC_Long_8K` | 8 entries |
| `5, 7` | XAVC HS 4K | `Normal_HEVC_Long_4K` | 20 entries |
| `9` | XAVC S-I 4K | `Normal_AVC_Intra_4K` | 10 entries |
| `10` | XAVC S-I HD | `Normal_AVC_Intra_FHD` | 10 entries |

Each table entry is **12 bytes**:

```c
struct RateTableEntry {
    uint32_t VQuality;      // Matched against *(uint32_t*)(param + 0x178)
    uint32_t fpsClass;      // Matched against GetFrameRateClass(*(param + 0x17C))
    uint8_t  tenBitFlag;    // 10-bit recording flag
    uint8_t  rateClass;     // Resulting speed class requirement (1..6)
    uint16_t padding;
};
```

When a 3-key match (`VQuality`, `fpsClass`, `tenBitFlag`) is found, `rateClass` is translated into a bitrate threshold (in Mbps), an `InhBit` mask, and a reason code:

| `rateClass` | Threshold (Hex / Mbps) | `InhBit` Mask | Reason Code |
| :---: | :---: | :---: | :---: |
| `1` | `0x50` (`80 Mbps`) | `0x800` | `2` |
| `2` | `0x78` (`120 Mbps`) | `0x1000` | `3` |
| `3` | `0x190` (`400 Mbps`) | `0x2000` | `4` |
| `4` | `0x258` (`600 Mbps`) | `0x4000` | `5` |
| `5` | `0x546` (`1350 Mbps`) | `0x8000` | `6` |
| `6` | `0xA8C` (`2700 Mbps`) | `0x8000` | `6` |

The final admission check is a single comparison:

```c
ok = (threshold < measured_card_rate);
```

#### Table Miss Fallback Behavior (Why Custom/Unlisted Frame Rates Also Fail)
If the table dispatcher finds no matching `(VQuality, fpsClass, tenBitFlag)` entry, it returns `0`, which sets `w21 = -1`. The subsequent bounds check `cmp w21, #5` performs an unsigned comparison where `-1` (`0xFFFFFFFF`) is greater than `5`, branching to `0xE4148`:
- Sets `InhBit = 0x400` (Reason Code `1`: unknown tier) and returns `3`.
- For example, `Normal_HEVC_Long_4K` (XAVC HS 4K) only populates `fpsClass` values `0`, `3`, and `4`. Any non-standard frame rate combination in XAVC HS 4K hits this fallback inhibit unless `0x0E3F0C` is patched.

#### V60 / V90 Inhibit Trigger Scope
Inhibit bits `0x4000` (Reason Code `5`) and `0x8000` (Reason Code `6`) can only be generated by `Normal_AVC_Intra_4K` and `Normal_AVC_Intra_FHD`. Both `Normal_HEVC_Long_4K` and `Normal_HEVC_Long_8K` cap out at `rateClass 3` (`InhBit = 0x2000`, Reason Code `4`). Thus, V60/V90 card rejection dialogs in stock firmware are triggered exclusively by XAVC S-I modes (or S&Q high-bitrate equivalents).

---

### 2.5 20-Byte In-Place ARM64 Patch (`libmpr.so + 0x0E3F0C`)

Replacing the first 5 ARM64 instructions (`20 bytes`) at the entry of `RateCheck::GetMediaTransferRateInh` (`libmpr.so + 0x0E3F0C`) forces the function to immediately report `*ok = 1`, `*inhBit = 0`, and return `0`:

**Stock Firmware Instructions (`libmpr.so + 0x0E3F0C`):**
```armasm
0x0E3F0C: sub  sp, sp, #0x280          ; D10A03FF
0x0E3F10: uxtb w0, w0                  ; 53001C00
0x0E3F14: sub  w4, w0, #0x41           ; 51010404
0x0E3F18: stp  x29, x30, [sp, #-0x40]! ; A9BC7BFD
0x0E3F1C: uxtb w4, w4                  ; 53001C84
```

**Patched Instructions (`20 Bytes` In-Place Replacement):**
```armasm
0x0E3F0C: mov  w4, #1                  ; 52800024
0x0E3F10: strb w4, [x2]                ; 39000044   *ok = 1
0x0E3F14: str  wzr, [x3]               ; B900007F   *inhBit = 0
0x0E3F18: mov  w0, #0                  ; 52800000   return 0
0x0E3F1C: ret                          ; D65F03C0
```

- **Zero Structural Footprint**: The patch is an exact 20-byte in-place replacement. File size, section boundaries, relocation tables, and ELF headers remain completely untouched.
- **Complete Inhibit Suppression**: None of the five speed-class inhibit bits (`0x800`, `0x1000`, `0x2000`, `0x4000`, `0x8000`) nor the table-miss bit (`0x400`) can ever be asserted. The upper UI layer receives reason code `0` and never triggers the warning modal.

---

### 2.6 Why MP4 Stream & Container Integrity Remains Intact

The SD card speed check is strictly an admission gatekeeper and does not participate in video encoding or container muxing:
- Target bitrates, GOP structures, frame buffer allocations, and MP4 container atoms (`moov`, `tkhd`, `stco`, `stsz`) are governed independently by `g_videoParamComb` and the hardware encoder pipeline.
- As long as the physical SD card sustains a write throughput higher than the encoded stream bitrate, the `Fsys` filesystem layer continuously flushes the encoding ring buffers to disk, and the MP4 muxer cleanly finalizes the container index when recording stops.

---

### 2.7 Persistent Flash Installation (`/dev/nflasha15`) & WBI Snapshot Interaction

Because RAM patches are lost on power-off, persisting the bypass across cold boots requires patching `/usr/lib/libmpr.so` on the AP NAND partition `/dev/nflasha15` (mounted as `ext2`/`ext4` on `/usr` with `ro,sync` flags at boot; no CP modification is involved).

#### Safe On-Camera Flash Write Sequence
1. Call `statfs("/usr")` to verify the filesystem type and original mount flags, then invoke `mount(..., MS_REMOUNT)` to temporarily switch `/usr` to read-write.
2. Convert the target memory page from file-backed to private prior to disk modification to prevent running processes mapped to `/usr/lib/libmpr.so` from crashing, and record a pre/post SHA-256 journal in `/tmp/jiritsu/` for rollback.
3. Use `pwrite()` to write the 20-byte payload at offset `0x0E3F0C`, followed immediately by `fdatasync()`.
4. Immediately invoke `mount(..., MS_REMOUNT | MS_RDONLY)` to restore read-only protection on `/usr`.
5. Re-read the 20-byte window using `O_DIRECT` (bypassing the Linux PageCache) to verify that the physical NAND flash blocks contain the exact patched bytes.

**Independent Recovery Paths:**
- Rollback requires only writing the original 20 bytes back to `0x0E3F0C`.
- Even if `libmpr.so` were corrupted, USB Mass Storage (MSC) service is provided by an independent binary (`im.elf`) that does not depend on `libmpr.so`, and official Sony firmware updates (`BODYDATA_a6700.DAT`) reflash the entire `/dev/nflasha15` partition.
- On the `appFw.so` side, 6 known baselines (`stock`, `fl23`, `cineei_v3`, `v12`, `bb`, `v14`) are recognized so the patch can be layered directly alongside persistent Cine EI or FL2/FL3 installations.

#### WBI Hibernation Snapshot (`/dev/nflasha5`) Interaction
When the A6700 powers off via the power switch, it saves a Warm Boot Image (`WBI2`) RAM hibernation snapshot to `/dev/nflasha5`. On subsequent power-ons, the Linux kernel resumes directly from the `/dev/nflasha5` snapshot, which still holds the unpatched `/usr/lib/libmpr.so` pages in memory—masking the on-flash modification. To force the camera to load the patched `/usr/lib/libmpr.so` from `/dev/nflasha15`, the `WBI2` header on `/dev/nflasha5` must be cleared (`wbiclear`) followed by a physical battery pull. (Cameras that have already persisted Cine EI have already executed `wbiclear` and only require a battery pull after writing `libmpr.so`).

---

### 2.8 Direct I/O Card Benchmarking & Operational Boundaries

- **Direct I/O Measurement vs. Card Labels**: Always evaluate an SD card's suitability by measuring its sustained sequential write speed using **Direct I/O** (bypassing OS page caches), rather than relying on the printed V30/V60/V90 badge.
- **Card Reader Bottlenecks**: Note that USB 2.0 card readers cap write speeds at ~`20–23 MB/s` and read speeds at ~`31 MB/s` due to bus protocol overhead. Inside the A6700's native UHS-II / UHS-I SDR104 slot, a high-grade V30 card typically sustains `60–85 MB/s`.
- **Operational Boundaries**:
  - The 20-byte patch disables the speed class check globally across **all** recording formats, not just the currently active mode.
  - **4K 120p XAVC S-I (`500–600 Mbps` / `62.5–75 MB/s`)** exceeds the sustained thermal write floor of most V30 cards and should only be recorded on cards verified to sustain `>80 MB/s` under continuous Direct I/O load.

---

## 3. Pilot Persistent Framework & Flash Modification Risk Analysis

Pilot is an AArch64 / BIONZ XR modular extension framework for Sony ILCE-6700 (FW 2.00, Module ABI v2) that provides runtime read/write access to AP and CP memory, code-region patching (including asynchronous CP writes and UIPC v4 batching), and dynamic SD card module loading (`/pilot/modules.json`).

> [!CAUTION]
> **Why Pilot Persistent Boot-Hook (`appFw.so` + `WBI2`) and CP Flash Patching (`cp-install` / `cpapp-b.bin`) Carry Higher Risk Than Volatile RAM-Only Mods:**
>
> ### 3.1 Persistent AP Boot-Hook (`appFw.so` & `WBI2`) vs. Volatile RAM Patching
> Volatile RAM patches injected over USB/PTP (`libJit.so` / Jiritsu channel) exist solely in volatile DRAM; if a patch causes an exception or UI deadlock, removing the battery for 5 seconds completely wipes DRAM and restores 100% stock camera operation.
> By contrast, `pilot.py flash install` modifies the persistent AP filesystem (`/usr`, `/dev/nflasha15`) and hibernation partition (`/dev/nflasha5`):
> 1. It zeroes out the `WBI2` hibernation snapshot header on `/dev/nflasha5` (backing it up to `/usr/lib/pilot_wbi_hdr.bak`), forcing the camera to perform a full cold boot from `/usr` rather than resuming from a known-good RAM image.
> 2. It modifies `appFw.so` in two `fsync`-committed stages to inject the persistent boot hook and atomically replaces `/usr/lib/pilot.so` via `renameat`.
> 3. Because `appFw.so` is loaded by the core camera application process on every cold boot, any corruption of `appFw.so` or an interrupted flash write (`state: mixed`) directly impacts the AP boot sequence. While Pilot mitigates this via preflight SHA-256 window verification (`preflight-report.json`), fault-injected page-aligned writers (`pilot_ap_flash.so`, $\le 64\text{ KiB}$, no `NEEDED`/`TEXTREL`), and `/pilot/disable` kill-switch files on the SD card, persistent AP modifications inherently carry filesystem-level risk that volatile RAM patches do not.
>
> ### 3.2 Persistent CP Firmware Flashing (`cp-install` / `cpapp-b.bin`) Risks
> Even more critical than AP boot hooks is **CP firmware flashing (`python tools/pilot.py flash cp-install`)**, which permanently modifies the Coprocessor RTOS firmware image **`cpapp-b.bin`** on internal flash to install capabilities such as the **UIPC v4 batch write handler** (`patch/cpdelta.so`):
> 1. **Removing the SD Card Does NOT Bypass a Flashed CP Patch:** Unlike SD card modules (`/pilot/*.so`) which can be bypassed simply by ejecting the SD card or creating `/pilot/disable`, changes written to `cpapp-b.bin` execute directly inside the BIONZ XR coprocessor on every boot regardless of whether an SD card is present. Reversing a CP patch requires a working USB connection to execute `python tools/pilot.py flash cp-restore`.
> 2. **Strict Baseline & Code-Cave Collision Hazard:** The CP firmware image has tight static layout constraints. If a camera has previously been flashed with another third-party project or experimental patch that occupies the same CP code cave or alters `cpapp-b.bin`, flashing over it can corrupt the CP RTOS image and **brick the camera**. For this reason, `cp-check` and `cp-install` enforce a mandatory full-file SHA-256 verification of `cpapp-b.bin` and refuse to write if the image state is `unknown` or does not strictly match the Sony FW 2.00 stock baseline.
> 3. **Power-Loss Hazard During 2-Minute Flash Window:** Flashing and performing full-image readback verification of `cpapp-b.bin` takes up to ~2 minutes. Any power loss, low-battery shutdown, or USB cable disconnection during the `cp-install` write window can leave the coprocessor firmware corrupted.

---

## 4. Pilot Extension Modules Technical Reference

All Pilot extension modules target **Sony ILCE-6700 Firmware 2.00**, export `pilot_module_init(const PilotApi *api)` (ABI v2), reside in `/pilot/` on the SD card, and are registered via `/pilot/modules.json`. Master logs are written to `/pilot/log.txt` and per-module logs to `/pilot/modules/<module_name>/module.log`.

---

### 4.1 `pilot_6k.so`: Standalone 6K (5760×3240 23.976p) Internal Recording

`pilot_6k.so` (v0.1.0) is the standalone 6K internal recording module that replaces the legacy dual-module setup (`pilot_hs6k30_6k_ddrcd_ippp.so` and `pilot_cp_6k_og.so`).

- **Functional Behavior**: Hijacks the **XAVC HS 4K 24p** recording slot and reconfigures the sensor, ISP, and HEVC encoder pipeline to record **5760×3240 at 23.976p** internally to the SD card. The camera's on-screen menu continues to display the stock `4K 24p` label while the recorded MP4 files contain native `5760×3240` 6K video.
- **Installation & Manifest (`/pilot/modules.json`)**:
  1. Copy `pilot_6k.so` to `/pilot/` on the SD card.
  2. Remove legacy `pilot_hs6k30_6k_ddrcd_ippp.so` and `pilot_cp_6k_og.so` entries if upgrading, and add `pilot_6k.so`:
     ```json
     {
       "modules": ["pilot_6k.so"]
     }
     ```
  3. Insert the SD card and perform a full cold reboot (power off $\rightarrow$ remove battery $\ge 5\text{ s}$ $\rightarrow$ reinsert battery $\rightarrow$ power on).
- **Operation & Deactivation**: Select **File Format: XAVC HS 4K** and **Frame Rate: 24p**, then press REC. If `pilot_menu_ui.so` is installed, the module appears as **6K** in the module list and logs to `/pilot/modules/pilot_6k/module.log`. Removing `pilot_6k.so` from `/pilot/modules.json` and performing a cold reboot restores stock 4K HS recording.

---

### 4.2 `pilot_video_modes.so`: Unified Hot-Switchable Video Modes

`pilot_video_modes.so` supersedes standalone `pilot_6k.so` by consolidating four mutually exclusive video pipeline configurations into a single module supporting both **cold and live hot-switching** via the in-camera MenuUI:

| Mode Option | Affected Camera Slot(s) | Output Resolution & Pipeline Behavior |
| :--- | :--- | :--- |
| **Stock** | All slots | 100% factory default Sony FW 2.00 pipeline |
| **2K OpenGate** | HD `24p–60p` slots | Outputs `1920×1280` (3:2 full-sensor aspect ratio OpenGate) |
| **6K 420 (24-50p)** | XAVC HS 4K `24p / 25p / 30p / 50p` slots | Outputs `5760×3240` 6K 4:2:0 internal recording across 24p, 25p, 30p, and 50p |
| **1080p (6K OS)** | HD `24p–60p` slots | Enables full `5952×3348` 6K sensor readout oversampled to `1920×1080` (implements the 133-byte pipeline patch detailed in [Section 1](#1-1080p-60p-6k-oversampling-architecture--implementation)) |

- **Dependencies & Load Order**: Requires **Pilot v0.2.0** and **MenuUI v0.2.0 (`pilot_menu_ui.so`)**. `pilot_menu_ui.so` **must** precede `pilot_video_modes.so` in `/pilot/modules.json` so it can provide the mode switching submenu, busy-wait modal dialog during pipeline reload, and dynamic File Format label overrides in the Sony menu. (Remove `pilot_6k.so`, `pilot_hs6k30_6k_ddrcd_ippp.so`, and `pilot_cp_6k_og.so` from `modules.json` to prevent conflicts).
- **In-Camera Usage & Persistence**: Navigate to **Setup $\rightarrow$ Operation Customize $\rightarrow$ Pilot $\rightarrow$ pilot_video_modes.so** and select the desired **Video Mode**. The module displays a progress toast, hot-reloads the CP/AP video pipeline and menu format strings, and persists the active mode to `/pilot/modules/pilot_video_modes/config.txt` (logging to `/pilot/modules/pilot_video_modes/module.log`).

---

### 4.3 `pilot_desqueeze.so`: Hardware VDF Anamorphic De-Squeeze (Full Ratio & OpenGate)

`pilot_desqueeze.so` activates and extends the dormant **Sony FX3 / FX30 hardware VDF (Video Display Formatter) anamorphic de-squeeze pipeline** embedded inside the ILCE-6700 FW 2.00 CP firmware. It supports **7 anamorphic squeeze factors $\times$ 2 base aspect ratios (`16:9` Standard and `3:2` OpenGate)** with independent enable toggles for **LCD**, **EVF**, and **HDMI** outputs.

#### Menu Configuration (`/pilot/modules/pilot_desqueeze/config.txt`)
Registered via `pilot_menu_ui.so`:
- **De-Squeeze Ratio**: `Off` (default) / `1.33x` / `1.3x` / `1.5x` / `1.6x` / `1.8x` / `2.0x (Crop)` / `2.0x (Full Width)`
- **Base Aspect**: `16:9 (Standard)` (default) / `3:2 (OpenGate)`
- **LCD Screen**: `On` (default) / `Off`
- **Viewfinder (EVF)**: `On` (default) / `Off`
- **External (HDMI)**: `Off` (default) / `On`

#### Anamorphic Ratio & VDF Pixel Rectangle Matrix (Unicorn Emulation Verified)

| Squeeze Ratio | `16:9` Base (`num/den` · Effective Aspect · LCD · EVF) | `3:2 OpenGate` Base (`num/den` · Effective Aspect · LCD · EVF) |
| :---: | :--- | :--- |
| **`1.33x`** | `27/64` (`2.37:1`) · `720×304` · `1024×432` | `1/2` (`2.00:1`) · `720×360` · `1024×512` |
| **`1.3x`** | `45/104` (`2.31:1`) · `720×312` · `1024×444` | `20/39` (`1.95:1`) · `720×368` · `1024×524` |
| **`1.5x`** | `3/8` (`2.67:1`) · `720×272` · `1024×384` | `4/9` (`2.25:1`) · `720×320` · `1024×456` |
| **`1.6x`** | `45/128` (`2.84:1`) · `720×252` · `1024×360` | `5/12` (`2.40:1`) · `720×300` · `1024×428` |
| **`1.8x`** | `5/16` (`3.20:1`) · `720×224` · `1024×320` | `10/27` (`2.70:1`) · `720×268` · `1024×380` |
| **`2.0x (Crop)`** | `mode=2, 3/8` (`2.67:1`, 4:3 crop `1440×1080`) · `720×272` · `1024×384` | `mode=2, 3/8` (`2.67:1`, 4:3 crop `1708×1280`, retains 89% width) · `720×272` · `1024×384` |
| **`2.0x (Full Width)`** | `9/32` (`3.56:1`, uncropped) · `720×204` · `1024×288` | `1/3` (`3.00:1`, uncropped) · `720×240` · `1024×340` |

#### Engineering Safeguards & CP Memory Patch Sites
1. **All-Mode Still Photo Aspect Protection (`0x006BA3B0` & `0x006BA3CA`)**:
   - A 20-byte patch at `0x006BA3B0` hoists the `aspect == 2 || aspect == 5` check ahead of the `mode 2` / `mode 1` branches.
   - A 16-byte patch at `0x006BA3CA` tail-calls stock routine `0x001F6170`.
   - This guarantees that whether the VDF pipeline is running in `mode 1` (standard de-squeeze) or `mode 2` (`2.0x (Crop)`), switching the camera dial to Still Photo mode (`3:2`, `4:3`, or `1:1`) always renders at 100% stock un-squeezed aspect ratios on LCD, EVF, and HDMI.
2. **Direct Single-Step Hot-Switching Across Any Ratio**:
   - Five dynamic constant patch sites in CP memory—`0x6BA3E8`, `0x1F659A`, `0x1F662E`, `0x6BA3E0`, and `0x1F6586`—use instruction opcode skeleton validation (ignoring variable immediate fields during baseline verification). This allows instant single-step hot-switching between any two squeeze ratios or between `16:9` and `3:2 OpenGate` without having to toggle back through `Off`.
3. **Coexistence with `pilot_video_modes.so` & Sleep/Wake Watchdog**:
   - Before disabling de-squeeze, the module inspects `0x00E99E68` so it does not clobber the autofocus box pass-through patch used by an active `2K OpenGate` session in `pilot_video_modes.so`.
   - A **250 ms background watchdog** monitors CP state and automatically reapplies the VDF patches after camera sleep/wake cycles.

---

### 4.4 `pilot_canvas.so`: Native Live View OSD Drawing Engine & Real-Time Scopes

`pilot_canvas.so` provides a native Live View OSD drawing engine built on Sony's internal `ux::gfxeng::Sprite` and `MultiLineTextSprite` hierarchy, paired with a real-time floating waveform/histogram scope widget.

- **Dependencies**: Requires **Pilot v0.2.0** and **MenuUI v0.3.0 (`pilot_menu_ui.so`)** loaded before `pilot_canvas.so`.
- **Direct CP RAM 12-Bit OPD Metering & 10 Hz Scope Rendering**:
  - Reads the **12-bit linear OPD (Optical Detector) metering grid** and real-time white balance gains directly from CP RAM, rendering 5 selectable scope views at **10 Hz** on both LCD and EVF:
    1. **`RGB Parade`**: Side-by-side R / G / B channel waveforms.
    2. **`White Wave` (`LUMA`)**: Luminance waveform with bright peak envelope trace.
    3. **`RGB Wave` (`RGBW`)**: Overlaid R / G / B waveform.
    4. **`RGB Hist`**: `0–100 IRE` 3-channel overlaid RGB histogram.
    5. **`Off`**: Hides the scope overlay.
- **Gamma Curve, White Balance Calibration & Lens Focal Length Header**:
  - Supports switching the waveform transfer function between **`Rec.709`** and **`S-Log3`**, plus **`WB Calib`** (`Off` / `Auto` real-time white balance gain calibration).
  - The scope top bar dynamically displays the active gamma curve and current lens focal length (in mm).
  - *(Note: False Color is currently an experimental feature under validation and is disabled in the stable release build).*
- **Touchscreen & Hardware `DISP` Key Interaction**:
  - **Single Tap** on the scope panel cycles through the active waveform/histogram modes.
  - **Long-Press & Drag** freely repositions the floating scope anywhere on the screen, automatically persisting coordinates to `/pilot/modules/pilot_canvas/layout.cfg`.
  - **Hardware `DISP` Button**: Pressing `DISP` in Live View cycles cleanly into and out of a dedicated Pilot virtual display page positioned immediately after the stock *"No Disp. Info"* page.
- **Exported C Drawing & Multi-Slot Text API (`pilot_canvas.h`)**:
  - Exports batched rectangle, polyline, grid, and 5×7 OSD bitmap font drawing primitives backed by native `ux::gfxeng::Sprite` objects, as well as a non-colliding multi-slot `MultiLineTextSprite` text rendering interface (`pilot_canvas_text_set`) for other Pilot modules to consume.

