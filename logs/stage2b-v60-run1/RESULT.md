# v60 run 1 result (2026-12-03 02:13, 300 s, STOP -> back to Android via PSCI)
- Image: `loader-payload-boot_a-full-v60.bin` (`fb795ef5…`). With mhcopy=1, it copies everything without pinning the host BO.
- Freeze: **did not reproduce**. backboardd kept submitting during 20 page swipes (time since the last submit was 18–117 ms) and responded to the input at 270 s.
  - This confirmed the hypothesis of a self-deadlock caused by the pin.
- However, **the screen was completely black** (K-fb at 140 s, 210 s and 267 s). The frame interval also got slower, about 50 ms at the median.
  - Presumed cause: the GPU is not writing back the results it wrote to host memory. The contents of the shared surface are also stale.
- Conclusion: use the full copy only as a diagnostic. In v61, switch to a scheme that delays the unpin while keeping the pin (or pins only while a job is running).
