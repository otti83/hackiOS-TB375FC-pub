p='charging-plan.md'
s=open(p,encoding='utf-8').read()
a=s.index('## 3. Policy')
b=s.index('## 4. Boot arguments')
new3='''## 3. Policy (rebuilt to address every BLOCKER from the reviewer's 2nd review)
- **Nothing is written on Rp default (a PC port).** The write stage runs only (a) when an Rp 1.5 A or higher supply meets the conditions and the current is raised, and (b) for the stop, resume and pull-back after the raise. If the current has not been raised, nothing is written even if the battery is hot, the voltage is high, or the gauge cannot be read (it stays as LK left it).
- Only three registers are written: `CHG_TOP1` (only the single CHG_EN bit), `CHG_AICR` and `CHG_ICHG`. The watchdog, HZ, CV, timer, termination current, MIVR, VSYS, BAT_COMP and TCPC are never written.
- **Check before every write (`chg_inhibited()`).** Immediately before every write, ID, TOP1, STAT and STAT0 are read again. If any of these holds, nothing is written: wrong ID, boost (OTG), BATFET_DIS, FAULT (remembered until VBUS disappears; remembered whichever read sees it), or I2C uncertain. The work stays "pending" and is retried on the next pass.
- **Conditions for raising the current (the same conditions are used for 2 evaluations and for 2 re-reads just before writing).** The charger chip ID is correct. A pass where all PMU and TCPC reads succeeded. TCPC VID/PID is 0x29cf/0x6375, ROLE_CTRL is Rd/Rd, CC_STATUS shows Rd with only one CC pin at Rp (1.5 A or higher), POWER_STATUS shows VBUS present, VBUS detection enabled, initialized, not sourcing VBUS, and not a debug accessory. On the charger chip, VBUS (PWR_RDY) is present. CHG_EN and BUCK_EN are 1, HZ is 0, WDT_EN is 0, the CV selector is 45 or less (4.35 V), the safety timer is enabled and 10 hours or less, and STAT is VBUS_RDY to DONE. This must hold twice in a row on the same CC pin and the same Rp, and the gauge must be good (1 to 44 degC, inside the 0 to 45 degC range, and below 4.40 V).
  The termination current (TE) is **not required**. After LK the real device has TE=0 and ends charging only by the 10-hour timer (section 1.2 below). Raising the current does not change this way of ending.
- The writes go in this order: ICHG (1000 mA), re-read, AICR (1500 mA). Each write is read back and verified. 1500 mA input and 1500 mA charge are absolute upper limits.
- **From the moment the current is raised, "pull-back is pending".** This state stays until the value is verified to be back at 500 mA or lower.
- **Stop (only while raised).** If the battery is outside 0 to 45 degC, at 4.45 V or higher, or the gauge cannot be read 3 times in a row, that fact is **recorded as "stop pending" at the moment the gauge is read** and is not cleared until the next pass that can write (even if a later pass is good). The action is to set CHG_EN to 0 (it counts as "stopped by us" only when we confirmed that we changed it from 1 to 0) and return to 500 mA. "Stop pending" stays until both are confirmed.
- **Resume (only when we stopped it).** On a pass with a complete read, if the current gauge shows 1 to 44 degC and below 4.40 V, set CHG_EN back to 1. If someone else set CHG_EN to 0, do not touch it.
- **Pull-back.** When the supply no longer meets the conditions (Rp dropped, VBUS disappeared, a read failed), return to 500 mA on that pass if the PMU can be read, whether or not the gauge is available. Even after a write fails and latches, pull-back and stop continue (safe side). The latch only blocks new raises and resumes.
- While raised, polling is every 1 second (a supply change is noticed within 1 second. This does not reach the USB Type-C tSinkAdj of 60 ms, but the supply's own protection and the chip's input voltage limit MIVR 4.5 V cover the gap. PD is not used, so a case where the supply changes Rp and expects a response is not considered).
- If I2C ends with no response or a failure, I2C5 is never touched again for the rest of that boot.

'''
s=s[:a]+new3+s[b:]
a=s.index('## 5. What the write stage writes')
b=s.index('## 6. Dangers that can occur on the real device')
new5='''## 5. What the write stage writes (exact)
Each row applies only when `chg_inhibited()` passes. `chg_write()` checks the value and verifies it by reading back.
| # | Condition | Write | Basis |
|---|---|---|---|
| W1 | All raise conditions are met and the re-read just before writing agrees | `CHG_ICHG` (0x126) <- (value read & 0xc0) / 20 (1000 mA). Re-read. `CHG_AICR` (0x122) <- (value read & 0x80) / 58 (1500 mA) | Patch 0093 (`F_CC`, `F_IAICR`). The limit is fixed lower than the table in patch 0091. ILIM_EN is kept |
| W2 | Stop pending (danger while raised) and CHG_EN=1 | `CHG_TOP1` (0x120) <- re-read value & ~0x01 | Patch 0093 (`stop_charging`) |
| W3 | Stop pending, or the supply no longer meets the conditions and pull-back is pending | `CHG_AICR` <- (value read & 0x80) / 18 (500 mA), `CHG_ICHG` <- (value read & 0xc0) / 10 (500 mA). If already 500 mA or lower, leave as is | Patch 0093. Lowering direction only |
| W4 | We stopped it, a pass with a complete read, and the current gauge is good | `CHG_TOP1` <- re-read value / 0x01 | Same |
Values `chg_write()` rejects: any TOP1 value with bit6 (BATFET_DIS) or bit2 (OTG_EN) set, an AICR selector outside 2 to 58, an ICHG selector outside 6 to 30, and every other register.

'''
s=s[:a]+new5+s[b:]
# decode section inserted before section 2
a=s.index('## 2. Access path')
dec='''### 1.2 How to read the real-device reading (v86, level 1, PC USB port, steady state)
`ID 72 TOP1 a3 TOP2 43 AICR 12 MIVR 06 VCHG 2d ICHG 0a TMR d0 EOC 20 VSYS e8 WDT 01 BATCOMP 80 STAT 04 STAT0 c1 | TCPC vid 29cf pid 6375 ROLE 0a CC 11 PWR 0c`
| Value | Meaning |
|---|---|
| ID 0x72 | Vendor 7, revision 2 |
| TOP1 0xa3 | bit0 CHG_EN=1, bit1 BUCK_EN=1, bit2 OTG_EN=0, bit3 HZ=0, bit6 BATFET_DIS=0. bit5 and bit7 are 1 (no meaning in the docs; when writing, keep them as read) |
| AICR 0x12 | bit7 ILIM_EN=0, selector 18 = 500 mA |
| MIVR 0x06 | 3.9 V + 6 x 0.1 V = 4.5 V (limits input current if the input voltage falls below this) |
| VCHG 0x2d | VREC=0, selector 45 = 4.35 V |
| ICHG 0x0a | selector 10 = 500 mA |
| TMR 0xd0 | bit7 timer enabled, bits5:4 = 1 -> 10 hours (buntOS table: 0 = 5 h, 1 = 10 h, 2 = 15 h, 3 = 20 h). bit6 meaning unknown |
| EOC 0x20 | bit1 TE=0 (**no termination**), bits7:4 = 2 -> termination current 150 mA (if TE were on) |
| VSYS 0xe8 | bit7 BLEED_DIS_EN=1 |
| **WDT 0x01** | **bit3 (WDT_EN) = 0, so the watchdog is disabled.** bits1:0 = 1 selects the period if enabled; the buntOS record says 0 = 8 s, 1 = 40 s, 2 = 80 s, 3 = 160 s (stock period is 40 s). So "disabled, period selection 40 s". LK turned it off, so even if XNU does nothing, the chip does not revert on expiry |
| BATCOMP 0x80 | Same as the LK record (bits 6:4 = 0, bits 2:0 = 0 -> no IR compensation. The meaning of bit7 is not in the docs) |
| **STAT 0x04** | bits3:0 = 4 -> **FAST (constant-current charging)**. The chip believes it is charging |
| **STAT0 0xc1** | bit0 PWR_RDY=1 (VBUS present). bit6 and bit7 are 1 (no meaning in the docs; not looked at when writing) |
| TCPC ROLE 0x0a | Rd/Rd, no DRP (state left by LK) |
| TCPC CC 0x11 | bit4 = 1 (presenting Rd = sink), CC1 state = 1 (**Rp default, 500 mA**), CC2 = 0 (open) |
| TCPC PWR 0x0c | VBUS present (bit2), VBUS detection enabled (bit3). Initialized, not sourcing |
Conclusion: the chip stays in FAST with CHG_EN=1, but the input is limited to 500 mA, so the battery covers the load (gauge current -485 to -822 mA). **As long as the supply presents Rp default (a PC port), software can do nothing.** Raising the current only matters with a wall charger of Rp 1.5 A or higher.
**TE = 0 (no termination)** is the value LK sets on this device. As with LK's 500 mA charging, after raising the current it still charges at CV 4.35 V until the 10-hour timer (but the current in the constant-current stage increases). Since the policy is not to rewrite this, the raise conditions do not require TE; they require the timer to be enabled and 10 hours or less.

'''
s=s[:a]+dec+s[a:]
s=s.replace('- **Read stage (`hakios-charger=1`) approved at `705fe49`.** Tag `charger-level1-signoff`. The write stage (`=2`) is not approved, and the boot argument is rounded down to 1 so it does not arrive.','- **Read stage (`hakios-charger=1`) approved at `705fe49`.** Tag `charger-level1-signoff`. Verified working on the real device (v86).')
s+='''
- 2026-12-03 real-device result (v86): the write stage was rebuilt (commit `518bc7b`). `=2` now reaches the boot arguments with this commit. **Do not run it on the real device until the reviewer approves.**
'''
open(p,'w',encoding='utf-8').write(s)
