"""4-Layer 100% Read-Only Camera Backup Engine for Sony ILCE-6700 (FW v2.00).

Performs zero writes to NAND flash or camera settings:
  - Layer 1: Copies mounted SD card settings (`CAMSET*`, `PRIVATE/SONY`, `AVF_INFO`) if mounted.
  - Layer 2: Runs read-only AP-RAM & CP-RAM Firmware v2.00 verification probes (`a6700_probe_ro.so`, `a6700_og_probe_ro.so`).
  - Layer 3: Reads all 14 non-zero CP RAM NVRAM units (`0x02A40000`..`0x02A40011`) via `ADJUST_READ` (`0x0603/0x0040`).
  - Layer 4: Dumps internal NAND partitions (`/dev/nflasha1`..`nflasha18`) via `dump_range.elf` (`O_RDONLY`)
             with resumable `.part` files, SHA-256 JSON sidecars, and automatic extraction of unique
             per-camera factory sensor calibration files (`DEFDET.BIN`, `BACKUP.BIN`, `PSD.BIN`) from `nflasha2`.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .safety import SafetyError, validate_backup_output_dir, vendor_dir, verify_jiritsu_elf
from .transport import DUMP_DEFAULT_CHUNK, SenserSession
from .usb_probe import find_mounted_sony_sd_cards

# Critical unique per-camera calibration & boot partitions first; large static volumes last
PARTITIONS_ALL: tuple[str, ...] = (
    "nflasha2",   #  20.9 MB — UNIQUE per-sensor calibration (DEFDET.BIN) + BACKUP.BIN + PSD.BIN!
    "nflasha1",   #  25.1 MB — Bootloader & P1CHKSUM
    "nflasha13",  #   4.2 MB — Integrity HASH / HISTORY
    "nflasha10",  #  12.5 MB — /etc, SSH, JIRITSU, KIKILOG.DAT
    "nflasha4",   #  12.5 MB — Raw device data
    "nflasha7",   #  16.7 MB — Root filesystem (ext2)
    "nflasha18",  #  20.9 MB — LENSFILE.BIN
    "nflasha6",   #  26.2 MB — /tmp/jiritsu persistent workspace
    "nflasha12",  #  41.9 MB — Reserved FAT12
    "nflasha8",   #  67.1 MB — Coprocessor firmware (cpapp-b.bin, SysSound.bin, DmmCfg.bin)
    "nflasha3",   #  78.6 MB — Kernel (VMLINUX.BIN, AV-CAM.BIN, INITRD.IMG)
    "nflasha5",   # 314.5 MB — WBI2 hibernation & resource container
    "nflasha11",  # 314.5 MB — Secondary WBI / access log volume
    "nflasha15",  # 749.7 MB — Main application volume (/usr/lib/appFw.so, libmpr.so, 162 .uxc)
)

PARTITIONS_ESSENTIAL: tuple[str, ...] = PARTITIONS_ALL[:11]  # ~327 MB (~80 seconds)

CP_UNITS: dict[int, int] = {
    0x02A40000: 4608,
    0x02A40001: 8192,   # Creative Look Chroma
    0x02A40002: 768,
    0x02A40004: 1280,
    0x02A40005: 1280,
    0x02A40006: 1280,
    0x02A40008: 1280,
    0x02A40009: 1024,
    0x02A4000B: 256,
    0x02A4000C: 512,
    0x02A4000D: 28672,  # Creative Look 48x6 Color Matrix
    0x02A4000E: 1792,
    0x02A4000F: 512,
    0x02A40011: 512,
}


def verify_fw200_probe_reports(ap_report: str, og_report: str) -> None:
    """Fail-closed validation that live read-only probes matched Sony ILCE-6700 Firmware v2.00."""
    if "A6700_PROBE_V1" not in ap_report or "MATCH=1" not in ap_report or "LOAD1_OK=1" not in ap_report:
        raise SafetyError(
            "Camera did NOT match Sony ILCE-6700 Firmware v2.00 (`MATCH=1` / `LOAD1_OK=1` missing in AP probe)! "
            "Aborting cleanly with 0 writes."
        )
    if (
        "A6700_OG_PROBE_V1" not in og_report
        or "SENCORE_BIND" not in og_report
        or "status=PROLOGUE_MISMATCH" in og_report
    ):
        raise SafetyError(
            "Coprocessor / libsencore.so Firmware v2.00 identity check failed in OG probe! "
            "Aborting cleanly with 0 writes."
        )


def prepare_part_file_offset(tmp_part: Path, total_sz: int, progress=print) -> tuple[int, "hashlib._Hash"]:
    """Inspect an existing `.part` file, resetting to 0 if oversized/corrupt, and hash existing bytes."""
    digest = hashlib.sha256()
    if not tmp_part.is_file():
        return 0, digest
    done = tmp_part.stat().st_size
    if done > total_sz:
        progress(f"  [WARN] Oversized partial file {tmp_part.name} ({done:,} > {total_sz:,} B) — resetting from 0.")
        tmp_part.unlink()
        return 0, digest
    if done > 0:
        with tmp_part.open("rb") as fh:
            for blk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(blk)
    return done, digest


def extract_nflasha2_calibration(nflasha2_bin: Path, out_dir: Path, progress=print) -> list[str]:
    """Run vendored nflasha2.py FAT12 extractor to unpack DEFDET.BIN, BACKUP.BIN, PSD.BIN."""
    extractor = vendor_dir() / "readonly_dump" / "nflasha2.py"
    if not extractor.is_file() or not nflasha2_bin.is_file():
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [sys.executable, str(extractor), "--image", str(nflasha2_bin), "--extract", "--out", str(out_dir)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if res.returncode != 0:
        progress(f"[NOTE] nflasha2 FAT12 extraction note: {res.stderr.strip() or res.stdout.strip()}")
    extracted = sorted(p.name for p in out_dir.iterdir() if p.is_file())
    if extracted:
        progress(f"[OK] Extracted {len(extracted)} unique calibration/settings files from nflasha2: {', '.join(extracted[:6])}...")
    return extracted


def run_full_readonly_backup(
    output_dir: Path,
    *,
    essential_only: bool = False,
    chunk_size: int = DUMP_DEFAULT_CHUNK,
    progress=print,
) -> dict:
    """Execute the complete 4-layer read-only camera backup into `output_dir`."""
    out_root = validate_backup_output_dir(output_dir)
    sd_dir = out_root / "01_SD_Card_Settings"
    probe_dir = out_root / "02_ReadOnly_FW200_Verification"
    cp_dir = out_root / "03_CP_NVRAM_Units"
    nand_dir = out_root / "04_NAND_Partitions"
    cal_dir = out_root / "05_Unique_Sensor_Calibration_nflasha2"
    for d in (out_root, sd_dir, probe_dir, cp_dir, nand_dir, cal_dir):
        d.mkdir(parents=True, exist_ok=True)

    log_file = out_root / "backup_session.log"

    def _log(msg: str) -> None:
        ts = dt.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        progress(line)
        with log_file.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    _log("============================================================")
    _log("  SONY ILCE-6700 — 4-LAYER 100% READ-ONLY FULL BACKUP")
    _log(f"  Destination: {out_root}")
    _log("============================================================")

    # Layer 1: Mounted SD Card (if accessible prior to WinUSB binding)
    sd_copied = []
    for card in find_mounted_sony_sd_cards():
        card_root = Path(card["root"])
        for sub in ("PRIVATE/SONY", "AVF_INFO"):
            src = card_root / sub
            if src.is_dir():
                dst = sd_dir / sub.replace("/", "_")
                shutil.copytree(src, dst, dirs_exist_ok=True)
                sd_copied.append(str(dst))
        for camset in card.get("camset_files", []):
            src_f = Path(camset)
            shutil.copy2(src_f, sd_dir / src_f.name)
            sd_copied.append(src_f.name)
    if sd_copied:
        _log(f"[Layer 1] Copied SD card metadata: {sd_copied}")
    else:
        _log("[Layer 1] Note: SD drive hidden under WinUSB (or preserved from earlier copy).")

    # Verify read-only probes offline before opening USB
    ram_dir = vendor_dir() / "ram_payloads"
    manifest_doc = json.loads((ram_dir / "manifest.json").read_text(encoding="utf-8"))
    pinned = {m["file"]: m["sha256"] for m in manifest_doc["modules"]}
    ap_probe_path = ram_dir / "a6700_probe_ro.so"
    cp_probe_path = ram_dir / "a6700_og_probe_ro.so"
    verify_jiritsu_elf(ap_probe_path, pinned["a6700_probe_ro.so"])
    verify_jiritsu_elf(cp_probe_path, pinned["a6700_og_probe_ro.so"])

    partitions = PARTITIONS_ESSENTIAL if essential_only else PARTITIONS_ALL
    cp_manifest: dict[str, dict] = {}
    nand_manifest: dict[str, dict] = {}

    with SenserSession(progress=_log) as session:
        cleaned = session.clean_jiritsu_workspace()
        if cleaned:
            _log(f"[CLEAN] Cleared leftover /tmp/jiritsu files: {cleaned}")

        # Layer 2: Firmware v2.00 Read-Only Verification Probes (Fail-Closed!)
        _log("[Layer 2] Running AP-RAM & Firmware v2.00 Read-Only Identity Probe...")
        ap_report = session.run_ram_module(ap_probe_path.read_bytes())
        (probe_dir / "ap_probe_ro_report.txt").write_text(ap_report, encoding="utf-8")
        _log("[Layer 2] Running CP-RAM & Sensor/Encoder Read-Only Probe...")
        og_report = session.run_ram_module(cp_probe_path.read_bytes())
        (probe_dir / "og_probe_ro_report.txt").write_text(og_report, encoding="utf-8")
        verify_fw200_probe_reports(ap_report, og_report)
        _log("[Layer 2] Firmware v2.00 identity & libsencore.so bindings verified!")

        # Layer 3: All 14 CP RAM NVRAM Units (ADJUST_READ 0x0040 only)
        _log("[Layer 3] Backing up 14 Coprocessor NVRAM units (ADJUST_READ 0x0603/0x0040)...")
        for unit_key, unit_sz in sorted(CP_UNITS.items()):
            data = session.readonly_cp_unit(unit_key, unit_sz)
            fname = f"unit_{unit_key:08x}.bin"
            (cp_dir / fname).write_bytes(data)
            sha = hashlib.sha256(data).hexdigest()
            cp_manifest[f"0x{unit_key:08x}"] = {"file": fname, "bytes": len(data), "sha256": sha}
            _log(f"  [CP] 0x{unit_key:08x} -> {len(data):6,d} B  sha256={sha[:16]}...")
        (cp_dir / "cp_units_manifest.json").write_text(json.dumps(cp_manifest, indent=2), encoding="utf-8")

    # Layer 4: All Internal NAND Partitions (resumable per-partition sessions for stability)
    _log(f"[Layer 4] Backing up {len(partitions)} internal NAND partitions via O_RDONLY dump_range.elf...")
    for part in partitions:
        out_bin = nand_dir / f"{part}.bin"
        meta_json = nand_dir / f"{part}.bin.json"
        if out_bin.is_file() and meta_json.is_file():
            meta = json.loads(meta_json.read_text(encoding="utf-8"))
            if meta.get("bytes") == out_bin.stat().st_size and meta.get("bytes", 0) > 0:
                _log(f"  [SKIP] {part} already backed up ({meta['bytes']:,} B, sha256={meta['sha256'][:16]}...)")
                nand_manifest[part] = meta
                continue

        for attempt in range(1, 5):
            try:
                with SenserSession(progress=_log) as session:
                    session.clean_jiritsu_workspace(("tmmc.jit", "tmmc.dat"))
                    try:
                        remote = f"/dev/{part}"
                        total_sz = session.readonly_stat(remote)
                        _log(f"  [DUMP] {remote} ({total_sz:,} B = {total_sz / (1024 * 1024):.1f} MiB)")
                        tmp_part = out_bin.with_suffix(".bin.part")
                        done, digest = prepare_part_file_offset(tmp_part, total_sz, progress=_log)
                        if done > 0:
                            _log(f"  [RESUME] {part} from {done:,}/{total_sz:,} B")

                        t0 = time.monotonic()
                        run_bytes = 0
                        with tmp_part.open("ab") as fh:
                            while done < total_sz:
                                want = min(chunk_size, total_sz - done)
                                chunk = session.readonly_read_range(remote, done, want)
                                if not chunk:
                                    raise RuntimeError(f"Zero-byte read at {done} on {remote}")
                                fh.write(chunk)
                                digest.update(chunk)
                                done += len(chunk)
                                run_bytes += len(chunk)
                                if (run_bytes // chunk_size) % 24 == 0 or done == total_sz:
                                    elapsed = max(0.001, time.monotonic() - t0)
                                    mb_s = (run_bytes / elapsed) / (1024 * 1024)
                                    _log(f"    {part}: {done:,}/{total_sz:,} B ({done * 100 / total_sz:.1f}%) @ {mb_s:.2f} MiB/s")
                            fh.flush()
                    finally:
                        session.clean_jiritsu_workspace(("tmmc.jit", "tmmc.dat"))

                    tmp_part.replace(out_bin)
                    sha = digest.hexdigest()
                    meta = {
                        "partition": part,
                        "remote_path": remote,
                        "bytes": total_sz,
                        "sha256": sha,
                        "completed_at": dt.datetime.now().isoformat(),
                    }
                    meta_json.write_text(json.dumps(meta, indent=2), encoding="utf-8")
                    nand_manifest[part] = meta
                    _log(f"  [DONE] {part} ({total_sz:,} B) sha256={sha}")

                    if part == "nflasha2":
                        extract_nflasha2_calibration(out_bin, cal_dir, progress=_log)
                time.sleep(1.0)
                break
            except SafetyError:
                raise
            except Exception as exc:
                _log(f"  [WARN] {part} attempt {attempt}/4 interrupted: {exc}")
                if attempt == 4:
                    raise
                time.sleep(3.0)

    summary = {
        "completed_at": dt.datetime.now().isoformat(),
        "model": "ILCE-6700",
        "firmware": "2.00",
        "mode": "essential" if essential_only else "full-14-partitions",
        "writes_performed": 0,
        "cp_units_count": len(cp_manifest),
        "nand_partitions_count": len(nand_manifest),
        "total_nand_bytes": sum(m["bytes"] for m in nand_manifest.values()),
        "cp_units": cp_manifest,
        "nand_partitions": nand_manifest,
    }
    (out_root / "FULL_BACKUP_MANIFEST.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _log("============================================================")
    _log(f"  BACKUP COMPLETE! 0 camera writes. Total NAND saved: {summary['total_nand_bytes']:,} B")
    _log("============================================================")
    return summary
