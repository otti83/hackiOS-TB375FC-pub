# v53b build (short version)

2026-12-02. Fixed the issues raised in the reviewer's v53 review (CHANGES REQUIRED). The real device was not touched.

- Artifacts: `stage2b-out\loader-payload-boot_a-full-v53b.bin` sha256 `94ad80d7…4834`. verify_candidate ALL PASSED (72). payload `a39a746d…`, kernel `f062fd6b…`. `patches/v53b-patch.py`, `scripts/v53b-menu.sh`, `/root/stage2/v53b-kbuild.sh` (log 174b), `mk-v53b.sh`, `129-candidate-v53b.sh`.
- Changes (difference from v53):
  1. CPU requests are made only for domains where bit0 of cpufreq-hw HW_STATE is already 1. **ENABLE is never written** (domains where it is not set are skipped and logged).
  2. The default m8g uses `hperf=3` (domains 0 and 1 = A510 and A715. The requests for the prime domain 2 and DRAM were removed. 990 B).
  3. **The request for the highest OPP is held for the whole run** (because the goal is UI speed). The boot-time PERF_STATE of the requested domains is remembered and written back 15 s before STOP (measured with `hakios-stop-after` and uptime; if there is no argument, right after +60 s). `restored` is read 0.3 s after the write-back.
- Measurements (per-core speed, cpufreq-hw, DVFSRC readouts) are the same as in v53 (before/request/after/+60s).
