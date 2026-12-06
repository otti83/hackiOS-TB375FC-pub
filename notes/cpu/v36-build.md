# v36 build record (GPU compositing on 2 cores: entry `m2`)

2026-12-02. The real device was not touched. Nothing was pushed. Premise: `logs/stage2b-v35i-run1` (v35i `s`).
**Do not try this on the real device until the review is finished.**

## 1. Result of v35i run 1 (`s`)
- Stable for 600 s, returned via PSCI. No panic.
- cpu1 was running at t=2 s. The IPI setup via SPI had cfg 0x8006 on both cores (group 1, enable, priority 0x80), routing 0x0/0x100.
- By 540 s, 191,816 IPIs were sent and 191,725 received. Both cores enter WFI (idle about 66-68 %). cntvct-cntpct is -10/-6 ticks.
- K-sgi: SGI 0 only becomes pending in the GICR and does not appear at the CPU interface within 1 ms. -> **On this board, use IPI via SPI.**

## 2. What changed
| File | Content |
|---|---|
| `scripts/v36-menu.sh` (new) | **Default `m2`** = v34's `m` (GPU compositing: launchd, touch, synthetic swipe, K-fb, `mali=8 mali-metal=1 sheng-gpu-addon=1 … hgpu-mhz=502`, stall 150) with `cpus=1` changed to `cpus=2` and `sheng-smp=1 armcpu-self-ipi=1 armcpu-spi-ipi=1 armcpu-spi-ipi-base=984 hakios-smp=1` added (**960 B**, limit 1000; no arguments were removed). `hakios-irqsample` is not added (no K-irq/K-irqx/K-pulse lines and no self-SGI test). With `hakios-smp=1`, what remains is K-smp, the `smp:` line every 10 s, K-ipi/K-gicr (the first 3 times, every 10th time, when cpu1 reaches step 7, and when the IPI SPI base is decided), and K-gic (at the start of the diagnostics). **New `s4`** = v35i's `s` with `cpus=4` (4 A510s with MPIDR 0x000-0x300, E cluster only). `m`, `s`, and the other entries are byte-for-byte identical to v35i |
| `patches/gen36.py` (new) -> `hakios-ramoops-console.patch` | The self-SGI test (K-sgi) runs only with `hakios-irqsample=1` (since v35h it ran with `hakios-smp=1`). It does not run in `m2`. v35i's `s` (with irqsample) is as before |
| `patches/armcpu/make-armcpu-v36.py` (new, applied to the v35i copy) -> `drivers/ArmCpu/ArmCpu.cpp`, `armcpu-v36.diff` (121-line diff from UniXNU) | **Fixed the race in `spiIpiConfigure`**: each core calls it from its own `initCPU` and does read-modify-write of GICD_IGROUPR (1 word per 32 INTIDs) and GICD_ICFGR (1 word per 16 INTIDs). INTIDs 984-991 fall in the same IGROUPR word and two ICFGR words, so with `cpus=4`, if cores 2 and 3 start up at the same time they can erase each other's bits. -> The whole configuration is now enclosed by one spinlock (a test-and-set word; interrupts are off while holding it). The priority is now written only to that SPI's byte, instead of the whole IPRIORITYR word (which also overwrote the 3 neighboring SPIs) |

## 3. Deliverables (§5)


## 4. What to look at in the run (`m2`)
- Compare with v34's `m`: st (encode and send) and ctc (from commit to completion) in the `mali: user:` lines. In v34, st was 50-1260 ms and ctc 100-400 ms.
- `K-smp: all 2 CPUs online`, the IPI sends and receives in the `smp:` lines, and wfi/idle on both cores.
- Time to the home screen, K-fb thumbnails, and the GPU OPP trajectory (should be the same as v34).
- The 600 s STOP and PSCI.
- Then `s4` (4 cores). 8 cores need a P cluster (MAX_CPU_CLUSTERS 2).

## 6. What to look at in review
1. The lock in the ArmCpu copy: a test-and-set taken with interrupts off. It waits only while another core is in `spiIpiConfigure` (a few dozen MMIO accesses). Writing IPRIORITYR by byte (allowed in GICv3).
2. The `m2` arguments (960 B) and the lighter diagnostics (K-sgi moved to `hakios-irqsample`).
3. `s4`: K-gicr does not read the GICR frames of cores 2 and 3 (only 2 frames are mapped). The cfg display of K-ipi is also only for cpu0/1.

## 5. Deliverable values
| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v36.bin` (also copied to `artifacts/images/`)  sha256 **`2a684a1885ef35054640d0597f9777b989abb9f59198220273c2e206396a2993`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v36.img`  sha256 `6ea2b916ae7bccaa0cb897ec3c4e94beeb73093085a862f88af2529508539cb4` |
| verify_candidate | **ALL PASSED (72 items)**. Kernel field after inflation **53,290,480 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v36/payload.img`  sha256 `b8a9be3e0127abfc6b72d131504a22e7193a93459f7903797fa08fd5908b50f8` (2,658,304 B free, passed the 95 % check). Kernel inside `2c74ac60…`. `m2` 960 B, `s4` 861 B. The 16 entries of v35i have byte-for-byte identical arguments (confirmed with mk-v36.sh) |
| Kernel | `stage2-out/kernel-v36/kernel.macho`  sha256 `b64bcb218362507469e743e6840001559c7a8f61440dd3f7a0bb457af5880a9c` (the board's ArmCpu, `gSpiIpiCfgLock` confirmed) |
| Loader/FD | Unchanged |
| Commits | device-tb375fc-17 **`e6f8ddd`**, xnu-hakios `hakios/v36-smp` `8a22727` |

Scripts: `stage2-out/v36-gen.sh`, `/root/stage2/v36-kbuild.sh` (`155-kernel-v36.log`, `--local-module driver:ArmCpu`), `stage2-out/payload-v36/mk-v36.sh` (`155d-payload-v36.log`), `stage2b-out/fd/sources/102-candidate-v36.sh`.
