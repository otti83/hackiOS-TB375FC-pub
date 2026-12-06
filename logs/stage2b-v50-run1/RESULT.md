# v50 run 1 result (2026-12-02 18:21 -> back to Android at 18:27, 300 s)

- Image: `loader-payload-boot_a-full-v50.bin` (sha256 `75aed9ce…`). Default is m8g, with the K-m4u diagnostics added in a read-only way. Reviewer SIGN-OFF.
- Ending: STOP at 300 s, back to Android via PSCI. No panic.

## K-m4u
- The render server's surface has the end of its highest segment at PA 0x126421000, which is **above 4 GiB**. The M4U must be able to handle PAs of 33 bits or more (the 34/35-bit extension is needed).
- The power vote register 0x10321410 was **0x80000000**. The expected bits of 0x80000079 were not all set, so it judged "NOT on" and read nothing after that.
  - The display is working, so it is likely that the way this register is read (the expected value) is different.
  - The larb, IOMMU and SMI registers have not been read yet.

## Next
- Try stage 1 of plan D (v50d, `sheng-fb-gpu=1`) first.
- For stage 1 of the M4U, redo the power check and try again (OVL1 could be read in v49, so the display power domain is on).
