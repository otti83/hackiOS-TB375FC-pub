# mtkloader: UEFI FD once on request, Android otherwise (branch `mt6897-uefi`)

## Summary

> **Update (review response, commit `ff0468c`)**: see §6 below. The format of the request changed to `HAKIOS:BOOT-UEFI:<16 hex digits of nonce>`. The artifacts' hashes have also changed (the new values are in §6). §1 to §5 are the record of the first version (`d566739`).

- **What was done**: a path was added to the loader (mtkloader) that boots TB375FC's UEFI FD exactly once, only when Android has left `HAKIOS:BOOT-UEFI` in pmsg. The flag is erased at the moment it is read (overwritten with `-`). If the same pmsg has `HAKIOS:BOOT-XNU`, that is erased too. So even if the UEFI hangs, after a long press of the power button it always returns to Android. Without the flag, it is the same Android path as before (unchanged).
- **How it works**: with `chainboot.py --uefi FD`, the FD is embedded in the boot image with a `UEFD` header. When a request exists, the loader proceeds in this order.
  1. Place a small copy stub at `chain_stub` (0x4a000000).
  2. The stub copies the FD forward to 0x40000000 (on top of the loader itself). The D-cache is cleaned + invalidated before the copy and cleaned after it.
  3. Invalidate the I-cache and restore the state in which LK handed over to the loader. This covers x0..x3, SP, DAIF, SCTLR and VBAR, and also the EL. This is the same state in which LK hands over to the FD through BootShim. In that state, branch to 0x40000000.
- **Tests (host only, the real device was not touched at all)**: all pass.
  - QEMU with the flag: entered the FD path. The 8 MiB at 0x40000000 matched the FD byte for byte (SHA-256 `e7c13122…`). At the branch, x0 was 0x47c80000, and x1..x3, SP, EL1h/DAIF, SCTLR (I back to 0) and VBAR were the same as under LK. Both flags were erased, and `boot: UEFI (requested)` was left in ramoops.
  - QEMU without the flag: the stock 6.1.78 kernel banner appeared, both with an image containing the FD and with an image not containing it.
  - `tests/run.sh`: passes (3 chainboot tests were added, 9 in total).
- **Artifacts**: placed in `C:\Users\<user>\Desktop\HakiOS\stage1b-out\`.
  - `loader-uefi-boot_a.img`: 14,557,184 B
  - `loader-uefi-boot_a-full.bin`: 64 MiB. A whole-partition image with vbmeta moved to 0xde2000 by avbfooter.
  - SHA256SUMS
- **Commit**: `d566739` (branch `mt6897-uefi`, not pushed). `loader/avbfooter.py` is left uncommitted.
- **Risks before the real-device test**:
  - QEMU cannot reproduce the behavior of LK, GenieZone, MT6897's MMIO and the caches.
  - The FD stops the watchdog in SEC. If the UEFI hangs, it does not return automatically and a long press of the power button is needed. After the long press, it returns to Android.
  - It assumes that the contents of pmsg in DRAM survive the reset (the same assumption as the XNU path).

---

## 1. Design

### Request and one-shot behaviour
- The flag is `HAKIOS:BOOT-UEFI` in the ramoops pmsg zone (0x480f0000, `DBGC` header). Android writes it the way `tools/boot-xnu.sh` writes the XNU flag: `printf HAKIOS:BOOT-UEFI > /dev/pmsg0`, then reboot.
- `mtkloader_main` calls `pmsg_take()`, the same function the XNU flag uses, just before `boot_choice()`. It runs after the marker, probe and test branches, which are unchanged.
- When the flag is found:
  - every copy of it is overwritten with `-`;
  - `xnu_requested()` is called too, so a `HAKIOS:BOOT-XNU` left alongside it is also wiped (one request per boot);
  - `boot_uefi()` runs.
- If `boot_uefi()` cannot start the FD, the loader logs why and chains Android. The reasons are: no FD in the image, bad alignment, overlap with the stub, ramoops or the DTB.
- Without the flag, `boot_choice()` and everything after it is byte-for-byte the old code path. The only extra work is one more scan of the 512 KiB pmsg zone.

### FD in the boot image
- `chainboot.py --uefi FD [--uefi-base 0x40000000]` appends a container to the kernel blob, 16-aligned: `"UEFD"`, then u32 size, then u64 base, then the raw FD.
- Where it goes:
  - with no XNU payload, it sits at the `res3` offset (0x30), the same header field the XNU payload uses;
  - with an XNU payload, it follows that payload.
- `uefi_find()` handles both layouts and checks the magic. It also checks that `image_size` covers the whole FD.
- An `XNUP` lookup (`payload_find`) does not match a `UEFD` container, so the XNU path is unaffected.
- `chainboot.py` refuses an FD whose size is not a multiple of 16, or which has no `_FVH` at 0x28.

### Hand-off
1. **Saving LK's state.** At `primary_entry`, before anything else, `start.S` saves into `lk_entry` (in `.data`, so the BSS clear keeps it):
   - x0..x3, DAIF and SP;
   - SCTLR_ELx and VBAR_ELx of the current EL.
   This was needed because the loader previously kept only x0, and it changes SCTLR.I (I-cache on), VBAR (its own vectors), DAIF (masked) and SP.
2. **Logging and screen.** `boot_uefi()`:
   - writes `boot: UEFI (requested)` to the ramoops console only, as `boot_choice()` does;
   - prints a detail line to the screen and ramoops (`UEFI: FD 0x800000 bytes at 0x421c6a10 -> 0x40000000, x0 … SCTLR … VBAR …`);
   - draws **"Booting UEFI"** in the same place and size as "Booting Android/XNU";
   - waits 1 s and clears the run marker.
   It then copies `uefi_stub` to `HAKIOS_LOADER_CHAIN_STUB` (0x4a000000), the board's address for the Android chain stub. The stub's parameter block goes at +0x400. Both lie outside the FD (0x40000000..0x40800000), the FD's source (0x421c6a10..0x429c6a10), the DTB (0x47c80000) and ramoops (0x48090000..0x48170000).
3. **`uefi_stub`** (`start.S`, position independent, no stack):
   - cleans and invalidates the destination's D-cache lines (no stale LK line can be written back over the copy later);
   - copies the FD **forward**, 16 bytes at a time (dst < src, as in BootShim's fixed copy);
   - cleans the destination to the point of coherency (BootShim's `dc cvac` loop);
   - restores LK's SCTLR and VBAR at the **current EL** (EL1 on the device), then runs `isb; ic iallu; dsb; isb`;
   - restores LK's SP, x0..x3 and DAIF, and runs `br 0x40000000`.

### EL and MMU choice (documented as the brief asks)
- The FD worked when LK entered it directly through BootShim. BootShim touches no system register, nor SP, DAIF or x0: it only overwrites x1..x11 and the flags. So the FD's SEC was entered with LK's exact entry state.
- The loader reproduces that state rather than the "XNU" state of `jump_to_kernel`:
  - the same EL: no `eret`, nothing done at EL2 (GenieZone owns EL2 on the tablet);
  - the MMU stays off, as LK leaves it and the loader never turns it on on this path;
  - D-cache as LK left it;
  - SCTLR.I off again (MT6897's LK leaves it off; the loader had set it);
  - LK's VBAR.
- x1..x3 are LK's real values (0 in QEMU) instead of BootShim's leftovers (x1 = the payload pointer). SEC reads none of them (stage-0 analysis).
- The watchdog stays disabled: the loader disables it at entry, as before. The FD's `PlatformSecLib` disables it again at SEC entry anyway, so its state at entry does not matter.

## 2. Diff summary (commit `d566739` on `mt6897-uefi`, parent `21b3e32`; 4 files, +296/-4)

| File:line | Change |
| --- | --- |
| `loader/start.S:10-12` | `.global uefi_stub`, `uefi_stub_end`, `lk_entry` |
| `loader/start.S:35-59` | `primary_entry` saves DAIF, x0..x3, SP, SCTLR_ELx and VBAR_ELx to `lk_entry` before masking or changing anything |
| `loader/start.S:203-263` | `uefi_stub`: D-cache clean+invalidate, forward copy, clean to PoC, LK's SCTLR/VBAR, `ic iallu`, LK's SP/x0..x3/DAIF, `br` |
| `loader/start.S:507-511` | `lk_entry`: 64 bytes in `.data` |
| `loader/mtkloader.c:3202-3325` | `UEFI_MAGIC`, `struct uefi_header`, `boot_uefi_flag`, `uefi_find()`, `ranges_meet()`, `boot_uefi()` (checks, log, screen line, stub and parameter block to `CHAIN_STUB_PA`, call at 3323) |
| `loader/mtkloader.c:3732-3736` | `mtkloader_main`: if `pmsg_take("HAKIOS:BOOT-UEFI")`, wipe the XNU flag too, then `boot_uefi()`, and if that returns, `chain_android()` |
| `loader/chainboot.py:5-10, 99-123` | `--uefi FD [--uefi-base ADDR]`, `uefi_container()` (`UEFD` + size + base + FD, `_FVH` check), placed after the XNU payload or alone at res3 |
| `tests/chainboot_test.py:51-63, 147-183` | `run_chain(uefi=, extra=)`; tests `uefi_alone_at_res3`, `uefi_after_xnu_payload`, `uefi_not_a_firmware_volume_is_refused` |

Outside the repo (the HakiOS scripts folder, not in git):
- `scripts/wsl/build-images.sh`: new `uefi` target. It builds the loader, runs `chainboot.py --uefi`, then runs `avbfooter.py` against the stock boot_a.
- `scripts/wsl/qemu-chain-test.sh`: new modes:
  - `uefi-android`: the FD is in the image, no flag; Linux banner expected;
  - `uefi`: both flags in pmsg; gdbstub check.
- `scripts/wsl/qemu-uefi-check.py` (new): a minimal GDB-remote-protocol client. gdb-multiarch is not installed in Ubuntu-24.04, and nothing was downloaded. It sets hardware breakpoints and reads registers, including SCTLR_EL1 and VBAR_EL1 from QEMU's system-register XML, and memory.

## 3. Outputs (`C:\Users\<user>\Desktop\HakiOS\stage1b-out\`)

| File | Size | SHA-256 |
| --- | --- | --- |
| `loader-uefi-boot_a.img` (boot v4: loader + stock 6.1.78 Image + UEFD/FD, gzip kernel) | 14,557,184 | `0f05ad2b4742de811d425e7c2573ea207177063c4ad4751660676c971704bfcf` |
| `loader-uefi-boot_a-full.bin` (whole 64 MiB partition, `avbfooter.py` vs `tools-local/boot_a-stock.bin`) | 67,108,864 | `29b8d1daf48f7707f117703cd03a30536efdbf6f7c5f54c7e5dea6fb504c5113` |
| `mtkloader-uefi.bin` (tb375fc build) | 39,772 | `17f9fe1d2d61ac54edaf12c7d1af25953735deb918a55755d6e8bec1d08705f7` |
| `SILICIUM_UEFI.fd` (copy of stage0-out, 0xfc16f000 variant) | 8,388,608 | `e7c13122028833bdd077718836773122a4817329afbd83c695c65ab2b28978ea` |
| `mt6897-uefi.diff`, `commit.txt`, `logs/` (QEMU, serial, tests/run.sh) | | see `SHA256SUMS` |

Image facts:
- **Kernel field.** gzip, 14,552,584 bytes. It inflates to 43,805,200 bytes, i.e. 0x40000000..0x429c6a10, well below the DTB at 0x47c80000. `image_size` is 0x2a00000. The UEFD container is at blob offset 0x21c6a00, so the FD source is at 0x421c6a10.
- **Full image.** The image is 14,557,184 bytes, smaller than the stock 16,433,152.
  - The stock vbmeta blob (1,664 B, byte-identical) is moved to 0xde2000 and the footer says so. I checked that the image head equals the boot image and that `AVB0` is at the new offset.
  - Because this image is smaller than stock, flashing only the 14.5 MB image would also leave the stock vbmeta at 0xfac000 untouched. The whole-partition image is the documented way.

## 4. Test results (host only; no adb/fastboot/mtkclient/usbipd used)

| # | Test | Result |
| --- | --- | --- |
| 1a | `qemu-chain-test.sh loader` (the existing test, image without FD, no flag) | **PASS**: "Booting Linux … 6.1.78-android14-11", then the expected rootfs panic. Same as before. |
| 1b | `qemu-chain-test.sh uefi-android` (image with FD, no flag) | **PASS**: the same Linux banner. The default path is unchanged with the FD present. |
| 2 | `qemu-chain-test.sh uefi` (LK-style entry: blob at 0x40000000, DTB 0x47c80000, x0 = DTB; pmsg holds `pmsg: other lines\nHAKIOS:BOOT-UEFI\nHAKIOS:BOOT-XNU\n`) | **ALL PASSED** (log `stage1b-out/logs/qemu-uefi.txt`), details below |
| 3 | `tests/run.sh` | **PASS** (`tests: ok`; chainboot 9 tests, 3 new; loader builds for both stand-in phones; relocation check OK) |

Test 2 in detail:
- **Loader entry.** The loader was entered at 0x40000000 with x0 = 0x47c80000, x1..x3 = 0, SP = 0, CPSR 0x3c5 (EL1h, DAIF masked), SCTLR_EL1 = 0x30c50838 (I = 0) and VBAR_EL1 = 0.
- **Stub reached.** `uefi_stub` was reached at 0x4a000000 about 1 s later (the 1 s screen delay). At that point the loader runs with SCTLR 0x30c51838 (I-cache on) and VBAR 0x40000800.
- **Parameter block** (0x4a000400) holds:
  - dst 0x40000000, src 0x421c6a10, len 0x800000;
  - LK's x0..x3, SP, SCTLR 0x30c50838 and VBAR 0;
  - DAIF 0x3c0.
  The FD at src is SILICIUM_UEFI.fd byte for byte.
- **At the branch to 0x40000000:**
  - The 8 MiB at 0x40000000 equal the FD byte for byte (`after-copy.bin` SHA-256 `e7c13122…` = FD).
  - x0 = 0x47c80000; x1..x3, SP, EL1h and DAIF are as at entry. Only NZCV differs, from the stub's compares, as with BootShim.
  - SCTLR_EL1 = 0x30c50838 (M = 0, C = 0, I = 0, LK's again) and VBAR_EL1 = 0 (LK's).
- **Flags.** The pmsg zone now reads `pmsg: other lines\n----------------\n---------------\n`, so both requests are wiped and the other text is kept.
- **Ramoops console** holds `boot: UEFI (requested)` and the detail line, and no "starting Android".
- **FD running on its own.** After 3 s the pc was at 0x47060930. That is no longer in the FD but in its DXE-heap region: SEC/PrePi ran and moved on, as expected on virt. It cannot get further, because virt has no MT6897 MMIO.

QEMU limits:
- The QEMU build is the same source built for the test's stand-in "qemuvirt" board, as the existing test does (39,756 B instead of 39,772 B for tb375fc).
- QEMU models no LK, no GenieZone and no real cache behaviour with the MMU off.

## 5. Open risks for the device test

1. **EL/MMU state at FD entry.** It is made identical to the loader's own entry state, i.e. LK's: same EL1, MMU off, LK's SCTLR (I-cache off again), LK's VBAR, SP and DAIF.
   - What differs from LK → BootShim → FD: the loader ran in between. It disabled the watchdog and touched the display (text into LK's framebuffer at 0xfc16f000 only; no OVL register change on this path). It also wrote ramoops, the marker (0x4b000000) and 0x4a000000.
   - GenieZone/EL2 state is unchanged by the loader. Not verified on hardware.
2. **Caches.** Data accesses are non-cacheable with the MMU off. The stub cleans and invalidates the destination before the copy and cleans it after (a superset of BootShim's `dc cvac`).
   - If LK left dirty lines over the FD's *source* (the decompressed kernel field), the copy would read stale DRAM. LK must already clean those lines for Linux, and the Android chain relies on the same thing, so this is low risk.
3. **Watchdog and hangs.**
   - The loader disables TOPRGU at entry, as before. The FD's `PlatformSecLib` disables it again, and the UniXNU menu waits forever (`timeout = -1`).
   - **A UEFI hang therefore has no automatic reset.** Recovery is a long press on power. On the next boot both flags are gone (wiped before the jump), so LK → loader → Android.
   - This assumes the long press reaches LK normally. If DRAM keeps pmsg, the flag reads as `-`; if it is lost, there is simply no flag. Either way the result is Android.
   - The stage-0 note still applies: no automatic exit from the menu, and "Return to firmware" leads to an empty BDS.
4. **Marker.** The run marker is cleared before the jump. If the UEFI's heap happens to overwrite 0x4b000000 with the exact `RUNNING` or `DONE` magic, the next boot would print a rescue log or go straight to Android. Either way it is still Android.
5. **ramoops.** The FD's memory map reserves PStore (0x48090000..0x48170000) and the loader never writes outside it there. The FD's own heap covers 0x40840000..0x47c00000, including the old FD source, which is harmless after the copy.
6. **Framebuffer.** "Booting UEFI" is drawn into LK's frame 0 at 0xfc16f000, the same frame the 0xfc16f000 FD variant uses for GOP. The loader does not change per-pixel alpha or OVL on this path, so LK's display configuration reaches the FD unchanged, as with BootShim.
7. **AVB / LK acceptance.** The image is smaller than stock. The full image moves vbmeta to 0xde2000 with a matching footer, as avbfooter.py did for the earlier loader images.
   - The boot signature is dropped (chainboot.py, as for the other loader images).
   - The gzip kernel field is 14.5 MB and inflates to about 41.8 MB, smaller than the XNU images LK already accepted. LK's own limit on the inflated size is untested at this size with this layout.
8. **Not tested on hardware at all** (by rule).
   - The FD's own device risks from `stage0-report.md` §7 still apply: untested MediaTek DXE modules, input, the boot signature of the FD image (not relevant here, since the loader carries the raw FD), and so on.
   - Not exercised in QEMU: "request present but no FD in the image". By code it logs and chains Android.

---

## 6. Pre-test review fixes (reviewer review, final section) — commit `ff0468c` on `mt6897-uefi` (parent `d566739`, not pushed)

### Summary
- **How pmsg is read**: the ring header (sig, start < cap, start <= size <= cap) is checked. Then only the bytes that Linux's persistent_ram regards as "alive" are searched. The order is data[start..size) followed by data[0..start).
  - Tokens split at the end of the ring are also found.
  - `HAKIOS:BOOT-UEFI` and `HAKIOS:BOOT-XNU` have all their live matches erased to `-` in a single pass.
  - An old token left in dead bytes never decides the path.
- **Making the erase reliable**: each erased byte is cleaned to the point of coherency and completed with dsb. The same goes for the marker, the nonce record, the console, and the stub and parameters. `dcache_clean_range` no longer uses a fixed 64 and uses the line size from CTR_EL0.
- **Bounds checks**: `uefi_find` checks every offset against image_size before reading. The FD's destination is limited to the inside of the image that LK loaded. It is checked that the FD, the source and the stub do not overlap the following regions.
  - The whole pstore 0x48090000..0x48170000 (a new `region` in the board file)
  - The whole DTB (totalsize is read)
  - The marker's 4 KiB, the scratch's 2 MiB, and XNU's log
- **Replay prevention**: the request is `HAKIOS:BOOT-UEFI:<16 hex digits>`.
  - The loader records used nonces in DRAM outside pstore. The location is marker + 0x800 = 0x4b000800, 3 copies with check values.
  - A request with the same nonce as the record, or a request with no nonce, boots Android.
  - The Android-side helper `tools/boot-uefi.sh` was added. It makes the nonce from the tablet's /dev/urandom.
  - **Limit**: after a cold reset that wipes DRAM, the record is also wiped. In that case, the only thing preventing a replay from the kedump restored by LK is the erase (fix 2).
- **Tests (host only)**: all pass.
  - QEMU: 7 cases (a) to (g). Includes the 2-boot replay (c).
  - The 2 existing QEMU tests: Android chain boot
  - `tests/run.sh`: includes the new `pmsgreq_test`
  - `verify_candidate.py`: 33 items
- **New artifacts**:
  - `loader-uefi-boot_a-full.bin`: SHA-256 `6bc80716…`
  - `loader-uefi-boot_a.img`: `1c584fa7…`
  - `loader-uefi-boot_a-full.bin`: SHA-256 `6bc80716…`
  - `loader-uefi-boot_a.img`: `1c584fa7…`

### What changed, per finding

| Finding | Change | Where |
| --- | --- | --- |
| 1. pmsg parsing | **New `loader/pmsgreq.h`**, plain C shared with a host test. It holds the ring reader, the token parser and the nonce record. | `pmsgreq.h:48` `pmsg_ring_init`, `:71` `pmsg_phys`, `:141` `pmsg_take_requests` |
| | Header check: sig, `size <= cap`, `start <= size`, `start < cap`. The header is read once. | `pmsgreq.h:48-68` |
| | Only the live bytes are searched, in logical order: data[start..size) then data[0..start). A token that straddles the buffer end is matched like any other. | `pmsgreq.h:71-105` |
| | One pass wipes every live `HAKIOS:BOOT-UEFI[:nonce]` (the nonce digits included) and every live `HAKIOS:BOOT-XNU`. | `pmsgreq.h:141-181` |
| | `mtkloader_main` takes all requests first. Any UEFI token decides the boot: valid and new means UEFI, otherwise Android. An XNU token beside it is dropped. Only XNU tokens lead to `boot_choice(xnu)`, the unchanged path. | `mtkloader.c:3825-3840`, `pmsg_requests` `:3169`, `boot_choice(int)` `:3180` |
| | The probes' `pmsg_take` uses the same live-byte reader. | `mtkloader.c:3158` |
| 2. Durable wipe | Each wiped byte is cleaned to the point of coherency (`pmsg_touched` → `dcache_clean_range` → `dsb sy`). | `mtkloader.c:3148` |
| | Before the jump: the marker, the nonce record, the console, then the stub and its parameter block are cleaned. | `mtkloader.c:3396-3413` |
| | `dcache_clean_range` now uses the CTR_EL0.DminLine line size instead of a hard-coded 64. | `start.S:407` |
| 2. Bounds | `uefi_find`: image_size is sanity-bounded (256 MiB). Every offset (res3, the header after an XNU payload, the FD's end) is checked against image_size **before** it is read. | `mtkloader.c:3257` |
| 2. Overlap guard | `dtb_size()` reads the FDT totalsize, falling back to a 4 MiB window. | `mtkloader.c:3290` |
| | `uefi_area_clash()` covers: the whole pstore region; the console and pmsg zones; the DTB; the marker's 4 KiB; the scratch 2 MiB; XNU's log. | `mtkloader.c:3303` |
| | It is applied to the FD target, the FD source and the stub area. The FD target must also lie inside the image LK loaded, and the stub must be clear of the whole image. | `mtkloader.c:3331-3366` |
| | **Board file**: new optional `[ramoops] region` / `region_size`. They are validated (both or neither; console and pmsg must lie inside) and documented in the template. tb375fc gets `0x48090000 + 0xe0000`. | `tools/boards.py:90, 357-363`; `devices/_template/board.toml:44`; `devices/tb375fc/board.toml` (that package is git-ignored, local only) |
| 3. Replay guard | Token: `HAKIOS:BOOT-UEFI:` followed by **exactly** 16 hex digits. 15, 17+, non-hex digits or a missing `:` make the token invalid, which means Android. If there are several valid tokens, the newest one is taken. | `pmsgreq.h:141-175` |
| | Record: `{magic "ONCE", ~magic, nonce, check}` × 3 copies, 64 bytes apart, at **`UEFI_NONCE_PA` = marker + 0x800 = 0x4b000800..0x4b0008c0**. | `mtkloader.c:3226`, `pmsgreq.h:184-219` |
| | That address is inside the 4 KiB the board file reserves for the marker (`tools/boards.py` checks the area against every other loader area). It is outside ramoops/pstore and outside the image, the FD copy, the stub, the DTB, the scratch and XNU's log. | |
| | Whether the nonce is a replay is checked before `boot_uefi`. The record is written and cleaned before the jump. | `mtkloader.c:3831`, `:3397` |
| | Android helper: `tools/boot-uefi.sh`. It makes the nonce on the phone (`od -An -tx1 -N8 /dev/urandom`), writes the token to `/dev/pmsg0`, then reboots. Its inner command was dry-run on the host into a file, not on a device. Also documented in `docs/architecture.md` and `tools/README.md`. | |
| | **Limitation (honest)**: the record lives in DRAM. After a cold reset that loses DRAM, only the durable wipe stands between an LK-restored kedump that still holds a token and a second UEFI start. A snapshot taken before the wipe completed would still carry the token. The record also sits in memory the FD's own map calls conventional (0x48a00000..), so a UEFI that allocates there could overwrite it; only the wipe then protects. | |
| 4. Tests | `tests/pmsgreq_test.c` (run by `tests/run.sh`) covers: no token; valid token plus XNU; stale bytes in an empty ring and past `size`; split token in a full ring; a split that is not live; duplicates; 7 malformed nonces; bad headers; probe flags; the record (replay, other nonce, damaged copy, missing magic). | `tests/run.sh:76-78` |
| | QEMU, one machine per case (`scripts/wsl/qemu-uefi-pmsg.py` builds the zones, `qemu-uefi-check.py` checks them over the gdbstub). The qemuvirt board now also has `region`. | |
| 5. Final image | `stage1b-out/verify_candidate.py` with its output in `verify_candidate.txt`: 33 checks on the exact candidate. | |

### Test results (host only, no device access)

| Case | Setup (pmsg at 0x480f0000 before the LK-style entry) | Result |
| --- | --- | --- |
| (a) | ordinary lines, no token | **PASS**: Android (`chain_stub` with x0 = DTB), console "boot: Android", nothing written into pmsg, record unchanged |
| (b) | `HAKIOS:BOOT-UEFI:0123456789abcdef` + `HAKIOS:BOOT-XNU` | **PASS**: UEFI; details below |
| (c) | after (b), in the same machine: the original **flagged** pmsg snapshot written back (as LK's kedump restore would), DRAM kept, the "LK" trampoline run again | **PASS**: Android; details below |
| (d) | empty ring (start = size = 0), a valid token and an XNU token in the dead bytes | **PASS**: Android; the dead bytes are untouched and selected nothing |
| (e) | full ring (size = cap = 0x7fff4), token split across the end (10 + 23 bytes), start = 23 | **PASS**: UEFI with nonce fedcba9876543210; both halves wiped (32 bytes: the token's own `-` stays) |
| (f) | two valid tokens (1111…, 2222…), one XNU token, one bare UEFI token | **PASS**: UEFI with the last nonce 2222222222222222; all 93 bytes wiped |
| (g) | `HAKIOS:BOOT-UEFI`, `…:0123`, `…:0123456789abcdefff` (18 digits) | **PASS**: Android, console "without a nonce"; all wiped (one surplus digit `f` stays, harmless), record unchanged |
| — | `qemu-chain-test.sh loader` / `uefi-android` (no token, image with and without the FD) | **PASS**: stock 6.1.78 banner |
| — | `tests/run.sh` (with `pmsgreq_test`), `tools/lint.sh` | **PASS** (`tests: ok`, `lint: ok`) |
| — | `verify_candidate.py` | **ALL PASSED** (33 checks) |

Case (b) in detail:
- The UEFI stub was reached with x0 = 0x4a000400; the loader wrote only `-` into pmsg.
- The nonce record held 0x0123456789abcdef in all 3 checked copies.
- The 8 MiB at 0x40000000 equal the FD byte for byte (SHA-256 `e7c13122…`).
- At the branch: x0 = 0x47c80000; x1..x3 and SP as LK left them; EL1h with DAIF 0xf; SCTLR_EL1 0x30c50838 (I = 0) and VBAR_EL1 0 restored.
- The record and the wipe were still in place at the FD entry.

Case (c) in detail:
- The flagged snapshot was back in pmsg, and the loader found the valid token again.
- It took the Android path. The console said "nonce already taken … (a replayed pstore snapshot)", the token was wiped again and the record was unchanged.

Logs: `stage1b-out/logs/` (`qemu-uefi.txt`, `qemu-uefi/case-*.log`, the zones `pmsg-*.bin`, `tests-run.txt`, serial logs). The scripts that produced them are copied there too.

QEMU limits:
- It uses the stand-in "qemuvirt" board, the tb375fc memory layout where it fits, as before.
- The tb375fc ranges themselves are checked statically by `verify_candidate.py` against `hakios_platform-tb375fc.h`.

### Final candidate (`verify_candidate.txt`)
- **Boot header and padding.**
  - Boot v4 header: `ANDROID!`, v4, header_size 1584.
  - os_version, reserved words and cmdline (empty) as stock; ramdisk 0 bytes as stock; boot signature 0.
  - The partition starts with the boot image; zeros elsewhere.
- **AVB.**
  - The AVBf v1.0 footer has original size 14,557,184 (= the boot image) and points to vbmeta at **0xde2000**, 1,664 bytes.
  - Those bytes are `AVB0` and equal the stock blob at 0xfac000 byte for byte (sha `536c200b…`). The footer's reserved bytes are as stock.
- **Kernel field.**
  - One complete gzip stream of 14,552,637 bytes, inflating to 43,805,200 bytes.
  - The loader equals `mtkloader-uefi.bin`, apart from image_size/res2/res3.
  - The Android Image at 0x40000 equals the stock LZ4 kernel unpacked (35,154,432 bytes) byte for byte.
  - `UEFD` sits at 0x21c6a00 with base 0x40000000; the raw FD equals `SILICIUM_UEFI.fd`; image_size is 0x2a00000.
- **Memory ranges** (against the tb375fc build's `hakios_platform.h`):
  - inflated blob: 0x40000000..0x42a00000
  - FD target: 0x40000000..0x40800000
  - FD source: 0x421c6a10..0x429c6a10
  - stub: 0x4a000000..0x4a000460
  - None of them meets the reserved areas: the DTB window 0x47c80000 + 4 MiB, pstore 0x48090000..0x48170000, the marker and record at 0x4b000000 + 4 KiB, the scratch at 0x50000000 + 2 MiB, or XNU's log at 0x4b100000. The record lies in the marker area, outside pstore.

### New outputs (`stage1b-out\`, all in `SHA256SUMS`)
| File | Size | SHA-256 |
| --- | --- | --- |
| `loader-uefi-boot_a.img` | 14,557,184 | `1c584fa74248bece03b2f4a42d964b3706844a7df71c721483c9c414b741d522` |
| `loader-uefi-boot_a-full.bin` (whole partition) | 67,108,864 | `6bc807167131e2a580242b57e22eb78a866ed692bb4b9ff128b624b40fdc1789` |
| `mtkloader-uefi.bin` (tb375fc) | 41,644 | `7bd0241ad18dd510b67fa532839891f1b8a521004568804f2e751e784b2158c0` |
| `SILICIUM_UEFI.fd` | 8,388,608 | `e7c13122028833bdd077718836773122a4817329afbd83c695c65ab2b28978ea` |
| `verify_candidate.py`, `verify_candidate.txt`, `hakios_platform-tb375fc.h`, `mt6897-uefi.diff` (21b3e32..ff0468c), `commit.txt`, `logs/` | | see `SHA256SUMS` |

### Remaining risks (in addition to §5)
- **Replay after a cold reset.** If the long press acts as a cold reset and DRAM is lost, the nonce record goes with it. Protection then rests on the wipe having reached DRAM before LK's next snapshot. The wipe is cleaned and completed before the jump, but no host test can prove how the MT6897's LK/expdb behaves.
- **Physical confirmation.** The review's preferred second condition, a physical confirmation after loader entry, is not implemented: the keypad state is not trustworthy (mtkloader.c note). The nonce record is the independent condition used instead.
- **Test order.** The review's §3 test order and recovery preconditions still apply before any flash. In particular, restoring stock needs the stock head *and* the stock footer, because this candidate moves vbmeta.
