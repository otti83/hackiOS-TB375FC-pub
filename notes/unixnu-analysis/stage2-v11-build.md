# Stage 2 v11 build (watchdog MODE changed to 0x2200007D, payload only)

## Details

**What was done**
- In the kernel, the TOPRGU watchdog MODE write was changed from `0x22000081` to `0x2200007D`, the value the preloader itself uses. There are two places:
  - K1 (`start_first_cpu`)
  - `hk_backstop`
- LENGTH, RESTART and the write order are unchanged. `HK_VER` is "v11".
- The edit script is `stage2-out/device-tb375fc-17/patches/gen11.py`. The v10 generator script and patches are kept as `.v10.*.bak`.
- **Not changed**: FD, loader, trust cache, panic screen.
  - Before the switch to the kernel, DarwinBoot still runs the watchdog with `0x22000081`. K1 overrides this.
  - So a hang before K1 goes through the path that failed in v10b (remaining risk).
- **Two images**
  - `loader-payload-boot_a-full-v11.bin`: default boot entry is n.
  - `loader-payload-boot_a-full-v11b.bin`: default boot entry is B (`hakios-wdt=0`; for the supervised test that lets the watchdog expire).
- Compared with v10, three files in the payload changed:
  - `kernel.macho`
  - `unixnu.toml` (title and default boot entry)
  - ADT: only `/chosen/random-seed`, which changes every time the payload is built.

**Tests**
- **Static tests** (`stage2-out/logs/v11/`)
  - `wdt_exit_test.py`: all passed. It checks that K1 writes `0x2200007d`, that the old value `0x22000081` does not remain (the new K81), and BACK, OFF, SMC, PULSE, MARK, PARK, DB.
  - `wdt_sequence_test.py`: passed.
- **verify_candidate**: 72/72 for both images.
- **QEMU** (PSCI called as SMC through an EL2 shim; the QEMU FD for v10 was used)
  - Both default entries n and B: STOP → PSCI → QEMU reset at +36 s.
  - QEMU has no watchdog, so the expiry behavior was not verified.

**Hashes**

| File | SHA-256 |
| --- | --- |
| `stage2b-out\loader-payload-boot_a-full-v11.bin` | `ee06758675a930a1f827565fa20631afda50a513802e461680573eb4789b3b29` |
| `stage2b-out\loader-payload-boot_a-full-v11b.bin` | `b6756fd6afbfecb9dfffd4c3e246f4f2f18ca59fe3c613c958ba86b25b2d7e9a` |
| `stage2-out\kernel-v11\kernel.macho` | `0cfa345fc1733edcb4543f0778ee3540b09345ba6408ce90616866d7a719e0f7` |
| `stage2-out\payload-v11\payload.img` | `8b010cc1105464b3779225cd0683642e58006cf79bcd0e1a1df52a6ef46922b5` |
| `stage2-out\payload-v11b\payload.img` | `a9a14128bf0f4e57d90e9d61e224af99fff455ac317ead521e18be5c7fe1aca1` |
| payload kernel (common to v11 / v11b) | `1183faebde10f058353dc2abff78954a4cbecb7b1e9440e718b36fda75e71ee9` |
| FD (unchanged from v10) | `5a4e077a360f729eb7863802a24fe9a96285ddebeaba874ac0cf7eda5839c57e` |
| loader (unchanged) | `a9f7e4cd926cbc5363c43d48089b806648492db8778cf1737c2c96f79a779c67` |

**Remaining risks**
- If the system hangs before K1, it goes through the `0x81` path that DarwinBoot wrote.
- Whether ATF really accepts the expiry at `0x7D` is still only a guess.
- The IRQ and DUAL bits are set, so XNU's GIC may receive an interrupt (the ADT has no watchdog node).

**Notes**
- The last `build kernel rc=` in `108-kernel-v11.log` was empty because of a shell quoting problem. Success was confirmed from the `+ rc=0` line and the kernel sha line, and that line was then corrected to `rc=0`.

## Summary
- **v11 changes only the kernel's TOPRGU MODE**, in K1 (`start_first_cpu`) and `hk_backstop`: 0x22000081 → **0x2200007D**, the preloader's own value. HK_VER is v11. LENGTH, RESTART and the store order are unchanged.
  - The FD, loader, trust cache and panic screen are unchanged.
  - DarwinBoot's pre-K1 arms still write 0x22000081, and K1 overrides them.
- **Two images:**
  - v11, menu default n;
  - v11b, menu default b (hakios-wdt=0), for the supervised expiry test.
- **Payload FAT against v10:** kernel.macho, unixnu.toml and the ADT differ. The ADT differs only in `/chosen/random-seed`, which is regenerated every build.
- **Tests:**
  - wdt_exit_test: ALL PASSED, with the new K81 check.
  - wdt_sequence_test: OK, with an explicit MODE.
  - verify_candidate: 72/72 for both images.
  - QEMU n and b: STOP → PSCI → a QEMU reset at +36 s. QEMU has no TOPRGU, so the expiry itself is untested.
- **Review material:** `notes/review-v11/`.

## Fix 1 (reviewer review): K-entry crumb
The first v11 and v11b builds lacked the K-entry crumb. They were rebuilt, and the earlier hashes are superseded:
- v11: `a68c6867cf22acc789282d795c47083ff00fd306c127a10e13753543018bc891`;
- v11b: `b6e2f28c00a1f76429387fcccebf73b124391638728645d6f1f441abddb02bfc`.

Results:
- wdt_exit_test: 10/10, KENTRY included.
- verify_candidate: ALL PASSED.
- QEMU STOP: K-entry, then PSCI.

The only differences from v10 are the MODE immediates, the version strings and build-unique values. See `notes\review-v11\FIX-1.md`.
