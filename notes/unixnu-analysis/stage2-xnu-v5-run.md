# Stage 2 follow-up: the v5 device run (2026-11-29 10:51) and v6

Host only:
- No device access and no device writes; nothing was pushed.
- The Apple-derived files stay in `UniXNU-Build`, `stage2-out\` and `stage2b-out\`.
- Input: the coordinator's account of the run.
  - boot_a = `loader-payload-boot_a-full-v5.bin` `a406d1e5…`.
  - A green bar appeared, but no blue bar was noticed.
  - Then "large green noise at the top, the whole screen flickering", then dark.
  - No reset; a long press; no pmsg-ramoops-0.

## Summary

- **Only the payload changes in v6.** The boot chain (loader, FD) is unchanged.
  - The loader stays at 99f1bc4, and its hash is `a9f7e4cd…`, the same as v4 and v5.
  - The FD is also the same, `SILICIUM_UEFI-2b-alpha.fd` `d25704e2…`.
  - The boot_a image itself was rebuilt because it contains the payload.
- **The biggest new fact (QEMU)**: v6's kernel and payload were run from QEMU's FD (EL1) through DarwinBoot.
  - In a copy in which only the GIC address was replaced with virt's for QEMU, everything advanced in this order.
    1. Kernel entry
    2. `arm_init`
    3. Console
    4. IOKit
    5. AMFI ("Booted in a VM"). The external trust cache was also loaded.
    6. `bsd_init`
    7. md0 mounted as `/` with mockfs
    8. **Our own `/sbin/launchd` (pid 1) ran and kept printing a heartbeat every 10 seconds**
  - All of XNU's output and the K markers were left in ramoops's PMSG ring. **The RAM-disk root chain runs end to end on the host.**
  - If the payload is run as is (with MT6897's GIC address), it stops where ArmCpu reads the GIC. This is because QEMU does not have that GIC.
- **What happened to v5 on the real device**: ranked with supporting evidence.
  1. **It did not stop before the entry probe.**
     - The entry code (the probe code, `start_first_cpu`) is byte-identical to v4 except for address relocations.
     - The same v5 payload drew blue and purple bands in QEMU and advanced to IOKit.
     - We think the blue band was not seen either because it was missed or because it was overwritten by the later "green noise".
  2. **It is highly likely that the kernel went far past the SError and was running (or stuck) without panicking.**
     - v5's reset-after-panic works only on panic. The FD's SEC stops the watchdog, so a hang does not return automatically. A long press is a cold reset, so the logs vanished along with the DRAM.
     - In QEMU, XNU creates the console in graphics mode (K5d). After IOKit the console stops and draws not a single pixel by itself.
     - So the green noise, flickering and blackout are not XNU's text. They are the display path being disturbed on the MT6897 side.
     - There are 3 candidate causes. We cannot yet decide which.
       - ArmCpu reconfigured the GIC distributor
       - Power behavior at idle
       - An interrupt held by the firmware stopped
  3. Unlikely: the DT's panic region (not in the ADT, confirmed "none" in K5c), mapping ramoops early and with the wrong attributes, overlap with DarwinBoot's window or the framebuffer, and the kernel having grown by 16 KiB.
- **A path that leaves logs even on a hang (implemented in v6)**:
  - At the kernel entry (the start of `start_first_cpu`, MMU off), the **TOPRGU (0x1c00a000)** is set.
    - The 0x1c007000 in the request was wrong; MT6897's TOPRGU is 0x1c00a000 (consistent across the live DT, the UEFI map and the loader).
    - The values are those of the loader, which actually caused a reset in the fbdiag of 2026-11-27 (LENGTH 31 seconds, MODE key|0x81).
    - 60 seconds cannot be set. The LENGTH field is 11 bits, 31 seconds at most.
    - XNU does not kick this watchdog. So **a reset always happens 31 seconds after the entry**.
  - The flow after the reset (as recorded in PSTORE_ANALYSIS):
    1. AEE_LK runs as an abnormal boot.
    2. If the head of expdb is empty, kedump saves the whole pstore (including the PMSG ring) at expdb's 0x4000.
    3. After the PMIC cold reset, Android boots. LK restores the copy of expdb into DRAM, so it can also be read as `pmsg-ramoops-0`.
  - Cautions:
    - With this path the DDR reserve is cut. The copy in the fbdiag case had bit corruption.
    - In later tests, pmsg survived intact across a normal reboot. So we expect the corruption to be slight, but there is no proof.
  - The FD's SEC stops the watchdog. This setting is made at XNU's entry, after that, so there is no problem.
  - On a panic, as before, a PSCI warm reset is done after 15 seconds (before the watchdog).
- **Markers in v6 (all written to the PMSG ring)**:
  - Before DarwinBoot's jump: `DARWINBOOT: hand-off to the kernel`. This is an existing UEFI log, and the FD was not changed.
  - K1: kernel entry (written with physical addresses; the watchdog is also set here)
  - K2: right before the MMU is enabled
  - K3: after `arm_vm_init`. The ring is mapped here (much earlier than in v5).
  - K4 to K7: serial, console, search for the panic region, display mode
  - K8 to K13: `machine_startup`, `kernel_bootstrap`, the first thread, IOKit, `bsd_init`
  - All 46 stages of `bsd_init` are also kept.
  - The output hook was moved to the start of `console_write`. At v5's position, when the console stopped in graphics mode, later output was dropped.
- **Artifacts (v6)**:

  | Artifact | Value |
  | --- | --- |
  | kernel.macho | `28ef29ac…` |
  | payload.img | `c2300477…` |
  | `loader-payload-boot_a-full-v6.bin` | **`47cc84f6…`** |
  | `loader-payload-boot_a-v6.img` | `b704d1f2…` |
  | Size LK unpacks | **42,526,560 B** |

  - Tests: `verify_candidate.py` passed all 71 items. The QEMU loader paths passed payload 6, postfail, fault1, fault2 and the Android path.

---

---

## 1. Why v5 behaved differently from v4 (task 1)

### 1.1 What changed between v4 and v5 (measured; `logs/v6/` and §5 scripts)

| Item | v4 | v5 |
| --- | --- | --- |
| Boot-args (`unixnu.toml`) | `-v serial=3 debug=0x14e use_contiguous_hint=0 rd=md0 cpus=1` | the same, plus `hakios-prz=0x480f0000 hakios-prz-size=0x80000 hakios-panic-reset=20` |
| ADT | `d0b7b558…` | `74c43816…`. The same nodes; the random seed is new on every build. Neither has `/pram` or `embedded-panic-log-size` |
| RAM root, trust cache | `3d144941…`, `f2bbc322…` | identical |
| Kernel config | without DT_PANIC_REGION | `CONFIG_XNU_DT_PANIC_REGION=y`, plus the ramoops patch |
| Kernel layout | `__start` 0x…7414488, `start_first_cpu` 0x…741605c | **the same addresses**. `arm_init`, `PE_create_console` and `panic` moved by a few KiB. `__BOOTDATA` and the stacks (`excepstack_top`, `intstack_top`) moved +0x4000, because `boot_progress_panic_text` is in BSS |
| Entry probe code (`_start` .. +0x138: stages 1 and 2) | — | **byte-identical** |
| `start_first_cpu` .. +0x800 | — | identical except PC-relative targets (`adrp` of the stacks and of `arm_init`, `bl`/`b` to moved functions) |

So from DarwinBoot's branch to the blue band, v5 executes the same instructions on the same inputs as v4.
- The blue band is painted at the first instruction, MMU off, at the boot-args framebuffer address.
- Only the boot-args string is longer, and it is not read there.

### 1.2 What QEMU shows for the very same v5 payload (`stage2-out\qemu\v5\`)

- The stage-2b QEMU-GIC FD runs at EL1 (`71-qemu-xnu.sh`, the same setup as stage 2b's `70-qemu-fd.sh`).
  - The UEFI ring logs `DARWINBOOT: hand-off to the kernel`.
  - The framebuffer then has the **green, blue and magenta bands** (`fb-0030s.png`).
- XNU runs `arm_init`, maps the ring (`[HAKIOS-XNU] console -> ramoops zone …`), boots the VM and zones, and starts IOKit.
- It then panics in `ArmCpu::mapGic` + 0x444: "Kernel data abort", ESR 0x96000010 (external abort), FAR at GICR + 0xffe8.
  - Virt has no GIC at the ADT's MT6897 address 0x0c440000, so this is QEMU-only. On the device that address is the real GIC.
- The ring then holds the panic screen's frames, the page counts and the full register dump that `hakios_panic_finish` wrote.
- **The v5 diagnostics work as designed.** The v5 device run simply never reached a panic.

### 1.3 Ranked hypotheses for the device run

1. **The kernel did not stop before the probe. The probe drew, and the band was lost from view (most likely).**
   - The code is identical (§1.1), and the same image draws it in QEMU.
   - What the user saw at the top was "green noise" over the band area. In v4 the bands survived only because the panic screen keeps the top 1/8.
   - Not provable without a log.
2. **v5 got far past v4's stop, and then the system ran on or hung without a panic (likely).**
   - The SError cause is gone: there is no `movk #0x3c0f`.
   - The same kernel with a QEMU GIC reaches `launchd` (§3).
   - On the device ArmCpu meets the real GIC, so the next unknown is everything after IOKit's start.
   - v5 has **no reset path without a panic**:
     - the 20 s reset lives in the panic screen;
     - the FD's SEC switched TOPRGU off;
     - XNU has no MT6897 watchdog driver.
   - So the long press, a cold reset, lost the pmsg ring and even the UEFI log, as observed.
   - XNU itself does not draw: K5d shows the console comes up in *graphics* mode. After IOKit starts it is paused (`gc_pause` sets `disableConsoleOutput`), and in QEMU the framebuffer keeps the UEFI menu under the bands until the panic screen (`v6-qemugic\fb-*.png`).
   - **So the green noise, the flicker and the dark screen are not XNU's console.** They point at the display path itself. The candidates, open until v6's ring shows how far the kernel got:
     - (a) ArmCpu reprogramming the GIC distributor and redistributor that LK, ATF and GenieZone configured: groups, routing, priorities. That could silence firmware-owned interrupts.
     - (b) Idle and power behaviour once the boot CPU sits in WFI with nothing else running (SPM/MCDI, DRAM self-refresh starving the scan-out).
     - (c) A prelinked kext (ApplePMGR, IOMobileGraphicsFamily, AppleARMPlatform…) touching something. They match ADT nodes we do not have, so this is unlikely.
3. **A bad DT panic region (unlikely).**
   - The ADT has no `/pram`, so `check_for_panic_log()` returns at once.
   - In QEMU K5c prints "no panic region (none in the ADT)".
   - XNU logs `debug_log_init: Error!! gPanicBase is still not initialized`, which is harmless.
4. **The ramoops mapping too early or with the wrong attributes (unlikely).**
   - `ml_io_map(0x480f0000, 0x80000)` gives Device memory, outside DarwinBoot's window, at a PA the UEFI map reserves (PStore, uncached).
   - It works in QEMU, and the bytes there are exactly what Android's ramoops reads.
5. **An overlap of the window with pstore or the framebuffer (excluded).**
   - DarwinBoot allocates its 256 MiB only from EfiConventionalMemory. PStore (0x48090000..), the "Boot Ramdisk" and the framebuffer (0xfc16f000..) are Reserved.
   - The kernel grew by 16 KiB, and the payload image is unchanged in size.
6. **Framebuffer writes by the new code (excluded).** The only new writes are to the ring (0x480f0000), apart from the panic screen, which did not run.

## 2. A log path that survives a hang (task 2)

**Evidence** (`docs\PSTORE_ANALYSIS.md`, `notes\pstore-analysis\reviewer-report.md` and `reviewer-report.txt`):
- **The TOPRGU watchdog resets this tablet when armed from EL1.** fbdiag on 2026-11-27 armed it with `LENGTH = ((31·32768/512)<<5)|8`, `RESTART = 0x1971`, `MODE = 0x22000000|0x80|0x1`; the code is still `mtkloader.c:2493-2507`.
  - LK logged `wdt_isr`, an abnormal boot and `wdt_status 0x5`.
  - Note: `wdt_reset()` says a TOPRGU *software* reset (SWRST) from EL1 did not work. A timeout did.
- **After an abnormal reset**, the preloader jumps to **AEE_LK (0x7E000000)**.
  - AEE_LK runs kedump and adds `SYS_PSTORE_RAW[1] e0000/e0000@4000`, i.e. DRAM 0x48090000..0x48170000 into expdb at 0x4000, with `KEDUMP_CRC` at 0xe4000.
  - It does this **only if expdb's header is not already valid** ("skip due to expdb has data").
  - It then does a PMIC cold reset. The next normal boot goes LK → our loader → Android, which is the double boot.
- **On that normal boot LK restores the record into DRAM 0x48090000** (`mboot_params_should_restore`). Android then shows it as `/sys/fs/pstore/pmsg-ramoops-0`, and `dd` of expdb gives the raw copy.
- **Data quality.**
  - Both watchdog boots ran with `DDR_RESERVE: 0` (full mem_init, 398 ms).
  - The one sample from 11-27 was partly decayed.
  - But the 11-28 test showed that a normal reboot, also with DDR_RESERVE 0, kept the pmsg ring intact. Which reset decayed the 11-27 sample is not known (reviewer).
  - Expect the ring to be mostly readable, not guaranteed.
- **The SEC watchdog disable** writes `MODE = key` once, early in the FD. Arming happens much later, at XNU's entry, so the order is right.
  - Nothing between XNU's entry and the reset touches TOPRGU: the UEFI watchdog is a software timer, and the ADT has no `wdt` node for AppleARMWatchdogTimer.
- **The address is 0x1c00a000, not 0x1c007000.** The live tree has `/soc/watchdog@1c00a000`, our soc toml has `toprgu = 0x1c00a000` ("moved from 0x10007000"), our UEFI map has "WatchDog Timer 0x1C00A000", and the loader uses `HAKIOS_SOC_TOPRGU 0x1c00a000`.
- **60 s is not possible.** The LENGTH field holds 11 bits in units of 512/32768 s, so the maximum is 31 s, as Linux's `mtk_wdt` and our loader clamp it.

**Where to arm it: the kernel entry (payload only).** `start_first_cpu`, MMU off: four stores to TOPRGU and a `dsb`, followed by marker K1.

| Place | Boot-chain change? | Covers a hang in | Verdict |
| --- | --- | --- | --- |
| Loader (before the FD) | yes (loader) | UEFI, DarwinBoot, XNU | Not possible as is: the FD's SEC disables TOPRGU after the loader. It would need an FD change too. |
| FD: ExitBootServices / DarwinBoot | yes (FD) | DarwinBoot after ExitBootServices, XNU | It covers only the few instructions between DarwinBoot's green band and XNU's entry beyond the kernel option. Not worth an FD rebuild now. |
| **XNU entry (start.s)** | **no** | everything from the kernel's first instruction | **Chosen.** One store sequence, physical addresses, nothing to parse. |

**Read-back procedure after a v6 run that does not come back by itself.** If it panics, it comes back by itself after 15 s through PSCI, a warm reset; pmsg is then directly in DRAM, as in stage 1d.

Before the run:
1. Check that expdb's first 4 KiB are zero. If they are not, kedump skips the dump. SCREEN.md last said zero, and the v5 cold boot wrote nothing.

After the run, the board resets itself 31 s after XNU's entry (AEE_LK, then a second reboot). Then, in Android:
1. Save the restored ring: `su -c 'cat /sys/fs/pstore/pmsg-ramoops-0' > pmsg.txt`.
2. Save the raw record: `su -c 'dd if=/dev/block/by-name/expdb bs=4096 skip=4 count=224 of=/sdcard/pstore-raw.bin'`. pmsg starts at offset 0x60000 = 0x480f0000 − 0x48090000.
3. Check it against `KEDUMP_CRC` (expdb 0xe4000). The pstore-analysis notes give the format.
4. **Then clear expdb's first 4 KiB again.** Otherwise LK restores this snapshot on every boot, and the next dump is skipped.

The restored snapshot cannot re-trigger UEFI: the loader wiped the request in the live pmsg bytes before it started the FD.

## 3. Diagnostics in v6 and what QEMU shows (tasks 3 and 4)

All markers go into the pmsg ring (DBGC, 0x480f0000, 0x80000), the zone the loader leaves alone.
- `[HAKIOS-XNU] Kn …` lines, written through the device mapping (no cache) after K3.
- Before K3 they are written physically with the MMU off (Device), so they reach DRAM directly.

| Marker | Where | How |
| --- | --- | --- |
| `DARWINBOOT: hand-off to the kernel` | DarwinBoot, last line before ExitBootServices | the UEFI's existing ring logging (no FD change) |
| K1 | `start_first_cpu`, first instructions; **TOPRGU armed here** | `hakios_early_mark` (assembly, physical, x9–x17 only) |
| K2 | just before `SCTLR_EL1` (MMU and caches on), boot CPU only | the same |
| K3 | `arm_init`, right after `arm_vm_init`: **the ring is mapped here** (`ml_io_map`'s early path); before, it was in `PE_create_console` | C |
| K4, K5, K5b/K5c/K5d, K6, K7 | `serial_init`, `PE_create_console`, the panic-region lookup and its result, text or graphics console, `PE_init_printf` | C |
| K8–K13 | `machine_startup`, `kernel_bootstrap`, `kernel_bootstrap_thread` (where v4 stopped), `PE_init_iokit` before and after, `bsd_init` | C |
| `bsd_init: …` (46 steps) | `bsd_init_kprintf` (normally a no-op) | C |
| every console byte | hook at the **entry** of `console_write` and `console_write_unbuffered`, before their `disableConsoleOutput` test | C |
| panic | the panic screen, then `hakios_panic_finish`: frames, pages, message; PSCI reset after `hakios-panic-reset=15` | as v5 |

**The v5 hook lost output.** The ring hook used to sit in `_cnputc`, below `console_write`'s `disableConsoleOutput` test. The first v6 QEMU run showed that the graphics console is paused after IOKit starts, and from then on every printf was lost. That is why the hook moved.

### QEMU runs (`stage2-out\qemu\`; `71-qemu-xnu.sh`, `72-qemu-payload.sh`; FD = stage 2b's QEMU-GIC test FD, EL1, 8 GiB)

| Run | Result |
| --- | --- |
| v5 payload as built (`v5\`) | Bands green, blue and magenta. Console and IOKit. Panic in `ArmCpu::mapGic` (no GIC at the MT6897 address in virt). The panic text, frames and registers are in the ring. |
| **v6 payload as built** (`v6\`) | `DARWINBOOT: hand-off` → K1 (watchdog: writes to 0x1c00a000 are dropped in virt) → K2 → K3 … K12 in order. Then the same QEMU-only ArmCpu GIC panic, and the finish hook's lines. |
| **v6 kernel and payload with a QEMU-only ADT** (`v6-qemugic\`; only GICD 0x08000000, GICR 0x080a0000 and the 62.5 MHz timer changed; **never for the device**) | K1…K13, then the 46 `bsd_init` steps; AppleImage4; AMFI "Booted in a VM"; "loaded external trust cache module: 0"; `BSD root: md0`; mockfs; `load_init_program: attempting to load /sbin/launchd`; **`HAKIOS-INIT: /sbin/launchd (pid 1) is running from the mockfs RAM-disk root (md0) on TB375FC`** and a heartbeat every 10 s until the run stopped. gdb samples: the CPU idles in `processor_idle`/`ml_get_timebase`, `armcpu_timer_interrupts` rising (0x413c → 0x429b in 6 s of guest time). |

What QEMU cannot show:
- MT6897 itself: the real GIC with LK/ATF/GZ ownership, the display path, SPM idle.
- The TOPRGU reset and the AEE_LK/kedump chain.
- The PSCI reset (virt with EL1 only uses HVC, so the SMC in `hakios_panic_finish` does not reset there).

## 4. v6 build (task 4)

**What changed** (all in `stage2-out\device-tb375fc-17\`):
- `patches/xnu/hakios-ramoops-console.patch` (7 files, +306/−3; made by `patches/make-hakios-ramoops-console.py`):
  - `start.s`: watchdog, K1, K2, `hakios_early_mark`;
  - `arm_init.c` and `startup.c`: K3–K13;
  - `pe_init.c`: ring init callable from `arm_init`, and `hakios_mark`;
  - `serial_console.c`: the hook moved to `console_write`;
  - `bsd_init.c`: the stage notes;
  - `sleh.c`: ESR and FAR (from v5).
- `board.toml`: `hakios-panic-reset=15` (was 20), so a panic resets before the 31 s watchdog.

**Kernel** (`./unixnu build kernel`, 446 s): **`28ef29ac507b94b72da261e0aa9cdc5c0d1a2823d637a9fc96df245ddc99563f`**, 51,007,488 B.
- The native kernel is `069ffb94…`.
- `__start` moved one page (0x…7415488), because the new assembly lives in start.s's `.text`. The patcher rebases from LC_UNIXTHREAD.
- The first v6 build (`088d3f0a…`, hook in `_cnputc`) was replaced after the QEMU finding above.

**Payload:**
- payload.img **`c2300477…`**; payload kernel `bb566f4e…` (panic screen 0xa17 bytes at 0x…74155c0); ADT `affe00c0…`.
- RAM root and trust cache unchanged.
- The QEMU-only copy is `/root/stage2/payload-v6-qemu.img` `fc8c3ae4…`. It stays in the distro and is never for the device.

**boot_a** (Ubuntu-24.04, `stage2b-out\fd\sources\65-candidate-v6.sh`): loader `99f1bc4` rebuilt to the same `a9f7e4cd…`; FD `d25704e2…` unchanged; chainboot with `--uefi-trim --uefi-payload-codec lzma`.

| File | Bytes | SHA-256 |
| --- | --- | --- |
| **`loader-payload-boot_a-full-v6.bin`** (vbmeta at 0x140e000) | 67,108,864 | **`47cc84f6271b0d41bab1a6e1ded43b8a498c206d5c487a96b67a6616b7bd50cf`** |
| `loader-payload-boot_a-v6.img` (kernel field 21,021,504 B gz → **42,526,560 B** inflated, below 54,231,360) | 21,028,864 | `b704d1f21d023e36fae3c29ef6312c6e444044adfd031e9e4e00d95d7773213e` |
| `mtkloader-payload-v6.bin` (= v4 and v5) | 66,124 | `a9f7e4cd926cbc5363c43d48089b806648492db8778cf1737c2c96f79a779c67` |

**Tests:**
- `verify_candidate-v6.txt`: **ALL PASSED, 71 checks**.
- QEMU loader cases (`66-qemu-v6.sh`, `stage2b-out\logs\v6\`):
  - `uefi-payload` 6/6; in good, "0x4000000 bytes at 0x66f00000 == the payload FAT, byte for byte (sha256 c2300477…)";
  - `uefi-payload-postfail`;
  - `uefi-payload-fault` FAULT=1 and FAULT=2;
  - `uefi-payload-android`.
  - All passed.

## 5. What the next run should show

Write only `loader-payload-boot_a-full-v6.bin` (`47cc84f6…`), read it back and compare the hash. Check that expdb's head is zero.

| Outcome | What happens | Where the log is |
| --- | --- | --- |
| XNU panics within ~16 s of its entry | The panic screen is drawn (photograph it), then after 15 s a **warm reset**; the next boot is Android | `/sys/fs/pstore/pmsg-ramoops-0`: UEFI log, K-markers, console, panic |
| XNU hangs, or runs normally | **31 s after its entry, a watchdog reset** → AEE_LK → kedump → cold reset → Android (a double boot) | the same file, restored by LK from expdb, and the raw record in expdb at 0x4000 |
| Nothing at all is reset after a minute or more | The hang is before the kernel entry (DarwinBoot), or the watchdog did not arm. Only then a long press (cold, log lost) | — |

The last K-marker in the ring says where it stopped. If it reached `HAKIOS-INIT`, the device boots to user space, and the display effects are a separate MT6897 issue.

## 6. Files

| Path | Content |
| --- | --- |
| `stage2-out\kernel-v6\`, `stage2-out\payload-v6\` | Kernel (native, prelinked, .config), payload (img, json, toml, ADT, the payload's kernel) |
| `stage2-out\logs\v6\` | Kernel and payload build logs, framework logs |
| `stage2-out\qemu\` | `71-qemu-xnu.sh`, `72-qemu-payload.sh`, `73-run-v6.sh`; `v5\`, `v6\`, `v6-qemugic\` (ring.txt, framebuffer PNGs, gdb samples) |
| `stage2b-out\` | `loader-payload-boot_a-full-v6.bin`, `-v6.img`, `mtkloader-payload-v6.bin`, `verify_candidate-v6.txt`, `fd\sources\65-candidate-v6.sh`, `66-qemu-v6.sh`, `logs\v6\` |
