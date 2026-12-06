# v71g results (2026-12-03 07:49, entry g, 300 s, STOP -> back to Android via PSCI)
- K-gpll (GPU busy 40/40, after COMMIT with hgpu-mhz=820, read-only):
  - CON1 of MFGPLL (0x13fa0000) and MFGSCPLL (0x13fa0c00) is 0x83146276 for both.
  - Read with the MTK PLL layout (posdiv [26:24], pcw [21:0], 26 MHz, 14-bit fraction), posdiv is 3 (/8) and pcw is 0x146276.
  - 26 × 1335926 / 16384 / 8 = **265.0 MHz**。
- GPUEB reports cur_fgpu 820000 kHz and fmeter 820015 kHz. But the GPU PLL itself is still at 265 MHz. COMMIT has not reconfigured this PLL.
- Next, v72: verify this layout on buntOS. Then, after the voltage is raised, set the PLL to 820 MHz from the AP side. Safety review is mandatory.
