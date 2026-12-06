# v87 result (2026-12-03 16:51, m8g page swipes, GPU 820 MHz, 300 s, STOP → back to Android via PSCI)
- Brightness: **backboardd did not crash even with all items exposed (hbp=0)** (0 EL0 aborts).
  - What worked was adding three current keys (current-for-max/mid-backlight, hardware-max-current-limit) to the calibration dictionary.
  - Request from iPadOS: brightness 2048 → level 2048. Writing CON1 and reading back matched.
- 0 freezes. The home screen was normal for 210 s. Page swipes run at 51–53 fps.
- The charger IC read (hch=1) and the battery gauge worked as in v86.
- **v87 becomes the new everyday default.**
