---
name: recovery-first-no-chained-writes
description: "When the user gets the tablet into fastboot/BROM, restore a known-good Android boot_a first; never chain an automatic test-image write onto a recovery entry"
metadata:
  node_type: memory
  type: feedback
  modified: 2026-11-28T08:36:38.337Z
---

Every time the user brings the TB375FC into fastboot or BROM, the waiting script must ONLY restore a known-good boot_a (Android boots), reboot, wait for Android and verify sha256. A new test image is written only afterwards, from Android (dd + full sha check), and only after asking the user again in that moment.

**Why:** 2026-11-28 17:11 — the user entered fastboot from the LK menu (hard with the UEFI image in boot_a: no logo, had to press Vol Up when the backlight came on) and my waiter immediately flashed another UEFI test variant instead of returning to Android.A recovery entry is precious; it must never be spent on a test.

**How to apply:** Waiters started for recovery flash only `loader-xnu-boot_a-full.bin` or `boot_a-stock.bin`. Test writes go through Android, after an explicit yes. See tb375fc-brom-write, japanese-for-user.
