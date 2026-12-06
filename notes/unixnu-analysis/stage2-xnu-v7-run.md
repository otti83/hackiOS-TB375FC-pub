# Stage 2 follow-up: the v7 device run (2026-11-29 14:35), root causes

Host only:
- No device access and no device writes; nothing was pushed. No v8 was built.
- Input: `logs\stage2b-v7-uefi-xnu\SCREEN.md`, a transcription of the user's two photos. boot_a = `loader-payload-boot_a-full-v7.bin` `3775e72f…`.

Each point is marked:
- **[V] verified**: from the photos, the built images, the sources or a host test;
- **[I] inferred**: reasoned, not measured.

> **Correction (found while preparing v8, [V])**: the conclusion "the fix is `wfi=0`" below is wrong.
> - With `cpus=1` the boot CPU's `SIGPdisabled` flag is never cleared. Only the first IPI clears it, and ArmCpu's `armcpu-self-ipi` is off by default.
> - So `cpu_idle()` leaves through `idle_disallowed` before any WFI (cpu.c:501-508).
> - v5, v6 and v7 never executed a WFI. The v8 QEMU A run with `wfi=1` counts `wfi=0`.
> - The new leading hypothesis [I]: in v6 the K1 watchdog expired at 31 s, and **the reset it started from inside XNU hung halfway** (DRAM reserve/self-refresh: noise, then dark). v7 kicked the watchdog, so nothing expired or reset.
> - v5 armed no watchdog, and nothing shows it panicked (its PSCI reset runs only after a panic). **v5 remains unexplained.** Candidates: a panic followed by the PSCI reset, or USB VBUS present.
> - See `stage2-v8-plan.md`; entries B (watchdog) and C (PSCI reset) test it.

## Summary

- **v7 result**: our own `/sbin/launchd` (pid 1) ran from the md0 RAM root. The heartbeat ran 15 times and stopped at 150 s, as designed. **[V]**
  - The three bands, K1 to K13, bsd_init and the exec acceptance all appear in order.
  - Two seconds after the pulse started, boot had already reached `load_init_program`.
- **Why v5 and v6 failed and v7 ran**
  - There are only four differences between v6 and v7. **[V]**
    1. The boot argument `wfi=0`
    2. Silencing XNU's video console
    3. Kicking the WDT
    4. The panic and stop handling
  - The ADT is identical in v5, v6 and v7, apart from the random seed. **[V]**
  - The framebuffer double map found in QEMU is not in the v5 and v6 device images (checked in the kernel strings). **[V]**
  - **I judge the fix to be `wfi=0` (do not use WFI when idle). [I]** (The evidence is strong, and one comparison run can settle it.)
    - The `pc=0xfffffff007418d90` in the status line was `machine_idle+0xfc`. That is right after interrupts are allowed, that is, a location inside idle. v7 took interrupts in the idle loop from start to end. **[V]**
    - v4 panicked before the WFI-based idle, and the panic screen waits with WFE, so the display held. v5 and v6 got past that point and executed WFI in the first idle.
    - So the MT6897 CPU power control (MCUPM/SPM) is thought to have powered the CPU down automatically. XNU has not registered a resume address with ATF, so the CPU cannot come back.
    - It is thought that DRAM entered a low-power state and display fetches starved, giving noise, flicker and a dark screen. **[I]**
    - Silencing the video console is not the fix. In v5 and v6 as well, XNU in graphics mode drew nothing (checked in QEMU).
  - **Why the v6 WDT did not fire**:
    - v7 confirmed that the path from entry to K1 runs normally. v6 has the same path, so it should also have armed the WDT at K1. **[I]**
    - It is thought that it still did not reset in 16 minutes because the TOPRGU timeout does not work in that low-power state (it does not count, or the reset does not get through). **[I]**
    - v7 kicked the WDT to the end and then switched it off, so **it is not yet confirmed whether the WDT actually works**.
  - `wdt-kick=288` does not match the calculation (about 200). It may be a misreading of the photo, so please check the photo.
- **Each log line**:
  - `exit pid 1 init`: the old "init" process shell ended at exec. Harmless. **[V: source]**
  - `launchd.development`: the first path a DEVELOPMENT kernel tries. Harmless. **[V]**
  - AppleARMSFRManifest error: there is no iBoot manifest. Harmless for now, but it needs checking for the security handling of a real iPadOS.
  - `IOCPUInterruptController: not registry member`: harmless with one CPU. It needs checking before SMP.
  - Swap failure: there is no writable storage. Harmless.
  - AMFI developer mode: there is no SEP. This is convenient for our own binaries.
- **Next steps (in order of value and risk)**:
  1. Do one confirmation run. Change only the boot arguments and make the menu two entries.
     - A: `wfi=1`, to settle the root cause and, at the same time, see whether the WDT works in that state.
     - B: `hakios-wdt=0`, to see whether the K1 WDT fires at 31 s while the system is running normally.
  2. Build a proper idle. Today the CPU spins at 100 % and gets hot, so use PSCI CPU_SUSPEND and XNU's resume path. Then remove the 150 s stop and check long-run stability.
  3. After that: storage (billyham07's read-only UFS window), SMP, then USB, touch and display.
     - To use a real iPadOS root through the UFS window, an image has to be written somewhere. Writing to super or userdata violates the current rules, so **the user has to decide**.
- **USB (0e8d:2046 MIDI, no adb)**:
  - This run leaves nothing in Android's USB state. No partition was written, and DRAM and TOPRGU return to normal when power is cut. **[V: design and code]**
  - Please check the Android-side USB mode (whether MIDI is selected, still booting, debugging allowed). **[I]**

## 1. Why v5/v6 failed and v7 runs (question 1)

### 1.1 What v7 shows [V]

- The bands, K1…K13, bsd_init, vfs_mountroot, `exec pid 1 launchd: exec process signature accepted`, our init's banner, `heartbeat [#14]` (15 console lines), and `STOP: observation limit` all appear.
- First photo: `t=2s irq=81 pulse=2 wdt-kick=53 | load_init_program enter`. So K11 → launchd took under 2 s.
- Final: `t=150s irq=8940 pc=0xfffffff007418d90 pulse=149 wdt-kick=288`.
  - The IRQ rate is about 60/s: timer deadlines, no interrupt storm.
- `pc=0xfffffff007418d90` symbolizes (v7 unstripped kernel) to `_machine_idle+0xfc`. That is the instruction right after `msr DAIFClr, #0x3`, the only point where the idle path unmasks interrupts.
  - So the last IRQ, in both photos, was taken while the CPU idled.
  - With `wfi=0`, `cpu_idle()` skips its `__builtin_arm_wfi()` (osfmk/arm64/cpu.c:585-606). The idle thread spins through Idle_context / machine_idle.
- `wdt-kick` should equal the marker kicks plus the pulses after the photo: 53 + 147 ≈ 200.
  - Nothing calls `hakios_mark` after load_init_program in this build.
  - 288 is probably a misread of 200 (check the photo). If it really is 288, something kicked 88 more times; that is harmless, but unexplained.

### 1.2 Exact differences, v5 → v6 → v7 [V]

| Item | v5 | v6 | v7 |
| --- | --- | --- | --- |
| ADT | `74c43816…` | `affe00c0…` | `fbf2cb3d…` |
| ADT content diff (`adtdiff.py`) | — | only `/chosen/random-seed` | only `/chosen/random-seed` |
| boot-args | `… cpus=1 hakios-prz… hakios-panic-reset=20` | same, `=15` | `… hakios-panic-reset=0` **`wfi=0`** `hakios-stall=45 hakios-stop-after=150` |
| Kernel: ring console (console_write → pmsg) | yes | yes | yes |
| Kernel: K1 TOPRGU arm + early markers | no | yes (never kicked) | yes |
| Kernel: K3 TOPRGU map + kicks, 1 s pulse | no | no | yes |
| Kernel: XNU video console silenced (boot_progress_active) | no | no | yes |
| Kernel: own framebuffer mapping (the QEMU K5d panic) | **no** (no "screen boxes" string) | **no** | no (the draft only, never delivered) |
| Panic screen | framework + finish (reset 20 s) | same (reset 15 s) | delegates to the kernel; freeze |
| Trust cache, RAM root, loader, FD | same | same | same |

### 1.3 Which change is the fix

1. **`wfi=0` [I, strong].** Of the four kernel and boot differences, only this one changes what the CPU does in the state v5 and v6 must have reached.
   - The XNU console was in graphics mode in v5/v6 too and drew nothing in QEMU. The panic screen and the stop never run in a healthy boot. The WDT kick only adds MMIO writes.
   - **Timing fits.** v4 panicked at K10, before the scheduler idles for the first time. Its panic screen parks in `wfe` (not `wfi`), and the display stayed. v5/v6 got past K10 (the SError fix), so the first idle WFI came within about a second. That is just after the green and blue bands: noise, flicker, then dark, as the user saw.
   - **Mechanism [I].** MT6897 has hardware CPU power control (MCUPM/CPC, "mcusys off") set up by ATF for Linux's cpuidle. A WFI on the last running core can let the hardware power the core or cluster down. Its wake-up goes through ATF's warm-boot path to a PSCI entry point that XNU never registered (XNU never calls CPU_SUSPEND), so the core never returns.
   - With the cluster down, the SPM can take the system to a low-power state (DRAM self-refresh, bus clocks down). The display's fetch then starves: noise and flicker, then the display pipe stops (dark).
2. **The WDT in v6 [I].**
   - v7 proves the whole path to K1 works with this chain, and v6 had the same path and the same K1 code (`wdt_sequence_test` PASS). So v6 armed TOPRGU too.
   - A 31 s timeout that does not reset in 16 min, with no RGU or AEE record, means the counter or its reset path was stopped in that low-power state.
     - MTK's SPM normally pauses the watchdog in system suspend. This is general MTK knowledge and not checked on MT6897.
   - **Open: v7 never let the WDT expire** (kicked, then switched off at the stop). Whether this WDT resets at all after UEFI is still unproven.
3. **Not the cause** [V/I]:
   - The framebuffer double map: it was not in v5/v6. [V]
   - ADT: identical. [V]
   - The window overlapping reserved memory: excluded in `stage2-xnu-v6-run.md` §3.4. [V]
   - XNU drawing: none in graphics mode. [V, QEMU]

### 1.4 Confirming it: one boot-arg-only run [proposal, not built]

Use one payload with two menu entries; Volume Up/Down select in the UniXNU menu. Both are boot-args only.
- **A `wfi=1`** (everything else = v7). Predicted:
  - The log stops shortly after K10/K11 (left column), `t=`/`pulse=` freeze, then noise and dark.
  - If the WDT is blocked in that state: no reset. If it is not blocked: a reset 31 s after the last kick.
  - Either result settles the cause. The screen log keeps the last lines visible until the display dies.
- **B `hakios-wdt=0`** (wfi=0 kept, so the boot is healthy). The kernel neither maps nor kicks TOPRGU, so K1's 31 s arm must reset the tablet while the heartbeat runs.
  - A reset, an RGU WDT record and a kedump in expdb prove the watchdog works after UEFI.
  - No reset means that TOPRGU in this chain needs more than fbdiag's three writes.

## 2. The other log lines (question 2)

| Line | Cause | Verdict |
| --- | --- | --- |
| `exit pid 1 init rv=0x0` (twice) | Exec in xnu-10063 clones a new proc (`cloneproc(…, CLONEPROC_EXEC)`, `proc_exec_switch_task`, kern_exec.c:4016/4284). The old task is terminated; `proc_exit` → `proc_prepareexit(p, 0, TRUE)` (kern_exit.c:2175) fires our exit hook for the old "init" shell, rv 0. [V source] Which exec produced which of the two lines is [I]. pid 1 itself kept running. | harmless |
| `load_init_program: attempting to load /usr/appleinternal/sbin/launchd.development` | A DEVELOPMENT kernel tries `init_programs[]` = launchd.development, then /sbin/launchd (kern_exec.c:8137-8145). [V] | harmless; disappears with a RELEASE kernel or when the file exists |
| `AppleARMSFRManifest: … boot-manifest-hash / /chosen/iBoot … Failed to publish sfr manifest` | The kext looks for iBoot's manifest properties, which our ADT lacks (no iBoot). [V by message] | harmless now; check again for real iPadOS userland. If some daemon reads the published manifest, add placeholder `/chosen` properties |
| `IOCPUInterruptController: not registry member at registerService()` | ArmCpu's interrupt controller calls registerService before it is attached in the registry. [I] | harmless with `cpus=1`. Look at it before SMP: the shared controller gates registrations until all cores are up (ArmCpu.cpp:597) |
| `Failed to open swap file 2`, `vm_swap_create_file failed` | No writable volume for /private/var/vm. [V by message] | harmless on a RAM root. Real iPadOS needs a writable Data volume (or swap disabled) |
| `AMFI: Enabling developer mode since protected data is not available` | No SEP/keybag, so AMFI falls back to developer mode. [V by message] | helpful now (our own signed init runs); keep it in mind for platform-binary policy later |

## 3. What is missing toward native iPadOS 17 (question 3)

Done:
- The boot chain to XNU.
- XNU on the boot CPU through IOKit, AMFI and BSD.
- A RAM root, and our own pid 1.

Missing, roughly bottom-up:
1. **Proper idle.**
   - `wfi=0` keeps one core at 100 % (heat, battery). The stop/freeze also spins.
   - Needed: idle through PSCI CPU_SUSPEND with XNU's resume entry, or an idle state the MCUPM does not power down (to be found).
   - It is a prerequisite for SMP (8 spinning cores) and for long runs.
2. **Watchdog proven** (run B above), then kept as the liveness watchdog. Then remove the 150 s stop: `hakios-stop-after=0`, `hakios-stall=0` are boot-args only.
3. **SMP** `cpus=1` → 8.
   - `native-smp-secondary.patch` is in the series.
   - Still needed:
     - MAX_CPU_CLUSTERS 2 (E+P);
     - PSCI CPU_ON through SMC;
     - per-core GIC redistributors (ArmCpu `sheng-smp`);
     - the IOCPUInterruptController registration above.
   - Do it after the idle fix.
4. **Storage and a real root.**
   - The payload is capped (64 MiB FAT, 54 MB inflate), so a real iPadOS root must come from UFS.
   - billyham07 used a read-only UFS window (`Tb375fcUfs.cpp`) over an unallocated tail of `super`, holding the 24A446 RestoreRamDisk.
   - **That needs writing an image to the device, and our rule forbids writes to super, userdata and GPT.** The user has to decide where such an image may live.
5. **Real launchd and userland.**
   - SystemOS/cryptex, trust caches, a writable Data volume, the SFR manifest above.
   - Later: a display path for userland (UniXNU `GopFramebuffer`), touch (Himax SPI), keys, USB (for a console or networking), battery.

**Next steps, in order of value and risk:**
1. **The A/B confirmation run** (§1.4). Boot-args only, same kernel; very low risk. It turns the root cause and the WDT question from [I] into [V].
2. **Proper idle, then long runs.**
   - A kernel change, payload-only.
   - Medium effort. It needs the ATF PSCI version and CPU_SUSPEND states from the live tree.
   - Then remove the 150 s stop and run for 30+ min with the screen log and the watchdog.
3. **Decide the storage path** (the user's decision), then port a read-only UFS path. SMP comes after idle.

## 4. Android's USB after the run (question 4)

- **Nothing in our run can change Android's USB state.** [V by design and code]
  - The loader writes nothing in this path, and the payload has no writes to any partition. The XNU run touches only DRAM, TOPRGU registers, the GIC and the framebuffer.
  - The pmsg ring is DRAM that LK resets.
  - The reset at about 15:25 was a cold reset. Android then boots with its own USB gadget setup.
  - XNU has no USB driver at all.
- **0e8d:2046** is MediaTek's VID with a gadget configuration that Android enumerates as MIDI. [I]
  - The usual causes are on the Android side:
    - the "USB preferences" mode set to MIDI;
    - Android still booting or locked before adbd starts;
    - USB debugging off or revoked.
  - Suggest: unlock, check Developer options → USB debugging and the USB mode, and replug.

## 5. Safety of v7 as it stands

- Nothing unsafe was found. No v8 is built.
- The only caution: after a STOP the core spins with the watchdog off until the user powers down.
  - It is a single A510 core (with `wfi=0` it spins during the whole run anyway).
  - Do not leave it frozen for hours; Power + Volume Down for about 10 s ends it.
