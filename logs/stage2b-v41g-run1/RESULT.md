# v41g run 1 result (2026-12-02 13:50 → returned to Android at 14:01)

- Image: `loader-payload-boot_a-full-v41g.bin` (sha256 `f01c5847…`). It uses the v41 kernel (ArmCpu A to D fixed) with the default set to `m8g`. `m8g` does GPU compositing on 8 cores and uses real SGIs for IPIs.
- Reviewer verdict: the ArmCpu fixes and the m8g encoding are correct. Small CHANGES REQUIRED remain.
- Ending: ran until the 600 s STOP, then returned to Android via PSCI. No panic.

## Result: **IPIs are now delivered with real SGIs**
- `spi-base 0`: the SPI workaround is not used. The last SGI1R values written were 0x40001 and 0x50001 (Aff1=4/5, TargetList bit0).
- `first IPI taken` appeared on all 8 cores (SGI 0 count was 1 to 22).
- At 600 s, IPIs sent were 1,298,699 and received 1,287,807 (about 99 %).
- All cores enter WFI (idle 66 to 95 %). ring-steals is 0 (effect of the lock fix in v41).
- GPU compositing: 33.4 ms on average from commit to completion (n=78). Same as v40 (SPI IPI).
- Point of concern: c4 timer interrupts are 13,649,816, an order of magnitude more than the other cores (7 thousand to 920 thousand). Idle is 66 %. The cause is not yet known.

## Meaning
- The "SGI does not reach the CPU" problem since v35 was because the inline asm in ArmCpu dropped the instructions after `;`. `signalCPU` never wrote the SGI at all. GenieZone was not intercepting it.
- The same bug exists in the ArmCpu of UniXNU itself. Consider reporting it upstream (this would be an external post, so the user's decision is needed).

## Next
- v42: speed up the screen copy (m8f). Decide whether IPIs are sent with SGI or SPI (both work).
- Investigate the high c4 timer interrupt count.
