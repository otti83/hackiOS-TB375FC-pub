# Stage 2 follow-up: the first real-device XNU boot (2026-11-29 02:32) and the v5 fix

Analysis only:
- No device access and no device writes; nothing was pushed.
- The Apple-derived files (kernels, payloads, boot images) stay in `UniXNU-Build`, `stage2-out\` and `stage2b-out\`.
- Input: `logs\stage2b-v4-uefi-xnu\SCREEN.md`. The device ran boot_a = `loader-payload-boot_a-full-v4.bin` (`d1710a8f…`), the FD `SILICIUM_UEFI-2b-alpha.fd` and the stage-2 payload `f782847b…` (kernel `722db2b3…`).

## Summary

- **The screen was drawn by the payload's panic screen**.
  - The code is the framework's `scripts/xnu-panic-screen.c`. `patch-xnu-entry-probe.py` embeds it in the copy of the kernel that goes into the payload and intercepts `panic()`.
  - The green band was drawn by DarwinBoot just before it jumped to XNU. The blue band is stage 1 of the entry probe (kernel entry, MMU off).
  - The stage 2 magenta band starts at 1/8 of the height. The panic screen clears everything from 1/8 downwards, so the band was painted over.
  - The text `Unhandled implementation specific error` is printed by XNU's `osfmk/arm64/sleh.c:399` (`arm64_implementation_specific_error`).
    - The path is `sleh_serror` → `arm64_platform_error`. It means an **SError (asynchronous external abort)** that neither the PE side nor the CPU side handled.
    - Stock XNU does not print ESR and FAR.
  - `pages`/`free` are `vm_page_pages` (0xbc47 = 48,199 pages = 188 MiB) and `vm_page_free_count` (0xba87) at panic time.
    - Only 448 pages (1.75 MiB) were in use, so this was **very early in boot**.
- **Frame resolution**:
  - DarwinBoot applies no slide (no KASLR). The addresses on the screen were the link-time addresses as they are.
  - How this was checked: the instruction just before each of the four return addresses is the matching call.
  - All four lie inside the XNU kernel's own `__TEXT_EXEC`, not in a kext (`__PLK_TEXT_EXEC`).

  | Return address | Meaning |
  | --- | --- |
  | `fffffff007413aec` | inside `sleh_serror`, just after `bl _panic` |
  | `fffffff0074116f0` | `fleh_serror+0x14`, just after `bl sleh_serror` |
  | `fffffff0074174cc` | `ml_set_interrupts_enabled_with_debug+0x34`. At the `msr DAIFClr, #0x7` at 0x…74e4 the A/I/F masks were cleared, and a pending SError was taken at that moment |
  | `fffffff007416498` | `Call_continuation+0x38`, just after the call by which the first thread enables interrupts |

- **Cause (almost certain)**: `CONFIG_XNU_DT_PANIC_REGION` was not set.
  - Because of this, the BCM2837 machine layer, in `check_for_panic_log()` inside `PE_create_console`, mapped the panic log address **0x3C0FC000**, which is fixed for the Raspberry Pi, with write-combine and ran `bzero` over 16 KiB (confirmed in the disassembly).
  - On MT6897 there is neither RAM nor a device at this address. DRAM starts at 0x40000000, and the live DT has no node anywhere in 0x20000000 to 0x40000000. The write ends in a bus error, reported as an SError.
  - Interrupts and SError are masked at that point, so the exception stays pending. It is taken in `fleh_serror` at the moment the first thread clears DAIF. This matches the screen exactly.
  - UniXNU's fuxi record (oddlylabs e901139) in the framework documents the same symptom fixed with the same setting. Section 3 explains why the other candidates do not fit.
    - GIC: not touched yet.
    - GenieZone traps: they would be synchronous exceptions.
    - PMU/AMU: they would be synchronous exceptions.
    - `cpus=1`: not involved.
- **Fix (v5)**:
  1. Added `CONFIG_XNU_DT_PANIC_REGION=y` to `configs/tb375fc_defconfig`. The new kernel has no instruction left that builds 0x3c0f.
  2. For diagnostics, added the kernel patch `patches/xnu/hakios-ramoops-console.patch`.
     - It appends every character of the XNU console to the DBGC ring in the ramoops **PMSG zone 0x480f0000** (0x80000), continuing the UEFI log.
     - It does not use the CONSOLE zone 0x480af000, because the loader runs `plog_reset()` on every boot (`mtkloader.c:4309`).
     - The SError panic text now prints ESR and FAR.
     - It is enabled only by the boot-args `hakios-prz=0x480f0000 hakios-prz-size=0x80000 hakios-panic-reset=20`.
  3. Overrode the panic screen on the device side (`scripts/xnu-panic-screen.c`).
     - After drawing the screen it calls the kernel's `hakios_panic_finish()`. This function writes the frames, the page counts and the panic text to the ring.
     - **After 20 s it issues a PSCI SYSTEM_RESET (warm)**, so a long press is not needed. DRAM survives, Android boots next, and the ring can be read at `/sys/fs/pstore/pmsg-ramoops-0`.
- **Artifacts (v5)**: all of the following values are measured.

  | Artifact | Value |
  | --- | --- |
  | kernel.macho | `d8a0f647…` (51,007,488 B, 30 kexts) |
  | payload.img | `abfe3c00…` |
  | Loader | `a9f7e4cd…`, same as v4 |
  | `loader-payload-boot_a-full-v5.bin` | **`a406d1e5…`** (vbmeta at 0x1407000) |
  | `loader-payload-boot_a-v5.img` | `7f6ad7f4…` |
  | Size LK inflates | **42,500,736 B** (within the limit of 54,231,360 B) |

  - Tests: `verify_candidate.py` passed all 71 checks. The QEMU loader-path results are in §6.
- **What to look at in the next device test**: summarised in the "Next device test" section at the end.

## 1. Which code drew the screen

| Element | Source |
| --- | --- |
| Green band, top 1/16 | DarwinBoot, just before the branch to the kernel (`docs/guide/boot.md` "panel diagnostics") |
| Blue band, 1/16..2/16 | Entry probe stage 1: kernel entry, MMU off (`scripts/patch-xnu-entry-probe.py`). The payload was built with `--panic-screen --no-reset`, so stages 1 and 2 are in the kernel. |
| Magenta band (stage 2, just before the MMU is on) | It lies at 2/16 = h/8. The panic screen clears everything from `g.h / 8` downwards (`xnu-panic-screen.c:240-247`), so it was painted over. Its absence proves nothing. |
| Text, `frames`, `pages=`, `free=` | The payload panic screen, `scripts/xnu-panic-screen.c`. `patch-xnu-entry-probe.py` builds it freestanding into the padding after `_start` of the payload's copy of the kernel, and redirects `panic()` and the common panic funnel to it. It prints the format string, the frame-pointer chain (`lr | 0xffffff8000000000`), then `vm_page_pages` and `vm_page_free_count`, and parks in `wfe`. |
| "Unhandled implementation specific error" | XNU `osfmk/arm64/sleh.c:399`, `arm64_implementation_specific_error()` → `panic_plain()`. It is reached from `arm64_platform_error()`, when neither `PE_handle_platform_error()` nor `cpu_data->platform_error_handler` handles the error. That function is called from `sleh_serror()` (an SError) and from `sleh_synchronous` (a synchronous external abort or parity error). The frames show `fleh_serror`, so this was an **SError**. XNU prints no ESR or FAR here. |
| `pages=0xbc47` | 48,199 pages of 4 KiB = 188 MiB managed. That is DarwinBoot's 256 MiB window minus the 51 MB kernel and boot data. |
| `free=0xba87` | 47,751 free: only **448 pages (1.75 MiB)** were in use, so the panic came at the very start of the first kernel thread. |

## 2. Frames, slide and kexts

- **No slide.** DarwinBoot `3c75734` has no KASLR: there is no `slide`/`virtBase` handling in `DarwinBoot.c`, and the kernel runs at its link address.
- The screen prints return addresses. Each one, looked up in the unstripped kernel (`stage2-out\kernel\mach.development.bcm2837.unstripped.noctf`, host LLVM 18 `llvm-nm`/`llvm-objdump`; the prelinked `kernel.macho` has the same `__TEXT_EXEC`), follows exactly the call the chain implies. That is only possible with slide 0.

| # | Return address | Symbol | Instruction before it |
| --- | --- | --- | --- |
| 0 | `fffffff007413aec` | the end of `sleh_serror`. `nm` names the next symbol, `mach_syscall_trace_exit`, because `panic` does not return | `fffffff007413ae8: bl _panic` (the inlined `panic_plain("Unhandled implementation specific error")`) |
| 1 | `fffffff0074116f0` | `fleh_serror+0x14` | `fffffff0074116ec: bl _sleh_serror` |
| 2 | `fffffff0074174cc` | `ml_set_interrupts_enabled_with_debug+0x34` (the saved LR of the interrupted code) | `bl _get_preemption_level`; the next interrupt-enable is `fffffff0074174e4: msr DAIFClr, #0x7`, which clears **A**, I and F |
| 3 | `fffffff007416498` | `Call_continuation+0x38` | `fffffff007416494: bl _ml_set_interrupts_enabled` (x3 ≠ 0: a new thread enables interrupts) |

- **Kexts.** All four addresses lie in the XNU kernel's own `__TEXT_EXEC` (0xfffffff007238000..0xfffffff0079e4000). None is in a prelinked kext (`__PLK_TEXT_EXEC` 0xfffffff004920000..0xfffffff005ca0000).
- **What the chain means.**
  - The boot CPU ran `arm_init` and `kernel_bootstrap` with DAIF masked.
  - It created the first thread, whose `Call_continuation` calls `ml_set_interrupts_enabled(TRUE)`.
  - The `msr DAIFClr, #0x7` unmasked SErrors, and an SError that was **already pending** was taken at once.

## 3. Root cause

**What ran before the SError and touched memory that is not there.**
- `arm_init` (xnu `d8b80295`) calls `PE_create_console()` early. Without `CONFIG_XNU_DT_PANIC_REGION`, `check_for_panic_log()` takes the BCM2837 branch: `#if defined(PLATFORM_PANIC_LOG_PADDR) && !XNU_DT_PANIC_REGION`, with `PLATFORM_PANIC_LOG_PADDR 0x3c0fc000` and size 16 KiB (`pexpert/arm64/BCM2837.h:68-69`).
- The v1 kernel does exactly this:
  - `fffffff0079a2014 mov w0,#0xc000; movk w0,#0x3c0f,lsl #16; mov w1,#0x4000; bl _ml_io_map_wcomb`;
  - then `bl _printf`;
  - then `bl _bzero`, over 16 KiB.
- On MT6897, 0x3C0FC000 is neither RAM nor a device:
  - DRAM starts at 0x40000000 (live tree `/memory`; our UEFI map starts there too);
  - the live FDT has no node at all between 0x20000000 and 0x40000000;
  - the SoC's I/O blocks are 0x0c000000..0x20000000 (`soc/mt6897.toml`).
- Write-combined stores to such an address end in a bus error that the core reports **asynchronously**, as an SError.
  - DAIF.A is masked during `arm_init`/`kernel_bootstrap`, so the SError stays pending.
  - It is taken at the first unmask, which is §2's `Call_continuation`.
- The framework has seen this before. The fuxi record (`docs/.vitepress/device-records/fuxi-oddlylabs.toml`, "memory" and "cpu") traced the same `PE_create_console` access to 0x3C0FC000 on SM8550:
  - "with CONFIG_XNU_DT_PANIC_REGION and no other kernel change (e901139) the boot reaches bsd_init";
  - and its unexplained later reset "an asynchronous fault would fit".
- **Our tb375fc_defconfig came from tb365fc's bootstrap.** That one does not set the option. camellia (MT6833) does.

**The other candidates, and why they do not fit.**
- **GIC.** ArmCpu maps and programs the GIC from IOKit, well after the first thread starts; the ADT's arm-io window was not even mapped yet. Our GICD/GICR values are proven (fbdiag, billyham07).
- **GenieZone traps (HCR_EL2).** A trapped system-register access, a PMU/AMU access or an implementation-defined register traps to EL2. GZ then either emulates it or injects an *undefined instruction*: a synchronous exception (ESR EC 0x00 or 0x18), not `fleh_serror`.
- **ARMv9 features (A510/A715).** These give synchronous undefined-instruction faults. An MTE tag check would be synchronous too, and MTE is not enabled.
- **`cpus=1`.** Only the boot core exists. ArmCpu's CPU_ON code runs much later in IOKit, and no IPI or GIC access had happened.
- **SError inherited from the UEFI/loader.** This is less likely, but not excluded by this evidence. ArmPkg's CPU DXE normally unmasks asynchronous aborts (not checked in our tree), and the stage-1d FD reset and logged on every exception it took. If v5 still shows an SError, its ESR (now printed) and the ring's last UEFI lines settle it.
- The only remaining window is ExitBootServices → `PE_create_console`. In it, the BCM2837 panic-log access is the one MMIO-like access to an address that does not exist on this board. So the fix is aimed at it. The v5 diagnostics will show the ESR, and will show how far boot gets if anything else appears.

## 4. Fix and diagnostics (v5)

| Change | File | Effect |
| --- | --- | --- |
| `CONFIG_XNU_DT_PANIC_REGION=y` | `stage2-out\device-tb375fc-17\configs\tb375fc_defconfig` | `check_for_panic_log()` uses only an ADT `/pram` node with `/chosen/embedded-panic-log-size`. Our ADT has neither, so no panic region is mapped. Checked in the v5 kernel: no `movk …#0x3c0f` anywhere; `PE_create_console` does only `SecureDTLookupEntry("pram")`. |
| `hakios-ramoops-console.patch` (made by `patches\make-hakios-ramoops-console.py`; 3 files, +190/−2), listed in `patches/xnu/series` | `pexpert/arm/pe_init.c`, `osfmk/console/serial_console.c`, `osfmk/arm64/sleh.c` | (a) `hakios_prz_init()` at the start of `PE_create_console`: when `hakios-prz=` is given, it `ml_io_map`s the zone as device memory, so every byte reaches DRAM without cache maintenance. It appends to a valid "DBGC" ring (sig, start, size, data: Linux `persistent_ram_buffer`, ecc 0), resets an invalid one, and writes a banner. (b) `_cnputc`, the funnel of printf/kprintf to the console, also calls `hakios_prz_putc()`. (c) The SError panic reads `… error: ESR 0x%x FAR 0x%lx`. (d) `boot_progress_panic_text[2048 + 64]` plus an area after its text: `{magic "HKPZ", reset_seconds, ring va/size/pa, finish}`. |
| `hakios_panic_finish(fmt, args)` | same patch | Called by the panic screen once it has drawn. It appends the frame chain, `vm_page_pages`/`vm_page_free_count`, then the panic message (formatted with XNU's `_doprnt`; done last, because formatting reads the arguments). It then waits `hakios-panic-reset` seconds on CNTPCT/CNTFRQ and issues **PSCI SYSTEM_RESET** (`0x84000009`, SMC, as our loader and UEFI do). |
| Panic-screen override | `stage2-out\device-tb375fc-17\scripts\xnu-panic-screen.c` (the device's `scripts/` is copied over the framework's in the build tree) | Identical drawing. After drawing it calls `area->finish(fmt, args)` (tail call), else it parks as before. To fit the 0xa30-byte padding after `_start` (the patcher checks it), the screen no longer copies text into PANIC_TEXT; the kernel formats the message. Size 0xa17. |
| Boot-args | `board.toml` `[payload] kernel_args` | `hakios-prz=0x480f0000 hakios-prz-size=0x80000 hakios-panic-reset=20`, on top of v1's. |

**Why the PMSG zone, not the console zone 0x480af000.**
- The loader runs `plog_reset()` on every normal boot (`mtkloader.c:4309`) and then writes "boot: Android". That is why `SCREEN.md` saw only "boot: Android".
- So the console zone is wiped before Linux can read it.
- The PMSG zone 0x480f0000 is our UEFI's log ring (stage 1c), and the loader only wipes request tokens in it. XNU appends to the UEFI's text, which gives one log: loader request → UEFI → DarwinBoot → XNU.
- Android shows the ring as `/sys/fs/pstore/pmsg-ramoops-0`, as stage 1d read it with `strings … | grep -A600 HAKIOS-UEFI`.

**Why a reset after 20 s.**
- `PSTORE_ANALYSIS.md`: a normal warm reboot keeps the pstore region in DRAM, once expdb's head is clear; `SCREEN.md` says it still is.
- A long press on power is a cold reset (PMIC), which loses DRAM. That is what happened on 2026-11-29.
- PSCI SYSTEM_RESET is the warm reset our loader and UEFI already use.
- The 20 s leave time for a photograph of the panic screen.

**Not changed:**
- `cpus=1`. To drop it, the E+P topology also needs MAX_CPU_CLUSTERS 2 (UniXNU-sheng `zzyf-sheng-amp.patch`), plus ArmCpu's `sheng-smp=1 armcpu-spi-ipi=1 armcpu-self-ipi=1`, as the fuxi record shows. Otherwise `ml_parse_cpu_topology` asserts.
- `vmm-present`.
- The trust cache and the RAM-disk root.

## 5. Build (UniXNU-Build; logs `stage2-out\logs\v5\`)

1. `python3 patches/make-hakios-ramoops-console.py /root/stage2/xnu-hakios`. The input is a copy of the fully patched work tree, committed as the baseline. Then `git diff`, which gives `patches/xnu/hakios-ramoops-console.patch`.
2. `./unixnu defconfig tb375fc_defconfig` and `./unixnu build kernel -j 4`: rc 0, 501 s. The series is 59 patches + the 2 SoC patches + `hakios-ramoops-console.patch`.
   - Native kernel: 18,163,984 B, `776975fd…`.
   - `kernel.macho`: 51,007,488 B, **`d8a0f647…`**. Again 30 components and 69,294 bindings.
   - Two earlier v5 builds were discarded while the screen was made to fit: `5a63da17…` and `932b60f4…`. The final one is `d8a0f647…`.
3. `./unixnu build payload --owner-trust-cache rootfs-out/trustcache.bundle --data-ramdisk rootfs-out/root.img --unique-chip-id <seed> --uefi <stage-1d Mu-Silicium>`: rc 0.
   - The patcher says: "stage 1 blue bar, stage 2 magenta bar, no reset probe, panic screen (0xa17 bytes …)".
   - payload.img **`abfe3c00…`**; payload kernel `0d2f0940…`; ADT `74c43816…`; the same RAM root and trust cache as v1.
4. Checked in the binaries:
   - `hakios_panic_finish` contains `mrs CNTFRQ_EL0`, the `CNTPCT_EL0` loop, `movk w0,#0x8400,lsl#16; smc #0`, and `bl __doprnt`.
   - The payload's panic screen compares the magic 0x5a504b48 at `boot_progress_panic_text + 0x800` and tail-calls `finish` with x0/x1 = fmt/args.

## 6. Loader image v5 (Ubuntu-24.04; `stage2b-out\fd\sources\63-candidate-v5.sh`, `64-qemu-v5.sh`)

- The loader is unchanged: `mt6897-uefi` @ `99f1bc4`, rebuilt to the same `a9f7e4cd…`.
- The image is built with the same `chainboot.py --uefi FD --uefi-trim --uefi-payload payload-v5 --uefi-payload-codec lzma`, then `avbfooter.py`.

| File | Bytes | SHA-256 |
| --- | --- | --- |
| **`loader-payload-boot_a-full-v5.bin`** (vbmeta 1,664 B at 0x1407000, footer v1.0) | 67,108,864 | **`a406d1e5344aa68f0a80d189533700661a3262a46d16bd0eb12226eb250563b7`** |
| `loader-payload-boot_a-v5.img` (kernel field 20,995,795 B gz → **42,500,736 B** inflated, below 54,231,360) | 21,000,192 | `7f6ad7f4e439d8f5206334411fe6e251d9ac0258740a49c43f0f1cc5158d92ad` |
| `mtkloader-payload-v5.bin` (= v4) | 66,124 | `a9f7e4cd926cbc5363c43d48089b806648492db8778cf1737c2c96f79a779c67` |

- `verify_candidate-v5.txt`: **ALL PASSED, 71 checks**, display variant -alpha.
QEMU (`64-qemu-v5.sh`; `UEFI_CODEC=lzma UEFI_TRIM=1`, FD `SILICIUM_UEFI-2b-alpha.fd`, payload v5; logs in `stage2b-out\logs\v5\`):

| Case | Result |
| --- | --- |
| `uefi-payload` (good, noflag, noinitrd, badmagic, badcrc, badlzma) | **all 6 passed**. In good: "0x4000000 bytes at 0x66f00000 == the payload FAT, byte for byte (sha256 abfe3c00…)"; the cells patched to 0x66f00000..0x6af00000; the trimmed FD equal byte for byte at 0x40000000; x0 = 0x47c80000; the nonce written once |
| `uefi-payload-postfail` | passed: reset with the nonce recorded; the replay boots Android ("nonce already taken") |
| `uefi-payload-fault` FAULT=1 and FAULT=2 | both passed: PSCI reset, then Android on the replay |
| `uefi-payload-android` | the stock 6.1.78 banner |

What QEMU cannot show: XNU itself on MT6897, the SError path, the ramoops ring and the reset from the panic screen. The loader cases only prove that the v5 payload reaches 0x66f00000 intact.

## Next device test (v5): what to look at

1. Write only `loader-payload-boot_a-full-v5.bin` (64 MiB, `a406d1e5…`). After writing, read it back and compare the hash.
2. Before booting, check that the first 4 KiB of expdb are still zero. Otherwise LK overwrites pstore with an old dump.
3. What the screen shows depends on how far boot gets.
   - If XNU gets further, verbose text appears.
   - If a panic occurs, the panic screen appears. This time it also shows ESR and FAR. After 20 s it does a warm reset automatically and Android boots.
   - Only if the device hangs instead of panicking, a long press on power is needed. That is a cold reset, so the log is lost.
4. Once Android is up, save `su -c 'strings /sys/fs/pstore/pmsg-ramoops-0'`.
   - The `[HAKIOS-XNU]` lines are the XNU-side log. They continue after the UEFI `HAKIOS-UEFI` lines.
   - After a panic, it also contains the frames, the page counts and the message.
5. Expected next stopping points:
   - Running the mockfs root and our own init (AMFI and the trust cache)
   - Whether AMFI waits for PMGR (whether `vmm-present` is enough)
