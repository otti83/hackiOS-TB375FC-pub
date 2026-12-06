# Stage 2 v11w: an idle on the boot CPU (WFI) with cpus=1 (payload only)

## Details

**Why the CPU has been spinning at 100% until now ([V]: confirmed in the source)**
- XNU's `cpu_idle()` (osfmk/arm64/cpu.c:501-508) returns without doing WFI in either of these cases (`idle_disallowed`):
  - `idle_enable` is false. This happens only when the `jtag` boot argument is given, and it is true in HakiOS (cpu.c:1170-1182).
  - `SIGPdisabled` is set in the boot CPU's `cpu_signal`.
- `SIGPdisabled` is set when the CPU is created (cpu.c:830). It is cleared only when that CPU receives its first IPI (`cpu_signal_handler_internal` in osfmk/arm/cpu_common.c:595-599).
- Normally `PE_cpu_machine_init` sends an IPI to itself, and that clears the flag (AppleARMSMP.cpp:296-301). This self-IPI is enabled by ArmCpu's `armcpu-self-ipi=1`, but it is disabled by default. So with `cpus=1` no IPI ever arrives.
- As a result `SIGPdisabled` stays set, and `cpu_idle` returns before the WFI every time and keeps spinning. `wfi=0` or `wfi=1` has no effect on this.

**Change (effective only with `hakios-idle=1` and `cpus=1`)**
- `cpu_idle` proceeds to WFI even when `SIGPdisabled` is set (`hakios_idle_uniproc()`).
  - With one CPU, no other CPU can wake it with an IPI. The timer interrupt wakes it.
  - XNU's rtclock has already set the next timer deadline. WFI returns if an interrupt is pending, even when interrupts are masked in DAIF.
  - After the return, processing goes through XNU's normal path (`cpu_idle_exit` → `Idle_load_context`).
- Disabling through `idle_enable` (jtag) still works as before.
- Without `hakios-idle=1`, behavior is the same as v11.

**Diagnostic output**
- Just before WFI (existing since v8): print "FIRST WFI now" only the first time, and count WFI executions.
- Just after WFI (newly added): sum up the time spent inside WFI. The first time, `K-idle: first WFI returned after <µs> us` is written to the ring and the screen.
- Status line: prints `wfi=<count> idle=<n>%`.
- Ring: every 10 seconds writes `idle: wfi=… idle=…% irq=… pulse=…`.

**Menu**
- `w` (default): adds `wfi=1 hakios-idle=1`. Everything else is the same as v11 (STOP at 60 s, photo-stop at 15 s, return via PSCI, watchdog 0x7D).
- `n`: same as v11 (no idle).

**Risks [I]**
- **Doing WFI on the last core may let the hardware power down the cluster or MCUSYS** (MCUPM/CPC; ATF configures this for Linux cpuidle). If power is cut, waking goes through ATF's warm-boot path, but XNU has not registered a return address for it. In that case the core does not come back.
  - In Android's cpuidle, WFI (state0) is used more than 20,000 times as a state without power-down. CPC normally cuts power only when asked through PSCI CPU_SUSPEND.
- **How it looks if it does not return**: the once-per-second work (pulse) stops, and so does the watchdog kick. The watchdog set to 31 seconds (0x7D) in K1 expires and returns to Android via AEE (demonstrated in v11b). The ring ends at the last marker.
- **SPM (low-power control) may stop TOPRGU**: MediaTek's SPM can stop the watchdog during system suspend. However, what happens here is only a core WFI, not a system suspend. If it stops anyway, the power must be cut manually. USB can stay plugged in. Since the watchdog was set to 0x7D, USB has no effect.
- **Screen**: the display should continue even during WFI. The display DMA is independent of the CPU.

**What to look at in the log**
- After `FIRST WFI now`:
  - `K-idle: first WFI returned` is not shown: it did not return from the first WFI. It should have been recovered by the watchdog, and the boot reason is Watchdog.
  - It is shown: WFI works. Check the idle rate (%) in the `idle:` lines, how irq grows, and that heartbeat, STOP and PSCI are normal.
- Expected value: the idle rate is 90% or more (the heartbeat is every 10 seconds and almost nothing else is running).

## Summary
- **Root cause [V]:**
  - `cpu_idle()` (osfmk/arm64/cpu.c:501-508) bails out before WFI while the boot CPU's `cpu_signal` has `SIGPdisabled`.
  - That flag is set at cpu_data init (cpu.c:830). Only the first IPI the CPU takes clears it (cpu_common.c:595-599).
  - `PE_cpu_machine_init` sends a self-IPI for that (AppleARMSMP.cpp:296-301), but with cpus=1 and ArmCpu's `armcpu-self-ipi` off, no IPI ever arrives. `idle_enable` is TRUE (only `jtag` clears it).
- **Change:** `hakios-idle=1` with `cpus=1` makes cpu_idle ignore SIGPdisabled via `hakios_idle_uniproc()`.
  - One CPU needs no IPI: the rtclock deadline is already armed, and WFI wakes on the pending timer IRQ.
  - Diagnostics: `hakios_after_wfi()` counts the time spent in WFI, marks the first return (`K-idle: first WFI returned`), and drives the status `idle=<n>%` and a ring `idle:` line every 10 s.
- **Menu:** w is the default (`wfi=1 hakios-idle=1`); n is the v11 normal entry.
- **Risks:** see the Risks section above. The key one is the MCUPM/CPC powering the last core down on WFI; then the 0x7D watchdog returns the board. A remaining unknown is whether the SPM stops TOPRGU in that state.

## Build and tests (2026-11-30)

**Sources**
- `patches/gen11w.py` edits `make-hakios-ramoops-console.py`; the v11 generator and patch are kept as `.v11.*.bak`. The output is `patches/xnu/hakios-ramoops-console.patch`: 10 files, +1330/−15.
- The menu script is `scripts/v11w-menu.sh`, and the payload script is `stage2-out/payload-v11w/mk-v11w.sh`. The payload script applies the K-entry crumb.
- The candidate script is `stage2b-out/fd/sources/74-candidate-v11w.sh`.

**Hashes**

| File | SHA-256 |
| --- | --- |
| `stage2b-out\loader-payload-boot_a-full-v11w.bin` | `f367ad93aafc7ed1983f92ffcf40e58b1c723d18c26c905a40431ffc17fd562b` |
| `stage2-out\payload-v11w\payload.img` | `4310375acb887f3939f16ae193d65bf167f5fc91d605c6d010dd551914afdd15` |
| payload kernel (with the crumb) | `b4ea0278d1d9d122fede57a1826cc8d4bcf848eaec034dfcaa6e5e3f24e3d0a0` |
| `stage2-out\kernel-v11w\kernel.macho` | `d56ddfa40a3ebf883983a239e17c05a50996de742b28ea5c015aa7c6e862ec41` |
| FD (unchanged) | `5a4e077a…` |
| loader (unchanged) | `a9f7e4cd…` |

**Payload contents compared with v11**
- `kernel.macho` and `unixnu.toml` differ, as intended.
- The ADT differs only in the per-build random seed.
- The trust cache and the scratch data are the same.

**Tests**
- **Static checks:** `wdt_exit_test` ALL PASSED. This covers K1 0x7D, K81, BACK, OFF, SMC, PULSE, MARK, PARK, DB and KENTRY.
- **`wdt_sequence_test`:** OK. **`verify_candidate`:** ALL PASSED, and the inflated size is 42,514,736 B.
- **QEMU, entry w** (EL2 shim, STOP=40, HOLD=5):
  - `FIRST WFI now` came at k3=2 s, and `K-idle: first WFI returned after 4413 us`.
  - The `idle:` lines showed wfi=494→2210 and idle=95–96 %, with the IRQs rising.
  - launchd pid 1 ran and printed heartbeats. Then STOP, then PSCI, and QEMU reset at +59 s.
- **QEMU, entry n:** the same as v11 (no WFI), STOP, then PSCI, and QEMU reset at +59 s.
- **Logs:** `stage2-out/logs/v11w/`.
- **What QEMU cannot show:** the MT6897 MCUPM/CPC, the SPM and the TOPRGU. The device run decides those.
