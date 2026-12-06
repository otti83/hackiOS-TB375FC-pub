# v35b run 1 results (2026-12-02 04:02 -> back to Android at 04:09)

- Image: `loader-payload-boot_a-full-v35b.bin` (sha256 `06737d7a…`). xnu-hakios is `8bf8712`, device repo `e37d4a5`.
- Entry: `s` (`o` plus `cpus=2 sheng-smp=1 armcpu-self-ipi=1` and diagnostics; no GPU, no touch). reviewer SIGN-OFF.
- Ending: stopped at the same place as v35, STOP after a 150 s stall. Back to Android via PSCI.

## What was learned (`run-records.txt` lines 975-1109)
- **It stopped at the same place even with the GPU removed**. Overlap with the GPU is not the cause.
- K-gic pulse-start (before ArmCpu touches the GIC):
  - GICD is at pa 0xc400000, CTLR 0x10.
  - GICR0 is at pa 0xc440000, WAKER 0.
  - SGI frame: IGROUPR0 0x0, ISENABLER0 0x0, ISPENDR0 0x08000000 (INTID 27, the virtual timer is pending).
  - ICC: PMR 0xf0, IGRPEN1 0, SRE 0x7.
- K-irq (t=1033 ms, printed only once):
  - `irqs 1 pulses 0`, cpu1 still at step 1, CPU_ON not yet issued.
  - K-irq2: `timer0 0 ipi_taken 0 drain_most 0 last_id 1023` (only spurious could be read), phase 0.
- K-gic irq (after ArmCpu's enableGic):
  - GICD CTLR 0x12。
  - ISENABLER0 0x800dfff、ISPENDR0 0x08000000。
  - **IGROUPR0 0x0**。
  - ICC: IGRPEN1 1, RPR 0xff, **HPPIR1 0x1b** (timer 27 pending at the highest priority).
- After that no IRQ ever arrived, and with no K-irq lines it stalled at 150 s.
- **This is not an interrupt storm. On the contrary, interrupts have stopped arriving**.

## Interpretation (likely)
- The SGI and PPI group (GICR's IGROUPR0) is still 0. It is configured as Group 0 (treated as FIQ) or as the secure side.
- ArmCpu sets IGRPEN1 and tries to receive as Group 1, but the virtual timer (INTID 27) is not being delivered to the CPU as Group 1. ArmCpu reads only spurious (1023) from IAR1, and the timer interrupt stops.
- As a result the boot CPU's scheduler timer stopped and threads could not run. The second core is irrelevant.
- For reference: Linux's GICv3 driver writes `GICR_IGROUPR0 = ~0` (everything Group 1NS) for each core.

## Next
Compare ArmCpu's GIC initialization (group setup) with Linux and other UniXNU boards, and fix it in v35c.
