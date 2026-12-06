# Stage 2 follow-up: the v8b device run (2026-11-29 17:11): a hang in DarwinBoot's hand-off

Host only:
- No device access and no device writes; nothing was pushed. No boot image was built (the fix is in the FD).
- Input:
  - `logs\stage2b-v8b\` (pmsg-ramoops-0 / pmsg.txt, expdb head zero, bootreason PowerKey);
  - boot_a = `loader-payload-boot_a-full-v8b.bin` `d50d7db3…`, nonce `3af8516bfe2cc218`.

Each point is marked **[V] verified** (log, source, binary) or **[I] inferred**.

## 1. Where it stopped [V]

The pmsg ring survived the Power+VolDown / Power sequence. Its last lines, in order:
- `UNIXNU: menu: timeout, booting default 1` and `boot: entry 'b'`; the payload files open.
- `DARWINBOOT: hand-off to the kernel`; kernel pa 0x4B27C000, entry pa 0x4E415488, args 0x4F2B0000, window 0x10000000; video 0xFC16F000; `entry words 1400001E 00000000 00000000 00000000`.
  - The same words appear in the successful QEMU runs, so the kernel staged correctly.
- `CurrentEL 1 SCTLR_EL1 0x30D0180D` (M, C and I set: logged before the hand-off, as expected), `TCR_EL1 0x280803518`.
- `Exiting boot services. A green bar …`, the capsule lock, `MU_CHANGE 161994`.
  - That is CapsuleRuntimeDxe's ExitBootServices notification (CapsuleService.c:417), the last one to print.
- **Missing**: `[HAKIOS-XNU] K1 …`.
  - K1 is written by the kernel's `start_first_cpu` with the MMU off, physically into this same ring. v7 proves this path works on the device.
  - The blue band (the entry probe, the kernel's very first instructions) was also absent on the screen.

So execution ended in `DarwinEnter` (Entry.S), or at the kernel's first instruction fetch. The green band (DarwinEnter's first loop) appeared.

## 2. DarwinBoot's hand-off (`drivers/DarwinBoot` 3c75734, the FD's copy `work-alpha/tree/…/Entry.S` is byte-identical) [V]

`DarwinBoot.c`:
- The window is allocated with `AllocatePages(AllocateAddress, EfiLoaderCode, …)` (line 528).
- The kernel, args, ADT, RAM disk and trust cache are copied into it (lines 737-774).
- Logging, then `ExitBootServices` (with GetMemoryMap retries), then `DarwinEnter(args, entry, window, size, fb, fbsize)`.

`Entry.S` `DarwinEnter` (the disassembly of the FD's `DarwinBoot.efi` at RVA 0x54cc-0x5558 matches the source):
1. `daifset`; paint the green band (stores to the framebuffer, mapped WRITE_THROUGH in the FD).
2. `dc civac` over **[window, window+size)**, `dsb`, `ic iallu`, `dsb`, `isb`.
3. Clear SCTLR_EL1 M, C and I, then `isb; tlbi vmalle1; dsb; isb; br x1`.

The gap:
- After step 3's `msr`, instruction fetch is non-cacheable. The last 5 instructions (RVA 0x5548-0x5558) are read from DRAM, which does not look up the caches.
- They lie in DarwinBoot's own image, outside the window, and **nothing cleans that image to PoC**.
- The DXE core loads images with `InvalidateInstructionCacheRange` (Image.c:812). That is ArmPkg's clean to **PoU** plus I-cache invalidate (ArmCacheMaintenanceLib.c:61-75).
- On a DSU cluster (A510/A715 with L3), PoU is inside the cluster. The DRAM copy of the line holding those instructions is therefore stale until the line happens to be evicted. [mechanism V]
- Whether it was evicted depends on the cache history: the menu time, the 50 MB copy, logging. That makes the hand-off **intermittent**. [I]
- The record on this chain fits: v4 and v7 reached the kernel; v5, v6 and v8b stopped at the green band.
- With the MMU off, executing stale bytes can write anywhere, including display or other registers and the framebuffer. That would explain the noise and the blackout. [I]
- UniXNU's records show the same green-band stop on another port (mondrian-mzyxsl: "observation currently stops at the green bar"). Other ports pass reliably, which is consistent with cache-history luck. [V: records; the link I]

**Excluded:**
- Stale kernel or args: the whole window is cleaned to PoC, and the entry words read back right. [V]
- Window overlap:
  - The window lies in "DDR Mid 2b" (0x4B001000-0x66EFFFFF, Conv).
  - The loader's page 0x4B000000-0x4B000FFF (run marker and nonce at +0x800) is a separate Reserved descriptor.
  - PStore (0x48090000), the Boot Ramdisk (0x66F00000) and the framebuffer (0xFC16F000) are Reserved too.
  - The window is allocated, so no later UEFI allocation can land in it. [V: MemoryMapLib.c lines 97-104, 233; DarwinBoot.c:528]
- ExitBootServices handlers: the last one is the capsule lock (a flag), and no handler owns pages in the window. [V source; I that none writes there]
- The MMU-off sequence itself: it clears M, C and I correctly, with an isb after. [V disassembly]

## 3. The fix (FD change)

`stage2-out\device-tb375fc-17\fd-patches\darwinboot\`:
- `Entry.S` (the proposal) and `darwinboot-entry-poc.patch` (against the FD's source, 100 lines);
- `Entry.S.orig`.

The change:
1. After cleaning the window, also clean `[DarwinEnterStart, DarwinEnterEnd)` to PoC. That range is the whole function, the marker helper and its strings, padded to 64 B. Then `dsb; ic iallu; dsb; isb` as before.
2. **K0a** goes into the PMSG ring right before the MMU goes off. The ring is uncached in the FD's map, so the bytes reach DRAM.
3. **K0b** goes in right after the MMU is off, before `br x1`.
   - The helper is the same algorithm as the kernel's `hakios_early_mark`. It keeps x0-x8, clobbers x9-x17.

Reading the ring after the next failure:

| Ring shows | Meaning |
| --- | --- |
| K0a, K0b, K1 | handed off, kernel ran |
| K0a, K0b, no K1 | the kernel's first instructions |
| K0a only | the MMU-off tail still failed |
| neither | earlier |

- It assembles with clang 18 (ELF syntax check with the EDK2 macros). The FD build is not done yet.
- **It is a boot-chain change**:
  - DarwinBoot is built into the FD (`tb375fc.dsc:355`, `MODULE_DIR = …/work-alpha/tree/drivers/DarwinBoot/…`). The payload carries no DarwinBoot.efi.
  - Loading one from the payload is refused before EndOfDxe (v7's HakiosEbs test).
  - The loader `99f1bc4` stays. The FD hash changes.
- **Risk**: only the post-ExitBootServices path of the XNU entry changes. SEC, DXE, the menu, Restart/Power off and the loader's Android fallback are untouched. A mistake there looks exactly like today's failure.

**After approval:**
1. Apply the patch in `/root/stage2b/work-alpha/tree/drivers/DarwinBoot`.
2. Rebuild the alpha FD (same build as `SILICIUM_UEFI-2b-alpha.fd`).
3. Run the stage-2b QEMU set: 70-qemu-fd and the uefi-payload cases. In QEMU, K0a and K0b must appear before K1.
4. verify_candidate.
5. Build v9 = this FD + a payload with v7's configuration as the default entry (with the v8 diagnostics: wfi counter, k3, entries B/C as further entries).

**Smaller alternatives considered:**
- Moving the window does not help: the stale code is DarwinBoot's own.
- An identity-mapped trampoline copied into the window would also work, but it is more code than cleaning the function's own lines.
- **Nothing payload-only can fix it**: no payload code runs before `DarwinEnter`.

## 4. What this means for v5/v6 and the v8 plan

- v5, v6 and v8b share one signature: green band, then noise and dark, no K1/blue band (v5, v8b; v6 dark).
  - So **v6's missing watchdog reset needs no special explanation**: the kernel never ran, so K1 never armed TOPRGU.
  - The "reset hangs halfway" hypothesis of `stage2-v8-plan.md` §0 is withdrawn for v6. B and C remain useful tests once the hand-off is reliable.
- The correction that WFI never executes with `cpus=1` stands. [V]
- **v7 succeeded by chance of cache state, not because of `wfi=0`, the screen log or the watchdog kicks.** [I]
