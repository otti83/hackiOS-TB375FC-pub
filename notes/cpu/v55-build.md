# v55 build (short version)

2026-12-02. Read-only CPU temperature (LVTS) and guard. On the device (Android), only adb su reads were done (debugfs was mounted once and then umounted to restore it). XNU was not run.

## Verification on Android (read only)
- efuse: took `/sys/bus/nvmem/devices/mtk-devinfo0/nvmem` (1280 B) and concatenated the 4 DT cells (0x310/0x38, 0x2d4/0x28, 0x364/4, 0x2fc/0x10) in that order into 116 B of calibration data.
- Decoding (same formula as buntOS patch 0078): word0 = 0x3d → golden temperature 30.5 °C, no high-temperature calibration flag. The calibration counts of the 16 MCU sensors are 14541 to 14791 (within ±25 % of the nominal 14698). Coefficients 221289 to 226051. raw = 16384 is the golden temperature, about 16060 at 35 °C. → The calibration passes all of buntOS's sanity checks.
- Android's CPU thermal zones (cpu-big-core7, cpu-medium-core4 to 6, cpu-little, cpu-dsu) are 34.2 to 37.2 °C (idle, close to room temperature).
- **The raw MSR cannot be read from Android**: there is no /dev/mem, debugfs (thermal) has no LVTS registers, and dmesg has no calibration record (the vendor driver prints nothing). For this reason the decoding could not be compared directly with Android's temperature. Instead: on the host we ran the decoding function (as C) on this efuse and confirmed it matches the Python reference. buntOS reports temperatures for the same model with the same formula (87 to 93 °C appeared in a cooling test).

## Contents of v55
- `hkTempThread`: 3.5 s after boot it reads the 4 efuse cells (with a ring marker before each cell), validates the calibration, and reads the 16 sensors of the MCU LVTS (0x10316000, controllers +0x000/+0x100/+0x200/+0x300). Same sanity checks as buntOS (clock, PROTCTL offset, MONCTL0 sensors, raw ≠ 0). If the first reading passes **self-validation** (all 16 points 20 to 55 °C, within 12 K of each other), it is "VALIDATED". After that it prints `K-temp: t=… max … | 16 values` every 10 s until STOP.
- **Guard**: when validated, if any sensor is at or above 85 °C, or reads fail 3 times in a row → `hkPerfRestore()` (closes the gate, returns all requested domains to their boot-time rows and reads them back).
- Prime (dom2, bit 2 of `hperf`) is requested only when validated. dom0/dom1 are as before (v54b went through without a guard).
- Artifacts: **v55** (default `hperf=3`, no prime. For printing K-temp and comparing with Android's value) `984709010af7c2ac…37bb`. **v55p** (same kernel, default `hperf=7`. If self-validation passes, prime is also set to 75 %) `6808b1eee4eb8737…52cd`. Reviewer: SAFE TO RUN (static review, `v55-reviewer-review.txt`).

## Next
- Run v55 once and check whether K-temp is about 35 °C (the same level as Android just before boot). If it matches, the decoding is verified, and we can go on to prime with v55p (or one line in the menu). If it is off (self-validation becomes NOT validated), prime is not requested automatically.

## Run of v55p, and v55q
- v55p run 1: the calibration was unusable (rc -2, word0 0x394c3955), so no guard. Prime was not requested (`logs\stage2b-v55p-run1\RESULT.md`).
- Cause: the DT's `efuse@11e80000` (`mediatek,devinfo`) has no `reg`, and Android's `mtk-devinfo0` is an array that LK passed in `atag,devinfo` under `/chosen`. The page at 0x11e80000 that XNU mapped holds the same content **shifted by 0x2c** (0x394c3955 at +0x310 is devinfo +0x2e4. It appears only there in the whole devinfo).
- v55q: read the calibration cells with the 0x2c shift (and with 0 if that fails), and adopt whichever decodes. Whether it passes depends on whether the golden temperature and the 16 sensor counts are in range (garbage does not pass). On the success path only the shifted cells are read (+0x300 to +0x393, with a ring marker per cell). Only when both fail is +0x2c0 to +0x3bf printed. The guard, the prime condition and the default `hperf=7` are the same as v55p.
- Reviewer: the first version (always reads a wide window) was NOT SAFE (it reads unconfirmed offsets). The version that narrows the success path is SAFE TO RUN.

## Run of v55q, and v55r
- v55q run 1: safe for 300 s. With shift 0x2c word0 = 0, with shift 0 it is 0x394c3955, and neither could be decoded. Raw values of the window: data only in the 15 words +0x300 to +0x338, zeros elsewhere (`logs\stage2b-v55q-run1\RESULT.md`).
- Word-by-word comparison (with Android's devinfo): MMIO +0x300 to +0x324 (10 words) = devinfo +0x2d4 to +0x2f8 (`data2`), +0x328 = devinfo +0x364 (`data3`), +0x32c to +0x338 (4 words) = devinfo +0x2fc to +0x308 (`data4`). **It is a packed copy, and `data1` (devinfo +0x310 to +0x347: the golden temperature word0 = 0x3d and the MCU/AP counts) is not in MMIO.** With route (b) the MCU temperature cannot be decoded.
- Route (a) was adopted (it reaches the same content as the Android verification): take only `/chosen/atag,devinfo` from LK's device tree (0x47c80000; UEFI's MemoryMapLib leaves it as a 4 MiB Reserved region). We took Android's `/sys/firmware/fdt` (613,888 B) and `mtk-devinfo0`: the property is 1284 B (the first 4 B is 320, the remaining 1280 B matches nvmem), and its offset in the FDT is 0x133c. The FDT walking function was run on the same FDT on the host: same offset, matches nvmem, and the decoded coefficients also match Python. An FDT with a corrupted length is rejected.
- How it is read: the map is treated as device memory, so only aligned 32-bit reads. One page of header → the whole thing (header totalsize, limit 2 MiB). The contents of properties other than `atag,devinfo` are neither read nor logged (the contents of devinfo are also not logged).
- Reviewer: the first version was NOT SAFE (it used the property length before checking it against the remaining range = a 32-bit overflow could loop back to the same token) → fixed so that `l > end - p` is rejected first for every property (confirmed on the host that a length corrupted to 0xfffffff0 returns 0).
