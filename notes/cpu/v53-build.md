# v53 build (short version)

2026-12-02. Measurement of CPU/DRAM frequencies, and a request for the highest OPP (optional). The device was not touched.

- Artifact: `stage2b-out\loader-payload-boot_a-full-v53.bin` sha256 `6cffc0f4…3b18`. verify_candidate ALL PASSED (72). Inflated kernel field 53,316,192 B. payload `8e3e739b…`, kernel `179a8a7f…`.
- v53 commit in the device repo (next after v52's 248211e). `patches/v53-patch.py`, `scripts/v53-menu.sh`. `/root/stage2/v53-kbuild.sh` (log 174), `mk-v53.sh`, `128-candidate-v53.sh`. The Metal plugin, add-on and trust bundle are the same as v52.
- Default m8g = v52 + ` hperf=15` (991 B). To fit the argument budget (1000 B), the request spec is combined into one argument (`hperf` bits 0 to 2 = CPU performance domains 0 to 2, bit 3 = DRAM). No other argument was removed. The other entries have the same arguments as v52.

## K-perf (`hakios_perf_start`, always one thread right after display start. Runs after 3 s)
1. **Measurement** (read only):
   - Speed of each core: bind the thread to one core at a time with `thread_bind` + `thread_block`, and measure a dependent add chain (1 cycle/instruction) with CNTVCT (maximum of 3 runs). `K-perf: before cpu speed MHz … c0 … c7` (the value in parentheses is the MPIDR Aff1 = the core it actually ran on).
   - cpufreq-hw (CSRAM page 0x11b000, vendor DT `performance-controller@11bc00`): domain0 0x11bc10 (cpu0-3, A510), domain1 0x11bd30 (cpu4-6, A715), domain2 0x11be50 (cpu7). The registers follow Linux `mediatek-cpufreq-hw.c` (`cpufreq_mtk_base_variant`): LUT +0x0 (32 rows, bits 11:0 are MHz, ends with a row equal to the previous one), ENABLE +0x84, PERF_STATE +0x88, HW_STATE +0x8c (bit0 = CPUFREQ_HW_STATUS), LATENCY +0x110. **Expected frequency = LUT[PERF_STATE]**.
   - DVFSRC (0x1c00f000): BASIC_CONTROL +0x0, SW_REQ +0x18, +0x80, LEVEL +0x5f0. How to read it, from patch 0220 (MT6897) of buntOS-TB375FC: the low 6 bits of LEVEL are the count from the highest level, looked up in a table of 42 rows of {vcore, DRAM} (LPDDR5X). vcore 0..5 = 575/600/650/725/750/800 mV, DRAM 0..9 = 800 to 8533 Mbit/s.
2. **Request** (only when `hperf` is given):
   - CPU: if HW_STATE bit0 is not set, set ENABLE=1 (same as Linux cpu_init); if it is still not set after waiting 50 ms, restore ENABLE and do nothing. If it is set, PERF_STATE = the LUT row with the largest MHz. The voltage is decided by firmware (cpuhvfs).
   - DRAM: **only if** bit0 of BASIC_CONTROL (DVFSRC enabled) **is already set**, write vcore 5 / DRAM 9 (bits 6:4 / bits 3:0) to SW_REQ. **No SMC INIT call is made** (it is unconfirmed whether a MediaTek SIP call goes through from XNU's EL1, and a failure could hang. buntOS gets it through from Linux, but it has not been tried here). If it is not enabled, only "not enabled" is logged.
   - After 0.3 s and at +60 s, the same read and measurement is done again (`after`, `+60s`). This also shows whether firmware reverted it.

## Expected values (to check against the log)
- We will learn whether the slow-measuring core (core0 A510 in v30: not about 256 MHz equivalent by dependent add, but estimated at around 1.3 GHz relative to the A55 on EVB10) points at a middle row of the LUT or at the lowest row. If the boot-time frequency is low, c0 to c7 should rise to near the LUT maximum MHz after `request`.
- Whether the GPU time was unchanged between 502 and 820 MHz (memory bound) can be seen from whether the DVFSRC LEVEL (DRAM level) stays low.

## What could not be done
- A reliable DRAM raise: if DVFSRC stays disabled (when LK has not enabled the block) an INIT call (SMC) is needed. Since it cannot be checked safely, only measurement and "request if enabled" were implemented.
- No direct measurement of the DRAM clock (DRAMC fmeter) was added (it is read from the DVFSRC LEVEL).
