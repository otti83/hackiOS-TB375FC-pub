# v19 build record: toward the first lock screen (2026-12-01)

The plan it is based on is [springboard-survey.md](springboard-survey.md). Provenance is written in [../../docs/DRIVER_PROVENANCE.md](../../docs/DRIVER_PROVENANCE.md). It has not been tried on the real device yet.

## What was produced
| Item | sha256 |
| --- | --- |
| Full image for the real device `stage2b-out/loader-payload-boot_a-full-v19.bin` | `21fc63c609982d8eab080ff462864cb6bf50e12f0d0d8c10128c63f4ae7662f0` |
| Payload `stage2-out/payload-v19/payload.img` | `86598cd0…` |
| Kernel `stage2-out/kernel-v19/kernel.macho` | `d9e11930…` |
| Loader, FD | Same as v18d (`a9f7e4cd…`, `5a4e077a…`) |

There are three commits:
- `device-tb375fc-17` `main`: `7ef415c`
- `xnu-hakios` `hakios/v19-display`: `f99bf8d`
- UniXNU itself: unchanged

## Contents (added on top of v18d)
1. **Crash logging**
   - `exception_log_max_pid=400` is set. The DEVELOPMENT kernel prints the exception line (pid, name, exception type, PC).
   - With `gen19.py`, billyham07's `Tb375fcDiagGlue.c` was ported to the ring. The EL0 exception line prints these values: pid, name, pc, lr, sp, x0 to x2, esr, far, and the shared cache slide.
   - The exit reason (rv, namespace/code) is also printed.
   - A different pc or pid gives a different line, so lines are not lost to the mechanism that merges identical lines.
2. **Replacement for AppleKeyStore**
   - It uses the UniXNU AppleKeyStoreState. The boot arguments are `offline-key-events=1 sheng-aks=1 sheng-aks-sls=3`.
   - The probe uses sirius's `KeyStoreProbe.cpp` unmodified.
   - `native_aks_device_id` uses sheng's. The value is taken from `/chosen/unique-chip-id`.
   - To avoid the lock-ordering problem that occurred on asteroids, the probe is called once from the same place as the slow display probe (same as sirius).
3. **Screen**
   - It uses `CONFIG_XNU_NATIVE_LEGACY_DISPLAY=y` and GopFramebuffer.
   - The framebuffer information is taken from `PE_current_console` (GOP). No fixed values are written (0xFC16F000, 2944x1840, stride 11776, 32 bpp).
   - With `offline-legacy-phase=4`, it is registered as a display-subsystem under `/arm-io`.
   - `unit-scale=2`, copying on the CPU, and `sheng-vsync=60` are specified.
   - When the screen is handed to iOS, HakiOS's screen log is stopped (`hakios_screen_yield`). The ring log continues.
4. **CoreImage text fixup (sirius)**: not included. The reasons are as follows.
   - The sirius fixup replaces the whole `[payload] text_fixups` list. The profile's 4 entries would also have to be rewritten, and their offsets are dangerous unless checked against the 21H461 cache.
   - sirius itself does not disable iconservicesagent but works around it with the fixup.
   - It will be added if it is confirmed on the real device that iconservicesagent crashes in `CI::GLContext::init`. The v19 exception lines will show this.
5. **launchd job policy**
   - sirius's `BootWatchdogPolicy.c` is called after the Data mount. A failure does not stop boot; it is only logged.
   - The default of `sheng-disable-jobs` is empty. It can be extended with `JOBS="a,b"` in the menu. `sheng-lite` and `sheng-disable-watchdogd` are not used, because no harm on this device has been confirmed.
   - **Skipping Setup is `sirius-skip-setup=1`.** On every boot, before launchd, it writes the purplebuddy settings (Setup done) and the SpringBoard settings (`BKNoWatchdogs`, no auto-dim) to Data.
6. **Data**
   - The default entry `o` keeps the existing store (no initialization).
   - `i2` rebuilds from the seed with `sheng-data-reset=1`.
7. **Mac script (spare)**: NAS `hakios-mac/scripts/skip-setup-seed.sh`. v19 skips Setup on the kernel side, so it is normally not needed.

## Screen shape problem (2944x1840 and iPad7,1)
- The OS assumes iPad7,1 (2732x2048 class, portrait). This panel is 2944x1840 landscape.
- On evb10, backboardd drew in a different shape and requested scaling, and it was rejected by the full-screen swap validation. It was worked around by fitting to 1072x1904 (UniXNU `docs/devices/evb10.md:277`).
- sirius runs at the panel's native resolution with `unit-scale=2`.
- **Choice made**: the lowest-risk option, the GOP's native 2944x1840 with `unit-scale=2` (1472x920 points). No rotation.
- If it is rejected, it will show in the exception lines or in the swap validation log. In that case, narrow the displayed area as evb10 does.

## Tests (host)
- `stage2-out/v19-tests.sh` (log in `payload-v19/tests-v19.log`): **all 44 items passed**. The contents are:
  - the tests up to v18d
  - the display archive matches its report
  - agreement with sirius (KeyStoreProbe, BootWatchdogPolicy, ABI json)
  - the display probe has no sirius-specific calls
  - the kernel has 8 symbols
  - the launchd policy resolves to sirius's, not a weak default
  - the contents of the patches
- `verify_candidate`: ALL PASSED. The unpacked kernel is 43,208,096 bytes, within the limit.
- **QEMU s0**: ended with a PSCI reset at +60 seconds. QEMU has no UFS and no root, so the display and AKS paths do not run on QEMU.

## What to look at on the real device (ring, `collect11.sh`)
1. `TB375FC DISPLAY: GOP display registered (2944x1840 at 0xfc16f000, rowBytes 11776)`, followed immediately by `screen: the GOP framebuffer is handed to the iOS display`.
2. `HakiOS launch policy (sirius BootWatchdogPolicy): 0`, and `sirius skip setup: … 0` (4 lines).
3. `EL0 brk pid=… SpringBoard pc=0x1ab0972ec … slide=…`: this gives the shared cache location, so it can be symbolicated offline.
4. `[System Event] … exception_log_max_pid: pid … sending exception …`
5. `exit pid=… rv=… reason=ns/code`
6. Screen: success is the lock screen (clock) appearing after the Apple logo. Without a GPU, the wallpaper may stay black.

## Dangers and what remains
- CPU copying is slow. One frame is 21.7 MB, and it is estimated to take 140 to 460 ms. `BKNoWatchdogs` prevents SpringBoard's watchdog from killing it.
- The kernel window is only 256 MiB (`owned_memory_size`). sirius was heavy even at 1 GiB, so jetsam is likely. UEFI free space allows at most 447 MiB, but the DarwinBoot layout would change, so v19 does not change it.
- Touch and the GPU do not exist yet. Per the user's rule, the GPU will port Ken-u's Mali/MaliMetal (Mali-G610 CSF). We will not write our own GPU driver.
- R5 (full root verification) is not done yet.
