# v10b run 1 (2026-11-30 13:25:36, boot_a = v10b 4a108f6a…, default entry B: hakios-wdt=0, run c1d5757ba17c)

**Result: FAILED to return.** Not back in 17 min, and nothing appeared on USB. The user found the screen black. A forced power-off (Power+VolDown) with USB connected did not restart the tablet; the user had to unplug USB. Android came back with bootreason PowerKey.
- pmsg: missing (DRAM lost). expdb head: 0, so AEE_LK never captured a dump and the watchdog reset never reached LK.
- Interpretation [I]:
  - In B, TOPRGU is armed at K1 (31 s) and never kicked. If it had not fired, STOP at 60 s → PSCI would have reset the board, as in v10 runs 1–2.
  - So the watchdog most likely fired and the reset **hung before LK**, with a black screen. This is the same symptom as v6, which armed TOPRGU the same way.
  - Suspect: MODE 0x22000081 with bit 7 (DDR reserve), or another state left by the FD/XNU that differs from the loader-only fbdiag test, where the same expiry worked.
- **Consequence:** the TOPRGU expiry is NOT a working return path after UEFI/XNU on this board.
  - The v10 backstop (after a failed PSCI) and the DarwinBoot pre-K1 arm cannot be relied on.
  - PSCI SYSTEM_RESET is the only proven path.
- boot_a was restored to v10 (26ef3365…, readback MATCH) after the run.
