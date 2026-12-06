# v67: core clock and the 15 ms delay: what is known and what to measure

## 1. Clock (fixed at 265 MHz): clues
- buntOS's MT6897 clock driver (patch 0013): in topckgen (0x10000000), **CLK_CFG_3 (+0x40, SET +0x44, CLR +0x48, commit via CLK_CFG_UPDATE +0x04) has 2 GPU reference clock MUXes**.
  - mfg_ref: bits [1:0], update bit 12. mfgsc_ref: bits [9:8], update bit 13. Parents: 0 clk26m, 1 univpll_d6, 2 mainpll_d5_d2.
  - **mainpll_d5_d2 is about 265 MHz** (MAINPLL is an integer multiple of 26 MHz, about 2652 MHz, divided by 10). The boot-time OPP 64 (265000 kHz) is exactly this reference.
  - The MUXes that choose between the reference clock and the PLL (the 2 GPU ones in CLK_CFG_30) are not defined in buntOS ("left to the MFG PLL controller", i.e. GPUEB territory).
- So **at boot the core runs on the parent of mfg_ref/mfgsc_ref (265 MHz)**. There is a consistent explanation: even if the GPUEB fmeter sees the PLL (820), the cycle counter counts the reference 265.
- Hypothesis: the reference of the shader stack (mfgsc, "stack OPP has 0 entries") does not follow the OPP.
- v67 experiment (`mref=<m><s>`, v67m/v67s/v67t): after commit (about 20 s), set the parent of the reference MUX to univpll_d6 (416 MHz). The voltage is held by the 820 MHz OPP, so it is sufficient for 416 MHz. If the busy MHz of K-gclk moves from 265 to 416, this counter sees that reference, and raising the reference really makes it faster. If it does not move, the counter counts a different clock.
- What to read: check the current parent of CLK_CFG_3 in `K-gmux: topckgen dump` (at boot and on change). If the parent is 0 or 1, the hypothesis is wrong.

## 2. Delay (15.15 ms per command buffer)
- Suspects: (a) the GPU/firmware side (doorbell, scheduler, idle timer), (b) a wait on the user side (sleep granularity of vkWaitForFences).
- v67 separates the two:
  - **K-glat** (bit 1 of `mclk`): records the time in the kernel at every submit; a thread_call looks at the sync object about every 40 us, and every 5 s prints the time "until done becomes visible" as average, maximum, histogram, and start from the idle queue. If this is about 15 ms, it is the GPU/FW side. If small, it is a problem of the user-side wait.
  - **vk-bench**: compares 256x256 command buffers (1 pass and 6 passes) measured with vkWaitForFences and with a no-sleep spin on vkGetFenceStatus. If the spin takes a few ms, vkWaitForFences (the user-side wait) creates the 15 ms.
- Note: K-glat's monitor uses nearly all of one core (20 ms polling and 1 ms rest), so do not use it with `cpus=1`.

## 3. Thermal
- When the existing CPU/DSU LVTS guard (16 sensors, 85 C) fires, the GPU is also restored: put the mux parent back and COMMIT the last (265 MHz) OPP to GPUEB (once only).
- The GPU's own LVTS sensor (0x13ff0000) has no source for its calibration values and is not decoded. The temperature of the whole package is used as a substitute.
