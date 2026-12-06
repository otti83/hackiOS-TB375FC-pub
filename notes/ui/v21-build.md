# v21 build record: give XNU 4.75 GiB (2026-12-01)

v21 changes the boot flow (FD), so a review is needed before trying it on the real device. The review request is written in ../review-v21/REVIEW-BRIEF.md (review record, not included). v20 (368 MiB) was skipped without being tried on the real device.

## What changed
1. **FD memory map** (`fd-patches/v21/edit-v21.py`)
   - The previous map described DRAM only up to 0x9fffefff.
   - Based on the real device's device tree (`/memory` and `/reserved-memory`), all 8 GiB is now described.
   - All reserved regions were made Reserved.
   - Two reserved regions that had been free in the old map were corrected to Reserved (aee_lk, and tee-secmem and MCUPM).
2. **XNU's window**
   - `owned_memory_size` was set to 0x130000000 (4.75 GiB).
   - The window is placed at 0x10007c000 to 0x23007c000, in the free area above 4 GiB (0x100000000 to 0x23bbfffff; there are no reserved regions inside).
   - The mechanism by which DarwinBoot takes the window was not changed.
3. **DarwinBoot**
   - TOPRGU's MODE was set to 0x2200007D (the value confirmed on the real device in v11b). With this, even a hang before K1 returns to Android in 31 seconds.
   - The window and the UEFI memory map are now recorded in the ring.
4. **Kernel** (`gen21.py`)
   - Print `mem: span …` once before the first `mem:` line.
   - Corrected the comment on the page unit to 4 KiB.

## What was produced
- Image: `stage2b-out/loader-payload-boot_a-full-v21.bin` (`595892a1e875a2d5aeb33d155599280fe819c5765add99f3a7592ba51a64a359`)
- FD: `ebc1608f…`
- Payload: `04ffc554…`
- Kernel: `7203a294…`
- Loader: `a9f7e4cd…` (the same as v20)

## Tests
- All 69 host tests passed.
- With QEMU s0 (8 GiB), the following was confirmed.
  - The window was placed at 0x10007c000.
  - The kernel saw `max_mem=0x130000000` and about 4.59 GiB free.
  - It ended with a PSCI reset.

## Not yet used
The free area below 4 GiB (about 1.9 GiB) is not used yet. To use it, UniXNU's window with exclusion ranges (DarwinBoot a2cfbe4, and the XNU patch for xnu-12377) must be ported to xnu-10063.
