# Charging plan (the tablet does not charge under XNU)

Written: 2026-12-03. Code: `package/Tb375fcBattery.cpp` on branch `battery` (`/root/stage2/device-tb375fc-17-battery`). Host tests: `tests/charger-sim/`.
**The write stage (`hakios-charger=2`) will not be run on the device until it passes the review (reviewer).** The first thing to run is the read-only stage (`hakios-charger=1`).

## 1. Why it does not charge (findings)

### Facts (buntOS's real-device records, docs/hw/lenovo-tb375fc.md and bringup-checklist)
- Values LK (the bootloader) leaves in the chip: **CV 4.35 V, ICHG 0.5 A, AICR (input current limit) 0.5 A, CHG_EN 1, watchdog off**, `0x133` = `0x80`.
  Basis: the record "LK values: CV 4.35 V, ICHG and AICR 0.5 A, CHG_EN 1, watchdog off", and the record of reading MediaTek's LK2 code ("LK puts input and charge at 500 mA and passes them on as they are regardless of the charger type").
- So expiry of the watchdog or a disabled CHG_EN is unlikely to be the cause. It is recorded that with buntOS's read-only driver, with no writes, charging continued with LK's values.
- A 500 mA input at 5 V is about 2.5 W. In buntOS's measurements, the load with the screen on is about 4.2 W (Linux, light CPU load). XNU runs the GPU and CPU, so it should be even larger. When the input is smaller than the load, the battery supplies the difference.
  - This matches the observations `-607 mA` and `-1138 mA` (a draw of about 2.6 to 4.9 W) (the load is estimated at about 5 to 7 W; not measured).
- Measurements in buntOS when the input was raised: on a Mac port (Rp 1.5 A), input 1.5 A, battery +0.52 to +0.55 A. On a wall charger 5 V 2 A, battery +1.17 A. At 5 V 3 A, input 2.74 A, battery +1.25 A (screen on).
- On a PC's USB port (Rp default, 500 to 900 mA), there is no way to raise it when the load is large. **It may not charge while connected to a PC.** A wall charger (Rp 1.5 A or more) is needed.

### What is not yet known (to be confirmed in the read stage)
1. The chip's actual values at XNU start-up (whether ICHG / AICR / WDT / HZ / CHG_EN after LK are as above).
2. The Rp the TCPC sees (the source's current indication). The TCPC after LK should be in the Rd state (buntOS's record: with the driver removed, `ROLE_CTRL` is `0x0a`).
3. The state of HZ (high-impedance mode). With HZ=1 the input is cut off and the battery supplies everything. buntOS's record has no HZ value.
4. If a PD charger gets no PD response, it drops VBUS once after about 20 seconds (buntOS's observation, patch 0151). XNU has no PD stack, so the same may happen.

Candidate causes in order of likelihood:
| Candidate | Likelihood | Check | Fix (minimal) |
|---|---|---|---|
| The 0.5 A input is smaller than the load | high | AICR reading and the TCPC's Rp | Raise AICR only when Rp is 1.5 A or more |
| HZ=1 | low | TOP1 bit 3 | Write 0 to HZ |
| The watchdog was enabled and expired | low (recorded as off after LK) | WDT bit 3 | Write 0 to WDT_EN |
| CHG_EN=0 | low | TOP1 bit 0 | Do not write (until the reason is known) |
| The source is a PC's USB (Rp default) | medium | Rp | Write nothing. Use a wall charger |

### 1.2 How to read the real-device reading (v86, level 1, PC USB port, steady state)
`ID 72 TOP1 a3 TOP2 43 AICR 12 MIVR 06 VCHG 2d ICHG 0a TMR d0 EOC 20 VSYS e8 WDT 01 BATCOMP 80 STAT 04 STAT0 c1 | TCPC vid 29cf pid 6375 ROLE 0a CC 11 PWR 0c`
| Value | How to read it |
|---|---|
| ID 0x72 | vendor 7, revision 2 |
| TOP1 0xa3 | bit0 CHG_EN=1, bit1 BUCK_EN=1, bit2 OTG_EN=0, bit3 HZ=0, bit6 BATFET_DIS=0. bit5 and bit7 are 1 (the meaning is not in the documentation; when writing, keep the value read) |
| AICR 0x12 | bit7 ILIM_EN=0, selector 18 = 500 mA |
| MIVR 0x06 | 3.9 V + 6 × 0.1 V = 4.5 V (when the input voltage falls below this, the input current is throttled) |
| VCHG 0x2d | VREC=0, selector 45 = 4.35 V |
| ICHG 0x0a | selector 10 = 500 mA |
| TMR 0xd0 | bit7 timer enabled, bits5:4 = 1 → 10 hours (buntOS's table: 0 = 5 hours, 1 = 10 hours, 2 = 15 hours, 3 = 20 hours). The meaning of bit6 is unknown |
| EOC 0x20 | bit1 TE=0 (**no termination**), bits7:4 = 2 → termination current 150 mA (if TE were enabled) |
| VSYS 0xe8 | bit7 BLEED_DIS_EN=1 |
| **WDT 0x01** | **bit3 (WDT_EN) = 0, so the watchdog is disabled.** bits1:0 = 1 is the choice of period if it were enabled; in buntOS's record 0 = 8 s, 1 = 40 s, 2 = 80 s, 3 = 160 s (stock's period is 40 s). That is, "disabled, period selection 40 s". LK turned it off, so even if XNU does nothing the chip does not revert by expiry |
| BATCOMP 0x80 | The same as LK's record (bit 6:4 = 0, bit 2:0 = 0 → no IR compensation. The meaning of bit7 is not in the documentation) |
| **STAT 0x04** | bits3:0 = 4 → **FAST (constant-current charging)**. The chip believes it is charging |
| **STAT0 0xc1** | bit0 PWR_RDY=1 (VBUS present). bit6 and bit7 are 1 (the meaning is not in the documentation; not looked at when writing) |
| TCPC ROLE 0x0a | Rd/Rd, no DRP (the state LK left) |
| TCPC CC 0x11 | bit4 = 1 (presenting Rd = sink), CC1 state = 1 (**Rp default, 500 mA**), CC2 = 0 (open) |
| TCPC PWR 0x0c | VBUS present (bit2), VBUS detection enabled (bit3). Initialized, not sourcing |
Conclusion: the chip stays at CHG_EN=1 and FAST, and since the input is limited to 500 mA, the battery covers the load (the gauge's current -485 to -822 mA). **As long as the power source presents Rp default (a PC's port), there is nothing software can do.** Boosting only makes sense with a wall charger of Rp 1.5 A or more.
**TE at 0 (no termination)** is the value of this model's LK. Even if boosted, it keeps charging at CV 4.35 V until the 10 hour timer, the same as LK's 500 mA charging (though the current in the constant-current region increases). Since the policy is not to rewrite this, the boost condition does not require TE; it requires the timer to be enabled and at most 10 hours.

## 2. Access path
- MT6375: I2C5 (physical 0x11f01000), address 0x34. The low byte of the register number 0x1xx is the register on the wire. ID is 0x100 (the upper 4 bits are 7).
- TCPC: address 0x4e on the same I2C5. Standard TCPCI (VID 0x29cf, PID 0x6375, ROLE_CTRL 0x1a, CC_STATUS 0x1d, POWER_STATUS 0x1e).
- I2C5's clock gate: `imp_iic_wrap_n` (0x11f02000), bit 1 (status 0xe00, open 0xe04). If the top-level i2c clock (bit 7 of topckgen 0x10000090) is stopped, nothing is done (the same check as I2C7).
- The procedure is the same as the FIFO-mode read verified on the real device with I2C7 (the gauge); only writes were added.

### Registers (from buntOS patches 0092/0093 and the documentation)
| Name | Number | Content |
|---|---|---|
| DEV_INFO | 0x100 | bit 7:4 = 7 (vendor), bit 3:0 = revision (real-device value after LK: 0x72) |
| CHG_TOP1 | 0x120 | bit0 CHG_EN, bit1 BUCK_EN, bit2 OTG_EN, bit3 HZ, bit6 BATFET_DIS |
| CHG_AICR | 0x122 | bit 6:0 = 100 mA + (sel−2) × 25 mA (from sel 2), bit7 ILIM_EN |
| CHG_MIVR | 0x123 | input voltage limit (read only) |
| CHG_VCHG | 0x125 | bit 6:0 = CV 3.9 V + sel × 10 mV, bit7 VREC (read only) |
| CHG_ICHG | 0x126 | bit 5:0 = 300 mA + (sel−6) × 50 mA (from sel 6) |
| CHG_TMR / EOC / VSYS | 0x127 / 0x128 / 0x129 | safety timer / termination current / system (read only) |
| CHG_WDT | 0x12a | bit3 WDT_EN |
| BAT_COMP | 0x133 | IR compensation (read only) |
| CHG_STAT | 0x134 | bit 3:0 IC_STAT: 0 sleep, 1 vbus_rdy, 2 trickle, 3 pre, 4 fast, 5 eoc, 6 background, 7 done, 8 fault, 15 OTG |
| CHG_STAT0 | 0x1e0 | bit0 PWR_RDY (VBUS present) |

## 3. Policy (reflecting reviewer's 2nd and 5th reviews)
- **With Rp default (a PC's port), nothing is written.** The write stage runs only (a) when a power source of Rp 1.5 A or more meets the conditions and the current is boosted, and (b) for stop, resume and pull-back after boosting. If not boosted, nothing is written (it stays as LK left it) even if the battery is hot, the voltage is high, or the gauge cannot be read. Also when the settings would change nothing (the target is the same as the present value), nothing is written and no responsibility is taken.
- The registers written are 4: `CHG_TOP1` (the single CHG_EN bit), `CHG_AICR`, `CHG_ICHG`, and, once before boosting, the **TE bit (enable termination)** of `CHG_EOC` (0x128). TE is a bit that stock sets in probe; if the current is raised while still in LK's state (TE=0), then after the driver stops, charging will not end until the 10 hour timer, so it is set first. The termination current (the upper 4 bits of EOC) is not changed. Nothing is written to the watchdog, HZ, CV, timer, MIVR, VSYS, BAT_COMP or the TCPC.
- **Check before every write (`chg_guard()`).** Right before every write, re-read ID, TOP1, STAT and STAT0, and write nothing if any of: the ID is wrong, I2C is uncertain, a present FAULT (regardless of VBUS), a remembered FAULT, boost (OTG), BATFET_DIS. There are also conditions per operation. Boost: "VBUS present, no HZ, CHG_EN and BUCK_EN are 1, in a charging state". Resume: "VBUS present, no HZ, BUCK_EN 1". Stop and pull-back: no additional conditions. The value to write is built from the value of the same register read just before (TOP1 is built from the value the guard read). The work to be done stays as "pending" and is retried in the next round. The FAULT history is cleared only when a read with the correct ID shows that there is no VBUS.
- **Boost conditions (the same conditions are used for 2 judgments and for the re-read before writing).** The charger chip's ID is correct. A round in which all PMU and TCPC reads succeeded. The TCPC's VID/PID are 0x29cf/0x6375, ROLE_CTRL is Rd/Rd, CC_STATUS shows Rd, not in connection search, only one CC pin is Rp (1.5 A or more), POWER_STATUS is VBUS present, VBUS detection enabled, initialized, not sourcing VBUS, not a debug accessory. VBUS (PWR_RDY) is present on the charger chip side. CHG_EN and BUCK_EN are 1, HZ 0, WDT_EN 0, CV selector is 45 or less (4.35 V), the safety timer is enabled and at most 10 hours, BAT_COMP & 0x77 is 0x00 (no IR compensation. The same as v86's measurement; the effective charge voltage is CV's 4.35 V), and STAT is VBUS_RDY to DONE. This holds twice in a row with the same CC pin and the same Rp, and the gauge is good (1 to 44 °C, below 4.40 V).
- The order of writes is TE → full re-read (TE enabled is also a condition) → ICHG (1000 mA) → full re-read → AICR (1500 mA). After each write, read back to confirm. If a re-read leaves the conditions, whatever has been raised so far is pulled back immediately and counting starts over. In a round where the re-read shows a wrong ID, nothing is written in that round, and the pull-back is left for the next trustworthy round. If the current AICR or ICHG already exceeds the cap (1500 mA), it is not taken over and nothing is written. If bit0 of EOC (the termination reset command) is 1, TE is not written. Input 1500 mA and charge 1500 mA are the absolute caps.
- **Responsibility for the boost starts from the moment the first frame is sent.** "Pull-back pending" remains until it is verified to be back at 500 mA or below. If nothing was written (stopped by the guard, same value), there is no responsibility.
- **Stop (only while boosted).** If the battery is outside 0 to 45 °C, at 4.45 V or more, or the gauge cannot be read 3 times in a row, that fact is **recorded as "stop pending" at the time the gauge is read** and does not go away until the next time a write is possible. When executing, set CHG_EN to 0 (only "stopped by us" if it is confirmed that we changed it from 1 to 0) and go back to 500 mA. These two are tried **independently**, and the failure of one does not abandon the other. "Stop pending" remains until both are confirmed.
- **Resume (only if we stopped it).** CHG_EN is set back to 1 only in a round with a full read, when the current gauge is good, VBUS is on the charger chip, the guard's resume conditions hold, the basic state (CV, timer, WDT, BAT_COMP) is confirmed, and the limit is confirmed at 500 mA. If someone else set CHG_EN to 0, do not touch it.
- **Pull-back.** When the power source leaves the conditions (Rp went down, VBUS disappeared, a read failed), go back to 500 mA in that round regardless of the gauge. In addition, while boosted, a **fast check every 20 ms** (3 reads: STAT0, CC_STATUS, POWER_STATUS. It runs in a dedicated work loop so as not to be disturbed by the gauge's waits, and I2C5 is serialized with one lock): if VBUS disappears, or Rp or the CC pin changes, pull back without waiting for the gauge, and count over. If the fast-check mechanism could not be created, do not boost. Even after a write failure has latched, pull-back and stop continue (the safe side). The latch stops only new boosts and resumes.
- The normal poll during boosting is 1 second (the timer reserves the next round before the work).
- If even one I2C transfer fails, I2C5 is never touched again (neither reads nor writes) for that boot. In that case, the already boosted current is left to the chip's own protections (TE, the 10 hour timer, CV 4.35 V).

## 4. Boot arguments (all off by default)
| Argument | Content |
|---|---|
| `hakios-charger=1` | **Read only.** Reports from the charger chip whether power is present (ExternalConnected) and the charge state. Logs all registers once a minute, or every time the state changes. The only write is the one that opens I2C5's clock gate (if it was closed). Needs the gauge mode (`hakios-battery-gauge=1`) |
| `hakios-charger=2` | Write stage. Only after the review and after checking the read results |
| `hakios-charger-max=N` | Upper limit of the input current in mA (500 to 1500, default 1500) |
| `hakios-charger-ichg=N` | Charge current when raised, in mA (500 to 1500, default 1000) |

## 5. What the write stage writes (exactly)
Each row applies only when `chg_guard()` passes.
| # | Condition | Write | Basis |
|---|---|---|---|
| W0 | The boost conditions hold and the re-read agrees. TE is 0 | `CHG_EOC` (0x128) ← re-read value / 0x02 | Patch 0093 (`F_TE`). The upper 4 bits (termination current) stay as read |
| W1 | After W0. ICHG differs from the target | `CHG_ICHG` (0x126) ← (re-read value & 0xc0) / 20 (1000 mA) | Patch 0093 (`F_CC`). The cap is fixed lower than patch 0091's table |
| W2 | After W1, the re-read still meets the conditions. AICR differs from the target | `CHG_AICR` (0x122) ← (re-read value & 0x80) / 58 (1500 mA). ILIM_EN is kept | Patch 0093 (`F_IAICR`) |
| W3 | Stop pending (a danger during boosting) and CHG_EN=1 | `CHG_TOP1` (0x120) ← the value the guard read & ~0x01 | Patch 0093 (`stop_charging`) |
| W4 | Stop pending, the power left the conditions, or as a result of the fast check, pull-back is pending | `CHG_AICR` ← (value read & 0x80) / 18 (500 mA), `CHG_ICHG` ← (value read & 0xc0) / 10 (500 mA). If already 500 mA or below, as is | Patch 0093. Only in the lowering direction |
| W5 | We stopped it and the resume conditions hold | `CHG_TOP1` ← the value the guard read / 0x01 | Same as above |
Values `chg_commit()` rejects: values of TOP1 with bit6 (BATFET_DIS) or bit2 (OTG_EN) set, AICR selectors outside 2 to 58, ICHG selectors outside 6 to 30, EOC values without TE set, and all other registers (including CV, WDT, HZ and the timer).

## 6. Dangers that may occur on the real device
1. When the input is raised to 1.5 A and the source can actually supply only 500 mA. The chip's MIVR (input voltage limit, LK's setting) throttles the input current to protect VBUS (buntOS uses the same configuration without AICL). Even so, the source may cut VBUS on overcurrent (there is a battery, so XNU does not go down).
2. A PD charger drops VBUS (after about 20 seconds) if there is no PD response. XNU has no PD stack.
3. If XNU freezes after the boost, the write stage leaves the chip at 500 mA to 1.5 A input, charging only under the chip's own safety timer (10 hours, set by LK). The temperature protection is only the chip's NTC, and the software's 0 to 45 °C check works only while XNU is running.
4. I2C5's timing and pin settings are left to the bootloader (I2C7 was confirmed to work in the same way).
5. There is one write that opens I2C5's clock gate (also in the read stage).
6. IsCharging is set true only when the charger chip is in a charging state and the gauge's current exceeds +20 mA. While the load exceeds the input, "connected, not charging" is displayed.

## 7. Procedure of the read stage (the first thing to run on the real device)
- Boot arguments: `hakios-battery-gauge=1 hakios-charger=1` (the existing `hbg=1` is also fine).
- What to look at:
  - The log lines `HakiOS charger (first)` and `HakiOS charger (poll)` (all registers, TCPC, Rp, state).
  - `tb375fc_charger_stats[16]`: [0] stage (3 = running), [2] Rp, [3] AICR read in mA, [4] ICHG in mA, [6] read failures, [8] to [12] bundles of registers.
  - The changes in STAT0 bit0, STAT, Rp and the gauge current with the USB PC / wall charger / unplugged.
- Comparison with Android's values (only `adb` reads. Do not read debugfs. MTK's debugfs brought the tablet down):
  `adb shell /debug_ramdisk/su -c 'cat /sys/class/power_supply/*/uevent'`, and `current_max`, `input_current_limit`, `constant_charge_current`, `status`, `voltage_max` and so on of `/sys/class/power_supply/{battery,usb,ac,mtk-master-charger,primary_chg}/`. This time there was no connected tablet, so it was not run.
  Compare with the read results whether AICR / ICHG on Android also change from LK's values (for example 3 A with PD).

## 8. Tests (host)
`tests/charger-sim/run.sh` (needs only clang++). A fake chip is placed under I2C, and the write stage is run in about 20 scenarios (Rp, temperature, voltage, gauge loss, OTG/BATFET_DIS/FAULT, wrong ID, read failure, read-back mismatch, cap rejection, unplugging). Result: all pass (about 30 checks, including the number of boosts, FAULT, read-back mismatch, TCPC failure, CC pin swap, unplugging right before boosting; it was also confirmed that deliberately broken code fails).

## 9. Status (2026-12-03)
- Review records: `review-rounds/round1-39fc746.txt` (NO SIGN-OFF), `round2-b9876bf.txt` (NO SIGN-OFF, 6 BLOCKERs in the write stage), `round3-8e1ab05.txt` (NO SIGN-OFF, 1 BLOCKER in the read stage), `round4-705fe49.txt` (**SIGN-OFF (level 1 only)**).
- **The read stage (`hakios-charger=1`) was approved at `705fe49`.** Tag `charger-level1-signoff`. Confirmed working on the real device (v86).
- The remaining points of round 4 (not a condition of approval): (1) After I2C5 fails midway, even if the power is unplugged and the remaining charge becomes 3 % or less, the stale "external power present" remains and the low-battery flag is not raised. (2) When the power is unplugged while the gauge is lost, the low-battery flag is not recomputed. (3) At 2 exits during start-up, the report of the bus-failure status bit is incomplete. All are display and log issues only, and no writes to I2C5 occur.
- The redesign of the write stage will be done after seeing the level 1 results on the real device. It will handle all the points of round 2 (verification of resume, re-check right before boosting, FAULT memory, holding the stop wait, the result of rollback, POWER_STATUS, response time to power changes, confirmation of the pair's autonomous protection).

- Following the real-device result (v86) of 2026-12-03, the write stage was rebuilt (commit `518bc7b`). `=2` reaches the boot arguments with this commit. **It will not be run on the device until reviewer approves.**
- Reflecting the 7 points of round 5 (`518bc7b`, only level 1 approved), the write stage was rebuilt once more (see the next record for the commit). Main changes: the guard right before writing now has per-operation conditions, and values are built from the read just before. Responsibility starts from the first frame. A present FAULT stops all writes. Resume requires power and the basic state. Stop and pull-back are tried independently. TE is set before boosting. BAT_COMP is checked. CC during connection search is rejected. A 100 ms fast check while boosted. The host tests, as in production, stop I2C after a failed transfer.

- Reflecting the 8 points of round 6 (`70a427f`, only level 1 approved) (see the next record for the commit). Main changes: at each stage after TE is written (before ICHG, before AICR), a full re-check including TE enabled. Do not write bit0 of EOC. BAT_COMP only 0x00. Cap check before taking over. The fast check is 20 ms, a dedicated work loop, and the I2C5 lock. Resume requires a valid sink connection. If a re-check leaves the conditions, pull back immediately and count over. The host tests forbid transfers after a failed transfer (as in production). Level 1 does not depend on the allocation of the fast check.
- **Points where reviewer demands proof (cannot be resolved in code):** (1) Autonomous cutoff on battery temperature when XNU or I2C5 is lost. The documentation does not say whether the chip itself watches temperature. Stock Android and buntOS also monitor the battery temperature **in software only** (stock's charging framework JEITA, buntOS's `charge-guard`). This model is designed to charge at up to 3 A. This driver caps the input and charge current at 1.5 A with a default charge of 1.0 A (about 0.1 C of 10200 mAh), smaller values than stock. (2) USB Type-C's tSinkAdj (60 ms). The 20 ms fast check has margin in normal operation, but there is no scheduling guarantee.

## 10. Status update (round 7, `9d58209`) — the write stage is not approved
- Round 7: level 1 keeps its approval (SIGN-OFF (level 1 only)), level 2 is NO SIGN-OFF (record: `review-rounds/round7-9d58209.txt`).
- 2 points that cannot be resolved in code (reviewer's demands):
  1. **Documentation of autonomous battery-temperature cutoff.** reviewer asks for the basis on which the chip or the battery board itself stops charging when the battery goes outside the temperature range even after XNU or I2C5 is lost (the thresholds of the real battery board's protection circuit and its recovery behavior). The judgment is that equivalence with stock Android or buntOS is not enough.
  2. **A guarantee of lowering the input within USB Type-C's tSinkAdj (60 ms).** XNU has no real-time guarantee, and with an implementation in which one I2C transfer waits up to 40 ms, no upper bound can be shown.
- Points fixable in code (not addressed, still `9d58209`): (a) the normal poll overwrites the record of a connection change seen before the fast check, (b) a path that does not confirm TE or the current cap in a later re-read, (c) the 2 work loops read shared state outside the lock, (d) the record of responsibility when an inherited value below 500 mA is raised to 500 mA, (e) the order of reserving the fast check.
- A decision is needed: (1) for the 2 points above, prepare the documentation of the real battery board and chip (or Android's records); (2) whether to proceed with the purpose of boosting (input 0.5 A → 1.5 A) in a form where the user accepts the remaining dangers (because of the rule that nothing is run on the device without reviewer's approval, this case requires changing the rule itself); (3) whether to drop the write stage and keep only the read stage (level 1) and the confirmation of values with a wall charger.
