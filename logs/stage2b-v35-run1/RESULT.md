# v35 run 1 results (2026-12-02 03:05 -> back to Android at 03:16)

- Image: `loader-payload-boot_a-full-v35.bin` (sha256 `64a130f4…`). xnu-hakios is `69cb06e`, device repository `939b9b4`.
- Entry: `s` (`m` plus `cpus=2 sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1`). Reviewer SIGN-OFF.
- Ending: **stall (log silent for 150 s)**. Recorded as "the kernel was still scheduling"; returned to Android via PSCI SYSTEM_RESET. adb and root are intact.

## Log (`run-records.txt` lines 1080-1113)
- mali_start (level 8) began in the middle of bsd_autoconf. GPUEB INIT and POWER_CONTROL(on) both succeeded.
- `K-smp: topology cpus=2 clusters=1 avail=1 sheng-smp=1 conduit=none-yet boot mpidr=0x81000000`
- Output got as far as `K-gpu: cmd 1 reply` (the first query of the OPP table).
- `K-smp: boot GIC IGROUPR0=0x0 ISENABLER0=0x800dfff GICD_CTLR=0x0 GICD_TYPER=0x0 IGRPMODR0=0x0 PMR=0x0`
  - GICD_CTLR and GICD_TYPER are 0. Either the distributor could not be read, or it was read from the wrong place.
- `K-smp: cpu1 step 1 (nub started) mpidr 0x100 CPU_ON rc 0 (not issued) … t=1s`
- **The log stopped here.**
  - The GPU OPP processing (rest of the table, ACTIVE, COMMIT) and the once-per-second K-smp lines did not appear.
  - The pulse was running, and it STOPped on stall after 150 s.
- CPU_ON was not issued (not issued). cpu1 did not start.

## Interpretation (unconfirmed)
- Something stopped on the boot CPU side before ArmCpu issued CPU_ON. The stalled item is one of:
  - the thread running the GPU power processing
  - the log output path (the once-per-second K-smp lines also stopped, so a blockage on the output side is suspected)
- Candidates:
  - contention on the `hk_out_enter` lock or the framebuffer (`hk_lock`)
  - a change to the GIC configuration
  - ArmCpu startup and GPU power processing running at the same time

## Next
Investigate the cause and build v35b (suspect the log path, verify how the GIC is read, check the ordering against the GPU processing).
