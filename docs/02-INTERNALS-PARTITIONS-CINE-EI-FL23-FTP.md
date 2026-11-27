# Sony ILCE-6700 (A6700) Firmware v2.00 Internals: Technical Reference Guide

**Target Hardware:** Sony Alpha 6700 (`ILCE-6700`)  
**Target Firmware:** Version `2.00` (Kernel `4.9.337-scel+`, build `2025-05-24` / `32001_06.20250524 01`)  
**Architecture:** Dual-Processor Asymmetric System — Application Processor (AP, AArch64 Linux) + Camera Processor (CP, ARM32 Thumb bare-metal RTOS)

---

## 1. System Architecture & Diagnostic Channel (`Jiritsu`)

### 1.1 Overview of the Jiritsu Diagnostic Subsystem
Sony camera firmware incorporates an internal vendor-specific diagnostic and file-service component named **Jiritsu**, operating out of the working directory `/tmp/jiritsu`. Contrary to standard Linux volatile tmpfs mounts, `/tmp/jiritsu` resides on a dedicated NAND flash partition (`/dev/nflasha6`, 26,214,400 bytes, FAT). Consequently, files written to `/tmp/jiritsu` **persist across full power cycles and battery removals**.

Beyond basic file read/write access, writing an AArch64 shared object to the fixed path `/tmp/jiritsu/libJit.so` on a running system triggers dynamic loading (`dlopen`) and immediate execution of its entry point inside the main camera application process (`/usr/lib/appFw.so`).

> [!IMPORTANT]
> **Cold-Boot vs. Runtime Triggering (Verified 2026-10-24):**  
> After a full power cycle (battery removal, changing `boot_id` and resetting monotonic uptime), a leftover valid probe at `/tmp/jiritsu/libJit.so` is **not** automatically executed during boot initialization. Persistence of the file on flash and automatic execution are distinct: code execution is strictly **triggered at runtime upon completing a write** to `/tmp/jiritsu/libJit.so`. However, if a stale `libJit.so` is left on disk, subsequent service interactions can inadvertently replay it unless cleaned.

### 1.2 USB Transport & Two-Round Authentication Handshake
Communication with the Jiritsu channel requires transitioning the camera from its standard USB Mass Storage Class (MSC) identity (`054C:0E76`; note that ILCE-7CM2 uses `0x0E8A`) into its vendor-specific service identity (`054C:0336`) via the `SonySenserAuthDevice` / `SonySenserDevice` protocol (documented upstream in `pmca-re`):

```text
1. USB Enumeration -> Detect Sony MSC Device (VID 0x054C, PID 0x0E76)
2. Round 1 Handshake -> SonySenserAuthDevice(msc): auth.start() -> auth.authenticate() -> auth.stop()
3. Identity Transition -> Camera disconnects MSC and re-enumerates under Service Identity (VID 0x054C, PID 0x0336)
   (On Windows, PID 0x0336 requires explicit WinUSB driver binding via Zadig)
4. Round 2 Handshake -> SonySenserAuthDevice(svc): auth.start() -> auth.authenticate()
5. Command Loop -> Open SonySenserDevice(auth.driver) and issue Jiritsu packets (Senser command group 0x40)
```

- **Protocol Quirk:** Certain vendor-extended "query camera info" commands do not respond on the ILCE-6700 and will lock the USB endpoint into an abnormal state if invoked. Firmware version verification should instead be performed by reading `/usr/lib/appFw.so` read-only and computing its SHA-256 hash.

### 1.3 Jiritsu Command IDs (`15` / `16` / `17` / `18`)
Jiritsu file operations are encapsulated inside Senser packets sent via `sendSenserPacket(0x40, struct.pack("<HH", 0x1001, cmd) + payload)`. The response begins with a 32-bit little-endian status code (`0x00000000` = OK; `0x10000006` = file missing / `ENOENT`), followed by payload bytes (`out[4:]`):

| Command ID | Operation | Request Payload Structure | Notes & Constraints |
| :--- | :--- | :--- | :--- |
| **`15`** | **Select Path** | `b"\x00" + path.encode("ascii") + b"\x00"` | Selects target file path for subsequent commands. Standard prefix is `/tmp/jiritsu/<name>`. |
| **`16`** | **Write File** | `b"\x00\xff\x00" + data` | Maximum payload size per call is **`65,536` bytes (`64 KiB`)**. Empty writes are rejected. Writing to `/tmp/jiritsu/libJit.so` triggers module loading. |
| **`17`** | **Read File** | `b"\x00\xff\x00"` | Returns file contents starting at `out[4:]`. Returns status `0x10000006` if the file does not exist. |
| **`18`** | **Remove File** | `b"\x00\xff"` | Unlinks the previously selected path on the camera filesystem. |

- **Path Normalization Bypass & Traversal:** Path prefix validation (`/tmp/jiritsu/`) is enforced only by host-side client wrappers. The camera-side service performs no path canonicalization, allowing arbitrary root filesystem read access via absolute paths or relative traversal (e.g., `/tmp/jiritsu/../../usr/lib/appFw.so` or `/dev/nflasha8`).
- **No Directory Enumeration:** The Jiritsu protocol does not provide directory listing commands (`readdir`). Files must be accessed by known paths (or enumerated by injecting an AArch64 module that invokes the `getdents64` syscall).

### 1.4 `libJit.so` Loading Sequence Inside `/lib/libJiritsu.so`
The firmware-side handler resides in `/lib/libJiritsu.so` (located on `nflasha15`, inode `24547`, `233,416` bytes, where ELF virtual address equals file offset `VA == file_offset`). Relevant diagnostic strings in `/lib/libJiritsu.so`:

```text
0x33d01  [JIT] jit_thread B.
0x33e67  [JIT] ramdisk_mount B. / E.
0x33e7f  [JIT] libJit_so copy B.
0x33e98  /tmp/jiritsu/ramdsk_libJit/libJit.so      <- Actual copy passed to dlopen()
0x33f05  [JIT] libJit_so dll open B.
0x33f22  dlopen err pErr
0x33f4f  [JIT] libJit_so method load CreateScriptI B.
0x33f7d  CreateScriptI
0x33f8b  sym create err pErr
0x33fcd  [JIT] libJit_so method run CreateScriptI B.
0x34027  [JIT] libJit_so method load LoadScriptI B.
0x3409d  [JIT] jmode open B.
```

When the host writes `/tmp/jiritsu/libJit.so` via Command `16`, `/lib/libJiritsu.so` executes the following sequence:
1. Receives the packet and mounts `RAM_DISK` (`/tmp/jiritsu/ramdsk_libJit`).
2. Copies `/tmp/jiritsu/libJit.so` to `/tmp/jiritsu/ramdsk_libJit/libJit.so`.
3. Calls `dlopen("/tmp/jiritsu/ramdsk_libJit/libJit.so", ...)`, which immediately runs the ELF `DT_INIT` constructor (`_init`) in the context of the `appFw` process.
4. Calls `dlsym("CreateScriptI")` and invokes it if found, then optionally `dlsym("LoadScriptI")`. If `CreateScriptI` is absent, the loader logs `sym create err pErr` and proceeds cleanly—by that point `_init` has already completed.
5. Enters `jmode open`.

#### Module Build & Single-Session Execution Discipline
Injected modules are freestanding AArch64 shared objects (`9–14 KB`, well below the `65,536`-byte transfer cap) compiled with:
```bash
clang --target=aarch64-linux-gnu -shared -nostdlib -fPIC -Wl,-init,_init
```
All I/O and memory operations are performed via raw AArch64 system calls (`svc #0`) without linking `libc`.

All staging, verification, triggering, polling, and cleanup **must occur within a single authenticated session**:
1. Check for and archive/refuse any leftover `/tmp/jiritsu/libJit.so`, staging `.so`, or `.result` files.
2. Write the payload to a staging name (e.g., `stage.so`) and read it back to verify its SHA-256 digest.
3. Write the payload to `libJit.so` to trigger execution. (During trigger processing, the camera briefly exits MSC mode, displays the playback screen, and returns to MSC; transient read errors during this window should be retried).
4. Poll for `/tmp/jiritsu/<name>.result` (e.g., `rampatch.result`) within the same session. Across consecutive runs (`apply`, `status`, `reset`, `forceundo`), `appFw`'s `pid` and `appfw_base` remain constant, proving that triggering `libJit.so` does not restart the application process.
5. Explicitly remove `libJit.so` and `stage.so` via Command `18`. **Never** spawn the trigger write in a separate subprocess that gets killed on timeout—severing the USB handle mid-service leaves the camera stranded on the playback screen requiring physical battery removal.

### 1.5 Firmware Memory Access & Copy-on-Write (COW) Semantics
Because injected modules execute inside the live `appFw` process, they inspect `/proc/self/maps` to locate the dynamic base address (`base`) of `/usr/lib/appFw.so` (an AArch64 `ET_DYN` shared library whose ASLR base changes on every boot).
- **`appFw.so` ELF Segment Mapping:** Contains two `PT_LOAD` segments. For the read-only (`RX`) code/rodata segment, `runtime_addr = base + file_offset`. The read-write (`RW`) data/relocation segment has a fixed inter-segment delta, while offline disassemblers use a third base convention—never mix the three.
- **Cache Coherency & Page Permissions:** Reads assemble bytes individually to avoid unaligned access faults. Writes to `RX` pages temporarily add `PROT_WRITE` via `mprotect`, perform atomic 4-byte (`u32`) or `u8` writes, flush the data cache and invalidate the instruction cache (`D-cache` / `I-cache`), verify readback, and immediately restore `RX` permissions.
- **Process-Private COW:** `/usr/lib/appFw.so` is mapped private (`MAP_PRIVATE`) from a read-only ext2 filesystem (`/usr`). Memory writes trigger kernel Copy-on-Write (COW), altering only the current process's private RAM pages without modifying either the underlying flash file or the kernel block/page cache. Powering off discards all RAM patches.

---

## 2. NAND Flash Storage Partition Map & Reference Images

All partition sizes and layouts were forensically mapped on ILCE-6700 firmware `2.00` via read-only Jiritsu dumps (`openat` strictly `O_RDONLY`, transfer rate `3.7–3.9 MiB/s` over USB 2.0 MSC/Senser, or up to `15 MB/s` in bulk reads).

### 2.1 Complete Partition Table (`/dev/nflasha1` .. `/dev/nflasha18`)

> [!NOTE]
> Device nodes **`nflasha0`**, **`nflasha9`**, **`nflasha14`**, **`nflasha16`**, **`nflasha17`**, **`nflasha19`**, and **`nflasha20`** do not exist (`stat` fails with `ENOENT`).

| Partition | Size (Bytes) | Filesystem / Container Format | Key Contents & Architectural Role |
| :--- | ---: | :--- | :--- |
| **`nflasha1`** | `25,100,288` | FAT12 (`mkdosfs`, `spc=32`) | Boot & checksum volume: `BOOT/`, `P1CHKSUM`, `DAT2`, `DAT3`. |
| **`nflasha2`** | `20,971,520` | FAT12 (`bps=512`, `spc=32`, 16 KiB cluster, 1 FAT, 4 sectors/FAT; mounted at `/setting`) | Persistent settings, calibration & updater state: `UPDATER/` (`BACKUP.BIN`, `CXD90057.DTB`), `APPFW_*/` (`PSD.BIN`, `BACKUP.BIN`, `BACKUP.BAK`, `DEFDET.BIN`, `DMMCFG.BIN`, `FACEREC0-2.BIN` / `0-7.BIN`, `FACEDMY.BIN`, `ULOGIO.BIN`, `ETOOLS`, `KEMCO.TXT`, `.hasp`). *Note: BPB `fatsz32` contains garbage; parsers must use `fatsz16 = 4`.* |
| **`nflasha3`** | `78,643,200` | FAT12 | Kernel & core processor firmware images: `ADAM_APP.BIN`, `AV-CAM.BIN`, `BONOBO.BIN`, `BT_FIRM.HCD`, `INITRD.IMG`, `SABIN`, `VMLINUX.BIN` (`6,610,952` B flat AArch64 Linux Image), `WOLE_APP.BIN`. |
| **`nflasha4`** | `12,582,912` | Non-FAT (Raw binary data) | Raw unstructured data (no directory entries). |
| **`nflasha5`** | `314,572,800` | `WBI2` Container | Warm Boot Image (hibernation snapshot & compressed/encrypted resource blob archive). Active WBI partition size reported by kernel block device / WBI header is `248,637,568` B (`r_data_size = 248,291,328` B) inside the `314,572,800` B (`300 MiB`) raw partition image. |
| **`nflasha6`** | `26,214,400` | FAT | Persistent Jiritsu workspace (`/tmp/jiritsu`): `TMMC.JIT`, `LIBJIT.SO` (JIT cache). Survives battery removal. |
| **`nflasha7`** | `16,777,216` | `ext2` (Header all-zero before superblock at `0x400`) | **Camera Root Filesystem (`/`)**: 36 entries including `bin`, `cert`, `cp`, `dev`, `etc`, `initrd`, `kmod`, `lens`, `lib`, `log`, `mnt`, `nmnt`, `proc`, `root`, `sbin`, `setting` (mount point), `sys`, `system`, `tmp`. |
| **`nflasha8`** | `67,108,864` | FAT12 (`bps=512`, `spc=32`, `rsvd=32`, `nfats=2`, `rootent=512`, `fatsz16=32`, root dir `0xC000`, data `0x10000`, 16 KiB cluster; mounted at `/cp`) | **CP (Camera Processor) Partition**: Contains 12 files (`cpapp-b.bin` et al., ~24 MB active volume with ~3 MB free space). *Note: BPB `fatsz32` contains garbage; always compute offsets using `fatsz16 = 32`.* |
| **`nflasha10`** | `12,582,912` | FAT12 | Camera `/etc` configuration & diagnostic logs: `HOSTS`, `PASSWD`, `SERVICES`, `MTAB`, `PAM.D/`, `SSH/`, `JIRITSU/`, `REGROOT.PEM`, `KIKILOG.DAT` (4.2 MB log). |
| **`nflasha11`** | `314,572,800` | FAT16 / Secondary WBI-sized volume | Access logs (`ACCESS~1.DAT`, `ACCESS~1.BAK`) and secondary WBI-formatted data (differs in content from `nflasha5`). |
| **`nflasha12`** | `41,943,040` | FAT12 | Empty root directory (reserved / logging partition). |
| **`nflasha13`** | `4,194,304` | FAT12 | Integrity & update history: `HASH/`, `HISTORY/`. |
| **`nflasha15`** | `749,731,840` | `ext2` (also contains `cramfs` signature at `0x5479C` + `gzip` stream at `0xD552E`) | **Application Firmware Volume (`/usr`, mounted `ro,sync`)**: `bin`, `codec`, `data` (`lut/` and `gridline/` are empty), `kmod`, `lib` (hosts `/usr/lib/appFw.so` and `/lib/libJiritsu.so`), `local`, `sabin`, `sbin`, `scenario`, `share` (`share/app` hosts 162 `.uxc` UI string/resource archives), `tool`, `wifi-scripts`, `wlan`. |
| **`nflasha18`** | `20,971,520` | FAT12 | Lens compensation data: `LENSFILE.BIN`. |

### 2.2 Reference Binary Artifacts & SHA-256 Fingerprints

| Artifact / Image Name | Exact Size (Bytes) | SHA-256 Digest | Description |
| :--- | ---: | :--- | :--- |
| **`BODYDATA-2.00.dat`** | `1,024,017,848` | `d3c7db5b9b40c89b11ecf03addf0f6ff1d9b917acf9f55e46360462e86db847c` | Official Sony ILCE-6700 v2.00 FDAT firmware update archive (contains `0700_part_image/dev/nflasha*`). |
| **`appFw-2.00.so`** | `89,027,992` | `721fceaef26a46dabd538c4729b8c5a937b51887d4b127ba2832959b03c1144d` | Stock `/usr/lib/appFw.so` from `nflasha15` (stripped AArch64 `ET_DYN` ELF64; file offset == ELF VA; stock `p_filesz = 0x4488EED`). |
| **`nflasha15-full.bin`** | `749,731,840` | `e900dd9eb938827fe7c300a2ca48fadfc95ebf81dc46cf364826e779973ddd33` | Full read-only raw dump of `/dev/nflasha15` (`ext2` `/usr` volume). |
| **`nflasha5-2.00.bin`** | `314,572,800` | `56e0e220cf0956f2ee8d524a8b805c4da8f700b40ce667f63151d00f4eecb2ab` | Full read-only raw dump of `/dev/nflasha5` (`WBI2` hibernation/resource partition). |
| **`nflasha8-2.00.bin`** | `67,108,864` | `3bddcce378438423617a7c647ab862e5fd4ee6d0d4f627b769b4b08007457dcc` | Full read-only raw dump of `/dev/nflasha8` (FAT12 CP partition; `cpapp-b.bin` begins at partition offset `0x24C000`). |
| **`cp/cpapp-b.bin`** | `17,892,024` | `43c5d056ed935795...` *(see `cpapp-b.bin.json`)* | Stock CP bare-metal ARM32/Thumb binary image (first 4 bytes `e59f1004` = `ldr r1, [pc, #4]`). |
| **`unit-02a40001.bin`** | `8,192` | `91d5e04018cacae6afa1e16c19157ebcd72c7833a5de0d0c220bc963c22c066c` | Factory runtime dump of CP Unit `0x02a40001` (Parameter index table + 54 Chroma slots; 2,815 non-zero bytes). |
| **`unit-02a4000d.bin`** | `28,672` | `64ceb9aa0279493eff598cc37e024b51e1573f678f73bdaf2c878f6147d9b209` | Factory runtime dump of CP Unit `0x02a4000d` (Parameter index table + Color Matrix slots; 8,752 non-zero bytes). |

### 2.3 Detailed Contents of `/dev/nflasha8` (CP FAT12 Volume)
`nflasha8` contains exactly 12 files in its root directory (`0xC000`):

| Filename | Size (Bytes) | Description |
| :--- | ---: | :--- |
| **`cpapp-b.bin`** | `17,892,024` | Main Camera Processor (CP) ARM32/Thumb bare-metal firmware image (`0x24C000` in `nflasha8`). |
| **`cpImg.dat`** | `1,885,696` | CP auxiliary image data. |
| **`nor_ldr.img`** | `417,792` | NOR flash bootloader image. |
| **`OldAmtCL.bin`** | `161,766` | Legacy alignment / calibration data. |
| **`MIS.bin`** | `119,296` | Motion / Image Stabilization firmware data. |
| **`DmmCfg.bin`** | `43,972` | DMM configuration binary. |
| **`SysSound.bin`** | `41,792` | System shutter / beep audio waveforms. |
| **`mini_ldr.bin`** | `40,752` | Minimal second-stage loader. |
| **`loader_spi.bin`** | `39,184` | SPI flash loader. |
| **`DGU.bin`** | `24,336` | DGU hardware block firmware. |
| **`pcie_phy_fw.bin`** | `16,384` | PCIe PHY transceiver firmware. |
| **`tomco.txt`** | `741` | Build/configuration text metadata. |

---

## 3. WBI2 Hibernation Snapshot Behavior & Cache Coherency

### 3.1 `WBI2` Header Anatomy (`include/linux/warmboot.h`)
The first 512-byte sector of `/dev/nflasha5` holds the 88-byte `struct wb_header` (followed by 424 zero bytes, `nonzero_after88 = 0`):

| Field | Value on ILCE-6700 v2.00 | Description |
| :--- | :--- | :--- |
| **`fVersion[4]`** | `"WBI2"` (`0x57424932`) | Magic state: `"WBI2"` = valid snapshot; `"WBI0"` = intermediate; `"invl"` = invalidated; `"prof"` = profiling. |
| **`padding`** | `u32` (`0`) | Alignment padding. |
| **`sections`** | `1314` | Number of memory sections stored in the hibernation image. |
| **`flag`** | `0` | Flags (`0` = checksum verification disabled; validity depends solely on magic `"WBI2"`). |
| **`resume_vector`** | `0x4004A67F0` | Physical resume entry point in RAM. |
| **`dVersion`** | `0x20060224` | Warmboot format version. |
| **`sector_size`** | `512` | Device sector size in bytes. |
| **`r_data_size`** | `248,291,328` | Compressed/stored hibernation data size. |
| **`kern_start` / `kern_size`** | `0` / `0` | Kernel region start and size. |
| **`kern_cksum`** | `0x0F0F0F0F` | Fixed sentinel padding value (not an active checksum). |
| **`o_data_size`** | `273,801,216` | Original uncompressed memory footprint. |

Additionally, `nflasha5` registers named resource blobs (including `CREATIVE_STYLE_PLUS_{STANDARD,VIVID,NEUTRAL,PORTRAIT,FILM,SEPIA,RETRO,AIRY,BRILLIANT,BLACK_WHITE,INVALID}`, `CREATIVE_STYLE_PLUS_CREATIVE_BOX_1..6` corresponding to custom slots `1ST`/`2FL`/`3IN`/`4SH`/`5VV2`/`6BW`, `ICON_TOUCH_FUNCTION_AUTO_CUSTOMIZE_CREATIVE_LOOK_*`, and `CINEMATIC_MODE_LOOK_*` including `USER1..USER16`). These blob payloads are compressed/encrypted (0 plaintext hits for UTF-8, UTF-16LE, or raw zlib). Notably, `nflasha5` around offset `0x1D6E3xx` also contains verbatim 4,096-byte page copies of `appFw.so` `.rodata` (including `FTPNSEND.DAT` and `[ftp_transfer]` strings).

### 3.2 How WBI2 Interacts with Persistent `appFw.so` Patches
When a valid `WBI2` header is present on `/dev/nflasha5`, the kernel boots via **Warm Boot (ssboot hibernation resume)** rather than executing a fresh Linux cold boot from `/usr/lib/appFw.so`.
1. **In-Place Code Patches (Same ELF Segment Size):** If a persistent patch modifies bytes inside an existing `/usr/lib/appFw.so` function body without altering the ELF Program Header (`p_filesz` / `p_memsz` remain `0x4488EED`, as in the 112-byte FL2/FL3 Layer A patch), a cold boot loads the updated file pages normally.
2. **Segment-Extending Patches (Modified `p_filesz` / `p_memsz`):** When a patch appends code to the tail of the `RX` segment and expands the ELF Program Header at offset `0x60`/`0x68` from `0x4488EED` to `0x4489230` (as required by the Cine EI V3 persistent patch), **an active WBI2 snapshot will shadow the new ELF header**. Resuming from the old WBI2 snapshot restores the old virtual memory segment layout (`0x4488EED`); the newly appended tail (`0x4489190–0x4489230`) is left unmapped or zero-filled, causing an immediate instruction fetch fault / crash when execution branches to the new code island.
3. **WBI Header Invalidation Procedure:** Before applying any segment-extending patch to `/usr/lib/appFw.so`, the first 512 bytes of `/dev/nflasha5` must be backed up and zeroed out (`wbi.py clear`), followed by a **full power-off and battery removal**. On the next boot, the kernel detects the zeroed WBI header, falls back to a true cold boot (`ssboot state = idle`, `boot_id` changes), and maps `/usr/lib/appFw.so` according to the updated on-disk ELF Program Header (`ram_elf_segment_sizes == file_header`).
4. **Power-Off Path Warning (`mem` vs. `warm`):** Normal camera power-off via the power switch enters `mem` suspend and does **not** rebuild the WBI snapshot. However, **entering the BIS / firmware update flow triggers a `warm` suspend that can regenerate the WBI snapshot on `nflasha5`**. Never shut down via the update/BIS menu when running with a cleared WBI header.

### 3.3 `O_DIRECT` Verification vs. Page Cache Illusions
Because `/usr` (`nflasha15`) is mounted `ro,sync`, writing to `/usr/lib/appFw.so` requires temporarily remounting `/usr` as `rw` (`MS_REMOUNT`), writing the payload, calling `fsync`, and remounting `ro`. Standard buffered reads after patching frequently hit stale kernel page-cache entries, falsely reporting that the file still contains the unmodified bytes. **All post-write verifications on flash partitions and `/usr/lib/appFw.so` must open the file with `O_DIRECT`** to bypass the page cache and verify the physical NAND contents.

---

## 4. Persistent Settings & CP Unit Architecture (`/dev/nflasha2`)

### 4.1 Filesystem Layout & File Inventory of `nflasha2` (`/setting`)
`/dev/nflasha2` (`20,971,520` bytes) is formatted as a FAT12 volume (`512` bytes/sector, `32` sectors/cluster = `16 KiB` cluster, `1` reserved sector, `1` FAT table at `0x200`, `4` sectors/FAT via `fatsz16`, `512` root entries at `0xA00`, data area starting at `0x4A00`) and mounted at `/setting`.

> [!CAUTION]
> **CRITICAL HARDWARE WARNING — `DEFDET.BIN` (`5,242,880` bytes):**  
> `DEFDET.BIN` on `/dev/nflasha2` contains **factory-calibrated, body-unique image sensor defect detection and pixel calibration data** (verified byte-for-byte identical across `def`, `ext`, `now`, and `post` snapshots on the same camera). **NEVER overwrite, delete, corrupt, or cross-flash `DEFDET.BIN` between different ILCE-6700 bodies.** Losing a camera's original `DEFDET.BIN` permanently destroys its unique sensor defect map. Always maintain an offline, per-serial-number backup of `nflasha2` / `DEFDET.BIN` before performing any flash operations.

Complete 19-file inventory of `nflasha2`:

| Filename | Size (Bytes) | Container / Role |
| :--- | ---: | :--- |
| **`DEFDET.BIN`** | `5,242,880` | **Unique per-body sensor defect & pixel calibration data.** Immutable across runtime snapshots. |
| **`PSD.BIN`** | `2,895,872` | Factory static preset data (`PF` container, magic `0x00904650`, header length `0x150`, file length `0x2C3000`, digests `0xDDD197DE` / `0xDF43CFB2`, `17` sections at `0x14`, monotonic `u16` curve at `0x40`, offset table at `0xF0` with stride `0x6F70 = 28,528` B). Identical SHA-256 across all snapshots; never changes at runtime. |
| **`BACKUP.BIN`** | `2,351,065` | **Active CP Unit RAM persistence image (`BK4` container).** Flushed by the camera during clean shutdown. |
| **`BACKUP.BAK`** | `2,351,065` | Previous generation backup of `BACKUP.BIN`. |
| **`DMMCFG.BIN`** | `66,772` | DMM configuration data. |
| **`FACEREC0.BIN` .. `FACEREC2.BIN`** | `57,888` (×3) | Registered face recognition database slots (expands up to `FACEREC0-7.BIN` as faces are registered). |
| **`FACEDMY.BIN`** | `51,200` | Face recognition dummy/placeholder data. |
| **`CXD90057.DTB`** | `16,875` | Flattened Device Tree Blob for the Sony CXD90057 SoC. |
| **`ETOOLS`** | `4,096` | Factory engineering tool trace file. |
| **`ULOGIO.BIN`** | `2,852` | I/O micro-log. |
| **`KEMCO.TXT`** | `1,731` | Configuration text file. |
| **`.hasp`** | `88` | HASP state file. |
| **`UPDATER`, `appfw_infra`, `development.txt`, `mode`, `gps`** | `0` | Zero-byte flag/placeholder entries. |

### 4.2 `/setting/BACKUP.BIN` (`BK4` Container) & CP Unit Directory
The CP firmware (`cpapp-b.bin`) maintains a 19-entry **CP Unit Directory** at file offset `0xC2A5B0` (which corresponds to offset `0xE765B0` inside `nflasha8-2.00.bin`, since `cpapp-b.bin` starts at `0x24C000`). Each directory entry is 12 bytes: `{u32 key, u32 ram_addr, u32 size}`. In the static `cpapp-b.bin` file on `nflasha8`, these unit regions are all zeroes (`BSS`); at boot, the CP populates its live unit RAM from `/setting/BACKUP.BIN` on `nflasha2`.

`BACKUP.BIN` (`2,351,065` bytes) uses the **`BK4`** container format:
- Offset `0x0C`: ASCII magic `"BK4"`.
- Offset `0x40`: ASCII build identifier `"32001_06.20250524 01"`.
- Header `u32` fields: `0x333`, `0x9131`, `0x37B60`, `0xABEE5`, `0x1E6F43E`...
- Starting at offset **`0x1B0F3C`**, the CP units are stored contiguously in key order on 4-byte aligned boundaries:

| CP Unit Key | Offset in `BACKUP.BIN` | Size in `BACKUP.BIN` (Bytes) | Runtime Survey Size / Non-Zero Bytes | Structural Contents & Role |
| :--- | :--- | ---: | :--- | :--- |
| **`0x02a40000`** | `0x1B0F3C` | `4,608` | `4,608` (`1,415` non-zero) | Q8 fixed-point values (low byte often `0x00`); gain / coefficient tables. |
| **`0x02a40001`** | `0x1B2140` | `8,192` | `8,192` (`2,815` non-zero) | **Creative Look Parameter Index Table (`0x1200`) + Chroma Slots (`0x1250`, 54 slots × 64 B).** |
| **`0x02a40002`** | `0x1B4144` | `768` | `768` (`111` non-zero) | Repeating `0x0010` blocks. |
| **`0x02a40003`** | *(all-zero in dump)* | `512` | `512` (`0` non-zero) | All-zero in static backup; populated at runtime. |
| **`0x02a40004`** | `0x1B464C` | `1,280` | `1,280` (`120` non-zero) | `0x0F` marker blocks. |
| **`0x02a40005`** | `0x1B4B50` | `1,280` | `1,280` (`520` non-zero) | Structured small integers. |
| **`0x02a40006`** | `0x1B5054` | `1,280` | `1,280` (`662` non-zero) | Structured small integers. |
| **`0x02a40007`** | *(all-zero in dump)* | `512` | `1,280` / `512` (`0` non-zero) | All-zero unit. |
| **`0x02a40008`** | `0x1B5A5C` | `1,280` | `1,536` / `1,280` (`87` non-zero) | Starts with `00 11 00 0B 00 06`. |
| **`0x02a40009`** | `0x1B6060` | `1,024` | `1,024` (`55` non-zero) | Repeating `0x0100` / `0x4000` bitmaps/flags. |
| **`0x02a4000a`** | *(all-zero / 1 byte)* | *(256)* | `256` (`1` non-zero) | Contains only a single `0x19` byte. |
| **`0x02a4000b`** | `0x1B6568` | `256` | `256` (`63` non-zero) | Clean 3×3 `(x, y)` grid: `x ∈ {0x77, 0xFC, 0x180}`, `y ∈ {0x2D, 0x155, 0x282}`. |
| **`0x02a4000c`** | `0x1B666C` | `512` | `512` (`95` non-zero) | Header + sparse entries. |
| **`0x02a4000d`** | `0x1B6870` | `28,672` | `28,672` (`8,752` non-zero) | **Creative Look Parameter Index Table (`0x196`) + Color Matrix Slots (`0x1E0`, stride 768 B, 576 B active payload).** |
| **`0x02a4000e`** | `0x1BD874` | `1,792` | `1,792` (`1,230` non-zero) | Monotonically increasing small integer sequences (candidate curve table). |
| **`0x02a4000f`** | `0x1BDF78` | `512` | `512` (`203` non-zero) | Starts with `0F 09 14 16`. |
| **`0x02a40010`** | *(all-zero in dump)* | `1,280` | `512` / `1,280` (`0` non-zero) | All-zero unit. |
| **`0x02a40011`** | `0x1BE380` | `512` | `768` / `512` (`24` non-zero) | Contains only `0x00` and `0x10` bytes. |
| **`0x02a40012`** | *(all-zero in dump)* | `1,280` | `1,024` / `1,280` (`0` non-zero) | All-zero unit. |

### 4.3 CP Unit Persistence Mechanics (`saveBackup(0x02a4)` vs. `STOP_SENSER`)
A decisive forensic comparison proved how CP RAM interacts with `/setting/BACKUP.BIN`:
1. Comparing `nflasha2-post`'s `BACKUP.BIN` (captured at `07:06`) against live CP RAM read via Senser command `0x603/0x40` at `07:19` showed **zero byte differences (`diff = 0`)** across `0x02a40001` and `0x02a4000d`, whereas `nflasha2-def` (captured at `04:48`) differed by `34` and `453` bytes (`487` bytes across 136 segments).
2. However, writing directly to CP Unit RAM via `0x603/0x41` **is not automatically persistent across power cycles** unless the camera's internal backup-save path (`saveBackup(0x02a4)`) is triggered:
   - If a custom script modifies `0x02a40001` in RAM without issuing a clean `STOP_SENSER` exit (or without invoking the settings persistence path) and the user powers off, both CP RAM and `/setting/BACKUP.BIN` (`0x1B2140`) revert to factory values (`91d5e040...`) on the next boot.
   - Reliable persistence of CP Unit `0x02a40001` and `0x02a4000d` edits requires either invoking the proper settings save flow (`saveBackup(0x02a4)`) / clean service exit (`STOP_SENSER`) followed by a full power-off and USB disconnect so the body flushes CP RAM into `/setting/BACKUP.BIN`, or writing directly to `/setting/BACKUP.BIN`.
3. **User Menu Sliders Do Not Reside in CP Units:** Changing all 8 user-adjustable Creative Look sliders (Contrast, Highlights, Shadows, Fade, Saturation, Sharpness, Sharpness Range, Clarity) for `2FL` from default (`def`) to `9` (`ext`) produced **0 byte differences across all 19 CP units (`0x02a40000` .. `0x02a40011`)** inside `BACKUP.BIN` (the 1,975 bytes of `BACKUP.BIN` diff fell entirely outside the CP unit region, in header counters at `0x20–0x2C`, `0x66514–0x66634`, and `0xABAE0`). Those 8 user sliders are managed separately from the base CP chroma/matrix tables.

---

## 5. Creative Looks Architecture & FL2 / FL3 3-Layer Port

### 5.1 Native ILCE-6700 Creative Look Data Model
- **16-Slot Look Architecture (`appFw.so`):** In `appFw-2.00.so` (`.rela.dyn` at `0xE440`, size `0x1756DD0` with `1,019,710` `R_AARCH64_RELATIVE` entries), the string `VAL_setting_creative_style_plus_CREATIVE_STYLE_PLUS_STANDARD` at `0x42087AA` is referenced by the 16-byte `{char* name, 0}` dictionary starting at **`0x4926E40`** (also `0x7E6620`). It defines **10 built-in base looks** (`STANDARD`, `PORTRAIT`, `NEUTRAL`, `VIVID`, `BRILLIANT`, `FILM`, `RETRO`, `AIRY`, `BLACK_WHITE`, `SEPIA`), **6 custom slots** (`CREATIVE_BOX_1..6`), `INVALID`, and `PRM_ALL`. Immediately following at **`0x4926ED0`** are `VAL_creative_look_option_look0` .. `look15` (16 slots × 10 base names = 160 entries, 160 B per look record), corresponding directly to the 16 menu items: `ST, PT, NT, VV, VV2, FL, IN, SH, BW, SE, 1ST, 2FL, 3IN, 4SH, 5VV2, 6BW`. *(Note: The table at `0x49E34D0` previously misidentified in early notes is actually the video bitrate/recording setting table `RECORD_SETTING_600M_422_10BIT` .. `150M_420_8BIT`.)*
- **Why Menu Text Labels Cannot Be Added (`FL2` / `FL3`):** Look resource IDs occupy `1..11`, and ID `0x0C` is already taken by `BASE_ISO_SENSITIVITY_DISPLAY_ON`. Furthermore, UI strings are stored in compiled `.uxc` archives under `/usr/share/app/string_*.uxc` on `nflasha15`. While existing strings can be renamed by flashing `.uxc` files, new look enum IDs cannot be added without breaking adjacent tables. Unlike the A7C II (`ILCE-7CM2` v2.01), which shipped from the factory with dormant `FL2`/`FL3` string IDs and product locks, the ILCE-6700 v2.00 lacks those UI entries. Therefore, the A6700 port **reuses Custom Slots 5 and 6 (`5VV2` and `6BW`, `selected = 14` and `15`) when their base style is set to `ST` (`base = 0`)**, routing them to CP modes `19` (`0x13`, FL2) and `20` (`0x14`, FL3) while keeping the existing menu text/icons unchanged.
- **CP Mode Dispatcher (`cpapp-b.bin` @ `0x135B30`):** A 32-way Thumb table-branch (`tbh [pc, r0, lsl #1]` at `0x135B4C`, called from `0x135084` and `0x1350E6`) maps incoming 1-byte CP mode numbers (`1..32`) to internal parameter indices:
  - Modes `15 / 16 / 17 / 18` (`0x0F / 0x10 / 0x11 / 0x12`) map to parameter indices `45 / 46 / 47 / 48` (`0x2D / 0x2E / 0x2F / 0x30`).
  - Modes **`19` (`0x13`) and `20` (`0x14`) already have native dispatch stubs in A6700 `cpapp-b.bin`** at `0x135C9E` and `0x135CB0` (`movs r0, #4` / `#5`; `strb r0, [r1, #2]`, then loading Unit `0x02a40001`), referencing parameter indices **`55` and `56`**.
- **CP Unit Slot Mapping (`0x02a40001` & `0x02a4000d`):**
  - `0x02a40001` (`8,192` B): Parameter index table at `0x1200` (1 byte per parameter); Chroma records at `0x1250 + slot * 64` (each 64 B = 32 `int16`, comprising 24 active values `3×8 cc1_int16` + 8 trailing zeroes; 54 total slots; slots `0..21`, `28`, `29`, `32..39` are non-zero in factory firmware).
  - `0x02a4000d` (`28,672` B): Parameter index table at `0x196`; Color Matrix records at `0x1E0 + slot * 768` (first 576 B = 3 endpoints × 16 × 6 `int16`; slots `0..19`, `32`, `33` are non-zero in factory firmware; slots `20..31` are empty/all-zero).
  - Live hardware probing confirmed factory slot assignments: **Slot 5 = `VV2`**, **Slot 6 = `PT`**, **Slot 8 = `FL` (shared with `2FL`)**, **Slot 9 = `SE`**.
  - Note on `cpapp-b.bin` Initialization Block `[0xFBF000, 0x11002B8)` (length `0x001412B8` stored at `0x20140`, followed by `0x10000` bytes of zero padding): Contains 9 identity tone curves of `1,024` B each at `0xFE0B50 .. 0xFE2B50` (stride `0x400`, 61 monotonic `u16` points `0x0000..0xFFFF` followed by `0xFF`). Those 9 static ramps are unused identity placeholders; the actual tonal look of FL2/FL3 is driven by the **42-entry CP mode tables in `cpapp-b.bin` combined with the 8 per-slot parameters in the CP units**.

### 5.2 Why RAM-Only CP Patching Is Insufficient vs. Full 3-Layer Architecture

| Approach | Target Carrier(s) | Persistence & Scope | Visual / Functional Outcome |
| :--- | :--- | :--- | :--- |
| **RAM-Only CP Unit Patching (Route C)** | Live CP RAM (`0x02a40001` / `0x02a4000d`) via Senser `0x603/0x41` | **Volatile** (reverts on power-off unless flushed via `saveBackup(0x02a4)` / `STOP_SENSER`). Modifies only chroma/matrix of an existing slot (e.g., overwriting Slot 8 `FL` with FX2 `FL2` donor chroma/matrix). | **Visually indistinguishable from in-camera sliders.** Without the CP mode curves, gamma tables, and 8 per-slot look parameters in `cpapp-b.bin`, altering only the chroma (`64` B) and matrix (`576` B) tables produces a simple saturation shift equivalent to the standard menu saturation slider. |
| **RAM-Only AP COW Patching** | Live `appFw.so` process memory via `/tmp/jiritsu/libJit.so` | **Volatile** (`MAP_PRIVATE` copy-on-write; disappears completely on power-off). | Useful only for pre-flash behavioral verification. Cannot persist across reboots and cannot update `/cp/cpapp-b.bin` mode tables loaded by the CP at cold power-on. |
| **Full 3-Layer Persistent Port (Layers C + B + A)** | **Layer C:** CP Units `0x02a40001` & `0x02a4000d` (`BACKUP.BIN`)<br>**Layer B:** `/cp/cpapp-b.bin` (`nflasha8`)<br>**Layer A:** `/usr/lib/appFw.so` (`nflasha15`) | **Fully Persistent** across cold boots and battery removal. | **True FL2 / FL3 rendering pipeline.** Reuses Custom Slots 5 & 6 (`base=ST`, `selected=14/15`), outputs CP modes `19` and `20`, loads dedicated FL2/FL3 curve/gamma/mode descriptors from `cpapp-b.bin`, and applies dedicated chroma (Slot 23) and matrix (Slot 25) tables plus 8-parameter look profiles. |

### 5.3 The 3-Layer FL2 / FL3 Persistent Implementation

| Layer | Carrier Path | Carrier Size | Target Offset / Location | Patch Size | Activation Requirement |
| :--- | :--- | ---: | :--- | ---: | :--- |
| **Layer A** (AP Mode Converter) | `/usr/lib/appFw.so` (`nflasha15`) | `89,027,992` B | File offset / RVA **`0x34E5604`** (inside function starting at `0x34E55F0` / prologue `0x34E54AC`) | **`112` B** (28 AArch64 instructions, in-place; `p_filesz` unchanged at `0x4488EED`) | Cold boot |
| **Layer B** (CP Mode Data & Tables) | `/cp/cpapp-b.bin` (`nflasha8`) | `17,892,024` B | **33 windows** (`delta/cp.delta`, largest at `0x10D02B8` = `3,872` B) + optional `selector0` shim at `0x135F0A` (`2` B) | **`9,536` B** delta package (**`4,456` B** total window write, **`2,080` B** net byte change) | **Full power-off (battery removal)**; warm reboot still reads old CP state |
| **Layer C** (CP Color Parameter Units) | `0x02a40001` & `0x02a4000d` (persisted to `/setting/BACKUP.BIN` on `nflasha2`) | `8,192` B / `28,672` B | Parameters `55` / `56` -> **Chroma Slot `23`** (FL2) & **Matrix Slot `25`** (FL3) | **`911` B** (`71` B in `0x02a40001` + `840` B in `0x02a4000d`) | Next boot after clean power-off (with USB disconnected so `saveBackup(0x02a4)` writes `BACKUP.BIN`) |

#### Layer A Details: 112-Byte Converter Patch (`/usr/lib/appFw.so` @ `0x34E5604`)
The stock converter (`w1 = base` `0..9`, `w0 = selected`) checks `cmp w1, #9; b.hi 0x34E5674`, looks up a 10-entry byte table at `0x40B6024` (`12 00 02 04 06 08 0a 0c 0e 10`), and performs a computed jump (`br x0`) to load one of the 10 stock CP mode IDs (`0→0, 1→3, 2→2, 3→1, 4→0x10, 5→0x0F, 6→0x11, 7→0x12, 8→5, 9→0x0D`) into `[x2]`.

The 112-byte replacement at `0x34E5604` replaces the computed jump with direct comparisons for `base == 0` (`ST`) and `selected == 14` (`0x0E`, Custom 5) or `selected == 15` (`0x0F`, Custom 6), plus an inline 12-byte lookup table at relative offset `+0x3C`:

```asm
; /usr/lib/appFw.so RVA 0x34E5604 (112 bytes)
0x00  cmp   w1, #9
0x04  b.hi  #0x34E5674            ; base > 9 -> invalid look exit
0x08  cbnz  w1, #0x34E5620        ; base != 0 -> use inline lookup table
0x0c  cmp   w0, #0xe              ; selected == 14 (Custom Slot 5) ?
0x10  b.eq  #0x34E5630            ; -> output CP mode 19 (0x13 = FL2)
0x14  cmp   w0, #0xf              ; selected == 15 (Custom Slot 6) ?
0x18  b.eq  #0x34E5638            ; -> output CP mode 20 (0x14 = FL3)
0x1c  adr   x0, #0x34E5640        ; inline 12-byte table address (0x34E5604 + 0x3c)
0x20  ldrb  w0, [x0, w1, uxtw]    ; w0 = table[base]
0x24  strb  w0, [x2]
0x28  ret

0x2c  mov   w0, #0x13             ; 19 = FL2 (at 0x34E5630)
0x30  b     #0x34E55FC
0x34  mov   w0, #0x14             ; 20 = FL3 (at 0x34E5638)
0x38  b     #0x34E55FC

0x3c  .byte 0x00,0x03,0x02,0x01,0x10,0x0f,0x11,0x12,0x05,0x0d,0x00,0x00
0x48  nop                         ; 10x NOP padding through 0x6c (112 B total)
```
- **Write sequence:** `remount /usr rw` -> write 112 B at `0x34E5604` -> `fsync` -> readback 112 B -> `remount /usr ro` -> verify via `O_DIRECT`.
- **Prohibition:** Once `/usr/lib/appFw.so` is patched on disk, **do not** run the RAM patch or `--probe` (running `--probe` on a patched file redirects Custom 6 to BW mode 5, creating a false "C6 is monochrome" symptom).

#### Layer B Details: 33-Window CP Delta (`/cp/cpapp-b.bin`) & `selector0`
Because the `/cp` FAT12 partition (`nflasha8`) is ~24 MB with only ~3 MB free space, the 17.9 MB `cpapp-b.bin` file cannot be uploaded whole. Instead, an in-place delta (`delta/cp.delta`, `9,536` B, header magic `"A6700D01"`, `version=1`, `count=33`) updates 33 windows totaling `4,456` bytes (`2,080` bytes net diff), verifying `before` bytes prior to writing and `after` bytes upon completion:
- **5 Instruction Windows (4 bytes each):**
  - `0x317C70`: `msub w0, w22, w13, w28` -> `msub w0, w22, w29, w28`
  - `0x318596`: `add w0, w22, #0x37c` -> `add w0, w22, #0x77c`
  - `0x3185E4`: `add w0, w22, #0x37c` -> `add w0, w22, #0x77c`
  - `0x3186C6`: `adr x0, #0x33451E` -> `adr x0, #0x35451E`
  - `0x9B2DA6`: `add w0, w22, #0x37c` -> `add w0, w22, #0x77c`
- **28 Data Windows:** Including the main appended mode/curve/gamma block at `0x10D02B8` (`3,872` B, `1,682` B changed), a secondary table at `0x10D11D8` (`168` B), and 26 smaller descriptor fields (`2–142` B). Both the **42-entry selectable mode table** (which determines whether the CP accepts switching to modes 19/20) and the **active mode parameter descriptors** (which define the curves/gamma applied upon switching) must be updated together; if they diverge, the camera either ignores the switch or works once and reverts after a cold boot.
- **Optional `selector0` Patch (`0x135F0A`, 2 bytes):** Changes `00 20` (`movls r0, #0`) to `00 BF` (`NOP`), disabling a movie-only gamma shim normalization that otherwise pulls still-image parameters back to selector 0. *Rollback constraint:* If `selector0` is applied on top of the 42-entry candidate, you **must** revert `selector0` (`00 BF -> 00 20`) before running the 33-window `cp.delta` rollback, otherwise preflight fails with `before_mismatch`.

#### Layer C Details: CP Units (`0x02a40001` & `0x02a4000d`)
Writes `71` B to `0x02a40001` (binding parameter `55`/`56` and populating empty Chroma Slot `23` for FL2) and `840` B to `0x02a4000d` (binding parameter `55`/`56` and populating empty Matrix Slot `25` for FL3), with default 8-parameter acceptance values: **Contrast `0`, Highlights `0`, Shadows `0`, Fade `1`, Saturation `0`, Sharpness `4`, Sharpness Range `3`, Clarity `1`** (Base `ST`). Validated via `saveBackup(0x02a4)` and cold-boot readback, yielding distinct tone curves in fixed-exposure test shots (Mean luminance: `ST = 80.1`, `C5/FL2 = 93.6`, `C6/FL3 = 94.9`; `C5 vs C6` MAD = `3.60–3.66` vs noise floor `1.27–1.41`, with shadow R `-3.8` and highlight R `+5.0` crossover proving distinct tonal curves rather than an exposure offset).

#### Mandatory Execution & Rollback Ordering
- **Installation Order (`C -> B -> A`):** Always apply from lowest risk to highest risk:
  1. **Layer C** (settings data only; easiest to restore).
  2. **Layer B** (in-place CP range replacement with strict `before`/`after` guards; requires full battery pull to load).
  3. **Layer A** (critical AP boot path; a corrupted `/usr/lib/appFw.so` prevents the main application and Jiritsu service from starting).
  Verify each layer independently before proceeding to the next.
- **Rollback Order (`A -> B -> C`):** Reverse of installation (`A -> B [revert selector0 first if applied] -> C`), followed by a full battery-pull cold boot and full-file SHA-256 verification.

---

## 6. Cine EI & Cine EI Quick Implementation

### 6.1 Stock Firmware Limitations on ILCE-6700 v2.00
The underlying Cine EI and Cine EI Quick imaging pipeline already exists in `/usr/lib/appFw.so` v2.00—and the internal `set_log_shooting` setter natively accepts and persists values `2` (`Cine EI Quick`) and `3` (`Cine EI`) to flash across reboots—but is blocked at three distinct layers:
1. **Layer 1 (Log Shooting Menu Options):** The Log Shooting menu row only enables `Off` (`0`) and `Flexible ISO` (`1`). The product-class capability columns, availability bytes, and item state bytes for `Cine EI Quick` (`2`) and `Cine EI` (`3`) are disabled.
2. **Layer 2 (Base ISO & Exposure Index UI Panels):** Even if Log Shooting is set to `2` or `3`, a set of ~7 support flags and ~114 pairs of prohibition counters and restriction bytes mark Base ISO (`LOW`/`HIGH`) and the Exposure Index (EI) ladder (`~26` steps starting from EI `160`) as unsupported, causing the EI readout to display the invalid sentinel **`—`**.
3. **Layer 3 (HIGH Base ISO Calculation Anchor):** While the menu range for `HIGH` Base ISO is `640–10000` (anchored to Base ISO `2500`, index `19`), two internal `HIGH` base calculation anchor copies are hardcoded to index **`26` (`ISO 12800`, FX3/ZV-E1 full-frame high base)**. Because the menu range and calculation anchor mismatch, selecting EI `640`, `1600`, or `2500` in `HIGH` base fails, underexposes severely, or produces a **black screen**.

### 6.2 The 3-Layer Cine EI Architecture & Diagnostic Triage
Applying and verifying Cine EI must strictly follow the **Layer 1 -> Layer 2 -> Layer 3** sequence (and reverse **Layer 3 -> Layer 2 -> Layer 1** for rollback), because each layer corresponds to an isolated failure symptom:
- **Layer 1 incomplete:** `Cine EI Quick` and `Cine EI` do not appear in the Log Shooting menu (or appear grayed out if only the capability column is changed without the availability and item-state bytes).
- **Layer 2 incomplete:** `Cine EI` can be selected in the menu, but the Base ISO / EI panel remains locked and displays **`—`**. (Note: Prohibition counters and flags come in pairs; modifying only one side corrupts exclusion logic for other shooting modes).
- **Layer 3 incomplete:** The Base ISO / EI panel opens and switches between `LOW` and `HIGH`, but selecting `HIGH` Base ISO (`2500`) results in invalid EI selections or a **black screen** (which also occurs if only one of the two `HIGH` anchor copies is updated).

### 6.3 Runtime RAM Patch (Steps 0–8) vs. Persistent Flash Patch (V3)

#### Runtime RAM Patch (`rampatch`, Steps 0–8)
Modifies live `appFw.so` process memory (`runtime_addr = appfw_base + ELF_VA`) without touching `/usr/lib/appFw.so` or flash:

| Step | Function | Target ELF VAs (`appFw-2.00.so`) | Modification Details |
| :--- | :--- | :--- | :--- |
| **Step 0** | UI Baseline & Bottom Bar EI Label | `0x38180DA` + 99 UI descriptor windows | Display bit at `0x38180DA`: `00 -> 01`. Required by Step 2. |
| **Step 1** | Log Shooting 4-Item Menu Unlock | Log value nodes `v3`/`v4` (10 product-class columns each) + runtime `persist_unit` (via PID `0x467`) | Capability columns `0 -> 1`; Quick availability byte `persist_unit + 0xB`: `1 -> 0`; Cine EI availability byte `persist_unit + 0xC`: `1 -> 0`; item state `0 -> 1`. Does not invoke `set_log_shooting`. |
| **Step 2** | Base ISO / EI Panel Unblock | 6 PID descriptors (`0x467` @ `0x48B4950`/parent `0x8D36D64`/excl `695`; `0x506` @ `0x48ADD80`/`0x8D379A0`/`699`; `0x507` @ `0x48C2190`/`0x8D379B0`/`1126`; `0x508` @ `0x48DCE88`/`0x8D379D8`/`1123`; `0x509` @ `0x48DA460`/`0x8D37A00`/`1124`; `0x50A` @ `0x48DCF68`/`0x8D37A28`/`1125`) | Clears 7 support flags and **114 `{counter, flag, flag_slot}` pairs** (e.g., PID `0x467` node `9713`: counter `0x8CFF884`, flag `0x8D36D67`, slot `0x48B4970`; node `9714`: `0x8CFF888`, `0x8D36D68`, `0x48B4978`; PID `0x506` node `699`: `0x8CF6BAC`, `0x8D379A0`, `0x48ADD80`). Preserves 1 non-Cine-EI restriction each on Switch/Quick EI. |
| **Step 3** | HIGH Base ISO Anchor (`12800 -> 2500`) | **`0x8D915E8`** & **`0x8D915EC`** (`u32` pair) | Both copies changed from **`26`** (`1A 00 00 00`, ISO 12800) to **`19`** (`13 00 00 00`, ISO 2500). |
| **Step 4** | Header Title Base Ladder Indices | `0x2A02CE4`, `0x2A02D6C`, `0x2C55DDC`, `0x2C55E64` | Replaces `ldr w1, [x0, #off]` with immediate loads: `0x2A02CE4` & `0x2C55DDC` -> `mov w1, #7` (`E1 00 80 52`, Base 800); `0x2A02D6C` & `0x2C55E64` -> `mov w1, #12` (`81 01 80 52`, Base 2500). Displays `N=800` / `N=2500`. |
| **Step 5** | EI Range, HIGH Reload & Derived Values | Code sites: `0x2CA6838` (`B` to island), `0x2EF2624` (`B` to island), `0x3082218` (`mov w21, #0x13`), `0x31856AC` (`mov w1, #0x13`), `0x319F748` (`mov w1, #0x13`) + 27 data records (`0x8D915C0..0x8D91790`) | Enforces legal ladder indices: Base 800 = `1..13`, Base 2500 = `6..18`, Quick = `1..18`, Quick threshold = `6..14`. Updates `anchor19_a/b` (`0x8D915E8/EC`: `26->19`), `global_ei_a/b` (`0x8D915C0/C4`), `lat_auto_a/b` (`0x8D91754/58`), `lat_low_a/b` (`0x8D91770/74`), `lat_high_a/b` (`0x8D9178C/90`). |
| **Step 6** | Standard ISO Dial -> EI Adjustment | `0x223A618` (4 B) | Redirects `BL` target from `70 6F FF 97` (`0x97FF6F70`) to native ISO/EI handler `9B 6F FF 97` (`0x97FF6F9B`). |
| **Step 7** | Live View Bottom ISO Touch Bar -> EI | `0x292CBA0`, `0x19DB9D4`, `0x292CAA4` + 80 B code island | Branches to 80 B island checking item `0x167`, permitting `0x16D..0x16F`, setting focus to `0x173`. |
| **Step 8** | Base Request Snapshot Hook | **`0x3304D0C`** (`60 F2 01 B9 -> B9 10 46 14`) & **`0x3300D44`** (`60 0A 02 B9 -> DF 20 46 14`) + 560 B code island | Branches to 560 B island to override normal/AUTO ISO in video Cine EI / Quick request snapshots with current Base ISO (`LOW=800`, `HIGH=2500`). |

#### Persistent Flash Patch (Cine EI V3 on `/usr/lib/appFw.so`)
Unlike FL2/FL3 Layer A (which fits in 112 B in-place), Cine EI V3 appends code to the end of the `RX` segment and therefore modifies the ELF Program Header:
- **Baseline Chain:** Stock AP (`89,027,992` B, `p_filesz = 0x4488EED`) -> **FL23 Baseline AP** (Stock + 112 B converter at `0x34E5604`, `p_filesz = 0x4488EED`) -> **Cine EI V3 AP** (FL23 Baseline + **211 segments / `827` bytes** total, or 209 segments / `823` bytes relative to FL23 Baseline; expands `p_filesz` and `p_memsz` at ELF offset `0x60`/`0x68` from **`0x4488EED` to `0x4489230`**).
- **V3 Segment Breakdown (211 segments, 827 bytes):**
  - `static_island`: 114 segments (`652` B) — Main appended AArch64 code island in extended `RX` tail (`0x4489190–0x4489230`).
  - `ui_source`: 63 segments (`63` B) — UI column/slot/parent descriptors.
  - `native_code`: 17 segments (`65` B) — In-place instruction hooks (including entry hooks at `0x3304D0C` and `0x3300D44`).
  - `support_source`: 7 segments (`7` B) — Support state flags.
  - `compiled_default`: 4 segments (`4` B) — Compiled default anchors.
  - `rx_tail_island`: 2 segments (`30` B) — RX tail epilogue (fixes the zero-filled tail holes that caused instruction-fetch crashes in v1/v2).
  - `footer`: 2 segments (`2` B) — Footer fields.
- **Mandatory V3 Flashing & Rollback Sequence:**
  1. Run read-only preflight across all 211 segments (`preflight = 211/211`).
  2. Backup and **zero the 512-byte WBI2 header on `/dev/nflasha5`** (`wbi.py clear`), then perform a **full power-off and battery removal** so the camera cold-boots (`ssboot state = idle`).
  3. Remount `/usr` read-write (`MS_REMOUNT`), write the 827 bytes in strict order (**appended code islands first -> branch/hook instructions second -> ELF Program Header `0x4489230` last**), call `fsync`, verify 827-byte readback, and remount `/usr` read-only.
  4. Verify physical flash contents using **`O_DIRECT`**, then perform a **full power-off cold boot**.
  5. **Two-Stage Rollback:** First reverse-write the 827 bytes (and revert `p_filesz`/`p_memsz` at `0x60`/`0x68` from `0x4489230` back to `0x4488EED` via `apfl23.py`) to return to the FL23 Baseline; second, restore the 512-byte WBI2 header backup (`wbi.py restore`) and perform a full battery-pull cold boot. (Note: If the user selected `Cine EI` in the menu while running, the stock setter persisted Log mode `2`/`3` into flash settings; switch Log Shooting back to `Off` or `Flexible ISO` before rolling back).

---

## 7. Known Firmware Quirks: `FTPNSEND.DAT` Queue Lock Forensic Analysis & Recovery

### 7.1 Symptom Reproduction
When the ILCE-6700's built-in FTP Transfer feature is enabled (unlocked via 242 static capability flags in `a6700-2.00.json`), users experience a deterministic, repeatable state-machine lockup (reproduced 3× consecutively on hardware):
1. **First File Succeeds, Second File Hangs:** After connecting to an FTP server, the **1st photo transfers cleanly**, but the **2nd photo hangs indefinitely** in the `"Transferring..."` (`正在通过FTP传输该影像。`) state.
2. **Canceling Disables the Entire FTP Menu:** If the user cancels the stuck transfer, the **`FTP Function` (`FTP功能`) menu item immediately grays out** and becomes unselectable, displaying `"This function is currently disabled."` (`此功能当前被禁止。`).
3. **Normal Power Off Locks Out All Transfers:** If the camera is turned off normally via the power switch and turned back on, **zero photos can be transferred** (and the menu item remains grayed out if previously canceled).
4. **Battery Removal Restores Exactly One Transfer:** Removing the battery for ~10 seconds and cold-booting allows **exactly 1 photo** to transfer again, after which the cycle repeats at step 1.

### 7.2 Exclusion of Unlock Patch Errors
Forensic audit of the 242 FTP edits in `third_party/a6700_unlock/data/a6700-2.00.json` (`152` in WBI `nflasha5` totaling `151` B, `90` in `appFw.so` totaling `89` B, `0` in CP) confirms that **every single edit is a `0x00 -> 0x01` static product capability / menu visibility flag**. Not a single byte modifies executable code logic:
- In `appFw-2.00.so`'s sparse 8-byte parameter table starting at offset `0x3F17524` (`{u32 param_id, u32 value}`), parameters `0x5A5` (FTP power switch), `0x5A6` (connection method), `0x5A8` (server), `0x5AA` (auto transfer), and `0x5AC..0x5B0` (still format / target / power save) are all enabled (`value = 1`).
- **Parameters `0x5A7`, `0x5A9`, and `0x5AB` do not exist anywhere in the ILCE-6700 parameter table** (they are completely absent, not set to `0`), ruling out any "missed parameter ID" hypothesis.
- `appFw-2.00.so` contains Sony's complete stock FTP engine (`65` exported symbols in the `mpr` module including `_ZN3mpr4file17TransferStillFileERNS0_24transferStillFileInParamEPNS0_25transferStillFileOutParamE` / `mpr::file::TransferStillFile`, plus `1,303` unique `"FTP"` strings in `.rodata` covering `FTP_ERROR_CONNECT_*`, `FTP_CONNECTION_ERROR_TYPE_*`, `FTP_NETWORK_ERROR_TYPE_*`, and `INFRA_NOTIFY_FTP_ERR_*`). This explains why the first image always transfers normally.

### 7.3 Reverse-Engineering the `FTPNSEND.DAT` Queue & `model::sequence_ftp_transfer` State Machine
Static disassembly of `appFw-2.00.so` (`VA == file_offset`) traced the persistence queue and state machine to the `model` layer:
- **On-Card Queue File (`%c:%s/SONY/FTPNSEND.DAT`):**
  - Format string located in `.rodata` at **`0x4080245`**, with 4 code cross-references: **`0x325EE68`**, **`0x32627A0`**, **`0x3265384`**, and **`0x32654D0`**.
  - **Path Constructor (`0x325EDBC`):** Checks `ldr w20, [x0, #0x28]` (skips if `0`, media not ready); reads slot number via `ldrb w3, [x0, #0x19]`; prepends `/PRIVATE` (`.rodata` `0x406FD2`) when media type `== 3`, forming `PRIVATE/SONY/FTPNSEND.DAT` on the SD card.
  - **`load_ftp_transfer_list_from_media` (`0x32627A0`):** Allocates an `800,000`-byte (`0xC3500`) read buffer and iterates over the file in **8-byte records**, adding each entry to the transfer list. Retries 3 times on failure before logging `"$s() FTP Transfer file is Not found."`; on success logs `"[ftp_transfer]added ftp_transfer_list size: %d"` (`.rodata` `0x408025D`, xref `0x3262960`).
  - **`save_ftp_transfer_list_to_media` (`0x3265384`):** Persists the in-memory transfer queue back to the SD card, logging `"[ftp_transfer]save to media size = %d, slot1 = %s, slot2 = %s"` (`.rodata` `0x4080207`, xref `0x32653CC`).
- **Model State Machine & Methods (`.rodata` `0x407F000–0x4083000` & `0x4367xxx`):**
  - Classes: `model::ftp_transfer_state_t` (`N5model20ftp_transfer_state_tE`), `model::sequence_ftp_transfer` (`N5model21sequence_ftp_transferE`), `model::sequence_acquire_ftp_transfer_confirmation`, `model::release_lock_t`.
  - Methods: `exec_transfer()`, `write_to_file`, `read_from_file`, `remove_from_media`, `start_ftp_transfer()`, `resume_ftp_transfer()`, `set_reconnect_timer(model::ds_ftp_transfer_cmp_info_t)`, `schedule_transfer_contents()`, `do_event(model::ds_ftp_transfer_event_t)`, `pop_event()`, `ftp_function_on/off/restart`, `ftp_update_status`, `ftp_transfer_stop_cmp`.
  - Model Parameters (`PRM_*` / `VAL_*`):
    - `PRM_setting_ftp_function` (`0x40F2C05`): `FTP_FUNCTION_ON` (`0x425BF79`) / `FTP_FUNCTION_OFF` (`0x425BFA2`).
    - `PRM_ftp_transfer_state` (`0x40F2C1E`, values at `0x425BFED–0x425C29C`): `FTP_TRANSFER_STATE_STANDBY_CONNECTED`, `TRANSFERRING_CONNECTED`, `TRANSFERRING_CONNECTING`, etc.
    - `PRM_ftp_transfer_canceling` (`0x40F3333`): `FTP_TRANSFER_NOT_CANCELING` / `FTP_TRANSFER_CANCELING`.
    - `PRM_ftp_stopping` (`0x40F2BF4`), `PRM_ftp_transfer_re_throwing` (`0x40F2837`), `PRM_ftp_transfer_for_exclusion` (`0x40F2FF5`: per-image state `NOT_TARGET` / `RESERVED` / `COMPLETE` / `FAILED`).
  - Internal Runtime DB Columns (`.rodata` `0x43944B2–0x4394710`, alongside `ftp_stop_wait_cv` and `ftp_stop_wait_mutex`): `ftp_function_internal_state`, `is_transferring_infra_ftp`, `is_ftp_stopped_proc_waiting`, `ftp_connection_error_count`, `is_ftp_connect_wait_comp`, `ftp_disconnecting_state`, `is_ftp_func_temporary_off`, `ftp_transfer_list_add_state`, `is_ftp_transfer_list_full`, `is_ftp_transfer_content_add_processing`, `ftp_setting_save_read_state`.

#### Reconstructed Two-Stage Fault Chain
1. **Queue Stall After Image 1:** When the 1st transfer completes (`INFRA_NOTIFY_FTP_TRANSFER_CMP`), `model::sequence_ftp_transfer` fails to transition `PRM_ftp_transfer_state` out of `TRANSFERRING_*` back to idle (or `ftp_transfer_list_add_state` / `ftp_transfer_condition_result` blocks scheduling of the 2nd 8-byte record).
2. **Cancel -> Temporary Function Lockout:** Canceling the hung transfer triggers `PRM_ftp_transfer_canceling = CANCELING` and `INFRA_NOTIFY_FTP_ERR_TRANSFER_CANCELED`, setting `is_ftp_func_temporary_off` (or leaving `is_ftp_stopped_proc_waiting` asserted), which causes `setting_ftp_function` to evaluate as restricted (`"This function is currently disabled."`).
3. **Clean Shutdown Flush vs. Battery Pull:** A normal power-off flushes the dirty queue/state (`save_ftp_transfer_list_to_media` to `PRIVATE/SONY/FTPNSEND.DAT` and/or runtime snapshot state to flash). On the next normal boot, `load_ftp_transfer_list_from_media` reloads the unfinished queue entry or locked state, preventing even the 1st image from scheduling. Physically pulling the battery aborts the shutdown flush (or forces a clean cold initialization), allowing 1 transfer before stalling again.
4. **Catalog Digest Constraint (`backup.py:288` & `device_profile.py:33`):** Why the vendor catalog (`a6700-2.00.json`) was not edited to add this warning: `a6700_unlock` computes `catalog.digest` via canonical SHA-256 (`json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`). Modifying even a single character in `a6700-2.00.json` changes `catalog_sha256` and invalidates all existing user `.a6700backup` files (`41,582`-byte sparse snapshots). Therefore, the FTP warning is surfaced in the GUI shell (`src/a6700win/notices.py` & `FeatureRow` in `widgets.py`).

### 7.4 Diagnostic Verification & Step-by-Step User Recovery Procedure

#### Forensic Discrimination Test (Without Pulling the Battery)
When `FTP Function` grays out or hangs on the 2nd image, remove the SD card and inspect `PRIVATE/SONY/FTPNSEND.DAT` on a computer:
- **File is missing or `0` bytes:** The 2nd image never entered the persistent queue; the stall occurred during queue insertion (`ftp_transfer_list_add_state`).
- **File contains multiples of `8` bytes:** The queue holds valid 8-byte item records, proving the stall is in the dispatch/condition engine (`ftp_transfer_condition_result`).
- **Delete `PRIVATE/SONY/FTPNSEND.DAT` and reboot the camera (without pulling the battery):** If `FTP Function` becomes selectable again, the cross-reboot lock carrier is strictly the SD card queue file. If it remains grayed out until the battery is pulled, the lock flag (`is_ftp_func_temporary_off`) is being snapshotted to internal flash on normal shutdown.

#### Ordered Recovery & Workaround Steps
1. **Check On-Screen Status Text:** Distinguish between a transfer stall (`"Transferring this image via FTP."` / `"Cannot execute during FTP transfer."`) and a network drop (`"Cannot transfer to FTP server: Reconnecting..."`).
2. **Delete the SD Card Queue File:** Mount the SD card on a PC and delete **`PRIVATE/SONY/FTPNSEND.DAT`** to clear backlogged 8-byte transfer records.
3. **Remove the Battery for 10 Seconds:** Power off, remove the battery for at least 10 seconds, reinsert, and power on to clear the latched runtime state without triggering a dirty shutdown writeback.
4. **Wait for Watchdog Timers (2–3 Minutes):** Allow `INFRA_NOTIFY_FTP_TRANSFER_PROGRESS_TIMER_EXPIRED`, `_FTP_RETRANSFER_TIMER_EXPIRED`, or `_FTP_POWER_SAVE_TIMER_EXPIRED` to time out before canceling or powering off.
5. **Disable Auto-Transfer (`0x5AA`):** Turn off Automatic FTP Transfer (`0x5AA`) and transfer images manually one at a time.
6. **Turn Off FTP Function Prior to Power-Off:** Before switching the camera off, manually set `FTP Function` to `Off` while the state machine is still idle so a clean idle state is written on shutdown.
7. **Swap SD Cards:** Test with a freshly formatted SD card to rule out corrupted `PRIVATE/SONY/FTPNSEND.DAT` sectors.
