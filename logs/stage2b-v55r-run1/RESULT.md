# Result of v55r run 1 (2026-12-02 21:13 → back to Android at 21:19. 300 s)

- Image: `loader-payload-boot_a-full-v55r.bin` (`54eeba80…`, device repo 3661f67). The default is hperf=7. The reviewer's verdict is SAFE TO RUN.
- How it ended: STOP at 300 s, and it returned to Android via PSCI. No panic.

## Result: **the temperature became readable, and with the guard active the prime core could also be raised to 75 %**
- The temperature calibration data could be obtained from LK's `/chosen/atag,devinfo` (1284 B).
  - All 15 words of the efuse window matched.
  - The golden temperature is 30.5 °C.
- The first readings were 31.5 to 34.4 °C. Android just before was at 28 to 30 °C, so these are plausible values. The self-verification is VALIDATED.
- Clocks (measured):

  | Core | At boot | After the request |
  |---|---|---|
  | A510 | 1300 MHz | 1690 MHz |
  | A715 | 1300 MHz | 2430 to 2460 MHz |
  | Prime | 1200 MHz | 2496 MHz |

- Temperature over time (maximum of the 16 sensors):
  - The peak was 68.9 °C at t=65 s. The time window in which all cores run for the speed measurement overlapped with the boot load.
  - After that it was stable at 37 to 39 °C. It rose to 42.7 °C at unlock.
  - It did not reach the 85 °C guard.
- Restore: all 3 domains returned to the boot-time rows (9/20/22) in one write, and the readback matched.
- Frame interval at unlock: **almost all 23.6 to 24.9 ms (about 41 fps)**. More uniform than v54b's 24 to 30 ms.

## Next
- Break down the roughly 24 ms. Raising the CPU further may not shorten it.
- Investigate the DRAM DVFSRC.
