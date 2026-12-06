# Results of v66a/b/c/d (2026-12-03 05:13 to 05:46, entry g, 300 s each, STOP → back to Android via PSCI)

## 1. The actual GPU core clock is always 265 MHz regardless of OPP
| Version | Requested | GPUEB fmeter | Cycle counter (while GPU busy, 40/40 intervals) |
|---|---|---|---|
| v66a | 265 | — | 264 to 265 MHz |
| v66b | 820 | 820.0 MHz | **265 MHz** |
| v66c | 1142 | 1142.1 MHz | **265 MHz** |

- On COMMIT the PLL (fmeter) and the voltage (vgpu) change. The shader core clock stays at 265 MHz.
- Either the GPU clock MUX is not switched to the PLL side, or the core runs from a different clock source (a 265 MHz sub-parent).
- **The GPU speed so far has always been that of 265 MHz.** The earlier "set it to 502 MHz" and "set it to 820 MHz" since v34 had no effect.

## 2. A fixed cost of 15.15 ms per command buffer
- Sweep results:
  - A one-pass command buffer takes 15.15 ms. With 6 passes or 12 passes it was the same 15.15 ms per command buffer.
  - The same 15.15 ms at both 256×256 and 1072×1904.
- The earlier "pass floor of 2.5 ms" was an apparent value obtained by dividing 15.15 ms by 6.
- Regardless of the drawing content, there is a fixed delay of about 15 ms from submit to completion.
  - Suspects: the doorbell, the firmware polling period, completion notification, the scheduler tick.

## 3. Actual cost of blending
- A 6-pass, 1072×1904 blend costs 0.43 to 0.45 ms per fill (independent of the clock).
- At 265 MHz with 5 cores, that is about 3.4 px per core per clock. A plausible value for fixed-function blending.

## 4. Core 0 (v66d, mcore0=0x130013)
- As the K-gclk line below shows, bit 0 was not set in shader ready. The vk-bench numbers also did not change.
