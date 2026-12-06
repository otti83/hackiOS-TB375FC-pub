# v35 build record (first multicore: entry `s` = `cpus=2`, `s4` = `cpus=4`)

2026-12-02. Not touched on the device. Not pushed. Plan and survey are in [smp-plan.md](smp-plan.md).
**Do not try it on the device until the reviewer's review is finished** (it includes a kernel change on the boot path).

## 1. What changed

| File | Contents | Kind |
|---|---|---|
| `scripts/v35-menu.sh` (new, device repo) | The new default `s` = `m` with `cpus=1` changed to `cpus=2` and `sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1` added (919 B). `s4` is `cpus=4` (919 B). `m` and the other 8 entries are byte-identical to v34. `DEFAULT=m` restores the v34 default. `NCPU=3` etc. changes the core count of `s` (2 to 4 only) | Config |
| `patches/gen35.py` -> `patches/make-hakios-ramoops-console.py` -> `patches/xnu/hakios-ramoops-console.patch` | Makes our own diagnostic code (ring, pulse, idle) safe on multiple cores and records the SMP bring-up (§2 below) | Kernel (own) |

Outside the device repo: `/root/stage2/v35-kbuild.sh`, `stage2-out/v35-gen.sh`, `stage2-out/payload-v35/mk-v35.sh`, `stage2b-out/fd/sources/93-candidate-v35.sh`, `stage2-out/qemu/run-v35.sh` and `72-qemu-payload-smp.sh` (QEMU only), `71-qemu-xnu.sh` (added `QSMP=`; unchanged behaviour if unset), `docs/DRIVER_PROVENANCE.md` (3 lines), `artifacts/images/MANIFEST.md` (v35 row, review pending). xnu-hakios tree: branch `hakios/v35-smp` `2d676b8`.

**Unchanged**: ArmCpu (still UniXNU, unmodified), UniXNU itself, DT/ADT (8 cores, `/psci` smc, E/P already described since v1), board.toml, all drivers under package/, Mali, plugins, add-ons, trust bundle, loader (`a9f7e4cd…`), FD (v21 `ebc1608f…`), DarwinBoot, LK. **No FD or DarwinBoot change was needed.**

## 2. Kernel changes (gen35.py)
1. **Ring writer**: `hk_out_enter/hk_out_exit`.
   - Masks IRQ and FIQ on that core and takes the owner word (1 + core number) with a CAS.
   - A re-entry on the same core (an exception or panic in the middle of writing) is let through as is.
   - Other cores wait up to 2 ms, then write regardless (counted in `hk_out_steals`, shown as `ring-steals=` on the `smp:` line). Even if a core is stuck inside the ring, the STOP, panic and PSCI paths are not blocked.
   - `hakios_prz_putc`, `hakios_prz_puts`, `hakios_prz_flush`, `hakios_prz_flush_repeats` and the new `hakios_prz_write` use it.
   - `console_write` writes the whole chunk it received (one printf line) in one go with `hakios_prz_write`. The on-screen log (`hakios_scr_putc`) stays one byte at a time, outside the lock (drawing has its own trylock; if 2 cores write at the same time the screen lines can mix, but no out-of-range write happens).
   - With `cpus=1` there is no contention, so the only difference is that interrupts are masked while writing to the ring.
2. **WFI accounting per core**: `hk_core()` = Aff1 of MPIDR (Aff0 on QEMU virt). Per core we record the WFI count, time inside WFI, and the time, MPIDR, CurrentEL and `cntvct - cntpct` of the first idle. `idle=` is the average over cores that have entered idle (same value as v11w with 1 core). `hk_wfis` and `hk_irqs` are added atomically. `K-idle: first WFI returned` appears once overall (atomic exchange).
3. **Prevent a second exit**: `hk_pulse` returns doing nothing if `hk_frozen` (no recording, no kick, no re-arm). The core doing the exit holds with interrupts masked for 15 s and then issues PSCI SYSTEM_RESET itself. The backstop (hold + 10 s, 0x2200007D) is armed first (as before). With `cpus=1` no pulse runs during the hold, so behaviour is the same.
4. **`hakios-smp=1` diagnostics** (from the pulse; only reads ArmCpu's public variables):
   - First time only: `K-smp: topology cpus=N clusters=… avail=… sheng-smp=… conduit=smc|hvc boot mpidr=…`, and the boot CPU's GIC values (IGROUPR0, ISENABLER0, GICD_CTLR, **GICD_TYPER**, IGRPMODR0, PMR).
   - Per CPU, whenever a value changes: `K-smp: cpuI step S (name) mpidr … CPU_ON rc R (SUCCESS etc.) seen mpidr … fail F sgi N timer N t=…s`. On the first SGI: `K-smp: cpuI first IPI taken (…)`.
   - Once per core: `K-smp: coreC first idle: mpidr … ELn cntvct-cntpct …`.
   - When all are present: `K-smp: all N CPUs online: scheduler processor_avail_count=N ArmCpu running=N t=…s`. If they are not all present after 60 s, `K-smp: WARNING only k of N …` (does not stop).
   - Every 10 s: `smp: avail=… running=… ipi sent=… taken=… ring-steals=… pulse=…`, and 4 cores per line `smp: cC wfi=… idle=…% tmr=… sgi=…;`.

## 2b. Fixes after the reviewer's review (CHANGES REQUIRED against `2d676b8`/`df9ce0e`)
All are additions in `gen35.py` (line numbers refer to pe_init.c at `2d676b8`).
1. **Taking away the screen framebuffer** (1512-1520): `hakios_screen_yield` wrote `hk_fb = NULL` without a lock. If another CPU's `hk_fill`/`hk_text` (561-600) re-read `hk_fb` after checking it for NULL, it would write to a low address and panic (in v35 `hakios_scr_putc` runs on both CPUs outside the ring lock).
   -> `hk_fill`/`hk_text` read `hk_fb` only once into a local and use that. `hakios_screen_yield` takes `hk_lock` (waiting up to 50 ms) before writing NULL (it writes even if it cannot take it; this is safe because the drawing side reads only once).
2. **A second exit/panic from another CPU** (904-906, 1004-1007): the previous version treated one coming from another CPU as "nested" too and issued PSCI immediately. That lost the 15 s hold and the text of the first panic.
   -> Record the CPU running the exit and the panic (`hk_exit_core`, `hk_panic_core`). If a different CPU arrives, it writes one line, masks all of DAIF and spins there (`hk_park_other`; left to the first CPU and the TOPRGU backstop). It resets immediately only when it comes back to the same CPU (the exit or panic handling itself failed).
3. **SMP state at panic** (997 onward): with `hakios-smp=1`, `hakios_panic_finish` prints one read-only line per CPU (`K-smp: panic: cpuI step … CPU_ON rc … seen mpidr … fail … sgi … avail … panic core …`). Even a panic within 1 second of CPU_ON leaves the SMP state.
4. **`hk_out_enter`** (154-161): the core number was read before masking IRQ -> now read after `msr daifset`.

Documentation corrections: §5-2 (the pulse starts before K11, so `K-smp:` lines appear every second from during boot; startup.c:707), smp-plan.md §3.7 (`processor_start` with flags 0 does not wait; processor.c:1026).
`s` stays as is (`cpus=2`). `s4` stays in the menu but is not run this time.

## 3. Artifacts

| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v35.bin` (also copied to `artifacts/images/`)  sha256 **`64a130f4b3bfe64e6421a3577f7dc4103852d1ce6d327b59fa2b4903bb332b24`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v35.img`  sha256 `fa142aefa866d308688e3cafbfdf3f057aa95e8850639bc24edf48ff996ece22` (31,809,536 B) |
| verify_candidate | **ALL PASSED (72 items)** (`stage2b-out/verify_candidate-v35.txt`). Kernel field after unpacking **53,303,696 B** (limit 54,231,360, 927,664 B left) |
| payload | `stage2-out/payload-v35/payload.img`  sha256 `a85a38bb174fa7164bed118879af4dba4c9e3b81482e8dac4862aade144b8650`. Free space 2,714,624 B (passed the UniXNU 95 % check). Kernel inside `06237447…` (with the K-entry marker). Add-on `db6d3315…`, trust bundle byte-identical to v34. ADT: `cpu0` to `cpu7`, 8 `cluster-type`, `/psci` smc, `redistributor-stride` |
| Kernel | `stage2-out/kernel-v35/kernel.macho`  sha256 `91730167aa23b77ecde7a9a9b350031451730da62e253f116296091c7a792c55` (52,305,920 B). Strings such as `K-smp:` and `_hakios_prz_write` confirmed |
| Kernel patch | `hakios-ramoops-console.patch` sha256 `bcda777d…` (11 files) |
| Loader, FD | Unchanged (`a9f7e4cd…`, FD v21 `ebc1608f…`) |
| Commits | device-tb375fc-17 `df9ce0e` (first version, on top of v34 `7ede811`) -> **`939b9b4`** (fixes for the reviewer's 4 points). xnu-hakios `hakios/v35-smp` `2d676b8` -> **`69cb06e`**. All artifacts are from `939b9b4` |

Logs (UniXNU-Build): `/root/stage2/logs/148-kernel-v35.log`, `148d-payload-v35.log`, `stage2b-out/logs/93-candidate-v35.log`.

Arguments of `s`: `… cpus=2 … hakios-idle=1 … hgpu-mhz=502 sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1` (same STOP 600 s, stall 150 s, hold 15 s as `m`).

## 4. QEMU
- `stage2-out/qemu/run-v35.sh` was prepared: `s0` (`cpus=1` regression, EL2 shim, until it stops via PSCI) and `smp2` (`-smp 2`, MPIDR as Aff0 in the QEMU ADT, `/psci` as hvc, `cpus=2 sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1`).
- **Neither reached XNU.** They stop after drawing the UEFI UniXNU menu (after `menu: drawn`, it does not advance to the default entry even with timeout 5 or 1; with 0 it waits in `WaitForKey`). **This is before XNU, so it is unrelated to the v35 changes**, but the v35 kernel has not been verified on QEMU.
  - The last one to get through on QEMU was v23w (payload smaller than now, no GPU add-on). We have not investigated why the QEMU FD's timer wait stops with today's 63 MB payload (a harness problem, separate from the real device's FD).
- Hence host-side verification goes as far as the build (-Werror), strings, ADT, menu comparison and verify_candidate.

## 5. Expected log for the run (`s`, once only, after review)
1. `UNIXNU: boot: entry 's' (HakiOS v35 SMP 2 CPUs: …)`, K1 to K11 same as v34.
2. In IOKit, ArmCpu wakes cpu1. The pulse starts before K11 (`hakios_pulse_start`, startup.c:707), so `K-smp:` lines appear every second from partway through boot and the step advancing can be seen live (corrected after the reviewer's remark; the previous version said "it is before the pulse, so they all appear together in the first round").
3. `K-smp: topology cpus=2 clusters=1 avail=2 sheng-smp=1 conduit=smc boot mpidr=0x81000000` (presumed to have the MT bit), the GIC lines.
4. `K-smp: cpu0 step 0 …` (the boot CPU does not use ArmCpu's step, so it stays 0; sgi increases), `K-smp: cpu1 step 7 (running) mpidr 0x100 CPU_ON rc 0 (SUCCESS) seen mpidr 0x81000100 fail 0 sgi >=1 timer …`, `K-smp: cpu1 first IPI taken`.
5. `K-smp: core0 first idle: … EL1 cntvct-cntpct …`, `K-smp: core1 first idle: … EL1 …` (the offset should be the same).
6. `K-smp: all 2 CPUs online: scheduler processor_avail_count=2 …`。
7. After that the same as v34 (GPU OPP, Mali, home screen, K-fb). Whether st/ctc shrink from v34 (50-1260 ms / 100-400 ms).
8. STOP at 600 s, 15 s hold, PSCI SYSTEM_RESET back to Android.

Verdict and next steps: [smp-plan.md §4.2](smp-plan.md).

## 6. What to look at in the reviewer's review
1. **`hk_out_enter`**: CAS after masking IRQ/FIQ, same-core re-entry, the forced write after 2 ms (this creates a window where 2 cores write at once; the ring index is range-checked each time, so it should not write out of range), how DAIF is restored (`msr daif`). The time interrupts are masked inside `console_write` (one line of uncached writes, estimated at tens of µs).
2. **Split into `hakios_prz_putc_u`**: is it only a copy of the body of the original `hakios_prz_putc` (the `\r` and `hakios_prz_hdr == NULL` checks were moved to the caller)?
3. **Early return of `hk_pulse` on `hk_frozen`**: even if the exit does not return during the hold (that core stops), the backstop (hold + 10 s) resets. And the pulse is not re-armed after that.
4. **Issuing PSCI SYSTEM_RESET while other cores are still running** (is it OK with MediaTek's ATF too? If not, TOPRGU restores it).
5. **Using ArmCpu with SMP on this board for the first time**: CPU_ON under GenieZone, the EL of the new core, SGI delivery, CNTVOFF. All of these can only be known on the real device. Even on failure, if everything stops the 31 s watchdog brings it back, and if it keeps running the 600 s STOP does ([smp-plan.md §3.7](smp-plan.md)).
6. **Our own drivers that assume one core** (touch, GPU power, display, battery; no locks; [smp-plan.md §3.8](smp-plan.md)).
7. Boot argument length: `s`/`s4` 919 B (limit 1000).

## 7. What remains
- Review, then one run of `s` on the device.
- Depending on the result `s4` (4 cores), then 8 cores (change of the kernel's cluster count or of the DT; reviewed separately).
- The QEMU menu stall (harness side).

> **Correction of 2026-12-02**: this version's run stopped after about 1 s because of `hk_exit` caused by a false stall detection (unsigned overflow in `now - hk_last_progress`). The cause guessed here was wrong. See [v35g-build.md](v35g-build.md) §1.
