# v57q run 1 result (2026-12-02 23:16, 300 s, STOP → back to Android via PSCI)
- Image: `loader-payload-boot_a-full-v57q.bin` (`3c86d068…`). v57 with `mq=1` (M2V_MAX_QUEUES=1) added, so that all Metal command queues are placed on a single VkQueue (a CSF group). Reviewer verdict: SAFE TO RUN.
- Result: the frame interval during unlock is **16.0 to 17.7 ms (about 16.7 ms on average, almost 60 fps)**. v56 was about 20 ms.
  - The gap from switching between the render and blit groups (about 3.6 ms) is gone.
- K-flip: all latched. The K-fb lock screen was normal.
- The following two have not been checked yet:
  - How it looks when touched by hand (black gaps and so on).
  - The effect on heavy screens (such as app switching).
