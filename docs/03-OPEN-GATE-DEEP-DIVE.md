# 03 — Open Gate 3:2 Deep Dive (`3840 × 2560` vs. `5.76K`)

<p align="center">
  <img src="../assets/diagrams/a6700_sensor_windows.png" width="880" alt="Sony ILCE-6700 Sensor Windows">
</p>

## 1. What Stock Sony Firmware Leaves on the Table
The Sony α6700 uses a `6192 × 4128` (`25.6 MP`, native **3:2** aspect ratio) BSI APS-C CMOS sensor (IMX571 / IMX684 family, shared with the FX30).
- In **Stills**, you get the full 3:2 height (`6192 × 4128`).
- In **Stock 4K Video**, Sony crops top and bottom to a 16:9 slice (`5952 × 3348` starting at row `406`), throwing away **620 vertical sensor lines (`~18.5%` vertical height)**!

**Open Gate 3:2** unlocks the taller 3:2 sensor area in video mode and encodes **`3840 × 2560` (`10-bit 4:2:2`)** directly to your SD card across **XAVC HS 4K (HEVC)**, **XAVC S 4K (H.264)**, and **XAVC S-I 4K (All-Intra)** at `23.98p` (NTSC) or `25p` (PAL):
- Shoot **one single 3:2 master** and reframe both **16:9 horizontal (`3840 × 2160`)** and **9:16 vertical (`1440 × 2560`)** in post without sacrificing vertical headroom.
- Ideal for **anamorphic lenses** (`1.33x`, `1.5x`, `1.6x`, `2.0x`).
- Because the α6700's physical rear LCD panel is **natively 3:2 (`panel type 3`)**, patching the display fit height (`404 → 480`) fills the entire rear touchscreen edge-to-edge with zero black bars and aligned autofocus tracking boxes! *(The EVF is natively `4:3` `panel type 2`, so it letterboxes cleanly).*

---

## 2. Three Critical Engineering Findings Uncovered Across the Ecosystem

### Finding #1: Why `L19` Crashes While `M19` / `v6.1` Is 100% Stable
Independent hardware testing in `RebornTGW/Sony-Open-Gate-Lab` (`RESEARCH.md`) discovered a crucial difference between the two encoder patch designs in `ArcaneLantern/a6700-open-gate-test`:

| Encoder Table Design | Touched Spans | Real Hardware Behavior on ILCE-6700 (FW 2.00) |
|---|---|---|
| **`L19` (`ogfile2560_hs_s`, high-speed only)** | 107 spans | **Triggers a kernel reboot** when switching the dial from `STILL → MOVIE`! (RAM clears cleanly back to stock after reboot). |
| **`M19` (`ogfile2560_full`) / `Mehanna98 v6.1`** | 483 spans (`av-cam.bin` + `libmpr.so` + `+0x90` AVC/S-I profile height offsets) | **100% stable.** Records clean `3840 × 2560` 10-bit 4:2:2 S-Log3 clips across XAVC HS, XAVC S, and XAVC S-I while leaving **4K 50p/60p untouched at stock 16:9** so switching to 60p never overflows encoder memory! |

`sony-a6700-open-suite` ships the verified **`v6.1` (`a6700_og_ram.so`)** implementation so XAVC HS, XAVC S, and XAVC S-I all work cleanly while 4K 50p/60p stays safe.

### Finding #2: Exact Square-Pixel `3:2` (`5952 × 3968`) vs. Contributed `5952 × 3876`
- **Contributed Window (`5952 × 3876`, row `214`):** Aspect ratio is `5952 / 3876 = 1.5356:1`, stored inside a `3840 × 2560` (`1.500:1`) frame. That makes circles **2.37% too tall** unless you set vertical Y-scale to **`97.7%`** in DaVinci Resolve (or pass `--fix-977` to `a6700-suite post`).
- **Exact `3:2` Window (`5952 × 3968`, active rows `76..4044`, `S2 = 70`):** `5952 / 3968 = 1.5000:1` exact! Uses vertical sampling ratio `27 / 32` (`3968 × 27 / 32 = 3348.0`), fits comfortably inside the raw `dmmwb` buffer (`3,976` stage rows × `6,016` stride = `23,919,616 B`, preserving all 7 of 7 `key 0x57f` RAW buffers inside the `71 MiB` pool with `+2.57 MiB` spare!), and delivers **1:1 square pixels** out of camera with synced **`18.76 ms` Gyroflow** rolling-shutter readout metadata!

### Finding #3: The `5.76K` (`5760 × 3840`) Upscale Truth on ILCE-6700
On the full-frame **Sony A7 IV**, `5.7K` Open Gate delivers noticeably higher spatial detail than 4K. **However**, as proven in `ArcaneLantern/a6700-open-gate-test/PORT_NOTES.md`, on the **Sony a6700**, the ISP's first-stage scaler outputs **`4336 × 2438`** in *both* the 4K and 5.76K Open Gate configurations—meaning `5760 × 3840` on the a6700 is simply that `4336 × 2438` intermediate image upscaled!
- Therefore, **`4K Open Gate (3840 × 2560)` captures 100% of the real optical detail** on the a6700, uses far less SD card bandwidth, and avoids the in-camera playback freeze associated with 5.76K!

---

## 3. Operational Checklist When Shooting Open Gate

1. **Always Cold Boot on PHOTO/STILLS Before Injecting:**
   Sony's coprocessor partitions the raw video memory pool (`key 0x57f`) the first time you enter Movie mode after powering on. If you already switched to Movie mode, `a6700_og_ram.so` safely refuses (`dmm_57f_already_divided`) with `0` writes. Pull the battery for 10s, set the dial to **Photo**, turn ON, run `a6700-suite ram --profile opengate-shutter`, unplug USB, and *then* switch to **Movie**.
2. **Keep Open Gate Alive All Shoot Day:**
   Set **`MENU → Setup → Power Setting Option → Power Save Start Time → Off`** (or `30 Min`) and power via USB-C PD power bank if shooting all day.
3. **In-Camera Playback Note:**
   Sony's built-in camera player expects `3840 × 2160` 16:9 clips and displays *"Unable to display"* on `3840 × 2560` files—your `.MP4` files in `PRIVATE/M4ROOT/CLIP/` are completely healthy and open natively in **Gyroflow**, **DaVinci Resolve**, **Premiere Pro**, **Final Cut Pro**, and **VLC**!
