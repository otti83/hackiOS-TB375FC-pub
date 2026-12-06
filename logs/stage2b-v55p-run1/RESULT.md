# v55p run 1 result (2026-12-02 20:36 → returned to Android at 20:42. 300 s)

- Image: `loader-payload-boot_a-full-v55p.bin` (`6808b1ee…`). The default m8g has `hperf=7`. Reviewer: SAFE TO RUN (static review).
- Ending: STOP at 300 s, returned to Android via PSCI. No panic.

## Result: **it ran to the end, but the thermal guard did not work (the calibration data was different)**
- `K-temp: the calibration is not usable (rc -2, word0 394c3955): no thermal guard`. The ring marker appeared in all 4 efuse cells, and **it did not stop on the read**.
- Because of this dom2 (prime) was `NOT requested: no validated thermal guard`. The prime core stays at the boot-time row 22 (1200 MHz, measured 1222 on c7).
- dom0/dom1 are the same as v54b: row 9 → 5 (1700 MHz), row 20 → 9 (2400 MHz). Restore was one write and the read-back matched 9/20. Frames were 24 to 28 ms.

## Cause investigation (the device was not touched)
- The DT's `efuse@11e80000` is `mediatek,devinfo` and has no `reg`. Android's `mtk-devinfo0` is **an array that LK passed in `atag,devinfo` under /chosen**, not MMIO. 0x11e80000 is just the DT node name.
- However, the page that XNU mapped at 0x11e80000 held different data. The value `0x394c3955` at +0x310 there appears in Android's devinfo only at **+0x2e4** (the GPU sensor calibration counts 0x3955, 0x394c) (one place in the whole devinfo). So this page has the same content as devinfo, but **shifted by 0x2c** (estimated MMIO[o + 0x2c] = devinfo[o]).
- Next v55q: print the raw window values, try decoding with both the 0x2c shift and 0, and use the one whose calibration passes (if the golden temperature and the 16 sensor counts are in range, the shift is right).
