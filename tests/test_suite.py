"""Offline unit & safety regression test suite for `sony-a6700-open-suite`.

Runs with zero camera hardware connected and verifies:
  1. Zero flash-writer binaries exist anywhere in `vendor/`.
  2. All 11 RAM-only `.so` payloads pass ELF64/AArch64/SHA-256/zero-flash-path checks.
  3. `dump_range.elf` (`O_RDONLY`) and pinned `Sony-PMCA-RE` match exact SHA-256 & ELF64 checks.
  4. Incompatible BIONZ X PIDs (`A6400`, `A6600`, `A6100`, `A7III`, `A7C`) are hard-blocked.
  5. Tampered or flash-path-injected ELF binaries are rejected by `verify_jiritsu_elf`.
  6. Fail-closed FW v2.00 probe validation (`MATCH=0` / `PROLOGUE_MISMATCH`), `.part` overflow reset,
     and repo-inside backup path rejection (`validate_backup_output_dir`) work deterministically.
  7. FFmpeg Open Gate deliverable crop math (`3:2`, `16:9`, `9:16`, `97.7%` fix, custom `5952x3876`) produces even dimensions.
  8. Open Gate Framing HUD, image/`.ARW` folder loader, and 94-IRE S-Log3 Luma Waveform math work deterministically.
  9. CLI `doctor --json`, `status --json`, and `ram --dry-run` execute cleanly end-to-end.
"""
from __future__ import annotations

import json
from pathlib import Path
import cv2
import numpy as np
import pytest

from a6700_suite.backup import prepare_part_file_offset, verify_fw200_probe_reports
from a6700_suite.cli import main as cli_main
from a6700_suite.hud import (
    center_crop_box,
    compute_luma_waveform,
    generate_synthetic_3x2_scene,
    list_folder_frames,
    load_image_or_raw_bgr,
)
from a6700_suite.post import build_multi_aspect_command, compute_deliverable_crops
from a6700_suite.ram_runner import COMBO_PROFILES, MODULES
from a6700_suite.safety import (
    BIONZ_X_BLOCKED_PIDS,
    SafetyError,
    check_no_blocked_bionz_x,
    repo_root,
    validate_backup_output_dir,
    vendor_dir,
    verify_all_ram_payloads,
    verify_jiritsu_elf,
    verify_pmca_pin,
    verify_readonly_dump_elf,
    verify_repo_zero_flash_tree,
)


def test_zero_flash_binaries_in_vendor_tree():
    assert verify_repo_zero_flash_tree() == []


def test_all_11_ram_payloads_pass_cryptographic_and_elf_checks():
    verified = verify_all_ram_payloads()
    assert len(verified) == 11
    for item in verified:
        assert 0 < item["bytes"] < 65536
        assert item["dt_needed"] == 0


def test_readonly_dump_elf_and_pmca_pins():
    elf_bytes, info = verify_readonly_dump_elf()
    assert len(elf_bytes) == 18528
    assert info["bytes"] == 18528
    assert info["dt_needed"] == 0
    commit = verify_pmca_pin()
    assert commit == "a82f5baaa8e9c3d9f28f94699e860fb2e48cc8e0"


def test_bionz_x_pids_are_blocked():
    check_no_blocked_bionz_x([0x0E76, 0x0336, 0x096F])
    for bad_pid in BIONZ_X_BLOCKED_PIDS:
        with pytest.raises(SafetyError, match="BIONZ X"):
            check_no_blocked_bionz_x([0x0E76, bad_pid])


def test_tampered_or_flash_touching_elf_is_rejected(tmp_path: Path):
    good = (vendor_dir() / "ram_payloads" / "a6700_shutter_ram.so").read_bytes()
    p1 = tmp_path / "tampered.so"
    p1.write_bytes(good)
    with pytest.raises(SafetyError, match="SHA-256 mismatch"):
        verify_jiritsu_elf(p1, expected_sha256="0" * 64)

    p2 = tmp_path / "evil_flash.so"
    p2.write_bytes(good[:-16] + b"/dev/nflasha15\x00\x00")
    with pytest.raises(SafetyError, match="forbidden flash path"):
        verify_jiritsu_elf(p2)


def test_backup_probe_validation_is_fail_closed():
    valid_ap = "A6700_PROBE_V1\nAPPFW_SIZE=123 MATCH=1\nLOAD_BASE=0x7f0000 LOAD1_OK=1\nSUMMARY STATUS=READY\n"
    valid_og = "A6700_OG_PROBE_V1\nSENCORE_BIND alloc=0x1 free=0x2 dma=0x3 status=OK\nSUMMARY STATUS=READY\n"
    verify_fw200_probe_reports(valid_ap, valid_og)

    # Wrong firmware (`MATCH=0`, `STATUS=MISMATCH`, no `"ABORT"` string!) MUST raise SafetyError
    bad_ap = "A6700_PROBE_V1\nAPPFW_SIZE=999 MATCH=0\nLOAD_BASE=0x0 LOAD1_OK=0\nSUMMARY checked=0 mismatches=1 STATUS=MISMATCH\n"
    with pytest.raises(SafetyError, match="Firmware v2.00"):
        verify_fw200_probe_reports(bad_ap, valid_og)

    bad_og = "A6700_OG_PROBE_V1\nSENCORE_BIND alloc=0x1 free=0x2 dma=0x3 status=PROLOGUE_MISMATCH\n"
    with pytest.raises(SafetyError, match="libsencore.so"):
        verify_fw200_probe_reports(valid_ap, bad_og)


def test_backup_output_dir_guard_and_part_overflow_reset(tmp_path: Path):
    # Repo-inside backup folder must be rejected
    with pytest.raises(SafetyError, match="inside the repository"):
        validate_backup_output_dir(repo_root() / "my_accidentally_inside_backup")

    # External folder is accepted
    ext_dir = validate_backup_output_dir(tmp_path / "safe_external_backup")
    assert ext_dir == (tmp_path / "safe_external_backup").resolve()

    # Oversized .part file (> total_sz) is unlinked and reset cleanly to 0
    part_file = tmp_path / "nflasha2.bin.part"
    part_file.write_bytes(b"X" * 2048)
    done, _ = prepare_part_file_offset(part_file, total_sz=1024)
    assert done == 0
    assert not part_file.exists()

    # Valid partial file (<= total_sz) resumes from exact byte count
    part_file.write_bytes(b"ABCD" * 100)
    done2, dig2 = prepare_part_file_offset(part_file, total_sz=1024)
    assert done2 == 400
    assert len(dig2.hexdigest()) == 64


def test_combo_profiles_reference_valid_modules():
    assert "opengate-shutter" in COMBO_PROFILES
    for prof_name, prof in COMBO_PROFILES.items():
        assert len(prof["steps"]) >= 2, prof_name
        for step in prof["steps"]:
            assert step in MODULES


def test_post_deliverable_crop_dimensions_and_custom_size():
    crops_exact = compute_deliverable_crops(3840, 2560, fix_977_stretch=False)
    assert crops_exact["master_3x2"] == (3840, 2560)
    assert crops_exact["horizontal_16x9"] == (3840, 2160)
    assert crops_exact["vertical_9x16"] == (1440, 2560)

    crops_fixed = compute_deliverable_crops(5952, 3876, fix_977_stretch=True)
    for w, h in crops_fixed.values():
        assert w % 2 == 0 and h % 2 == 0

    cmd, outs = build_multi_aspect_command(
        Path("clip.MP4"), Path("out"), width=5952, height=3876, fix_977_stretch=True, prores=True
    )
    assert "scale=5952:3788:flags=lanczos" in " ".join(cmd)
    assert outs["9x16"].suffix == ".mov"


def test_hud_crop_boxes_waveform_and_folder_loader(tmp_path: Path):
    assert center_crop_box(3840, 2560, 3 / 2) == (0, 0, 3840, 2560)
    assert center_crop_box(3840, 2560, 16 / 9) == (0, 200, 3840, 2160)
    assert center_crop_box(3840, 2560, 9 / 16) == (1200, 0, 1440, 2560)

    scene = generate_synthetic_3x2_scene(480, 320)
    wf = compute_luma_waveform(scene, out_w=120, out_h=64)
    assert wf.shape == (64, 120)
    assert wf.dtype == np.uint8
    assert int(wf.max()) == 255

    # Verify image & simulated Sony .ARW embedded-JPEG folder loader + headless --save-frame
    img_path = tmp_path / "DSC00001.JPG"
    cv2.imwrite(str(img_path), scene)
    ok_jpg, jpg_buf = cv2.imencode(".jpg", scene)
    assert ok_jpg
    fake_arw = tmp_path / "DSC00002.ARW"
    fake_arw.write_bytes(b"II*\x00SONY_FAKE_TIFF_HEADER" + bytes(jpg_buf) + b"\x00\x00")

    frames = list_folder_frames(tmp_path)
    assert [f.name for f in frames] == ["DSC00001.JPG", "DSC00002.ARW"]
    arw_bgr = load_image_or_raw_bgr(fake_arw)
    assert arw_bgr.shape == (320, 480, 3)

    out_png = tmp_path / "rendered" / "hud_test.png"
    assert cli_main(["hud", "--source", str(tmp_path), "--save-frame", str(out_png)]) == 0
    assert out_png.is_file()


def test_cli_doctor_status_and_ram_dry_run(capsys):
    rc1 = cli_main(["ram", "--dry-run"])
    assert rc1 == 0
    out1 = capsys.readouterr().out
    assert "Verified 11 freestanding AArch64" in out1

    rc2 = cli_main(["doctor", "--json"])
    assert rc2 == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["zero_flash_tree_verified"] is True
    assert doc["ram_payloads_verified"] == 11

    rc3 = cli_main(["status", "--json"])
    assert rc3 == 0
    st = json.loads(capsys.readouterr().out)
    assert st["suite_version"] == doc["suite_version"]
