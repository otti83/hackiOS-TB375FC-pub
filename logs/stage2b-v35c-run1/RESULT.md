# Result of v35c run 1 (2026-12-02 04:56 → back to Android at 05:03)

- Image: `loader-payload-boot_a-full-v35c.bin` (sha256 `f3df0c8d…`). xnu-hakios is `08df9d5`, the device repo is `f74a13c`.
- Entry: `si`. This is `o` plus `cpus=1 armcpu-self-ipi=1` and diagnostics; the second core is not used.
- reviewer SIGN-OFF.
- How it ended: **it stopped the same way as v35 and v35b**. At 150 s the stall STOP fired, and it returned to Android via PSCI.

## Log (`run-records.txt` lines 978 to 1113)
- **It stalled even with a single CPU**. The second core is not the cause.
- The first IRQ (t=1032 ms) occurred only once.
  - K-irqx values: `tmr 1/0` (ArmCpu handled the timer once), `drain 1`, RPR 0xff, HPPIR1 0x3ff.
  - Nothing pending and nothing in service (PEND 0, ACT 0).
  - **CNTV_CTL 0x1 (enabled, not masked), cval−vct = 31,328,309,386**.
- The later pulse lines (thread context):
  - K-gic pulse: ISPENDR0 0, ISACTIVER0 0, IGRPEN1 1, PMR 0xf0, RPR 0xff, HPPIR1 0x3ff. Nothing is pending on the GIC side and nothing is blocked.
  - K-pulse: `irqs 1 fiqs 0 tmr0 1`, CNTV_CTL 0x1, **cval−vct = 68,983,683,454** (the difference is growing).
- FIQ is 0. The theory that interrupts arrive as FIQ is ruled out.
- `K-smp: topology cpus=1 … sheng-smp=0` (no SMP arguments).

## Interpretation
- The GIC is normal. What stalled is that **the next deadline (CVAL) of the virtual timer was set several billion counts ahead**, so the timer interrupt never arrives again.
  - At 13 MHz that is about 2400 s ahead; even at 26 MHz it is about 1200 s ahead.
  - Because cval−vct is growing, CVAL may be getting rewritten to something "even further ahead".
- Candidates:
  - The deadline is computed from the physical counter (CNTPCT) but written to the virtual timer (CNTV_CVAL). It ends up that much farther away, by the offset from the virtual counter (CNTVOFF).
  - Or the path changed by `armcpu-self-ipi=1` (the timer source) has an effect.
- The `sk` to be run next (no `armcpu-self-ipi`, `cpus=1`, diagnostics only) will separate out whether this argument is responsible.
