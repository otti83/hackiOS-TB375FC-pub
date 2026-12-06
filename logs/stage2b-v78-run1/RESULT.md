# v78 result (2026-12-03 12:22, m8g page swipes, GPU 820 MHz, 300 s, STOP → back to Android via PSCI)
- No freezes. The shadow has 62 passes. According to `pl: imgm`, the shadow is `not linear-sized` (23,138,304 B) and is built with AFBC.
- **GPU time per pass** (`pl: gt`, around 160 s):
  - Full-screen pass A: 7.0–7.5 ms.
  - Gap (small blur passes): 1.3–1.4 ms.
  - Full-screen pass B: 0.75–0.8 ms.
  - Gap until pass A of the next frame: 5.6–8.2 ms.
- Contents of pass A (`pl: dd`): 40 draws. Almost all are `fixed_frag_lph_cph`, centered on opaque 6-vertex quads. The scissor is almost full screen.
- Suspicion: the textures (wallpaper, icons, CA layer contents) are LINEAR, coming from IOSurface, and sampling from them is slow. Under analysis.
