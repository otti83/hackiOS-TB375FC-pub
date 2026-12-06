# v44t run 1 results (2026-12-02 16:01 -> back to Android at 16:07, 300 s)

## Configuration that was run
- Image: `loader-payload-boot_a-full-v44t.bin` (sha256 `e5d5e539…`). The v44 kernel with the default set to `m8t`.
  - `m8t` is `m8g` plus `htspin=1`. While waiting for touch SPI completion, it stops using `IODelay(1)` and keeps reading the status.
  - reviewer verdict: SIGN-OFF (the reviewer is at its usage limit).
- Ending: STOP at 300 s, then back to Android via PSCI. 8 CPUs online, no panic.

## Results
**c4 timer interrupts dropped to 1/60. The cause is confirmed to be the repeated touch `IODelay(1)`.**

| Point | c4 timer irq | of which within 100 µs |
|---|---|---|
| v42, shot 0 (t≈230 s) | 3,686,121 | 3,591,284 |
| v44t, shot 0 (t≈230 s) | **60,681** | 1,005 |

- On c4, waits that ended by timer: 18,711, of which 9,478 were due to delay.
- c5 also dropped to 52,559 (v42: 590,074).
- The average from GPU compositing commit to completion is 31.8 ms (n=63), unchanged.

**Side effect: touch SPI errors increased**

| Item | v44t | v42 |
|---|---|---|
| spi-err | 4,935 | 237 |
| recovered | 3,443 | — |
| failed | 746 | — |
| dropped | 1,615 | — |

- Reading the status without a pause seems to make transfers fail more easily.
- 27 touch frames arrived, but dropped frames increased.

## Next
Find a touch wait method that satisfies both. Candidates are one of the following.
- Leave a 1-2 us gap between reads (a short spin that does not use the timer).
- Use the completion interrupt.
- Spin for the first few tens of us, then switch to IODelay.
