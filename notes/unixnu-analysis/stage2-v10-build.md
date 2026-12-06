# Stage 2 v10: every run returns to Android by itself (built 2026-11-30, not run on the device)

The design is `notes/review-autoreturn/DESIGN-v10.md`, which merges the two independent reviews. Re-review material is in `notes/review-v10/`.

**The device has not been touched.** There were no adb writes and no reboots. Per the user's rule, the device test waits for **both** re-reviews to sign off.

## Changes
1. **Kernel** (generator → patch):
   - `hk_freeze` is removed. It was the stuck tablet: it wrote MODE=0x22000000 and spun forever.
   - **`hk_backstop`** (patch:828): LENGTH, RESTART 0x1971, MODE 0x22000081, then dsb.
   - **`hk_reset`** (patch:846):
     - It masks DAIF, ensures the backstop is armed, logs, then issues `smc #0` with x0=0x84000009, x1..x3=0 and x4..x17 clobbered.
     - If the SMC returns, it spins without a kick.
     - **It issues the SMC at most once** (`smc_tried`, :850-866). A trapped SMC that comes back as a panic only logs and spins.
   - **`hk_exit`** (patch:897):
     - It latches once and arms a backstop of hold+10 s.
     - It shows the red "RETURNING TO ANDROID in n s" countdown for `hakios-hold` s (default 15, max 20), with no kicks.
     - Then it calls `hk_reset`.
   - STOP, stall, panic, nested panic and test C all go through `hk_exit`.
   - `hakios_panic_finish` (:996) arms the backstop before formatting.
   - `hk_pulse` (:1369) checks every deadline before it kicks.
   - Markers kick only before K11 (:1062).
   - `hakios-wdt=0` still maps TOPRGU (:1152).
   - `HK_VER "v10"`.
   - `hakios-test=1..4` are QEMU-only hooks.
2. **Panic screen:**
   - `park()` (:46) holds about 15 s on CNTPCT, then calls `smc #0` (0x84000009), then spins. No `wfe` remains.
   - `pages=`/`free=` were dropped to fit: 0x9b0 of 0xa30.
3. **DarwinBoot** (`darwinboot-ebs-wdt.patch`):
   - `HakiosArmWatchdog` (31 s, the fbdiag sequence) runs at the boot request (:627) and right before ExitBootServices (:836).
   - The FD diff against v9 is DarwinBoot only.
4. **Menu:**
   - n: `hakios-stop-after=60 hakios-hold=15`.
   - b: `hakios-wdt=0`.
   - C is dropped.
5. **Run scripts:**
   - `req10.sh` refuses unless all of these hold: slot a, boot_a is v10, and expdb[0..4K) is zero. It writes `HAKIOS-RUN <id>` and the request.
   - `collect10.sh` checks the run ID, the last markers and the end.
6. The loader is unchanged.

## Results (all on the host)
- **Static (`tests/wdt_exit_test.py`, disassembles the built binaries):** all 8 checks PASS (`stage2-out/logs/v10/wdt_exit_test.txt`):
  K1, backstop, no watchdog-disabling write, SMC, pulse, markers, park, DarwinBoot. The pulse order was checked on the control flow:
  all four deadline branches come before the kick and reach the exit. The v7 K1 check (same sequence as fbdiag) also passes.
- **QEMU** (`virtualization=on` with a small EL2 shim, `stage2-out/qemu/el2shim.S`, so XNU runs at EL1 and PSCI goes over SMC as on
  the device; results in `stage2-out/qemu/v10-*/`):

  | Case | Expected | Result |
  | --- | --- | --- |
  | stop (20 s after K11, hold 5 s) | PSCI reset | PASS (+36 s) |
  | stall (no new line for 8 s) | PSCI reset | PASS (+25 s) |
  | t1 (panic from the pulse) | reset after the hold | PASS (+25 s) |
  | t2 (panic inside the panic handler) | reset | PASS (+25 s) |
  | t3 (panic before K3, panic screen `park()`) | reset after 15 s | PASS (+25 s) |
  | t4 (the SMC returns) | spin without kicks, no reset | PASS: stopped with x0=-1, kicks=0x1e |
  | dev (device menu timings: 60 s + 15 s) | reset | PASS (+92 s) |
  | FD at EL1 (`70-qemu-fd.sh`, HVC conduit, `smc` UNDEFINED) | two DarwinBoot markers, a single SMC | PASS: the second reports "the PSCI SMC already ran … spinning" |

- **verify_candidate:** 72/72 PASS (`stage2b-out/verify_candidate-v10.txt`). The decompressed kernel field is 42,542,928 B, within the
  54,231,360 B limit.
- **QEMU loader cases** (`75-qemu-v10.sh`): uefi-payload 6/6, postfail, android (hand-off to the stock kernel), fault1, fault2
  (`stage2b-out/logs/v10/`).

## Hashes
| Artifact | SHA-256 |
| --- | --- |
| `stage2b-out\loader-payload-boot_a-full-v10.bin` (**the candidate**) | `26ef3365de93ae3e2065a470b6121c1f0aa592d31e6773b823e20241c01f0d59` |
| `stage2b-out\loader-payload-boot_a-v10.img` | `d4bbbff7c32bbd0e56aba248025f33ee6ceffdf5c54e3b5fc23b89892ed4dfcc` |
| `stage2b-out\mtkloader-payload-v10.bin` (unchanged) | `a9f7e4cd926cbc5363c43d48089b806648492db8778cf1737c2c96f79a779c67` |
| `stage2b-out\SILICIUM_UEFI-v10.fd` (device FD) | `5a4e077a360f729eb7863802a24fe9a96285ddebeaba874ac0cf7eda5839c57e` |
| QEMU FD (`/root/stage2b/work-qemu-v10db/.../SILICIUM_UEFI.fd`) | `e5c88fcb534932da11c093f9aae24e4d8967c8d27de16b5f3f9905925b508ae1` |
| `stage2-out\kernel-v10\kernel.macho` | `5f9cd5c5747ff3c5319083195c3dc05d274bdab7f82461fdaae1c3d6aa90e530` |
| `stage2-out\payload-v10\payload-kernel.macho` | `2d270d616be0754a7df535929623478ed0433d19895520609791cb2975b5923e` |
| `stage2-out\payload-v10\payload.img` | `0176f18802e705275a6103cab1673edd8be87d936f48355ed800132aeec1e8cc` |

## Residual risks
1. **Unproven on hardware:**
   - PSCI from inside XNU-10063;
   - a TOPRGU expiry after the FD.
   - Both primitives have worked at EL1 on this tablet before: PSCI from the loader and the FD, expiry from the loader.
2. **A manual power-off is still needed only if one of these happens:**
   - (a) PSCI fails from XNU **and** the expiry fails in this chain;
   - (b) a hang in the FD before a boot is chosen, or in the loader's decode (deferred: a loader/SEC change; not seen in 9 runs);
   - (c) more than 31 s between DarwinBoot's second arm and K1 (measured: a few seconds).
3. **An expiry return is a double boot through AEE.** The log is then in expdb@0x4000, and the head must be cleared afterwards.
4. **Panic screen `park()` cannot latch its SMC** (the code is in read-only text). An UNDEF'd SMC there recurses, and K1's 31 s watchdog ends it.

## Not done
- No device run (by rule).
- No re-reviews yet: they are the next step, with the material in `notes/review-v10/`.
- The deferred loader and SEC arming.
