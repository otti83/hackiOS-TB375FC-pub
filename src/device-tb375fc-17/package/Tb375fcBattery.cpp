// SPDX-License-Identifier: BSD-2-Clause-Patent
// HakiOS v22: a fixed battery for iOS until the MT6897 fuel gauge has a driver. An IOPMPowerSource with constant values, so the status
// bar and the lock screen stop showing an empty (red, 0 %) battery.
// HakiOS battery branch: an optional live mode (hakios-battery-gauge=1) that reads the real fuel gauge, a Mitsumi MM8013 on I2C7
// (0x11d02000, address 0x55). Read-only: no register of the gauge or the PMIC is written. See notes/power/battery-plan.md.
// hakios-charger=1/2 (default off, needs the gauge mode): the MT6375 charger on I2C5, read-only at level 1, a few guarded writes at level 2
// (notes/power/charging-plan.md, notes/power/charging-review-brief.md). Level 2 must not run before the review has signed off.
//
// Reused (DRIVER_PROVENANCE.md), UniXNU-sheng 9a69dc2, BSD-2-Clause-Patent:
//   - package/ShengBattery.cpp: the class shape (IOPMPowerSource subclass attached to the platform expert, properties set before
//     registerService, then updateStatus) and the property mapping of ShengBattery::publish() (setBatteryInstalled,
//     setExternalConnected/ChargeCapable, AppleRawExternalConnected, setIsCharging, setAtCriticalLevel, setCurrentCapacity,
//     setMaxCapacity 100, setVoltage, setAmperage, setTimeRemaining, FullyCharged, InstantAmperage, AdapterDetails, Temperature,
//     AppleRawCurrentCapacity/AppleRawMaxCapacity, DesignCapacity, CycleCount), the work loop + IOTimerEventSource refresh, and
//     sheng_battery_start(). The DSP battery manager, the charger and the keyboard parts are left out.
//   - package/BatteryProbe.cpp: the late class registration (preModLoad, this file's static initializer, postModLoad).
// Reused for the gauge (GPL sources read only, license is not a concern, nothing copied verbatim):
//   - Linux drivers/power/supply/mm8013.c (+ the buntOS TB375FC patches 0079/0152/0179): register map (0x06 temperature in 0.1 K,
//     0x08 mV, 0x0a flags, 0x0c nominal charge, 0x0e full charge, 0x14 average current, 0x2a cycles, 0x2c SOC, 0x3c design), the
//     4 ms pause before every access with 3 tries and 10 ms between them, the current sign (positive = charging), and the
//     "charged-soc-percent" scaling (this tablet's charger ends at 4.34 V, where the gauge reads about 89 %). Not used: the battery ID write of
//     checkdevice() (a write to the gauge).
//   - Linux drivers/i2c/busses/i2c-mt65xx.c, mt_i2c_regs_v3 (MT8188 compatible, what buntOS binds MT6897 to): register offsets, and the
//     write-then-read transaction (RS + DIR_CHANGE, TRANSFER_LEN + TRANSFER_LEN_AUX) run in FIFO mode instead of DMA (the vendor
//     driver's short-transfer path). Clock gate: buntOS clk-mt6897-imp-iic-wrap.c, imp_iic_wrap_s (0x11d03000) gate I2C7 = bit 2, status
//     0xe00, set 0xe08, clear 0xe04.
// Own: the constant values, the boot arguments, the SOC/charger-present heuristics from the gauge flags.
//   hakios-battery=0          no power source (iOS then shows what v21 showed)
//   hakios-battery-percent=N  1..100, default 100 (fixed mode)
//   hakios-battery-ac=0|1     external power connected, default 1 (fixed mode); never "charging"
//   hakios-battery-gauge=1    live mode: read the MM8013 over I2C7; falls back to the fixed values if it does not answer (default 0)
//   hakios-battery-poll=N     seconds between gauge reads, 2..300, default 10
//   hakios-battery-full=N     SOC the gauge shows when this charger ends a charge, 50..100, default 88
#include <IOKit/IOLib.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOTimerEventSource.h>
#include <IOKit/IOWorkLoop.h>
#include <IOKit/pwr_mgt/IOPM.h>
#include <IOKit/pwr_mgt/IOPMPowerSource.h>
#include <libkern/OSKextLib.h>
#include <libkern/c++/OSBoolean.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSSymbol.h>
#include <mach/kmod.h>
#include <mach/vm_types.h>
#include <pexpert/pexpert.h>

extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);

// [0] stage (1 class registered, 2 fixed published, 3 live published; negative: the step that failed), [1] percent, [2] external,
// [3] gauge stage (1 mapped, 2 clock open, 3 first sample ok, 4 live; -1 map failed, -2 no answer, -3 implausible values),
// [4] raw SOC, [5] mV, [6] mA (+ = charging), [7] gauge flags, [8] temperature in 0.1 K, [9] samples ok, [10] samples failed,
// [11] I2C TIMING | LTIMING << 16 as the boot chain left them, [12] CLOCK_DIV | EXT_CONF << 16, [13] CONTROL | IO_CONFIG << 16,
// [14] gate status of the wrap before opening (bit 2 set = it was closed), [15] INTR_STAT of the last failed transfer
extern "C" {volatile int32_t tb375fc_battery_stats[16];}
// The charger (hakios-charger): see the block below; layout in the comment there.
extern "C" {volatile int32_t tb375fc_charger_stats[16];}

#ifdef HAKIOS_HOST_TEST  // tests/charger-sim: the fake chip behind chg_xfer()
bool tb375fc_test_xfer(uint8_t addr, const uint8_t *w, unsigned wl, uint8_t *r, unsigned rl);
#endif

namespace {
// MT6897 I2C7 and the clock gate of its wrapper.
const uint64_t kI2cPhys = 0x11d02000, kWrapPhys = 0x11d03000;
const uint8_t kGaugeAddr = 0x55;
const unsigned kGateStatus = 0xe00, kGateClear = 0xe04, kGateBit = 1u << 2;
// mt_i2c_regs_v3
enum {
    kData = 0x00, kIntrMask = 0x08, kIntrStat = 0x0c, kControl = 0x10, kTransferLen = 0x14, kTransacLen = 0x18, kDelayLen = 0x1c,
    kTiming = 0x20, kStart = 0x24, kExtConf = 0x28, kLtiming = 0x2c, kIoConfig = 0x34, kFifoAddrClr = 0x38, kTransferLenAux = 0x44,
    kClockDiv = 0x48, kSlaveAddr = 0x94,
};
enum {  // CONTROL
    kCtlRs = 1u << 1, kCtlDma = 1u << 2, kCtlClkExt = 1u << 3, kCtlDirChange = 1u << 4, kCtlAckErrDet = 1u << 5,
};
const uint16_t kIrqComp = 1u << 0, kIrqAckErr = 1u << 1, kIrqHsNack = 1u << 2, kIrqArbLost = 1u << 3, kIrqAll = 0x1f;
// MM8013 registers
enum {kRegTemp = 0x06, kRegVolt = 0x08, kRegFlags = 0x0a, kRegNominal = 0x0c, kRegFull = 0x0e, kRegCurrent = 0x14, kRegCycles = 0x2a,
      kRegSoc = 0x2c, kRegDesign = 0x3c};
enum {kFlagDsg = 1u << 0, kFlagChg = 1u << 8, kFlagFc = 1u << 9, kFlagChgInh = 1u << 11};

struct Sample {
    unsigned soc, mv, flags, deciK, nominal, full, design, cycles;
    int ma;
    bool haveMv, haveTemp;   // those two were read successfully, even when the rest of the sample failed (the charger safety uses them)
};

volatile uint8_t *i2c_base;
volatile uint8_t *wrap_base;
inline uint16_t r16(unsigned off) {return *(volatile uint16_t *)(i2c_base + off);}
inline void w16(unsigned off, uint16_t v) {*(volatile uint16_t *)(i2c_base + off) = v;}

// Map the controller and open the clock gate of I2C7 if it is closed. The pin mux and the bus timing stay as the boot chain left
// them (buntOS reads this gauge with no pin setup of its own, and a soft reset would clear the timing).
bool gauge_map() {
    if (i2c_base) return true;
    {   // v80 (review): the top-level i2c clock (topckgen CLK_CFG_8 0x10000090, gate bit 7, set = gated) must run before the wrapper or I2C7 is touched; read only
        volatile uint32_t *top = (volatile uint32_t *)ml_io_map(0x10000000, 0x1000);
        const uint32_t cfg8 = top ? top[0x90 / 4] : 0xdeadbeefu;
        IOLog("HakiOS battery: topckgen CLK_CFG_8 %08x (i2c mux gate bit 7)\n", cfg8);
        if (!top || (cfg8 & 0x80u)) {tb375fc_battery_stats[3] = -4; return false;}
    }
    i2c_base = (volatile uint8_t *)ml_io_map((vm_offset_t)kI2cPhys, 0x1000);
    wrap_base = (volatile uint8_t *)ml_io_map((vm_offset_t)kWrapPhys, 0x1000);
    if (!i2c_base || !wrap_base) {i2c_base = nullptr; return false;}
    tb375fc_battery_stats[3] = 1;
    volatile uint32_t *status = (volatile uint32_t *)(wrap_base + kGateStatus);
    volatile uint32_t *clear = (volatile uint32_t *)(wrap_base + kGateClear);
    tb375fc_battery_stats[14] = (int32_t)*status;
    if (*status & kGateBit) {*clear = kGateBit; IODelay(100);}
    tb375fc_battery_stats[3] = 2;
    tb375fc_battery_stats[11] = (int32_t)(r16(kTiming) | (uint32_t)r16(kLtiming) << 16);
    tb375fc_battery_stats[12] = (int32_t)(r16(kClockDiv) | (uint32_t)r16(kExtConf) << 16);
    tb375fc_battery_stats[13] = (int32_t)(r16(kControl) | (uint32_t)r16(kIoConfig) << 16);
    return true;
}

// One SMBus read-word (write the register number, repeated start, read two bytes, low byte first) in FIFO mode.
bool i2c_read_word(uint8_t reg, uint16_t *out) {
    w16(kStart, 0);
    w16(kIntrStat, kIrqAll);
    uint16_t control = r16(kControl);
    control &= ~(kCtlDma | kCtlDirChange | kCtlRs);
    control |= kCtlAckErrDet | kCtlClkExt | kCtlRs | kCtlDirChange;
    w16(kControl, control);
    w16(kSlaveAddr, (uint16_t)(kGaugeAddr << 1));
    w16(kFifoAddrClr, 1);
    w16(kIntrMask, 0);  // polled
    w16(kTransferLen, 1);
    w16(kTransferLenAux, 2);
    w16(kTransacLen, 2);
    w16(kDelayLen, 2);
    *(volatile uint8_t *)(i2c_base + kData) = reg;
    w16(kStart, 1);
    uint16_t stat = 0;
    for (int i = 0; i < 400; i++) {  // 40 ms
        stat = r16(kIntrStat);
        if (stat & (kIrqComp | kIrqAckErr | kIrqHsNack | kIrqArbLost)) break;
        IODelay(100);
    }
    bool ok = (stat & kIrqComp) && !(stat & (kIrqAckErr | kIrqHsNack | kIrqArbLost));
    if (ok) {
        uint8_t lo = *(volatile uint8_t *)(i2c_base + kData);
        uint8_t hi = *(volatile uint8_t *)(i2c_base + kData);
        *out = (uint16_t)(lo | hi << 8);
    } else {
        tb375fc_battery_stats[15] = stat;
    }
    w16(kIntrStat, kIrqAll);
    w16(kStart, 0);
    return ok;
}

// The vendor pacing: 4 ms before every access, three tries, 10 ms between them.
bool gauge_read(uint8_t reg, unsigned *out) {
    for (int tries = 0; tries < 3; tries++) {
        IOSleep(4);
        uint16_t v;
        if (i2c_read_word(reg, &v)) {*out = v; return true;}
        IOSleep(10);
    }
    return false;
}

bool gauge_sample(Sample *s) {
    unsigned cur = 0;
    bool ok = gauge_read(kRegSoc, &s->soc);
    s->haveMv = gauge_read(kRegVolt, &s->mv);
    ok = ok && s->haveMv;
    ok = gauge_read(kRegFlags, &s->flags) && ok;
    s->haveTemp = gauge_read(kRegTemp, &s->deciK);
    ok = ok && s->haveTemp;
    ok = gauge_read(kRegCurrent, &cur) && ok;
    ok = gauge_read(kRegNominal, &s->nominal) && ok;
    ok = gauge_read(kRegFull, &s->full) && ok;
    ok = gauge_read(kRegDesign, &s->design) && ok;
    ok = gauge_read(kRegCycles, &s->cycles) && ok;
    s->ma = (int16_t)cur;
    if (ok) tb375fc_battery_stats[9] = tb375fc_battery_stats[9] + 1; else tb375fc_battery_stats[10] = tb375fc_battery_stats[10] + 1;
    if (ok) {
        tb375fc_battery_stats[4] = (int32_t)s->soc; tb375fc_battery_stats[5] = (int32_t)s->mv; tb375fc_battery_stats[6] = s->ma;
        tb375fc_battery_stats[7] = (int32_t)s->flags; tb375fc_battery_stats[8] = (int32_t)s->deciK;
    }
    return ok;
}

// What a sane Li-ion pack of this tablet reads (3.0 .. 4.6 V, 0 .. 100 %, -20 .. 80 C). A bad byte on a word read was seen on this
// tablet with another OS, hence the check before anything is believed.
bool plausible(const Sample &s) {
    return s.soc <= 100 && s.mv >= 3000 && s.mv <= 4600 && s.deciK >= 2531 && s.deciK <= 3531 && s.full >= 1000 && s.full <= 30000;
}

// ---------------------------------------------------------------------------------------------------------------------------------
// The MT6375 charger (I2C5 0x11f01000, PMU bank at 0x34, TCPC at 0x4e). Default off. Design: notes/power/charging-plan.md.
//   hakios-charger=1   READ ONLY. Dump the charger and TCPC registers (log line once a minute and when a status changes, and
//                      tb375fc_charger_stats), and report ExternalConnected / IsCharging from the charger. No write to the chip.
//   hakios-charger=2   The write stage. Only after the review and the read-only result. See chg_control() for every write.
//   hakios-charger-max=N   mA, 500..1500, the most the input limit is ever raised to (default 1500)
//   hakios-charger-ichg=N  mA, 500..1500, the charge current while raised (default 1000)
// Both levels need the gauge (hakios-battery-gauge=1): its temperature and voltage are the safety input. The bus clock gate of I2C5 is
// the only write of level 1 (bit 1 of imp_iic_wrap_n 0x11f02000, clear register 0xe04, and only if it is closed).
// Register map and the formulas: buntOS TB375FC patches 0046/0047/0091/0092/0093 (MT6375 core, charger, the write filter, the state
// read), the MediaTek charger driver they cite for the layout; TCPCI 1.0 for the TCPC registers (CC_STATUS 0x1d, POWER_STATUS 0x1e).
// ---------------------------------------------------------------------------------------------------------------------------------
const uint64_t kChgI2cPhys = 0x11f01000, kChgWrapPhys = 0x11f02000;
const unsigned kChgGateBit = 1u << 1;
const uint8_t kChgAddr = 0x34, kTcpcAddr = 0x4e;
// PMU bank registers are 0x1xx in the chip's numbering; the byte on the wire is the low byte.
enum {kChgDevInfo = 0x00, kChgTop1 = 0x20, kChgTop2 = 0x21, kChgAicr = 0x22, kChgMivr = 0x23, kChgVchg = 0x25, kChgIchg = 0x26,
      kChgTmr = 0x27, kChgEoc = 0x28, kChgVsys = 0x29, kChgWdt = 0x2a, kChgBatComp = 0x33, kChgStat = 0x34, kChgStat0 = 0xe0};
enum {kTop1ChgEn = 1u << 0, kTop1BuckEn = 1u << 1, kTop1OtgEn = 1u << 2, kTop1Hz = 1u << 3, kTop1BatfetDis = 1u << 6};
enum {kWdtEn = 1u << 3, kEocTe = 1u << 1, kTmrEn = 1u << 7};
enum {kIcSleep = 0, kIcVbusRdy, kIcTrickle, kIcPre, kIcFast, kIcEoc, kIcBkgnd, kIcDone, kIcFault, kIcOtg = 15};
// TCPCI. VID and PID are 16-bit registers, read as one two-byte transaction from their own address.
enum {kTcpcVid = 0x00, kTcpcPid = 0x02, kTcpcRole = 0x1a, kTcpcCc = 0x1d, kTcpcPower = 0x1e};
const unsigned kRoleRdRd = 0x0a;       // ROLE_CTRL: Rd on both CC pins, no DRP: what the bootloader leaves
const unsigned kPowerVbusPres = 1u << 2, kPowerDetEn = 1u << 3, kPowerInit = 1u << 6;   // POWER_STATUS: VBUS present, VBUS detection enabled, initializing
// Limits of this driver. The input limit steps are 25 mA from selector 2 (100 mA), the charge current steps 50 mA from selector 6 (300 mA).
const unsigned kUsbMa = 500, kAicrHardMaxMa = 1500, kIchgHardMaxMa = 1500;
const unsigned kCvSelCeiling = 45;                          // 4.35 V: what the bootloader (and Android) leave. Never written, only required.
const unsigned kTempStopLo = 2731, kTempStopHi = 3181;      // 0 C .. 45 C in 0.1 K
const unsigned kTempBackLo = 2741, kTempBackHi = 3171;      // 1 C .. 44 C, to start again
const unsigned kMvStop = 4450;                              // the stock tree stops at 4.45 V as well

struct Bus {volatile uint8_t *base, *wrap;};
Bus chgBus;
struct Chg {
    uint8_t id, top1, top2, aicr, mivr, vchg, ichg, tmr, eoc, vsys, wdt, batcomp, stat, stat0, tRole, tCc, tPower;
    uint16_t tVid, tPid;
    bool tcpcOk;
    bool idOk() const {return (id >> 4) == 7;}
    bool tcpcIdOk() const {return tcpcOk && tVid == 0x29cf && tPid == 0x6375;}
    bool pwrRdy() const {return stat0 & 1;}
    unsigned ic() const {return stat & 0xf;}
    bool otg() const {return ic() == kIcOtg || (top1 & kTop1OtgEn);}
    unsigned aicrMa() const {const unsigned s = aicr & 0x7f; return 100 + (s > 2 ? s - 2 : 0) * 25;}
    unsigned ichgMa() const {const unsigned s = ichg & 0x3f; return 300 + (s > 6 ? s - 6 : 0) * 50;}
    // The Type-C attachment as a sink: 0 = none or not trustworthy. Otherwise (pin << 4) | level, level 1 Rp default, 2 Rp 1.5 A,
    // 3 Rp 3.0 A (CC_STATUS 1:0 = CC1, 3:2 = CC2; bit 4 set = we show Rd). Rp on both pins, an open pin pair, a wrong TCPC, a role other than
    // Rd/Rd or no VBUS at the TCPC are all "none".
    unsigned attach() const {
        if (!tcpcIdOk() || !(tCc & 0x10) || tRole != kRoleRdRd || !(tPower & kPowerVbusPres) || !(tPower & kPowerDetEn) || (tPower & kPowerInit)) return 0;
        const unsigned a = tCc & 3, b = (tCc >> 2) & 3;
        if ((a && b) || (!a && !b)) return 0;
        return a ? (1u << 4 | a) : (2u << 4 | b);
    }
    unsigned rpMa() const {
        const unsigned l = attach() & 0xf;
        return l == 3 ? 3000 : l == 2 ? 1500 : l == 1 ? kUsbMa : 0;
    }
};
// [0] stage (1 mapped, 2 id ok, 3 live; -1 no map / clock, -2 no answer or wrong id, -3 write stage latched, -4 bus uncertain), [1] level,
// [2] Rp mA, [3] AICR mA, [4] ICHG mA, [5] writes done, [6] reads failed, [7] reason code of the last decision, [8] TOP1|AICR<<8|ICHG<<16|WDT<<24,
// [9] VCHG|EOC<<8|TMR<<16|ID<<24, [10] STAT|STAT0<<8|MIVR<<16|BATCOMP<<24, [11] CC|POWER<<8|ROLE<<16, [12] TCPC VID|PID<<16,
// [13] state bits (1 stopped by us, 2 latched, 4 bus uncertain, 8 fault seen, 16 stop pending), [14] INTR_STAT of the last failed transfer,
// [15] TOP2|VSYS<<8
// Reason codes of [7]: 0 nothing to do / acted normally, 1 gauge lost, 2 unsafe battery, 3 no gauge sample this round, 4 fault, 5 OTG,
// 6 BATFET_DIS, 7 not qualified, 8 wrong chip id, 9 latched, 10 bus uncertain, 11 inherited limits lowered, 100+reg refused write
unsigned chgLevel, chgMaxMa = 1500, chgIchgMa = 1000;

struct Control {
    bool latched, busBad, faultSeen, stopped, pendingStop;
    unsigned qKey, qCount, gaugeFails;
} ctl;

inline uint16_t b16(unsigned off) {return *(volatile uint16_t *)(chgBus.base + off);}
inline void bw16(unsigned off, uint16_t v) {*(volatile uint16_t *)(chgBus.base + off) = v;}

// One FIFO transaction on I2C5: write wl bytes, then (rl > 0) a repeated start and read rl bytes. Same sequence as i2c_read_word().
// A transfer that neither completes nor reports an error (a timeout) leaves the controller in an unknown state: the bus is then marked
// uncertain and no transfer is made on it again until the next boot.
bool chg_xfer(uint8_t addr, const uint8_t *w, unsigned wl, uint8_t *r, unsigned rl) {
#ifdef HAKIOS_HOST_TEST  // tests/charger-sim: a fake chip behind the same call
    return tb375fc_test_xfer(addr, w, wl, r, rl);
#endif
    if (ctl.busBad) return false;
    bw16(kStart, 0);
    bw16(kIntrStat, kIrqAll);
    uint16_t control = b16(kControl);
    control &= ~(kCtlDma | kCtlDirChange | kCtlRs);
    control |= kCtlAckErrDet | kCtlClkExt;
    if (rl) control |= kCtlRs | kCtlDirChange;
    bw16(kControl, control);
    bw16(kSlaveAddr, (uint16_t)(addr << 1));
    bw16(kFifoAddrClr, 1);
    bw16(kIntrMask, 0);
    bw16(kTransferLen, (uint16_t)wl);
    bw16(kTransferLenAux, (uint16_t)rl);
    bw16(kTransacLen, rl ? 2 : 1);
    bw16(kDelayLen, 2);
    for (unsigned i = 0; i < wl; i++) *(volatile uint8_t *)(chgBus.base + kData) = w[i];
    bw16(kStart, 1);
    uint16_t stat = 0;
    for (int i = 0; i < 400; i++) {
        stat = b16(kIntrStat);
        if (stat & (kIrqComp | kIrqAckErr | kIrqHsNack | kIrqArbLost)) break;
        IODelay(100);
    }
    const bool ok = (stat & kIrqComp) && !(stat & (kIrqAckErr | kIrqHsNack | kIrqArbLost));
    if (ok) {for (unsigned i = 0; i < rl; i++) r[i] = *(volatile uint8_t *)(chgBus.base + kData);}
    else {
        tb375fc_charger_stats[14] = stat;
        ctl.busBad = true;  // any failed transfer: the controller is not known to be idle, so I2C5 is not touched again in this boot
        if (tb375fc_charger_stats[6] < 0x7fffffff) tb375fc_charger_stats[6] = tb375fc_charger_stats[6] + 1;
        return false;       // not even a clean-up write
    }
    bw16(kIntrStat, kIrqAll);
    bw16(kStart, 0);
    return ok;
}
bool chg_rd(uint8_t addr, uint8_t reg, uint8_t *v) {
    return chg_xfer(addr, &reg, 1, v, 1);
}
bool chg_rd16(uint8_t addr, uint8_t reg, uint16_t *v) {  // a TCPCI register of two bytes: one transaction from its own address, little endian
    uint8_t b[2];
    if (!chg_xfer(addr, &reg, 1, b, 2)) return false;
    *v = (uint16_t)(b[0] | b[1] << 8);
    return true;
}

// Every register read of one round. false = any read of the PMU bank failed. The TCPC reads are recorded in tcpcOk: raising needs them too.
bool chg_read(Chg *c) {
    bool ok = chg_rd(kChgAddr, kChgDevInfo, &c->id) && chg_rd(kChgAddr, kChgTop1, &c->top1) && chg_rd(kChgAddr, kChgTop2, &c->top2) &&
              chg_rd(kChgAddr, kChgAicr, &c->aicr) && chg_rd(kChgAddr, kChgMivr, &c->mivr) && chg_rd(kChgAddr, kChgVchg, &c->vchg) &&
              chg_rd(kChgAddr, kChgIchg, &c->ichg) && chg_rd(kChgAddr, kChgTmr, &c->tmr) && chg_rd(kChgAddr, kChgEoc, &c->eoc) &&
              chg_rd(kChgAddr, kChgVsys, &c->vsys) && chg_rd(kChgAddr, kChgWdt, &c->wdt) && chg_rd(kChgAddr, kChgBatComp, &c->batcomp) &&
              chg_rd(kChgAddr, kChgStat, &c->stat) && chg_rd(kChgAddr, kChgStat0, &c->stat0);
    c->tcpcOk = chg_rd16(kTcpcAddr, kTcpcVid, &c->tVid) && chg_rd16(kTcpcAddr, kTcpcPid, &c->tPid) && chg_rd(kTcpcAddr, kTcpcRole, &c->tRole) &&
                chg_rd(kTcpcAddr, kTcpcCc, &c->tCc) && chg_rd(kTcpcAddr, kTcpcPower, &c->tPower);
    if (ok) {
        volatile int32_t *s = tb375fc_charger_stats;
        s[2] = (int32_t)c->rpMa(); s[3] = (int32_t)c->aicrMa(); s[4] = (int32_t)c->ichgMa();
        s[8] = (int32_t)(c->top1 | c->aicr << 8 | c->ichg << 16 | (uint32_t)c->wdt << 24);
        s[9] = (int32_t)(c->vchg | c->eoc << 8 | c->tmr << 16 | (uint32_t)c->id << 24);
        s[10] = (int32_t)(c->stat | c->stat0 << 8 | c->mivr << 16 | (uint32_t)c->batcomp << 24);
        s[11] = (int32_t)(c->tCc | c->tPower << 8 | c->tRole << 16);
        s[12] = (int32_t)(c->tVid | (uint32_t)c->tPid << 16);
        s[15] = (int32_t)(c->top2 | c->vsys << 8);
    }
    return ok;
}

// The only writes to the charger. Registers and values are checked here whatever the caller says: TOP1 may not set BATFET_DIS (cuts the
// battery off) or OTG_EN; AICR and ICHG may not go above this driver's hard limits. Everything else is refused: no CV, no OVP, no
// watchdog, no timer, no end-of-charge, no thermal setting, no TCPC register. The result is read back and must match.
bool chg_write(uint8_t reg, uint8_t val) {
    bool allowed = false;
    switch (reg) {
    case kChgTop1: allowed = !(val & (kTop1BatfetDis | kTop1OtgEn)); break;
    case kChgAicr: allowed = (val & 0x7f) >= 2 && (val & 0x7f) <= 2 + (kAicrHardMaxMa - 100) / 25; break;
    case kChgIchg: allowed = (val & 0x3f) >= 6 && (val & 0x3f) <= 6 + (kIchgHardMaxMa - 300) / 50; break;
    }
    if (!allowed || ctl.busBad) {tb375fc_charger_stats[7] = allowed ? 10 : 100 + reg; return false;}
    const uint8_t frame[2] = {reg, val};
    uint8_t back = 0;
    const bool wrote = chg_xfer(kChgAddr, frame, 2, nullptr, 0);
    const bool read = wrote && chg_rd(kChgAddr, reg, &back);   // no read-back after a failed write: the next step is a fresh recovery read
    if (tb375fc_charger_stats[5] < 0x7fffffff) tb375fc_charger_stats[5] = tb375fc_charger_stats[5] + 1;
    IOLog("HakiOS charger: write reg 0x1%02x = 0x%02x (wrote %d, read back 0x%02x)\n", reg, val, wrote, read ? back : 0xffu);
    return wrote && read && back == val;
}
unsigned aicrSel(unsigned ma) {return 2 + (ma - 100) / 25;}
unsigned ichgSel(unsigned ma) {return 6 + (ma - 300) / 50;}

// A masked change of TOP1 from a fresh read, so that no other bit is written from an old byte.
bool chg_top1(uint8_t clear, uint8_t set) {
    uint8_t now;
    if (!chg_rd(kChgAddr, kChgTop1, &now)) return false;
    const uint8_t next = (uint8_t)((now & ~clear) | set);
    if (next == now) return true;
    return chg_write(kChgTop1, next);
}
// Put the input and charge limits down to what the bootloader leaves (500 mA / 500 mA), input first, from fresh reads and verified. Only
// ever downwards: a limit already at or under 500 mA is left alone. ILIM_EN (AICR bit 7) is kept.
bool chg_lower() {
    uint8_t aicr, ichg;
    if (!chg_rd(kChgAddr, kChgAicr, &aicr) || !chg_rd(kChgAddr, kChgIchg, &ichg)) return false;
    bool ok = true;
    if (((aicr & 0x7f) > aicrSel(kUsbMa)) && !chg_write(kChgAicr, (uint8_t)((aicr & 0x80) | aicrSel(kUsbMa)))) ok = false;
    if (((ichg & 0x3f) > ichgSel(kUsbMa)) && !chg_write(kChgIchg, (uint8_t)((ichg & 0xc0) | ichgSel(kUsbMa)))) ok = false;
    return ok;
}

// The gauge evidence of every poll, whatever else failed that round. Unsafe or lost readings set a pending stop that the next round that may
// write carries out. Only a good sample inside the narrower band clears it.
void chg_note_gauge(const Sample &s, bool ok) {
    const bool unsafe = (s.haveTemp && (s.deciK > kTempStopHi || s.deciK < kTempStopLo)) || (s.haveMv && s.mv >= kMvStop);
    if (ok) ctl.gaugeFails = 0; else if (ctl.gaugeFails < 100) ctl.gaugeFails++;
    if (unsafe || ctl.gaugeFails >= 3) ctl.pendingStop = true;
    else if (ok && s.deciK >= kTempBackLo && s.deciK <= kTempBackHi && s.mv < kMvStop - 50) ctl.pendingStop = false;
}
// A round that could not be read or qualified: nothing carries over to the next one.
void chg_invalidate() {ctl.qKey = 0; ctl.qCount = 0;}

void chg_state_bits() {
    tb375fc_charger_stats[13] = (ctl.stopped ? 1 : 0) | (ctl.latched ? 2 : 0) | (ctl.busBad ? 4 : 0) | (ctl.faultSeen ? 8 : 0) | (ctl.pendingStop ? 16 : 0);
    if (ctl.latched) tb375fc_charger_stats[0] = -3;
    if (ctl.busBad) tb375fc_charger_stats[0] = -4;
}
// A write failed or did not verify: the write stage ends for this boot, and the limits go down from fresh reads if the bus still answers.
void chg_fail(const char *what) {
    ctl.latched = true;
    IOLog("HakiOS charger: write stage latched off (%s)\n", what);
    if (!ctl.busBad) chg_lower();
}

// The write stage, one round, after a complete PMU read. `g` is this round's good gauge sample, null when there is none. Order:
//   1. no write at all with a wrong chip ID, a latched stage or an uncertain bus;
//   2. no write at all while the boost runs, BATFET_DIS is set, or the chip shows FAULT (clearing CHG_EN would clear the fault and restart
//      its safety timer); a fault stays remembered until VBUS is gone;
//   3. an unsafe battery, or a lost gauge: CHG_EN off and the limits down (the safe direction), nothing else;
//   4. without a good gauge sample no decision;
//   5. start again only what this driver stopped; limits down when the source is not qualified; the limits up only for a source that
//      has shown the same valid Rp on the same CC pin in two complete rounds in a row and that is checked again right before the write.
// Never written: HZ, WDT, CV, and everything else outside chg_write()'s list. Those are only read, and their unexpected values stop a raise.
void chg_control(const Chg &c, const Sample *g) {
    volatile int32_t *s = tb375fc_charger_stats;
    if (ctl.latched || ctl.busBad || !c.idOk()) {
        s[7] = ctl.latched ? 9 : ctl.busBad ? 10 : 8;
        chg_state_bits();
        return;
    }
    if (!c.pwrRdy()) ctl.faultSeen = false;
    if (c.ic() == kIcFault) ctl.faultSeen = true;
    if (c.otg() || ctl.faultSeen || (c.top1 & kTop1BatfetDis)) {
        s[7] = c.otg() ? 5 : ctl.faultSeen ? 4 : 6;
        chg_invalidate();
        chg_state_bits();
        return;
    }
    bool fail = false;
    const char *what = "";
    if (ctl.pendingStop) {
        s[7] = ctl.gaugeFails >= 3 ? 1 : 2;
        chg_invalidate();
        if ((c.top1 & kTop1ChgEn)) {
            if (chg_top1(kTop1ChgEn, 0)) ctl.stopped = true; else {fail = true; what = "stop";}
        }
        if (!fail && !chg_lower()) {fail = true; what = "lower";}
    } else if (!g) {
        s[7] = 3;
        chg_invalidate();
    } else {
        s[7] = 0;
        if (ctl.stopped && !(c.top1 & kTop1ChgEn)) {
            if (chg_top1(0, kTop1ChgEn)) ctl.stopped = false; else {fail = true; what = "restart";}
        } else if (ctl.stopped) {
            ctl.stopped = false;
        }
        const unsigned key = c.attach();
        const bool inherited = c.aicrMa() > kUsbMa || c.ichgMa() > kUsbMa;
        if (!fail) {
            // the chip must be in the state in which this raise is meant to work, and it must end a charge by itself
            const bool chipOk = (c.top1 & kTop1ChgEn) && (c.top1 & kTop1BuckEn) && !(c.top1 & kTop1Hz) && !(c.wdt & kWdtEn) &&
                                (c.vchg & 0x7f) <= kCvSelCeiling && (c.eoc & kEocTe) && (c.tmr & kTmrEn) && c.ic() >= kIcVbusRdy && c.ic() <= kIcDone;
            const bool qualified = key && (key & 0xf) >= 2 && c.pwrRdy() && c.tcpcOk && chipOk && !ctl.stopped;
            if (!qualified) {
                chg_invalidate();
                if (inherited && !chg_lower()) {fail = true; what = "lower";}
                else s[7] = inherited ? 11 : 7;
            } else {
                ctl.qCount = key == ctl.qKey ? (ctl.qCount < 2 ? ctl.qCount + 1 : 2) : 1;
                ctl.qKey = key;
                if (ctl.qCount >= 2) {
                    unsigned want = (key & 0xf) == 3 ? 3000 : 1500;
                    if (want > chgMaxMa) want = chgMaxMa;
                    want = want / 25 * 25;
                    if (want > kAicrHardMaxMa) want = kAicrHardMaxMa;
                    // Look again right before the write: the same attachment, the same chip state.
                    Chg again{};
                    if (!chg_read(&again) || !again.idOk() || again.attach() != key || !again.pwrRdy() || again.ic() == kIcFault || again.otg() ||
                        (again.top1 & (kTop1BatfetDis | kTop1Hz)) || !(again.top1 & kTop1ChgEn)) {
                        chg_invalidate();
                        s[7] = 7;
                    } else {
                        const unsigned wantI = chgIchgMa;
                        if ((again.ichg & 0x3f) != ichgSel(wantI) && !chg_write(kChgIchg, (uint8_t)((again.ichg & 0xc0) | ichgSel(wantI)))) {fail = true; what = "ichg";}
                        else if ((again.aicr & 0x7f) != aicrSel(want) && !chg_write(kChgAicr, (uint8_t)((again.aicr & 0x80) | aicrSel(want)))) {fail = true; what = "aicr";}
                    }
                }
            }
        }
    }
    if (fail) chg_fail(what);
    chg_state_bits();
}

// Map I2C5, open its clock gate if closed, check the chip. false: no charger mode (the gauge mode goes on).
bool chg_open() {
    volatile int32_t *s = tb375fc_charger_stats;
    volatile uint32_t *top = (volatile uint32_t *)ml_io_map(0x10000000, 0x1000);   // i2c mux gate, as for I2C7 (read only)
    if (!top || (top[0x90 / 4] & 0x80u)) {s[0] = -1; return false;}
    chgBus.base = (volatile uint8_t *)ml_io_map((vm_offset_t)kChgI2cPhys, 0x1000);
    chgBus.wrap = (volatile uint8_t *)ml_io_map((vm_offset_t)kChgWrapPhys, 0x1000);
    if (!chgBus.base || !chgBus.wrap) {s[0] = -1; return false;}
    s[0] = 1;
    volatile uint32_t *status = (volatile uint32_t *)(chgBus.wrap + kGateStatus);
    volatile uint32_t *clear = (volatile uint32_t *)(chgBus.wrap + kGateClear);
    if (*status & kChgGateBit) {*clear = kChgGateBit; IODelay(100);}
    if (*status & kChgGateBit) {s[0] = -1; return false;}
    if (b16(kStart) & 1) {ctl.busBad = true; s[0] = -4; return false;}   // somebody is mid-transfer: not ours to use
    Chg c{};
    const bool read = chg_read(&c);
    if (ctl.busBad) {chg_state_bits(); s[0] = -4; return false;}   // a failed transfer at the very start: stage -4 and state bit 4 together
    if (!read || !c.idOk()) {s[0] = -2; return false;}
    s[0] = 2;
    return true;
}
void chg_log(const Chg &c, const char *why) {
    IOLog("HakiOS charger (%s): ID %02x TOP1 %02x TOP2 %02x AICR %02x (%u mA) MIVR %02x VCHG %02x ICHG %02x (%u mA) TMR %02x EOC %02x VSYS %02x WDT %02x BATCOMP %02x STAT %02x STAT0 %02x | TCPC %d vid %04x pid %04x ROLE %02x CC %02x PWR %02x attach %02x Rp %u mA | stopped %d latched %d bus %d fault %d\n",
          why, c.id, c.top1, c.top2, c.aicr, c.aicrMa(), c.mivr, c.vchg, c.ichg, c.ichgMa(), c.tmr, c.eoc, c.vsys, c.wdt, c.batcomp, c.stat, c.stat0,
          c.tcpcOk, c.tVid, c.tPid, c.tRole, c.tCc, c.tPower, c.attach(), c.rpMa(), ctl.stopped, ctl.latched, ctl.busBad, ctl.faultSeen);
}
}  // namespace

class Tb375fcBattery : public IOPMPowerSource {
    OSDeclareDefaultStructors(Tb375fcBattery)
    IOWorkLoop *loop;
    IOTimerEventSource *timer;
    unsigned pollMs, fullSoc;
    bool pubInit, pubExt, pubCharging, pubFull;   // the last ExternalConnected / IsCharging / FullyCharged given to iOS, used for logs, stats and critical level
    void flag(const char *key, bool value) {
        const OSSymbol *k = OSSymbol::withCString(key);
        if (k) {setPSProperty(k, value ? kOSBooleanTrue : kOSBooleanFalse); k->release();}
    }
    void number(const char *key, long long value) {
        const OSSymbol *k = OSSymbol::withCString(key);
        OSNumber *n = OSNumber::withNumber((unsigned long long)value, 32);
        if (k && n) setPSProperty(k, n);
        OSSafeReleaseNULL(n);
        OSSafeReleaseNULL(k);
    }
    void adapter() {
        OSDictionary *adapter = OSDictionary::withCapacity(2);
        if (adapter) {
            OSNumber *family = OSNumber::withNumber((unsigned long long)0, 32);
            if (family) {adapter->setObject(kIOPMPSAdapterDetailsFamilyKey, family); family->release();}
            const OSSymbol *key = OSSymbol::withCString(kIOPMPSAdapterDetailsKey);
            if (key) setPSProperty(key, adapter);
            OSSafeReleaseNULL(key);
            adapter->release();
        }
    }
    static void tick(OSObject *owner, IOTimerEventSource *sender) {
        Tb375fcBattery *self = OSDynamicCast(Tb375fcBattery, owner);
        if (!self) return;
        Sample s{};
        const bool gaugeOk = gauge_sample(&s) && plausible(s);
        Chg c{};
        bool chgOk = false;
        if (chgLevel) {
            if (chgLevel >= 2) chg_note_gauge(s, gaugeOk);   // every poll, whatever else fails
            const int32_t writesBefore = tb375fc_charger_stats[5];
            chgOk = chg_read(&c) && c.idOk();
            if (chgLevel >= 2) {
                if (chgOk) chg_control(c, gaugeOk ? &s : nullptr); else chg_invalidate();
                if (chgOk && tb375fc_charger_stats[5] != writesBefore)   // what iOS is told is the state after the writes
                    chgOk = chg_read(&c) && c.idOk();
            }
            if (chgOk) {  // log once a minute and whenever a status register changes
                static uint64_t lastLog;
                static unsigned lastKey = 0xffffffffu;
                const unsigned key = c.stat | c.stat0 << 8 | c.top1 << 16 | (c.tCc & 0xfu) << 24;
                const uint64_t t = mach_absolute_time();
                uint64_t ns = 0;
                absolutetime_to_nanoseconds(t - lastLog, &ns);
                if (!lastLog || key != lastKey || ns >= 60ull * NSEC_PER_SEC) {
                    lastLog = t;
                    lastKey = key;
                    chg_log(c, "poll");
                }
                if (!ctl.latched && !ctl.busBad) tb375fc_charger_stats[0] = 3;
            }
            chg_state_bits();
        }
        if (gaugeOk) self->publishLive(s, false, chgOk ? &c : nullptr);
        else if (chgOk) {  // no gauge this time: what the charger knows is still told
            const bool ext = c.pwrRdy() && !c.otg();
            self->setExternalConnected(ext);
            self->setExternalChargeCapable(ext);
            self->flag("AppleRawExternalConnected", ext);
            self->setIsCharging(false);
            self->flag("FullyCharged", ext && c.ic() == kIcDone);
            self->pubInit = true; self->pubExt = ext; self->pubCharging = false; self->pubFull = ext && c.ic() == kIcDone;
            tb375fc_battery_stats[2] = ext;
            self->updateStatus();
        }
        sender->setTimeoutMS(self->pollMs);
    }
public:
    bool publishFixed(unsigned percent, bool external) {
        // ShengBattery::publish(), with constants in place of the battery manager's snapshot.
        setBatteryInstalled(true);
        setExternalConnected(external);
        setExternalChargeCapable(external);
        flag("AppleRawExternalConnected", external);
        setIsCharging(false);
        setAtCriticalLevel(false);
        setCurrentCapacity(percent);
        setMaxCapacity(100);
        setVoltage(3870);
        setAmperage(0);
        setTimeRemaining(0xffff);
        flag("FullyCharged", percent >= 100);
        number("InstantAmperage", 0);
        adapter();
        registerService();
        updateStatus();
        return true;
    }

    // The same properties from a gauge sample. The MM8013 has no "charger present" bit: the discharge flag (DSG) clear, or a current
    // above +20 mA, means a source feeds the tablet. The charge flag (CHG) or that current means it charges, unless the gauge says
    // full or charge-inhibit. The gauge reads about `fullSoc` % when this charger ends a charge, so the percentage is scaled to it.
    void publishLive(const Sample &s, bool first, const Chg *chg = nullptr) {
        // With the charger readable (hakios-charger), VBUS present at the charger (PWR_RDY, not the OTG boost) is the truth for ExternalConnected.
        // With hakios-charger on but the charger unreadable this time, the last ExternalConnected / IsCharging stay as they were.
        // The group is always initialized by the first publication, from whatever evidence there is.
        const bool skipExternal = chgLevel && !chg && pubInit;
        const bool external = chg ? (chg->pwrRdy() && !chg->otg()) : (!(s.flags & kFlagDsg) || s.ma > 20);
        unsigned percent = (s.soc * 100 + fullSoc / 2) / fullSoc;
        if (percent > 100 || (s.flags & kFlagFc)) percent = 100;
        const bool full = chg ? ((s.flags & kFlagFc) || (external && chg->ic() == kIcDone))
                              : ((s.flags & kFlagFc) || (external && percent >= 100));
        // With the charger: it must say it charges (state trickle .. background, CHG_EN) and the gauge must see current going into the
        // battery. A tablet whose load exceeds its input limit is "plugged in, not charging" for iOS, which is what it is.
        const bool charging = chg ? (external && !full && (chg->top1 & kTop1ChgEn) && chg->ic() >= kIcTrickle && chg->ic() <= kIcBkgnd && s.ma > 20)
                                  : (external && !full && !(s.flags & kFlagChgInh) && ((s.flags & kFlagChg) || s.ma > 20));
        setBatteryInstalled(true);
        if (!skipExternal) {
            setExternalConnected(external);
            setExternalChargeCapable(external);
            flag("AppleRawExternalConnected", external);
            setIsCharging(charging);
            flag("FullyCharged", full);
            pubInit = true; pubExt = external; pubCharging = charging; pubFull = full;
        }
        const bool shownExt = skipExternal ? pubExt : external, shownCharging = skipExternal ? pubCharging : charging;
        const bool shownFull = skipExternal ? pubFull : full;
        setAtCriticalLevel(percent <= 3 && !shownExt);
        setCurrentCapacity(percent);
        setMaxCapacity(100);
        setVoltage(s.mv);
        setAmperage(s.ma);
        setTimeRemaining(0xffff);
        setCycleCount(s.cycles);
        number("InstantAmperage", s.ma);
        number("Temperature", ((long long)s.deciK - 2731) * 10);  // centi-degrees C
        number("AppleRawCurrentCapacity", s.nominal);
        number("AppleRawMaxCapacity", s.full);
        number("NominalChargeCapacity", s.full);
        number("DesignCapacity", s.design);
        if (first) {
            adapter();
            registerService();
        }
        updateStatus();
        {   // v81: what iOS is told, once a minute (and at the first sample)
            static uint64_t lastLog;
            const uint64_t t = mach_absolute_time();
            uint64_t ns = 0;
            absolutetime_to_nanoseconds(t - lastLog, &ns);
            if (!lastLog || ns >= 60ull * NSEC_PER_SEC) {
                lastLog = t;
                IOLog("HakiOS battery: 60 s: gauge %u mV, SOC %u %% -> iOS %u %%, %d mA, flags 0x%x, %u deciK, ExternalConnected %d IsCharging %d FullyCharged %d\n", s.mv, s.soc, percent, s.ma,
                      s.flags, s.deciK, shownExt, shownCharging, shownFull);
            }
        }
        tb375fc_battery_stats[0] = 3;
        tb375fc_battery_stats[1] = (int32_t)percent;
        tb375fc_battery_stats[2] = shownExt;
    }

    // Poll the gauge from a work loop; the pacing sleeps of gauge_read() must not run on the caller's thread.
    bool startPolling(unsigned seconds, unsigned full) {
        pollMs = seconds * 1000;
        fullSoc = full;
        loop = IOWorkLoop::workLoop();
        timer = IOTimerEventSource::timerEventSource(this, &Tb375fcBattery::tick);
        if (!loop || !timer || loop->addEventSource(timer) != kIOReturnSuccess) return false;
        timer->setTimeoutMS(pollMs);
        return true;
    }
    void setFull(unsigned full) {fullSoc = full;}
};
OSDefineMetaClassAndStructors(Tb375fcBattery, IOPMPowerSource)

// gauge: 0 fixed values only, otherwise the live mode with this poll interval and full-charge SOC.
static void tb375fc_battery_start(unsigned percent, bool external, unsigned pollSeconds, unsigned fullSoc, unsigned chargerLevel) {
    // sheng_battery_start(), without the DSP battery manager.
    Tb375fcBattery *battery = OSTypeAlloc(Tb375fcBattery);
    if (!battery || !battery->init() || !battery->attach(IOService::getPlatform())) {
        if (battery) battery->release();
        tb375fc_battery_stats[0] = -2;
        return;
    }
    Sample s{};
    bool live = false;
    if (pollSeconds) {
        if (!gauge_map()) tb375fc_battery_stats[3] = -1;
        else if (!gauge_sample(&s)) tb375fc_battery_stats[3] = -2;
        else if (!plausible(s)) tb375fc_battery_stats[3] = -3;
        else {tb375fc_battery_stats[3] = 3; live = true;}
    }
    Chg c{};
    bool chgOk = false;
    if (live && chargerLevel) {
        tb375fc_charger_stats[1] = (int32_t)chargerLevel;
        if (chg_open()) {
            chgLevel = chargerLevel;
            chgOk = chg_read(&c) && c.idOk();
            if (chgOk) chg_log(c, "first");
        }
        IOLog("HakiOS charger: level %u, stage %d (max %u mA, charge %u mA)\n", chargerLevel, tb375fc_charger_stats[0], chgMaxMa, chgIchgMa);
    }
    if (live) {
        battery->setFull(fullSoc);
        battery->publishLive(s, true, chgOk ? &c : nullptr);
        if (battery->startPolling(pollSeconds, fullSoc)) tb375fc_battery_stats[3] = 4;
        IOLog("HakiOS battery: MM8013 gauge live (%u mV, SOC %u %%, flags 0x%x, %d mA)\n", s.mv, s.soc, s.flags, s.ma);
    } else {
        battery->publishFixed(percent, external);
        tb375fc_battery_stats[0] = 2;
        tb375fc_battery_stats[1] = (int32_t)percent;
        tb375fc_battery_stats[2] = external;
        IOLog("HakiOS battery: fixed power source published (%u %%, external %d; gauge mode %d)\n", percent, external, tb375fc_battery_stats[3]);
    }
    battery->release();  // the platform's attachment keeps it
}

extern kmod_info_t g_kernel_kmod_info;
extern "C" void tb375fc_battery_static_init(void) __asm__("__GLOBAL__sub_I_Tb375fcBattery.cpp");

// BatteryProbe.cpp (sheng): register this file's class with the kernel's module, then create the service. Called once from
// LegacyDisplayProbe.cpp's late probe.
extern "C" void tb375fc_battery_probe(void) {
    unsigned enabled = 1, percent = 100, ac = 1, gauge = 0, poll = 10, full = 88, charger = 0;
    int cmax = 1500, cichg = 1000;
    PE_parse_boot_argn("hakios-battery", &enabled, sizeof enabled);
    PE_parse_boot_argn("hakios-battery-percent", &percent, sizeof percent);
    PE_parse_boot_argn("hakios-battery-ac", &ac, sizeof ac);
    PE_parse_boot_argn("hakios-battery-gauge", &gauge, sizeof gauge);
    PE_parse_boot_argn("hbg", &gauge, sizeof gauge);   // v81: short name
    {unsigned x = 0; PE_parse_boot_argn("hbx", &x, sizeof x); if (x == 1) gauge = 1;}   // v81b
    PE_parse_boot_argn("hakios-battery-poll", &poll, sizeof poll);
    PE_parse_boot_argn("hakios-battery-full", &full, sizeof full);
    PE_parse_boot_argn("hakios-charger", &charger, sizeof charger);
    PE_parse_boot_argn("hch", &charger, sizeof charger);   // v86: short name (the 1000 B budget); the only line added to the signed-off 705fe49 file
    PE_parse_boot_argn("hakios-charger-max", &cmax, sizeof cmax);
    PE_parse_boot_argn("hakios-charger-ichg", &cichg, sizeof cichg);
    if (enabled != 1 || tb375fc_battery_stats[0]) return;
    if (percent < 1 || percent > 100) percent = 100;
    if (poll < 2 || poll > 300) poll = 10;
    if (charger >= 2 && poll > 10) poll = 10;   // a source change must be seen within ten seconds while the limits are raised
    if (full < 50 || full > 100) full = 88;
    if (charger > 2) charger = 0;
    // The write stage (level 2) is NOT released: it is held back to level 1 until the review has signed it off. Remove this line then.
    if (charger > 1) charger = 1;
    if (cmax < 500) cmax = 500;
    if (cmax > 1500) cmax = 1500;
    if (cichg < 500) cichg = 500;
    if (cichg > 1500) cichg = 1500;
    chgMaxMa = cmax;
    chgIchgMa = cichg;
    void *handle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);
    if (!handle) {tb375fc_battery_stats[0] = -10; return;}
    tb375fc_battery_static_init();
    if (OSMetaClass::postModLoad(handle)) {tb375fc_battery_stats[0] = -11; return;}
    tb375fc_battery_stats[0] = 1;
    tb375fc_battery_start(percent, ac != 0, gauge == 1 ? poll : 0, full, gauge == 1 ? charger : 0);
}
