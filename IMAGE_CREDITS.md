# Image & Diagram Credits

All images and diagrams in `assets/` are either generated originally by `sony-a6700-open-suite` (`tools/generate_visuals.py`) or reproduced from compatible MIT / GPL-3.0 upstream repositories with full attribution:

| File | Source & Author | License | Description |
|---|---|---|---|
| `assets/diagrams/a6700_sensor_windows.png` | `sony-a6700-open-suite` (`Matheus Godoi`) | GPL-3.0-only | Pixel-accurate `6192 × 4128` IMX571/684 sensor readout diagram comparing Stock 4K 16:9, Stock 1080p60 3×3 skipped, Contributed Open Gate, and True 3:2 Open Gate. |
| `assets/diagrams/bionz_xr_safety_tiers.png` | `sony-a6700-open-suite` (`Matheus Godoi`) | GPL-3.0-only | Visual architecture chart comparing Tier 1 (100% RAM-Only COW), Tier 2 (Sparse NAND Flags), and Tier 3 (Boot-Hook Frameworks) + 4-Layer Backup Protocol. |
| `assets/screenshots/suite_hud_opengate_waveform.png` | `sony-a6700-open-suite` (`Matheus Godoi`) | GPL-3.0-only | Rendered Open Gate 3:2 + 16:9 + 9:16 multi-aspect framing HUD with S-Log3 94-IRE clip waveform. |
| `assets/screenshots/suite_cli_walkthrough.png` | `sony-a6700-open-suite` (`Matheus Godoi`) | GPL-3.0-only | Terminal walkthrough card showing `doctor`, 4-layer read-only backup, and 1-plug `opengate-shutter` RAM session. |
| `assets/screenshots/gyroflow_3x2_opengate_proof.jpg` | [Mehanna98/sony-a6700-open-gate](https://github.com/Mehanna98/sony-a6700-open-gate) | GPL-3.0 | Live Sony ILCE-6700 `3840 × 2560` (3:2) Open Gate clip loaded in Gyroflow with synced `18.76 ms` IBIS/gyro metadata. |
| `assets/screenshots/1080p_6k_oversample_vs_stock_vs_4k.png` | [Himpq/FireHydrant](https://github.com/Himpq/FireHydrant) | MIT | Side-by-side detail comparison of Stock 1080p60 (3×3 line-skipped) vs. 6K-Oversampled 1080p60 vs. Native 4K on ILCE-6700. |
| `assets/screenshots/anamorphic_desqueeze_liveview.png` | [Himpq/Pilot](https://github.com/Himpq/Pilot) (`modules/desqueeze`) | MIT | Hardware VDF anamorphic de-squeeze active in ILCE-6700 Live View. |
| `assets/screenshots/liveview_luma_waveform.png` | [Himpq/Pilot](https://github.com/Himpq/Pilot) (`modules/pilot_canvas`) | MIT | Real-time 10 Hz Luma Waveform rendered over ILCE-6700 Live View. |
| `assets/screenshots/liveview_focal_length_hud.png` | [Himpq/Pilot](https://github.com/Himpq/Pilot) (`modules/pilot_canvas`) | MIT | Real-time zoom focal length (`mm`) and gamma status widget in ILCE-6700 Live View. |
| `assets/diagrams/shutter_curtain_explained.svg` | [Dant5/ShutterUnlock-a6700](https://github.com/Dant5/ShutterUnlock-a6700) | GPL-3.0-only | Vector diagram illustrating open vs. closed mechanical anti-dust shutter curtain on power-off. |
| `assets/screenshots/shutter6700_english_precheck.png` | [Dant5/ShutterUnlock-a6700](https://github.com/Dant5/ShutterUnlock-a6700) | GPL-3.0-only | Offline preview screenshot of the 5-stage precheck UI for persistent 30-byte Shutter Unlock. |
