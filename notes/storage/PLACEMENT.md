# Where to place the iPadOS image (2026-11-30)

## Facts confirmed on the real device
| Item | Value |
| --- | --- |
| super | 9,663,676,416 B (18,874,368 sectors). The extents in use extend to around sector 13.5M (system_a, product_a, vendor_a, system_ext_a, part of system_b and so on). **Free space is about 2.6 GB** |
| Update method | Virtual A/B and compression are enabled (`ro.virtual_ab.enabled=true` and `compression=true`). During an OTA, the free space in super may be used as temporary space (snapshots) |
| userdata | 116,190,576,640 B (108 GiB). 11 GB used. f2fs, with both metadata and files encrypted (`metadata_encryption`, FBE v2). fstab has `resize` (Android grows f2fs to fill the partition at every boot) |
| microSD | The host (11240000.mmc) exists and fstab also has sdcard1. No card is inserted now. Whether there is a physical slot is unconfirmed |
| Prior example (billyham07) | It rebuilt userdata (NOTICE.md says "userdata rewriting" was not taken in). The APFS seed was held in RAM and in a persistent store |

## Candidates
| Option | Capacity | Impact on Android | Danger | Effort |
| --- | --- | --- | --- | --- |
| A. Free space in super (outside the extents) | about 2.6 GB | None. No data is lost | If an OTA uses the free space for a snapshot, it is overwritten (avoidable by stopping OTA) | Small. The GPT is not changed |
| B. Shrink userdata and create a dedicated partition at the end (for example 32 to 48 GiB) | Enough (iPadOS system + data) | userdata would be wiped. Android's data, Magisk's settings (/data/adb), adb authorization and developer options are lost. Android itself boots | Unknown whether LK accepts a rewrite of the GPT (primary and backup). If not, restore the GPT with BROM (a procedure exists) | Medium. After the wipe, you must enable USB debugging and authorize once |
| B'. Make f2fs smaller only at the end (leave the GPT as is) | — | — | **Not usable**: with fstab's `resize`, f2fs grows at every boot and overwrites the end | — |
| C. Files inside /data | — | — | **Not usable**: the contents are encrypted and cannot be read from XNU | — |
| D. microSD | Depends on the card | None | An MSDC driver is needed (start by surveying existing implementations) | Medium to large if there is a slot |

## Recommendation
1. **Do S3 (the write test) with A right away.** Put only a small range at the far end of super's free space (for example the last 256 MiB) in the driver's write allowlist. It has no effect on Android at all. I can proceed unattended.
2. **The production location for iPadOS is B.** Do it once, when you are ready to be present.
   - First, back up the GPT (primary and backup).
   - Confirm how to restore with BROM.
3. D can be considered instead of B if there is a slot and a card.

## Addendum: microSD (2026-11-30, inserted by the user, use permitted)
- Card: SD256 (SDXC, 238 GiB). Manufacturer ID 0x27 (Phison family), made October 2020.
- Layout: mmcblk0, 512 B sectors. One partition (mmcblk0p1, exFAT "6A63-6138"), almost empty (6 MB). Android mounts it at /mnt/media_rw/6A63-6138.
- Controller: 11240000.mmc (MSDC).
- Idea for use: make it the first candidate for iPadOS's production location. If the GPT is rebuilt to take a partition for APFS, Android's userdata need not be wiped (option B can be avoided). But an MSDC (SD) driver is needed. Following DRIVER_POLICY, start by surveying existing implementations.

## Decision (2026-11-30, the user)
**The production location for iPadOS is B (shrink userdata and create a dedicated partition at the end).** SD is put off because the effort is large.
Carrying out B requires the user to be present. After the userdata wipe, the user enables USB debugging and authorizes adb.
Do the following beforehand.
- A backup of the GPT (primary and backup)
- Confirm the procedure to restore with BROM
- Confirmation of writes in S3

## Done (2026-11-30 20:00)
Option B was carried out. `hakios` (sdc83, 48 GiB, APFS type) was created, and userdata became 60 GiB. Android, root and adb were all recovered. 84 IOMedia are visible from XNU. The record is in `logs/stage2b-v16b-run2-afterB/RESULT.md`.
