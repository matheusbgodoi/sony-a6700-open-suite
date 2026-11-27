"""Unified Sony Senser & Jiritsu Authenticated Session Layer.

Supports Windows (WinUSB / libusb-1.0 & libusb-win32), macOS (Apple Silicon & Intel),
and Linux via fresh PyUSB contexts. Exposes three strictly bounded capabilities:
  1. Jiritsu file commands (15/16/17/18) inside /tmp/jiritsu/ for RAM-only .so modules.
  2. Read-only dump_range.elf execution (0x4010/0x4007/0x4008, O_RDONLY) for NAND backups.
  3. Read-only AdjustControl (0x0603/0x0040) for CP NVRAM unit backups.
"""
from __future__ import annotations

import hashlib
import struct
import sys
import time

from .safety import (
    A6700_PID_MSC,
    A6700_PID_MSC_ALT,
    A6700_PID_SERVICE,
    MAX_JIRITSU_BLOB,
    SONY_VID,
    SafetyError,
    check_no_blocked_bionz_x,
    vendor_dir,
    verify_pmca_pin,
    verify_readonly_dump_elf,
)
from .usb_probe import get_fresh_libusb_backend, list_sony_usb_devices

JIRITSU_PREFIX = "/tmp/jiritsu/"
CMD_SELECT = 15
CMD_WRITE = 16
CMD_READ = 17
CMD_REMOVE = 18
STATUS_ENOENT = 0x10000006

DUMP_MAGIC = b"A67D"
DUMP_VERSION = 1
DUMP_HEADER_LEN = 28
DUMP_PATH_MAX = 192
DUMP_DATA_MAX = 0x100000
DUMP_DEFAULT_CHUNK = 0x80000  # 512 KiB per read (< 1 MiB Senser packet cap)


class TransportError(RuntimeError):
    """Raised when USB authentication or Senser/Jiritsu framing fails."""


def _load_pmca_with_fresh_libusb():
    """Import pinned Sony-PMCA-RE and wire fresh libusb-1.0 enumeration."""
    pmca_root = vendor_dir() / "sony-pmca-re"
    verify_pmca_pin(pmca_root)
    if str(pmca_root) not in sys.path:
        sys.path.insert(0, str(pmca_root))

    import usb.core
    from pmca.usb import MscDevice
    from pmca.usb.driver.generic import GenericUsbDriver, MscBbbDriver, UsbDeviceHandle
    from pmca.usb.driver.generic import libusb as pmca_libusb
    from pmca.usb.sony import SonySenserAuthDevice, SonySenserDevice

    def _fresh_list_devices(vendor: int, class_type: int):
        backend = get_fresh_libusb_backend()
        devices = usb.core.find(find_all=True, idVendor=vendor, backend=backend) or []
        for dev in devices:
            try:
                iface = next((i for cfg in dev for i in cfg), None)
                if iface and iface.bInterfaceClass == class_type:
                    yield UsbDeviceHandle(dev, dev.idVendor, dev.idProduct)
            except Exception:
                continue

    pmca_libusb._listDevices = _fresh_list_devices
    return pmca_libusb, MscDevice, GenericUsbDriver, MscBbbDriver, SonySenserAuthDevice, SonySenserDevice


def _authenticate_senser_driver(auth_cls, drv, progress=print, *, stop_after: bool = False):
    """Execute SonySenserAuthDevice start + challenge-response authentication (+ optional stop)."""
    auth = auth_cls(drv)
    try:
        auth.start()
    except Exception as exc:
        # Already-started Service sessions may return a non-zero start acknowledgement before auth
        progress(f"[USB] Note during Senser start handshake: {exc}")
    auth.authenticate()
    if stop_after:
        try:
            auth.stop()
        except Exception as exc:
            # Expected when MSC resets bus into 054C:0336 Service Mode
            progress(f"[USB] Bus transition after Round-1 stop: {exc}")
    return auth


def _install_aligned_senser_io(senser_dev) -> None:
    """Install 1024-byte-aligned bulk reader/writer supporting responses up to 1 MiB."""
    drv = getattr(senser_dev, "driver", None)
    if drv is None:
        return

    hdr_fmt = "<IHHBBBB"
    hdr_sz = struct.calcsize(hdr_fmt)
    part_max = 0x100000
    pkt_align = 1024

    def _send_senser_packet(pfunc: int, data: bytes):
        rem = bytes(data)
        if not rem:
            header = struct.pack(hdr_fmt, 0, pfunc, senser_dev._sequence, 0, 0, 0, 0)
            drv.write(header)
        else:
            while rem:
                chunk_out = rem[:part_max]
                header = struct.pack(hdr_fmt, len(rem), pfunc, senser_dev._sequence, 0, 0, 0, 0)
                drv.write(header + chunk_out)
                rem = rem[part_max:]

        out = bytearray()
        total = None
        response = 0
        while True:
            raw = b""
            for _ in range(5):
                raw = drv.read(hdr_sz)
                if raw:
                    break
            if len(raw) != hdr_sz:
                raise TransportError(f"Short Senser response header ({len(raw)} bytes, expected {hdr_sz})")
            size, _pf, seq, _ver, _mic, _off, response = struct.unpack(hdr_fmt, raw)
            if seq != senser_dev._sequence:
                raise TransportError(f"Senser sequence mismatch (got {seq}, expected {senser_dev._sequence})")
            if total is None:
                total = size
            part = min(total - len(out), part_max)
            got = 0
            empty_reads = 0
            while got < part:
                want = min(part - got, 0x8000)
                ask = ((want + pkt_align - 1) // pkt_align) * pkt_align
                chunk = drv.read(ask)
                if not chunk:
                    empty_reads += 1
                    if empty_reads > 5:
                        raise TransportError(f"Senser bulk read stalled at {len(out) + got}/{total} bytes")
                    continue
                empty_reads = 0
                out += chunk[:want]
                got += min(len(chunk), want)
            if len(out) >= total:
                break

        senser_dev._sequence += 1
        return response, bytes(out)

    senser_dev.sendSenserPacket = _send_senser_packet


def _set_usb_timeout(drv, timeout_ms: int = 25000) -> None:
    for chain in (("backend", "dev"), ("dev",)):
        obj = drv
        for attr in chain:
            obj = getattr(obj, attr, None)
            if obj is None:
                break
        if obj is not None and hasattr(obj, "default_timeout"):
            obj.default_timeout = timeout_ms


def trigger_round1_service_transition(progress=print) -> bool:
    """Authenticate MSC (0x0E76) once so the camera re-enumerates into Service Mode (0x0336)."""
    present = list_sony_usb_devices()
    check_no_blocked_bionz_x([d["pid"] for d in present])
    if any(d["pid"] == A6700_PID_SERVICE for d in present):
        progress("[USB] Camera is already in Service Mode (054C:0336).")
        return True

    pmca_libusb, _MscDevice, GenericUsbDriver, MscBbbDriver, SonySenserAuthDevice, _ = (
        _load_pmca_with_fresh_libusb()
    )
    msc_ctx = pmca_libusb.MscContext()
    msc_drv = None
    for handle in msc_ctx.listDevices(SONY_VID):
        if handle.idProduct in (A6700_PID_MSC, A6700_PID_MSC_ALT):
            drv = msc_ctx.openDevice(handle)
            if isinstance(drv, (MscBbbDriver, GenericUsbDriver)):
                msc_drv = drv
                break
    if msc_drv is None:
        raise TransportError(
            "Could not open Sony MSC device (054C:0E76) via libusb. "
            "Ensure camera is ON in Mass Storage mode and WinUSB is bound to 054C:0E76."
        )

    progress("[USB] Sending Round-1 Senser authentication to raise Service Mode (054C:0336)...")
    _authenticate_senser_driver(SonySenserAuthDevice, msc_drv, progress=progress, stop_after=True)
    return True


class SenserSession:
    """Context-managed Sony ILCE-6700 Service Mode session."""

    def __init__(self, allowed_jiritsu_names: tuple[str, ...] = (), wait_seconds: float = 40.0, progress=print):
        self.allowed_names = set(allowed_jiritsu_names) | {"tmmc.jit", "tmmc.dat"}
        self.wait_seconds = wait_seconds
        self.progress = progress
        self.auth = None
        self.drv = None
        self.senser = None
        self._dump_elf: bytes | None = None

    def __enter__(self) -> "SenserSession":
        present = list_sony_usb_devices()
        check_no_blocked_bionz_x([d["pid"] for d in present])

        (
            pmca_libusb,
            MscDevice,
            GenericUsbDriver,
            MscBbbDriver,
            SonySenserAuthDevice,
            SonySenserDevice,
        ) = _load_pmca_with_fresh_libusb()

        def _scan_open():
            opened = []
            for ctx in (pmca_libusb.MscContext(), pmca_libusb.VendorSpecificContext()):
                try:
                    for h in ctx.listDevices(SONY_VID):
                        try:
                            opened.append(ctx.openDevice(h))
                        except Exception:
                            continue
                except Exception:
                    continue
            return opened

        devs = _scan_open()
        svc_list = [d for d in devs if d.getId()[1] == A6700_PID_SERVICE]
        if svc_list:
            self.progress("[USB] Service identity (054C:0336) already active — authenticating...")
            self.drv = svc_list[0]
            self.auth = _authenticate_senser_driver(
                SonySenserAuthDevice, self.drv, progress=self.progress, stop_after=False
            )
        else:
            msc_drv = None
            for drv in devs:
                if not isinstance(drv, (MscBbbDriver, GenericUsbDriver)):
                    continue
                if drv.getId()[1] in (A6700_PID_MSC, A6700_PID_MSC_ALT):
                    try:
                        info = MscDevice(drv).getDeviceInfo()
                        man = getattr(info, "manufacturer", "")
                        if isinstance(man, (bytes, bytearray)):
                            man = man.decode("utf-8", "ignore")
                        if "Sony" in str(man):
                            msc_drv = drv
                            model = getattr(info, "model", "ILCE-6700")
                            self.progress(f"[USB] Connected MSC camera: 054C:{drv.getId()[1]:04X} ({model})")
                            break
                    except Exception:
                        msc_drv = drv
                        break

            if msc_drv is None:
                hint = probe_hint_message(present)
                raise TransportError(f"No accessible Sony MSC or Service camera via libusb. {hint}")

            self.progress("[USB] Authenticating Round 1 (MSC -> Service Mode 054C:0336)...")
            _authenticate_senser_driver(
                SonySenserAuthDevice, msc_drv, progress=self.progress, stop_after=True
            )

            deadline = time.monotonic() + self.wait_seconds
            authenticated_r2 = False
            while time.monotonic() < deadline:
                time.sleep(0.8)
                for cand in _scan_open():
                    if cand.getId()[1] != A6700_PID_SERVICE:
                        continue
                    try:
                        self.auth = _authenticate_senser_driver(
                            SonySenserAuthDevice, cand, progress=self.progress, stop_after=False
                        )
                        self.drv = cand
                        authenticated_r2 = True
                        break
                    except Exception:
                        continue
                if authenticated_r2:
                    break

            if not authenticated_r2:
                now_devs = list_sony_usb_devices()
                svc_seen = [d for d in now_devs if d["pid"] == A6700_PID_SERVICE]
                if svc_seen and not svc_seen[0]["libusb_ready"]:
                    raise TransportError(
                        "Camera entered Service Mode (054C:0336), but Windows has no WinUSB driver bound to 054C:0336 yet! "
                        "Run windows\\00_Setup_WinUSB_Driver.cmd as Administrator once."
                    )
                raise TransportError(
                    f"Service identity 054C:0336 did not appear within {int(self.wait_seconds)}s."
                )
            self.progress("[USB] Round 2 Service Mode authentication passed.")

        _set_usb_timeout(self.drv, 25000)
        self.senser = SonySenserDevice(self.auth.driver)
        _install_aligned_senser_io(self.senser)
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if self.auth is not None:
            try:
                self.auth.stop()
            except Exception as stop_exc:
                # Expected USB bus reset when leaving 054C:0336 back to 054C:0E76 / 054C:096F
                self.progress(f"[USB] Service session closed (bus reset: {stop_exc})")
        if self.drv is not None:
            try:
                import usb.util
                raw_dev = getattr(getattr(self.drv, "backend", None), "dev", None) or getattr(self.drv, "dev", None)
                if raw_dev is not None:
                    usb.util.dispose_resources(raw_dev)
            except Exception as disp_exc:
                self.progress(f"[WARN] Could not dispose libusb handle cleanly: {disp_exc}")
        return False

    # ------------------------------------------------------------------
    # 1. Jiritsu File Operations (/tmp/jiritsu/<name>)
    # ------------------------------------------------------------------
    def _jiritsu_cmd(self, cmd: int, payload: bytes = b"", allow_missing: bool = False) -> bytes | None:
        if cmd not in (CMD_SELECT, CMD_WRITE, CMD_READ, CMD_REMOVE):
            raise SafetyError(f"Disallowed Jiritsu command: {cmd}")
        resp_code, out = self.senser.sendSenserPacket(
            0x40, struct.pack("<HH", 0x1001, cmd) + payload
        )
        if resp_code or len(out) < 4:
            raise TransportError(f"Malformed Jiritsu response (code={resp_code}, len={len(out)})")
        status = struct.unpack_from("<I", out, 0)[0]
        if allow_missing and status == STATUS_ENOENT:
            return None
        if status != 0:
            raise TransportError(f"Jiritsu status error 0x{status:08X} on cmd {cmd}")
        return out[4:]

    def _select_jiritsu(self, name: str, allow_missing: bool = False) -> None:
        if name not in self.allowed_names:
            raise SafetyError(f"Undeclared Jiritsu filename refused: {name!r}")
        if not name or "/" in name or "\0" in name or len(name) > 200:
            raise SafetyError(f"Invalid Jiritsu filename: {name!r}")
        full_path = (JIRITSU_PREFIX + name).encode("ascii", "strict")
        self._jiritsu_cmd(CMD_SELECT, b"\x00" + full_path + b"\x00", allow_missing=allow_missing)

    def jiritsu_read(self, name: str, allow_missing: bool = False) -> bytes | None:
        try:
            self._select_jiritsu(name, allow_missing=allow_missing)
        except TransportError:
            if allow_missing:
                return None
            raise
        return self._jiritsu_cmd(CMD_READ, b"\x00\xff\x00", allow_missing=allow_missing)

    def jiritsu_write(self, name: str, data: bytes) -> None:
        if not data or len(data) >= MAX_JIRITSU_BLOB:
            raise SafetyError(f"Jiritsu write size {len(data)} outside 1..{MAX_JIRITSU_BLOB - 1}")
        self._select_jiritsu(name)
        self._jiritsu_cmd(CMD_WRITE, b"\x00\xff\x00" + data)

    def jiritsu_remove(self, name: str) -> bool:
        if self.jiritsu_read(name, allow_missing=True) is None:
            return True
        self._select_jiritsu(name, allow_missing=True)
        self._jiritsu_cmd(CMD_REMOVE, b"\x00\xff", allow_missing=True)
        return self.jiritsu_read(name, allow_missing=True) is None

    def clean_jiritsu_workspace(
        self,
        names: tuple[str, ...] = ("libJit.so", "stage.so", "rampatch.result", "tmmc.jit", "tmmc.dat"),
    ) -> list[str]:
        removed = []
        for fname in names:
            self.allowed_names.add(fname)
            try:
                if self.jiritsu_read(fname, allow_missing=True) is not None:
                    self.jiritsu_remove(fname)
                    removed.append(fname)
            except Exception as exc:
                self.progress(f"[WARN] Could not clean /tmp/jiritsu/{fname}: {exc}")
        return removed

    def run_ram_module(
        self,
        blob: bytes,
        stage_name: str = "stage.so",
        trigger_name: str = "libJit.so",
        result_name: str = "rampatch.result",
        poll_attempts: int = 120,
        poll_interval: float = 0.4,
    ) -> str:
        """Stage a verified RAM-only .so, verify SHA-256 readback, trigger, read result, and clean up."""
        for nm in (stage_name, trigger_name, result_name):
            self.allowed_names.add(nm)

        stale = [nm for nm in (stage_name, trigger_name, result_name) if self.jiritsu_read(nm, allow_missing=True) is not None]
        if stale:
            raise TransportError(
                f"Stale files detected in /tmp/jiritsu/: {stale}. Run `a6700-suite ram --clean` first."
            )

        expected_sha = hashlib.sha256(blob).hexdigest()
        try:
            self.jiritsu_write(stage_name, blob)
            readback = self.jiritsu_read(stage_name)
            if not readback or hashlib.sha256(readback).hexdigest() != expected_sha:
                raise TransportError("Staging SHA-256 readback mismatch — aborting before trigger (0 writes made)!")

            self.jiritsu_write(trigger_name, blob)
            deadline = time.monotonic() + (poll_attempts * poll_interval)
            result_bytes = None
            while time.monotonic() < deadline:
                try:
                    result_bytes = self.jiritsu_read(result_name, allow_missing=True)
                    if result_bytes:
                        break
                except Exception:
                    # Expected transient busy response while camera dynamic linker runs _init()
                    pass
                time.sleep(poll_interval)

            if not result_bytes:
                raise TransportError("Timed out waiting for module result in /tmp/jiritsu/rampatch.result")
            return result_bytes.decode("utf-8", "replace")
        finally:
            for nm in (trigger_name, stage_name, result_name):
                try:
                    self.jiritsu_remove(nm)
                except Exception as clean_exc:
                    self.progress(f"[WARN] Post-module cleanup warning for {nm}: {clean_exc}")

    # ------------------------------------------------------------------
    # 2. Read-Only NAND Partition / File Reader (dump_range.elf, O_RDONLY)
    # ------------------------------------------------------------------
    def _ensure_dump_elf(self) -> bytes:
        if self._dump_elf is None:
            elf_bytes, _ = verify_readonly_dump_elf()
            self._dump_elf = elf_bytes
        return self._dump_elf

    def _senser_subcmd(self, subcmd: int, payload: bytes) -> bytes:
        code, body = self.senser.sendSenserPacket(0x40, struct.pack("<HH", 0x1001, subcmd) + payload)
        if code != 0:
            raise TransportError(f"Senser subcommand 0x{subcmd:04X} failed with code {code}")
        return body

    def _execute_readonly_dump_req(self, req_bytes: bytes) -> dict:
        elf = self._ensure_dump_elf()
        r1 = self._senser_subcmd(0x4010, bytes([0, 0, 0]) + req_bytes)
        if len(r1) != 4 or r1 != b"\x00\x00\x00\x00":
            raise TransportError(f"SET_FILE(0x4010) failed: {r1[:16].hex()} (try running `ram --clean` first)")
        r2 = self._senser_subcmd(0x4007, bytes([0, 2, 0]) + elf)
        if len(r2) != 4 or r2 != b"\x00\x00\x00\x00":
            raise TransportError(f"SET_PAYLOAD(0x4007) failed: {r2[:16].hex()}")
        body = self._senser_subcmd(0x4008, bytes([0, 0, 0]))
        if len(body) < 4 + DUMP_HEADER_LEN or body[:4] != b"\x00\x00\x00\x00":
            raise TransportError(f"EXECUTE(0x4008) failed: {body[:16].hex()}")
        blob = body[4:]
        if blob[:4] != DUMP_MAGIC:
            raise TransportError("Invalid A67D magic in read-only dump response")
        _, ver, status, mode, size, length = struct.unpack_from("<4sIIIQI", blob, 0)
        if ver != DUMP_VERSION:
            raise TransportError(f"Unsupported A67D protocol version {ver}")
        if status != 0:
            raise TransportError(f"dump_range O_RDONLY error status={status} on mode={mode}")
        data = blob[DUMP_HEADER_LEN:]
        if length and len(data) < length:
            raise TransportError(f"Short read from dump_range ({len(data)} < {length})")
        return {"size": size, "length": length, "data": data[:length] if length else b""}

    def readonly_stat(self, remote_path: str) -> int:
        enc = remote_path.encode("utf-8", "strict")
        if not 1 <= len(enc) <= DUMP_PATH_MAX:
            raise SafetyError(f"Remote path length out of range: {remote_path}")
        req = struct.pack("<4sIIIQI", DUMP_MAGIC, DUMP_VERSION, 1, len(enc), 0, 0) + enc
        return int(self._execute_readonly_dump_req(req)["size"])

    def readonly_read_range(self, remote_path: str, offset: int, length: int = DUMP_DEFAULT_CHUNK) -> bytes:
        enc = remote_path.encode("utf-8", "strict")
        if not 1 <= len(enc) <= DUMP_PATH_MAX or not 1 <= length <= DUMP_DATA_MAX:
            raise SafetyError(f"Invalid read_range args for {remote_path} (len={length})")
        req = struct.pack("<4sIIIQI", DUMP_MAGIC, DUMP_VERSION, 0, len(enc), offset, length) + enc
        return self._execute_readonly_dump_req(req)["data"]

    # ------------------------------------------------------------------
    # 3. Read-Only Coprocessor NVRAM Unit Reader (0x0603 / 0x0040)
    # ------------------------------------------------------------------
    def readonly_cp_unit(self, unit_key: int, expected_size: int) -> bytes:
        """Read a CP RAM unit strictly via ADJUST_READ (0x0040); never issues ADJUST_WRITE (0x0041)."""
        payload = struct.pack("<HHII", 0x0603, 0x0040, unit_key, 1)
        code, data = self.senser.sendSenserPacket(0x40, payload)
        if code != 0:
            raise TransportError(f"CP ADJUST_READ failed on 0x{unit_key:08X} with code {code}")
        if len(data) < expected_size:
            raise TransportError(
                f"CP unit 0x{unit_key:08X} returned {len(data)} B (expected at least {expected_size} B)"
            )
        if len(data) > expected_size:
            self.progress(
                f"  [NOTE] CP unit 0x{unit_key:08X} returned {len(data)} B (expected {expected_size} B) — saving full payload."
            )
        # Consume optional trailing ZLP / short packet if present on 512-byte-multiple endpoints
        try:
            if len(data) % 512 == 0:
                self.drv.read(512)
        except Exception:
            pass
        return data


def probe_hint_message(devices: list[dict]) -> str:
    if not devices:
        return "No Sony USB device is currently visible. Check power and USB-C data cable."
    parts = [f"{d['vid_pid']} ({d['service']} -> {d['mode_description']})" for d in devices]
    return "Observed Sony USB devices: " + "; ".join(parts)
