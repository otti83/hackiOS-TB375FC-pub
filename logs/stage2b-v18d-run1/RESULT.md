# v18d run 1 (R4, entry i = first boot with sheng-data-reset=1), unattended (2026-11-30 23:24, boot_a = v18d c0a6854d…)

**MILESTONE: iPadOS 17.7.11 userland boots from the tablet's own UFS.** The root is the OS volume in hakios, with SystemOS and a persistent Data volume. The IPSW's launchd reaches "Early boot complete. Continuing system boot." **SpringBoard is launched**, but crashes repeatedly.

- K-ufs9 every 10 s for the whole 300 s:
  - transport=ok, io_errors=0, ~5,600 cmds/s, interrupts 1:1;
  - RamBlock ready, failures=0;
  - store mode=2 state=3 header=1;
  - **writes 93 → 7,676, errors=0** (persistent Data on UFS works).
- Crashes (no details in the ring): SpringBoard (pids 110, 114, 118, 122, 129, 133, 139), liveactivitiesd, mediaserverd. All are "Too many corpses being created". driverkitd crossed its memory high watermark (EXC_RESOURCE).
- The run ended with STOP at 300 s and PSCI back to Android (bootreason reboot).
- **Integrity check from Android afterwards:** the hakios OS+SystemOS region (first 2,290,688 blocks) still has sha256 fd43ee70…, unchanged. All writes stayed in the Data store.
- Ring flood protection worked: the ring is 112 KB and nothing was lost.

**Next:** use entry `o` (resume the store) and find out why SpringBoard crashes. Likely there is no display, GPU or Metal stack (MT6897 Mali), plus missing hardware services (SEP, keybag). That needs crash logs from Data (/private/var/mobile/Library/Logs/CrashReporter) or more ring logging.
