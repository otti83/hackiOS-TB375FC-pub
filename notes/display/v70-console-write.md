# v70: The 5 ms per submit turned out to be a console write

- v69g profile: both vkQueueSubmit (5.2 ms) and vkWaitForFences (10.2 ms) have every sample in `__write_nocancel < __swrite < __sflush < vfprintf_l` (stdio flush). The spin wait itself takes 0.001 ms, and only the submit takes 5.15 ms.
- Source of the output: `vk_test.c` (gpu-test) calls `setenv("DRM_DARWIN_TRACE", "1", 1)` at startup. At the end of the drm_darwin shim's `drmIoctl` (line 1138), `SHIM_LOG("ioctl %#lx -> %d\n", …)` prints **one line to stderr per ioctl** when `g_trace` (this environment variable) is set. A submit is 1 ioctl and takes 5 ms; the wait takes 10 ms because PanVK does 2 ioctls (VM/group state checks) after the submit.
- So **this 15 ms is an artifact of vk-bench (gpu-test) only**, and the interpretations since v66 ("pass floor of 2.5 ms", "15.15 ms for 1 command buffer") are retracted. Values obtained by differences (such as 0.44 ms per fill of blend) are not affected.
- UI path (backboardd, SpringBoard plug-in -> ICD):
  - The plug-in does not set `DRM_DARWIN_TRACE` (only variables derived from boot-args such as `PAN_I_WANT_A_BROKEN_VULKAN_DRIVER` and `M2V_MAX_QUEUES`), so the shim's per-ioctl output does not appear.
  - Home page switching takes about 33 ms per frame with about 53 submits per frame. If each submit took 5 ms, a frame would take 265 ms, so this does not happen in the UI.
  - The bridge has writes to stderr, but they are limited to each new pipeline (up to 600) and diagnostic-mode output, and are not per frame.
- Why one write takes 5 ms (inferred, unconfirmed): gpu-test is init (no window server), so stderr is /dev/console. The kernel console has both a video console path (`-v`, drawing characters on the screen) and a serial path, and it outputs one character at a time. About 35-40 characters + CR at about 130 us per character is about 5 ms. When the UI starts and the window server owns the screen, the console's screen drawing stops.
- Fix: set gpu-test's `DRM_DARWIN_TRACE` to "0" (`scripts/build-gpu-test.sh` rewrites vk_test.c, and stops the build if the old setting remains). No stdio writes remain in the hot path of the shim and plug-in.
