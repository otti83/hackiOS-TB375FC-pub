# v61 run 1 results (2026-12-03 03:04, 300 s, STOP -> back to Android via PSCI)

- Image: `loader-payload-boot_a-full-v61.bin` (`8441d55c…`).
  - Changed to pin the host BO with `kIOMemoryPersistent` (mhpers=1).
  - The driver side holds a reference to the vm_object, so a user-side unmap is not the "last reference".
- Freeze: **probably did not reproduce**.
  - 0 K-freeze dumps.
  - backboardd had 26,889 submits and 1,178 commits, all completed (c1178 d1178). v59 had 3,714 submits.
  - Submits continued until the last HID (about 271 s). All 594 HID events arrived.
- What could not be confirmed: the pmsg ring wrapped and only the last 2,586 lines remain, so K-flip and K-fb for 140-267 s are gone. Therefore whether the screen is correct and the frame interval are still unknown.
  - The cause was too much logging of pipeline keys.
- Next: run again with v61b, which has reduced logging.
