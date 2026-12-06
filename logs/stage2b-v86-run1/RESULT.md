# v86 / v85e / v85f results (2026-12-03 16:18–16:37, 300 s each, STOP → back to Android via PSCI)

## v86: charger IC read (hch=1, no writes to the charger IC)
- MT6375: ID 72, TOP1 a3 (CHG_EN 1), AICR 0x12 (**500 mA**), ICHG 0x0a (500 mA), VCHG 0x2d, WDT 01, STAT 04.
- TCPC: vid 29cf, pid 6375, CC 11, **Rp 500 mA** (a PC's USB, the default current).
- Gauge: 4322 → 4285 mV, -485 to -822 mA, ExternalConnected 1, IsCharging 0.
- Conclusion: charging is enabled, but the input limit is 500 mA, which is not enough for XNU's consumption. It cannot be raised on a PC's USB (Rp 500 mA). Fixing it needs both a wall charger (Rp 1.5 A / 3 A) and a write stage that passes the reviewer's review.

## v85e: expose all brightness items (hbp=0)
- backboardd crashed 15 times (EL0 abort). It is now confirmed that **exposing the brightness scale (the calibration and marketing tables) causes the crash**.

## v85f: no scale tables (hbp=4), with the nits fix
- No crash. Requests arrived from iPadOS:
  - request #1: brightness-nits, raw 0 → level 5 (the minimum visible brightness; it does not turn the light off).
  - request #2: brightness 2048 → level 2048.
- Both writes to CON1 matched on read-back. **Brightness control from iPadOS now reaches the hardware.**
