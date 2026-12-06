# v55q run 1 result (2026-12-02 20:5x → back to Android. 300 s)

- Image: `loader-payload-boot_a-full-v55q.bin` (`9da344ba…`). The default m8g has `hperf=7`. reviewer: SAFE TO RUN (static review).
- Ending: STOP at 300 s, returned to Android via PSCI. No panic. Ran to the end safely.

## Result: **no calibration data was obtained (the prime core was not requested)**
- Reading at offset 0x2c gives word0 = 0 (rc -1); at offset 0, word0 = 0x394c3955 (rc -2). Neither passed decoding, so `no thermal guard`. The raw values of the window were printed.
- dom0/dom1 are the same as v54b (row 9 → 5, row 20 → 9). Restore was one pass with a matching read-back. Frames are 24–30 ms.

## Window contents (efuse MMIO page, +0x2c0 to +0x3bf)
- The only data is 15 words at +0x300 to +0x338; everything else is 0:
  `39843957 39403941 39213906 39443924 394c3955 000034d6 000034b0 0000347f 0000349e 0000345b 000034c2 000034a3 000034ac 000034b7 000034b7`
- Compared word by word with Android's devinfo, this is **not a shifted copy but a packed copy of cells 2, 3 and 4**:
  - +0x300 to +0x324 (10 words) = devinfo +0x2d4 to +0x2f8 (`data2`)
  - +0x328 (1 word) = devinfo +0x364 (`data3`, 0x34c2)
  - +0x32c to +0x338 (4 words) = devinfo +0x2fc to +0x308 (`data4`)
- **The MCU calibration (`data1` = devinfo +0x310 to +0x347, the golden-temperature word0 = 0x3d and the counts of the 16 sensors) is not on this page.** So the MCU temperature cannot be decoded from MMIO alone.
- Next, v55r: read devinfo the same way Android does. Extract only `/chosen/atag,devinfo` from LK's device tree (0x47c80000, which UEFI leaves as Reserved).
