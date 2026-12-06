# Stage 2 v8: the confirmation run (A: wfi=1, B: hakios-wdt=0, C: PSCI reset)

Host only:
- No device access and no device writes; nothing was pushed.
- The Apple-derived files stay in `UniXNU-Build`, `stage2-out\` and `stage2b-out\`.
- v8 is payload-only. Loader `99f1bc4` (`a9f7e4cd…`) and FD `d25704e2…` are unchanged.

## Summary

- **v8 was built.** It is a payload-only change; the loader `a9f7e4cd…` and FD `d25704e2…` are the same.
  - The menu has 5 items: "1 A: wfi=1", "2 B: hakios-wdt=0", "3 C: PSCI reset at k3=60 s", "Restart" and "Power off".
  - Three boot_a images were built. They differ only in the initially selected item (auto-boot after 5 s).
    - `loader-payload-boot_a-full-v8.bin` is A
    - `…-v8b.bin` is B
    - `…-v8c.bin` is C
- **Important correction [V]**: with `cpus=1`, the boot CPU's `SIGPdisabled` is never cleared.
  - It is cleared only by the first IPI. So XNU's idle always returns before the WFI.
  - v5, v6 and v7 never executed a WFI. `wfi=0` had changed nothing.
  - Even in QEMU's A (`wfi=1`), the WFI count stayed 0.
  - Therefore the statement in the v7 report that "the fix is `wfi=0`" is wrong. A correction has been appended to the v7 report.
  - A was kept as requested, but on the real device too it is expected to end up as "keeps running to the end with `wfi=0`".
- **New leading hypothesis [inferred]**: in v6, the WDT set in K1 expired after 31 seconds. The reset it started stopped partway, DRAM went into a retention state, and that caused the noise and blackout.
  - v7 kept kicking the WDT, so no reset ever occurred.
  - This is checked with B.
  - C checks whether a PSCI reset causes the same thing. v5 was built to do a PSCI reset after a panic, so this is a candidate explanation for v5.
- **Screen display**:
  - `wfi=<count>` and `k3=<seconds since K3>` were added to the status line.
  - A: just before the first WFI, an orange line "FIRST WFI now …" is drawn.
  - B: a red line "B: WATCHDOG NOT KICKED …" is shown, and the status line counts down "reset expected in ~n s". After that time passes it shows "OVERDUE".
  - C: a red line is shown, and at k3=60 s it draws "C: PSCI SYSTEM_RESET now" and then resets.
- **Tests**:
  - verify_candidate is 71 PASS / 0 FAIL for all three. The size after unpacking is 42,533,296 B.
  - The WDT sequence test is PASS.
  - QEMU loader cases: all passed (uefi-payload 6/6, postfail, android, fault1, fault2).
  - The 5-item menu was checked in QEMU and saved as a PNG (`stage2-out\qemu\v8-menu\fb-final.png`).
  - A, B and C in QEMU also displayed as expected (C's SMC is an undefined instruction in QEMU).
- **How to select B**:
  - **Recommended: write `loader-payload-boot_a-full-v8b.bin` and do not touch the keys.** B boots automatically.
  - To select with the keys (v8 image):
    1. During the 5-second countdown, **press Volume Down once lightly**. The countdown stops and the selection moves to B.
    2. **Press Volume Up for about 1 second (0.7 to 3 s) and release.** This confirms the choice.
    - To select C, press Volume Down twice.
  - Notes:
    - Holding any key for 3 seconds or more powers off (reboots).
    - The power key cannot be used.
    - The Volume Up assignment has not yet been confirmed on the real device. If you cannot confirm, hold a key for 3 seconds or more to go back, and use the v8b image.
- **Suggested order**: B → C → A.
  - Start recording before each request, and unplug USB right after the request.
  - Also check that the head of expdb is 0.
- The correspondence between results and conclusions is summarized in the table in §3.

## 0. A correction found while building v8 [V]

- **v5, v6 and v7 never executed a WFI.**
  - `cpu_idle()` returns before its WFI when the boot CPU still has `SIGPdisabled` set (osfmk/arm64/cpu.c:501-508, `idle_disallowed`).
  - That flag is set at CPU init (cpu.c:830) and cleared only when the core handles its first IPI (`cpu_signal_handler_internal(FALSE)`, cpu_common.c:564/597).
  - With `cpus=1` and ArmCpu's `armcpu-self-ipi` off (the default), no IPI ever arrives.
  - So `wfi=0` changed nothing, and the conclusion of `stage2-xnu-v7-run.md` §1.3 was wrong. That note now carries a correction.
- **Proof on the host.** The v8 QEMU run of entry A (`wfi=1`), with the first-WFI marker below, shows `wfi=0` in the status line after 100 s and no FIRST WFI row (`stage2-out\qemu\v8-a-qemugic\`).
- **New leading hypothesis [I] for v6.**
  - K1 armed TOPRGU and nothing kicked it, so it expired 31 s later. The reset it started did not complete:
    - DRAM was held (MODE bit 0x80, DDR reserve on MTK);
    - the display fetched garbage (noise, flicker), then stopped (dark);
    - the SoC never came out, and there was no RGU or AEE record.
  - v7 kicked the watchdog and switched it off at the stop, so no reset ever started.
- **v5** (no watchdog) remains unexplained. Candidates:
  - a panic followed by v5's 20 s PSCI SYSTEM_RESET, which would hang the same way;
  - USB VBUS during the run.
- **Entry C tests the PSCI path. Entry B tests the watchdog path.**
- **Entry A is kept as the coordinator asked.** It is now expected to show `wfi=0` on the device too, which settles the WFI question [V].

## 1. What changed from v7

The kernel is v7 plus small diagnostics (generator `make-hakios-ramoops-console.py`, items 10-12; patch: 10 files, +1115/−14).

| Change | Effect on screen |
| --- | --- |
| `hakios_before_wfi()` before cpu_idle's `wfi` (cpu.c) | `wfi=<count>` in the status line; the first WFI draws the orange row `FIRST WFI now: k3=<s> s. If the screen dies here, WFI is the cause` before the instruction runs |
| `k3=<s>`: seconds since K3 (a few ms after K1's watchdog arm) | status line, all entries |
| `hakios-wdt=0` (B) | the red row `B: WATCHDOG NOT KICKED since K1 (armed 31 s): expect a RESET ~31 s after K3`; the status line shows `NO WDT KICK: reset expected in ~n s`, then `reset OVERDUE by n s`. TOPRGU is never mapped, so it is never kicked or stopped |
| `hakios-test-reset=60` (C) | the red row `C: PSCI SYSTEM_RESET TEST armed`; the status line shows `PSCI RESET TEST in ~n s`. At k3 = 60 s the pulse draws `C: PSCI SYSTEM_RESET now (k3=60 s)` and issues SMC 0x84000009, the same call v5's panic path used. If it returns, a red `RETURNED` row follows |

**Menu** (`device-tb375fc-17\scripts\v8-menu.sh`; kernel, ADT and RAM disk shared):

| # | Title | Args (difference from v7) |
| --- | --- | --- |
| 1 | `A: wfi=1 (WFI test)` | `wfi=1`; watchdog kicked as in v7 |
| 2 | `B: hakios-wdt=0 (WDT test)` | `wfi=0 hakios-wdt=0` |
| 3 | `C: PSCI reset at k3=60 s (reset test)` | `wfi=0 hakios-test-reset=60`; watchdog kicked |
| 4, 5 | Restart, Power off | |

The 45 s stall stop and the 150 s stop stay in all three.

## 2. Selecting the entry on the device

**Recommended: no keys.** Three complete boot_a images, which differ only in the default entry (the 5 s auto-boot):

| Image | Default |
| --- | --- |
| `stage2b-out\loader-payload-boot_a-full-v8.bin` | A |
| `stage2b-out\loader-payload-boot_a-full-v8b.bin` | B |
| `stage2b-out\loader-payload-boot_a-full-v8c.bin` | C |

Flash the image for the run, send the request, and do not touch the keys.

**Suggested order:**
1. **B** first: it answers whether the watchdog works and whether its reset hangs.
2. Then **C**: whether a PSCI reset from XNU hangs.
3. Then **A**: WFI never runs, expected confirmation only.

**With the keys (optional; one image, several runs).** The FD's KeypadDeviceLib (identical source in every device FD tree) maps:

| Key | Action |
| --- | --- |
| Volume Down tap | selection down |
| Volume Up tap (< 0.7 s) | up |
| **Volume Up held 0.7–3 s, then released** | **Enter** |
| **any key held ≥ 3 s** | **power off** (a warm reset in our FD) |
| Power key | not read by this firmware |

To boot B from the v8 image:
1. During the 5 s countdown, tap Volume Down once. The first key stops the countdown (UniXNU Menu.c) and moves the highlight to "B".
2. Hold Volume Up for about 1 s and release.
- For C, tap Volume Down twice, then step 2.
- Caveat: the FD's comment says Volume Up's matrix bit is inferred, not confirmed by a key press. If Enter does not work, the menu waits forever. Then hold any key ≥ 3 s (reset): the nonce is spent and the next boot is Android. Use the B or C image instead.

## 3. Expected outcomes

Before every run:
- check that expdb's head is zero;
- film from before the request;
- note whether USB is connected. Unplug it right after the request, unless testing VBUS on purpose.

| Run | Screen | Reset / USB | expdb / pmsg after | Conclusion |
| --- | --- | --- | --- | --- |
| **B1** | red B row; countdown to `k3≈31` | **clean reset** at about k3 = 31 s: black, then the AEE_LK double boot to Android; adb back | RGU WDT/abnormal record; kedump in expdb (head ≠ 0); pmsg/expdb hold the ring with the B row | the K1 watchdog works after UEFI **[V]**; v6's failure needs another cause (the v6 run conditions, e.g. VBUS) |
| **B2** | at k3 ≈ 31 s **green noise, flicker, then dark**, status frozen | no reset (long press needed) | no record | **v6 reproduced [V]: a watchdog reset from the XNU state hangs halfway.** Next: find what the reset waits for (DDR reserve bit 0x80 in MODE, RGU/SPM handshake, GIC/ATF state left by ArmCpu) |
| **B3** | countdown passes 0, `reset OVERDUE by n s`, the boot runs on to the red STOP at 150 s | none | none | **arming TOPRGU at XNU's entry has no effect in this chain [V]**; v6's dark screen then needs another cause |
| **B4** | as B1 | reset | no kedump (head was not zero) | watchdog works; clear expdb's head before the next run |
| **C1** | `C: PSCI SYSTEM_RESET now (k3=60 s)`, then black | clean warm reset to Android | pmsg in DRAM keeps the ring (LK restores it) | PSCI reset from XNU works **[V]**; v5's dark screen was not this path |
| **C2** | the C row, then **noise, flicker, dark** | no reset | none (or the watchdog fires 31 s later and resets) | **a PSCI reset from XNU hangs halfway [V]**: the same mechanism for v5, if v5 panicked |
| **C3** | the red `C: PSCI SYSTEM_RESET RETURNED` row; the boot runs on (then stops at 150 s) | none | | ATF refuses SYSTEM_RESET from this context; use another reset path |
| **A1** (expected) | `wfi=0` stays 0, no FIRST WFI row, heartbeats, red STOP at 150 s | none (the stop switches the watchdog off) | none | **WFI is never executed with cpus=1 [V]**; not a cause |
| **A2** | a FIRST WFI row, then noise/dark | | | WFI executes on the device after all (unexpected), and kills it |

**USB.** XNU drives no USB in any entry. Android's USB returns after a reset as usual. A reset with VBUS present may end in power-off charging, which is why USB should be unplugged.

## 4. Build and tests

### Artifacts

| Artifact | SHA-256 |
| --- | --- |
| `stage2b-out\loader-payload-boot_a-full-v8.bin` (default A) | `a4a97487b97270d0880537df5275f07c8d6eebb2809b0b2d0d5870edc960d37a` |
| `stage2b-out\loader-payload-boot_a-full-v8b.bin` (default B) | `d50d7db3d5ce818a5be4de0a1404c892622b059718d9657a62907e450beccfea` |
| `stage2b-out\loader-payload-boot_a-full-v8c.bin` (default C) | `eb3868fb484e087dfafa48281c1dd381abdbfe194d1f87d923baf528ab830019` |
| `stage2-out\kernel-v8\kernel.macho` | `ef0c24a920d91a60c79c6aadeaa0a96c3d5f58f1958897baf7d38cbca817c920` |
| `stage2-out\payload-v8\payload.img` / `-bdefault` / `-cdefault` | `1d037d5f…` / `8e119dbc…` / `b4db6975…` (they differ only in `default =`) |
| loader `mtkloader-payload-v8*.bin` | `a9f7e4cd…` (unchanged) |
| FD | `d25704e2…` (unchanged) |

### Tests

- **`verify_candidate.py`**: PASS 71 / FAIL 0 for all three images.
  - The inflated kernel field is 42,533,296 B, below 54,231,360 B.
- **`wdt_sequence_test.py`** on the v8 kernel: PASS (`stage2-out\logs\v8\wdt_sequence_test.txt`).
- **QEMU loader payload cases** (`71-qemu-v8.sh`, default-A image): all pass (uefi-payload 6/6, postfail, android, fault1, fault2; logs in `stage2b-out/logs/v8/`).
- **QEMU menu** (`stage2-out\qemu\v8-menu\fb-final.png`, a QEMU copy with `timeout = -1`): it shows 1 A, 2 B, 3 C, 4 Restart, 5 Power off, with A highlighted.
- **QEMU XNU, QEMU-GIC copies** (`stage2-out\qemu\v8-{a,b,c}-qemugic\`):
  - **A**: the run goes to launchd and the heartbeats. The status line shows `wfi=0` at t=73 s, and there is no FIRST WFI row. **WFI never executes even with wfi=1 [V on the host].**
  - **B**: red B row; `wdt-kick=0`; the countdown, then `NO WDT KICK: reset OVERDUE by 19 s` at k3 = 50 s. (QEMU has no TOPRGU, so no reset is expected there.)
  - **C**:
    - The row `C: PSCI SYSTEM_RESET TEST armed` appears.
    - At k3 = 60 s, `C: PSCI SYSTEM_RESET now (k3=60 s)` appears.
    - In QEMU the SMC is undefined (there is no EL3; QEMU's PSCI is HVC), so the right column shows "Undefined kernel instruction … d4000003" and the screen stops. That is QEMU-only.
    - On the device the conduit is SMC to ATF.

### Sources

- `device-tb375fc-17\patches\make-hakios-ramoops-console.py`:
  - items 10-12;
  - `patches\xnu\hakios-ramoops-console.patch` (1331 lines; new file `osfmk/arm64/cpu.c`).
- `device-tb375fc-17\scripts\v8-menu.sh`.
- `device-tb375fc-17\board.toml` (entry A's args).
- `stage2b-out\fd\sources\69-candidate-v8.sh` (`VAR=`/`b`/`c`), `71-qemu-v8.sh`.
