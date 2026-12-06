// SPDX-License-Identifier: BSD-2-Clause-Patent
// HakiOS (draft, not built): MT6897 CONNSYS "stage A + WF power-on probe". Brings conninfra and the Wi-Fi
// subsystem up to the WF MCU idling in its mask ROM, reads the conninfra / WF IP versions and the ROM-done flag, and stops.
// No RAM firmware start, no DMA, no IRQ, no teardown (the run ends with the kernel's own 300 s reboot to Android).
// Design and per-step sources: connsys-design.md (next to this file). All off unless boot-arg hcs=<mask> is set.
//
//   bit 0x001 R0   survey, read-only: SPM/IFR/GPIO/IOCFG words, PMIC rail registers (SID 4 MT6363, SID 5 MT6368), MT6685 DCXO
//   bit 0x002 S0   SIP INIT_ATF_DATA(0, clock type)  (TF-A, once per boot)                     WRITE (secure state)  risk low
//   bit 0x004 P1   core rails MT6363 VRFIO18, VCN13: SW_OP_EN, EN, normal mode                  WRITE (PMIC)          risk med
//   bit 0x008 P1v  with 0x004: correct the core rail voltages if they differ (else 0x004 stops)  WRITE (PMIC)          risk med
//   bit 0x010 PAD  GPIO192..202 to the CONN functions, 4 mA, pull of 193/202                    WRITE (GPIO/IOCFG)    risk low
//   bit 0x020 PD   SPM CONN power domain on (0x1c001e04) + IFR bus protection release           WRITE (SPM/IFR)       risk med
//   bit 0x040 S1   SIP POLLING_CHIPID (TF-A reads the D-die)                                    SIP                   risk med
//   bit 0x080 S2   SIP EMI remap, D-die, SPI master, A-die (version), AFE, WBG cal, PLL, status, low power   SIP     risk med
//   bit 0x100 P2   RF rails MT6368 VCN33_1, VCN33_2, VANT18                                     WRITE (PMIC)          risk med
//   bit 0x200 CI   conninfra wake (0x180601a4) + conninfra IP version + cfg ready               first AP CONN access  risk HIGH
//   bit 0x400 WF   PTA, CPU reset held, WF top power on, protection polls, WF IP version        WRITE (CONN/WF)       risk HIGH
//   bit 0x800 ROM  bus-hang / debug setup, mailbox monitor, WF CPU out of reset, ROM-done poll   WRITE (WF), MCU ROM   risk HIGH
//   bit 0x2000 BT   v111: after CI (BT-only, when 0x400 is clear) or after the Wi-Fi stages: Mt6897BtProbe.cpp (hbt=<mask>)
// btk: boot-arg hbtd=<bits> (bit 0x1) runs the persistent BT driver Mt6897BtDrv.cpp instead of the probe, at the same place:
//      after the Wi-Fi driver (hwlan) or the ROM step, or BT-only after CI. Without hcs: 0x0fff with hwlan, else 0x03ff.
//   bit 0x1000 FW   v108: after ROM, Mt6897WifiFw.cpp (hwf=<mask>) starts the firmware                 see wififw-design.md
//   bit 0x8000 DRY every write / SIP of the steps above is logged as "would", nothing is written; CONN/WF steps are skipped
// A step runs only if its bit is set and every earlier chain step (0x002, 0x004, 0x010, 0x020, 0x040, 0x080, 0x100, 0x200, 0x400)
// is also set and succeeded; R0 always runs first. hcs-delay=<s> (default 30) is the wait after boot before anything.
// Sources: buntOS-TB375FC kernel/tb375fc/patches 0057 (mtk-connsys.c), 0054 (MT6897 CONN domain), 0060 (mt7921 SoC wf_power_on),
// 0006 (MT6897 pinctrl tables), 0024 (MT6368 regulator), tb375fc-linux mt6363-regulator.{c,h} and mtk-pm-domains.c, board dts.
// Log lines start with "K-cs". SPMI goes through Tb375fcBasicsDiag.cpp's SWINF2 helpers (exports below, serialised there).
// v2 (reviewer review notes/wireless/v107-connsys-reviewer.txt, BLOCK points 1-8): S0 stops on a0 != 0; P1 fails on a mode-register read
// failure, P1v changes VOSEL+VOCAL together or restores both, only with the rail off; PAD leaves GPIO194's drive alone; every
// rmw() is read back (PD CLK_DIS/ISO/RST_B included); every S2 op must return 0; P1/P2 switch to NORMAL mode and roll back the
// rails they turned on when a later write fails; CI stops unless the wake bit reads set; WF checks the PTA bits and the CPU-reset
// read-back; ROM reads nothing more on the WF side after a timeout. R0 and DRY behave as in v1 (DRY may log extra "would" lines).
// v3 (after R0 run v107-run1): PD skips the two switch writes when the domain is already on (Linux behaviour) but still fixes and
// checks CLK_DIS/ISO/RST_B and releases the bus protection; R0 adds decode lines; the rail log prints "--" for MT6368 HW_LP
// (no such register; v2's "ff" was the -1 of "not read"). Design doc §8 has the interpretation of the R0 values.
// v4 (reviewer v107b + vendor conninfra cross-check, design doc §9): P1v needs the rail provably off (MON DA_EN = 0, every RC/HW
// request enable 0, SW_EN 0) before each voltage byte; R0 logs MON / OP_EN of each rail, SRCLKEN_RC mode and the ap2conn clock
// mux; PTA is written without any read of the write-only SET registers and verified in CKGEN_COEX_0/1; PAD uses the vendor mode
// masks; PD follows the vendor: SPM key write before a real power-on, 1 us / 500 us delays, bus-protection release order with
// its two polls, 5 ms settle, CONNSYS0 STA bit 1 logged only. No new PMIC write addresses (allowlist unchanged).
// v5 (device run hcs=0x3: init_atf_data returned -1): a0 == -1 from INIT_ATF_DATA (op 0) and AFE_SW_PATCH (op 14) is logged and
// tolerated, as buntOS documents for this tablet (docs/hw/lenovo-tb375fc.md:339); every other non-zero still stops.
#include <IOKit/IOLib.h>
#include <kern/clock.h>
#include <mach/vm_types.h>
#include <pexpert/pexpert.h>

extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern "C" kern_return_t kernel_thread_start(void (*)(void *, wait_result_t), void *, thread_t *);
extern "C" void thread_deallocate(thread_t);
// Required exports of Tb375fcBasicsDiag.cpp (connsys-design.md section 6): one lock around every SWINF2 transaction,
// PMIF mapped on demand, writes limited to an allowlist that includes the rail registers used here.
extern "C" bool tb375fc_spmi_ready(void);                                   // maps PMIF M if needed; true if INIT_DONE
extern "C" int tb375fc_spmi_read(unsigned sid, unsigned addr);              // byte or -1
extern "C" bool tb375fc_spmi_write(unsigned sid, unsigned addr, uint8_t v); // false if refused (allowlist) or bus error

// [0] last step bit reached, [1] failing step bit (0 = none), [2] CONN PWR_CON after PD, [3] POLLING_CHIPID a0,
// [4] A-die version (a1 of A_DIE_CFG), [5] conninfra IP version, [6] WF IP version, [7] MONFLG_OUT, [8] ROM code index,
// [9] clock type (0 26M / 1 52M / -1), [10] INIT_ATF_DATA a0, [11] PMIC writes done, [12] MMIO writes done, [13] polls timed out
extern "C" {volatile int32_t mt6897_cs_stats[16];}
extern "C" bool mt6897_wifi_fw_start(void);   // v108: Mt6897WifiFw.cpp
extern "C" bool mt6897_bt_start(unsigned radios);   // v111: Mt6897BtProbe.cpp: radios = connsys radio mask already on
// a80211: Mt6897WifiDrv.cpp (hwlan=<bits>, bit 0x1): the address into the device tree early, the driver after the ROM step
extern "C" void mt6897_wifi_drv_early(void);
extern "C" bool mt6897_wifi_drv_start(void);
// btk: Mt6897BtDrv.cpp (hbtd=<bits>, bit 0x1): address + "bluetooth" service early, the driver after the Wi-Fi driver / CI
extern "C" void mt6897_bt_drv_early(void);
extern "C" bool mt6897_bt_drv_start(unsigned radios);

namespace {

// ---- registers --------------------------------------------------------------------------------------------------------
// SPM / SCPSYS (mt6897.dtsi spm@1c001000; 0054 CONN domain: ctl = sta = 0xe04, ACK bit 30, ACK_2ND bit 31)
constexpr vm_offset_t kSpmPoweronCfg = 0x1c001000, kConnPwrCon = 0x1c001e04;
constexpr uint32_t kPwrRstB = 1u << 0, kPwrIso = 1u << 1, kPwrOn = 1u << 2, kPwrOn2nd = 1u << 3, kPwrClkDis = 1u << 4;
constexpr uint32_t kPwrAck = 1u << 30, kPwrAck2nd = 1u << 31;
// IFR bus protection (ifr_bus@1002c000; 0054 header)
constexpr vm_offset_t kIfr = 0x1002c000;
constexpr unsigned kInfra0Clr = 0x008, kInfra0Sta = 0x00c, kConn0Clr = 0x1c8, kConn0Sta = 0x1cc;
constexpr uint32_t kInfra0Conn = 1u << 25, kInfra0Conn2nd = 1u << 26, kConn0Conn = 1u << 1, kConn0Conn2nd = 1u << 0;
// Pads (0006 tables: MODE base 0x10005000 +0x480/+0x490, 4 bits/pin; iocfg "rt" 0x11b20000: DRV +0x30, PUPD +0xd0)
constexpr vm_offset_t kGpio = 0x10005000, kIocfgRt = 0x11b20000;
// CONNSYS AXI window (0060:166-247)
constexpr vm_offset_t kConnLo = 0x18000000, kConnHi = 0x18700000, kWfLo = 0x18400000;
constexpr vm_offset_t kWfsysOnTopPwrCtl = 0x18000010, kWfsysCpuSwRstB = 0x18000120, kInfraCfgPwrctrl1 = 0x18001210;
constexpr vm_offset_t kWfSlpCtrl = 0x18001440, kWfSlpStatus = 0x18001444, kInfraIpVersion = 0x18011000;
constexpr vm_offset_t kCoex0Set = 0x18012064, kCoex1Set = 0x18012074, kInfraWakeupWf = 0x180601a4, kPwrStates = 0x18060a10;
constexpr vm_offset_t kCoex0 = 0x18012060, kCoex1 = 0x18012070;   // v4: RW base registers of the write-only SET pair
constexpr vm_offset_t kMonflgEn = 0x18060b00, kMonflgSel = 0x18060b04, kMonflgOut = 0x18060b10, kAp2WfRemap1 = 0x18400120;
constexpr vm_offset_t kWfTopIpVersion = 0x184b0010, kRomcodeIndex = 0x184c1604, kSlpprotStatus = 0x184c300c;
constexpr vm_offset_t kBushangcr = 0x184f0440, kDbgCtrl0 = 0x18500000, kDbgCtrl3 = 0x1850000c;
constexpr uint32_t kInfraIpVal = 0x02050400, kWfIpVal = 0x02040200, kRomDone = 0x1d1e;

// SIP (0057:119-136)
constexpr uint64_t kSipConnsys = 0xC2000534ULL;   // MTK_SIP_SMC_CMD(0x534)
enum : uint64_t {kOpInitAtf = 0, kOpChipid = 10, kOpDdie = 11, kOpSpiMaster = 12, kOpAdie = 13, kOpAfePatch = 14, kOpWbgCal = 15,
                 kOpPllInit = 16, kOpLowPower = 17, kOpStatusUpdate = 24, kOpEmiRemap = 70};
constexpr uint64_t kRadioWifi = 3, kNextWifi = 1u << 3, kRadioBt = 0, kNextBt = 1u << 0;   // 0057 header enum mtk_connsys_radio; next = radios | BIT(radio)

// PMIC rails, absolute SPMI addresses (regulator-driver offsets + 0x30, see design doc 3.3)
// v4: mon / opEn0 from the vendor conninfra header (tb375fc-linux .../conninfra/platform/mt6897/include/mt6897_pmic.h:11-73):
//   MON (= the mainline "HW_LP_MODE" register on MT6363): bit 0 = DA_EN, the rail's real output enable whatever requested it
//   (MT6359 analogy: DA_*_B_EN lives in LDO_*_MON, mt6359-regulator.c:66/283 reads bit 0); bit 2 = HW LP.
//   OP_EN0..2 = MON+1..+3: one 24-bit word of request enables: RC0..RC13 in bits 0..13 (RC6/7 in byte 0 bits 6/7, RC8/9 in
//   byte 1 bits 0/1), HW0..HW6 in byte 2 bits 0..6 (HW0 = SRCCLKENA0), SW_OP_EN in byte 2 bit 7 (= our swOpEn register).
struct Rail {
    const char *name; unsigned sid, en, swOpEn, hwLp, vosel, vocal; const uint16_t *rangesMv; unsigned nRanges;
    unsigned wantVosel, wantVocal;   // 0xff = do not check / set
    unsigned mon, opEn0;             // v4: real-output monitor and the first request-enable byte (opEn0 + 2 == swOpEn)
};
constexpr uint16_t kR1_6363[] = {900, 1000, 1100, 1200, 1300, 1700, 1800, 1810};                       // ldo_volt_ranges1
constexpr uint16_t kR3[] = {600, 700, 800, 900, 1000, 1100, 1200, 1300, 1400, 1500, 1600, 1700, 1800, 1900, 2000, 2100};  // ranges3
constexpr uint16_t kR4_6368[] = {1200, 1300, 1500, 1700, 1800, 2000, 2500, 2600, 2700, 2800, 2900, 3000, 3100, 3300, 3400, 3500};
// 1.700 V / 1.350 V: vendor mt6897_pmic.c:169-170 / 181-182 (regulator_set_voltage before every first power-on)
const Rail kVrfio18 = {"VRFIO18", 4, 0x1bcd, 0x1bd4, 0x1bd1, 0x1f2c, 0x1f2b, kR3, 16, 11, 0, 0x1bd1, 0x1bd2};
const Rail kVcn13   = {"VCN13",   4, 0x1d07, 0x1d16, 0x1d0b, 0x1b3f, 0x1f88, kR1_6363, 8, 4, 5, 0x1d0b, 0x1d14};
const Rail kVcn33_1 = {"VCN33_1", 5, 0x1cc0, 0x1cc7, 0, 0x1db1, 0x1db0, kR4_6368, 16, 0xff, 0xff, 0x1cc4, 0x1cc5};
const Rail kVcn33_2 = {"VCN33_2", 5, 0x1cce, 0x1cd5, 0, 0x1db5, 0x1db4, kR4_6368, 16, 0xff, 0xff, 0x1cd2, 0x1cd3};
const Rail kVant18  = {"VANT18",  5, 0x1c23, 0x1c2a, 0, 0x1e09, 0x1e08, kR3, 16, 0xff, 0xff, 0x1c27, 0x1c28};
// v4: other always-on words the vendor conninfra reads or writes, read here only
constexpr vm_offset_t kRcCentralCfg1 = 0x1c00d004;   // SRCLKEN_RC CENTRAL_CFG1 bit 0 = RC mode (vendor mt6897_pos.c:761-788)
constexpr vm_offset_t kTopckClkCfg20 = 0x10000150;   // TOPCKGEN CLK_CFG_20 (vendor writes CLR +0x158 / SET +0x154, mt6897_pos_gen.c:517-543)
constexpr uint32_t kSpmProjectCode = 0x0b160001;     // POWERON_CONFIG_EN key | BCLK_CG_EN (vendor mt6897_pos_gen.c:250-251)
constexpr unsigned kDcxoSid = 9, kDcxoDigclkElr = 0x7f4;

// ---- state ------------------------------------------------------------------------------------------------------------
uint64_t gRadio = kRadioWifi, gNext = kNextWifi;   // v111: BT-only boots: BT is the radio of the S2 sequence
unsigned gMask;
bool gDry, gSid4Ok, gSid5Ok, gConnOk, gWfOk, gWakeSet, gAtfSent;
bool gWlan;   // a80211: hwlan bit 0x1
bool gBtd;    // btk: hbtd bit 0x1
int gDcxo = -1;
struct Page {vm_offset_t pa; volatile uint8_t *va;};
Page gPages[24];
unsigned gNPages;

uint64_t now_ms() {
    uint64_t ns = 0;
    absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
    return ns / 1000000ull;
}
void bump(unsigned i) {mt6897_cs_stats[i] = mt6897_cs_stats[i] + 1;}

// ---- MMIO with the CONN / WF guard (0060:386-397: nothing on the WF side or CONN before it is known to be on) -------------
bool allowed(vm_offset_t pa) {
    if (pa < kConnLo || pa >= kConnHi) return true;
    if (pa >= kWfLo) return gWfOk;
    return gConnOk;
}
volatile uint32_t *reg(vm_offset_t pa) {
    if (!allowed(pa)) {IOLog("K-cs REFUSED access %08lx (conn %d wf %d)\n", (unsigned long)pa, gConnOk, gWfOk); return nullptr;}
    const vm_offset_t page = pa & ~(vm_offset_t)0xfff;
    for (unsigned i = 0; i < gNPages; i++)
        if (gPages[i].pa == page) return (volatile uint32_t *)(gPages[i].va + (pa & 0xfff));
    if (gNPages == sizeof gPages / sizeof gPages[0]) {IOLog("K-cs page table full at %08lx\n", (unsigned long)pa); return nullptr;}
    volatile uint8_t *va = (volatile uint8_t *)ml_io_map(page, 0x1000);   // mapping does not touch the bus
    if (!va) {IOLog("K-cs map %08lx failed\n", (unsigned long)page); return nullptr;}
    gPages[gNPages++] = {page, va};
    return (volatile uint32_t *)(va + (pa & 0xfff));
}
bool rd(vm_offset_t pa, uint32_t *out) {
    volatile uint32_t *p = reg(pa);
    if (!p) return false;
    *out = *p;
    return true;
}
uint32_t rdv(vm_offset_t pa) {uint32_t v = 0xdeadbeef; rd(pa, &v); return v;}
// One 32-bit write. readback=false for write-only SET/CLR registers.
bool wr(vm_offset_t pa, uint32_t v, const char *what, bool readback = true) {
    volatile uint32_t *p = reg(pa);
    if (!p) return false;
    if (gDry) {IOLog("K-cs would write %s %08lx = %08x\n", what, (unsigned long)pa, v); return true;}
    *p = v;
    __asm__ volatile("dsb sy" ::: "memory");
    bump(12);
    if (readback) IOLog("K-cs w %s %08lx = %08x (reads %08x)\n", what, (unsigned long)pa, v, *p);
    else IOLog("K-cs w %s %08lx = %08x\n", what, (unsigned long)pa, v);
    return true;
}
// v2 (reviewer v107): read-modify-write that, unless verify=false, re-reads the register and fails unless every bit it meant to
// change (clr | set) now holds its new value. Bits outside clr | set are not compared (status bits may move). Dry: no read-back.
bool rmw(vm_offset_t pa, uint32_t clr, uint32_t set, const char *what, bool verify = true) {
    uint32_t v;
    if (!rd(pa, &v)) return false;
    if (!wr(pa, (v & ~clr) | set, what)) return false;
    if (gDry || !verify) return true;
    uint32_t rb;
    if (!rd(pa, &rb)) return false;
    if ((rb & (clr | set)) != set) {
        IOLog("K-cs MISMATCH %s %08lx: reads %08x, bits %08x should be %08x\n", what, (unsigned long)pa, rb, clr | set, set);
        return false;
    }
    return true;
}
// (value & mask) == want, at most tries+1 reads, us between them (IOSleep from 1 ms up). Logs the result either way.
bool poll(vm_offset_t pa, uint32_t mask, uint32_t want, unsigned tries, unsigned us, const char *what, uint32_t *last = nullptr) {
    uint32_t v = 0;
    const uint64_t t0 = now_ms();
    for (unsigned i = 0;; i++) {
        if (!rd(pa, &v)) return false;
        if ((v & mask) == want) {
            IOLog("K-cs poll %s ok: %08lx = %08x after %u tries %llu ms\n", what, (unsigned long)pa, v, i, now_ms() - t0);
            if (last) *last = v;
            return true;
        }
        if (i >= tries) break;
        if (us >= 1000) IOSleep(us / 1000); else IODelay(us);
    }
    bump(13);
    IOLog("K-cs poll %s TIMEOUT: %08lx = %08x, want %08x in %08x (%llu ms)\n", what, (unsigned long)pa, v, want, mask, now_ms() - t0);
    if (last) *last = v;
    return false;
}
void mark(const char *what) {IOLog("K-cs mark about to %s\n", what); IOSleep(10);}   // last line before a step that can hang

// ---- SIP (LegacyDisplayProbe.cpp DVFSRC pattern: x0..x7 in/out, x8..x17 clobbered; arm_smccc_smc passes zeros in x4..x7) --
struct SipRes {int32_t a0; uint64_t a1;};
SipRes sip(const char *name, uint64_t op, uint64_t a2, uint64_t a3) {
    if (gDry) {IOLog("K-cs would SIP %s(op %llu, %llu, %llu)\n", name, op, a2, a3); return {0, 0};}
    IOLog("K-cs SIP %s(op %llu, %llu, %llu)\n", name, op, a2, a3);
    const uint64_t t0 = now_ms();
    register uint64_t x0 __asm__("x0") = kSipConnsys;
    register uint64_t x1 __asm__("x1") = op;
    register uint64_t x2 __asm__("x2") = a2, x3 __asm__("x3") = a3;
    register uint64_t x4 __asm__("x4") = 0, x5 __asm__("x5") = 0, x6 __asm__("x6") = 0, x7 __asm__("x7") = 0;
    __asm__ volatile("smc #0" : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3), "+r"(x4), "+r"(x5), "+r"(x6), "+r"(x7) : :
                     "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x16", "x17", "memory");
    const SipRes r = {(int32_t)x0, x1};
    IOLog("K-cs SIP %s returned %d a1=%llx (%llu ms)\n", name, r.a0, (unsigned long long)r.a1, now_ms() - t0);
    return r;
}

// ---- PMIC --------------------------------------------------------------------------------------------------------------
int pr(unsigned sid, unsigned addr) {return tb375fc_spmi_read(sid, addr);}
bool sidOk(unsigned sid) {return (sid == 4 && gSid4Ok) || (sid == 5 && gSid5Ok);}
// Byte read-modify-write with read-back verification. Refused unless the SID answered its chip id in R0.
bool pmic_rmw(unsigned sid, unsigned addr, uint8_t clr, uint8_t set, const char *what) {
    if (!sidOk(sid)) {IOLog("K-cs pmic %s refused: sid %u not verified\n", what, sid); return false;}
    const int old = pr(sid, addr);
    if (old < 0) {IOLog("K-cs pmic %s sid %u %04x read failed\n", what, sid, addr); return false;}
    const uint8_t nv = (uint8_t)((old & ~clr) | set);
    if (nv == old) {IOLog("K-cs pmic %s sid %u %04x = %02x (unchanged)\n", what, sid, addr, old); return true;}
    if (gDry) {IOLog("K-cs would pmic %s sid %u %04x %02x -> %02x\n", what, sid, addr, old, nv); return true;}
    if (!tb375fc_spmi_write(sid, addr, nv)) {IOLog("K-cs pmic %s sid %u %04x write refused/failed\n", what, sid, addr); return false;}
    bump(11);
    const int now = pr(sid, addr);
    IOLog("K-cs pmic %s sid %u %04x %02x -> %02x (reads %02x)\n", what, sid, addr, old, nv, now & 0xff);
    return now == nv;
}
// Restore one byte to a value read earlier (rollback). Logged; the caller reports the failure either way.
bool pmic_restore(unsigned sid, unsigned addr, int old, const char *what) {
    if (old < 0) return false;
    const bool ok = pmic_rmw(sid, addr, 0xff, (uint8_t)old, what);
    IOLog("K-cs pmic rollback %s sid %u %04x to %02x: %s\n", what, sid, addr, old & 0xff, ok ? "ok" : "FAILED");
    return ok;
}
int rail_mv(const Rail &r, int vosel, int vocal) {
    if (vosel < 0 || vocal < 0 || (unsigned)(vosel & 0xf) >= r.nRanges || (vocal & 0xf) > 10) return -1;
    return r.rangesMv[vosel & 0xf] + 10 * (vocal & 0xf);
}
void rail_log(const Rail &r) {
    const int en = pr(r.sid, r.en), op = pr(r.sid, r.swOpEn), lp = r.hwLp ? pr(r.sid, r.hwLp) : -1;
    const int vs = pr(r.sid, r.vosel), vc = pr(r.sid, r.vocal);
    // v3: MT6368 rails have no HW_LP register (their LP state is EN bit 1, 0024:219-220); v2 printed the -1 as "ff". Now "--".
    char lpText[4] = {'-', '-', 0, 0};
    if (r.hwLp && lp >= 0) {const char *hex = "0123456789abcdef"; lpText[0] = hex[(lp >> 4) & 0xf]; lpText[1] = hex[lp & 0xf];}
    IOLog("K-cs rail %s sid %u en[%04x]=%02x swop[%04x]=%02x hwlp=%s vosel[%04x]=%02x vocal[%04x]=%02x -> %d mV%s%s\n", r.name, r.sid,
          r.en, en & 0xff, r.swOpEn, op & 0xff, lpText, r.vosel, vs & 0xff, r.vocal, vc & 0xff, rail_mv(r, vs, vc),
          (en >= 0 && (en & 1)) ? " ON" : "", (en >= 0 && (en & 2)) ? " LP" : "");
    // v4: the real output and every request that can turn it on (read-only)
    const int mon = pr(r.sid, r.mon), o0 = pr(r.sid, r.opEn0), o1 = pr(r.sid, r.opEn0 + 1), o2 = pr(r.sid, r.opEn0 + 2);
    IOLog("K-cs rail %s mon[%04x]=%02x (DA_EN %d) op_en[%04x..]=%02x %02x %02x (RC0-7, RC8-15, HW0-6|SW_OP)\n", r.name, r.mon,
          mon & 0xff, mon < 0 ? -1 : (mon & 1), r.opEn0, o0 & 0xff, o1 & 0xff, o2 & 0xff);
}
// v4 (reviewer v107b): "off" for a voltage change means the output is really off (MON bit 0 = 0) AND no hardware request can turn
// it on meanwhile: every RC (bytes 0-1) and HW (byte 2 bits 0-6) request enable is 0, and SW_EN (EN bit 0) is 0. Only SW_OP_EN
// (byte 2 bit 7) may be set. Any failed read counts as "not off".
bool rail_output_off(const Rail &r) {
    const int en = pr(r.sid, r.en), mon = pr(r.sid, r.mon), o0 = pr(r.sid, r.opEn0), o1 = pr(r.sid, r.opEn0 + 1), o2 = pr(r.sid, r.opEn0 + 2);
    const bool off = en >= 0 && mon >= 0 && o0 >= 0 && o1 >= 0 && o2 >= 0 && !(en & 1) && !(mon & 1) && o0 == 0 && o1 == 0 && !(o2 & 0x7f);
    if (!off) IOLog("K-cs rail %s not provably off: en=%02x mon=%02x op_en=%02x %02x %02x\n", r.name, en & 0xff, mon & 0xff, o0 & 0xff, o1 & 0xff, o2 & 0xff);
    return off;
}
// What a rail_on() changed, for rolling it back: the EN and SW_OP_EN bytes as read before its first write.
struct RailUndo {const Rail *r; int oldEn, oldSwOp; bool touched;};
void rail_undo(const RailUndo &u) {   // EN first (rail off again if it was off), then SW_OP_EN
    if (!u.touched) return;
    IOLog("K-cs rail %s rollback\n", u.r->name);
    pmic_restore(u.r->sid, u.r->en, u.oldEn, "EN");
    pmic_restore(u.r->sid, u.r->swOpEn, u.oldSwOp, "SW_OP_EN");
}
// 0057:233-255 (mtk_connsys_ldo_on): SW_OP_EN (bit 7 of OP_EN byte 2), enable (EN bit 0, regulator_enable_regmap), then
// regulator_set_mode(NORMAL) (0057:250-252). Ramp: dts enable-ramp-delay. The NORMAL switch is what each driver's set_mode does:
//   MT6363 (6363.c mt6363_regulator_get_mode / set_mode): idle if HW_LP_MODE bit 2; then clear LP bit 1 of EN, wait 100-200 us
//   MT6368 (0024:385-466): idle if LP bit 1 of EN itself; then clear it, wait 100-200 us
// v2 (reviewer v107): a failed HW_LP / EN read fails the rail; the end state is verified (EN bit 0 set, LP bit 1 clear if cleared).
bool rail_on(const Rail &r, unsigned rampUs, RailUndo &u) {
    IOLog("K-cs rail %s on\n", r.name);
    u = {&r, pr(r.sid, r.en), pr(r.sid, r.swOpEn), false};
    if (u.oldEn < 0 || u.oldSwOp < 0) {IOLog("K-cs rail %s: EN/SW_OP_EN read failed\n", r.name); return false;}
    u.touched = true;
    if (!pmic_rmw(r.sid, r.swOpEn, 0, 0x80, "SW_OP_EN")) return false;
    if (!pmic_rmw(r.sid, r.en, 0, 0x01, "EN")) return false;
    IODelay(rampUs);
    const int modeReg = r.hwLp ? pr(r.sid, r.hwLp) : pr(r.sid, r.en);
    if (modeReg < 0) {
        if (!gDry) {IOLog("K-cs rail %s: mode register read failed\n", r.name); return false;}
    } else if (modeReg & (r.hwLp ? 0x4 : 0x2)) {
        if (!pmic_rmw(r.sid, r.en, 0x02, 0, "LP off (normal mode)")) return false;
        IODelay(200);
    }
    if (!gDry) {
        const int en = pr(r.sid, r.en);
        if (en < 0 || !(en & 1) || (modeReg >= 0 && (modeReg & (r.hwLp ? 0x4 : 0x2)) && (en & 2))) {
            IOLog("K-cs rail %s: end state EN=%02x not on/normal\n", r.name, en & 0xff);
            return false;
        }
    }
    rail_log(r);
    return true;
}
// VOSEL = range index, VOCAL = 10 mV steps (regulator_set_voltage_sel_pickable_regmap: range register first).
// v2 (reviewer v107): only while the rail is off; both bytes or neither (a failed second write restores both old values).
// v6 (reviewer v107c): a restore is a voltage change too, so it is written only while the rail is still provably off; otherwise the
// step stops with the byte as it is (logged).
// v7 (reviewer v107d): returns whether the byte was put back; a failed VOCAL restore stops before VOSEL is touched.
bool rail_restore(const Rail &r, unsigned reg, int old, const char *what) {
    if (!rail_output_off(r)) {IOLog("K-cs rail %s: %s restore skipped (rail not provably off): stop\n", r.name, what); return false;}
    return pmic_restore(r.sid, reg, old, what);
}
bool rail_voltage(const Rail &r, bool mayWrite) {
    const int vs = pr(r.sid, r.vosel), vc = pr(r.sid, r.vocal);
    if (vs < 0 || vc < 0) {IOLog("K-cs rail %s: VOSEL/VOCAL read failed\n", r.name); return false;}
    if ((unsigned)(vs & 0xf) == r.wantVosel && (unsigned)(vc & 0xf) == r.wantVocal) return true;
    IOLog("K-cs rail %s at %d mV, wants %d mV\n", r.name, rail_mv(r, vs, vc), rail_mv(r, (int)r.wantVosel, (int)r.wantVocal));
    if (!mayWrite) {IOLog("K-cs rail %s voltage differs: set hcs bit 0x008 to correct it\n", r.name); return false;}
    // v4 (reviewer v107b): SW_EN alone is not enough on MT6897 (RC6-9 / HW0 requests can power the LDO); checked before each byte
    if (!rail_output_off(r)) {IOLog("K-cs rail %s: voltage is only changed while the rail is provably off\n", r.name); return false;}
    if (!pmic_rmw(r.sid, r.vosel, 0x0f, (uint8_t)r.wantVosel, "VOSEL")) {rail_restore(r, r.vosel, vs, "VOSEL"); return false;}
    if (!rail_output_off(r)) {IOLog("K-cs rail %s: not provably off after VOSEL: stop (no restore)\n", r.name); return false;}
    if (!pmic_rmw(r.sid, r.vocal, 0x0f, (uint8_t)r.wantVocal, "VOCAL")) {
        if (rail_restore(r, r.vocal, vc, "VOCAL")) rail_restore(r, r.vosel, vs, "VOSEL");
        return false;
    }
    if (gDry) return true;
    const int vs2 = pr(r.sid, r.vosel), vc2 = pr(r.sid, r.vocal);
    if (vs2 < 0 || vc2 < 0 || (unsigned)(vs2 & 0xf) != r.wantVosel || (unsigned)(vc2 & 0xf) != r.wantVocal) {
        IOLog("K-cs rail %s: voltage read-back %02x/%02x wrong, restoring\n", r.name, vs2 & 0xff, vc2 & 0xff);
        if (rail_restore(r, r.vocal, vc, "VOCAL")) rail_restore(r, r.vosel, vs, "VOSEL");
        return false;
    }
    return true;
}

// ---- steps -------------------------------------------------------------------------------------------------------------
void step_survey() {
    IOLog("K-cs R0 spm cfg=%08x conn_pwr_con=%08x ifr infra0_sta=%08x conn0_sta=%08x\n", rdv(kSpmPoweronCfg), rdv(kConnPwrCon),
          rdv(kIfr + kInfra0Sta), rdv(kIfr + kConn0Sta));
    IOLog("K-cs R0 gpio mode480=%08x mode490=%08x dir060=%08x do160=%08x di260=%08x\n", rdv(kGpio + 0x480), rdv(kGpio + 0x490),
          rdv(kGpio + 0x060), rdv(kGpio + 0x160), rdv(kGpio + 0x260));
    IOLog("K-cs R0 iocfg_rt drv30=%08x ies90=%08x iesa0=%08x pupdd0=%08x r0_100=%08x r1_110=%08x smt180=%08x\n", rdv(kIocfgRt + 0x30),
          rdv(kIocfgRt + 0x90), rdv(kIocfgRt + 0xa0), rdv(kIocfgRt + 0xd0), rdv(kIocfgRt + 0x100), rdv(kIocfgRt + 0x110),
          rdv(kIocfgRt + 0x180));
    if (!tb375fc_spmi_ready()) {IOLog("K-cs R0 SPMI not ready: no PMIC step can run\n"); return;}
    const int id4 = pr(4, 0x00b), id5 = pr(5, 0x00b);
    gSid4Ok = id4 == 0x63;
    gSid5Ok = id5 == 0x68;   // assumption, see design doc open question 2
    gDcxo = pr(kDcxoSid, kDcxoDigclkElr);
    IOLog("K-cs R0 pmic id sid4=%02x (want 63) sid5=%02x (want 68) dcxo[9:7f4]=%02x -> %s MHz co-clock\n", id4 & 0xff, id5 & 0xff,
          gDcxo & 0xff, gDcxo < 0 ? "?" : (gDcxo & 1) ? "52" : "26");
    mt6897_cs_stats[9] = gDcxo < 0 ? -1 : (gDcxo & 1);
    const Rail *const rails[] = {&kVrfio18, &kVcn13, &kVcn33_1, &kVcn33_2, &kVant18};   // no <initializer_list> in the kernel
    for (const Rail *r : rails) rail_log(*r);
    const uint32_t pc = rdv(kConnPwrCon);
    if ((pc & kPwrAck) && (pc & kPwrAck2nd)) IOLog("K-cs R0 note: CONN domain already acked (%08x)\n", pc);
    // v3: decoded forms of the words above (no further register access beyond re-reads of the same words)
    const uint32_t s0 = rdv(kIfr + kInfra0Sta), s1 = rdv(kIfr + kConn0Sta);
    IOLog("K-cs R0 decode pwr_con: on=%u on2=%u ack=%u ack2=%u rst_b=%u iso=%u clk_dis=%u; bus prot infra0 conn=%u conn_2nd=%u, "
          "connsys0 conn=%u conn_2nd=%u\n", !!(pc & kPwrOn), !!(pc & kPwrOn2nd), !!(pc & kPwrAck), !!(pc & kPwrAck2nd),
          !!(pc & kPwrRstB), !!(pc & kPwrIso), !!(pc & kPwrClkDis), !!(s0 & kInfra0Conn), !!(s0 & kInfra0Conn2nd),
          !!(s1 & kConn0Conn), !!(s1 & kConn0Conn2nd));
    const uint32_t m0 = rdv(kGpio + 0x480), m1 = rdv(kGpio + 0x490), drv = rdv(kIocfgRt + 0x30);
    IOLog("K-cs R0 decode modes 192..202 = %u%u%u%u%u%u%u%u %u%u%u (1 = CONN); drv 194=%u 192/193/200=%u 201/202=%u 195..199=%u\n",
          m0 & 0xf, (m0 >> 4) & 0xf, (m0 >> 8) & 0xf, (m0 >> 12) & 0xf, (m0 >> 16) & 0xf, (m0 >> 20) & 0xf, (m0 >> 24) & 0xf,
          (m0 >> 28) & 0xf, m1 & 0xf, (m1 >> 4) & 0xf, (m1 >> 8) & 0xf, (drv >> 6) & 7, (drv >> 12) & 7, (drv >> 15) & 7, (drv >> 18) & 7);
    // v4: what the vendor conninfra decides on (read-only): RC mode (srclken_rc_en) selects RC6-9 vs HW0 control of the rails in
    // its low-power step; CLK_CFG_20 [3:0] is the ap2conn hclk mux the vendor sets to 1 after the bus protection (not written here)
    const uint32_t rc = rdv(kRcCentralCfg1), ck = rdv(kTopckClkCfg20);
    IOLog("K-cs R0 rc_central_cfg1=%08x (rc mode %u) topck clk_cfg_20=%08x (ap2conn mux %u, vendor wants 1)\n", rc, rc & 1, ck, ck & 0xf);
}

// v5: the only non-zero SIP results that do not stop the chain: a0 == -1 (SIP_SVC_E_NOT_SUPPORTED) from op 0 INIT_ATF_DATA and
// op 14 AFE_SW_PATCH. buntOS sees exactly these two return -1 on this tablet and goes on as the vendor does, with Wi-Fi then
// working (buntOS docs/hw/lenovo-tb375fc.md:339, docs/tb375fc/bringup-checklist.md:1051); our hcs=0x3 run got -1 from op 0 and
// Android Wi-Fi still connected afterwards. Any other value from these ops, and any non-zero from every other op, still stops.
bool sip_tolerated(uint64_t op, int32_t a0) {
    if (a0 != -1 || (op != kOpInitAtf && op != kOpAfePatch)) return false;
    IOLog("K-cs SIP op %llu returned -1 (not supported): tolerated, as buntOS/vendor on TB375FC\n", (unsigned long long)op);
    return true;
}

bool step_atf() {
    if (gAtfSent) {IOLog("K-cs S0 INIT_ATF_DATA already sent this boot\n"); return true;}
    if (gDcxo < 0) {IOLog("K-cs S0 no DCXO read, no clock type\n"); return false;}
    gAtfSent = true;   // 0057:186-190, 362-368: once per boot, whatever it returns (this flag covers this XNU boot only)
    const SipRes r = sip("init_atf_data", kOpInitAtf, 0, (uint64_t)(gDcxo & 1));
    mt6897_cs_stats[10] = r.a0;
    // v2 (reviewer v107): buntOS only warns on a non-zero a0 (0057:203-204); here it stops the chain before any rail is touched.
    // v5: except -1, which this TF-A returns for INIT_ATF_DATA on TB375FC (device run hcs=0x3, and buntOS
    // docs/hw/lenovo-tb375fc.md:339: "init_atf_data and afe_sw_patch return -1 and it goes on like the vendor").
    if (sip_tolerated(kOpInitAtf, r.a0)) return true;
    if (r.a0) {IOLog("K-cs S0 INIT_ATF_DATA returned %d: stop\n", r.a0); return false;}
    return true;
}

bool step_core_rails() {   // 0057:257-285 (a VCN13 failure turns VRFIO18 off again, 0057:280-282)
    const bool mayWrite = (gMask & 0x008) != 0;
    if (!rail_voltage(kVrfio18, mayWrite) || !rail_voltage(kVcn13, mayWrite)) return false;
    RailUndo u[2] = {};
    if (!rail_on(kVrfio18, 200, u[0])) {rail_undo(u[0]); return false;}
    if (!rail_on(kVcn13, 200, u[1])) {rail_undo(u[1]); rail_undo(u[0]); return false;}
    return true;
}

bool step_pads() {   // 0057:330-350, tb375fc.dts conn_pins_on (func 1, drive-strength 4 -> rev1 value 1), 0006 tables
    // v4: vendor masks (mt6897_pos_gen.c:152, 156): bit 3 of every mode nibble is kept (& 0x88888888 / & 0xfffff888)
    bool ok = rmw(kGpio + 0x480, 0x77777777u, 0x11111111u, "MODE 192..199");
    ok = ok && rmw(kGpio + 0x490, 0x00000777u, 0x00000111u, "MODE 200..202");
    // v2 (reviewer v107): drive-strength = <4> belongs to pins-bus only (dts:970-982). GPIO194 (CONN_HRST_B, pins-reset, DRV
    // bits [8:6]) keeps its drive; only the three pins-bus fields change, the rest of the word is preserved by the RMW.
    const uint32_t drvMask = (7u << 12) | (7u << 15) | (7u << 18);   // 192,193,200 | 201,202 | 195..199
    const uint32_t drvVal = (1u << 12) | (1u << 15) | (1u << 18);
    ok = ok && rmw(kIocfgRt + 0x30, drvMask, drvVal, "DRV 4mA pins-bus");
    ok = ok && rmw(kIocfgRt + 0xd0, (1u << 1) | (1u << 3), 0, "PUPD 202,193");
    return ok;
}

bool step_pd() {   // mtk-pm-domains.c scpsys_power_on / scpsys_ctl_pwrseq_on + 0054 staged_pwr_on, CONN bp_cfg in reverse
    uint32_t v;
    if (!rd(kConnPwrCon, &v)) return false;
    IOLog("K-cs PD before %08x\n", v);
    // v3: R0 on the device (v107-run1) found the domain already on: PWR_CON c200000d (ON, ON_2ND, RST_B, both ACKs; ISO and
    // CLK_DIS clear). Linux in that case (pmd.c:890-900, MTK_SCPD_KEEP_DEFAULT_OFF) only warns "A default off power domain has been
    // ON", registers it as off, and its first power-on runs the whole scpsys_power_on() over it without an off/on cycle: the
    // switch writes are then no-ops. Here the two switch writes are skipped when both switches and both ACKs are already set; the
    // control-bit fix-up (CLK_DIS, ISO, RST_B), its read-back and the four bus-protection releases with the STA check run always.
    const uint32_t sw = kPwrOn | kPwrOn2nd | kPwrAck | kPwrAck2nd;
    if ((v & sw) == sw) {
        IOLog("K-cs PD domain already on (%08x): switch writes skipped, control bits and bus protection still handled\n", v);
    } else {
        // v4: vendor consys_conninfra_on_power_ctrl_mt6897_gen (mt6897_pos_gen.c:250-251) first writes the SPM project key with
        // BCLK_CG_EN (0x0b160001 under mask 0xffff0001); the key reads back as 0 (R0 read 00000001), so no read-back check.
        if (!rmw(kSpmPoweronCfg, 0xffff0001u, kSpmProjectCode, "SPM POWERON_CONFIG_EN key", false)) return false;
        mark("set CONN PWR_ON");
        if (!rmw(kConnPwrCon, 0, kPwrOn, "PWR_ON")) return false;
        if (!gDry && !poll(kConnPwrCon, kPwrAck, kPwrAck, 100000, 10, "CONN ack 1")) return false;   // 1 s (vendor: 10 x 0.5 ms)
        IODelay(50);                                                                                    // 0054 staged_pwr_on
        if (!rmw(kConnPwrCon, 0, kPwrOn2nd, "PWR_ON_2ND")) return false;
        if (!gDry && !poll(kConnPwrCon, kPwrAck | kPwrAck2nd, kPwrAck | kPwrAck2nd, 100000, 10, "CONN ack 1+2")) return false;
    }
    // v2 (reviewer v107): each of the three is read back by rmw() (CLK_DIS=0, ISO=0, RST_B=1); a mismatch stops before the bus
    // protection is touched, and the combined state is checked once more below.
    // v4: vendor delays (mt6897_pos_gen.c:295-308): 1 us after CLK_DIS=0, 500 us after RST_B=1.
    if (!rmw(kConnPwrCon, kPwrClkDis, 0, "CLK_DIS off")) return false;
    IODelay(1);
    if (!rmw(kConnPwrCon, kPwrIso, 0, "ISO off") || !rmw(kConnPwrCon, 0, kPwrRstB, "RST_B")) return false;
    IODelay(500);
    if (!gDry) {
        const uint32_t c = rdv(kConnPwrCon);
        const uint32_t want = kPwrRstB | kPwrOn | kPwrOn2nd | kPwrAck | kPwrAck2nd;
        if ((c & (want | kPwrIso | kPwrClkDis)) != want) {IOLog("K-cs PD control state %08x wrong: stop before bus protection\n", c); return false;}
    }
    // v4: the vendor's order and polls (mt6897_pos_gen.c:314-338; values taken by that port from the vendor conninfra.ko):
    //   CONNSYS0 CLR bit 0 -> poll CONNSYS0 STA bit 0 == 0 (102 x 0.5 ms) -> INFRASYS0 CLR bit 25 -> poll INFRASYS0 STA bit 25 == 0
    //   -> INFRASYS0 CLR bit 26 -> CONNSYS0 CLR bit 1 (neither polled) -> 5 ms (mt6897_pos_gen.c:392).
    // 0054's order was conn_2nd(0), bit 26, bit 1, bit 25 with no polls. CONNSYS0 STA bit 1 is not a pass condition any more: it
    // read 1 with every other bit of that word (0xfffffffe) on the device, and the vendor never polls it (§8).
    mark("release CONN bus protection");
    if (!wr(kIfr + kConn0Clr, kConn0Conn2nd, "CONNSYS0 CLR bit0", false)) return false;
    if (!gDry && !poll(kIfr + kConn0Sta, kConn0Conn2nd, 0, 102, 500, "CONNSYS0 STA bit0")) return false;
    if (!wr(kIfr + kInfra0Clr, kInfra0Conn, "INFRASYS0 CLR bit25", false)) return false;
    if (!gDry && !poll(kIfr + kInfra0Sta, kInfra0Conn, 0, 102, 500, "INFRASYS0 STA bit25")) return false;
    if (!wr(kIfr + kInfra0Clr, kInfra0Conn2nd, "INFRASYS0 CLR bit26", false) ||
        !wr(kIfr + kConn0Clr, kConn0Conn, "CONNSYS0 CLR bit1", false)) return false;
    IOSleep(5);
    const uint32_t s0 = rdv(kIfr + kInfra0Sta), s1 = rdv(kIfr + kConn0Sta);
    v = rdv(kConnPwrCon);
    mt6897_cs_stats[2] = (int32_t)v;
    IOLog("K-cs PD after pwr_con=%08x infra0_sta=%08x (bit25 %u bit26 %u) conn0_sta=%08x (bit0 %u, bit1 %u logged only)\n", v, s0,
          !!(s0 & kInfra0Conn), !!(s0 & kInfra0Conn2nd), s1, !!(s1 & kConn0Conn2nd), !!(s1 & kConn0Conn));
    if (!gDry && ((s0 & (kInfra0Conn | kInfra0Conn2nd)) || (s1 & kConn0Conn2nd))) {IOLog("K-cs PD bus protection still set\n"); return false;}
    return gDry || ((v & (kPwrAck | kPwrAck2nd | kPwrRstB | kPwrIso | kPwrClkDis)) == (kPwrAck | kPwrAck2nd | kPwrRstB));
}

bool step_chipid() {   // 0057:385-391
    mark("SIP polling_chipid");
    const SipRes r = sip("polling_chipid", kOpChipid, 0, 0);
    mt6897_cs_stats[3] = r.a0;
    if (r.a0) {IOLog("K-cs S1 the D-die does not answer: %d\n", r.a0); return false;}
    return true;
}

// v2 (reviewer v107): every op must return a0 == 0; the first non-zero stops the step (and so the chain, before P2). buntOS goes on
// after a non-zero a0 except for POLLING_CHIPID and A_DIE_CFG (0057:393-417); this is stricter on purpose.
bool step_sip_rest() {   // 0057:393-417
    struct Op {const char *name; uint64_t op, a2, a3;};
    const Op ops[] = {
        {"emi_set_remapping_reg", kOpEmiRemap, 0, 0}, {"d_die_cfg", kOpDdie, 0, 0}, {"spi_master_cfg", kOpSpiMaster, 0, gNext},
        {"a_die_cfg", kOpAdie, 0, gNext},         {"afe_sw_patch", kOpAfePatch, 0, 0}, {"afe_wbg_cal", kOpWbgCal, 0, 0},
        {"subsys_pll_initial", kOpPllInit, 0, 0},     {"subsys_status_update", kOpStatusUpdate, 1, gRadio},
        {"low_power_setting", kOpLowPower, 0, gNext},
    };
    for (const Op &o : ops) {
        const SipRes r = sip(o.name, o.op, o.a2, o.a3);
        if (o.op == kOpAdie) {
            mt6897_cs_stats[4] = (int32_t)r.a1;
            if (!r.a0) IOLog("K-cs S2 A-die version %llx (buntOS on this tablet: 0x66378a01)\n", (unsigned long long)r.a1);
        }
        if (sip_tolerated(o.op, r.a0)) continue;   // v5: AFE_SW_PATCH -1 only
        if (r.a0) {IOLog("K-cs S2 %s failed: %d, stop\n", o.name, r.a0); return false;}
    }
    return true;
}

// v2 (reviewer v107): NORMAL mode as 0057 asks (rail_on), and a failure turns off again every rail this step turned on, last first.
bool step_rf_rails() {   // 0057:293-319
    const Rail *const rails[] = {&kVcn33_1, &kVcn33_2, &kVant18};
    RailUndo u[3] = {};
    for (unsigned i = 0; i < 3; i++) {
        if (!rail_on(*rails[i], 700, u[i])) {
            for (unsigned j = i + 1; j-- > 0;) rail_undo(u[j]);
            return false;
        }
    }
    return true;
}

bool step_conninfra() {   // 0060:447-466 (mt7921_soc_wake_infra)
    gConnOk = true;       // only reached after PD acked + bus protection clear + POLLING_CHIPID == 0
    mark("first AP access to CONN (0x180601a4)");
    uint32_t v = 0;
    bool woke = false;
    for (unsigned i = 0; i < 10 && !woke; i++) {
        if (!rmw(kInfraWakeupWf, 0, 1, "INFRA_WAKEUP_WF", false)) return false;   // the bit may take a while: checked below
        gWakeSet = true;
        IOSleep(1);
        woke = rd(kInfraWakeupWf, &v) && (v & 1);
    }
    // v2 (reviewer v107): 0060:449-454 reads the version even without the bit; here an unconfirmed wake stops before conn_infra_cfg.
    if (!woke) {IOLog("K-cs CI wake bit not confirmed (%08x): stop before the IP version read\n", v); return false;}
    mark("read conninfra IP version");
    uint32_t ver = 0;
    const bool okVer = poll(kInfraIpVersion, 0xffffffffu, kInfraIpVal, 10, 1000, "conninfra version", &ver);
    mt6897_cs_stats[5] = (int32_t)ver;
    if (!okVer) return false;
    return poll(kInfraCfgPwrctrl1, 1u << 16, 1u << 16, 10, 500, "conninfra ready");
}

bool step_wf() {   // 0060:480-527 up to the WF IP version
    IOLog("K-cs WF: PTA clocks, CPU in reset, bus protection off\n");
    // v4 (reviewer v107b): COEX_0_SET / COEX_1_SET are write-only (vendor CODA conn_clkgen_top.h:815-1012, 1317-1420: "(WO)"), so
    // they are written without any read; the clock enables are verified in the RW base registers CKGEN_COEX_0 0x18012060
    // (bits 0, 8, 16, 24: UART_PTA_OSC, UART_PTA_HCLK, PTA_OSC, PTA_HCLK M0, :616-700) and CKGEN_COEX_1 0x18012070 (bits 0, 8:
    // FDD_COEX_HCLK M0, BSI_CNS_HCLK M0, :1213-1260). Values as gen4m soc7_0.c:1233-1245 and buntOS 0060:491-492.
    if (!wr(kCoex0Set, 0x01010101u, "COEX_0_SET", false) || !wr(kCoex1Set, 0x00000101u, "COEX_1_SET", false)) return false;
    const uint32_t c0 = rdv(kCoex0), c1 = rdv(kCoex1);
    IOLog("K-cs WF PTA CKGEN_COEX_0=%08x CKGEN_COEX_1=%08x\n", c0, c1);
    if ((c0 & 0x01010101u) != 0x01010101u || (c1 & 0x101u) != 0x101u) {IOLog("K-cs WF PTA clocks not on: stop\n"); return false;}
    if (!rmw(kWfsysCpuSwRstB, 1, 0, "WF CPU reset") || !rmw(kWfSlpCtrl, 1, 0, "WF SLP_PROT_SW_EN off")) return false;
    uint32_t v;
    if (!rd(kWfsysOnTopPwrCtl, &v)) return false;
    mark("WF top power on");
    if (!wr(kWfsysOnTopPwrCtl, (v & ~(0xffff0000u | 0x80u)) | (0x5746u << 16) | 0x80u, "WFSYS_ON_TOP_PWR_CTL")) return false;
    if (!poll(kPwrStates, 1u << 30, 1u << 30, 10, 500, "wfsys reset (HRST_B)")) return false;
    // "Reading the WF side with these on hangs the bus" (0060:503)
    if (!poll(kWfSlpStatus, (1u << 31) | (1u << 29), 0, 100, 500, "conninfra-wfsys protection")) return false;
    gWfOk = true;
    mark("first read of the WF side (0x184c300c)");
    if (!poll(kSlpprotStatus, 1u << 23, 0, 100, 500, "WFDMA TX protection") ||
        !poll(kSlpprotStatus, 1u << 21, 0, 100, 500, "WFDMA RX protection")) return false;
    uint32_t ver = 0;
    const bool ok = poll(kWfTopIpVersion, 0xffffffffu, kWfIpVal, 10, 500, "wfsys version", &ver);
    mt6897_cs_stats[6] = (int32_t)ver;
    return ok;
}

bool step_rom() {   // 0060:530-562
    IOLog("K-cs ROM: bus timeouts\n");
    bool ok = rmw(kBushangcr, 0xffu, 3u, "BUSHANGCR limit") && rmw(kBushangcr, 0, (1u << 31) | (1u << 28), "BUSHANGCR en");
    ok = ok && wr(kAp2WfRemap1, 0x810f0000u, "AP2WF_REMAP_1");
    if (ok && !gDry) {   // v6 (reviewer v107c): stop before the first access through the window unless the remap took
        const uint32_t remap = rdv(kAp2WfRemap1);
        if (remap != 0x810f0000u) {IOLog("K-cs ROM: AP2WF_REMAP_1 reads %08x, not 810f0000: stop\n", remap); return false;}
    }
    // TIMEOUT_CLR (bit 9) is a pulse that may clear itself: set without read-back, cleared with read-back
    ok = ok && rmw(kDbgCtrl0, 0, 1u << 3, "DBG CKEN") && rmw(kDbgCtrl0, 0, 1u << 9, "DBG TIMEOUT_CLR", false) &&
         rmw(kDbgCtrl0, 1u << 9, 0, "DBG TIMEOUT_CLR off") && rmw(kDbgCtrl0, 0xffff0000u, 0x04f5u << 16, "DBG THRES") &&
         rmw(kDbgCtrl3, 0, 1u << 8, "DBG MASK_BUSY") && rmw(kDbgCtrl0, 0, (1u << 2) | (1u << 3) | (1u << 4), "DBG EN");
    ok = ok && rmw(kMonflgEn, 0, 1, "MONFLG_EN") && rmw(kMonflgSel, 0x1fu, 0xcu, "MONFLG_SEL mailbox");
    if (!ok) return false;
    mark("WF CPU out of reset (mask ROM runs)");
    if (!rmw(kWfsysCpuSwRstB, 0, 1, "WF CPU run")) return false;
    uint32_t out = 0;
    const bool done = poll(kMonflgOut, 0xffffffffu, kRomDone, 1000, 1000, "WF ROM", &out);
    mt6897_cs_stats[7] = (int32_t)out;
    // v2 (reviewer v107): after a timeout nothing more on the WF side is read (0060:556 reads the ROM code index there; not here)
    if (!done) {gWfOk = false; IOLog("K-cs ROM NOT done: MONFLG_OUT %08x, stop (ROM code index not read)\n", out); return false;}
    const uint32_t idx = rdv(kRomcodeIndex);
    mt6897_cs_stats[8] = (int32_t)idx;
    IOLog("K-cs ROM idle: MONFLG_OUT %08x ROM code index %08x\n", out, idx);
    return true;
}

void cs_thread(void *, wait_result_t) {
    unsigned delay = 30;
    PE_parse_boot_argn("hcs-delay", &delay, sizeof delay);
    while (now_ms() < (uint64_t)delay * 1000) IOSleep(500);
    IOLog("K-cs start mask=%#x dry=%d t=%llu ms\n", gMask, gDry, now_ms());
    step_survey();
    mt6897_cs_stats[0] = 1;
    struct Step {unsigned bit; const char *name; bool (*fn)(); bool conn;};
    const Step chain[] = {
        {0x002, "S0 init_atf_data", step_atf, false},  {0x004, "P1 core rails", step_core_rails, false},
        {0x010, "PAD conn pads", step_pads, false},    {0x020, "PD conn domain", step_pd, false},
        {0x040, "S1 polling_chipid", step_chipid, false}, {0x080, "S2 sip sequence", step_sip_rest, false},
        {0x100, "P2 rf rails", step_rf_rails, false},  {0x200, "CI conninfra", step_conninfra, true},
        {0x400, "WF wf power on", step_wf, true},      {0x800, "ROM wf rom", step_rom, true},
    };
    for (const Step &s : chain) {
        if (!(gMask & s.bit)) {IOLog("K-cs stop before %s (bit %#x not set)\n", s.name, s.bit); break;}
        if (s.conn && gDry) {IOLog("K-cs stop before %s (dry run: no CONN access)\n", s.name); break;}
        if ((s.bit == 0x004 || s.bit == 0x100) && !tb375fc_spmi_ready()) {IOLog("K-cs stop: SPMI not ready\n"); mt6897_cs_stats[1] = (int32_t)s.bit; break;}
        IOLog("K-cs step %s t=%llu ms\n", s.name, now_ms());
        const bool ok = s.fn();
        mt6897_cs_stats[0] = (int32_t)s.bit;
        IOLog("K-cs step %s %s t=%llu ms\n", s.name, ok ? "ok" : "FAILED", now_ms());
        if (!ok) {mt6897_cs_stats[1] = (int32_t)s.bit; break;}
    }
    // Release the AP's conninfra wake request (0060:561; also the error path 0060:671). Power stays on until the reboot.
    if (gWakeSet && gConnOk) rmw(kInfraWakeupWf, 1, 0, "INFRA_WAKEUP_WF release");
    // v108: hcs bit 0x1000 starts the LK-loaded firmware (Mt6897WifiFw.cpp, hwf=<mask>) after a clean ROM step, same thread
    if ((gMask & 0x1000) && !gDry && mt6897_cs_stats[0] == 0x800 && mt6897_cs_stats[1] == 0) {
        IOLog("K-cs firmware stage (hcs 0x1000)\n");
        IOLog("K-cs firmware stage %s\n", mt6897_wifi_fw_start() ? "ok" : "FAILED");
    }
    // a80211: hwlan bit 0x1 starts the persistent driver after a clean ROM step, same thread (it returns once the station is
    // attached; its own poll thread carries on). Never together with the probe above (bit 0x1000 is cleared for hwlan).
    if (gWlan && !gDry && mt6897_cs_stats[0] == 0x800 && mt6897_cs_stats[1] == 0) {
        IOLog("K-cs wlan driver (hwlan)\n");
        IOLog("K-cs wlan driver %s\n", mt6897_wifi_drv_start() ? "running" : "FAILED");
    }
    // v111: hcs bit 0x2000 runs the BT probe (Mt6897BtProbe.cpp, hbt=<mask>) on the same thread: BT-only after a clean CI step
    // (WF bit clear, S2 ran for BT), or after a clean ROM step (Wi-Fi first; the Wi-Fi firmware stage result does not matter).
    const bool btOnly = gNext == kNextBt && mt6897_cs_stats[0] == 0x200, afterWf = gNext == kNextWifi && mt6897_cs_stats[0] == 0x800;
    if ((gMask & 0x2000) && !gDry && mt6897_cs_stats[1] == 0 && (btOnly || afterWf)) {
        IOLog("K-cs bluetooth stage (hcs 0x2000, %s)\n", btOnly ? "BT-only" : "after Wi-Fi");
        IOLog("K-cs bluetooth stage %s\n", mt6897_bt_start((unsigned)gNext) ? "ok" : "FAILED");
    }
    // btk: hbtd bit 0x1 starts the persistent BT driver (Mt6897BtDrv.cpp) on this thread, same conditions as the v111 probe:
    // after the Wi-Fi driver / a clean ROM step (BT added as the second radio), or BT-only after a clean CI step. It returns
    // once its worker thread runs (about 1.5 s of bring-up). Never together with the probe (bit 0x2000 is cleared for hbtd).
    if (gBtd && !gDry && mt6897_cs_stats[1] == 0 && (btOnly || afterWf)) {
        IOLog("K-cs bluetooth driver (hbtd, %s)\n", btOnly ? "BT-only" : "after Wi-Fi");
        IOLog("K-cs bluetooth driver %s\n", mt6897_bt_drv_start((unsigned)gNext) ? "running" : "FAILED");
    }
    IOLog("K-cs result last=%#x failed=%#x pwr_con=%08x chipid=%d adie=%x ci_ver=%08x wf_ver=%08x monflg=%08x romidx=%08x "
          "clk=%d atf=%d pmicw=%d mmiow=%d timeouts=%d\n", mt6897_cs_stats[0], mt6897_cs_stats[1], mt6897_cs_stats[2],
          mt6897_cs_stats[3], mt6897_cs_stats[4], mt6897_cs_stats[5], mt6897_cs_stats[6], mt6897_cs_stats[7], mt6897_cs_stats[8],
          mt6897_cs_stats[9], mt6897_cs_stats[10], mt6897_cs_stats[11], mt6897_cs_stats[12], mt6897_cs_stats[13]);
    IOLog("K-cs done\n");
}

}  // namespace

// Called once from native_legacy_display_late_probe() (LegacyDisplayProbe.cpp), next to tb375fc_basics_probe().
extern "C" void mt6897_connsys_probe(void) {
    unsigned mask = 0, wlan = 0, btd = 0;
    PE_parse_boot_argn("hwlan", &wlan, sizeof wlan);
    PE_parse_boot_argn("hbtd", &btd, sizeof btd);
    if (wlan & 0x100) btd |= 1;   // v113: hwlan bit 0x100 = hbtd bit 1 (the boot-args are at their 1000-byte limit)
    if (!PE_parse_boot_argn("hcs", &mask, sizeof mask) || !mask) {
        if (!(wlan & 1) && !(btd & 1)) return;
        // a80211: the chain of the v110f run (hcs=0x1fff: R0 .. ROM, P1v) without the firmware probe bit;
        // btk: BT-only (hbtd without hwlan): R0 .. CI with P1v, no WF / ROM (S2 then powers the BT radio, below)
        mask = (wlan & 1) ? 0x0fff : 0x03ff;
    }
    if (wlan & 1) {
        gWlan = true;
        mask &= ~0x1000u;          // never the one-shot probe (and its teardown) together with the driver
        mt6897_wifi_drv_early();   // /chosen mac-address-wifi0 + /arm-io/wlan local-mac-address; no hardware access
    }
    if (btd & 1) {
        gBtd = true;
        mask &= ~0x2000u;          // btk: never the one-shot BT probe (and its OFF teardown) together with the driver
        mt6897_bt_drv_early();     // BD address + IOService "bluetooth" (+ the control with hbtd bit 0x10); no hardware access
    }
    gMask = mask;
    gDry = mask & 0x8000;
    if (((mask & 0x2000) || gBtd) && !(mask & 0x400)) {gRadio = kRadioBt; gNext = kNextBt;}   // v111/btk: BT-only: S2 powers BT
    IOLog("K-cs radio for S2: %llu (next %#llx)\n", (unsigned long long)gRadio, (unsigned long long)gNext);
    IOLog("K-cs probe mask=%#x\n", mask);
    thread_t thread;
    if (kernel_thread_start(cs_thread, nullptr, &thread) == KERN_SUCCESS) thread_deallocate(thread);
    else IOLog("K-cs thread start failed\n");
}
