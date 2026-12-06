# v56 run 1 results (2026-12-02 22:13, 300 s, STOP -> back to Android via PSCI)
- v55w plus read-only diagnostics (DVFSRC in K-mem, GPU submit trace).
- Frame interval is about 20 ms, the same as v55w.
- DVFSRC remained disabled (+0x0=8, LEVEL=0). So the "OPP 0" display is meaningless, and the actual DRAM speed is unknown.
- The analysis is written in notes/display/frame-24ms-analysis.md.
  - Two groups run per frame (g2 is render, g1 is blit), and a gap of about 2 ms is inserted at every switch.
  - Fence polling is not the cause.
