# v53c run 1 results (2026-12-02 19:46 -> back to Android at 19:49)

- Image: `loader-payload-boot_a-full-v53c.bin` (sha256 `e73c212e…`)
  - Default is m8g, hperf=3.
  - Requests an OPP of about 75 % of the maximum frequency from cpufreq-hw domains 0 and 1.
  - Reviewer verdict was CHANGES REQUIRED (synchronization of the restore handling). It was judged safe because a reset reinitializes everything, and it was run on the coordinator's decision.

## Result: **stopped early in boot and was reset automatically back to Android**
- collect11 verdict: `END: UNKNOWN (no reset line …: early-panic reset, watchdog, or a hang)`. There is no STOP line and no panic line.
- The log is cut off at about 1-2 s after boot. The last lines come right after the GPU ACTIVE_SLEEP_CONTROL: `opp watch active +1 us` and the load of AppleFSCompressionTypeZlib.
  - Not a single K-perf line was printed.
- Android came back about 3.5 minutes after the write. That is before the 300 s STOP, so it is believed that the device hung and was reset by the TOPRGU WDT (about 31 s).
- Android booted normally, and adb and root were usable.

## Interpretation (estimate)
- In v52 the same GPU code ran without problems. What is new in v53c is only the cpufreq-hw CSRAM reads and writes and the per-core measurement thread.
- So it is likely that a CSRAM access stopped the bus. There are two candidate causes:
  - The address is wrong.
  - It cannot be touched from EL1 because of power or security restrictions.
- The log is cut off midway because it could not be flushed to the ring when the hang occurred.
- The mechanism that automatically returns to Android worked this time too.

## Investigation (2026-12-02, without touching the device)
- **The hang is before K-perf**: in v53c the K-perf thread starts at display driver startup (`GOP display registered`). In successful runs (v48, v51), that line comes **after** `FIRST WFI now: k3=2 s` (log lines 1304-1306). The v53c log ends at `AppleFSCompressionTypeZlib load succeeded` (line 1159) and has no `FIRST WFI`. So the new v53c code (CSRAM reads and writes, core pinning) has **not yet executed a single instruction**. The v53c diff only takes effect after display startup.
- Therefore the cause is probably not the v53c change but a chance hang early in boot (bringing up the 8 CPUs, or the first WFI). m8g passed many times up to v52 (v47-v52), but a one-off non-reproducible stop is possible. Whether it reproduces is unknown until the same image is run again.
- The cpufreq-hw addresses and offsets are correct: in the vendor DT, under `soc` (`ranges;` = identity), there is `performance-controller@11bc00` (reg 0x11bc10 / 0x11bd30 / 0x11be50, 0x120 each) and `cpuhvfs@114400` (USRAM 0x114400, CSRAM 0x11bc00 +0x1400, ESRAM 0x118000). buntOS-TB375FC's `mt6897.dtsi` also uses `mediatek,cpufreq-hw` with the same three regs, and has `CONFIG_ARM_MEDIATEK_CPUFREQ_HW=y`. It controls CPU frequency on the real device (cpu7 at about 2.0 GHz in the cooling test), so this is a region reachable from EL1.
