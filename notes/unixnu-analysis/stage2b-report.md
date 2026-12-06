# Stage 2b report: the UniXNU payload inside boot_a, handed to the UEFI FD by the loader

Date: 2026-11-29. **No device access** (no adb, fastboot, mtkclient or usbipd; no partition written; nothing pushed).
- The loader work was done in `Ubuntu-24.04` (`~/hakios/xnu-kernel-mtk-helio`, branch `mt6897-uefi`), commit **`f0426eb`** (parent `ff0468c`).
  - `loader/avbfooter.py` is still untracked.
  - The local `devices/tb375fc/board.toml` (git-ignored, `[ramoops] region`) is unchanged.
- The FD was built in `UniXNU-Build` (`/root/stage2b`).
- Apple-derived files (`payload.img` and the images that contain it) are only in `stage2b-out\`, `stage2-out\` and the WSL build folders. Nothing was committed or published.

Output: `C:\Users\<user>\Desktop\HakiOS\stage2b-out\` (`SHA256SUMS`, 61 files).

## 1. Design and implementation (task 1, commit `f0426eb`)

### Container (`loader/chainboot.py --uefi-payload FAT [--uefi-payload-dest ADDR]`)
- It requires `--uefi`.
- The UEPL header goes at the next 4 KiB boundary after the UEFD container. It takes a 4 KiB block of its own, and the FAT follows it:

  | Offset | Field |
  | --- | --- |
  | 0 | u32 magic `"UEPL"` (0x4c504555) |
  | 4 | u32 flags (bit 0 = crc32; required) |
  | 8 | u64 size |
  | 16 | u64 dest (0x66f00000) |
  | 24 | sha256[32] (for records) |
  | 56 | u32 crc32 (zlib) |
  | 60 | u32 data_off = 0x1000 |

- The program's arm64 header word at **0x20** holds the UEPL offset from `_start`. It is otherwise unused; 0 means no payload. This explicit pointer means stale DRAM beyond the blob is never scanned for a container.
- chainboot refuses the following:
  - a FAT that is not FAT32, has no 55 AA, has a size that is not a multiple of 512, or is larger than 64 MiB;
  - a volume larger than its file;
  - a destination that is unaligned or ends above 4 GiB;
  - an inflated blob larger than **0x7c80000** (LK's `mb_kernel`; override with `HAKIOS_INFLATE_MAX`).

### Loader (`loader/uefipl.h`, new; `mtkloader.c`; `start.S`)
- **`uefipl.h`** is plain C and is shared with the host test, as `pmsgreq.h` is. It has two parts:
  - `uepl_check()` checks, in this order:
    - the header is 4 KiB-aligned and lies inside `image_size`;
    - the magic;
    - the flags (CRC-32 required);
    - `data_off` is 0x1000;
    - the size is a non-zero multiple of 512;
    - the size is at most 0x4000000;
    - the FAT lies inside `image_size` (overflow-safe);
    - `dest` is 0x66f00000;
    - the FAT32 boot sector: `55 AA` at 510, `"FAT32"` at 82, 512-byte sectors, `TotSec32 × 512` ≤ size.
  - `fdt_initrd_find()` / `fdt_initrd_set()`:
    - The walk is bounded. Every offset is checked against `totalsize` and `dtb_size()`, and the version must be ≥ 17.
    - `/chosen` must be a direct child of the root, and only once.
    - Each property must appear once, directly in `/chosen`, with a length of 4 or 8 bytes. These are the lengths `UniXNURamDiskDxe` reads.
    - The cells are written big-endian at the property's own length. Nothing is resized, and a 4-byte cell refuses a value above 4 GiB.
- **`start.S`** has two new routines:
  - `crc32_range`: ARMv8 `crc32x`, 16 bytes per `ldp`. This suits device memory: aligned access and no SIMD.
  - `copy_range16`: a forward `ldp`/`stp` copy, ending with `dsb`.
- **`boot_uefi()`** keeps the FD checks unchanged. Then:
  1. `uefi_payload_find()`: word 0x20 is 0 → the FD alone, as in stage 1d. The UEPL must not start before the FD ends. Any `uepl_check` failure → `boot: the UEFI payload (UEPL) <why>: Android`.
  2. `uefi_payload_prepare()`. Nothing is written yet, and every failure here starts Android:
     - clash checks: the window must not meet pstore/ramoops, LK's DTB, the marker and nonce page, the scratch or XNU's log (`uefi_area_clash`), the whole image LK loaded (the FD source and target and the payload source), or the stub;
     - `fdt_initrd_find` on LK's DTB (`lk_entry[0]`);
     - `dcache_clean_range` (clean+invalidate) over the source, so that any line LK left dirty goes to DRAM;
     - CRC-32 of the source.
     - Log line: `UEFI: payload <size> bytes at <src>, CRC-32 <crc> checked in <ms> ms; LK's /chosen initrd <old>..<old> (4+4 bytes)`.
  3. The existing log line, the "Booting UEFI" screen and the 1 s wait.
  4. `uefi_payload_place()`, **before** `marker_set` and the stub:
     - clean+invalidate the window, so that no line of LK's ramdisk can later be written back over the copy;
     - `copy_range16`;
     - clean+invalidate again;
     - CRC-32 of the copy;
     - clean the two cells, `fdt_initrd_set`, clean them again, then re-parse and compare.
     - Logs: `UEFI: payload 0x4000000 -> 0x66f00000, copied and checked in <ms> ms` and `UEFI: LK's /chosen linux,initrd-start/end <old> -> 0x66f00000..0x6af00000`.
     - **On a failure here**, the loader logs the reason, makes the console durable and calls **PSCI SYSTEM_RESET**. It does not start Android. LK keeps its own ramdisk at the same 0x66f00000 (mblock `mb_ramdisk`), so Android would boot without a valid initramfs. The request is already wiped, so the next boot is Android.
     - This deviates on purpose from "fall back to Android on a CRC mismatch". The CRC mismatch that can happen in practice, a damaged source, is caught before the copy and does fall back to Android.
  5. As before: the nonce record, the durable cleans, and the stub copies the FD over 0x40000000.
- **Copy order.** The payload is copied first.
  - Its source starts at `load + uepl_off + 0x1000` = 0x429c8000. That is above the FD's source end, and the FD target 0x40000000..0x40800000 lies below the FD source (dst ≤ src is checked). So the FD copy can never reach the payload source.
  - Its destination 0x66f00000..0x6af00000 lies outside the image (0x40000000..0x46a00000) and away from the stub (0x4a000000).
  - `verify_candidate.py` checks both facts.
- **Android path unchanged** (`stage2b-out/logs/android-path-unchanged.txt`). The `ff0468c` and `f0426eb` sources were compiled for tb375fc with `-ffunction-sections`, and each function's code bytes and relocations were compared. String-literal addends were ignored, because new strings shift them.
  - With the shipped flags, `chain_android`, `rescue_log`, `out`, `dbg_putc` and `fb_rect` are identical. `mtkloader_main` differs only because `boot_uefi` is inlined into it.
  - With `-fno-inline`, 18 functions are identical, including `mtkloader_main`, `boot_choice`, `pmsg_requests`, `chain_android`, `marker_*`, `display_find` and `fbcon_*`. Only `boot_uefi` differs.
  - The source diff of `mtkloader.c` is additions only: the include, the new functions before `boot_uefi`, and two blocks inside it.

## 2. What LK accepts (task 2: evidence)

Sources:
- the LK image `~/hakios/device-backup/full/lk_a.bin`, the "lk" part (file offset 0x200, size 0x102a60), disassembled with llvm-objdump; strings were cross-referenced through ADRP/ADD;
- the LK logs in `tools-local/expdb-*.bin`.

| Finding | Evidence |
| --- | --- |
| LK reserves the kernel area: `mblock-R[0] 0x40000000 size 0x7c80000 name:mb_kernel`, followed by `mb_dtb` 0x47c80000 + 4 MiB | `mblock_show_internal` lines in every expdb dump |
| `boot_linux_fdt` looks up `mb_kernel` (`ldp x4, x20, [x0]`), requires `kernel_addr == start` ("kernel_addr … is not taken from mb"), then calls `decompress_kernel(src, kernel VA, zimage_size, w20 = mb_kernel size)` | LK +0x10bb4..0x10c70 |
| `decompress_kernel(in, out, inlen, outlen)`, gzip case: parses the gzip header, calls `inflateInit2(-15)` (raw deflate), sets `next_out = out`, `avail_out = outlen`, makes **one `inflate(Z_FINISH)` call** and succeeds only on `Z_STREAM_END`. On any other result it prints "inflate() error!" and the boot fails. **The output limit is therefore exactly 0x7c80000 (130,547,712 B).** | LK +0xf148..0xf448 (`z_stream` at sp: next_in @0, avail_in @8, next_out @0x18, avail_out @0x20) |
| With raw deflate, LK **does not check the gzip CRC32 trailer**, and bytes after the deflate stream are never written to 0x40000000 | same |
| The previously accepted case: `kernel_sz=0x0126a70c` (19.3 MB gz, 43.8 MB inflated), `decompress_kernel takes 968 ms` | expdb-after-panic / before-clear |
| LK's ramdisk: `mblock-R[11] 0x66f00000 size 0x4000000 name:mb_ramdisk`; `ramdisk @ 0x66f00000 (28807387)` | expdb |

Conclusions:
- The stage-2b kernel field is 24,244,504 B gz and inflates to **110,919,680 B (0x69c8000)**. That is below 0x7c80000, with 19,628,032 B to spare, and `image_size` ends at 0x46a00000, below the DTB.
- By scaling the 968 ms measurement, inflating should take about 2.5 s. This has not been measured.
- **The suggested fallback, storing the payload uncompressed after the gzip stream, is not viable.** LK leaves those bytes in its load buffer, at an address the loader does not know. It would only become relevant if a future payload exceeded the room; `chainboot.py` refuses that case. Shrinking the FAT (stage 2: ≥ 54 MiB) is the lever.
- **vbmeta / BOOTLOOP_ANALYSIS rules:**
  - The image (24,252,416 B) is **larger than the stock 16,433,152 B**, so the stock vbmeta at 0xfac000 would be overwritten.
  - The full image `loader-payload-boot_a-full.bin` therefore puts the stock 1,664-byte AVB0 blob, unchanged, at **0x1721000**, with a footer that says so (`avbfooter.py`).
  - `verify_candidate.py` checks the blob byte for byte, the zero padding and the footer fields.
  - **Write only the 64 MiB full image**, never the `.img` alone. The image is too large for the 7 s BROM window, so use root `dd` from Android as in "Plan A".
  - Hash mismatch under orange state was already accepted, with the same footer scheme as stages 1b–1d.

## 3. Version match and the FD rebuild (task 3)

The payload was built at UniXNU `5dc00d2` with DarwinBoot `3c75734`. The stage-1d tree (`/root/stage1d/work-alpha/tree`) uses:
- the same `package/` except UniXNULib `Config.c` (comment only), `Internal.h`, `Main.c` (log routing), `Menu.c` (log order) and `Ui.c` (GOP logs). The boot-entry format (`unixnu.toml` v1, `type = "xnu"`) and the config search are unchanged;
- byte-identical `drivers/DarwinBoot`, the same `3c75734`, so the ADT and kernel handoff contract is the payload's;
- an identical `UniXNURamDiskDxe.c`.

**One incompatibility was found.**
- `UniXNURamDiskDxe` reads LK's tree from the entry-argument HOB `DAEE82E6-8090-4E72-BFB9-78C13CD4E359`. The Mu-Silicium `964a886f` SEC never builds that HOB.
- The device log of the user's stage-1d run (`docs/uefi-first-menu-tb375fc-2026-11-28.log`) shows `UNIXNURAMDISK: no entry argument HOB`. Without a fix, the payload would never be seen ("config: none found").

The FD was rebuilt from the stage-1d **candidate B** tree, which keeps both stage-1d fixes: `TB375FC_DISPLAY_ALPHA_OFF 1` and `Tb375fcPsciResetSystemLib`. The rebuild adds `fd/sources/50-patch-hob.py`, the same fix UniXNU documents for marble:

| File | Change |
| --- | --- |
| `SiliciumPkg.dec` | `gSiliciumEntryArgHobGuid = {0xDAEE82E6, …}` |
| `Sec/Sec.inf` | `[Guids] gSiliciumEntryArgHobGuid` (CRLF kept) |
| `Sec/AArch64/ModuleEntryPoint.S` | `mov x19, x0` as the first instruction. x19 is untouched up to SecEntry: PlatformAssemblyInitialize uses x4..x13, ArmEnableVFP x0..x2, SetupExceptionLevel x0, the stack clear x3..x6. It is passed as SecEntry's third argument (`mov x2, x19`, `blr x9`) |
| `Sec/Sec.c` | `SecEntry`/`SecMain` take `UINT64 EntryArg`. After InitializeMemory: `BuildGuidDataHob(&gSiliciumEntryArgHobGuid, &EntryArg, 8)` and the log line `[HAKIOS-UEFI] SEC: entry x0 0x%lx kept in the entry-argument HOB` |

Builds (DEBUG CLANGPDB, the same environment and command as stage 1d; `fd/sources/51-setup-build.sh`):

| FD | SHA-256 |
| --- | --- |
| repro: the stage-1d alpha tree rebuilt unchanged | `e94299975a0c…` |
| **`SILICIUM_UEFI-2b-alpha.fd`** (device) | **`d25704e2edfeef38f4c54b998687e6912d29c58cb918047aa3761f77d84c9cc1`** |
| `qemu/SILICIUM_UEFI-2b-qemu-gic-TEST-ONLY.fd` (virt GIC; **never for the device**) | `cabdbcc47d5e…` |

`fd/fd-compare.txt` (`54-compare-fd.py`) unpacks FVMAIN and maps the two build paths, which have the same length, onto each other:
- **Stage-1d B vs repro:** FVMAIN differs only in 349 bytes, all of them inside CodeView RSDS debug records. SEC differs in 8 RSDS bytes plus 3 bytes of the LZMA section header that follows. The build therefore reproduces stage 1d except for debug IDs.
- **Repro vs 2b-alpha:** FVMAIN differs again only in RSDS bytes, so **all DXE modules are unchanged**. Only SEC changes.
- The device FD rebuilt to the same hash twice, with LF and with CRLF patching.

## 4. Images (task 4; `fd/sources/60-candidate.sh`, log `logs/60-candidate.log`)

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `loader-payload-boot_a.img` | 24,252,416 | `d190c76fa2606c8bd1732764f6e93dba61d6e80ccb155c26ac2dae1912796cdc` |
| **`loader-payload-boot_a-full.bin`** (whole partition, vbmeta at 0x1721000) | 67,108,864 | **`dfd57a5053f096bfcfa455c338071c3150c06e960839068c1474c6e489b13185`** |
| `mtkloader-payload.bin` (tb375fc, rebuilt from `f0426eb` to the same hash) | 48,284 | `14cfef5ecf220002e775ee7adb5bcfb2f63c10d42f919861c89a351dd7af152e` |
| `SILICIUM_UEFI-2b-alpha.fd` | 8,388,608 | `d25704e2…` |
| payload (input, `stage2-out`) | 67,108,864 | `f782847b…` (CRC-32 0xc019c546) |
| stock (input, `tools-local/boot_a-stock.bin`) | | `0cdc2121…` |

`verify_candidate.txt` reports **ALL PASSED, 63 checks**:
- the stage-1d checks;
- the UEPL header against the payload: sha256 and CRC-32;
- the FAT byte for byte, and its boot sector;
- the inflated size ≤ `mb_kernel`;
- the payload source and window against every reserved area, the image and the stub;
- the window inside `mb_ramdisk` / "Boot Ramdisk";
- the SEC HOB line and GUID;
- `UniXNURamDiskDxe` in FVMAIN;
- the FD's "Boot Ramdisk" descriptor;
- the payload code in the loader.

`SHA256SUMS` covers everything in `stage2b-out` except `work/`.

## 5. Host tests (task 5)

| Test | Result |
| --- | --- |
| `tests/run.sh` (`logs/tests-run.txt`) | **tests: ok**. `chainboot_test.py`: 12 tests, 3 new (`uefi_payload_after_the_fd_4k_aligned`, `uefi_payload_word_is_zero_without_one`, `uefi_payload_refusals` with 7 refusals). New `uefipl_test`: 4/8-byte cells, only the cell bytes change, `totalsize` kept, 6 bad trees, 5 broken headers/structures, a good container, 9 bad fields, 6 bad layouts/boot sectors, a CRC vector. `tools/lint.sh`: ok |
| `qemu-chain-test.sh uefi-payload` (new; `logs/qemu-uefi-payload*`) | **all 5 cases passed**, details below |
| `qemu-chain-test.sh uefi-payload-android` (no request, image with FD + payload) | **PASS**: `Linux version 6.1.78-android14-11` banner |
| `loader`, `uefi-android`, `uefi` (the 6 stage-1b pmsg cases, now with the 2b FD) | **PASS** / **PASS** / **all 6 passed** |
| FD in QEMU with the patched tree (`fd/sources/70-qemu-fd.sh`; `qemu-fd*/`) | **PASS**, details below |

Setup of the QEMU loader cases:
- QEMU's DTB gets LK-style 4-byte `/chosen` cells: 0x66f00000..0x67000000 over a 1 MiB random stand-in for LK's ramdisk at 0x66f00000.
- Entry is LK-style: the blob at 0x40000000, x0 = 0x47c80000, EL1, MMU off.
- `qemu-uefi-check.py` was extended with `--payload`, `--initrd`, `--intact` and `--save-dtb`.

Results:
- **good** (valid nonce + an XNU token):
  - The uefi path was taken, and the pmsg zone was wiped with `-` only.
  - The nonce record holds 0x0123456789abcdef in all 3 copies.
  - **The 64 MiB at 0x66f00000 equal payload.img byte for byte** (sha256 `f782847b…`).
  - **`/chosen` reads 0x66f00000..0x6af00000, 4-byte cells, `totalsize` unchanged.**
  - The 8 MiB at 0x40000000 are the FD byte for byte.
  - At the branch: x0 = 0x47c80000; x1..x3, SP, EL1h/DAIF, SCTLR_EL1 0x30c50838 and VBAR 0 are as LK left them.
  - The requests are still wiped and the record is in place.
  - Console: `UEFI: payload … CRC-32 0xc019c546 checked in 356 ms`, `copied and checked in 473 ms`, `/chosen … 0x66f00000..0x67000000 -> 0x66f00000..0x6af00000`. These are QEMU times, not the device's.
- **noflag:** Android; the stand-in and the cells are untouched.
- **noinitrd** (a tree without the cells): Android, `the UEFI payload cannot be handed over: LK's /chosen has no linux,initrd-start or linux,initrd-end`; untouched.
- **badmagic:** Android, `the UEFI payload (UEPL) has no "UEPL" magic`; untouched.
- **badcrc** (one FAT byte flipped): Android, `has CRC-32 0x5634d8ae, its header says 0xc019c546 (a damaged image)`; untouched.
- In every Android case the nonce record is unchanged.

**FD run.** QEMU 8.2.2 ran the QEMU-GIC variant of the 2b FD.
- Setup: `tb375fc.dtb` was given LK's cells (0x66f00000..0x68b246ed) and then patched **by the loader's own `uefipl.h` code** (`uefipl_test patch`) to 0x66f00000..0x6af00000. payload.img was placed at 0x66f00000, and the FD was entered with x0 = the tree.
- The ring shows:
  ```
  [HAKIOS-UEFI] SEC: entry x0 0x47C80000 kept in the entry-argument HOB
  UNIXNURAMDISK: initrd block device 0x66F00000 size 0x4000000 Success
  UNIXNU: config: loaded \EFI\UniXNU\unixnu.toml
  UNIXNU: menu: shown 3 entries, default 0 'xnu', timeout 5000 ms
  UNIXNU: menu: entry 0 id 'xnu' title 'UniXNU (TB375FC, RAM root)' (default)
  UNIXNU: menu: timeout, booting default 0
  ```
- `qemu-fd-virt-off/menu-fb.png` shows the menu: "config: \EFI\UniXNU\unixnu.toml", "1 UniXNU (TB375FC, RAM root) xnu", "Booting … in 4 s".
- **At EL1** (`virtualization=off`, `qemu-fd-virt-off/`), DarwinBoot loads the kernel and logs `DARWINBOOT: hand-off to the kernel`.
- **At EL2** (`virtualization=on`, `qemu-fd/`), DarwinBoot refuses: `DarwinCurrentEl() != 4` gives "unsupported inputs or exception level". UniXNU logs `entry 0 returned Unsupported` and redraws the menu without a timeout. That is QEMU's EL, not the device's: on the TB375FC the FD runs at EL1 under GenieZone (stage 1b).
- What happens after the handoff (XNU on virt with the MT6897 ADT) was not evaluated.

## 6. What the user will see, and the way back

1. In Android, run `tools/boot-uefi.sh`, which writes `HAKIOS:BOOT-UEFI:<nonce>` to `/dev/pmsg0` and reboots. As in stages 1b–1d, the token is only taken if pmsg survives (an abnormal reset).
2. LK logo, then LK inflates about 111 MB: an estimated 2–3 s more than before.
3. The loader draws **"Booting UEFI"**, waits 1 s, and checks, copies and checks the 64 MiB. This takes an unknown time with the MMU off; it is logged in ms.
4. The FD starts with candidate B's display fix. The UniXNU menu shows **3 entries**: "UniXNU (TB375FC, RAM root)" (default), "Restart" and "Power off". The footer reads "config: \EFI\UniXNU\unixnu.toml".
5. After 5 s, XNU boots by itself. DarwinBoot hands off, then come XNU's verbose console, the panic screen, or `HAKIOS-INIT:` lines (stage 2 §5).

The way back:
- "Restart" and "Power off" in the menu are PSCI SYSTEM_RESET (stage 1d).
- Once XNU runs there is **no watchdog**. A hang needs a **long press on power**. The request is wiped and the nonce recorded, so the next boot is Android.
- A long press is a cold reset that **loses DRAM**: the ramoops and pmsg logs of that run are gone. Only an earlier warm path keeps them.
- A loader failure after the copy resets by itself, then boots Android.

## 7. Remaining risks for the device test

1. **LK inflating 110.9 MB.** By code it fits: the output room is 0x7c80000 and the result is checked by `Z_STREAM_END`. Only 43.8 MB has been seen on hardware. If it fails, LK prints `inflate() error` / `decompress kernel image fail!!!` and does not boot. Recovery is fastboot from the LK menu, or BROM, with the **stock head and the stock footer**, because vbmeta moved.
2. **Writing the image.** Only `loader-payload-boot_a-full.bin` (64 MiB) may be written, then read back and its sha256 compared (`dfd57a50…`). The `.img` alone would destroy the stock vbmeta.
3. **Loader speed with the MMU off.** Three passes over 64 MiB (CRC, copy, CRC) in device memory. It is not measured on the device; the console logs the ms. If it turns out slow, the source CRC pass can be dropped, since the copy's CRC still guards the FD.
4. **New SEC code** (x19, the HOB) runs on hardware for the first time. A fault there resets through the stage-1d CpuDeadLoop → PSCI path.
5. **Caches.** The window and the cells are cleaned and invalidated before and after the writes. The FD maps "Boot Ramdisk" as WRITE_BACK, Reserved. This is not proven on MT6897 hardware.
6. **Android's ramdisk is overwritten on this path only.** A post-copy failure resets instead of booting Android.
7. **XNU itself:** stage 2 §6 still applies (bsd_init on MT6897 at EL1, AMFI and the owner trust cache, no watchdog, display alpha).
8. **Not tested on hardware at all**, by rule.

## 8. Commands (all host-only)

- Loader, Ubuntu-24.04: `bash tests/run.sh`; `bash scripts/wsl/qemu-chain-test.sh uefi-payload | uefi-payload-android | loader | uefi-android | uefi` (`UEFI_FD=stage2b-out/SILICIUM_UEFI-2b-alpha.fd`); `stage2b-out/fd/sources/60-candidate.sh`; `scripts/wsl/build-images.sh uefi-payload` (new target).
- FD, UniXNU-Build: `fd/sources/52-build-all.sh` (repro, alpha, qemu-alpha), `55-export.sh`, `70-qemu-fd.sh` (`VIRT=off` for EL1).

## 9. Files in `stage2b-out/`

| Path | Content |
| --- | --- |
| `loader-payload-boot_a-full.bin`, `loader-payload-boot_a.img` | The candidate (**Apple-derived payload inside**) |
| `mtkloader-payload.bin`, `hakios_platform-tb375fc.h` | The loader and its board header |
| `SILICIUM_UEFI-2b-alpha.fd`, `qemu/…TEST-ONLY.fd` | FDs |
| `verify_candidate.py`, `verify_candidate.txt` | The 63 checks |
| `mt6897-uefi-stage2b.diff`, `commit.txt` | `ff0468c..f0426eb` |
| `fd/` | FD sources (patch scripts, build, QEMU), `stage2b-*-vs-stage1d-alpha.diff`, `fd-compare.txt`, build logs (`.xz`), `uefipl/` (the header used to patch the QEMU tree) |
| `logs/` | Test logs, QEMU case logs, `android-path-unchanged.txt` |
| `qemu-fd/`, `qemu-fd-virt-off/` | The FD runs: the ring and the menu PNG |
| `work/` | Scratch scripts, including the LK disassembly excerpts (`work/lk/`) |

---

## § reviewer review fixes (2026-11-29, commit `cd05863`, parent `f0426eb`, not pushed)

### 1. Nonce first (blocker)
- `boot_uefi()` (`mtkloader.c`) now runs `uefi_nonce_record()` and `uefi_durable(UEFI_NONCE_PA, 3 × 64)` right after `uefi_payload_prepare()` and the 1 s screen wait.
  - That is after every check that can still start Android: the UEFD and UEPL checks, the clash checks, the FDT lookup and the source CRC.
  - It is before `uefi_payload_place()`, the first write to 0x66f00000.
  - For an image without a payload, the order is otherwise unchanged. `marker_set(0)` and the console clean stay where they were.
- **Overlap.** The record (0x4b000800..0x4b0008c0) is in the marker's 4 KiB.
  - `uefi_payload_prepare()` already refuses a window that meets that area (`uefi_area_clash`: "the run marker and the nonce record").
  - The candidate's window 0x66f00000..0x6af00000 is checked against it by `verify_candidate.py`.
- **Write count.** The record is written once. In the QEMU good case, a write watchpoint on copy 0's nonce field fired exactly once on the way to the stub (pc 0x40004d60 in `boot_uefi`).
- **QEMU `uefi-payload-postfail`** (`scripts/wsl/qemu-chain-test.sh`, `qemu-uefi-check.py --expect reset --replay`; logs `logs/qemu-uefi-payload-postfail*`):
  - The loader is built with `-DUEFI_TEST_BREAK_COPY=1`, which flips one byte of the copy.
  - Boot 1, with a valid request:
    - It stopped at `psci_system_reset` (0x40000440). The console says "the copy is damaged … a reset instead".
    - The nonce record holds 0x0123456789abcdef in all 3 copies, and the pmsg request is wiped.
  - Then, with DRAM kept, the original flagged pmsg snapshot was written back and "LK" (the trampoline) ran again.
  - Boot 2 took **Android**, with "nonce already taken". The record was unchanged.
- **Limit (unchanged).** A cold reset that loses DRAM loses the record too. Then only the durable pmsg wipe protects.

### 2. Hardening (`uefipl.h`, `mtkloader.c`, `chainboot.py`)

| Finding | Change | Unit tests (`tests/uefipl_test.c`, `chainboot_test.py`) |
| --- | --- | --- |
| `dtb_size()` up to 64 MiB | `upl_dtb_window()`: totalsize when it is ≤ **0x400000**, else 0x400000. That is LK's `mb_dtb` (0x47c80000 + 0x400000 in every expdb LK log) and the FD's "LK DTB". `_Static_assert` ties `DTB_FALLBACK_SIZE` to it | totalsize, exactly 4 MiB, 4 MiB + 1, the old 64 MiB, no magic, < 40; a tree claiming 5 MiB is refused through the window |
| Blocks may overlap | `fdt_initrd_find()`: both blocks start at ≥ 40 and do not overlap each other (in addition to lying inside totalsize) | structure over the header, strings over the header, strings inside the structure, structure inside the strings, either one past totalsize; the plain tree is still taken |
| UEFD lookup could wrap | `uefd_locate()`: `off > image_size`, `image_size - off < 16`, `step > image_size - off`, `image_size - off - 16 < size`. `uefi_find()` calls it; `_Static_assert` ties the magics and the layout | alone, ending exactly at image_size, one byte past, unaligned, 0, image_size above the maximum, res3 near 2^64, a cut header, FD size 0xffffffff, after an XNU payload, an XNU payload of 0xffffffff, an XNU payload filling the image, no magic |
| UEPL bounded by the rounded image_size | `uepl_locate()`: the exact length must be non-zero and ≤ image_size; UEPL comes after the FD; `uepl_check()` runs against the **exact** length; the FAT must end there. The length is written by chainboot after the 16-byte marker `HAKIOS:UEPL-END` in the loader's `.rodata` (`static const volatile uepl_exact`). This is data, not an arm64 header field. Checked as well: LK has neither the "ARM\x64" magic constant nor the string, and `boot_linux_fdt` reads no header offset 0x38/0x3c, but the data slot avoids relying on that | no exact length, exact > image_size, before the FD's end, bytes after the FAT, a FAT cut by the exact length while still inside the rounded size; chainboot: the slot is filled with the blob length, and a program without the slot is refused |

**Android path** (`logs/android-path-unchanged-v2.txt`, `work/g3.sh`). `ff0468c` and the final tree were compiled with `-ffunction-sections`; code bytes and relocations were compared per function, and `start.S` per symbol.
- `-Os` (as shipped): chain_android, rescue_log, out, dbg_putc and fb_rect are identical. `mtkloader_main` differs only by the inlined `boot_uefi`.
- `-fno-inline`: 16 functions are identical, including `mtkloader_main`, `boot_choice`, `pmsg_requests`, `chain_android`, `marker_*`, `display_find` and `fbcon_*`. Only `boot_uefi` and `uefi_find` differ.
- **start.S: all 18 symbols of ff0468c are identical** (bytes and relocations). The new routines are `crc32_range` and `copy_range16`.
  - In `f0426eb`, the routines inserted before `fault_common` had changed the vectors' `b fault_common` offsets.
  - They now sit after the vectors, behind a `.ltorg` that keeps the literal pool at its old place. Without the `.ltorg`, every `ldr xN, =…` in primary_entry, jump_to_kernel and the PSCI helpers changed.

### 3. x19 in the device FD (`fd/sources/56-sec-x19.py`, output `fd/sec-x19.txt`, ALL PASSED)
- **Input.** `SILICIUM_UEFI-2b-alpha.fd` itself. Its SEC is a TE image whose RVA equals the FD offset (FVMAIN_COMPACT.Fv.map). Symbols come from the link map `Sec.dll.map`. The FD's `.text` matches `Sec.efi` except for 1 relocated word.
- **Entry.**
  - FD offset 0 is `b 0xa038` (`_ModuleEntryPoint`), and its first instruction is `mov x19, x0`.
  - The functions reached before SecEntry are PlatformAssemblyInitialize (42 instructions), ArmEnableVFP, ArmWriteCpacr, SetupExceptionLevel1 and SetupExceptionLevel2. **None touches x19.**
  - `_ModuleEntryPoint` writes x19 only once. MainEntryPoint does `mov x2, x19` and then `blr x9` (SecEntry).
- **SecEntry** (SecMain is inlined by LTO):
  - `mov x19, x2` at 0x40001074, then `str x19, [sp,#0x20]` at 0x40001214. That is the only store to that slot, and no instruction in between writes x19.
  - No other stack object at or below sp+0x20 has its address taken.
  - At 0x40001964: `x0 = x23 = 0x4000e140`, which holds the bytes of `DAEE82E6-8090-4E72-BFB9-78C13CD4E359` (x23 is set at 0x40001918 and not written again before the call), `x1 = sp + 0x20`, `w2 = 8`, then `bl BuildGuidDataHob`.
- **AAPCS.** 69 functions are reachable from SecEntry before the HOB; one of them has an indirect call (CacheRangeOperation). **Every function in SEC except the entry itself** (38 that write x19) saves x19 before writing it and restores it before each `ret`. So x19 and the slot survive every call, indirect ones included.
- **No FD rebuild was needed.** The FD remains `d25704e2…`.

### Rebuilt images (`stage2b-out\`; v1 kept)

| File | SHA-256 |
| --- | --- |
| `loader-payload-boot_a-full.bin` (64 MiB, vbmeta 1,664 B at 0x1721000, footer v1.0) | `48e3826061093650fd8ba5be5bf5977779efbc6bcdde10a29c9b004b37604a7d` |
| `loader-payload-boot_a.img` (24,252,416 B, inflated blob 110,919,680 B) | `137b8e29de113e2d0e160f6927eee15bc57f338cc4d3c8d3d1d1a02d7f2f015a` |
| `mtkloader-payload.bin` (48,636 B; rebuilt from `cd05863` to the same hash) | `cd280200c4b4a29b8fa35e43433acc49dd86f83571830f1bf81b7b4fcbd3efb1` |
| `SILICIUM_UEFI-2b-alpha.fd` (unchanged) | `d25704e2edfeef38f4c54b998687e6912d29c58cb918047aa3761f77d84c9cc1` |
| `*-v1` (the first stage-2b candidate, `f0426eb`) | `dfd57a50…` (full), `d190c76f…` (img), `14cfef5e…` (loader) |

Other files:
- `verify_candidate.txt`: **ALL PASSED, 64 checks**. New: the empty length slot in the loader, and the slot holding the exact blob length. The first report's "63" counted the summary line; there were 62 checks.
- `mt6897-uefi-stage2b.diff` (ff0468c..cd05863), `mt6897-uefi-reviewer-fixes.diff` (f0426eb..cd05863), `commit.txt`, `SHA256SUMS` (96 files; `work/` excluded).

### Test results (host only)

| Test | Result |
| --- | --- |
| `tests/run.sh` (`logs/tests-run.txt`), `tools/lint.sh` | tests: ok (chainboot 12, uefipl_test with the new cases), lint: ok |
| `qemu-chain-test.sh uefi-payload` | all 5 passed. good: the payload byte for byte, the cells patched, the FD at 0x40000000 with LK's registers, **the nonce written exactly once**. noflag, noinitrd, badmagic and badcrc: Android, untouched |
| `qemu-chain-test.sh uefi-payload-postfail` (new) | passed: reset with the nonce recorded, then the replay boots Android ("nonce already taken") |
| `uefi-payload-android`, `loader`, `uefi-android` | the stock 6.1.78 banner |
| `uefi` (the 6 pmsg/nonce cases of stage 1b) | all 6 passed |
| `56-sec-x19.py` on the device FD | ALL PASSED |
| `verify_candidate.py` | 64/64 |

The device-test preconditions of review item 6 still apply:
- hash the 64 MiB candidate and the stock image;
- stage the stock image for LK fastboot, and both the stock head **and** tail for BROM;
- write only the full image, then read back and hash the whole partition;
- boot Android normally before a fresh nonce;
- keep the expdb;
- photograph the screen before a long press.

---

## § inflated-size reduction (2026-11-29, commit `63a0b81`, parent `cd05863`, not pushed)

### 1. Measurements (`stage2b-out/v3/measure.sh` → `measure.txt`, `proven.py`, `ratio.py`)

| Item | Bytes |
| --- | --- |
| loader slot (CHAIN_OFFSET) + stock Android Image (fixed: the Android path) | 262,144 + 35,154,432 = 35,416,576 |
| FD (`SILICIUM_UEFI-2b-alpha.fd`): raw / used before the 0xff fill / gzip -9 / LZMA | 8,388,608 / **629,234** (stored 629,248) / 597,086 / 594,104 |
| payload.img (64 MiB FAT32): raw / gzip -9 / LZMA (lzma_alone -9e) / xz -9e | 67,108,864 / 9,706,565 / **6,465,219** / 6,466,372 |
| payload.img non-zero 4 KiB blocks | 6,636 = 27,181,056 |
| kernel.macho: raw / gzip -9 / LZMA / lzfse | 51,007,488 / 9,408,657 / 6,404,147 / 9,321,173 |
| **inflated sizes LK has accepted on this device** | 43,805,200 (stage 1d `581252cc…`); **54,231,360** (XNU image `b5d3a86b…`, booted 2026-11-28 13:29: `kernel_sz=0x0126a70c`, `decompress_kernel takes 968 ms`) |
| host decode, 64 MiB payload: zlib inflate / LzmaDec.c (-O2) / liblzma | 322 ms / 472 ms / 970 ms |

### 2. Options

**(a) Compressed payload in UEPL.** The resulting sizes are in the table in the summary; v3 is measured, the others are computed from §1 with the same layout.
- **Codec.** LZMA wins on size: 6.47 MB versus 9.71 MB for deflate. Only LZMA combined with the FD trim gets under 43.8 MB. Deflate needs the trim too and still ends at 45.8 MB.
- **Decoder.** `loader/lzma/LzmaDec.c`, Igor Pavlov's public-domain LZMA SDK, taken unchanged from EDK2's `LzmaCustomDecompressLib`. That is the same decoder the FD's own SEC uses for FVMAIN. The one change is `<string.h>` replaced by a `memcpy` declaration (`loader/lzma/README`).
  - Footprint: +11,968 B of code (loader 60,604 B) and 28,544 B of probabilities (static, lc + lp ≤ 4).
  - Allocation: none, since the output buffer is the dictionary.
  - Origin: no download; the source was already in the build tree.
- **Caches and MMU.** The loader runs with the MMU off (device memory). LZMA touches its probability table for every bit, so uncached it would take minutes; this was not measured, because QEMU does not model caches.
  - The decode therefore runs inside a bracket:
    - fill `uefi_l1` with the XNU watcher's descriptors (1 GiB blocks: 0..1 GiB device, 1..8 GiB normal WB inner shareable);
    - `dc civac` by address over the loader with its stacks, the stream and the scratch;
    - `mmu_on`;
    - `LzmaDecode` and the output CRC;
    - `dc civac` over the scratch and the loader;
    - `mmu_off` (new in `start.S`): SCTLR.M/C off, set/way clean+invalidate of every level, TLB and I-cache invalidate.
  - Nothing is printed inside the bracket.
  - At EL2 (never on the TB375FC) it decodes uncached.
- **Speed (estimate).** LK inflates at about 56 MB/s on the device (54.2 MB in 968 ms). LzmaDec is about 1.5× zlib on this data, so 64 MiB should take about 1.8 s with the caches on, plus the uncached copy and CRC of v2. QEMU TCG: 2.08 s (5.1 s while two QEMUs ran). The console logs the real time.
- **Integrity.**
  - CRC-32 of the stored stream (padded to 16 bytes), checked uncached before decoding.
  - The decode must end with `SZ_OK`, exactly `size` bytes out, every input byte used and `LZMA_STATUS_FINISHED_WITH_MARK`.
  - The output must have the FAT's CRC-32 and a FAT32 boot sector (`uepl_fat_ok`).
  - Then, as in v2, the copy's CRC-32 is read with the MMU off.
- **Android path.** Unchanged (§5).

**FD trim (part of v3).**
- `chainboot.py --uefi-trim` writes "UEFT" {stored 0x99a00, base, full 0x800000, fill 0xff} followed by 629,248 bytes.
- After the payload is placed, the loader writes the 7.76 MB of 0xff at 0x40099a00..0x40800000 and cleans it. That is the first point where no way back to Android is left. The fill lands over Android's Image, but never over the loader, its stacks or the FD's own bytes; `boot_uefi` checks all three.
- The stub is unchanged and copies 0x99a00 bytes.
- In QEMU, the 8 MiB at 0x40000000 at the FD entry are the FD byte for byte.

**(b) A smaller or sparser FAT.**
- `payload.py` requires the files to stay below 95 % of the volume, so the floor is `size_mib = 54`; inflated that would be about 100 MB.
- A sparse FAT (only the 27.2 MB of non-zero blocks) would inflate to about 63 MB with the trim and 71 MB without. Both are beyond what has been proven.

**(c) A compressed kernelcache.** Not supported.
- DarwinBoot at `3c75734` (`ParseKernelHeader`) accepts only an uncompressed Mach-O: `0xfeedfacf`, MH_EXECUTE or a fileset. UniXNU hands it the path as is.
- lzfse would not help anyway: 9.32 MB, about gzip's 9.41 MB.

**(d) Fewer kexts.**
- The 30 prelinked kexts make up the difference between 51.0 MB prelinked and 18.2 MB native: 2.3 MB in LZMA terms.
- Which of them a RAM-root boot can do without is unknown (AMFI, IOKit families), and v3 does not need the saving. Not pursued.

**(e) LK.**
- `decompress_kernel` makes one `inflate(Z_FINISH)` call into `mb_kernel` (0x7c80000 of output room). Its only size condition is that room.
- The largest inflate seen on this device is 54,231,360 B, in 968 ms.
- No watchdog or timeout depends on the size in the code examined (`boot_linux_fdt`, `decompress_kernel`).
- On this evidence, v2's 110.9 MB would probably also work. v3 removes the question.

### 3. Implementation (commit `63a0b81`, 12 files +2,558/−79 against `cd05863`; `mt6897-uefi-v3.diff`)

| File | Change |
| --- | --- |
| `loader/uefipl.h` | UEPL header 80 B (+`csize`, `ccrc32`, `reserved`); flag `UEPL_FLAG_LZMA`; `uepl_stored()`; `uepl_check()` checks an LZMA header (properties < 225, lc + lp ≤ 4, size field = size or unknown, zero padding) and the FAT boot sector for a raw payload (`uepl_fat_ok()`, also used after decoding); `uepl_locate()` makes the stored data end the blob; `uefd_find()`/`struct uefd_info` for UEFD and UEFT (subtraction-form bounds; fill ≤ 0xff, full ≤ 256 MiB and a multiple of 16, reserved word 0) |
| `loader/mtkloader.c` | `#include "lzma/LzmaDec.c"` (warnings off around it); static probabilities and allocator; `uefi_l1`; `uefi_payload_decode()` (the bracket above); `uefi_payload_prepare()` checks the scratch's clashes (the image, the window, the stub, every reserved area, the 8 GiB map) and the stream's CRC, then decodes; `boot_uefi()` takes `struct uefd_info`, checks the full FD extent and the fill against the loader and the FD's bytes, and fills after `uefi_payload_place()` |
| `loader/start.S` | `mmu_off` after the vectors and the `.ltorg` |
| `loader/lzma/*` | The decoder (public domain) and a README |
| `loader/chainboot.py` | `--uefi-trim`, `--uefi-payload-codec none|lzma` (Python `lzma`, FORMAT_ALONE, preset 9e; verified by decoding it back) |
| `tests/uefipl_test.c` | UEFT (10 cases), LZMA header (9 cases), raw-csize mismatch, reserved word |
| `tests/chainboot_test.py` | trim + lzma layout and stream; unknown codec |
| `scripts/wsl/*` (outside the repo) | `UEFI_CODEC`, `UEFI_TRIM`; the case `badlzma`; the checker accepts a trimmed copy and checks the filled tail; `build-images.sh uefi-payload` uses trim + lzma |

### 4. Images (`fd/sources/61-candidate-v3.sh`, `logs/61-candidate-v3.log`; v1 and v2 kept)

| File | Bytes | SHA-256 |
| --- | --- | --- |
| **`loader-payload-boot_a-full-v3.bin`** (vbmeta 1,664 B at 0x140b000, footer v1.0) | 67,108,864 | **`97bcd5ccda0de4ba02a9d812626b8430ef1f6635c79645f930df4d1b2db41855`** |
| `loader-payload-boot_a-v3.img` (kernel field 21,012,193 B gz → **42,518,224 B**) | 21,016,576 | `cc3d677db75fdae6f3ef0cacc4a0086bae6dbbe671b82df23a2ed10ae56a1673` |
| `mtkloader-payload-v3.bin` (rebuilt from `63a0b81` to the same hash) | 60,604 | `5bb8419ae0bc405eb66740a112b5f0b3b27ea89c82e364c905004b6bb5f60dae` |
| `SILICIUM_UEFI-2b-alpha.fd` (unchanged) | 8,388,608 | `d25704e2…` |
| v2 (`cd05863`): `loader-payload-boot_a-full-v2.bin`, `-v2.img`, `mtkloader-payload-v2.bin` | | `48e38260…`, `137b8e29…`, `cd280200…` |

- `verify_candidate-v3.txt`: **ALL PASSED, 70 checks**. New:
  - the UEFT FD with its fill equals the FD;
  - the LZMA header and the decoded stream equal payload.img;
  - the stream's CRC and its padding;
  - inflated ≤ 43,805,200 (1,286,976 B below);
  - the scratch 0x100000000..0x104000000 inside the XNU area, clear of everything;
  - the fill clear of the loader and the FD's bytes.
- The image is still larger than stock (16.4 MB), so **only the full image** may be written, as before.

### 5. Tests (host only)

| Test | Result |
| --- | --- |
| `tests/run.sh`, `tools/lint.sh` | ok (chainboot 14, uefipl_test with UEFT/LZMA) |
| Android path vs `ff0468c` (`logs/android-path-unchanged-v3.txt`) | `-fno-inline`: 16 functions identical, only `boot_uefi` and `uefi_find` differ; `start.S`: all 18 symbols identical (new: `crc32_range`, `copy_range16`, `mmu_off`) |
| `qemu-chain-test.sh uefi-payload` (LZMA + trim, `logs/qemu-uefi-payload*`) | **all 6 passed**. good: the 64 MiB at 0x66f00000 byte for byte; the FD (trimmed, filled) byte for byte at the entry; LK's registers; the nonce written once; cells patched. noflag, noinitrd, badmagic and badcrc (the stream's CRC): Android, untouched |
| **new `badlzma`** (one byte of the stream changed, its CRC-32 recomputed so only the decoder can tell) | Android: "does not decode to its size with an end mark (a damaged image; the RAM-disk window untouched)" (`result 1`, after 0x4de418 bytes); the stand-in ramdisk and the cells untouched; the nonce record unchanged |
| `uefi-payload-postfail` (LZMA + trim) | decoded in the scratch, then the damaged copy → reset with the nonce recorded → the replay boots Android ("nonce already taken") |
| `uefi-payload-android`, `loader`, `uefi-android` | the stock 6.1.78 banner |
| `uefi` (6 pmsg cases, trimmed FD) | all 6 passed |

### 6. Risks of v3 for the device test

1. **The MMU on the boot core.** First use of the identity map on the boot core at EL1 under GenieZone. The descriptors are the XNU watcher's.
   - A fault there goes to the loader's vectors, after the request has been wiped and before the nonce is recorded.
   - The watchdog is off, so a hang needs a long press, and the next boot is Android.
2. **Cache maintenance** before and after the bracket is untestable in QEMU. Failure modes:
   - a stale LK line read during the decode: the output CRC fails, and Android starts;
   - scratch data not in DRAM: the uncached copy's CRC fails, then a reset, then Android.
3. **Time.** The decode is estimated at about 2 s, plus the uncached copy and CRC of v2. All of it is logged in ms.
4. **LK.** 42.5 MB is inside what has been proven (43.8 MB and 54.2 MB), and the boot image (21.0 MB) is smaller than v2's 24.3 MB.
5. Unchanged from before: the full-image rule, the cold-reset limit of the nonce record, XNU's own unknowns (stage 2 §6), and the preconditions of the reviewer review item 6.

---

## § v3 review fixes (v4) (2026-11-29, commit `99f1bc4`, parent `63a0b81`, not pushed)

### 1. Exceptions on the UEFI path
- **`start.S`.** `uefi_vectors` is a 2 KiB-aligned table of 16 entries, placed after `mtk_vectors`, the `.ltorg` and the v3 routines, so nothing before it moves. Every entry goes to `uefi_fault_common`, which:
  - masks DAIF;
  - clears SCTLR.M and SCTLR.C at the current EL (EL1, or EL2 where the loader runs there) and runs `isb`. Nothing uses a translation table after this;
  - reads ESR, ELR and FAR;
  - sets SP to the fault stack inside the program (`_start + 0x38000`, which the window, the scratch and the fill are all kept clear of);
  - calls `uefi_fault`.
- **`uefi_fault()` (C).** It prints the vector, ESR, ELR, FAR and the phase, as "a reset instead (PSCI SYSTEM_RESET); the nonce is recorded, the next boot is Android". It then makes the console durable and calls `psci_system_reset()`. A second exception inside it resets at once.
  - The phases are: checks, LZMA decode (MMU and caches on), RAM-disk window, hand-over (fill, stub).
  - Nothing it reads can be stale: nothing is printed while the caches are on, and the variables it uses do not change during the decode.
- **`boot_uefi()` (new wrapper).** It runs, in this order:
  1. `uefi_nonce_record()` and `uefi_durable()`;
  2. phase = checks;
  3. `vbar_set(uefi_vectors)`;
  4. `boot_uefi_run()` (the old body).

  If `boot_uefi_run()` returns, nothing of the window has been written and the MMU is off (the decode always ends with `mmu_off_ranges`; a failure after the first window write resets). The wrapper then restores the loader's own VBAR and phase 0, and Android starts as before.
  - `loader_fault` and `mtk_vectors` are unchanged.

### 2. The nonce first
- It is recorded as the first action on an accepted request (valid format, not the recorded one): before the FD and payload checks, the stream CRC, the MMU and the decode.
- The record (0x4b000800..0x4b0008c0) is in the marker's 4 KiB. The window, the scratch, the FD target with its fill, the image and the stub are all checked against that area at run time (`uefi_area_clash`) and by `verify_candidate.py`.
- It is written exactly once (QEMU good case: write watchpoint on the record's nonce field, 1 hit at 0x40007458).
- A consequence that is now tested: a valid request that falls back to Android (noinitrd, badmagic, badcrc, badlzma) consumes its nonce.

### 3. Cache transition without set/way
- **Map.** `uefi_map_build()` covers three ranges, each rounded to 2 MiB blocks:
  - the loader's block 0x40000000..0x40200000: code, data, BSS (`__bss_end` 0x40021000 is checked to lie within the program's 256 KiB), the L1/L2 tables, the LZMA probabilities and the stacks;
  - the stream;
  - the scratch 0x100000000..0x104000000.

  Descriptors: L1 table entries, and L2 2 MiB blocks with AF, inner shareable, AttrIndx 1 (normal WB). MAIR, TCR and `mmu_on` are unchanged. Nothing else is mapped: no MMIO, which the decode does not touch.
- **Why by-address maintenance is enough.**
  - An Armv8 PE allocates data or unified cache lines only for addresses whose translation is Normal cacheable. That covers explicit accesses, speculation and hardware prefetch, and prefetch does not cross into an unmapped translation.
  - With the MMU off, data accesses are Device and allocate nothing.
  - So the lines the decode can leave are lines of these three ranges.
- **The sequence.**
  1. `dc civac` over the ranges, with the MMU off, before `mmu_on`. No stale line from LK can then be hit.
  2. `dc civac` over the ranges again with the caches on.
  3. `mmu_off_ranges` (assembly): SCTLR.M/C off, `isb`; `dc civac` over the same three ranges from registers only (CTR_EL0 line size); `dsb sy`; `tlbi vmalle1`; `dsb sy`; `isb`; `ic iallu`; `dsb sy`; `isb`.
     - Step 3 catches lines dirtied between step 2 and the switch (stack and data writes) and lines re-allocated speculatively.
     - It reads no memory before it is done, because such a line may hold the only current copy of the stack.
- **Regions written later with the MMU off** are each cleaned and invalidated by address after the write, as before: the window, the cells, the fill, the record, the console and the stub.
- **No set/way.** `dcache_clean_all` is no longer used on this path. This sidesteps both the CCSIDR format (CCIDX) and GenieZone trapping set/way (HCR_EL2.TSW).
- **Pre-existing lines.** Lines that LK leaves remain LK's responsibility, as on every path before stage 2b.

### 4. Tests (host only; logs in `stage2b-out/logs/`)

| Test | Result |
| --- | --- |
| `tests/run.sh`, `tools/lint.sh` | ok |
| Android path vs `ff0468c` (`android-path-unchanged-v4.txt`) | `-Os`: `loader_fault`, `chain_android`, `rescue_log`, `out`, `dbg_putc`, `fb_rect` identical (`mtkloader_main` differs by the inlined UEFI branch). `-fno-inline`: 17 functions identical (incl. `loader_fault`, `mtkloader_main`), only `boot_uefi` and `uefi_find` differ. `start.S`: all 18 symbols identical; new: `crc32_range`, `copy_range16`, `mmu_off_ranges`, `uefi_vectors`, `uefi_fault_common` |
| `uefi-payload` (LZMA + trim) | all 6 passed. good: payload byte for byte, FD byte for byte, LK's registers, cells, **nonce written once**. noinitrd, badmagic, badcrc, badlzma: Android, window untouched, **nonce taken**. noflag: Android, record unchanged |
| **`uefi-payload-fault FAULT=1`** (new) | the load at 0x80000000 with the MMU on → `vector 0x200 ESR 0x96000005 … FAR 0x80000000, during the LZMA decode (MMU and caches on): a reset instead` → `psci_system_reset`, nonce recorded; replay with DRAM kept → Android, "nonce already taken" |
| **`uefi-payload-fault FAULT=2`** (new) | `udf` with half the window written → `ESR 0x2000000 … during the RAM-disk window: a reset instead` → reset; replay → Android, "nonce already taken" |
| `uefi-payload-postfail` | reset after the damaged copy; replay → Android |
| `uefi-payload-android`, `loader`, `uefi-android` | the stock 6.1.78 banner |
| `uefi` (6 stage-1b pmsg cases) | all 6 passed |
| `verify_candidate.py` (`verify_candidate-v4.txt`) | **ALL PASSED, 71 checks** (new: the loader carries the UEFI exception report) |

### 5. Images (`fd/sources/62-candidate-v4.sh`; v1–v3 kept)

| File | Bytes | SHA-256 |
| --- | --- | --- |
| **`loader-payload-boot_a-full-v4.bin`** (vbmeta 1,664 B at 0x140c000) | 67,108,864 | **`d1710a8f98c2d605ea9febaa1a0682ea46997a9df84f8a4b734f7fbf165d5d02`** |
| `loader-payload-boot_a-v4.img` (kernel field 21,013,339 B gz → 42,518,224 B) | 21,020,672 | `742b43e95ef868a1ede7d932b7b0ce82febe451988798fa298ec795bd651306f` |
| `mtkloader-payload-v4.bin` (rebuilt from `99f1bc4` to the same hash) | 66,124 | `a9f7e4cd926cbc5363c43d48089b806648492db8778cf1737c2c96f79a779c67` |
| `SILICIUM_UEFI-2b-alpha.fd` (unchanged) | 8,388,608 | `d25704e2…` |

Diffs: `mt6897-uefi-v4.diff` (63a0b81..99f1bc4), `mt6897-uefi-stage2b.diff` (ff0468c..99f1bc4). `SHA256SUMS`: 195 files.

### 6. Remaining risks
1. The MMU bracket, the fault path and the by-address maintenance are proven in QEMU only, which models neither caches nor GenieZone. A hang (rather than an exception) during the decode still needs a long press; the nonce is recorded.
2. A cold reset loses the nonce record (unchanged); then only the pmsg wipe protects.
3. LK and the full-image rule are unchanged from v3: 42.5 MB inflated, within the proven 54.2 MB; write only the 64 MiB image.
