# v35e run 1 result (2026-12-02 05:14 -> back to Android at 05:21)

- Image: `loader-payload-boot_a-full-v35e.bin` (sha256 `ea36b96f…`). The v35c kernel combined with a payload whose default is `u` (arguments identical to v34).
- Ending: **stall (45 s) at t≈130 s**. Returned to Android via PSCI.

## Log
- The timer ran. IRQs came about 40k–120k times per 10 s. launchd exec'd 238 processes and got as far as PosterBoard.
- The last line is `text-fixup: dyld_shared_cache…` around t=120 s. After that 45 s of silence led to the stall.
- **The WFI count has not increased since t=40 s** (stuck at 31721, idle is 0 %). Meanwhile IRQs keep increasing.
  - In v34 run 1 (same line format), WFI increased every 10 s (23248, 25477, 28379).
  - So with the v35-series kernels, idle stops entering WFI partway through.

## Summary of the v35 series
| Run | Entry | Result |
|---|---|---|
| v35 | s (m + cpus=2 + SMP) | stopped after about 1 s (in the middle of GPU OPP handling) |
| v35b | s (o + cpus=2 + SMP + diagnostics) | stopped after about 1 s |
| v35c | si (o + cpus=1 + self-SGI + diagnostics) | stopped after about 1 s. The timer CVAL ended up billions of ticks ahead |
| v35d | sk (o + cpus=1 + diagnostics only) | same |
| v35e | u (same arguments as v34) | stall at t≈130 s. WFI stopped at t=40 s |

- **There is a regression in the v35-series kernels (gen35 and later) themselves.** With the v34 kernel (`7ede811`), `u` and `m` ran for 600 s.
- Suspects are our own gen35 changes:
  - per-core idle accounting (the WFI check in hakios-idle)
  - the `hk_out` lock (interrupt-disabled section)
  - changes to the pulse and exit holds
  - with the diagnostic arguments (`hakios-smp=1`, `hakios-irqsample=1`) the timer is set far in the future right after the first IRQ
