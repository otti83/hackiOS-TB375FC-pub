# Stage 1c report: UEFI FD that logs into ramoops PMSG, and its loader candidate

Date: 2026-11-28. No device access at all (no adb, fastboot, mtkclient or usbipd).
- The FD was built in `UniXNU-Build`.
- The loader candidate was built in `Ubuntu-24.04`, branch `mt6897-uefi` at `ff0468c`, as the brief's step 5 asks. There is no loader change and no commit.

Output: `C:\Users\<user>\Desktop\HakiOS\stage1c-out\` (`SHA256SUMS` covers every file).

## 1. Files changed (all against the stage-0b tree, the 0xFC16F000 FD `e7c13122…`)

The full diff is `stage1c-out/fd/stage1c-vs-stage0b.diff`. Sources are in `fd/sources/`.

| File | Change |
| --- | --- |
| **new** `Platforms/Lenovo/tb375fcPkg/Library/RamoopsSerialPortLib/RamoopsSerialPortLib.c` (+`.inf`, `Tb375fcRamoops.h`) | SerialPortLib that appends to the ring at 0x480F0000 (see §2). Read/Poll return nothing. It deliberately has no PrintLib, BaseLib, DebugLib or CacheMaintenanceLib dependency, because DebugLib sits on top of it (that would make a library cycle or a recursive ASSERT). |
| **new** `.../RamoopsSerialPortLibSec.c` (+`.inf`) | The same code with `TB375FC_RAMOOPS_SEC=1`. `SerialPortInitialize()` writes the boot banner once per FD start. A non-zero-initialised `.data` flag lives in the XIP SEC image, so it is fresh on every copy of the FD. |
| `tb375fc.dsc:252` | `PcdDebugPrintErrorLevel` changed from `0x00000000` to **`0x800000CF`** (ERROR, WARN, LOAD, INFO, INIT, FS, DISPATCH; no VERBOSE). |
| `tb375fc.dsc:379-383` | New `[LibraryClasses] SerialPortLib\|…RamoopsSerialPortLib.inf` and `[LibraryClasses.common.SEC] SerialPortLib\|…RamoopsSerialPortLibSec.inf`. These replace SiliciumPkg's `FrameBufferSerialPortLib` everywhere; the build has no FrameBufferSerialPortLib object at all. |
| `MemoryMapLib.c:81` | `"PStore"` 0x48090000 + 0xE0000 (= the whole pstore, 0x48090000..0x48170000) stays Reserved; its MMU attribute changes from `WRITE_BACK` to **`UNCACHED_UNBUFFERED`**. |
| `MemoryMapLib.c:99-101` | `"DDR Mid 2"` (0x48A00000..0x66F00000, Conv) is split into 0x48A00000..0x4B000000 + **`"HakiOS Loader"` 0x4B000000 + 0x1000, Reserved** + 0x4B001000..0x66F00000. The DXE memory map in QEMU shows the allocation ranges skip it: `0x48A00000-0x4AFFFFFF`, `0x4B001000-0x66EFFFFF`. |
| `MemoryMapLib.c:233` | Unchanged: `"Display Reserved"` 0xFC16F000 + 0x3E90000. |
| `MT6897Pkg/.../PlatformSecLib/AArch64/PlatformHelper.S` | `PlatformAssemblyInitialize` is the first `bl` of `_ModuleEntryPoint`: there is no stack and the MMU is off. It is now a leaf that appends `[HAKIOS-UEFI] SEC: _ModuleEntryPoint reached (first instruction, MMU off)` to the ring, using the same header rules and `dc civac` per byte, then `dsb sy`. It uses only x4..x13 and keeps x0..x3 and x30. |
| `MT6897Pkg/.../PlatformSecLib/PlatformSec.c` (+ `SerialPortLib` in the `.inf`) | `PlatformInitialize` runs `SerialPortInitialize()` (the banner), writes a marker, disables the watchdog (unchanged), then writes a second marker. |
| `SiliciumPkg/Sec/Sec.c` (upstream file, patched in this tree only) | `DEBUG_ERROR` markers around InitializeMemory (MemoryPeim, MMU on), PlatformPeim failure, FVMAIN decompression and DXE-core load; failures now print their status. |
| `UniXNULib/Config.c:50` | Built-in `boot.timeout` changed from `-1` to **`10`** (see §4). |
| `UniXNULib/Main.c:41` | `UniXNULogYieldPanel()` is now a no-op. DEBUG no longer reaches the panel, so the menu's own log lines (`menu: shown …`) keep going to the ring. |
| `21-build.sh` (build environment) | Adds `PYTHONHASHSEED=0`. Without it, the PcdDxe database order was random, so each build gave a different FD. With it, two clean builds gave the same FD, `8ef4050f…`. The stage-0/0b FDs were built without the seed. |

Everything else is identical to stage 0b: modules, BootShim, DTB, framebuffer 0xFC16F000, watchdog disable and `PcdDebugPropertyMask 0x2F`. The `0x2F` mask means ASSERT, print, code and clear-memory are on, and an ASSERT deadloops.

Build: DEBUG CLANGPDB, rc=0, about 61 s. FVMAIN_COMPACT uses 635,240 of 8,388,608 bytes. FD `SILICIUM_UEFI-log.fd` is 8,388,608 bytes, sha256 **`8ef4050f903a6d9173f8e46c371d8bd4c8f1de692c24f3d3f31d4dfb781943c6`**.

## 2. The log ring

- **Layout.** Linux `struct persistent_ram_buffer`, ecc 0, at 0x480F0000:

  | Offset | Field |
  | --- | --- |
  | +0 | `sig` 0x43474244 (`DBGC`) |
  | +4 | `start` (next write offset) |
  | +8 | `size` |
  | +12 | `data[0x7FFF4]` |

  This is the same layout as the loader's `struct ramoops_hdr` (`mtkdbg.h`) and `pmsgreq.h`.
- **Validity.** The header is valid when `sig == DBGC`, `size <= cap`, `start <= size` and `start < cap`; this is Linux's test plus the loader's. An invalid header is reset to `start = size = 0`.
- **Write.** Each byte goes to `data[start]`, then `start = (start + 1) % cap` and `size = min(size + 1, cap)`.
  - Data is cleaned first, then the header is updated, then the header line is cleaned, each step followed by `dsb sy`. A reset therefore loses at most the bytes of the write in progress.
  - All accesses are volatile bytes or aligned 32-bit words, so they are legal on Device memory with the MMU off.
- **Content.** The UEFI only appends. Text already in pmsg (Android's own pmsg records, the loader's `-` wipe) stays until the ring wraps.
- **Boot counter.** The SEC instance scans the live bytes in logical order, so it also finds a banner split across the ring end. It takes the largest `[HAKIOS-UEFI] boot #N` it finds and writes N+1. The build date in the banner is `SOURCE_DATE_EPOCH` (the Mu-Silicium commit date), not the wall-clock date.
- **Order of lines on the device:**
  1. `SEC: _ModuleEntryPoint reached` (asm)
  2. `boot #N` banner
  3. `SEC: PlatformInitialize … disabling watchdog`
  4. `SEC: watchdog disabled, entering SecMain`
  5. `Project Silicium …` version lines
  6. `SEC: InitializeMemory`, then `MMU In` (upstream's own line), then `SEC: memory map and MMU ready`
  7. `SEC: constructors done, decompressing FVMAIN`
  8. `SEC: FVMAIN decompressed, loading DXE core`
  9. DXE core and `Loading driver …` lines, UniXNU's `UNIXNU: …` lines, and exception dumps or ASSERTs if something fails.

  **Where the text stops is where the boot stops.**

## 3. QEMU results

### 3a. The FD alone (`UniXNU-Build`)

Script `fd/sources/22-qemu.sh`:
- QEMU 8.2.2 virt, `-cpu max -m 4G`.
- gdb placed the FD at 0x40000000, the DTB at 0x47c80000 and a prepared PMSG zone at 0x480f0000, set pc=0x40000000 and x0=DTB, then detached.
- After 20 s the QEMU monitor stopped the VM and saved 0x480f0000+0x80000.

The decoded text is in `stage1c-out/qemu/*-ring-text.txt` and the raw zones are next to it.

| Case | Zone before | Header after (Linux-valid) | Result |
| --- | --- | --- | --- |
| a | all zero (invalid) | start = size = 0x5158 | Header created. 20,824 bytes of text: all SEC markers, `boot #1`, DXE core, the drivers up to ArmGicDxe, then `Data abort: Synchronous external abort … FAR 0x0C400004` (virt has no MT6897 GIC) and `ASSERT [ArmCpuDxe] DefaultExceptionHandler.c(339)` |
| b | valid ring holding Android-like text + `boot #4` | start = size = 0x51f7 | The old text is kept, then **`boot #5`** and the same log |
| c | full ring, start = cap − 40 | size = cap, start = 0x5130 | The write wrapped at once. The old banner was overwritten by the first marker, so the count is `boot #1`, as designed. |
| d | full ring, start = 1000, `boot #41` straddling the physical end | size = cap | **`boot #42`**: the split banner was found |

### 3b. Loader + new FD end to end (Ubuntu-24.04)

`scripts/wsl/qemu-chain-test.sh uefi` was run with `UEFI_FD` = the new FD:
- **All 6 cases passed** (a, b+replay c, d, e, f, g). Log: `logs/qemu-chain-uefi.txt`; per-case logs: `logs/qemu-chain-uefi/`.
- 0x800000 bytes at 0x40000000 = the new FD, byte for byte (`8ef4050f…`).
- At the branch, LK's x0..x3, SP, PSTATE, SCTLR (M=0 C=0 I=0) and VBAR were restored.

That test stops at the FD entry. That the FD then writes the ring is shown by 3a, from the same entry state with the MMU off.

### 3c. Not shown in QEMU

- MT6897 hardware, cache or MMU behaviour.
- LK or kedump touching pstore across a reset.
- Linux reading the zone back.

## 4. Menu timeout

- UniXNU's built-in config is now `timeout = 10`.
- When it runs out, UniXNU takes the default entry, which liimagination's notes say is "Return to firmware". BDS then finds no boot option. liimagination recorded that it printed "No Operating System Found" and **reset the board**.
- On our unit, that reset goes LK → loader → Android, because the nonce was already used and the requests were wiped. This gives an automatic way back without a long press, if the menu is reached. It has not been tested on our unit.
- The hardware watchdog is still disabled by SEC, as before. A hang before the menu still needs a long press, and the log tells where it hung.

## 5. Device candidate (Ubuntu-24.04, `mt6897-uefi` @ `ff0468c`, no loader change)

Script: `fd/sources/30-candidate.sh`.
- It runs the same commands as `build-images.sh uefi`:
  - `loader/build.sh`
  - `chainboot.py STOCK mtkloader.bin … --uefi SILICIUM_UEFI-log.fd`
  - `avbfooter.py STOCK …` (STOCK = `tools-local/boot_a-stock.bin`, sha `0cdc2121…`, identical to `~/hakios/device-backup/full/boot_a.bin`)
- The only difference is that it writes into `stage1c-out`, so `~/hakios/device-images` (the stage-1b images) is untouched.

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `loader-uefi-log-boot_a-full.bin` (whole boot_a, vbmeta at 0xde2000) | 67,108,864 | `c219016983e0337342e1b50e9fe01d205d423a40ab4777ae0fed741f74ccc0ae` |
| `loader-uefi-log-boot_a.img` | 14,557,184 | `2ced427009905e6fee53b98fc6fd72f2300a01f53f925f3d4ad1980215ef564b` |
| `mtkloader-uefi.bin` (identical to stage 1b) | 41,644 | `7bd0241ad18dd510b67fa532839891f1b8a521004568804f2e751e784b2158c0` |
| `SILICIUM_UEFI-log.fd` | 8,388,608 | `8ef4050f903a6d9173f8e46c371d8bd4c8f1de692c24f3d3f31d4dfb781943c6` |

`verify_candidate.py` (the stage-1b checker plus 5 stage-1c checks) passed **ALL 38** (`verify_candidate.txt`). The 5 new checks:
- the FD has the SEC markers and the banner;
- one descriptor covers the whole pstore;
- the marker and nonce page 0x4b000000 + 0x1000 is reserved and matches the build's `HAKIOS_LOADER_MARKER`;
- the 0xfc16f000 framebuffer is kept;
- the loader's pmsg zone equals the log ring.

The other 33 checks are as in stage 1b:
- header and AVB;
- the stock vbmeta byte for byte at 0xde2000;
- loader, stock Image and FD byte for byte;
- no range clashes.

`git status` of the loader repo is unchanged: only the pre-existing untracked `loader/avbfooter.py`.

## 6. Reading the log on Android

1. After the test, Android boots (after a long press, or the automatic reset in §4). The kernel's ramoops finds a valid `DBGC` header in the PMSG zone and exposes the old content as **`/sys/fs/pstore/pmsg-ramoops-0`**.
   - **Linux only shows it if the header is valid** (sig, `size <= cap`, `start <= size`); the FD guarantees that.
   - The file is the live bytes in logical order.
2. Read it as root:
   ```
   su -c 'strings /sys/fs/pstore/pmsg-ramoops-0 | grep -A400 HAKIOS-UEFI'
   ```
   Or copy the file out and look for the last `[HAKIOS-UEFI] boot #N` block; the newest run has the largest N.
   - The zone may also hold Android logd's binary pmsg records from the earlier boot and the loader's `-` wipe, so use `strings` or `grep -a`.
   - The loader's own lines are in `console-ramoops-0`, not here.
3. If there is **no `[HAKIOS-UEFI]` text at all**, the FD's first instruction never ran, or the zone was rewritten before Linux saw it.
   - Check `console-ramoops-0` for the loader's `boot: UEFI (requested)` line.
   - Check whether LK or kedump restores or clears pstore (§7).

## 7. Risks and open points

1. **LK / kedump and pstore.** We rely on DRAM keeping 0x480F0000 across the long-press reset, as the coordinator observed for ramoops. If LK restores an older pstore snapshot (expdb) before Linux starts, the UEFI text could be replaced. The previous run's observation ("ramoops intact") suggests it is not.
2. **The first marker assumes the MMU is off at FD entry.** That is LK's state, and the loader restores it (QEMU 3b: SCTLR M=0). If the MMU were on with a map that lacks 0x480F0000, the first marker would fault before the vectors are set, and we would see no text at all.
3. **Speed.** Every byte costs a `dc civac`, and the stores go to uncached memory. The boot is a little slower than before; it is not significant at this log volume (about 21 KB up to the GIC on QEMU).
4. **The 512 KiB ring can wrap.** Android's pmsg data and earlier UEFI runs are overwritten oldest-first. VERBOSE is off for this reason. If a later run needs VERBOSE, read the log after every run.
5. **The panel no longer shows DEBUG text.** FrameBufferSerialPortLib is out. SEC's `ClearFrameBuffer()` still zeroes 0xFC16F000 + 0x3E90000. **If the LK logo or the loader's "Booting UEFI" vanished last time, SEC had already run.** Please note that observation on the next test.
6. **Mixed content.** Android logd's binary pmsg records share the zone (see §6).
7. **Menu timeout 10 s → BDS reset** is liimagination's observation, not ours (§4).
8. **Not run on the device** (by rule). QEMU covers the ring code and the SEC→DXE path, but not the MT6897 MMIO.

## 8. Commands (all scripts in `stage1c-out/fd/sources/`)

**In UniXNU-Build:**
- `20-setup.sh`: copies `/root/stage0/work` (stage 0b), adds the library, and runs `20-patch.py`.
- `21-build.sh`: a clean `build -p tb375fcPkg/tb375fc.dsc -a AARCH64 -b DEBUG -t CLANGPDB -D FD_BASE=0x40000000 -D FD_SIZE=0x800000 -D FD_BLOCKS=2048`, with `PYTHONHASHSEED=0` and `SOURCE_DATE_EPOCH`.
- `22-qemu.sh` together with `ring.py`.
- `24-diff.sh`.
- `23-export-fd.sh`.

**In Ubuntu-24.04:**
- `30-candidate.sh`.
- `UEFI_FD=…/SILICIUM_UEFI-log.fd scripts/wsl/qemu-chain-test.sh uefi`.
