# v68g / v68t results (2026-12-03 06:42-06:56, entry g, 300 s each, STOP -> back to Android via PSCI)
- Wake-up latency: normal.
  - User side: usleep(100) is 0.127 ms, usleep(1000) is 1.128 ms, nanosleep is 0.125 ms, sched_yield is 1 µs, a pthread round trip is 28 µs.
  - Kernel side: IOSleep(1) is 1.13 ms.
  - **The roughly 10 ms in vkWaitForFences cannot be explained by sleep granularity.** The spin wait is about 5.07 ms (0 polls), same as v67.
- mux (v68t, gate released + parent 1): the core clock did not go up (best 1 ms 265 MHz). topckgen's CLK_CFG_3 is not on the core clock path.
- Next steps:
  - Wait latency: add timestamps to the user-space path (drm shim, PanVK submit and wait) and investigate.
  - Clock: observe Android's gpufreq and find out the actual switching method.
