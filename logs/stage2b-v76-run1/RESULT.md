# v76 / v76o results (2026-12-03 10:29-10:41, m8g page swipe, GPU 820 MHz, 300 s each, STOP -> back to Android via PSCI)
- Neither had a freeze. The log was 484-486 KB and the ring did not wrap.

  | | Mean interval (160-172 s) | Median hand->done |
  |---|---|---|
  | v76 | 21.27 ms | 15.2 ms |
  | v76o (usage of Unknown -> no STORAGE, DontCare store) | 20.88 ms | 15.9 ms |

  - The effect of v76o was within the margin of error. The screen (K-fb at 210 s) is normal.
- **What was established**:
  - The render target of the full-screen passes is backboardd's IOSurface (a double buffer alternating sf 2 and sf 6).
  - In the image log, it is a **LINEAR host import** (`tL h1`, 2944x1840, BGRA8), which cannot be AFBC.
  - There are two full-screen passes per frame. Both are Load/Store; the draw count is 7 for p1 (1 blend) and 5-26 for p6 (4-17 blends).
  - There are 5 own private images (OPTIMAL, can be AFBC), but they are not the render targets of the full-screen passes.
- Next, v77: make the CA screen-sized render targets AFBC private images (notes/display/v77-afbc-targets-plan.md). Convert and copy to the IOSurface only through the presenter's blit.
