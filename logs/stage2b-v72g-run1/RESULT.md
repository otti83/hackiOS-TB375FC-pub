# v72g result (2026-12-03 08:12, entry g, 300 s, STOP → back to Android via PSCI)
- The hgpll=820 write never appeared in the log (none of the WRITTEN / WATCHDOG / precondition lines). The clock stayed at 265 MHz, and the benchmark values are the same as v70g.
- Whole PLL page (while the GPU was busy, read only):

  | Offset | CON1 | Frequency |
  |---|---|---|
  | +000 | 83146276 | 265 MHz |
  | +400 | 82133b13 | 500 MHz |
  | +800 | 030f6276 | 200 MHz |
  | +c00 | 83146276 | 265 MHz |

  - +11c to +124 (and +d1c onward) are copies of pcw 146276 and may be FHCTL (the frequency hopper).
  - None of the PLLs is at 820 MHz. The GPUEB's "fmeter 820 MHz" is not a measurement of these PLLs.
- Next, v73: fix why the write did not run. Look into the procedure for changing pcw through FHCTL.
