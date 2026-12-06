# v42 run 1 result (2026-12-02 14:50 -> back to Android at 15:02)

## What was run
- Image: `loader-payload-boot_a-full-v42.bin` rev 2 (sha256 `5f80308d…`)
- Default entry: `m8g` (8 cores, IPI via SGI, GPU compositing)
- Review: the reviewer approved a single run of `m8g`. `m8f` (fast copy) was not approved.
- Ending: ran up to the 600 s STOP and returned to Android via PSCI. 8 CPUs online, no panic.

## K-tmr (per-core timer interrupts)
Values are from shot 8 (t≈540 s).

| Core | Interrupts | Within 100 µs | spurious | Missed deadlines | Interrupted thread |
|---|---|---|---|---|---|
| c0–c3 | 6–8 thousand | 18–76 | 0 | 0 | — |
| **c4** | **10,520,316** | **10,273,938 (about 98 %)** | 11 | 0 | **pid 0, tid 198** |
| c5 | 871,393 | 711,742 | 13 | 0 | pid 0, tid 200 |
| c6 | 168,878 | 111,951 | — | — | (line is cut off) |

- There are almost no missed deadlines and no spurious interrupts. This is neither a timer storm nor an interrupt bug.
- **A kernel thread (tid 198) keeps arming short timers of under 100 µs on c4.** On c5, tid 200 does the same. Both are threads of kernel_task.
- Candidates are our own drivers that wait by polling:
  - the touch SPI thread
  - GPU power or timer waits
  - the `mali-oom` thread_call
  - the display helper
- The next version will record the tid names and continuation functions to identify them.
- The K-tmr line was too long and got cut off (`K-dis` follows and is mixed in). One line needs to be made shorter.

## Next
- v43: identify tid 198 and 200, split the K-tmr line, and address the reviewer's remarks for `m8f` (screen hand-over, confirming that the helper stops, negative cases for the audit).
