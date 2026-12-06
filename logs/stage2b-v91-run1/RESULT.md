# v91 (hht=8, hpct 75 default): hitch timeline — tools/htparse.py
- SB main thread is ON-CORE (P) 80–93 % of the post-lift frame gap in "back" swipes (1->0, onto the widget page): gap 58 ms every time.
- "next" swipes (0->1, leaving the widget page): gap 76–92 ms; SB main waits on port-recv (sync IPC) 50–60 % in 2 of 4; WidgetRenderer_Default + chronod run in every "next" window, never in "back".
- runnable-but-not-running time of SB main ~1 ms per 600 ms window: no scheduler starvation.
- SB main on-core per 600 ms window: 120–160 ms (after lift 60–120 ms).
- P cores during the whole swipe: backboardd (B) and kernel_task (k) dominate C4–C6; kernel share is large and unidentified.
- K-tl (first 200 lines, t<162 s): bo_create of 23576 KiB misses the cache at ~12 ms each.
