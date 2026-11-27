# Coding Standards — `sony-a6700-open-suite`

1. **Deep Modules & Clear Boundaries:**
   - Keep pure verification, geometry math, and protocol framing (`safety.py`, `post.py`, `hud.py`) free of live USB hardware dependencies so they are 100% deterministic and unit-testable offline.
   - Isolate all live USB / SetupAPI / Senser transport interactions inside `usb_probe.py`, `transport.py`, `driver_win.py`, `backup.py`, and `ram_runner.py`.
2. **Fail-Closed Hardware Safety:**
   - Never add a `--force` flag that bypasses firmware SHA-256 verification, ELF structural validation, or BIONZ X PID blocklists.
   - Never swallow exceptions silently on USB write/trigger/cleanup paths; record warnings explicitly and always execute cleanup in `finally` blocks.
   - Never auto-retry an uncertain module trigger (`libJit.so`); surface exact recovery steps to the operator.
3. **Explicit File & Encoding Discipline:**
   - Always specify `encoding="utf-8"` when reading or writing text/JSON files (preventing Windows `cp1252`/`gbk` locale corruption).
   - Always open binary dumps and backups in explicit binary mode (`"rb"` / `"wb"` / `"ab"`).
4. **Naming & Readability:**
   - Use descriptive domain names (`verify_jiritsu_elf`, `BIONZ_X_BLOCKED_PIDS`, `extract_nflasha2_calibration`, `COMBO_PROFILES`) rather than cryptic abbreviations.
   - Keep CLI output and user-facing diagnostics 100% in clear, actionable English.
5. **Licensing & Provenance Hygiene:**
   - Retain all upstream copyright headers and license texts in `vendor/` and `THIRD_PARTY_NOTICES.md`.
   - Never embed proprietary Sony firmware binaries; include only clean-room host scripts and freestanding C source + matching `<64 KiB` open-source payloads.
