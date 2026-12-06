---
name: charging-review-gate
description: Charger-IC writes (charging under XNU) run on the device only after an reviewer (reviewer CLI) sign-off; read-only stage first
metadata:
  node_type: memory
  type: feedback
  modified: 2026-12-03T08:16:44.388Z
---

2026-12-03, the user on charging: investigate it with extra care, and run it only after the reviewer (reviewer) review has definitely passed.

**Why:** writes to the charger IC (MT6375 / charge pump) can damage the battery or the hardware. Every other gate is "safety-only, reviewer as fallback"; this one is stricter.

**How to apply:**
- Charging work goes in stages: a read-only register dump first, then the least invasive fix (a watchdog kick or clearing HZ before any current/voltage programming).
- Never raise the voltage above the Android/bootloader values. Never touch OVP or thermal settings. Stop writing on any read error. Charge only between 0 and 45 °C.
- No device run with charger writes until reviewer signs off. Don't substitute reviewer; wait if reviewer is at its usage limit.

Status 2026-12-03: the read-only stage (705fe49) is signed off and runs (v86/v87). The write stage failed 7 reviewer rounds; the user chose to **hold it (option B)**, so charging is left to Android. Don't reopen this unless the user asks, or long XNU sessions become necessary.

Related: review-reviewer-first, dev-efficiency.
