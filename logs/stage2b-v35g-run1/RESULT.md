# v35g run 1 result (2026-12-02 06:01 → returned to Android at 06:13)

- Image: `loader-payload-boot_a-full-v35g.bin` (sha256 `83e2cd17…`). xnu-hakios is `682bf54`, device repo is `abbf648`.
- Entry: `s`. It is `o` plus `cpus=2 sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1 hakios-irqsample=1 hakios-diag-delay=0`. Reviewer SIGN-OFF.
- Ending: **ran until the 600 s STOP**, then returned to Android via PSCI. The false stall detection is fixed.

## Result: **the second CPU started (first SMP)**
- `K-smp: cpu1 step 7 (running) mpidr 0x100 CPU_ON rc 0 (SUCCESS) seen mpidr 0x81000100 … t=2s`
- `K-smp: all 2 CPUs online: scheduler processor_avail_count=2 ArmCpu running=2 t=2s`
- cpu1 receives its own timer interrupts.
  - The c1 timer fires about 1000 to 2000 times every 10 s.
  - The scheduler uses both cores.
  - 545 execs in 600 s.
- **IPIs (SGI) are not delivered**: `ipi sent=2 taken=0`, `sgi=0` on both cores.
  - Because of this SIGPdisabled does not clear and neither core enters WFI (`wfi=0`, idle is 0 %).
  - All K-irqx interrupts show `last_id 1023` (spurious).
- No panic or hang. ring-steals was 6.

## Next
1. Fix SGI (IPI) delivery. Check how ICC_SGI1R_EL1 is written (Aff1, TargetList, IRM), SGI enabling in GICR, and how GenieZone handles it.
2. Once IPIs arrive, add cpus=2 to `m` (GPU compositing) and check perceived speed. After that move on to 4 cores and 8 cores.
