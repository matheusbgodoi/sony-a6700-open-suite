# 05 — Platform Setup: Windows 10/11, macOS (Apple Silicon M1–M5), Linux & Android OTG

## 1. Windows 10 / 11 x64

### Why One `WinUSB` Setup Covers Everything Here
In earlier standalone projects, Windows users had to juggle `WinUSB` (for `Powerful6700` / `Sony-Open-Gate-Lab`) and `libusb-win32` via Zadig (for `ArcaneLantern` / `Mehanna98`), and often got stuck when the camera switched from Mass Storage (`054C:0E76`) into Service Mode (`054C:0336` — Device Manager *Code 28: Driver not installed*) while PyUSB cached a stale USB context.

`sony-a6700-open-suite` solves both problems:
1. **`windows\00_Setup_WinUSB_Driver.cmd`** runs bundled `libwdi` (`wdi-simple.exe`) once as Administrator:
   - Binds Microsoft's inbox **`WinUSB`** driver to `054C:0E76` (`Sony A6700 - Storage`),
   - Authenticates Round 1 (`START_SENSER`) so the camera automatically switches to **`054C:0336`**,
   - Binds **`WinUSB`** to `054C:0336` (`Sony A6700 - Service`), and cleanly returns to `054C:0E76`.
2. **`usb_probe.get_fresh_libusb_backend()`** creates a fresh `libusb-1.0` context across every USB transition, so **ordinary non-admin PowerShell/CMD sessions** can run backups and RAM injections seamlessly from then on!

### How to Restore Normal Windows Explorer SD Card Drive Letters Anytime
While `WinUSB` is bound to `054C:0E76`, Windows hides the camera's removable drive letter (`E:\`) from File Explorer so `libusb` has exclusive bulk access. To use your camera as a normal USB card reader again:
- **Fastest way (zero changes):** Switch the camera's menu from `Mass Storage` to **`MTP`** when transferring photos over cable (Windows uses its standard MTP driver for `054C:0E77` while keeping `WinUSB` ready on `054C:0E76` for modding!), OR pop the SD card into a UHS-II reader.
- **Full uninstall of `WinUSB` on `054C:0E76`:** Open **Device Manager** → under *Universal Serial Bus devices*, right-click **`Sony A6700 - Storage`** → **Uninstall device** (check *Attempt to remove the driver for this device*) → unplug and replug USB. Windows immediately restores its default `USBSTOR` Mass Storage driver.

---

## 2. macOS (Apple Silicon M1 / M2 / M3 / M4 / M5 & Intel)

macOS requires **zero third-party USB drivers or kexts**!
1. Ensure Python 3.10+ is available (`xcode-select --install` or Homebrew `brew install python`).
2. Connect the ILCE-6700 in **Mass Storage (MSC)** mode. *(If Finder mounts the `A67` / `PMHOME` volumes on your Desktop, eject them in Finder first so `macos` releases exclusive block lock, or let `sudo` detach the driver).*
3. Run:
   ```bash
   chmod +x macos/a6700_open_suite.command
   ./macos/a6700_open_suite.command
   ```
   macOS prompts for your Administrator (`sudo`) password so `libusb-1.0` (bundled automatically via the `libusb-package` wheel on `arm64`) can claim the USB interface from `IOUSBMassStorageDriver`.

---

## 3. Linux (`x86_64` & `aarch64` / Raspberry Pi)

```bash
sudo apt install libusb-1.0-0 python3-venv
# Optional udev rule for rootless USB access:
echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="054c", MODE="0660", GROUP="plugdev"' | sudo tee /etc/udev/rules.d/70-sony-a6700.rules
sudo udevadm control --reload-rules && sudo udevadm trigger
```

---

## 4. Field Injection Without a Laptop (Android USB-C OTG)

Because Tier 1 RAM patches clear whenever you swap a dead NP-FZ100 battery on location, you have two ultra-portable field options:
1. **USB-C PD Power Bank / Dummy Battery:** Keep a small USB-C PD bank plugged into the a6700 while swapping or shooting so the camera never loses power.
2. **Android Phone + USB-C to USB-C Cable (~10 seconds):**
   - Set **`MENU → Setup → USB → USB Power Supply → Off`** and **`USB Connection Mode → Mass Storage`**.
   - Either use **[ArcaneLantern's `A6700-OpenGate.apk`](https://github.com/ArcaneLantern/a6700-open-gate-test)** (select **`open_gate_contributed_apply` `M19`** for rock-solid stability!) or run `sony-a6700-open-suite` from **Termux + Termux:API USB** over OTG!
