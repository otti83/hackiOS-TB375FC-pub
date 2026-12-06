# Results of v75b / v75cb (2026-12-03 09:53 to 10:06, m8g page swiping, GPU 820 MHz, 300 s each, STOP → back to Android via PSCI)
- Neither froze. The log was 464 KB and the ring did not wrap around. `pl:` has 330 lines.

  | | Rounding emulation | Average interval (160 to 172 s) | Median hand→done |
  |---|---|---|---|
  | v75b | yes | 20.87 ms | 15.75 ms |
  | v75cb | no (MetalColorWrites) | 20.09 ms | 14.07 ms |

  - Removing the rounding emulation shortened the GPU side by about 11 % and the frame interval by about 4 %. It helps, but it is not the main cause.
- Pass structure (one frame, v75cb, from `pl:`):
  - pass1: full screen 2944×1840. load1 (Metal Load), store1. 23 draws.
  - pass2 to 5: small passes (187×43, 64×29 and so on). They look like blur or icons.
  - pass6: full screen 2944×1840. Load, Store. The remaining draws.
  - **There are two full-screen passes**, and both store.
- Next: check whether pass1 needs to be full screen (is it an intermediate surface? can it be shrunk or omitted?). The per-image format (LINEAR or AFBC) and the handling of DontCare will be looked at in v76.

(Correction) The load/store in `pl:` is printed as the raw Metal enum values (0 DontCare, 1 Load, 2 Clear, store1 is Store). The full-screen passes are Load/Store. A pass for a background-blur material sits between them, so the passes are split on the Metal side. The structure is the same on the real device. Since the surfaces are LINEAR, each pass costs about 43 MB of load+store, which we estimate at about 1.5 to 3 ms.
