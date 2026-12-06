# v56d run 1 result (2026-12-02 22:27, 300 s, STOP -> back to Android via PSCI)
- hperf=15 in v56. DVFSRC was INITed (SMC 0xC2000506).
- INIT returned 0, the control register became 0x669c02ab (same as Android), and LEVEL became 2 (OPP2, 8533 Mbit/s).
- The frame interval is 18.9–19.8 ms (about 19.2 ms). Only about 4 % shorter than the roughly 20 ms of v56.
- Temperature peaked at 80.6 °C (t=65 s; v55r was 68.9 °C), usually about 45 °C (v55r was 37–39 °C). It did not reach the 85 °C guard, but the margin is small.
- Conclusion: DRAM is not the main bottleneck. It produces more heat, so DRAM is not raised by default.
