# v69g result (2026-12-03 07:04, entry g, 300 s, STOP -> back to Android via PSCI)
- Added a sampling profiler to vk-bench (`vk-prof:`).
- **What the 15 ms is: writes to standard output**
  - For the 5.2 ms in vkQueueSubmit and the 10.2 ms in vkWaitForFences, all the samples had the same stack: `__write_nocancel < __swrite < _swrite < __sflush` (stdio flush).
  - Something writes to standard output once per submit and twice per wait. One write takes about 5 ms (a synchronous write to the console).
  - With spin waiting, wait takes only 0.001 ms.
- Next, v70:
  - Find out who is writing (the shim, PanVK, the bridge or vk-bench).
  - Stop the extra writes.
  - Check whether the same thing happens in the UI-side (backboardd) path.
