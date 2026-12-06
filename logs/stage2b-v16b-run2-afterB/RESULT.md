# Plan B done + XNU check (2026-11-30 19:49–20:10)

## Plan B (docs/PLAN_B_RUNBOOK.md, user present)
0. boot_a was restored to stock (0cdc2121…, readback MATCH). The recovery trial worked: the stock recovery came up and the user chose "Reboot system now".
1. The current GPT matched the backup (5d4b5820… / 88cb5b96…).
2. Backup first, then primary. The readback matched the plan (a071bfe7… / d0262932…). Then straight to `adb reboot recovery`.
3. The user chose Wipe data / factory reset: "Formatting /data… /metadata… Data wipe complete." The logwrapper and "ERROR … Success" lines are benign.
4. Setup was skipped. The user enabled USB debugging and allowed this PC. `adb install magisk.apk`, then the Magisk setup and the su grant: root (uid 0) is back.
5. Result:
   - sdc83 `hakios` = 51,540,623,360 B (48 GiB) at LBA 18587392.
   - userdata = 64,649,953,280 B (60.2 GiB), f2fs, encrypted.
   - super and mrdump are unchanged. The GPT on disk equals the plan.

## XNU check (v16b reinstalled, unattended)
- IOMedia count **84** (was 83): XNU sees the new partition. The userdata IOMedia is 64,649,953,280 B.
- super A/B/C verify OK.
- S3 window: the guard sees the previous S3 pattern, and the write verify passes again.
- "VERIFY FAIL (1)" is **misc only**: the recovery wipe cleared misc (it is all zero now, checked from Android). The stale reference `bootonce-bootloa` is wrong, not the read.
