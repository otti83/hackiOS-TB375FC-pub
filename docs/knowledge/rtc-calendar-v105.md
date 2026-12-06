---
name: rtc-calendar-v105
description: "2026-12-05 v105 everyday: MT6685 RTC over SPMI (PMIF SWINF2) sets the XNU calendar (hbd=12); basics diag findings"
metadata:
  node_type: memory
  type: project
  modified: 2026-12-04T18:03:09.740Z
---

On 2026-12-05 (overnight, user asleep), `package/Tb375fcBasicsDiag.cpp` was added; it is off unless `hbd=<mask>` is set.
- **SPMI reads work.** PMIF M 0x1cc04000, SWINF2, read-only. MT6363 chip id 0x63.
- **The MT6685 RTC (SID 9, TC 0x592..0x59e, year +1968) holds the real UTC time.**
- `clock_set_calendar_microtime` sets the clock. iPadOS now shows 2026 instead of 1969.

**v105 is the everyday image** (boot_a, args = v103b − hbx=1 + hbd=12, 998 B). Its fps (47.9) matches v103b.

Reviews: reviewer signed off v104 and v105 because reviewer hit its usage limit. Logs are in logs/stage2b-v104*/v105-run1, notes in notes/basics/v104-results.md.

**Why:** the clock showed 1969 because `IOPlatformExpert::getGMTTimeOfDay` is an empty stub (no RTC driver).

**How to apply:**
- The late probe runs at about 31 s, so the clock is set at about 34.6 s (launchd still logs 2026).
- Keypad reads at 0x1c00e000 are safe (all ffff when released).
- The Wi-Fi manifest is at EMI+0x3ae234. That is below 0xb00000, so the EMI MPU may block it; get reviewer's review before reading it.
- Buttons need the HID button device published (`native_hid_input_requested` is false today).
- Power and Vol+ need PMIC write-1-to-clear, which needs reviewer.

Related: charging-review-gate, review-reviewer-first
