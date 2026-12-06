# v36c run 1 results (2026-12-02 09:48 -> back to Android at 09:59)

## What was run
- Image: `loader-payload-boot_a-full-v36c.bin` (sha256 `953a9e2a…`). The kernel and menu are built the same way as v36b; only the default entry was changed to `s4`.
- Contents of `s4`: `o` (CPU-rendered UI; no touch and no Mali) plus `cpus=4` (4 A510 cores, MPIDR 0x000-0x300), IPI via SPI, and diagnostics.
- Ending: **ran until the 600 s STOP**. Returned to Android via PSCI. No panic.
- A person touched the device along the way, but touch had no effect. This is expected since `s4` has no touch arguments.
- The lock screen and wallpaper were shown. The missing corners are believed to be the iPad's rounded-corner rendering shown as is.

## Result: **4 cores ran**
- cpu1, cpu2 and cpu3 all returned SUCCESS from CPU_ON and reached step 7 (running). The MPIDRs read were 0x81000100, 0x81000200, 0x81000300.
- `all 4 CPUs online: processor_avail_count=4 ArmCpu running=4 t=2s`
- IPI:
  - At 10 s: 419 sent, 421 received.
  - At 614 s: total sent is about 380,000.
- All 4 cores entered WFI (idle 12-99 % at 30 s).
- A lock was added to `spiIpiConfigure`, so there is no contention problem when the 4 cores configure at the same time.

## Next
- `m4`: run `m2` (GPU compositing and touch) with `cpus=4`.
- 8 cores: needs kernel changes to support the P-core cluster.
