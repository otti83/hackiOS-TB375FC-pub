---
name: tb375fc-wdt-expiry-hangs
description: "TB375FC TOPRGU: MODE 0x22000081 hangs after UEFI/XNU; MODE 0x2200007D (preloader's value) resets cleanly to Android (v11b, 2026-11-30)"
metadata:
  type: project
---

On 2026-11-30 two runs compared the TOPRGU MODE value:
- **v10b** (MODE **0x22000081**, never kicked after K1): hung with a black screen. Recovering needed a forced power-off with **USB unplugged**.
- **v11b** (MODE **0x2200007D**, the preloader's own value: EN|EXTEN|IRQ|DUAL): the expiry gave a clean return in 109 s, bootreason Watchdog, an AEE dump in expdb, and this run's pmsg kept.

Notes:
- Bit 0x80 is not DDR reserve on MT6897. DDR retention is DRM at 0x1000D000.
- The 11-27 "working" loader test with 0x81 was really two resets: the preloader stalled in its USB code and its own 0x7D watchdog rescued it.

**Why:** the watchdog is the only auto-return path for a hung CPU. PSCI SYSTEM_RESET needs a running CPU (proven in v10 runs 1–2).

**How to apply:**
- Always use MODE 0x2200007D. DarwinBoot's pre-K1 arms still use 0x81 and need an FD fix.
- After a watchdog return:
  1. save the whole expdb;
  2. zero its first 4 KiB (approved).
- With USB connected, the 0x7D watchdog return also works (v11b run 2). Unattended runs that might hang are OK again.
- Related: autonomous-device-runs, no-device-test-until-reviewed-fix.
