# Result of v35d run 1 (2026-12-02 05:05 → back to Android at 05:12)

## What was run
- The image is `loader-payload-boot_a-full-v35d.bin` (sha256 `2c6bbc1a…`).
- The kernel and menu are built the same way as v35c. Only the default entry was changed, to `sk`.
- The content of `sk` is just `o` plus `hakios-smp=1 hakios-irqsample=1`. It uses `cpus=1` and does not pass the ArmCpu SMP arguments (`sheng-smp`, `armcpu-self-ipi`).
- It ended the same way as v35c. At 150 s the stall STOP fired, and it returned to Android via PSCI.

## Log contents
- **It stalled even without the ArmCpu SMP arguments**. The self-directed SGI was not the cause.
- The first IRQ occurred only once. `tmr 1/0`, CNTV_CTL was 0x1, and cval−vct was 29,614,518,510.
- The pulse values were `irqs 1 fiqs 0`, and cval−vct was 68,983,601,522. These are nearly the same as v35c.

## What we know so far
- The stall behavior was the same across these three:
  - The v35-series kernels (gen35, gen35b, gen35c).
  - The boot arguments `o` and `hakios-smp=1 hakios-irqsample=1`.
  - The stall settings being 150 and `sheng-lite=2`.
- In the next v35e, we will keep the v35c kernel and run it with `u`, which has the same arguments as v34. This will separate whether the kernel itself or the arguments are responsible.
