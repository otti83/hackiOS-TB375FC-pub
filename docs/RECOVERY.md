# TB375FC recovery procedure (restoring boot_a to stock)

This is the procedure for restoring the stock `boot_a` when the device no longer boots with an image written to `boot_a` (boot loop, or the screen stays dark).
It succeeded on real hardware on 2026-11-28: Android booted, and the written-back content matched stock (sha256).

**There are two recovery methods.** Try A (fastboot) first. If fastboot is not visible to the PC, switch to B (BROM, chapters 1 to 5 of this document). A is convenient, but fastboot was once not visible to the PC at 2026-11-28 01:50, so do not rely on A alone; always keep B ready to use as well.

## Iron rules (from the failures of 2026-11-28)

- **When the user has been asked to enter fastboot or BROM for recovery, the PC must write only a `boot_a` that boots Android (`loader-xnu-boot_a-full.bin` or `boot_a-stock.bin`).** After writing, verify that Android boots and that the sha256 matches.
  - Do not chain a test image onto the opportunity of a recovery entry.
  - At 2026-11-28 17:11, the user was asked to enter fastboot, and a different build of UEFI was written in succession by mistake.
- Write the next test image only after returning to Android and asking the user for permission again. Use `dd` on Android to write it, and verify the whole image before rebooting.
- A waiting script must restrict the files it writes to the two above.

- **When an image with a relocated vbmeta (such as `loader-*-full.bin`) is in boot_a and you restore stock via BROM, write both the first 16 MiB (`stock-head.bin`) and the last 4 KiB (`stock-tail.bin`).** In one connection, use `multi "wo 822083584 16777216 …stock-head.bin;wo 889188352 4096 …stock-tail.bin"`. If you write the entire 64 MiB with fastboot, this does not matter.

## A. Restore with fastboot from the LK boot menu (succeeded on real hardware on 2026-11-28)

**When boot_a contains UEFI (UniXNU):** LK starts UEFI immediately, so the Lenovo logo does not appear. In that case, enter with the following steps (succeeded at 2026-11-28 17:11).
1. Hold only the power button, and release it when the screen goes off
2. **At the moment the screen becomes faintly bright (the backlight comes on)**, keep holding Volume Up
   - If you press it before it becomes bright, you enter BROM
3. Select FASTBOOT in the menu

LK is in `lk_a`, so it is not affected even if `boot_a` is broken. LK checks the keys and handles the boot menu before reading the boot image. Therefore, the boot menu appears even when `boot_a` is broken (we confirmed it appeared in a broken state at 2026-11-28 01:50).

1. Start the write-wait on the PC. Pass the device to WSL with usbipd and use fastboot (load and use `scripts/device/hakios-device.ps1`).

   ```powershell
   . C:\Users\<user>\Desktop\HakiOS\scripts\device\hakios-device.ps1
   if (Connect-Fastboot 600) { Invoke-Wsl 'fastboot getvar current-slot 2>&1 | head -1; timeout 900 fastboot flash boot_a /mnt/c/Users/<user>/Desktop/HakiOS/tools-local/boot_a-stock.bin; fastboot reboot' -Root }
   ```

2. Enter the boot menu on the tablet.
   1. Reboot with the power button (do not touch the volume buttons at this point)
   2. **When the Lenovo logo appears**, keep holding Volume Up
   3. When the menu appears, select **FASTBOOT** with Volume Down

   - **If you hold Volume Up from right after power-on, you enter BROM** (the screen stays dark). Start pressing only after the logo appears.
   - If you end up in BROM, release all fingers and hold only the power button for 15 seconds to return to normal.

3. When the PC finds `0e8d:201c`, it writes the stock 64 MiB and reboots.
   - Measured: 205 seconds to transfer, 0.3 seconds to write. There is no 7-second limit.
   - After the reboot, we confirmed that the sha256 of the whole `boot_a` matches stock (`0cdc2121…116f05`).
4. If fastboot is still not visible to the PC after 10 minutes, switch to B.

## B. Restore with BROM

---

## 1. Preparation (PC side)

| What is needed | Location | Purpose |
|---|---|---|
| mtkclient (Windows version) | `tools-local\mtkclient`, venv in `tools-local\mtk-venv` | Write via BROM |
| UsbDk | Already installed | Required for mtkclient to open USB devices directly on Windows |
| `DA_BR.bin`, `da.auth`, `preloader_P98300DA1.bin` | `tools-local\` | Download Agent and authentication files to send into BROM |
| `stock-head.bin` (16 MiB), `stock-tail.bin` (4 KiB) | `tools-local\` | Only the parts of the stock `boot_a` that have content, cut out |

`stock-head.bin` and `stock-tail.bin` are made from the stock `boot_a` (`boot_a-stock.bin`, sha256 `0cdc2121…116f05`).

- `stock-head.bin`: the first 16 MiB
  - The boot image itself is 16,433,152 bytes.
  - The signature block (vbmeta, 1,664 bytes) is at 0xfac000.
  - Both fit in this range.
- `stock-tail.bin`: the last 4 KiB
  - The last 64 bytes are the AVB footer (`AVBf`).
  - LK uses this footer to learn the image length and the vbmeta position.

Everything in between (from 16 MiB to just before the end) is all zeros in stock. LK reads only the range written in the footer and the boot header, so leftovers of a previous image there do not affect booting.

## 2. Start the write-wait on the PC

Run in PowerShell.

```powershell
$t='C:\Users\<user>\Desktop\HakiOS\tools-local'; $env:PYTHONUTF8='1'; Set-Location "$t\mtkclient"
& "$t\mtk-venv\Scripts\python.exe" mtk.py --loader "$t\DA_BR.bin" --auth "$t\da.auth" --preloader "$t\preloader_P98300DA1.bin" multi "wo 822083584 16777216 $t\stock-head.bin;wo 889188352 4096 $t\stock-tail.bin" 2>&1 | Tee-Object "$t\write-stock.log"
```

- `boot_a` is 64 MiB starting at flash offset 0x31000000 (= 822083584, sector 200704 in 4 KiB sectors).
- The last 4 KiB is at 0x34fff000 (= 889188352).
- Use `multi` to write twice in a single BROM connection. This is because BROM can be entered only once per connection (a second handshake on the same connection fails).
- The first 16 MiB is written first. The reason is as in chapter 4: the time available for writing is only about 1 second.

**Caution: do not start it right after a previous write failed midway.** If the tablet remains in a cut-off session, mtkclient grabs it and fails immediately.
- It is safe to start only after you have confirmed that the tablet is back in the boot loop. As a guide, the USB device `0e8d:2000` appears and disappears every few tens of seconds.

## 3. Button operation (tablet side)

Keep the USB cable connected to this PC. The screen may stay dark (BROM does not use the screen).

1. **Press Power + Volume Up + Volume Down together, and count 20 seconds**
2. **Release only Power. Keep holding Volume Up and Volume Down, and count another 30 seconds**
3. Release everything

### Why these buttons and this timing

| Operation | Reason |
|---|---|
| Hold Power | Holding the power button makes the PMIC (power management chip) apply a forced reset. It works even if the software is frozen and even during a boot loop. |
| 20 seconds | The reset takes around 10 seconds to apply. The tablet reboots itself about every 45 seconds, so if the start of the press overlaps that reboot, the first long press may not take effect. If you hold for 20 seconds, the next reset is applied even in that case. |
| Release Power after 20 seconds | If you keep holding Power, another reset or power-off may be applied after entering BROM. |
| Keep holding Volume Up and Volume Down | Right after power-on, BROM checks whether the download key is pressed. If it is, BROM waits for a USB write without starting the preloader. It is not established which of the two is that key on this device, so press both. |
| Another 30 seconds | It is enough if the key is pressed at the moment BROM checks. Holding longer does no harm (we confirmed that writing works even while keeping them held). If you release too early, it returns to the normal boot (loop). |

Measured (from the record of 2026-11-28):
- 3 buttons: entered BROM in 2 of 3 attempts
- Power + Volume Up (2 buttons): only 1 of 5 attempts

### What happens on the PC side in the meantime

| Approximate time | Tablet | PC (mtkclient) |
|---|---|---|
| Before pressing | Looping. About every 45 seconds the preloader (`0e8d:2000`) appears on USB for about 2 seconds | Watching USB. It tries to connect each time the preloader appears, but fails on Windows (`Handshake failed, retrying...` is normal and harmless) |
| 10 to 20 seconds | Forced reset → enters BROM (USB `0e8d:0003`) | `Device detected` and `BROM mode detected` appear. It reads the chip information |
| +0 to 6 seconds | BROM receives and runs the DA | Sends `DA_BR.bin` and starts the second stage of the DA using a BROM vulnerability (heapbait) (`Successfully booted to stage 2`) |
| +6 to 7 seconds | The DA writes to flash | Writes the first 16 MiB (about 0.5 seconds), then the last 4 KiB (`Wrote ...`) |
| About +7 seconds | USB disconnects | `USBError(5)` / `xread: Wrong length`. It is fine as long as the writes were completed by then |

## 4. Why USB disconnects after about 7 seconds, and the countermeasure

- When mtkclient enters BROM, it first tries to stop the watchdog (a timer that forces a reset after a set time). On this device, writes to that address (0x1c007000) are rejected.
  - Log: `Error on da_write32, addr 0x1c007000, INVALID_ADDRESS`
- In measurements, USB disconnected about 7 seconds after `BROM mode detected` (11:53:50→11:53:57, 12:34:23→12:34:30, 12:36:38→12:36:45).
  - It disconnected even while the volume keys were held, so it is not because the keys were released.
  - We believe it is a reset by the watchdog that could not be stopped.
- Preparing the DA takes about 6 seconds, so only about 1 second is usable for writing.
  - Writing the entire 64 MiB always fails midway (it has failed at 10 MB and at 26 MB).
  - Always split the write into small parts and write the important part first.
  - If it cannot be finished in one go, write the rest in the next BROM connection (this recovery also wrote the tail and the head in two connections).

## 5. After writing back

1. Hold Power + Volume Up for 15 seconds and release (a normal reboot; this time do not keep holding the volume key).
2. Once Android boots, check the written-back content from the PC.

```powershell
adb shell "/debug_ramdisk/su -c 'B=/dev/block/by-name/boot_a; dd if=`$B bs=1048576 count=16 2>/dev/null | sha256sum; dd if=`$B bs=4096 skip=16383 count=1 2>/dev/null | sha256sum'"
```

- It succeeded if line 1 is `26d7cb36…ea6f05` (`stock-head.bin`) and line 2 is `d9e101be…cfab63` (`stock-tail.bin`).

## 6. Methods that did not work (do not use)

| Method | Result |
|---|---|
| Write the entire 64 MiB | Fails midway every time because of the roughly 7-second limit |
| Connect via the preloader (`0e8d:2000`) (Windows) | The handshake fails |
| Via the serial port (COM4) | Fails with `xread: Wrong length` |
| FASTBOOT from the LK menu (first attempt at 01:50) | Was not visible on USB on either Windows or Mac. At 13:2x, entering with the procedure of pressing Volume Up after the logo appeared made it visible (the procedure in A). The reason it was not visible is unknown, so keep B as well |
| `fastboot boot` (boot once from RAM without writing to flash) | This LK does not have the command (`unknown command`) |
| Power + Volume Up (2 buttons) | Entered BROM in only 1 of 5 attempts |
| Uninstall UsbDk and use mtkclient in WSL | Entered BROM but could not write. Leave UsbDk installed |

## 7. Policy for future write tests

- Write test images to `boot_a` **not via BROM but with root `dd` while Android is running**. This needs neither the 7-second BROM limit nor button operations.
- Use BROM only to restore stock when a test fails (with the procedure in this document, the write takes about 1 second).
