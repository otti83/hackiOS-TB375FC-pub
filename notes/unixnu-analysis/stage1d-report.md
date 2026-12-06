# Stage 1d report: why the board powered off, warm reset on every path, menu/display logging

Date: 2026-11-28. No device access at all.
- The FDs were built in `UniXNU-Build`.
- The loader repack was done in `Ubuntu-24.04` (`mt6897-uefi` @ `ff0468c`). There is no loader change and no commit.

Output: `C:\Users\<user>\Desktop\HakiOS\stage1d-out\` (`SHA256SUMS`, 50 files).

## Summary

- **Why the board powered off** (identified from the source, and the same path was reproduced in QEMU):
  1. The menu times out after 10 s and the default item "Return to firmware" (`action = exit`) is selected.
  2. UniXNU returns to BDS. Since there is no boot entry, SiliciumPkg's `PlatformBootManagerUnableToBoot()` shows the NoBootOS screen and waits with `gBS->Stall (10 s)`.
  3. It then calls **`gRT->ResetSystem (EfiResetShutdown)`**.
  4. This function is implemented by `ArmPsciResetSystemLib`, which translates Shutdown into **PSCI SYSTEM_OFF (0x84000008)**.
  5. As a result the PMIC cut the power; because USB was connected, the device booted via the charger (off-charge mode), and the cold boot wiped DRAM.
  - The duration of about 47 s is explained by DXE startup + the 10 s menu + BDS + the 10 s NoBootOS wait (in QEMU, 35 s from resume). So **the FD did not stop midway; it ran correctly up to the menu**.
  - The implementation maps a Warm reset to SYSTEM_RESET2 and a Cold reset to SYSTEM_RESET. The 3-second long press of the keypad volume key and the menu's "Power off" were also SYSTEM_OFF.
- **Why nothing is visible (leading hypothesis)**:
  - In QEMU, the menu was drawn correctly at 0xFC16F000, 2944x1840, with 2944 pixels per row.
  - However, **98.3% of all pixels have alpha 0**. The GOP format is BGR + reserved byte, and the reserved byte is written as 0.
  - The LK on our device enables per-pixel alpha on OVL0 layer 0. This is a known phenomenon, also recorded as a "cause of the black screen" in step 9 of the loader's `docs/porting.md`. Pixels with alpha 0 are transparent, so nothing is visible even though the backlight is on.
- **Fix**: every reset path now uses **PSCI SYSTEM_RESET (0x84000009, SMC, warm)**.
  - This covers Cold / Warm / Shutdown / PlatformSpecific, the menu timeout, BDS cleanup, the keypad long press, ASSERT, exceptions and CpuDeadLoop.
  - Immediately before the reset, `[HAKIOS-UEFI] reset: <kind>` is written to the ramoops ring and flushed out to DRAM.
  - The code that uses SYSTEM_OFF and SYSTEM_RESET2 was removed from the build entirely.
- **Menu logging**: the following are now written to the log:
  - The GOP lookup result, mode, framebuffer address and size
  - All menu items, draw completion, timeout
  - BDS cleanup, key input
  - OVL0 / OVL1 register values in SEC (read only)
- **QEMU**: all 3 cases ended with PSCI SYSTEM_RESET, and the reset line remained in the ring.
  - ASSERT (FD for the real device)
  - Menu timeout (FD with only the GIC address changed for QEMU)
  - ASSERT (-alpha FD)
  - QEMU's verdict was `RESET reason guest-reset`, and `-d int` showed `handled as PSCI call`.
- **There are 2 device candidates** (both passed the 45 checks of verify_candidate.py):
  - **A** `loader-uefi-1d-boot_a-full.bin` (`e56c59a9…`): only the reset and logging are fixed. The display is unchanged.
  - **B** `loader-uefi-1d-alpha-boot_a-full.bin` (`b60b43f3…`): A plus, in SEC, turning off per-pixel alpha by the same procedure as the loader. This is the version in which the menu should be visible.

  The coordinator decides which one to use. Only B writes to the device's display registers.

---

## 1. Which reset ran (source, then QEMU)

### Mapping in the stage-1c FD

| Piece | What it is |
| --- | --- |
| `SiliciumPkg.dsc.inc:212-213` | `ResetSystemLib` and `HwResetSystemLib` are mapped to `ArmPkg/Library/ArmPsciResetSystemLib`. `ResetSystemRuntimeDxe` (`gRT->ResetSystem`) uses `HwResetSystemLib`. |
| `ArmPsciResetSystemLib.c` | `ResetCold` → PSCI SYSTEM_RESET 0x84000009 · `ResetWarm` → SYSTEM_RESET2 if PSCI_FEATURES says so, else SYSTEM_RESET · **`ResetShutdown` → SYSTEM_OFF 0x84000008** · `ResetPlatformSpecific` → SYSTEM_RESET. There is no MTK PMIC/TOPRGU reset driver in the FV. The SEC write to TOPRGU only disables the watchdog. |

### Path after the menu timeout

1. `UniXNULib/Menu.c:202`: `menu: timeout, booting default 0`.
2. Built-in entry 0 is `exit` / "Return to firmware". `Boot.c` logs `action: exit` and returns `EFI_SUCCESS`.
3. `tb375fcPkg/DeviceBootManagerLib` (`DeviceBootManagerBdsEntry`) returns to BdsDxe. BootOrder is empty: UniXNUDxe is not in the FV (stage-0 finding), and the MS boot options do not exist.
4. `BdsEntry.c:1174` calls `PlatformBootManagerUnableToBoot()` in `SiliciumPkg/Library/BootManagerLib/BootManager.c:204-224`:
   - `DisplayBootGraphic (BG_NO_BOOT_OS)`;
   - `gBS->Stall (10000000)` (10 s);
   - **`gRT->ResetSystem (EfiResetShutdown, …)`**, which goes through ResetSystemRuntimeDxe → `ResetShutdown()` → **PSCI SYSTEM_OFF**.

### Other SYSTEM_OFF sources in that FD

- Menu entry 3 "Power off": `EfiResetShutdown`.
- `KeypadDeviceLib.c`: holding volume up or volume down for 3 s calls `EfiResetShutdown`.
- On the device, the keypad gesture is less likely than the timeout: it needs a 3 s hold.

### What the timing and the power-off mean

- **The 47 s.** The FD start (20:21:12) is followed by:
  - SEC/DXE, a few seconds;
  - the menu, 10 s;
  - BDS, including `PcdPlatformBootTimeOut` = 3 and the MS boot-policy attempts;
  - the NoBootOS stall, 10 s;
  - SYSTEM_OFF, at about 20:21:59.

  In QEMU (TCG, slower CPU) the same chain took **35 s from resume to the reset** (`qemu/b-menu-timeout-qemufd-qmp.log`). So the FD did **not** hang or crash on the device. It most likely ran all the way through the menu and the BDS fallback, invisibly.
- **The power-off.** It was a deliberate PSCI SYSTEM_OFF.
  - The PMIC switched off; with USB attached, the charger powered the board up again: preloader, then LK off-mode charging (0e8d:2046).
  - Pressing power then made a cold boot, which loses DRAM. That is why the stage-1c log was gone. It was never a reset that kept DRAM.

### Why nothing was visible (strong hypothesis, not yet seen on hardware)

- In QEMU the menu draws correctly at `0xFC16F000`, 2944x1840, 2944 px/line, GOP pixel format 1 (`PixelBlueGreenRedReserved8BitPerColor`). See `qemu/menu-fb-qemu.png`, taken 11 s after start.
- **98.3 % of the pixels have byte 3 (alpha) = 0x00.** Only the 90,000-pixel Silicium logo that BDS draws has 0xAF.
- On our unit, LK leaves OVL0 layer 0 with **per-pixel alpha on**. Loader evidence:
  - `mtkloader.c:19-22` and `display_alpha_off()`;
  - `docs/porting.md` step 9;
  - the troubleshooting row "a black panel while the log says the console draws".

  So every UEFI pixel is transparent.
- SEC's `ClearFrameBuffer()` writes zeros, i.e. transparent, so LK's logo vanishes at SEC too. That matches "backlight on, nothing visible".
- liimagination's unit saw the menu; their LK may not enable per-pixel alpha, or their tree differed. Both candidates now log `OVL0/OVL1 L0_CON`, so the next run shows bit 8 directly.

## 2. Changes (against the stage-1c tree; diffs `fd/stage1d-*-vs-stage1c.diff`)

| File | Change |
| --- | --- |
| **new** `tb375fcPkg/Library/Tb375fcPsciResetSystemLib/` (`.c`, `.inf`, `LIBRARY_CLASS = ResetSystemLib` and `HwResetSystemLib`) | `ResetCold`, `ResetWarm`, `ResetShutdown`, `ResetPlatformSpecific` and `ResetSystem(any type, incl. unknown)` all do the same three things:<br>1. log `[HAKIOS-UEFI] reset: <type> ["<ResetData string>"] -> PSCI SYSTEM_RESET 0x84000009 (warm, DRAM kept)` through the ramoops SerialPortLib (every byte is `dc civac` + `dsb`);<br>2. `dsb sy; smc #0` with x0 = 0x84000009;<br>3. if the call returns, log that once and retry forever.<br>There is no SYSTEM_OFF, no SYSTEM_RESET2, no PSCI_FEATURES probe and no PMIC path. |
| `tb375fc.dsc` (end) | `ResetSystemLib` and `HwResetSystemLib` now map to the new library. `verify_candidate.py` checks that ArmPsciResetSystemLib's string is absent from every module. |
| `Mu_Basecore/MdePkg/Library/BaseLib/CpuDeadLoop.c` (this tree only) | `CpuDeadLoop()` first appends `[HAKIOS-UEFI] reset: CpuDeadLoop (ASSERT / exception / fatal stop), caller 0x… -> PSCI SYSTEM_RESET` to the ring. It does this self-contained, with the same ring rules and a cache clean, because BaseLib cannot use SerialPortLib. Then it issues SYSTEM_RESET. It covers:<br>- ASSERT (`PcdDebugPropertyMask 0x2F` DEADLOOP; AssertLib / BaseDebugLibSerialPort);<br>- `DefaultExceptionHandler` after its dump;<br>- SEC's exception entry and "SecMain returned";<br>- `BootManager.c`'s final deadloop;<br>- DarwinBoot's error stops.<br>It is in SEC and in 43 DXE copies. |
| `MT6897Pkg/.../PlatformSec.c` | After the watchdog disable, SEC logs OVL0 (0x14402000) and pipe-1 OVL (0x14602000): `L0_CON` (bit 8 = per-pixel alpha), `SRC_CON`, `L0_ADDR`, `L0_PITCH`. These are read-only. With `TB375FC_DISPLAY_ALPHA_OFF = 1` (**candidate B only**), it also applies the loader's `display_alpha_off()` sequence and logs the values again:<br>- `L0_CON &= ~BIT8`<br>- `SRC_CON &= 1`<br>- `DISP_MUTEX0 EN = RUN = 1`<br>The addresses are those of the loader's `hakios_platform.h` and `mtkdbg.h`. |
| `UniXNULib/Ui.c` | Logs `ui: GOP lookup <status> (ConsoleOutHandle …)` and `ui: GOP mode m of n: WxH, P pixels/line, pixel format F, framebuffer 0x… size 0x…`. |
| `UniXNULib/Menu.c` | Logs every entry (`menu: entry i id '…' title '…' (default)`) and `menu: drawn (mode, WxH)`. The timeout and the chosen entry were already logged. |
| `KeypadDeviceLib.c` | Logs every key event: tap, hold → ENTER, and the 3 s hold. That hold still calls `EfiResetShutdown`, which is now a warm reset. |
| `SiliciumPkg/.../BootManager.c` | Logs `BDS: no bootable option (UniXNU returned), NoBootOS screen for 10 s, then ResetSystem(EfiResetShutdown) = warm reset`. |
| `DeviceBootManagerLib.c` | Logs `BDS: starting the UniXNU application`; "returned %r" was already logged. |

Kept as in stage 1c:
- the menu timeout (10 s);
- the log ring;
- the memory map (pstore and the marker page reserved, framebuffer 0xFC16F000);
- the watchdog disable;
- `PYTHONHASHSEED=0`.

What is not covered:
- The TOPRGU hardware watchdog is disabled, so there is no watchdog-based hardware reset.
- The UEFI watchdog (WatchdogTimerDxe → `gRT->ResetSystem(EfiResetCold)`) now goes through the new library, so it ends in a warm reset.

Builds (DEBUG CLANGPDB, rc=0):

| FD | SHA-256 |
| --- | --- |
| `SILICIUM_UEFI-1d.fd` (A) | `4ad3a8ad03fcb3c16bf695c204d936e2b850fff6b68aea70dad666366edbe88b` |
| `SILICIUM_UEFI-1d-alpha.fd` (B) | `8d06b3a89b5805c06f173f28b25ee92c69850dfa12b5ae27def4965d61ca6cee` |
| `qemu/SILICIUM_UEFI-1d-qemu-gic-TEST-ONLY.fd` (A with GICD 0x08000000 / GICR 0x080A0000 for QEMU virt; **never for the device**) | `53b3b50483becc6541c5acd08cf617989aa164043f1efe0b60d1255f093dbcc6` |

The banner text still says "(stage 1c)". It is cosmetic; the FD hash identifies the build.

## 3. QEMU (`fd/sources/32-qemu.sh`, `35-qemu-fb.sh`; results in `qemu/`)

Setup:
- QEMU 8.2.2 `-M virt,virtualization=on,gic-version=3 -cpu max -m 4G`. The FD runs at EL2 there, and QEMU implements PSCI on the **SMC** conduit, as ATF does on the device.
- gdb places the FD, DTB and PMSG zone and sets pc and x0, as before.
- A QMP client waits for the outcome:
  - `RESET {"reason":"guest-reset"}` = PSCI SYSTEM_RESET;
  - `SHUTDOWN {"reason":"guest-shutdown"}` = SYSTEM_OFF.
- On the event it stops the VM and saves the ring. QEMU's system reset keeps RAM, like the warm reset on the device.
- `-d int` logs "handled as PSCI call".

| Case | FD | Outcome | Last ring lines |
| --- | --- | --- | --- |
| a: ASSERT | A (device FD; virt has no GIC at 0x0C400000) | **RESET guest-reset** at +0.4 s after resume; `handled as PSCI call` | `Synchronous Exception at 0x4709C808`, `ASSERT [ArmCpuDxe] DefaultExceptionHandler.c(339)`, **`[HAKIOS-UEFI] reset: CpuDeadLoop (...) caller 0x…470a4a44 -> PSCI SYSTEM_RESET 0x84000009`** |
| b: menu timeout | QEMU-GIC test FD | **RESET guest-reset** at +33 s; `handled as PSCI call` | `ui: GOP lookup Success`; `ui: GOP mode 0 of 1: 2944x1840, 2944 pixels/line, pixel format 1, framebuffer 0xFC16F000 size 0x14AA000`; `menu: shown 4 entries, default 0 'exit', timeout 10000 ms, input yes`; four `menu: entry …` lines; `menu: drawn`; `menu: timeout, booting default 0`; `action: exit`; `BDS: no bootable option … 10 s …`; **`[HAKIOS-UEFI] reset: EfiResetShutdown (mapped to reset, never SYSTEM_OFF) -> PSCI SYSTEM_RESET 0x84000009`** |
| c: ASSERT | B (-alpha) | **RESET guest-reset**; the OVL reads and writes are harmless on virt (that window reads 0xffffffff) | the same as a, plus `display: … switching per-pixel alpha off` |

In every case:
- the ring header is Linux-valid;
- case b's seeded old text is preserved;
- no `SHUTDOWN` event occurred.

The `UNIXNU:` lines appear twice in the ring: UniXNULog writes both to DEBUG and to the SerialIo protocol (SerialDxe), and both end in the same ring. This is harmless.

Framebuffer snapshot (`35-qemu-fb.sh`, 11 s after start): `qemu/menu-fb-qemu.png` shows the UniXNU menu ("Booting Return to firmware in 1 s"), with the Silicium logo of BDS on top. The alpha histogram is 0x00: 5,326,960 pixels and 0xAF: 90,000 pixels (see §1).

Not shown in QEMU: the real ATF SYSTEM_RESET on MT6897 (the coordinator reports the loader's own SYSTEM_RESET keeps DRAM), the OVL registers, and LK's off-mode logic.

## 4. Device candidates (`fd/sources/40-candidate.sh`, the same commands as `build-images.sh uefi`)

| File | Bytes | SHA-256 |
| --- | --- | --- |
| **A** `loader-uefi-1d-boot_a-full.bin` (vbmeta at 0xde1000) | 67,108,864 | `e56c59a90dca750b94f78fde2633ae86d2526d688d49df9870d0925e6cdfecbf` |
| A `loader-uefi-1d-boot_a.img` | 14,553,088 | `433fe1f12fb0037eff4a98b3db5a4645a14fdcccef65c5ffbfe201b1fc97ff36` |
| **B** `loader-uefi-1d-alpha-boot_a-full.bin` (vbmeta at 0xde1000) | 67,108,864 | `b60b43f3331ec33ec9c48e22720d48172cc0bc86c43706afbfdc6e00caea74e2` |
| B `loader-uefi-1d-alpha-boot_a.img` | 14,553,088 | `581252cce0e26b64e2ffcc6e63b805e2e6f4d6ca682d084a8b3b1f8d7d24442c` |
| `mtkloader-uefi.bin` (unchanged since stage 1b) | 41,644 | `7bd0241ad18dd510b67fa532839891f1b8a521004568804f2e751e784b2158c0` |

`verify_candidate.py`: **ALL PASSED, 45 checks for each candidate** (`verify_candidate-1d.txt`, `verify_candidate-1d-alpha.txt`).
- The 33 stage-1b checks and the 5 stage-1c checks are unchanged.
- The vbmeta is now at 0xde1000, because the image is 4 KiB smaller. The stock AVB0 blob was checked byte for byte.
- 7 new stage-1d checks:
  - SEC's CpuDeadLoop reset line is present;
  - SEC's display log is present;
  - FVMAIN is unpacked from the LZMA section;
  - the PSCI reset library is in FVMAIN;
  - the ArmPsciResetSystemLib string is absent from every module;
  - CpuDeadLoop → reset in 43 DXE copies;
  - the UniXNU GOP and menu logs and the BDS log are present.

## 5. Reading the result (as in stage 1c)

1. After the run, the board should warm-reset by itself into LK → loader → Android (the nonce is already used). That happens within about 35–50 s if the menu is reached, or at once on an ASSERT or exception.
2. Then read `su -c 'strings /sys/fs/pstore/pmsg-ramoops-0 | grep -A600 HAKIOS-UEFI'`. The lines to look for:
   - `display: OVL0 as LK left it: L0_CON …`: bit 8 = per-pixel alpha;
   - `ui: GOP …`, `menu: …`, `BDS: …`;
   - the final `[HAKIOS-UEFI] reset: …` line.
3. If the board still powers off, or only comes back cold, the log is lost again. That would mean ATF's SYSTEM_RESET behaves differently when called from this FD than from the loader.

## 6. Risks

1. **Candidate B writes display registers** (OVL0/OVL1 L0_CON, SRC_CON, DISP_MUTEX0 EN/RUN). It is the exact sequence the loader already runs before Android and XNU on this unit, but here it runs from the FD's SEC, before DXE. Candidate A writes nothing to the display.
2. **SYSTEM_RESET from the FD is assumed to keep DRAM** as it does from the loader. The FD calls it at EL1 with the MMU on (DXE) or off (SEC). ATF should not care.
3. **CpuDeadLoop is patched in this tree's BaseLib.** Any future intentional deadloop (for example, waiting for a debugger) now resets instead.
4. **The menu's "Power off" entry and the 3 s key hold** are now warm resets too. That is intended: we never want SYSTEM_OFF in this phase.
5. **Not run on hardware** (by rule). QEMU proves the reset mapping and the logging, not the MT6897 display.
