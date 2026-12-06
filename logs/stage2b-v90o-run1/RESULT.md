# v90o / v90b results (2026-12-03 around 19:00, m8g page swipe, GPU 820 MHz, STOP -> back to Android via PSCI)
- v90o (baseline; only more stall-dump items): 51.9 fps, worst 105.1 ms, 3 stall dumps.
- v90b (hsch=1: E does not preempt P's threads): 51.7 fps, worst 105.9 ms, 4 stall dumps.
- **There was no difference.** The hypothesis that "the UI threads run on the small cores" was not supported, at least for the preemption path.
- Results for v90 (hsch=3) and v90c (hpct=99) were not collected because the user told us to stop the series of runs. v90 was mid-run; it returned to Android via STOP -> PSCI (boot completion confirmed at 19:19).
