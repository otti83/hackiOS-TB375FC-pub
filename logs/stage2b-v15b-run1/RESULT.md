# v15b run 1 (S2 fix), unattended (2026-11-30, boot_a = v15b 050d22cb…, entry s: hakios-ufs=4)

**Result: S2 PASSED.** `K-ufs4: VERIFY PASS (0 mismatches: misc, super A 8 MiB, B 8x1 MiB, C 3 MiB at 5 MiB)`.

**Bring-up**
- Cold init: MTCMOS, host reset, refclk, device reset, link up at 55 ms.
- NOP and fDeviceInit at 69 ms.
- The device descriptor is read (len 89, Samsung 0x1CE, spec 0x0310), and the **Samsung quirk is applied**.
- HS-G4, 2 lanes, FAST/FAST at 104 ms. VSx LPM is off.

**IOKit and data**
- 83 IOMedia. The misc read matches.
- super, read three ways (one 8 MiB read, 8 × 1 MiB, 3 MiB at 5 MiB): **every MiB's first16 and sum32 equals Android's** (see android-super-8mib-ref.txt).
- 8 MiB reads at about 667 MB/s.
- 160 interrupts on INTID 200.

The v15 "MiB 7" finding came from our diagnostic code reusing a buffer. It was not a driver bug.
