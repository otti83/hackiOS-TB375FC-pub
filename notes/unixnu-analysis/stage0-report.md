# Stage 0 report: no-payload TB375FC UEFI (UniXNU menu) boot image, built off-device

Date: 2026-11-28. Brief: `STAGE0-BRIEF.md`. Output: `C:\Users\<user>\Desktop\HakiOS\stage0-out\`.

> **Update (stage 0b, section 9):** `boot.img` is now the build with the GOP at **0xFC16F000**. Its sha256 is `5cf8c726582c6f81e307c60fda26fb1cb2f3a5684ee88545fb67f89733659488`.
> The first build, with the GOP at 0xFD619000 (sha256 `75756efb…7b48`), is kept as `boot-fd619000.img`.
> Sections 1–8 describe the first build. Every step except the framebuffer region is the same for both.

## Summary

- **The device was not touched at all.** adb, fastboot, mtkclient and usbipd were not used. Nothing was written to any partition.
- The build was done only inside a newly created, disposable WSL distribution **`UniXNU-Build`** (official Ubuntu 24.04.5, `wsl --install Ubuntu-24.04 --name UniXNU-Build`, stored at `C:\Users\<user>\WSL\UniXNU-Build`). The existing `Ubuntu-24.04` was used only to read input files, and nothing in it was changed.
- The artifact is **`boot.img` (614,400 bytes)**. It is an Android boot v4 image (page size 4096, ramdisk 0, header 1584); the kernel field is gzip(BootShim 336 bytes + FD 8 MiB) + a 1,862-byte DTB. There is about 15.8 MB of margin up to the limit of 0xfac000 (16,433,152 bytes), so boot_a's vbmeta is not overwritten.
- Verification was done in three ways, and all passed. (1) The round-trip check of UniXNU's own `bootimg.py`. (2) A newly written independent verification script (30 checks). (3) A run under **QEMU (aarch64 virt)**. In QEMU, it was confirmed that the BootShim moves its copy routine to 0x40870000, copies the FD to 0x40000000, and branches to the start of the FD. After the copy, the 8 MiB from 0x40000000 did not differ from the FD by a single byte, and then the SEC code ran.
- The risks that remain before a device test are as follows.
  1. **The frame being displayed.** The GOP draws to frame 1 (**0xFD619000**). LK reports 0xfc16f000. It has not been confirmed which of the two our LK displays.
  2. **The watchdog is disabled by SEC** (as in liimagination). In addition, the menu wait time is unlimited (`timeout = -1`), so there is no automatic reboot. Leaving requires a long press of the power button.
  3. **`UniXNUDxe` is not in the FV.** This is a gap in the liimagination snapshot itself. However, `DeviceBootManagerLib` launches UniXNU directly, so it is thought not to affect showing the menu.
  4. **The boot_signature field is 4,096 bytes** (created by mkbootimg v4, all zeros). It is 0 in the stock image and the fbdiag image. The image that passed on liimagination's real device also had the same field.

---

## 1. What was built

| Artifact | Bytes | SHA-256 |
| --- | --- | --- |
| `boot.img` | 614,400 (0x96000) | `75756efb692eee8d20d59b63850008bb852c4c29876d146810060cb7f68d7b48` |
| `SILICIUM_UEFI.fd` | 8,388,608 (0x800000) | `c8ba9245a7a4b04782474c7012b5631adbc3c2ef97f7f986c2f4c2a8130f9716` |
| `tb375fc.dtb` (appended + embedded in FV) | 1,862 | `4a1543fc526d5ad192d24f5de5e6dfa72deb7c2fbe791f81e89fcf3b6343c897` |
| `shim.bin` (BootShim) | 336 | `1e8c24ed71b1e30897289d4fa17d5658e077ea8b8a868fad73332bef85846353` |
| `boot.json` (written by UniXNU `bootimg.py`, `hardware_tested: false`) | 514 | see `SHA256SUMS` |

- The FV breakdown is FVMAIN_COMPACT 636,112 of 8,388,608 bytes used (7 %). FVMAIN is 3,059,712 bytes before compression.
- The build took 70 s with rc=0 (liimagination recorded 68 s, 7 %).
- In the kernel field, the gzip stream is 603,399 bytes, it inflates to 8,388,944 bytes (336 + 8,388,608), and the DTB is appended after it: 605,261 bytes in total.
- Packing is deterministic: packing twice gave the same `boot.img` SHA-256.
- The modules in the FV are listed in `stage0-out/fv-modules.txt`:
  - UniXNU, UniXNURamDiskDxe, DarwinBoot
  - SimpleFbDxe, KeypadDxe/KeypadDeviceDxe, AdvancedLogDxe, DtPlatformDxe
  - DiskIo/Partition/Fat, BdsDxe
  - from Mu-Silicium `Extra.fdf.inc`: BGRT, SetupBrowser, BootManagerMenuApp, MsBootPolicy, UFPLoader/ufpdevicefw
- There is **no UFS, MSDC or USB-host driver** in the FV, so the firmware performs no storage writes.

## 2. Exact sources

| Component | Commit | Note |
| --- | --- | --- |
| Mu-Silicium | `964a886f3d1ad3f35137435b11287c8d6827437b` | as liimagination |
| Mu_Basecore (submodule, = mu_basecore release/202511) | `7e2a44a7129856365a8d71eff83de38877b47e66` | gitlink pin, as liimagination |
| ├ brotli (x2) / libfdt / mipisyst / libspdm | `e230f474` / `cfff8054` / `370b5944` / `98ef964e` | gitlink pins; oniguruma/cmocka/googletest/subhook not fetched |
| Common/Mu (mu_plus) | `b39b64999b34e436a4cd04da7de7db5362b158fe` | **liimagination's choice**; the Mu-Silicium gitlink is `d491bf02` |
| Common/Mu_OEM_Sample | `841317731fb907cd366222d831a96ab0974b4101` | gitlink pin (needed for `OemPkg/MsAltBootLib`) |
| UniXNU | `5dc00d201496a1e7a72d1f5db23f041eb94ace1c` | see decision below |
| UniXNU drivers/DarwinBoot | `3c75734014cdab0acd9541e88057b7606ee7ae08` | gitlink pin at 5dc00d2 |
| liimagination tb375fc-ipados27-progress (overlay, read from our clone) | `9ec6f2bf40577f754c26ac6e5cfef7a8766f9f38` | `uefi-tb375fc/`, `source-diffs/` |
| billyham07 UniXNU-tb375fc (board.toml for bootimg) | `cc4da0eabe4a27825253e6332f33ca4760ebb359` | |

The following Mu-Silicium submodules were **not** fetched because they are not needed:
- `Binaries` (Device-Binaries, prebuilt device blobs)
- `Silicium-ACPI`
- `openssl`

Nothing from Apple was downloaded, and no IPSW, kernelcache or other proprietary file was used. UniXNU's `setup-toolchain.py` was not run.

**UniXNU revision decision.** I used 5dc00d2, the pin in our analysis. Its `package/` tree and its `drivers/DarwinBoot` gitlink are **identical** to 7307c26, the revision liimagination built against (`git diff --stat 7307c26 5dc00d2 -- package drivers` shows only the ArmCpu, AppleKeyStoreState and AdrenoMetal pins, none of which is in this firmware). So for this FD the two revisions give the same sources. On top of it I applied liimagination's `UniXNULib` diff (see section 4), which applies cleanly.

Toolchain:
- Ubuntu clang/LLD 18.1.3
- DTC 1.7.0
- Python 3.12.3
- QEMU 8.2.2
- gdb-multiarch 15.1

All of it comes from the Ubuntu 24.04 archive.

## 3. Commands

Every step is a script; copies are in `stage0-out/sources/` and the logs are in `stage0-out/logs/`. Each script was run with `wsl.exe -d UniXNU-Build -u root -- bash /mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage0/<script>`, after `sed -i 's/\r$//'`.

1. Create the distro (from PowerShell):
   ```
   wsl.exe --install Ubuntu-24.04 --name UniXNU-Build --location C:\Users\<user>\WSL\UniXNU-Build --no-launch
   ```
   WSL 3.0.5 supports this directly, so no rootfs tar was needed.
2. `01-apt.sh`: `apt-get install build-essential git python3 python3-venv clang lld llvm uuid-dev nasm acpica-tools device-tree-compiler qemu-system-arm ...`. `09-oem.sh` later added `gdb-multiarch`.
3. `02-clone.sh`:
   ```
   git clone Project-Silicium/Mu-Silicium && checkout 964a886f
   git clone UniXNU/UniXNU && checkout 5dc00d2
   ```
4. `03-submods.sh`:
   ```
   git submodule update --init Mu_Basecore Common/Mu
   git -C Common/Mu checkout b39b6499
   git -C UniXNU submodule update --init drivers/DarwinBoot
   ```
5. `04-basesub.sh`: `git submodule update --init` for the five Mu_Basecore submodules listed in section 2.
6. Inputs:
   - `05-export.sh` ran in `Ubuntu-24.04`, read-only. It tarred `uefi-tb375fc/` and `source-diffs/`, plus billyham07's `board.toml`, `soc/` and `dts/`, and copied `live-fdt.dtb` to a transfer directory on C:.
   - `06-import.sh` ran in UniXNU-Build. It unpacked everything into `/root/stage0/inputs/` and put the live FDT in `/root/stage0/inputs/private/` (mode 700), then **deleted the transfer directory** from C:.
   - The live FDT is **not** in `stage0-out`; `12-collect.sh` checks the output for serial-number strings.
7. `q2.sh`: read GIC, timer, CPU, PSCI, memory and `/chosen` framebuffer properties from the live FDT with `fdtget`. No serial-number properties were printed.
8. `07-assemble.sh`: copied Mu-Silicium into `/root/stage0/work`, overlaid liimagination's files, created the DT files, built `tree/` (UniXNUPkg and DarwinBoot copied, no symlinks), and applied the UniXNULib diff (`git apply --check` first).
9. `08-build.sh`: the same steps as UniXNU `scripts/unixnu/firmware.py`, run directly:
   - `make -C Mu_Basecore/BaseTools/Source/C`
   - `CONF_PATH` holds copies of the templates
   - `CLANG_BIN=/usr/lib/llvm-18/bin/`
   - `SOURCE_DATE_EPOCH` = Mu-Silicium commit time
   - the build command:
     ```
     build -p tb375fcPkg/tb375fc.dsc -a AARCH64 -b DEBUG -t CLANGPDB -n 4 \
           -D FD_BASE=0x40000000 -D FD_SIZE=0x800000 -D FD_BLOCKS=2048
     ```
   - `WORKSPACE` = the Mu-Silicium checkout
   - `PACKAGES_PATH` = `Mu-Silicium : Platforms/Lenovo : Silicon/MediaTek : Silicon/Silicium : Common/Mu : Common/Mu_OEM_Sample : tree/package : tree/drivers/DarwinBoot : Mu_Basecore`
   - The first run failed with `OemPkg/Library/MsAltBootLib/MsAltBootLib.inf` not found. `09-oem.sh` then fetched `Common/Mu_OEM_Sample` and added it to `PACKAGES_PATH`, and the second run passed.
10. `10-pack.sh`:
    - Ran `bootimg_stage0.py`, which calls UniXNU's **unmodified** `scripts/unixnu/bootimg.py::build()` with billyham07's `board.toml` as `ctx.board`. That board.toml sets `[firmware] config = "tb375fc"`, which selects `Resources/Configs/tb375fc.toml`. This is the same code path as `./unixnu bootimg`, and it writes `boot.json`.
    - Recompiled the shim with the same flags for reference (`shim.bin`, `shim.nm`, `shim.disasm`).
    - Ran `verify_stage0.py`, the independent checker.
11. `11-qemu.sh`: QEMU and gdb test (section 5).
12. `12-collect.sh`: wrote `build-info.txt`, `SHA256SUMS` and the logs, and copied everything to `stage0-out` with `sha256sum -c`.

## 4. Files created or patched, and why

**Overlay (copied unchanged from liimagination 9ec6f2b):**
- `Platforms/Lenovo/tb375fcPkg/**`
- `Silicon/MediaTek/MT6897Pkg/**`
- `Resources/Configs/tb375fc.toml`
- `BootShim/BootShim.S`: **replaces the upstream Mu-Silicium shim** (the upstream copy is saved as `work/BootShim.upstream.S`). The reasons are in liimagination's README:
  - the header must give `FD_SIZE + len(shim)`;
  - the shim must relocate its copy loop, because `FD_BASE == kernel_addr`.
- `Resources/Scripts/mkbootimg.py` was byte-identical to Mu-Silicium 964a886f, so it was not copied.

**Created:**
- `Resources/DTBs/dts/mt6897.dtsi`. The original (`UniXNU-mt6897-common`) is unpublished. Every value comes from our live FDT:
  - CPUs: 8 cores, reg 0x000..0x700, A510 x4 + A715 x4, PSCI
  - PSCI: `arm,psci-1.0` over SMC
  - GIC-v3: GICD 0x0c400000/0x40000, GICR 0x0c440000/0x200000, `#interrupt-cells = 4`
  - timer: PPIs 13/14/11/10, 13 MHz

  The layout follows billyham07's `soc/mt6897/dts/mt6897.dtsi`. The 4-cell interrupt form follows the live tree, where billyham07 uses 3 cells.
- `Resources/DTBs/tb375fc.dtb`, built with `dtc -i Resources/DTBs/dts`. It contains no serial number or other unit identity.
- The scripts and the two Python helpers (`bootimg_stage0.py`, `verify_stage0.py`).

**Patched:**
- `Resources/DTBs/dts/tb375fc.dts` (diff: `sources/tb375fc.dts.diff`):
  - framebuffer node changed from 1840x2944, stride 7360, to **2944x1840, stride 11776**. This matches the DSC and our fbdiag pitch, as the report asked. `reg` stays at the LK window 0xfc16f000/0x3e90000.
  - `/chosen linux,initrd-start/end` removed. These were the author's Android ramdisk values; this image has no ramdisk, and `UniXNURamDiskDxe` reads the initrd from the LK DT pointer (entry HOB), not from this tree.
  - `cpus/timebase-frequency` now comes from the dtsi.
- UniXNUPkg `Library/UniXNULib/{Config.c, Internal.h, Main.c, Menu.c, Ui.c}`: the `package/` hunks of liimagination's `source-diffs/UniXNU-uncommitted/working-tree.patch` (`sources/unixnulib-liim.patch`):
  - the built-in `boot.timeout` changes from 10 to **-1** (wait forever);
  - logging to the panel stops once the UI owns it, and the menu logs before drawing.

  Their notes record both changes as the fixes that made the menu stay visible on hardware.

**Not done:**
- Mu-Silicium `Resources/MuPatches` (Auth-Service, Boot-Manager, Timer, Usb-Bus) were **not** applied to Mu_Basecore. `firmware.py` does not apply them, and liimagination kept their edk2 unmodified.
- The CpuDxe `TestBit` workaround was not needed: `-Wno-unused-but-set-variable` is already in this BaseTools' CLANGPDB flags, and the build passed with `-Werror`.
- No BOM or CRLF files were found in the overlay.
- The PrePi large-FFS fix was not needed, because there is no payload.

## 5. Verification

**a. UniXNU `bootimg.py` (built in).** These checks passed:
- `len(FD) == [uefi_fd].size`;
- the shim header is `(0x40000000, len(shim) + FD_SIZE)`, the magic is `ARM\x64`, and `_Payload == len(shim)`;
- after packing, the image is unpacked again: header v4, gzip(shim + FD) followed by exactly the DTB, and the ramdisk bytes match.

**b. `verify_stage0.py` (independent, 30 checks, all OK, output in `verify.json`):**
- Header:
  - magic `ANDROID!`, header v4, `header_size` 1584, page 4096
  - `ramdisk_size` 0, empty cmdline, `os_version` 0
  - kernel_size 605,261
  - the image is one header page + the padded kernel + a padded 4096-byte all-zero boot_signature block
  - total 614,400 < 0xfac000, a margin of 15,818,752 bytes
- Kernel field:
  - the gzip stream is complete and its ISIZE is correct
  - the tail after the stream equals `tb375fc.dtb`, with valid magic and size
- Shim:
  - the shim equals a fresh compile
  - `shim[8:16]` = 0x40000000
  - `shim[16:24]` = 0x800150 = FD_SIZE + 336
  - `shim[56:60]` = `ARM\x64`
  - code0 is `ADR x1, _Payload` (+336) and code1 is `B _Start`
- FD:
  - the payload equals `SILICIUM_UEFI.fd`, which is exactly 0x800000 bytes
  - offset 0 is an FV (`_FVH`) with length 0x800000
- Memory windows:
  - the decompressed image ends at 0x40800150, below the LK DTB at 0x47c80000
  - the staging area 0x40870000 lies above the image

**c. QEMU aarch64 virt (`logs/11-qemu*.log`). Done.**
- Setup:
  - QEMU 8.2.2 with `-M virt -cpu max -m 2G -nodefaults -S -gdb`
  - gdb wrote the inflated kernel field to 0x40000000 (the LK `kernel_addr`; the virt RAM base is also 0x40000000) and the DTB to 0x47c80000
  - it set pc=0x40000000 and x0=0x47c80000; the CPU starts at EL1h (CPSR 0x3c5)
- Results:
  - The shim reached the relocated copy loop at **0x40870000** with x1 = 0x40000150.
  - It branched back to **0x40000000** with x5 = 0x40000000.
  - At that moment the 8 MiB at 0x40000000 were **byte-identical to `SILICIUM_UEFI.fd`** (same SHA-256), so the overlapping forward copy is correct.
  - The first instruction is now the FV's reset branch `b 0x40009838`. 2,000 instructions later the pc is 0x400098b8, still inside SEC code in the FD.
- Limits: this proves the shim's relocation and jump, and that SEC starts. It says nothing about LK's own decompression or cache state, or about MT6897 MMIO. SEC on virt cannot reach DXE (there is no WDT, GIC or framebuffer at those addresses), so later stages were not traced.

## 6. Deviations from liimagination's notes

| Item | liimagination | Stage 0 |
| --- | --- | --- |
| UniXNU | 7307c26 + UniXNULib diff | 5dc00d2 + the same diff (same package/DarwinBoot sources) |
| Mu_OEM_Sample | not mentioned | needed (`OemPkg`), gitlink pin 84131773 |
| Firmware DTB | 2,428 B, from the unpublished mt6897.dtsi | 1,862 B, mt6897.dtsi re-created from our live FDT; geometry fixed; /chosen initrd removed |
| Build wrapper | private `build-fd.sh` (CpuDxe workaround) | `08-build.sh` (equivalent to `firmware.py`); workaround not needed |
| Boot image | 618,496 B | 614,400 B (smaller DTB and a different build; same structure) |
| FD SHA-256 | 6101a252... | c8ba9245... (not expected to match: different DTB, UniXNULib diff, toolchain and paths) |

## 7. Open risks before a device test

1. **Scan-out frame.** GOP (SimpleFbDxe) and the console draw to the `"Display Reserved"` region, which starts at **0xFD619000** (frame 1). That is liimagination's measurement on their unit (`MemoryMapLib.c`). LK reports 0xfc16f000, where our own fbdiag/loader draws. If our LK scans frame 0, the menu will be drawn into a frame that is never shown, and the screen stays black or shows only the LK logo. This was not changed, per the brief. Check which frame our fbdiag result was visible in before flashing.
2. **Watchdog.** `MT6897Pkg/PlatformSecLib` writes `0x22000000` to TOPRGU WDT_MODE (0x1c00a000) at SEC entry, which disables the hardware watchdog. Together with `boot.timeout = -1`:
   - a hang gives no automatic reset;
   - the menu waits forever;
   - "Return to firmware" leads to BDS, which finds no boot option.

   Recovery: long-press power, then go through the LK menu, fastboot and the stock `boot_a`, with the BROM/mtkclient path as the fallback. This is kept as liimagination has it. If an automatic exit is wanted for the first test, drop `DisableWatchDogTimer()` or re-arm it with a long timeout, and/or keep `timeout = 10`. Either is a decision for you to make.
3. **`UniXNUDxe` is not in the FV.** It is listed only inside `APRIORI DXE { }` in `APRIORI.inc`, and an APRIORI entry does not add the file to the FV. The Boot#### registrar is therefore absent; the a-priori GUID is simply skipped. The menu should still start, because `tb375fcPkg/DeviceBootManagerLib` loads UniXNU straight from the FV at BDS entry. The cost is that no Boot#### or BootOrder variable is written. This is also a deviation from the UniXNU porting contract; add `INF UniXNUPkg/Driver/UniXNUDxe/UniXNUDxe.inf` to `DXE.inc` if that is wanted.
4. **boot_signature block.** The image has `signature_size = 4096` (all zero), written by mkbootimg v4. Our stock `boot_a` and our working `fbdiag-boot_a.img` have 0. liimagination's device-tested 618,496-byte image had the same 4096-byte block, so their LK accepted it. Ours has not been tested.
5. **Appended DTB.** It is minimal (1,862 B, no `/chosen`). Whether our LK uses or ignores a kernel-appended DTB is unknown; their 2,428-byte DTB worked on their LK. `UniXNURamDiskDxe` will see whatever initrd LK's own DT reports (probably the vendor_boot ramdisk). That is not FAT, so no payload entry is expected.
6. **Input.** Volume-down navigation is user-confirmed per liimagination's handoff. Volume-up (KPD bit 17) and power were never verified. There is no UART log: `PcdDebugPrintErrorLevel = 0`, and the Advanced Logger can only be read via the UniXNU Tools QR export once the menu is up.
7. **Not run on hardware.** The image is a DEBUG build and has `hardware_tested=false`. Untested MediaTek code on the boot path:
   - Untested modules in the FV: `Extra.fdf.inc` adds MsBootPolicy, BootManagerMenuApp, SetupBrowser and UFPLoader.
   - DSC mapping: `ArmPsciResetSystemLib`. The build warned that it "does not support LIBRARY_CLASS HwResetSystemLib".
8. **Rollback precondition.** Only `boot_a` would be written. The image is 614,400 bytes, far below 0xfac000, so the vbmeta/AVB footer at 0xfac000 in `boot_a` stays intact as long as only this image's bytes are written (normal `fastboot flash boot_a` behaviour; confirm that the tool does not erase the whole partition). Keep the stock `boot_a` backup ready.

## 8. Where things are

- Output folder: `C:\Users\<user>\Desktop\HakiOS\stage0-out\`
  - `boot.img`, `SILICIUM_UEFI.fd`, `tb375fc.dtb`, `boot.json`, `shim.*`
  - `verify.json`, `fv-modules.txt`, `build-info.txt`, `SHA256SUMS`
  - `logs/`, including `firmware.log`, `basetools.log` and QEMU/gdb
  - `sources/`: the patched DTS and dtsi, `BootShim.S`, `tb375fc.toml`, the UniXNULib patch and all scripts
- Build distro `UniXNU-Build`:
  - `/root/stage0/{src,work,inputs,out,logs,qemu}`, 2.5 GB
  - the live FDT is only at `/root/stage0/inputs/private/`
  - The distro is disposable: `wsl --unregister UniXNU-Build` removes it, including the live-FDT copy.

## 9. Stage 0b: GOP moved to the LK-reported base 0xFC16F000

### Summary

- The LK on our device displays frame 0 (**0xfc16f000**), because the image our loader drew there was visible over the LK logo. What was displayed on liimagination's device is one frame behind that (0x14aa000 = 1840 x 11776).
- So **the "Display Reserved" memory region used by the GOP and the console was moved to 0xFC16F000**. Only one line of the C file `MemoryMapLib.c` was changed.
- The new `boot.img` has sha256 `5cf8c726582c6f81e307c60fda26fb1cb2f3a5684ee88545fb67f89733659488`. The previous image was kept as `boot-fd619000.img`. The 30 checks, `bootimg.py`, and QEMU all passed.

### Where the framebuffer address is set (to change it again quickly)

| Place | What it holds | Used by the GOP? |
| --- | --- | --- |
| **`Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c`, the `"Display Reserved"` entry of `gMemoryDescriptor[]`** (now line 226) | **Base and length of the framebuffer.** `SimpleFbDxe` (the GOP), `FrameBufferSerialPortLib` (the DEBUG console) and SEC all look this region up by the literal name `"Display Reserved"`. SEC zero-fills it, the console keeps its cursor state in its last bytes, and the GOP uses its base as `FrameBufferBase`. | **Yes. This is the only place the address is set.** |
| `tb375fc.dsc`, PCDs `PcdFrameBufferWidth\|2944`, `PcdFrameBufferHeight\|1840`, `PcdFrameBufferColorDepth\|32` | Geometry only. `SimpleFbDxe` derives the pitch as Width × 4 = 11776. There is no address PCD. | Yes, for geometry only. Unchanged. |
| `Resources/DTBs/dts/tb375fc.dts`, node `framebuffer@fc16f000` (`reg = <0 0xfc16f000 0 0x3e90000>`, 2944x1840, stride 11776) | A description for the OS, published as the EFI DTB table and appended to the boot image. | **No.** It was already at 0xfc16f000, so only its comment changed and the DTB is byte-identical (`4a1543fc…`). |
| `Platforms/Lenovo/tb375fcPkg/Include/Tb375fcMarks.h`, `TB375FC_FB_BASE` | The base for the bring-up checkpoint bands. | **No: no source includes this header.** I changed it to 0xFC16F000 anyway, so that it cannot mislead anyone later. |
| `DeviceBootManagerLib.c` (comment at line 28) and `tb375fc.dsc` (comments at lines 153–155) | They still mention 0xFD619000. | No, comments only; left as they were. |

To move the GOP again, edit the base (and length) of the `"Display Reserved"` line in `MemoryMapLib.c`, then rebuild.
- The other descriptors must still tile the LK window 0xFC16F000–0xFFFFF000 with no gap. liimagination saw a data abort with a gap there.
- The length must still cover at least one frame (0x14AA000).
- For example, to go back to frame 1, restore the two lines quoted in the comment above the entry: `"Display Frame 0"` 0xFC16F000/0x014AA000 and `"Display Reserved"` 0xFD619000/0x029E6000.

### Exact change

`sources/memorymaplib-fc16f000.diff`, applied by `sources/14-fb-patch.py`:

```
-  {"Display Frame 0",    0xFC16F000, 0x014AA000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_THROUGH_XN},
+  //  (comment block: stage 0b reason + the two former lines)
...
-  {"Display Reserved",   0xFD619000, 0x029E6000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_THROUGH_XN},
+  {"Display Reserved",   0xFC16F000, 0x03E90000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_THROUGH_XN}, // TB375FC_FB_BASE (stage 0b)
```

- `"Display Reserved"` now spans the whole LK window 0xFC16F000 + 0x3E90000, as one descriptor. The separate `"Display Frame 0"` entry is gone.
- The window stays fully tiled, and the attributes (`MEM_RES`, `Reserv`, `WRITE_THROUGH_XN`) are unchanged.
- As before, the region runs from the scanned frame to the end of the window. The console's position record therefore lands in the 0x92000 tail, which is not scanned out, and not on visible pixels.
- One side effect: SEC now zero-fills the whole window, which includes the visible frame. The LK logo will turn black as soon as SEC runs. That is expected and is also an early sign of life. Before, the clear went to the hidden frames.
- Unchanged:
  - `Tb375fcMarks.h` (value only, not compiled);
  - the DTS (comment only);
  - the DSC, DTB and BootShim. The DTB and BootShim were compared byte for byte with the first build.
  - All other sources, commits, defines and commands.

### Rebuild and verification

Script `sources/14-fb.sh` patched the sources and checked that the DTB is unchanged. Then these ran:
- `08-build.sh` (rc=0, 65 s; FVMAIN_COMPACT 636,112 bytes used, the same as before)
- `10-pack.sh` (UniXNU `bootimg.py` plus `verify_stage0.py`)
- `11-qemu.sh`
- `12-collect.sh`

The wrapper is `15-pack-fb.sh`. I also changed `12-collect.sh` to empty `stage0-out` in place instead of deleting it.

| Artifact | SHA-256 |
| --- | --- |
| `boot.img` (614,400 bytes, GOP 0xFC16F000) | `5cf8c726582c6f81e307c60fda26fb1cb2f3a5684ee88545fb67f89733659488` |
| `SILICIUM_UEFI.fd` | `e7c13122028833bdd077718836773122a4817329afbd83c695c65ab2b28978ea` |
| `tb375fc.dtb` (unchanged) | `4a1543fc526d5ad192d24f5de5e6dfa72deb7c2fbe791f81e89fcf3b6343c897` |
| `boot-fd619000.img` (reference, the first build) | `75756efb692eee8d20d59b63850008bb852c4c29876d146810060cb7f68d7b48` |
| `SILICIUM_UEFI-fd619000.fd` (reference) | `c8ba9245a7a4b04782474c7012b5631adbc3c2ef97f7f986c2f4c2a8130f9716` |

`boot-fd619000.json` and `verify-fd619000.json` are also kept, and `SHA256SUMS` covers every file.

- **`bootimg.py`:** its pack-time round trip passed, and it wrote the new `boot.json`.
- **`verify_stage0.py`: 30 of 30 checks OK** (`verify.json`). The figures:
  - header v4/1584, page 4096, ramdisk 0
  - kernel field 603,367 bytes of gzip + 1,862 bytes of DTB, inflating to 336 + 8,388,608
  - shim fields 0x40000000 / 0x800150 / `ARM\x64`
  - FD exactly 0x800000
  - 614,400 < 0xfac000
- **The new values are in the binary.** SEC and its MemoryMapLib sit in the uncompressed FVMAIN_COMPACT, so I counted the descriptor (address, length) pairs directly in the FD:

  | FD | FC16F000/3E90000 | FC16F000/14AA000 | FD619000/29E6000 |
  | --- | --- | --- | --- |
  | new | 1 | 0 | 0 |
  | first build | 0 | 1 | 1 |

- **QEMU:** the shim reached the relocated copy loop at 0x40870000, branched back to 0x40000000, and the 8 MiB there were byte-identical to the new FD. SEC kept running (`logs/11-qemu*.log`).

Risk 1 in section 7 is now resolved in favour of our own evidence: the GOP draws where our loader was visible. If the screen is still black on the device, the next suspect is no longer the frame offset.
