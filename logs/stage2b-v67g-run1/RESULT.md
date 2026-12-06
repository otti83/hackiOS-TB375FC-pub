# Results of v67g / v67t / v67s (2026-12-03 06:08 to 06:28, entry g, 300 s each, STOP → back to Android via PSCI)
- K-gmux: CLK_CFG_3 is 0x5058080 (mfg_ref and mfgsc_ref both have parent 0).
  - v67t wrote 0x5058181 and v67s wrote 0x5058180. In both cases CLK_CFG_UPDATE stayed 0.
  - Even so, the clock while busy stayed at 264 to 265 MHz.
  - Presumption: a MediaTek mux does not switch unless the update bit (CLK_CFG_UPDATE) is written.
- Breakdown of the 15 ms:
  - In the kernel's K-glat, the time from submit until done is visible averages 0.08 to 4.5 ms, and is mostly under 1 ms.
  - In vk-bench, waiting on the fence by spinning takes about 5.07 ms for a 256×256 command buffer (4.63 ms in v67t). Waiting with vkWaitForFences takes 15.15 ms.
  - **About 10 ms arises from the granularity of the wait on the user side (from vkWaitForFences down to the DRM shim).** The remaining floor of about 5 ms is also not yet explained.
- To do in the next v68: write the mux update bit. Fix the wait path.
