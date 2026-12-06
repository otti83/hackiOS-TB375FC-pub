# v88b result (2026-12-03 17:40, m8g page swipe, GPU 820 MHz, 300 s, STOP -> back to Android via PSCI)
- 0 crashes. K-freeze happened once, which we think was while idle after the page swipe.
- The log was 520 KB and nearly filled the ring, but the page-swipe section was kept.
- Page swipe (161–179 s): 48–54 frames per second. The average interval is about 19 ms. The per-second maximum interval is 60–98 ms, and the maximum offer->done is 44–62 ms.
- K-tl (200 lines from 160 s):
  - 49 BO creations, 49.8 ms in total (mostly 8 MiB, about 1 ms each). 0 cache hits.
  - destroy is 6.4 ms, vm_map is 15.3 ms, vm_unmap is 22.6 ms.
  - **Recreating BOs is not the main cause of the hitches.** The frames that hitch are the ones with heavy GPU work (offer->done about 55 ms).
- Next: identify what is inside the hitching frames with pl: gt (analysis requested).
