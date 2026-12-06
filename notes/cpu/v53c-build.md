# v53c build (short version)

2026-12-02. Fixed the points raised in the reviewer's review of v53b (CHANGES REQUIRED). The real device was not touched.

- Deliverables: `stage2b-out\loader-payload-boot_a-full-v53c.bin` sha256 `e73c212e…2a16`. verify_candidate ALL PASSED. payload `370e8747…`, kernel `4bd144bb…`. `patches/v53c-patch.py`, `scripts/v53c-menu.sh` (only the title of m8g), `/root/stage2/v53c-kbuild.sh` (log 174c), `mk-v53c.sh`, `130-candidate-v53c.sh`.
- Changes (difference from v53b):
  1. **The write-back is a dedicated thread** (`hkPerfRestoreThread`). It is independent of the measurement thread; when uptime reaches `hakios-stop-after` - 15 s (150 s if there is no argument), it writes back the boot-time PERF_STATE of the requested domains and re-reads it 0.3 s later.
  2. **The only registers touched are domains 0 and 1** (reading domain 2 and all DVFSRC reads/writes were dropped). Only bits 0 and 1 of `hperf` are valid (default 3).
  3. **The request is not the highest, but the LUT row closest to 75 % of the domain's maximum MHz.** The chosen row, its MHz, the maximum row, and the boot-time row are logged. ENABLE is not written (domains whose HW_STATE bit0 is 0 are skipped).
- The per-core speed measurement (just pinning a thread and computing) remains.
