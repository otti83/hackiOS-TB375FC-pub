# TB375FC: how pstore (DRAM) is handled across reboots, and requesting an XNU boot and bringing back its logs (2026-11-28)

This analysis was done without touching the real device. The materials were the LK and preloader binaries, 3 `expdb` dumps, and the loader source. Two independent reviewers analyzed them separately (their reports are not included here).

- Brief: [notes/pstore-analysis/BRIEF.md](../notes/pstore-analysis/BRIEF.md)

## Conclusion: LK is the reason the marker disappeared

**On every normal boot, LK overwrites the whole DRAM pstore region (0x48090000 onward, 0xe0000 bytes) with the old dump left in `expdb`.**

- The old dump is from 2026-11-27 17:48 (from the fbdiag watchdog).
- The marker written by Android was erased by this overwrite.
- The start of the overwritten pmsg region is `44 42 07 03`, not the correct marker (`DBGC`). So the loader's `pmsg_take()` always returned "not found".

| Fact | Basis | Confirmed by |
|---|---|---|
| `expdb` begins with a kedump header (`ad de e0 ae`), and `SYS_PSTORE_RAW` of 0xe0000 bytes is stored from 0x4000 | Looked at the 3 dumps directly | me and two reviewers |
| In all 3 dumps, `SYS_PSTORE_RAW` is identical byte for byte (sha256 `d95e1590…`). At the 13:34 panic the log says `kedump: skip due to expdb has data`, so nothing new was written | Log 0x7ea1c04 | two reviewers |
| On every normal boot, LK reads this record, checks the CRC, and then memcpys it to DRAM 0x48090000 | LK disassembly `lk:0x784a8`, `lk:0x78aac..0x78bec`. Every dump's log has `kedump: mboot_params_should_restore` | reviewer (reviewer confirmed up to the read-back, but left the write-back destination undetermined) |
| `SYS_PSTORE_RAW` is a raw copy, with no compression or encryption. `KEDUMP_CRC` is {crc32(ramconsole), crc32(pstore)}, and it matches when recomputed | Recomputed with zlib | two reviewers |
| The garbled text content is because the DRAM data was already corrupted when it was dumped (not a mistake in how it was read) | From the 2 rows above | two reviewers |
| `androidboot.bootreason` being `HW_reboot` every time is also because it is built from the old record (wdt_status 5) | reviewer's analysis | reviewer |

## Behavior for each kind of reboot

| Kind of reboot | DRAM | Does the loader run? |
|---|---|---|
| Normal reboot (`adb reboot`) | `DDR_RESERVE: 0`; DRAM is initialized from scratch (mem_init 398 ms). Then LK overwrites it with the old dump | Runs |
| Kernel panic | `DDR_RESERVE: 1/1`; DRAM contents survive (mem_init 38 ms). The preloader jumps not to LK but to AEE_LK (0x7E000000), and after kedump it does a cold reset through the PMIC (this is what the 2 boots are) | Does not run on the 1st boot. Runs on the 2nd cold boot |
| Hardware watchdog (the one the loader arms) | Both of the 2 cases in the log are `DDR_RESERVE: 0`. AEE_LK -> cold reset | Runs on the 2nd boot. But DRAM can no longer be trusted |

## Wrong assumptions in the loader (pointed out by two reviewers)

- The assumption that "pmsg survives even a normal reboot" (the comment at `mtkloader.c` lines 3140 to 3147). On this device it does not hold, because LK overwrites it.
- The run-state marker placed in DRAM and `rescue_log()` (lines 167 to 170, 3550 to 3563). After a watchdog there is always a cold boot, so on this device it never fires.
- Treating 0x80 of TOPRGU MODE as "DDR_RESERVE" (lines 2496 to 2499). On MT6897, DDR reserve is in the DRM (bit0 of 0x1000D000, key 0x22000000).
- `wdt_disable()` sets the MODE bits that the preloader configured to 0 (mtkdbg.h lines 93 to 97). This may be why DDR reserve gets turned off, but it is not confirmed.
- `pmsg_take()` searches outside the valid range of the ring. It also does not write the cache back after modifying (pointed out by reviewer).

## Design direction (proposal)

### 1. Requesting an XNU boot

Invalidate the kedump header of `expdb` (the first 4 KiB) so that LK does not overwrite with the old dump. Then use the pmsg marker.

- Stock Android (AEE) also clears it in the same way after reading the dump.
- However, this is a write to the `expdb` partition (so far, only boot_a and init_boot_a were allowed to be written).
- To allow undoing it, a backup of the whole `expdb` has been taken (`tools-local\expdb-after-panic.bin` and others, 128 MiB).
- After clearing, run `adb reboot` and check whether DRAM survives a normal reboot. The way to check is to see from Android whether the marker appears in `/sys/fs/pstore/pmsg-ramoops-0`.
- If it does not survive, the next step is `reboot ddr-reserve` (the device's DT has `mode-ddr-reserve = 6`). Not tried yet.

### 2. Bringing back XNU logs

- **When it ends normally**: return through the loader, write the log to pstore, then reset via PSCI (as the current code does). If expdb has been cleared, it should be readable from Android in `/sys/fs/pstore` (same condition as in 1).
- **When it hangs**: the watchdog -> AEE_LK's kedump copies the pstore region to `expdb` 0x4000. However, this too only works when expdb has been cleared.
  - Have XNU write its log to the pstore console region while it runs.
  - If DDR reserve is off, some data may be corrupted.
- We do not rely on passing logs to the loader through DRAM, on the screen, or on SRAM, because there is no evidence for any of them.

## Result of the test (2026-11-28 13:58 to 14:00): pmsg survived a normal reboot

1. I backed up the whole `expdb` (`tools-local\expdb-before-clear.bin`, sha256 `32b7bfc4…388c2`).
2. I filled the first 4 KiB of `expdb` with 0. I confirmed with sha256 that the next 4 KiB was unchanged.
3. I ran `echo HAKIOS:PMSG-TEST-1342 > /dev/pmsg0`, then `adb reboot`. Android booted in 47 seconds.
4. After boot, `HAKIOS:PMSG-TEST-1342` was at the end of `/sys/fs/pstore/pmsg-ramoops-0` (590 bytes). The log that the previous Android had written to pmsg also remained.
5. `ro.boot.bootreason` changed from `HW_reboot` to `reboot`. This also agrees with reviewer's analysis that it had been built from the old dump.

What we learned:
- Even on a normal reboot with DDR reserve off, the DRAM contents of the pstore region survive.
- The only cause was LK's overwrite.

Operational notes:
- After an abnormal reset (watchdog or panic), AEE_LK writes a new dump to `expdb`. From the next boot, LK overwrites pstore with it again.
- This dump holds the pstore from that time (which should include the XNU log).
- So for every XNU test, use this order:
  1. Read out and save `expdb` on Android
  2. Clear the first 4 KiB
  3. Write the marker
  4. Reboot

## Still unknown

- Whether DRAM contents survive a normal reboot in the state where DDR reserve is off (this will be known by clearing expdb and trying once).
- Why DDR reserve is off after a watchdog, even though LK enables it.
- That AEE_LK's halt is a PMIC cold reset (an inference from register values).
