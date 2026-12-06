# Result of v53c run 2 (2026-12-02 19:53 → back to Android at 19:59. 300 s)

- The image is the same `e73c212e…` as run 1. It was re-run after erasing the head of expdb.
- How it ended: STOP at 300 s, and it returned to Android via PSCI. No panic.
- The hang in run 1 **did not reproduce**. We think it was a freeze that happened to occur early in boot (frequency unknown).

## Result: **the CPU had been running at the low boot-time clock. Raising it made frames faster**
| | At boot (value left by LK) | After the request |
|---|---|---|
| A510×4 (dom0, max 2200 MHz) | row 9 = 1300 MHz (measured 1300) | row 5 = 1700 MHz (measured 1690) |
| A715×3 (dom1, max 3200 MHz) | row 20 = 1300 MHz (measured 1300) | row 9 = 2400 MHz (measured 2392) |
| Prime A715 (dom2, untouched) | measured 1196 MHz | 1164 to 1168 MHz |

- The measured values come from a dependent-add loop pinned to the core. The values were the same after 60 s, so the request was held.
- 15 s before the end, the values were returned to the boot-time ones (row 9 and row 20).

## Frames (unlock, t=240 to 241.7 s)
- The interval in the stable section is **24 to 28 ms (about 38 to 41 fps)**. In v52 it was 31 to 35 ms (about 32 fps).
- The GPU blit (from hand to done) is 3.9 ms. In v52 it was 4.4 to 5.9 ms.
- All flips were latched.

## Next
- Raise the prime core (dom2) as well.
- Raise while watching temperature: according to the buntOS record, setting all cores to maximum reaches 93 degrees in 5 seconds.
- Touch DRAM (DVFSRC) after seeing how well the CPU increase works.
