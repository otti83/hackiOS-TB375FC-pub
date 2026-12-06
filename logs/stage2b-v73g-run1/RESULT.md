# v73g result (2026-12-03 08:35, entry g, 300 s, STOP -> back to Android via PSCI)
- **The cause is found: after COMMIT, GPUEB returns to OPP 64 (265 MHz) on its own decision.**
  - Log: `K-gpll: hgpll=820 waiting: cur_oppidx table kHz 265000 != committed 820000 (tick 2)`.
  - Right after COMMIT it was 820 MHz, which matched the fmeter measurement. A few seconds later, the DVFS of GPUEB (floor 64, ceiling 0) had put it back to the lowest OPP. Without load information from the AP (GED), it stays at the lowest.
  - The PLL read 265 MHz, and the cycle counter was also 265 MHz, because it had really gone back to 265 MHz.
- Fix: stop writing the PLL directly. Make GPUEB pin the OPP (FIX_TARGET_OPPIDX, or a floor/ceiling limit). This goes into v74.
