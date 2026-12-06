# Battery plan (real remaining charge and charging state)

Created: 2026-12-03. Branch `battery` (commit 5407be7); the working tree is `/root/stage2/device-tb375fc-17-battery` on WSL. `/root/stage2/device-tb375fc-17` on main was not touched.

## 1. Hardware (findings)

| Component | Details | Basis |
|---|---|---|
| Fuel gauge | **Mitsumi MM8013(A)**, external. I2C7, address 0x55 | buntOS DTS `&i2c7 { fuel-gauge@55 { compatible = "mitsumi,mm8013"; ... } }` |
| Charger IC | **MT6375** (charger + TCPC), I2C5 address 0x34 | buntOS DTS, patches 0046/0047/0093 |
| Charge pump | UPM6720 (0x65/0x66) or NU2115 (0x6d/0x6e), I2C10 | buntOS DTS, patches 0048/0176 |
| Battery | About 10200 mAh, charge voltage up to 4.34 V (the lowest table value in stock) | DTS `battery` node, docs/MT6897_HARDWARE.md |
| PMIC | MT6363 / MT6368 / MT6685 (SPMI). **The gauge is not here** | The PMIC is used for the power key and RTC |

Conclusion: this is not a "gauge built into a PMIC such as MT6363 (mtk_gauge)"; the design **reads an external MM8013 over I2C**. SPMI and PWRAP are not needed.

### Access path
- I2C7 controller: physical 0x11d02000 (`mediatek,mt6897-i2c`, MT8188-compatible, register table is mainline's `mt_i2c_regs_v3`).
- Clock gate: `imp_iic_wrap_s` (0x11d03000); I2C7 is bit 2, status 0xe00, clear (open) 0xe04, set (close) 0xe08.
- Pin configuration: the i2c7 node in the buntOS DTS has no pinctrl, yet the gauge can still be read, so the bootloader is assumed to have configured it (unconfirmed).
- There is no I2C driver at all on the XNU side (the device repo was grepped). So MMIO is read and written directly (the same `ml_io_map` approach as `Mt6897GpuPower.cpp`).

### MM8013 registers (16-bit, little-endian, SMBus read word)
| Register | Contents |
|---|---|
| 0x06 | Temperature (0.1 K) |
| 0x08 | Voltage (mV) |
| 0x0a | Flags: bit0 DSG (discharging), bit8 CHG (charging), bit9 FC (fully charged), bit11 CHG_INH (charge inhibit), and others |
| 0x0c / 0x0e / 0x3c | Nominal capacity / full charge capacity / design capacity (mAh) |
| 0x14 | Average current (s16 mA). **Positive means charging** (confirmed by buntOS patch 0152) |
| 0x2a | Cycle count |
| 0x2c | SOC (%) |

What is known from the real device (buntOS records):
- Reads need a 4 ms interval and 3 retries with 10 ms between retries (following the vendor driver). A case where only the low byte of a word read was corrupted has also been reported.
- The charger terminates at 4.34 V, and the gauge stays at 89-90 %. buntOS divides back with `charged-soc-percent = 88` to make it 100 %.
- The write to `REG_BATID` (0x0008) at initialization is unnecessary, so **no writes are made**.

## 2. What iPadOS reads
Properties of `IOPMPowerSource` (equivalent to `AppleSmartBattery`). `Tb375fcBattery.cpp` (v22) already publishes a fixed-value power source based on UniXNU-sheng's `ShengBattery.cpp`; that class and its publishing procedure are used as is.

Keys used: `CurrentCapacity` (0-100 %), `MaxCapacity` (100), `IsCharging`, `ExternalConnected`, `ExternalChargeCapable`, `FullyCharged`, `Voltage` (mV), `Amperage` / `InstantAmperage` (mA, charging positive), `Temperature` (0.01 °C), `CycleCount`, `AppleRawCurrentCapacity` / `AppleRawMaxCapacity` / `DesignCapacity` (mAh), `AtCriticalLevel`, `BatteryInstalled`. The percentage and charging icon in the status bar are derived from `CurrentCapacity`/`MaxCapacity` and `IsCharging`/`ExternalConnected`.

## 3. Sources to reuse (in DRIVER_POLICY order)
1. Same device: buntOS's TB375FC Linux (MM8013 patches 0079/0152/0178-0180, DTS, i2c and imp-iic-wrap clock patches 0042-0044).
2. Same SoC: the FIFO path of `i2c-mt65xx` in the OnePlus MT6897 kernel (mentioned in buntOS commit messages; the actual source is not available locally).
3. XNU: UniXNU-sheng's `ShengBattery.cpp` / `BatteryProbe.cpp` (class shape, work loop + timer, late registration). The existing HakiOS implementation has no I2C driver.
4. Linux: mainline `mm8013.c` and `i2c-mt65xx.c` (fetched into `/root/stage2/battery-ref/`, outside the repository).
5. Own work: detecting charger presence and charging state (below), boot arguments, safety checks.

Entry to add to DRIVER_PROVENANCE.md (not yet added): "MM8013 read, I2C7 FIFO read, HakiOS battery branch. From Linux mm8013.c + buntOS patches + the i2c-mt65xx.c v3 register table + ShengBattery.cpp. No writes. Not tested on the real device".

## 4. Minimal version (implemented, branch `battery`)
- Changes only `package/Tb375fcBattery.cpp` (the build script picks up only one file, so no header was added).
- Enabled by the boot argument `hakios-battery-gauge=1` (default 0; with 0 the current fixed values remain). `hakios-battery-poll=N` (seconds, default 10), `hakios-battery-full=N` (default 88).
- At startup it `ml_io_map`s the I2C7 MMIO and imp_iic_wrap_s, and if the I2C7 clock gate is closed it opens **only that one**. TIMING and the like are used as the bootloader left them, and no soft reset is done (a reset would erase the timing).
- Runs SMBus read word in FIFO mode (RS + DIR_CHANGE, TRANSFER_LEN=1, AUX=2, TRANSAC_LEN=2). The 4 ms interval and 3 retries follow the vendor.
- On the first read it checks that SOC, voltage, temperature, and capacity are plausible (SOC<=100, 3.0-4.6 V, -20 to 80 °C, full charge capacity 1000-30000 mAh); if not, it keeps the fixed values.
- Decisions:
  - ExternalConnected = no DSG flag, or current > +20 mA
  - IsCharging = external power present and not fully charged and not CHG_INH and (CHG flag or current > +20 mA)
  - Percentage = SOC divided back by `full` (88) and capped at 100. 100 if the FC flag is set
- Updated by a work loop timer. Results are left in `tb375fc_battery_stats[16]` (stage, raw SOC, mV, mA, flags, temperature, success/failure counts, I2C timing left by the bootloader, the original state of the gate, INTR_STAT on failure).
- MT6375 (I2C5) is not touched. Detecting "charger present" using the charger's status registers is stage 2.
- The change is 251 lines added and 25 deleted. Host checking was only clang `-fsyntax-only` with stub headers (no warnings). An actual build has not been done.

## 5. Risks
1. **The I2C7 timing and pin configuration are left to the bootloader.** If the bootloader does not use I2C7, the bus may not respond, or its speed may remain unknown. In that case it falls back to the fixed values, and the cause can be found from `stats[3]=-2`, `stats[11..13]`, and `stats[15]`. The next steps would be a timing calculation equivalent to `mtk_i2c_set_speed` in `i2c-mt65xx` (which needs a clock measurement) and GPIO mode setup.
2. **The FIFO path is unverified.** Mainline is DMA-only, and FIFO knowledge comes from the vendor driver. The handling of TRANSFER_LEN_AUX may differ for the write→read combination. Even on failure there are no writes; it just falls back to the fixed values.
3. **Other components on I2C7** (the agent-B notes say the FSA4480 USB-C audio switch is at address 0x43) share the same bus. There is no other driver on the XNU side, so there is no conflict, but firmware may still be using it.
4. The upper-level clocks (the `i2c` top mux and the DMA bclk of `pericfg_ao`) are not opened. The FIFO path is expected not to use the DMA clock, but this is unconfirmed.
5. Decision heuristic: under heavy load, DSG may be set even with external power. In that case "no external power" is displayed. The stage 2 MT6375 read can resolve this.
6. Gauge byte corruption (reported by buntOS): value plausibility checks are in place, but they cannot prevent small errors that pass the checks. A proposal for the next version is to read twice and confirm a match.
7. Because charge termination is at 4.34 V, the gauge stops at about 89 %. `full=88` is based on a single observation. It may change as the battery ages.
8. The sign of `Amperage` follows the Apple device convention (discharge negative) while using the gauge's sign (charging positive) as is. The display on the iOS side is unconfirmed.

## 6. What is needed for testing (not yet tested on the real device)
- Include the `battery` branch's `package/Tb375fcBattery.cpp` in the next build (only this file conflicts with other work on main; if main does not touch the same file, a cherry-pick or file replacement is enough).
- Add `hakios-battery-gauge=1` to the boot arguments (optionally `hakios-battery-poll=5`).
- Check: the `HakiOS battery: MM8013 gauge live (...)` line in the log, `[3]` of `tb375fc_battery_stats` (4 means success) and `[4]` to `[8]`, the status bar percentage and charging icon, and how `[7]` (flags) and `[6]` (sign of the current) change when USB is plugged and unplugged.
- On failure: look at `[3]` and `[11]` to `[15]` (risk 1 above).
- Comparing the battery value read once with the Android-side value (`dumpsys battery` etc.) will confirm the divide-back value (88).

## 7. Next stages
1. Read MT6375 (I2C5, 0x34) to obtain "charger present" and the charging state directly (reuse the register definitions of buntOS patches 0047/0092; no writes).
2. A version that sets the I2C timing itself (only if risk 1 occurs).
3. `AdapterDetails` (charger wattage) and time remaining (gauge 0x16/0x18).
