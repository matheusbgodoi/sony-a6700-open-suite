"""Pure offline cryptographic, ELF64, and USB PID safety guards.

Every check in this module is deterministic and free of live USB hardware calls,
so all guardrails can be unit-tested offline before touching a camera.
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

SONY_VID = 0x054C
A6700_PID_POWERED_OFF = 0x096F   # USB Bus-powered charging / post-STOP_SENSER state
A6700_PID_MSC = 0x0E76           # Mass Storage Class (primary entry for Senser)
A6700_PID_MSC_ALT = 0x047D       # Alternate Mass Storage PID
A6700_PID_MTP = 0x0E77           # Media Transfer Protocol
A6700_PID_PC_REMOTE = 0x0E78     # PC Remote (PTP / SDIO)
A6700_PID_SERVICE = 0x0336       # Sony Senser / Jiritsu Service Mode

# Known BIONZ X bodies that MUST NEVER receive BIONZ XR Senser commands
BIONZ_X_BLOCKED_PIDS: dict[int, str] = {
    0x0C68: "ILCE-6400 (A6400 - BIONZ X)",
    0x0C9F: "ILCE-6600 (A6600 - BIONZ X)",
    0x0C9B: "ILCE-6100 (A6100 - BIONZ X)",
    0x0C34: "ILCE-7M3 (A7 III - BIONZ X)",
    0x0D0A: "ILCE-7C (A7C - BIONZ X)",
}

MAX_JIRITSU_BLOB = 65536

# Byte substrings that must NEVER appear inside a RAM-only Jiritsu .so or dump payload
FORBIDDEN_FLASH_PATHS: tuple[bytes, ...] = (
    b"/dev/nflash",
    b"/cp/cpapp",
    b"/setting/BACKUP",
    b"pilot_ap_flash",
    b"flash_write",
)

# Forbidden flash-writer filenames that must NEVER exist inside this repository
FORBIDDEN_REPO_BINARIES: frozenset[str] = frozenset({
    "writer.elf",
    "flash_write.elf",
    "pilot_ap_flash.so",
    "cpdelta.so",
    "custom-sound-writer.elf",
})


class SafetyError(RuntimeError):
    """Raised whenever a preflight safety invariant fails before any camera write."""


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def vendor_dir() -> Path:
    return repo_root() / "vendor"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_backup_output_dir(output_dir: Path, root: Path | None = None) -> Path:
    """Ensure camera backup destination resolves strictly OUTSIDE the Git repository."""
    resolved_out = Path(output_dir).resolve()
    resolved_repo = (root or repo_root()).resolve()
    if resolved_out == resolved_repo or resolved_repo in resolved_out.parents:
        raise SafetyError(
            f"Backup destination {resolved_out} is inside the repository ({resolved_repo}). "
            f"Choose a private directory outside Git (e.g. D:/Sony_a6700_Backups/run1) so "
            f"sensor calibration (DEFDET.BIN) and NAND dumps can never be committed."
        )
    return resolved_out


def check_no_blocked_bionz_x(present_pids: list[int] | set[int]) -> None:
    """Abort immediately if any known incompatible BIONZ X camera is on the USB bus."""
    for pid in sorted(set(present_pids)):
        if pid in BIONZ_X_BLOCKED_PIDS:
            raise SafetyError(
                f"Blocked incompatible BIONZ X camera detected on USB "
                f"(054C:{pid:04X} = {BIONZ_X_BLOCKED_PIDS[pid]}). "
                f"Disconnect it before running ILCE-6700 BIONZ XR tools."
            )


def verify_repo_zero_flash_tree(root: Path | None = None) -> list[str]:
    """Scan the repository vendor tree to confirm zero flash-writer binaries exist."""
    scan_root = (root or repo_root()) / "vendor"
    if not scan_root.is_dir():
        raise SafetyError(f"Missing vendor directory: {scan_root}")
    found: list[str] = []
    for item in scan_root.rglob("*"):
        if item.is_file() and item.name in FORBIDDEN_REPO_BINARIES:
            found.append(str(item))
    if found:
        raise SafetyError(f"Forbidden flash-writer binary detected in vendor tree: {found}")
    return found


def _parse_elf64_aarch64_dynamic(data: bytes, label: str, *, require_et_dyn: bool = True) -> tuple[int, int, int]:
    """Validate 64-bit little-endian AArch64 ELF headers and return (e_type, dt_init, dt_needed)."""
    if len(data) < 64 or data[:4] != b"\x7fELF":
        raise SafetyError(f"{label}: invalid ELF magic")

    ei_class, ei_data = data[4], data[5]
    if ei_class != 2 or ei_data != 1:
        raise SafetyError(f"{label}: expected 64-bit little-endian ELF")

    e_type, e_machine = struct.unpack_from("<HH", data, 16)
    allowed_types = (3,) if require_et_dyn else (2, 3)
    if e_type not in allowed_types or e_machine != 183:
        raise SafetyError(
            f"{label}: expected ELF type {allowed_types}/EM_AARCH64(183), got type={e_type}/machine={e_machine}"
        )

    e_phoff = struct.unpack_from("<Q", data, 32)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 54)
    pt_dynamic = None
    for idx in range(e_phnum):
        p_type, _, p_off, _, _, p_fsz, _, _ = struct.unpack_from(
            "<IIQQQQQQ", data, e_phoff + idx * e_phentsize
        )
        if p_type == 2:
            pt_dynamic = (p_off, p_fsz)

    dt_init = 0
    dt_needed = 0
    if pt_dynamic is not None:
        dyn_off, dyn_sz = pt_dynamic
        for off in range(dyn_off, dyn_off + dyn_sz, 16):
            tag, val = struct.unpack_from("<qQ", data, off)
            if tag == 0:
                break
            if tag == 12:
                dt_init = val
            elif tag == 1:
                dt_needed += 1
    elif require_et_dyn:
        raise SafetyError(f"{label}: missing PT_DYNAMIC segment")

    return e_type, dt_init, dt_needed


def verify_jiritsu_elf(path: Path, expected_sha256: str | None = None) -> dict:
    """Validate a freestanding AArch64 Jiritsu RAM-only .so payload offline."""
    if not path.is_file():
        raise SafetyError(f"Missing RAM payload: {path}")
    data = path.read_bytes()
    if len(data) == 0 or len(data) >= MAX_JIRITSU_BLOB:
        raise SafetyError(
            f"{path.name}: size {len(data)} outside allowed Jiritsu range (1..{MAX_JIRITSU_BLOB - 1})"
        )

    _, dt_init, dt_needed = _parse_elf64_aarch64_dynamic(data, path.name, require_et_dyn=True)
    if dt_init == 0:
        raise SafetyError(f"{path.name}: missing DT_INIT entry point")
    if dt_needed != 0:
        raise SafetyError(f"{path.name}: expected freestanding binary (DT_NEEDED=0, got {dt_needed})")

    for forbidden in FORBIDDEN_FLASH_PATHS:
        if forbidden in data:
            raise SafetyError(
                f"{path.name}: forbidden flash path {forbidden.decode('ascii', 'replace')!r} found in binary!"
            )

    digest = sha256_bytes(data)
    if expected_sha256 is not None and digest != expected_sha256.lower():
        raise SafetyError(
            f"{path.name}: SHA-256 mismatch (got {digest}, expected {expected_sha256})"
        )
    return {
        "file": path.name,
        "bytes": len(data),
        "sha256": digest,
        "dt_init": f"0x{dt_init:x}",
        "dt_needed": dt_needed,
    }


def verify_all_ram_payloads(payload_dir: Path | None = None) -> list[dict]:
    """Verify every RAM-only .so module listed in vendor/ram_payloads/manifest.json."""
    folder = payload_dir or (vendor_dir() / "ram_payloads")
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        raise SafetyError(f"Missing RAM payload manifest: {manifest_path}")
    doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    modules = doc.get("modules", [])
    if not modules:
        raise SafetyError("RAM payload manifest contains zero modules")
    verified: list[dict] = []
    for entry in modules:
        fname = entry["file"]
        expected = entry["sha256"]
        verified.append(verify_jiritsu_elf(folder / fname, expected_sha256=expected))
    return verified


def verify_readonly_dump_elf(dump_native_dir: Path | None = None) -> tuple[bytes, dict]:
    """Verify the O_RDONLY dump_range.elf payload against its pinned manifest and ELF64 rules."""
    folder = dump_native_dir or (vendor_dir() / "readonly_dump" / "native")
    manifest_path = folder / "dump_manifest.json"
    if not manifest_path.is_file():
        raise SafetyError(f"Missing read-only dump manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    elf_path = folder / manifest["payload"]
    if not elf_path.is_file():
        raise SafetyError(f"Missing read-only dump ELF: {elf_path}")
    data = elf_path.read_bytes()
    if len(data) == 0 or len(data) >= MAX_JIRITSU_BLOB:
        raise SafetyError(f"dump_range.elf size {len(data)} outside allowed <64 KiB bound")
    digest = sha256_bytes(data)
    if len(data) != int(manifest["bytes"]) or digest != manifest["sha256"].lower():
        raise SafetyError(
            f"dump_range.elf integrity mismatch (size={len(data)}, sha256={digest})"
        )
    e_type, _, dt_needed = _parse_elf64_aarch64_dynamic(data, elf_path.name, require_et_dyn=False)
    if dt_needed != 0:
        raise SafetyError(f"dump_range.elf expected freestanding (DT_NEEDED=0, got {dt_needed})")
    for forbidden in FORBIDDEN_FLASH_PATHS:
        if forbidden in data:
            raise SafetyError(
                f"Unexpected forbidden marker {forbidden.decode('ascii', 'replace')!r} inside dump_range.elf"
            )
    return data, {
        "file": elf_path.name,
        "bytes": len(data),
        "sha256": digest,
        "elf_type": e_type,
        "dt_needed": dt_needed,
    }


def verify_pmca_pin(pmca_dir: Path | None = None) -> str:
    """Confirm vendored Sony-PMCA-RE matches its pinned MIT file hashes."""
    folder = pmca_dir or (vendor_dir() / "sony-pmca-re")
    pin_file = folder / "PINNED.json"
    if not pin_file.is_file():
        raise SafetyError(f"Missing PMCA-RE PINNED.json at {pin_file}")
    pinned = json.loads(pin_file.read_text(encoding="utf-8"))
    for rel_path, expected_hash in pinned.get("files", {}).items():
        target = folder / rel_path
        if not target.is_file():
            raise SafetyError(f"Missing pinned PMCA-RE file: {rel_path}")
        actual = sha256_bytes(target.read_bytes())
        if actual != expected_hash.lower():
            raise SafetyError(f"Modified PMCA-RE file {rel_path}: got {actual}, expected {expected_hash}")
    return str(pinned.get("commit", "unknown"))
