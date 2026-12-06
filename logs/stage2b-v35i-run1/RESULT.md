# v35i run 1 results (2026-12-02 07:09 -> back to Android at 07:21)

- Image: `loader-payload-boot_a-full-v35i.bin` (sha256 `302f3982…`). xnu-hakios is `3d1a3f9`, device repo `54f212b`.
- Entry: `s`. `o` plus `cpus=2`, SMP, SPI-based IPI (INTID 984/985), and diagnostics. reviewer SIGN-OFF.
- Ending: **ran stably until the 600 s STOP**. Back to Android via PSCI. No panic.

## Result: **2-core SMP works with IPI**
- cpu1 is running at t=2 s. `all 2 CPUs online`, processor_avail_count=2.
- **IPIs are delivered**:
  - The SPI-based IPI configuration is cfg 0x8006 on both cores (group 1, enable). Routing is cpu0 0x0, cpu1 0x100.
  - IPI send/receive counts are as follows.

    | Time | Sent | Received |
    |---|---|---|
    | 10 s | 311 | 313 |
    | 540 s | 191816 | 191725 |

  - Both cores received their first IPI.
- **Both cores enter WFI when idle**:
  - At 10 s: c0 wfi=2337 (idle 45 %), c1 wfi=351 (idle 78 %).
  - At 550 s: c0 wfi=56399 (66 %), c1 wfi=40187 (68 %).
- Both cores are at EL1, and the difference between cntvct and cntpct is -10 and -6 ticks (almost no skew).
- K-sgi (SGI 0 self-test): on both cores "only pends in GICR, and does not become visible at the CPU interface within 1 ms". SGI 1-15: 0 times.
  - The normal SGI path has a large delay or is being preempted. The SPI-based IPI is the correct workaround.

## Next
1. **Run GPU compositing (`m`) with 2 cores + SPI IPI**, and compare the perceived speed (frame st and ctc) with v34.
2. Before going to 4 cores, fix the race in `spiIpiConfigure`'s read-modify-write of IGROUPR/ICFGR.
3. To get to 8 cores, support the P-core cluster (MAX_CPU_CLUSTERS 2).
