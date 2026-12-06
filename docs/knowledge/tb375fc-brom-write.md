---
name: tb375fc-brom-write
description: "TB375FC BROM recovery facts — ~7 s USB window, which button procedure works, minimal stock restore"
metadata:
  node_type: memory
  type: project
  modified: 2026-11-28T04:26:44.571Z
---

Verified 2026-11-28 on the TB375FC (MT6897):
- In BROM, mtkclient cannot disable the WDT (da_write32 0x1c007000 INVALID_ADDRESS); USB drops ~7 s after "BROM mode detected" (DA setup takes ~6 s). So only ~1 s of writing fits: never write a whole 64 MB partition. Write in pieces with `multi "wo <off> <len> <file>;..."`, most important piece first.
- boot_a starts at flash 0x31000000 (sector 200704, 4 KiB sectors), 64 MiB. Stock content = first 16 MiB + last 4 KiB (AVB footer) — `tools-local\stock-head.bin` + `stock-tail.bin` restore it (verified by sha256 via adb).
- Button procedure that reached BROM most (2/3 vs 1/5): Power+VolUp+VolDown counted 20 s, release Power, keep both volumes 30 s. Screen stays dark. User cannot see the screen, so give count-based steps and DON'T change them without checking the record.
- After a failed session, wait until the device is back to its loop (0e8d:2000 blinking) before restarting mtkclient, or it grabs the dead session.
- With Android up + root, `dd` from /dev/block/by-name/boot_a works for verification (and could be used for writing instead of BROM).
- Preferred recovery (works with broken boot_a, LK menu precedes boot load): reboot, WHEN LOGO APPEARS hold Vol Up → menu → Vol Down = FASTBOOT; fastboot via usbipd/WSL; `fastboot flash boot_a boot_a-stock.bin` (205 s, verified). Holding Vol Up from power-on enters BROM instead. User: fastboot is only ONE option (it was invisible once) — keep BROM documented (docs/RECOVERY.md).
- `fastboot boot` is unsupported on this LK; kernel has no kexec.
- Real cause of the loader bootloop: missing vbmeta (docs/BOOTLOOP_ANALYSIS.md).
- loader-xnu image (with AVB footer) still boot-looped; cause unknown, pstore empty after recovery.

**How to apply:** check this before any device write; see japanese-for-user.
