# Stage 2 follow-up: the v6 device run (2026-11-29 12:18) and v7

Host only:
- No device access and no device writes; nothing was pushed.
- The Apple-derived files stay in `UniXNU-Build`, `stage2-out\` and `stage2b-out\`.
- Input: the coordinator's account of the run and `logs\stage2b-v6-uefi-xnu\`.
  - boot_a = `loader-payload-boot_a-full-v6.bin` (`47cc84f6…`); request 12:18:27, nonce `70fb19394cae36a4`.
  - Dark screen, no watchdog reset in about 16 min.
  - A power long-press did nothing visible (the user is not sure it did nothing).
  - Power+VolUp+VolDown brought the device back at 12:35:55; bootreason `reboot`.
  - expdb head still zero (no kedump); pstore holds no HAKIOS text.
- Later input from the user, folded in here:
  - With the USB cable plugged in, reset and reboot also seem not to work.
  - The instruction: "log smartly, or make it not fail in the first place."

## Summary

- **Facts about v6**: no watchdog (WDT) reset occurred.
  - expdb has no record of WDT, abnormal boot or AEE_LK, and its head is still 0.
  - pstore is also empty (the recovery was a cold reset).
- **Question 1 (why the 31 s WDT did not fire)**
  - The setup procedure is byte-for-byte identical to the 2026-11-27 fbdiag. This was confirmed with the new test `tests\wdt_sequence_test.py` (PASS).
    - The write order, addresses, and MODE and RESTART values match.
    - LENGTH is 31 s by the same formula. Only the time differs.
    - The execution context differs. fbdiag ran in the LK environment. v6 sets it up after the FD, UEFI and DarwinBoot.
  - Causes, ranked:
    1. **Execution never reached the kernel entry (K1).** This fits best with the blue band not being visible in v5 and with the v6 blackout.
    2. After K1, the SoC entered a state (such as a low-power state) in which the WDT is ineffective.
    3. The write had no effect. Unlikely, since the procedure is identical.
    4. USB power does not explain v6. If a reset had occurred, expdb should have a record, but it has none.
- **Question 2 (long press)**
  - The MT6363 uses **2-key mode (power + volume down)**. Holding the power button alone does nothing in hardware. XNU also has no key driver.
  - Holding power + volume down for about 10 s performs a PMIC shutdown.
  - **If USB is connected, the device enters charging mode (KPOC) after power-off, so it looks as if "the reset has no effect".** This is general MTK behaviour; it is unconfirmed on this unit.
  - Countermeasure: unplug USB as soon as the run starts.
- **Question 3 (recommended): (b) payload-only change**
  - I tried doing (a) from the payload: an EFI driver `HakiosEbs.efi` that sets the WDT at ExitBootServices.
    - Testing in QEMU showed that loading was rejected by the FD's image policy. Third-party images before EndOfDxe are deferred, giving "Access Denied".
    - Setting the WDT before the entry requires an FD change (a change to the boot chain).
    - It only covers a range of a few instructions. It is therefore recommended **only if the v7 video shows "green band only, no blue band"**.
- **Contents of v7 (payload only)**
  - The loader `a9f7e4cd…` and FD `d25704e2…` are unchanged.
  - **The screen itself is now the log.** The kernel itself draws text below the 3 bands, using XNU's 8x16 font doubled.
    - The left column is progress: K1 to K13, stage, bsd_init, exec and exit, EL0 exceptions, and HAKIOS-INIT lines.
    - The right column is the last few dozen lines of the console. On a panic it is replaced by the full panic text, including ESR, FAR, PC and the registers.
    - The bottom line is the status. `LIVE t= irq= pc= pulse= wdt-kick=` is updated every second, and when it stops it turns red with `STOPPED: <reason>`.
  - **Overwriting is prevented.**
    - The XNU video console is stopped completely by UniXNU's boot_progress hook.
    - The panic screen leaves handling to the kernel and does not clear the screen.
    - When the framebuffer is remapped, the screen is redrawn from the contents held in RAM.
  - **It stops deliberately and freezes the screen** (no reset). It stops in these cases:
    - When a panic occurs
    - When no new line appears for 45 s
    - 150 s after the pulse starts
    - When stopping, it disables interrupts, turns off the WDT, shows the reason in red, and then freezes the screen.
  - **Auxiliary paths**:
    - The pmsg ring receives all console output, K markers, stage, panics and stop reasons.
    - The WDT is set at K1 (same as 11-27) and kicked by markers and a 1 s pulse. If the kernel stops, it resets within 31 s.
  - **Changes to avoid failure**:
    - `wfi=0` (countermeasure for the low-power hypothesis)
    - Display, power, PMIC and SMMU are not touched
    - `cpus=1`
    - The reset after a panic was removed
  - I also examined the records of other ports (tb365fc, camellia, merlinx, a04br3, sirius, fuxi, marble, billyham).
    - The only new fix worth adopting was kicking the WDT.
    - Sirius's GIC problem is undone by `enableGic` in our ArmCpu.
    - The AMFI and PMGR problems are already bypassed with `vmm-present`.
  - **About the green noise**:
    - It is not XNU drawing. In v7 XNU drawing is stopped completely.
    - The most likely cause is the display readout failing to keep up, for example due to DRAM self-refresh.
    - An overlap between the kernel region and reserved memory was ruled out using the real device's DT.
- **Tests**:
  - verify_candidate: 71 PASS / 0 FAIL. Unpacked size is 42,494,336 B, below the limit of 54,231,360 B.
  - The WDT procedure test is PASS.
  - QEMU loader cases: all passed (uefi-payload 6/6, postfail, android, fault1, fault2).
  - XNU on QEMU:
    - With the real device's ADT as is, the full panic text (pc, esr, far) appeared in the right column and it stopped. This is a GIC panic that occurs only in QEMU.
    - With the QEMU-GIC copy, the screen showed up to the launchd heartbeat, and the screen froze after 150 s.
- **File to write**: `stage2b-out\loader-payload-boot_a-full-v7.bin` (`3775e72f…`).
- **Next run** (§5):
  - Start filming before issuing the request.
  - Unplug USB immediately after issuing the request.
  - Photograph the final screen.
  - Recovery is power + volume down for about 10 s (or the 3 buttons).

## 1. What the v6 run shows (questions 1 and 2)

### 1.1 The watchdog did not fire

- **expdb** (`logs\stage2b-v6-uefi-xnu\expdb.bin`, 128 MiB; `e5.py`):
  - The preloader's RGU records after the run show only `rst from: kernel / lk / ?`.
  - There is no WDT record, no `is abnormal boot: 1` and no AEE_LK/kedump record.
  - The cold-boot records (STA 0x0, MODE 0x4D) sit at 0x07e5b89c, 0x07e7489c and 0x07fdd89c. The records carry no timestamps, so their order cannot be proven.
  - expdb's head is still zero, so kedump never ran.
- **pstore**: `pmsg-ramoops-0` holds no `HAKIOS` text at all. The Power+VolUp+VolDown recovery is a cold PMIC reset, and the loader resets the CONSOLE zone, so nothing from the run survived. This matches the bootreason `reboot`.
- **Conclusion**: no TOPRGU timeout reset happened in the 16 minutes.

### 1.2 Is the arm sequence the one that reset the board on 2026-11-27? (question 1)

Yes, byte for byte.
- `tests\wdt_sequence_test.py` (new) parses fbdiag.c's three `wr32` calls after "WDT before" (loader `e20f3d9`, fbdiag.c:369-371).
- It then interprets the built code with a small mov/movz/movk/str interpreter:
  - the kernel's `start_first_cpu` (K1);
  - also a PE/COFF image: the tried, then dropped, ExitBootServices driver `HakiosEbs.efi` (§2). The test runs from the first `movz x9,#0xa000` to the `dsb`.
- Result for both: the same three 32-bit stores, in the same order, to the same addresses.

| Register | Order | fbdiag 11-27 | v6/v7 kernel K1 | HakiosEbs.efi (not shipped) |
| --- | --- | --- | --- | --- |
| LENGTH 0x1c00a004 | 1 | `((10·32768/512)<<5)\|8` = 0x5008 | 0xf808 (31 s, same formula) | 0xf808 |
| RESTART 0x1c00a008 | 2 | 0x1971 | 0x1971 | 0x1971 |
| MODE 0x1c00a000 | 3 | 0x22000000\|0x80\|0x1 = 0x22000081 | 0x22000081 | 0x22000081 |

- The only intended difference is the timeout (31 s, the field's maximum, instead of 10 s).
- What is **not** the same is the context:
  - fbdiag armed it from our loader, in LK's environment, before the FD.
  - v6 armed it at XNU's first instruction, after the FD's SEC had written MODE = key (off), after UEFI, ExitBootServices and DarwinBoot.

### 1.3 Why it did not fire: ranked

1. **The kernel never reached K1 (the hang is before XNU's entry).** Most consistent with all three runs.
   - v5: a green band, but no blue band was noticed. Then noise, flicker, dark.
   - v6: dark, and no watchdog reset although K1 arms it.
   - The gap between DarwinBoot's green band and K1 is short: `dc civac` over the 256 MiB window, MMU off, `br`. A hang there leaves no trace in v6.
   - v7 shows it on the screen: a green band without the blue band is this case. That needs the video from the request on, because v5's blue band may have been missed. An earlier watchdog arm would need an FD change (§2).
2. **K1 ran, and the SoC then entered a state in which the TOPRGU timeout does not reset it.**
   - Example: SPM/MCUPM low power after the first idle WFI, with the 32 kHz domain or the reset path gated.
   - It fits the dark screen too: a display FIFO underrun in DRAM self-refresh would show as noise and flicker, then dark.
   - v7 removes the WFI (`wfi=0`) and kicks the watchdog only while the kernel is alive.
3. **The write had no effect.** Unlikely: the sequence is identical (§1.2), and nothing between K1 and the hang writes TOPRGU.
4. **USB VBUS.** It cannot explain v6: a timeout reset would have left an RGU/AEE record in expdb before any charger decision, and there is none.

### 1.4 The power long-press (question 2)

- The PMIC is an MT6363. Its DT node (live tree) has:
  - `mediatek,long-press-mode = <0x02>`: two-key mode, **Power + Volume Down**;
  - `power-off-time-sec = <0x00>`: the default time.
  - LK's string for it: "force shutdown by long press pwrkey & vol_dn".
- So **Power alone does nothing in hardware**.
  - Power alone only works as a software key, through LK, Android or UEFI. XNU has no PMIC or key driver.
  - "Long press did nothing" is therefore expected, not a symptom.
- **Power + Volume Down** for about 10 s is the hardware path: a PMIC shutdown (cold, DRAM lost).
- **Power + VolUp + VolDown**, as used at 12:35:55, gave the bootreason `reboot`.
- **With USB VBUS present**, a PMIC power-off usually does not stay off and does not reboot normally.
  - MediaTek boots into power-off charging (KPOC) when the power-on reason is the charger. The screen then stays dark or shows a battery, which looks like "reset does not work".
  - This is standard MTK behaviour, not verified on this unit.
  - A watchdog reset is a different path: RGU → preloader (abnormal boot) → AEE_LK → PMIC cold reset with a reboot reason. It is not supposed to go to KPOC. Not verified either.
  - **Recommendation**: unplug the USB cable right after starting the run. Plug it in only after Android is back.

## 2. Next step (question 3): (a) arm earlier, or (b) a probe payload

**Recommendation: (b), payload-only. The earliest watchdog arm that needs no FD change is the kernel's first instruction (K1, as in v6).**

**(a) from the payload was tried and does not work with this FD.**
- UniXNU.efi can load UEFI drivers listed in `unixnu.toml` (`driver`, UniXNULib `Inject.c`), before the menu.
- So a 7 KiB boot-service driver was built, `efi\HakiosEbs.c`. It registers an ExitBootServices callback that arms the watchdog (byte-identical, §1.2), writes a ring line and draws a text line.
- In QEMU, with the same FD build as the device's, UniXNU reports:
  - `[Security] 3rd party image[0] is deferred to load before EndOfDxe: …\HakiosEbs.efi`
  - `UNIXNU: driver …HakiosEbs.efi (config): load failed: Access Denied`
  - The source is `stage2-out\qemu\v7-build2-k10-ticketlock\ring.txt`, lines 699-701.
- The FD's DxeDeferImageLoad policy refuses non-FV images before EndOfDxe, and UniXNU runs before EndOfDxe. The boot simply continued without the driver.
- Therefore v7 does not ship it. The source, `build-ebs.sh` and `add-ebs-to-payload.sh` stay in `device-tb375fc-17\efi\` for an FD that signals EndOfDxe first.
- Arming earlier than K1 needs an FD change:
  - in DarwinBoot right before DarwinEnter;
  - or signal EndOfDxe before UniXNU starts.
- **Boot-chain risk of that FD change**:
  - The FD's SEC, DXE and the menu would stay as they are. Only the XNU hand-off path, or the image policy, changes.
  - A mistake there hits only the XNU entry. Recovery is the same as for a payload failure: buttons, then the loader's nonce rule boots Android.
  - Still, it replaces the proven FD `d25704e2…` and needs the full stage-2b QEMU set again.
  - It buys coverage of a few instructions: `dc civac` over the window, MMU off, `br`.
- So it is worthwhile **only if v7's video shows the green band without the blue band.**

**(b) is what v7 does.**
- **The screen is the primary log.** It needs neither DRAM survival nor a working reset:
  - the kernel draws readable text lines at every stage;
  - nothing else may draw over them;
  - a deliberate stop freezes the image for the photograph.
- **The pmsg ring and the watchdog stay as secondary channels.**

## 3. v7: what it does

v7 is payload-only.
- Loader `99f1bc4` (`a9f7e4cd…`) and FD `SILICIUM_UEFI-2b-alpha.fd` (`d25704e2…`) are unchanged.
- The boot_a image is rebuilt only because it carries the payload.

### 3.1 The screen as the log

**What draws, and where.** Everything is drawn on the GOP framebuffer the menu uses (0xfc16f000, 2944×1840, pitch 11776).

| Stage | Who draws | What appears |
| --- | --- | --- |
| UniXNU menu | UniXNU.efi | the menu (5 s timer) |
| DarwinEnter, after ExitBootServices, before the branch | DarwinBoot (FD, unchanged) | green band, top 1/16 |
| K1: kernel entry, MMU off | entry probe stage 1 | blue band, second 1/16 |
| K2: before the MMU is enabled | entry probe stage 2 | magenta band, third 1/16 |
| From K5d (the first framebuffer mapping) | kernel screen log (new) | the whole log below y 380, kept in RAM and redrawn on every (re)mapping, so K1–K5c appear too |

**Layout below the bands.** Text uses XNU's own 8×16 `iso_font` at 2×, i.e. 16×32 px per character (about 3 mm high on this panel). There are 44 rows of 88 characters per column.
- **Left column, "progress"**:
  - row 0: a yellow legend `HAKIOS v7 | left: progress | right: console | bottom: status`;
  - every K marker (K1…K13), each on its own row;
  - `stage: …` (kernel_bootstrap and bsd steps, about 60 calls);
  - `bsd_init: …` (46 steps);
  - `exec pid N name: …` (every exec);
  - `exit pid …`;
  - `critical exit`, `EL0 abort pc/esr/far`, `EL0 breakpoint`;
  - console lines that start with `HAKIOS-INIT` (our init's start and heartbeat).
  - Consecutive lines of the same kind (stage, bsd_init, exec, exit, heartbeat) share one row with a counter `[#n]`. The row then shows the latest step, which is the one that matters after a stop.
  - An empty row follows the newest line. After 43 rows the list wraps to the top.
- **Right column**: the last console lines, i.e. every byte XNU prints (`-v` verbose boot, kprintf), wrapped at 88 columns, circular, with an empty row after the newest line.
- **On a panic**, the right column is replaced by the panic message. For an exception that message includes ESR, FAR, PC and the registers. The sleh SError message now also names the PC.
- **Bottom row, status**:
  - `[HAKIOS v7] LIVE t=<s> irq=<n> pc=<last IRQ PC> pulse=<n> wdt-kick=<n> | <latest stage>`, redrawn every second by the pulse;
  - after a stop: `[HAKIOS v7] STOPPED: <reason> | watchdog off, screen frozen | …` in red.
  - A t= and pulse= that stop counting in a photo or video mean the scheduler or the timer stopped.

**Nothing else may draw over it.**
- The hooks are UniXNU's own boot_progress hooks (`osfmk/kern/boot_progress.h`). Without the boot-progress layer they compile to nothing. v7 maps them to the screen log.
- `boot_progress_active()` returns 1 once the ring is up (K3). From then on:
  - XNU's video console never draws: `vcputc` and `_cnputc` return early;
  - the kprintf sink stays `console_write_unbuffered`, which feeds both the ring and the log.
- `boot_progress_bind()` delivers every framebuffer mapping `initialize_screen` makes. The log redraws itself there, so a remap or a console acquire cannot erase it.
  - The first v7 draft mapped the 21 MB framebuffer a second time itself.
  - That made `initialize_screen` panic in QEMU. The run stopped at K5d, in the panic screen, with no `vinfo` yet. That run's output was overwritten.
  - The final v7 maps nothing extra.
- The panic screen (`scripts\xnu-panic-screen.c`, the device override) now hands over to the kernel first (`hakios_panic_finish`), so it no longer clears 7/8 of the screen. It only draws itself if the kernel's area is missing.

**The deliberate stop (freeze, no reset).**
- Triggers:
  - a panic;
  - `hakios-stall=45`: no new log line for 45 s while the kernel still schedules;
  - `hakios-stop-after=150`: 150 s after the pulse start.
- What it does:
  1. mask interrupts;
  2. switch the watchdog off (MODE = key, the same write as the FD's SEC);
  3. write a red `STOP: <reason>` row and the red status line, and redraw everything from RAM;
  4. spin without WFI or WFE.
- The image then stays for the photograph.
- `hakios-panic-reset=0` replaces v6's 15 s PSCI reset after a panic.

### 3.2 Secondary channels

- **pmsg ring** (0x480f0000), as in v6:
  - K1/K2 (physical);
  - K3 onwards (`[HAKIOS-XNU] …`, now also every `stage:`);
  - every console byte;
  - panic frames, pages and message;
  - the STOP reason.
- **TOPRGU watchdog**:
  - armed at K1, byte-identical to the 11-27 sequence (§1.2), as in v6;
  - new: mapped at K3 and kicked (RESTART 0x1971) by every K marker and bsd_init step, and by the 1 s pulse, as billyham's TB375FC kernel does;
  - so a reset comes ≤ 31 s after the kernel stops making progress, instead of 31 s after the entry in any case (v6);
  - switched off by a deliberate stop.
  - The pulse is a thread call. It is started just before K11, because thread calls exist only after `STARTUP_SUB_THREAD_CALL`. The first v7 build started it at K10 and panicked "Invalid ticket lock" (QEMU; `stage2-out\qemu\v7-build2-k10-ticketlock\`; that run also proves the panic path: message in the right column, STOP row, red status line).
  - From K1 to the pulse start only the markers kick. That stretch (arm_init, kernel_bootstrap, the first thread up to thread calls) has no waits. The gaps between markers are far below 31 s, but this is not measured on the device.

### 3.3 Avoiding the failure: what v7 changes, and the survey

The UniXNU device records were read for MediaTek or similar ports. Their source is `docs/devices/*.md`, `docs/.vitepress/device-records/*.toml`, pin `5dc00d2`.

| Source | Finding | For our boot stage | v7 |
| --- | --- | --- | --- |
| tb365fc (MT6835, same Lenovo LK path) | UEFI and the menu work; "no XNU image has been built or booted yet" | nothing to adopt | — |
| camellia (MT6833) | earlier forced display and power paths stopped its early boot; the working path leaves vendor hardware alone | supports touching no display or power hardware | v7 still selects no display, PMIC, clock or SMMU component; XNU's video console is silenced |
| merlinx (MT6768) | XNU reaches the scheduler and userland with ArmCpu and the architected timer | shows that ArmCpu and the timer work on an older MTK | — |
| a04br3 (MT8167) | home screen, with its own ArmCpu fork for GICv2 | not applicable (GICv2) | — |
| sirius | `ArmCpu::initDistributor` re-quiesces GICD over the firmware state and clears the group enables; the boot then sits in IOKit with no interrupts | our ArmCpu (`696e092`) also clears them, but `enableGic` sets GICD_CTLR \|= 0x12 (ARE_NS + EnableGrp1NS) right after, and QEMU shows timer IRQs flowing (status irq=) | no change needed. The status line's irq counter will show it on the device: irq=0 with a running t= means no interrupts |
| fuxi, marble, sirius | AMFI panics "No PMGR?" without a PMGR nub | ours passes AMFI through `vmm-present=1` (QEMU v6 reached launchd) | kept |
| billyham (TB375FC) | `use_contiguous_hint=0`, PMGR/AMFI, CTRR off, IORTC 30 s wait, kernel kicks TOPRGU | all ADT/boot-arg items are in our board since stage 2; the IORTC wait is why the stall threshold is 45 s, not 30 | adopted: the kernel now kicks TOPRGU as his glue does |
| fuxi | CPU idle patch for its governor | idle is the open hypothesis here | `wfi=0` kept from the first v7 draft |

**Disabled or kept away during early boot, and why:**
- **WFI in idle** (`wfi=0`). This rules out the first idle WFI as the trigger of an SPM/MCUPM low-power entry, i.e. hypothesis 2 of §1.3: DRAM self-refresh starving the display shows as noise and flicker, then dark. It costs power only.
- **XNU's video console and its scroll/clear** (boot_progress_active). Nothing but our log writes the panel after K3.
- **The panic screen's own clear of 7/8 of the panel**: replaced by the kernel handler.
- **No second CPU** (`cpus=1`, as before): no PSCI CPU_ON.
- **No PSCI reset after a panic** (`hakios-panic-reset=0`): the photo matters more than the reset, which may not work with VBUS anyway.
- Unchanged and not touched by anything in v7: GIC beyond ArmCpu, SMMU/M4U, PMIC, clocks, display engine registers.

### 3.4 The green noise / flicker hypothesis (v5)

1. **Something else in the SoC reads garbage, not XNU drawing garbage.**
   - XNU's console is in graphics mode and drew nothing in any QEMU run.
   - v7 silences it completely, so any noise on v7's screen is not XNU's text.
2. **Display fetch starved (DRAM self-refresh or DVFS through SPM idle).** It matches noise, flicker, then dark. Addressed: `wfi=0`.
3. **XNU writing memory that the display or a coprocessor uses.**
   - Checked against the live tree's reserved-memory: nothing in our window 0x4b001000..0x5b001000.
     - aee_debug_kinfo/pstore/minirdump are at 0x48080000..0x48180000, BL31 at 0x48800000, the rest at ≥ 0x6fffe000.
     - LK's videolfb is at 0xfc16f000 and is Reserved in the UEFI map.
   - Not supported by evidence. The M4U for the display is not set up by LK (physical framebuffer).
4. **GIC reprogramming silencing a firmware-owned interrupt.** Non-secure writes cannot disable secure (group 0) interrupts, and scan-out needs no interrupt. Unlikely.
5. **v7's screen separates these cases.**
   - If the text stays readable while the noise appears, the noise is in the display path.
   - If the status line freezes with the noise, the SoC went down.
   - If the green band is there but no blue band, the hang is between DarwinEnter and the kernel's first instruction.

## 4. v7 build and tests

### 4.1 Sources and artifacts

**Sources** (in `stage2-out\device-tb375fc-17\`):
- `patches\make-hakios-ramoops-console.py` (the generator):
  - It produces `patches\xnu\hakios-ramoops-console.patch`: 9 files, +1032/−14, 1237 lines.
  - New in v7: `osfmk/kern/boot_progress.h` and `pexpert/arm/pe_kprintf.c`.
- `scripts\xnu-panic-screen.c` (hands over to the kernel first).
- `board.toml`: args `… hakios-panic-reset=0 wfi=0 hakios-stall=45 hakios-stop-after=150`. `hakios-deadline-reset` was dropped.
- `tests\wdt_sequence_test.py` (kernel and PE/COFF).
- `efi\` holds HakiosEbs (not shipped, §2).

| Artifact | SHA-256 |
| --- | --- |
| `kernel-v7\kernel.macho` | `f20367438ae49118b188d655b6f73059868f206a53a5ced08cde925e99d1b014` |
| `kernel-v7\mach.development.bcm2837.unstripped.noctf` | `268a12fda30978aef9a96ec2813035aa5cf6b848573e71a4533799aa8d53e3d7` |
| `payload-v7\payload.img` | `1aeade09797bc98fe37d8beafaab305a4bd1040152621114334e3e0fee424b3c` |
| `payload-v7\payload-kernel.macho` (panic screen 0xa17 B patched in) | `4d4857411b4a9dc434c59d8c70504b55a53dc060f37362a1107c92c8940a097c` |
| `payload-v7\kernel.macho.adt` | `fbf2cb3d2d2350638018612d272836022e7c40f9720a0f16e460a5e42d042f23` |
| `stage2b-out\loader-payload-boot_a-full-v7.bin` (**the one to flash**) | `3775e72fe30888799cb5c8a93adb1f4406b8caef9a6bc5cbda9392e67430d925` |
| `stage2b-out\loader-payload-boot_a-v7.img` | `098633d3eabc5a2dc3a2e68705581f6fa74df9bb78652564cb1e703f15fcbe59` |
| `stage2b-out\mtkloader-payload-v7.bin` | `a9f7e4cd926cbc5363c43d48089b806648492db8778cf1737c2c96f79a779c67` (= v4/v5/v6) |
| FD `SILICIUM_UEFI-2b-alpha.fd` | `d25704e2edfeef38f4c54b998687e6912d29c58cb918047aa3761f77d84c9cc1` (unchanged) |

### 4.2 Tests

- **`verify_candidate.py`**: PASS 71, FAIL 0 (`stage2b-out\verify_candidate-v7.txt`).
  - The inflated kernel field is 42,494,336 B, below the proven 54,231,360 B.
  - The vbmeta is at 0x1406000.
- **`wdt_sequence_test.py`**: PASS for the v7 kernel and for HakiosEbs.efi (`stage2-out\logs\v7\wdt_sequence_test.txt`).
- **QEMU loader payload cases** (`68-qemu-v7.sh`, Ubuntu-24.04): all pass (`stage2b-out\logs\v7\`): uefi-payload 6/6, postfail 1/1 ("nonce already taken" -> Android), android (stock kernel chained), fault1 1/1, fault2 1/1.
- **QEMU XNU, device payload** (`stage2-out\qemu\v7\`, MT6897 ADT):
  - K1…K12 and `stage: PE_lockdown_iokit` are on the screen.
  - Then comes the known QEMU-only data abort in ArmCpu: QEMU has no GIC at 0x0c400000.
  - The **right column shows the full panic**: "Kernel data abort. at pc 0xfffffff0079cb508 …", every register, `esr: 0x96000010`, `far: 0xfffffff7ef06afe8`.
  - The left column ends with a red `STOP: kernel panic`, and the status line is red. So the panic path works end to end on the device payload.
- **QEMU XNU, QEMU-GIC copy of the payload** (`stage2-out\qemu\v7-qemugic\`, snapshots every 30 s):
  - The whole chain is on the screen: K1…K13, bsd_init (30 steps merged into one row), vfs_mountroot, `exec pid 1 launchd: exec process signature accepted`, `HAKIOS-INIT: /sbin/launchd (pid 1) is running …`, `HAKIOS-INIT: heartbeat [#14]`.
  - The right column shows the console tail (mockfs root, AMFI, APFS, IONVRAM…).
  - Status at 120 s: `LIVE t=106s irq=6169 … pulse=106 wdt-kick=157`.
  - At 150 s after the pulse start: `STOP: observation limit` (red).
  - The 180/210/240 s snapshots are identical: the screen is frozen.
  - The ring has the same text, plus `pulse armed` and the STOP line.
  - Side note: QEMU also shows `exit pid 1 init rv=0x0` twice, around launchd's exec. The hook sits in `proc_prepareexit` and fired for pid 1 under its pre-exec name. pid 1 did not really exit: XNU would have panicked "initproc exited", and the heartbeat kept going.
- **Two earlier v7 builds failed in QEMU and were fixed** (§3.1 and §3.2):
  - the extra framebuffer mapping (panic at K5d);
  - the pulse started at K10 (Invalid ticket lock).
  - Neither reached a device image.

## 5. Running v7 (for the user; device steps are the user's)

**Before:**
1. Flash `stage2b-out\loader-payload-boot_a-full-v7.bin` to boot_a as before, with the usual nonce request.
2. expdb's first 4 KiB must still be zero (so a watchdog reset can dump).
3. Put the tablet on a stand and the camera parallel to the panel, with all four corners in the frame and no flash. **Start filming before the request.**
4. **Unplug the USB cable** as soon as the request (reboot) has been sent, so VBUS cannot turn a reset into power-off charging.

**Reading the screen** (top to bottom):

| You see | Meaning |
| --- | --- |
| Menu only, nothing else | UniXNU or DarwinBoot did not hand off (FD side) |
| Green band only | DarwinEnter ran. **Hang before the kernel's first instruction.** Next step would be the FD change (§2) |
| + blue band | K1: the kernel entered, MMU off, watchdog armed |
| + magenta band | K2: just before the MMU is enabled |
| + text below (yellow legend, white K lines) | K3 onwards; the kernel's screen log is alive |
| Right column scrolling white text | XNU's console (verbose boot) |
| Bottom yellow `LIVE t=… pulse=…` counting up | scheduler and timer alive, watchdog kicked |
| `LIVE` but t= and pulse= frozen | the kernel stopped scheduling; a watchdog reset should follow ≤ 31 s later |
| Red `STOPPED: <reason>` | deliberate stop: panic (message in the right column), 45 s stall, or 150 s limit. Watchdog off, screen frozen. **Photograph it** |
| Noise or flicker over readable text | the display path, not XNU (§3.4) |

**Photograph** the whole panel and then close-ups of each column, and note the time.

**Afterwards:**
- After a red STOPPED screen:
  - Hold Power + Volume Down for about 10 s (PMIC two-key shutdown), then power on normally.
  - Or Power + VolUp + VolDown, which brought v6 back.
  - DRAM is lost: the photo is the log.
- After a watchdog reset (black, then a double boot via AEE): in Android,
  1. copy `/sys/fs/pstore/pmsg-ramoops-0`;
  2. `dd` expdb (`skip=4 count=224`, 4 KiB blocks, as before);
  3. then clear expdb's head so the next dump can happen.
- In every case, also copy expdb's RGU records and the bootreason as for v6.

