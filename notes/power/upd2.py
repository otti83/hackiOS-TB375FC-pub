# One-off script that rewrote sections 3 and 5 of charging-plan.md.
# The section-heading anchors below match the English headings of the translated document.
p='charging-plan.md'
s=open(p,encoding='utf-8').read()
a=s.index('## 3. Policy')
b=s.index('## 4. Boot arguments')
n3='''## 3. Policy (reflects the 2nd and 5th reviewer reviews)
- **Nothing is written on an Rp default (PC port).** The write stage runs only (a) when a supply of Rp 1.5 A or more meets the conditions and the current is raised, and (b) for stopping, resuming and pulling back after the raise. If the current has not been raised, nothing is written even if the battery is hot, the voltage is high, or the gauge cannot be read (it stays as LK left it). Nothing is written, and no responsibility is taken, when raising would change nothing either (the target equals the present value).
- There are four registers written: `CHG_TOP1` (the 1 bit CHG_EN), `CHG_AICR`, `CHG_ICHG`, and, once before raising, the **TE bit (enable termination)** of `CHG_EOC` (0x128). TE is a bit that stock sets in probe. If the current were raised with the LK state (TE=0), charging would not end until the 10-hour timer after the driver stops, so it is set first. The termination current (the upper 4 bits of EOC) is not changed. Nothing is written to the watchdog, HZ, CV, timer, MIVR, VSYS, BAT_COMP or TCPC.
- **A check before every write (`chg_guard()`).** Right before every write, ID, TOP1, STAT and STAT0 are read again, and nothing is written if any of these hold: the ID is wrong, I2C is uncertain, there is a current FAULT (regardless of whether VBUS is present), there is a remembered FAULT, boost (OTG), or BATFET_DIS. In addition there are conditions per operation. Raising: "VBUS present, no HZ, CHG_EN and BUCK_EN are 1, in a charging state". Resuming: "VBUS present, no HZ, BUCK_EN 1". Stopping and pulling back: no extra conditions. The value to write is built from the value of the same register read just before (TOP1 is built from the value the guard read). The job to be done remains as "pending" and is retried the next time. The FAULT history is cleared only when a read with a correct ID shows that VBUS is absent.
- **Conditions for raising (the same conditions are used for 2 decisions and for the re-read before writing).** The charger chip ID is correct. A round in which all PMU and TCPC reads succeeded. The TCPC VID/PID is 0x29cf/0x6375, ROLE_CTRL is Rd/Rd, CC_STATUS shows Rd, it is not in connection search, only one CC pin shows Rp (1.5 A or more), and POWER_STATUS shows VBUS present, VBUS detection enabled, initialized, not sourcing VBUS, and not a debug accessory. On the charger chip side VBUS (PWR_RDY) is present. CHG_EN and BUCK_EN are 1, HZ is 0, WDT_EN is 0, the CV selector is 45 or less (4.35 V), the safety timer is enabled and 10 hours or less, BAT_COMP & 0x77 is 0x00 or 0x11 (stock's value), and STAT is VBUS_RDY to DONE. This holds twice in a row on the same CC pin and the same Rp, and the gauge is good (1 to 44 °C, below 4.40 V).
- The order of writing is TE → ICHG (1000 mA) → re-read → AICR (1500 mA). After each write it is read back and checked. If the re-read leaves the conditions, whatever has been raised so far is pulled back immediately. Input 1500 mA and charging 1500 mA are absolute upper limits.
- **Responsibility for raising starts at the moment the first frame is sent.** "Pull-back pending" remains until it is back to 500 mA or less with verification. If nothing was written (stopped by the guard, or the value was the same), there is no responsibility.
- **Stop (only while raised).** If the battery is outside 0 to 45 °C, at or above 4.45 V, or the gauge cannot be read 3 times in a row, that fact is **recorded as "stop pending" at the moment the gauge is read**, and does not go away until the next time a write is possible. Execution sets CHG_EN to 0 (only when it can be confirmed that it went from 1 to 0 by us is it "stopped by us"), and returns to 500 mA. These two are attempted **independently of each other**, and if one fails the other is not abandoned. "Stop pending" remains until both are confirmed.
- **Resume (only if we stopped it).** In a round of complete reads, CHG_EN is set back to 1 only when the current gauge is good, the charger chip has VBUS, the guard's resume conditions are met, the basic state (CV, timer, WDT, BAT_COMP) and the limit of 500 mA are confirmed. If someone else set CHG_EN to 0, we do not touch it.
- **Pull-back.** When the supply leaves the conditions (Rp dropped, VBUS disappeared, a read failure), it is returned to 500 mA in that round regardless of whether the gauge is available. In addition, while raised there is a **fast check every 100 ms** (3 reads: STAT0, CC_STATUS, POWER_STATUS), and if VBUS disappears or Rp or the CC pin changes, it is pulled back without waiting for the gauge. Even after a write failure has latched, pull-back and stop continue (the safe side). The latch stops only new raising and resuming.
- The normal poll while raised is 1 second (the timer reserves the next round before the work).
- If even one I2C transfer fails, I2C5 is never touched again (neither reads nor writes) during that boot. In that case the current that has been raised is left to the chip's own protections (TE, the 10-hour timer, CV 4.35 V).

'''
s=s[:a]+n3+s[b:]
a=s.index('## 5. What the write stage writes')
b=s.index('## 6. Hazards that can occur on the device')
n5='''## 5. What the write stage writes (exactly)
Each row applies only when `chg_guard()` has passed.
| # | Condition | Write | Basis |
|---|---|---|---|
| W0 | The raising conditions are met, and the same on re-read. TE is 0 | `CHG_EOC` (0x128) ← re-read value / 0x02 | Patch 0093 (`F_TE`). The upper 4 bits (termination current) stay as read |
| W1 | After W0. ICHG differs from the target | `CHG_ICHG` (0x126) ← (re-read value & 0xc0) / 20 (1000 mA) | Patch 0093 (`F_CC`). The upper limit is fixed lower than the table of patch 0091 |
| W2 | After W1, and the re-read still meets the conditions. AICR differs from the target | `CHG_AICR` (0x122) ← (re-read value & 0x80) / 58 (1500 mA). ILIM_EN is kept | Patch 0093 (`F_IAICR`) |
| W3 | Stop pending (a hazard while raised) and CHG_EN=1 | `CHG_TOP1` (0x120) ← the value the guard read & ~0x01 | Patch 0093 (`stop_charging`) |
| W4 | Stop pending, the supply left the conditions, or pull-back is pending as a result of the fast check | `CHG_AICR` ← (read value & 0x80) / 18 (500 mA), `CHG_ICHG` ← (read value & 0xc0) / 10 (500 mA). Each is left as is if already 500 mA or less | Patch 0093. Only downward |
| W5 | We stopped it and the resume conditions are met | `CHG_TOP1` ← the value the guard read / 0x01 | Same as above |
Values that `chg_commit()` rejects: values that set bit6 (BATFET_DIS) or bit2 (OTG_EN) of TOP1, an AICR selector outside 2 to 58, an ICHG selector outside 6 to 30, an EOC value without TE set, and all other registers (including CV, WDT, HZ and the timer).

'''
s=s[:a]+n5+s[b:]
s+='''- Reflecting the 7 findings of the 5th review (`518bc7b`, only level 1 approved), the write stage was rebuilt once more (see the next record for the commit). Main changes: the guard right before writing has conditions per operation, and values are built from the read just before. Responsibility starts from the first frame. A current FAULT stops all writes. Resuming requires the supply and the basic state. Stop and pull-back are attempted independently. TE is set before raising. BAT_COMP is checked. A CC in connection search is rejected. A fast 100 ms check while raised. The host test stops I2C on a failed transfer, as in production.
'''
open(p,'w',encoding='utf-8').write(s)
