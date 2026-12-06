// SPDX-License-Identifier: GPL-2.0-only
// HakiOS (draft, not built): MT6897 Bluetooth (BGF + BEIF) bring-up probe, polled, in-kernel.
// Called by Mt6897ConnsysProbe.cpp (hcs bit 0x2000) from its thread after the shared CONNSYS power-on: either after the Wi-Fi
// stages (Wi-Fi holds CONNSYS, BT is added as a second radio) or BT-only (BT was the radio of the S2 SIP sequence).
// Takes the BGF MCU from power-on through its mask ROM, sets up the BEIF rings in the CONNSYS EMI, takes driver own, and talks
// H:4 over the rings: WMT function on (0xFC6F), HCI Reset, Read_Local_Version_Information, Read_BD_ADDR. No IRQ (SW IRQ and
// bus-hang SPIs stay unused), no bluetoothd, no IOService. Design, sources and risks: bt-design.md (next to this file).
// All off unless boot-arg hbt=<mask> is set. Log lines start with "K-bt". The BD address is never logged.
//
// Port of buntOS-TB375FC kernel/tb375fc/patches 0086 (btmtkbeif.c, GPL-2.0-only) + 0088 (MCU stays up) + 0190 (no fw own),
// add-radio SIP order of 0057 (mtk_connsys_add_radio), cross-checked with the vendor tree
// third_party/ufs-compare/tb375fc-linux/drivers/misc/mediatek/connectivity/bt/mt66xx/include/btif/platform_mt6897.h
// (bgfsys_power_on / bgfsys_power_off) and conninfra/platform/mt6897/include/CODA/conn_cfg.h (EMI_CTL_BT = 0x18011118).
//
//   bit 0x001 R0   survey, read-only: EMI (BT version pointer, BEIF header via ml_phys_read_word), CONN host-CSR words (AO)
//   bit 0x002 ADD  connsys radio add when Wi-Fi holds CONNSYS: SIP conninfra_wakeup, a_die_cfg, status_update(1, BT),
//                  spi_master_cfg, low_power_setting (curr 0x8 -> next 0x9), conninfra_sleep. BT-only: nothing to do (ok)
//   bit 0x004 RING map the 32 KiB BEIF ring (EMI+0xBA0000, ml_io_map) and write the host header (key/version/ctrl/H2C/C2H)
//   bit 0x008 PWR  WAKEUP_BT + conninfra version, BGF CPU reset held, BGF_PWR_CTL key 0x4254 + bit 7, top isolation, BT_FUNC_EN,
//                  OFF power acks B/S, conn2bt + bt2conn sleep protection off, bus-timeout check, BGF IP version 0x02080000
//   bit 0x010 ROM  BGF MCCR / delay chain / HCLK freeze, MONFLG conn-ready, own-IRQ clears, BGF CPU out of reset,
//                  ROM-done poll (BGF SW_DBG_CTL == 0x1d1e, conninfra re-checked each poll), SW IRQ reset, wake released,
//                  ring header written again, firmware release string (read-only, inside the upper EMI MiB only)
//   bit 0x020 OWN  driver own (BGF_LPCTL CLR_FW_OWN, OWNER_SYNC == 0, 2 s), FW_OWN IRQ status clear
//   bit 0x040 IRQ  SW IRQ path, polled: WAKEUP_BT, bus timeout, SW_IRQ_STATUS sane (not 0xdeadfeed, only bits 0-3), ack, sleep;
//                  ring positions and guards checked. From here every wait polls the C2H ring (EMI) and the SW IRQ status
//   bit 0x080 WMT  WMT antenna 0x55 (warn), WMT FUNC_CTRL on 0x06 (status must be 0), UTC + blank (warn), RF_CAL result (log)
//   bit 0x100 RST  HCI_Reset (0x0c03), Command Complete status 0
//   bit 0x200 VER  HCI Read_Local_Version_Information (0x1001, logged) and Read_BD_ADDR (0x1009: only "zero"/"set" is logged)
//   bit 0x400 OFF  teardown at the end (also after a failure, once WMT on succeeded): WMT FUNC_CTRL off, rings stopped (no more
//                  doorbells), final ring dump, SW IRQ ack, wake released. BGF and its MCU stay powered (0088)
//   bit 0x800 PDN  BGF power off (port of btmtkbeif_mcu_power_off) - BT-only runs ONLY; refused while Wi-Fi holds CONNSYS (0088).
//                  Not part of ALL
//   bit 0x8000 DRY every write / SIP is logged as "would"; R0 / ADD / RING run, the chain stops before PWR (no BGF access)
//   bit 0x10000 ALL convenience: sets 0x7ff (R0..OFF). hbt=0x10000 = hbt=2047; hbt=0x18000 = dry run of everything dry can do
// A chain step runs only if its bit is set and every earlier chain step (ADD, RING, PWR, ROM, OWN, IRQ, WMT, RST, VER) is also
// set and succeeded; R0 runs first if set. OFF / PDN run at the end as described.
//
// Guards: CONN (0x18000000..0x18080000) only because the caller proved conninfra on (hcs CI step) in this boot; BGF
// (0x18800000..0x18821000) only after the power acks, both sleep protections and a clean bus-timeout word, and never again
// after a ROM timeout or a bus timeout. Every poll is bounded; the whole probe has a 60 s deadline. A bus hang is caught only
// by the kernel's own 300 s reboot (and the TOPRGU watchdog): every step that can hang logs "K-bt mark about to ..." first.
// Mappings: one 32 KiB ml_io_map of the ring + at most 12 register pages (48 KiB), hard budget 80 KiB (io_submap is 8 MiB and
// never freed). The BT version pointer/string and the R0 header are read with ml_phys_read_word (no io_submap use).
#include <IOKit/IOLib.h>
#include <kern/clock.h>
#include <mach/vm_types.h>
#include <pexpert/pexpert.h>

extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern "C" unsigned int ml_phys_read_word(vm_offset_t paddr);   // as Tb375fcBasicsDiag.cpp: aligned words only

// [0] last step bit, [1] failed step bit, [2] BGF IP version, [3] BGF SW_DBG_CTL at the end of the ROM poll, [4] ROM polls,
// [5] BGF_LPCTL after own, [6] WMT function-on status, [7] WMT calibration status, [8] HCI_Reset status, [9] HCI version<<16 |
// HCI revision, [10] LMP version<<16 | LMP subversion, [11] manufacturer, [12] BD_ADDR 1 set / 0 zero / -1 not read,
// [13] polls timed out, [14] bytes to chip, [15] bytes from chip
extern "C" {volatile int32_t mt6897_bt_stats[16];}

namespace {

// ---- registers (0086 "conn" window 0x18000000+0x80000, "bgf" window 0x18800000+0x21000; 0085 binding example) -------------
constexpr vm_offset_t kConn = 0x18000000, kConnEnd = 0x18080000, kBgf = 0x18800000, kBgfEnd = 0x18821000;
constexpr vm_offset_t kRguBgfPwrCtl = kConn + 0x00020, kRguBgfCpuSwRst = kConn + 0x00124, kRguSemaM1SwRst = kConn + 0x0015c;
constexpr vm_offset_t kRguBgfOffPwrAck = kConn + 0x00424;
constexpr vm_offset_t kCfgBtPwrctlcr0 = kConn + 0x01208, kCfgPwrctrl1 = kConn + 0x01210;
constexpr vm_offset_t kCfgConn2BtSlp = kConn + 0x01450, kCfgBt2ConnSlp = kConn + 0x01460;   // status = ctl + 4
constexpr vm_offset_t kWtSlpTopCk2 = kConn + 0x03128;
constexpr vm_offset_t kCfgVersion = kConn + 0x11000, kCfgEmiCtlBt = kConn + 0x11118;
constexpr vm_offset_t kBgfDbgData = kConn + 0x23a00, kBgfDbgSel = kConn + 0x23a04;
constexpr vm_offset_t kCcif4Bgf2ApAck = kConn + 0x3e014;
constexpr vm_offset_t kBgfMcuCirq = kConn + 0x3f00c, kBgfSwIrqStatus = kConn + 0x3f010, kBgfSwIrqReset = kConn + 0x3f014;
constexpr vm_offset_t kCsrBgfLpctl = kConn + 0x60030, kCsrBgfIrqStat = kConn + 0x60034, kCsrBgfIrqStat2 = kConn + 0x6003c;
constexpr vm_offset_t kCsrWakeupBt = kConn + 0x601a8, kCsrMcuPc = kConn + 0x6022c, kCsrBusTimeout = kConn + 0x60268;
constexpr vm_offset_t kCsrPwrStates = kConn + 0x60a10, kCsrMonflgOnOut = kConn + 0x60c00, kCsrMonflgDbgSel = kConn + 0x60c04;
constexpr vm_offset_t kSemaM1RelFirst = kConn + 0x71200, kSemaM1RelLast = kConn + 0x71260;
constexpr vm_offset_t kBgfMccr = kBgf + 0x00100, kBgfMccrSet = kBgf + 0x00104, kBgfMcuSwDbgCtl = kBgf + 0x0016c;
constexpr vm_offset_t kBgfIpVersion = kBgf + 0x12000, kBgfHclkFrzWin = kBgf + 0x12100, kBgfMcusysDlyChain = kBgf + 0x20284;

constexpr uint32_t kPwrKey = 0x42540000u, kPwrKeyMask = 0xffff0000u, kPwrEn = 1u << 7;
constexpr uint32_t kAckB = 1u << 24, kAckS = 1u << 0, kFuncEn = 1u << 0, kCfgRdy = 1u << 16;
constexpr uint32_t kSlpTxEn = 1u << 0, kSlpRxEn = 1u << 4, kSlpTxAck = 1u << 23, kSlpRxAck = 1u << 22;
constexpr uint32_t kIsoMask = 3u << 18, kIsoVal = 1u << 18, kConnRdy = 1u << 15, kDbgSelKeep = 0xffc00000u, kDbgSelBgfOn = 0x300001u;
constexpr uint32_t kClrFwOwn = 1u << 1, kOwnerSync = 1u << 2, kIrqFwOwn = 1u << 0;
constexpr uint32_t kSwIrqFwLog = 1u << 0, kSwIrqSubsys = 1u << 1, kSwIrqChip = 1u << 2, kSwIrqFw2Ap = 1u << 3, kSwIrqAll = 0xfu;
constexpr uint32_t kSwIrqBusDead = 0xdeadfeedu, kMcuCirqWake = 3u, kMcuPcSel = 0xc0010d2au;
constexpr uint32_t kConnIpVal = 0x02050400u, kBgfIpVal = 0x02080000u, kRomDone = 0x1d1eu;
constexpr uint32_t kBusTimeoutOk = 0x87000000u, kBusTimeoutOkMask = 0xff000000u;

// ---- EMI (0086: window = the last MiB of the 13 MiB CONNSYS region at 0x8cc00000, survey §3.1) -----------------------------
constexpr vm_offset_t kEmi = 0x8cc00000, kEmiWinOfs = 0xb00000, kEmiWinSize = 0x100000, kFwVerPtrOfs = 0xb48024;
constexpr uint32_t kFwVerLen = 128;
constexpr vm_offset_t kRingPa = kEmi + 0xba0000;
constexpr uint32_t kRingSize = 0x8000;
// BEIF layout (0086): all of it is the host's to set up; the firmware only writes its two positions in FW_CTRL
constexpr uint32_t kBeifKey = 0x55665566u, kBeifGuard = 0xdeadbeefu;
constexpr uint32_t kHdrKey = 0, kHdrVersion = 4, kHdrHostCtrl = 8, kHdrFwCtrl = 12, kHdrH2c = 16, kHdrH2cSize = 20, kHdrC2h = 24,
                   kHdrC2hSize = 28, kHdrLen = 32;
constexpr uint32_t kCtrlTxPush = 0, kCtrlRxPop = 4, kCtrlGuard = 28, kCtrlLen = 32, kGuardLen = 32;
constexpr uint32_t kHostCtrl = kHdrLen, kFwCtrl = kHostCtrl + kCtrlLen, kH2c = kFwCtrl + kCtrlLen;
constexpr uint32_t kBufSize = (kRingSize - kH2c - 2 * kGuardLen) / 2;   // 16304
constexpr uint32_t kH2cGuard = kH2c + kBufSize, kC2h = kH2cGuard + kGuardLen, kC2hGuard = kC2h + kBufSize;
static_assert(kC2hGuard + kGuardLen == kRingSize, "BEIF layout");

// ---- SIP (0057) --------------------------------------------------------------------------------------------------------
constexpr uint64_t kSipConnsys = 0xC2000534ULL;
enum : uint64_t {kOpSpiMaster = 12, kOpAdie = 13, kOpLowPower = 17, kOpConninfraWakeup = 18, kOpConninfraSleep = 19,
                 kOpStatusUpdate = 24};
constexpr uint64_t kRadioBt = 0, kRadioBitBt = 1u << 0, kRadioBitWifi = 1u << 3;

// ---- WMT / HCI (btmtk.h, 0086) ------------------------------------------------------------------------------------------
constexpr uint8_t kH4Cmd = 1, kH4Acl = 2, kH4Sco = 3, kH4Evt = 4, kH4Iso = 5;
constexpr uint16_t kOpWmt = 0xfc6f, kOpReset = 0x0c03, kOpReadLocalVer = 0x1001, kOpReadBdAddr = 0x1009;
constexpr uint8_t kEvCmdComplete = 0x0e, kEvCmdStatus = 0x0f, kEvHwError = 0x10, kEvWmt = 0xe4;
constexpr uint8_t kWmtDirHost = 1, kWmtDirChip = 2, kWmtFuncCtrl = 0x06, kWmtRfCal = 0x14, kWmtAnt = 0x55, kWmtMisc = 0xf0;

// ---- state -------------------------------------------------------------------------------------------------------------
unsigned gMask, gRadios;
bool gDry, gConnOk, gBgfOk, gWake, gDead, gRingUp, gRunning, gFuncOn, gQuiet;
uint64_t gDeadline;
volatile uint8_t *gRing;
struct Page {vm_offset_t pa; volatile uint8_t *va;};
Page gPages[12];
unsigned gNPages, gMapped;
constexpr unsigned kMapBudget = 80 * 1024;
uint32_t gTxPush, gRxPop;   // host-side positions (H2C push, C2H pop)

uint64_t now_ms() {uint64_t ns = 0; absolutetime_to_nanoseconds(mach_absolute_time(), &ns); return ns / 1000000ull;}
void bump(unsigned i) {mt6897_bt_stats[i] = mt6897_bt_stats[i] + 1;}
void mark(const char *what) {IOLog("K-bt mark about to %s\n", what); IOSleep(10);}   // last line before a step that can hang
bool late() {
    if (now_ms() <= gDeadline) return false;
    IOLog("K-bt probe deadline (60 s) passed: stop\n");
    gDead = true;
    return true;
}

// ---- MMIO with the CONN / BGF guard ---------------------------------------------------------------------------------------
bool allowed(vm_offset_t pa) {
    if (pa & 3) return false;
    if (pa >= kConn && pa < kConnEnd) return gConnOk;
    if (pa >= kBgf && pa < kBgfEnd) return gBgfOk;
    return false;   // nothing else: the ring is mapped separately, the version is read with ml_phys_read_word
}
volatile uint32_t *reg(vm_offset_t pa) {
    if (!allowed(pa)) {IOLog("K-bt REFUSED access %08lx (conn %d bgf %d)\n", (unsigned long)pa, gConnOk, gBgfOk); return nullptr;}
    const vm_offset_t page = pa & ~(vm_offset_t)0xfff;
    for (unsigned i = 0; i < gNPages; i++)
        if (gPages[i].pa == page) return (volatile uint32_t *)(gPages[i].va + (pa & 0xfff));
    if (gNPages == sizeof gPages / sizeof gPages[0] || gMapped + 0x1000 > kMapBudget) {
        IOLog("K-bt map budget exhausted at %08lx (%u pages, %u bytes)\n", (unsigned long)pa, gNPages, gMapped);
        return nullptr;
    }
    volatile uint8_t *va = (volatile uint8_t *)ml_io_map(page, 0x1000);   // mapping does not touch the bus
    if (!va) {IOLog("K-bt map %08lx failed\n", (unsigned long)page); return nullptr;}
    gPages[gNPages++] = {page, va};
    gMapped += 0x1000;
    return (volatile uint32_t *)(va + (pa & 0xfff));
}
bool rd(vm_offset_t pa, uint32_t *out) {
    volatile uint32_t *p = reg(pa);
    if (!p) return false;
    *out = *p;
    return true;
}
uint32_t rdv(vm_offset_t pa) {uint32_t v = 0xdeadbeef; rd(pa, &v); return v;}
// One 32-bit write. readback=false for write-only, pulse and W1C registers.
bool wr(vm_offset_t pa, uint32_t v, const char *what, bool readback = true) {
    volatile uint32_t *p = reg(pa);
    if (!p) return false;
    if (gDry) {IOLog("K-bt would write %s %08lx = %08x\n", what, (unsigned long)pa, v); return true;}
    *p = v;
    __asm__ volatile("dsb sy" ::: "memory");
    if (gQuiet) return true;
    if (readback) IOLog("K-bt w %s %08lx = %08x (reads %08x)\n", what, (unsigned long)pa, v, *p);
    else IOLog("K-bt w %s %08lx = %08x\n", what, (unsigned long)pa, v);
    return true;
}
// Read-modify-write; unless verify=false the bits in clr | set must read back as set (others are not compared).
bool rmw(vm_offset_t pa, uint32_t clr, uint32_t set, const char *what, bool verify = true) {
    uint32_t v;
    if (!rd(pa, &v)) return false;
    if (!wr(pa, (v & ~clr) | set, what, verify)) return false;
    if (gDry || !verify) return true;
    uint32_t rb;
    if (!rd(pa, &rb)) return false;
    if ((rb & (clr | set)) != set) {
        IOLog("K-bt MISMATCH %s %08lx: reads %08x, bits %08x should be %08x\n", what, (unsigned long)pa, rb, clr | set, set);
        return false;
    }
    return true;
}
// (value & mask) == want, at most tries+1 reads, us between them (IOSleep from 1 ms up).
bool poll(vm_offset_t pa, uint32_t mask, uint32_t want, unsigned tries, unsigned us, const char *what, uint32_t *last = nullptr) {
    uint32_t v = 0;
    const uint64_t t0 = now_ms();
    for (unsigned i = 0;; i++) {
        if (!rd(pa, &v)) return false;
        if ((v & mask) == want) {
            if (!gQuiet) IOLog("K-bt poll %s ok: %08lx = %08x after %u tries %llu ms\n", what, (unsigned long)pa, v, i, now_ms() - t0);
            if (last) *last = v;
            return true;
        }
        if (i >= tries) break;
        if (us >= 1000) IOSleep(us / 1000); else IODelay(us);
    }
    bump(13);
    IOLog("K-bt poll %s TIMEOUT: %08lx = %08x, want %08x in %08x (%llu ms)\n", what, (unsigned long)pa, v, want, mask, now_ms() - t0);
    if (last) *last = v;
    return false;
}

// ---- SIP (Mt6897ConnsysProbe.cpp sip(), same register contract) -----------------------------------------------------------
int32_t sip(const char *name, uint64_t op, uint64_t a2, uint64_t a3) {
    if (gDry) {IOLog("K-bt would SIP %s(op %llu, %llu, %llu)\n", name, op, a2, a3); return 0;}
    IOLog("K-bt SIP %s(op %llu, %llu, %llu)\n", name, op, a2, a3);
    const uint64_t t0 = now_ms();
    register uint64_t x0 __asm__("x0") = kSipConnsys;
    register uint64_t x1 __asm__("x1") = op;
    register uint64_t x2 __asm__("x2") = a2, x3 __asm__("x3") = a3;
    register uint64_t x4 __asm__("x4") = 0, x5 __asm__("x5") = 0, x6 __asm__("x6") = 0, x7 __asm__("x7") = 0;
    __asm__ volatile("smc #0" : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3), "+r"(x4), "+r"(x5), "+r"(x6), "+r"(x7) : :
                     "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x16", "x17", "memory");
    IOLog("K-bt SIP %s returned %d a1=%llx (%llu ms)\n", name, (int32_t)x0, (unsigned long long)x1, now_ms() - t0);
    return (int32_t)x0;
}

// ---- conninfra wake / bus timeout (0086 btmtkbeif_conn_wake / _sleep / _bus_timed_out) --------------------------------------
void conn_sleep() {
    if (!gWake) return;
    rmw(kCsrWakeupBt, 1, 0, "WAKEUP_BT release", false);
    gWake = false;
}
bool conn_wake() {
    if (!rmw(kCsrWakeupBt, 0, 1, "WAKEUP_BT", false)) return false;
    gWake = true;
    if (gDry) return true;
    IODelay(250);   // "before this it can look ready when it is not"
    if (!poll(kCfgVersion, ~0u, kConnIpVal, 10, 1000, "conninfra version") ||
        !poll(kCfgPwrctrl1, kCfgRdy, kCfgRdy, 10, 500, "conninfra ready")) {conn_sleep(); return false;}
    return true;
}
// Host-CSR always-on word: 0 or top byte 0x87 = no bus timeout seen on the BGF path
bool bus_timed_out() {
    uint32_t v;
    if (!rd(kCsrBusTimeout, &v)) return true;
    if (!v || (v & kBusTimeoutOkMask) == kBusTimeoutOk) return false;
    IOLog("K-bt BGF bus timeout word %08x: no more BGF-side access\n", v);
    gBgfOk = false;
    return true;
}

// ---- BEIF ring (device memory: only aligned 32-bit words and single bytes are accessed) ------------------------------------
uint32_t ring_r32(uint32_t off) {return *(volatile uint32_t *)(gRing + off);}
void ring_w32(uint32_t off, uint32_t v) {*(volatile uint32_t *)(gRing + off) = v;}
void ring_reset(const char *why) {   // 0086 btmtkbeif_ring_reset
    if (gDry) {IOLog("K-bt would write the BEIF header (%s): key %08x, H2C %u+%u, C2H %u+%u\n", why, kBeifKey, kH2c, kBufSize, kC2h, kBufSize); return;}
    ring_w32(kHdrKey, kBeifKey);      ring_w32(kHdrVersion, 0);
    ring_w32(kHdrHostCtrl, kHostCtrl); ring_w32(kHdrFwCtrl, kFwCtrl);
    ring_w32(kHdrH2c, kH2c);          ring_w32(kHdrH2cSize, kBufSize);
    ring_w32(kHdrC2h, kC2h);          ring_w32(kHdrC2hSize, kBufSize);
    const uint32_t ctrls[2] = {kHostCtrl, kFwCtrl};   // no <initializer_list> in the kernel build
    for (uint32_t c : ctrls) {
        ring_w32(c + kCtrlTxPush, 0); ring_w32(c + kCtrlRxPop, 0);
        for (uint32_t i = 8; i < kCtrlGuard; i += 4) ring_w32(c + i, 0);
        ring_w32(c + kCtrlGuard, kBeifGuard);
    }
    for (uint32_t i = 0; i < kBufSize; i += 4) {ring_w32(kH2c + i, 0); ring_w32(kC2h + i, 0);}
    for (uint32_t i = 0; i < kGuardLen; i += 4) {ring_w32(kH2cGuard + i, kBeifGuard); ring_w32(kC2hGuard + i, kBeifGuard);}
    __asm__ volatile("dsb sy" ::: "memory");
    gTxPush = gRxPop = 0;
    IOLog("K-bt BEIF header written (%s): key %08x ver %u host %u fw %u H2C %u+%u C2H %u+%u\n", why, ring_r32(kHdrKey),
          ring_r32(kHdrVersion), ring_r32(kHdrHostCtrl), ring_r32(kHdrFwCtrl), ring_r32(kHdrH2c), ring_r32(kHdrH2cSize),
          ring_r32(kHdrC2h), ring_r32(kHdrC2hSize));
}
bool ring_check(const char *why) {   // header + guards intact, positions in range
    if (gDry) return true;
    const uint32_t key = ring_r32(kHdrKey), g0 = ring_r32(kH2cGuard), g1 = ring_r32(kC2hGuard);
    const uint32_t fwPop = ring_r32(kFwCtrl + kCtrlRxPop), fwPush = ring_r32(kFwCtrl + kCtrlTxPush);
    IOLog("K-bt BEIF %s: key %08x guards %08x %08x, to chip %u/%u, from chip %u/%u\n", why, key, g0, g1, gTxPush, fwPop, fwPush, gRxPop);
    if (key != kBeifKey || g0 != kBeifGuard || g1 != kBeifGuard || fwPop >= kBufSize || fwPush >= kBufSize) {
        IOLog("K-bt BEIF %s: header, guard or position wrong\n", why);
        return false;
    }
    return true;
}
// The firmware release string (0086 btmtkbeif_log_fw_version): read-only, never outside the upper EMI MiB. 0086 takes the
// pointer as an offset from the EMI base; our earlier reads (v104) gave 0x9218, so the offset from the window start
// (0xb00000 + ptr) is tried as a second candidate. Only printable text is logged.
void log_fw_version(const char *when) {
    const uint32_t ptr = ml_phys_read_word(kEmi + kFwVerPtrOfs);
    IOLog("K-bt BT version pointer (%s) EMI+%06x = %08x\n", when, (unsigned)kFwVerPtrOfs, ptr);
    const uint32_t cands[2] = {ptr, (uint32_t)kEmiWinOfs + ptr};
    for (unsigned c = 0; c < 2; c++) {
        const uint32_t ofs = cands[c];
        if (c == 1 && ptr >= kEmiWinSize) break;
        if (ofs < kEmiWinOfs || ofs > kEmiWinOfs + kEmiWinSize - kFwVerLen) {
            IOLog("K-bt   candidate %u EMI+%06x outside the window, not read\n", c, ofs);
            continue;
        }
        char s[kFwVerLen + 4] = {};
        const uint32_t base = ofs & ~3u, skip = ofs & 3u;
        for (uint32_t i = 0; i < kFwVerLen; i += 4) {
            const uint32_t w = ml_phys_read_word(kEmi + base + i);
            for (unsigned b = 0; b < 4; b++) s[i + b] = (char)(w >> (8 * b));
        }
        char *t = s + skip;
        t[kFwVerLen - 1 - skip] = 0;
        unsigned n = 0;
        while (t[n] >= 0x20 && t[n] <= 0x7e) n++;
        t[n] = 0;
        if (n >= 8) IOLog("K-bt   candidate %u EMI+%06x: \"%s\"\n", c, ofs, t);
        else IOLog("K-bt   candidate %u EMI+%06x: no text (%u printable)\n", c, ofs, n);
    }
}

// ---- H:4 stream from the chip (C2H) ---------------------------------------------------------------------------------------
struct Want {uint8_t kind; uint16_t opcode; uint8_t wmtOp; bool got; uint8_t status; uint8_t len; uint8_t data[64];};
Want gWant;   // kind 0 none, 1 HCI command (Command Complete / failing Command Status), 2 WMT event
uint8_t gAsm[1100], gAsmType;
uint32_t gAsmLen, gAsmNeed;
bool gAsmHdr;
unsigned gUnsolicited;

void fatal(const char *why) {
    if (gDead) return;
    gDead = true;
    IOLog("K-bt FATAL: %s\n", why);
}
void wipe(volatile uint8_t *p, unsigned n) {for (unsigned i = 0; i < n; i++) p[i] = 0;}
void packet_done() {
    const uint8_t type = gAsmType;
    const uint32_t len = gAsmLen < sizeof gAsm ? gAsmLen : (uint32_t)sizeof gAsm;
    if (type != kH4Evt) {IOLog("K-bt from chip: H4 type %u, %u bytes (ignored)\n", type, gAsmLen); return;}
    const uint8_t code = gAsm[0], plen = gAsm[1];
    const uint8_t *p = gAsm + 2;
    Want &w = gWant;
    if (code == kEvWmt && plen >= 5 && w.kind == 2 && p[0] == kWmtDirChip && p[1] == w.wmtOp) {
        // btmtk_hci_wmt_evt: dir, op, dlen (le16, counts the flag byte), flag = status, then data
        w.status = p[4];
        w.len = (uint8_t)((plen - 5) < sizeof w.data ? plen - 5 : sizeof w.data);
        for (unsigned i = 0; i < w.len; i++) w.data[i] = p[5 + i];
        w.got = true;
        return;
    }
    if (code == kEvCmdComplete && plen >= 4 && w.kind == 1 && (uint16_t)(p[1] | p[2] << 8) == w.opcode) {
        w.status = p[3];
        w.len = (uint8_t)((plen - 4) < sizeof w.data ? plen - 4 : sizeof w.data);
        for (unsigned i = 0; i < w.len; i++) w.data[i] = p[4 + i];
        w.got = true;
        return;
    }
    if (code == kEvCmdStatus && plen >= 4 && (uint16_t)(p[2] | p[3] << 8) == (w.kind == 2 ? kOpWmt : w.opcode) && w.kind) {
        IOLog("K-bt Command Status %02x for %04x\n", p[0], (unsigned)(p[2] | p[3] << 8));
        if (p[0]) {w.status = p[0]; w.len = 0; w.got = true;}   // a failing status is the answer; 0 = keep waiting
        return;
    }
    if (code == kEvHwError) {IOLog("K-bt Hardware Error event, code %02x\n", plen ? p[0] : 0xff); fatal("chip reported a hardware error"); return;}
    // Never the content: a stray event may carry addresses (e.g. an inquiry result)
    if (++gUnsolicited <= 16) IOLog("K-bt unsolicited event %02x, %u bytes\n", code, plen);
    (void)len;
}
uint32_t hdr_len(uint8_t t) {return t == kH4Evt ? 2 : t == kH4Sco ? 3 : 4;}
uint32_t body_len(uint8_t t, const uint8_t *h) {
    if (t == kH4Evt) return h[1];
    if (t == kH4Sco) return h[2];
    if (t == kH4Iso) return (uint32_t)(h[2] | h[3] << 8) & 0x3fff;
    return (uint32_t)(h[2] | h[3] << 8);   // ACL
}
void asm_byte(uint8_t b) {
    if (!gAsmType) {
        if (b < kH4Acl || b > kH4Iso) {IOLog("K-bt from chip: H4 type byte %02x\n", b); fatal("BEIF: the stream from the chip is broken"); return;}
        gAsmType = b; gAsmLen = 0; gAsmNeed = hdr_len(b); gAsmHdr = false;
        return;
    }
    if (gAsmLen < sizeof gAsm) gAsm[gAsmLen] = b;
    gAsmLen++;
    if (gAsmLen < gAsmNeed) return;
    if (!gAsmHdr) {
        gAsmHdr = true;
        gAsmNeed += body_len(gAsmType, gAsm);
        if (gAsmNeed > gAsmLen) return;
    }
    packet_done();
    gAsmType = 0;
}
// Empty the C2H ring (0086 btmtkbeif_rx). Its position is the firmware's to get wrong: checked before use.
void rx_drain() {
    uint32_t budget = 2 * kBufSize;
    while (budget && !gDead) {
        const uint32_t push = ring_r32(kFwCtrl + kCtrlTxPush);
        if (push >= kBufSize) {IOLog("K-bt BEIF from-chip position %u\n", push); fatal("BEIF: the firmware has lost its place"); return;}
        if (push == gRxPop) return;
        const uint32_t n = push > gRxPop ? push - gRxPop : kBufSize - gRxPop;
        for (uint32_t i = 0; i < n && !gDead; i++) asm_byte(gRing[kC2h + gRxPop + i]);
        mt6897_bt_stats[15] = mt6897_bt_stats[15] + (int32_t)n;
        budget = budget > n ? budget - n : 0;
        gRxPop = (gRxPop + n) % kBufSize;
        ring_w32(kHostCtrl + kCtrlRxPop, gRxPop);
        __asm__ volatile("dsb sy" ::: "memory");
    }
}
// SW IRQ status, polled (0086 btmtkbeif_sw_irq without the GIC): wake, bus timeout, status sane, ack, sleep.
bool sw_irq_check(bool verbose) {
    const bool q = gQuiet;
    gQuiet = !verbose;
    bool ok = conn_wake();
    if (!ok) fatal("BGF: can't wake conninfra");   // v111b (reviewer C1): as 0086 btmtkbeif_sw_irq; stops all further doorbells
    uint32_t st = 0;
    if (ok && bus_timed_out()) {fatal("BGF: bus timeout"); ok = false;}
    if (ok && !rd(kBgfSwIrqStatus, &st)) ok = false;
    if (ok && (st == kSwIrqBusDead || (st & ~kSwIrqAll))) {IOLog("K-bt SW IRQ status %08x\n", st); fatal("BGF: the bus has gone away"); ok = false;}
    if (ok && st) {
        wr(kBgfSwIrqReset, st & kSwIrqAll, "SW_IRQ_RESET", false);   // 0086 sets the bits read (conn_set); W1 here
        (void)rdv(kBgfSwIrqStatus);
    }
    conn_sleep();
    gQuiet = q;
    if (verbose || (st & ~kSwIrqFw2Ap)) IOLog("K-bt SW IRQ status %08x\n", st);
    if (ok && (st & (kSwIrqSubsys | kSwIrqChip))) {
        IOLog("K-bt MCU pc %08x\n", rdv(kCsrMcuPc));
        fatal(st & kSwIrqSubsys ? "BGF: firmware assert" : "BGF: the firmware asks for a whole connsys reset");
        ok = false;
    }
    return ok;
}
// Wait for gWant, polling the ring every 1 ms and the SW IRQ status every 20 ms.
bool wait_answer(unsigned ms, const char *what) {
    const uint64_t t0 = now_ms();
    uint64_t lastIrq = t0;
    while (!gDead) {
        rx_drain();
        if (gWant.got) {IOLog("K-bt %s answered after %llu ms: status %u, %u bytes\n", what, now_ms() - t0, gWant.status, gWant.len); return true;}
        if (now_ms() - lastIrq >= 20) {lastIrq = now_ms(); if (!sw_irq_check(false)) break;}
        if (now_ms() - t0 >= ms || late()) {
            bump(13);
            IOLog("K-bt %s timed out (%u ms)\n", what, ms);
            ring_check("after timeout");
            IOLog("K-bt MCU pc %08x LPCTL %08x\n", rdv(kCsrMcuPc), rdv(kCsrBgfLpctl));
            return false;
        }
        IOSleep(1);
    }
    return false;
}
// Write one whole H:4 frame into the H2C ring and ring the doorbell (0086 btmtkbeif_ring_write). The firmware does not say
// when it has made room: a full ring is polled for 1 s at most.
bool tx_frame(const uint8_t *data, uint32_t len) {
    if (!gRunning || gDead || late()) return false;
    if (len >= kBufSize) return false;
    const uint64_t t0 = now_ms();
    for (;;) {
        const uint32_t pop = ring_r32(kFwCtrl + kCtrlRxPop);
        if (pop >= kBufSize) {IOLog("K-bt BEIF to-chip position %u\n", pop); fatal("BEIF: the firmware has lost its place"); return false;}
        if ((pop + kBufSize - gTxPush - 1) % kBufSize >= len) break;
        if (now_ms() - t0 > 1000) {ring_check("full"); fatal("BEIF: the firmware does not read"); return false;}
        IOSleep(1);
    }
    for (uint32_t i = 0; i < len; i++) gRing[kH2c + (gTxPush + i) % kBufSize] = data[i];
    __asm__ volatile("dsb sy" ::: "memory");   // data before the position
    gTxPush = (gTxPush + len) % kBufSize;
    ring_w32(kHostCtrl + kCtrlTxPush, gTxPush);
    (void)ring_r32(kHostCtrl + kCtrlTxPush);   // "the read sees it through"
    __asm__ volatile("dsb sy" ::: "memory");
    const bool q = gQuiet; gQuiet = true;
    const bool ok = wr(kBgfMcuCirq, kMcuCirqWake, "BGF_MCUCIRQ doorbell", false);   // 0086: no conninfra wake around it
    gQuiet = q;
    mt6897_bt_stats[14] = mt6897_bt_stats[14] + (int32_t)len;
    return ok;
}
bool hci_cmd(uint16_t op, const uint8_t *par, uint8_t plen, unsigned ms, const char *what) {
    uint8_t f[4 + 255];
    f[0] = kH4Cmd; f[1] = (uint8_t)op; f[2] = (uint8_t)(op >> 8); f[3] = plen;
    for (unsigned i = 0; i < plen; i++) f[4 + i] = par[i];
    gWant = {}; gWant.kind = 1; gWant.opcode = op;
    IOLog("K-bt HCI %s (%04x, %u bytes)\n", what, op, plen);
    if (!tx_frame(f, 4u + plen)) return false;
    return wait_answer(ms, what);
}
// WMT command inside HCI 0xFC6F: dir 1, op, dlen = data + 1 (le16), flag, data; answered by event 0xE4 alone (0086).
bool wmt(uint8_t op, uint8_t flag, const uint8_t *data, uint8_t dlen, unsigned ms, const char *what) {
    uint8_t p[5 + 64];
    if (dlen > 64) return false;
    p[0] = kWmtDirHost; p[1] = op; p[2] = (uint8_t)(dlen + 1); p[3] = 0; p[4] = flag;
    for (unsigned i = 0; i < dlen; i++) p[5 + i] = data[i];
    uint8_t f[4 + sizeof p];
    f[0] = kH4Cmd; f[1] = (uint8_t)kOpWmt; f[2] = (uint8_t)(kOpWmt >> 8); f[3] = (uint8_t)(5 + dlen);
    for (unsigned i = 0; i < 5u + dlen; i++) f[4 + i] = p[i];
    gWant = {}; gWant.kind = 2; gWant.wmtOp = op;
    IOLog("K-bt WMT %s (op %#x flag %u, %u bytes)\n", what, op, flag, dlen);
    if (!tx_frame(f, 4u + 5u + dlen)) return false;
    return wait_answer(ms, what);
}

// ---- steps -----------------------------------------------------------------------------------------------------------------
bool step_survey() {
    IOLog("K-bt R0 radios %#x (Wi-Fi %s CONNSYS)\n", gRadios, (gRadios & kRadioBitWifi) ? "holds" : "does not hold");
    log_fw_version("before power-on");
    uint32_t h[8];
    for (unsigned i = 0; i < 8; i++) h[i] = ml_phys_read_word(kRingPa + 4 * i);
    IOLog("K-bt R0 BEIF header now: key %08x ver %08x host %u fw %u H2C %u+%u C2H %u+%u\n", h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);
    // always-on host-CSR words only (0x18060000 page); RGU / CFG words are logged by PWR after the wake
    IOLog("K-bt R0 WAKEUP_BT %08x PWR_STATES %08x BGF_LPCTL %08x BUS_TIMEOUT %08x MONFLG_ON_OUT %08x MCU_PC %08x\n",
          rdv(kCsrWakeupBt), rdv(kCsrPwrStates), rdv(kCsrBgfLpctl), rdv(kCsrBusTimeout), rdv(kCsrMonflgOnOut), rdv(kCsrMcuPc));
    return true;
}

// 0057 mtk_connsys_add_radio(curr, next, BT). Stricter than buntOS: a non-zero a0 stops (after conninfra_sleep).
bool step_add() {
    if (!(gRadios & kRadioBitWifi)) {IOLog("K-bt ADD: BT was the radio of the connsys S2 sequence (radios %#x): nothing to add\n", gRadios); return true;}
    const uint64_t curr = gRadios, next = gRadios | kRadioBitBt;
    mark("SIP conninfra_wakeup (add BT next to Wi-Fi)");
    if (sip("conninfra_wakeup", kOpConninfraWakeup, 0, 0)) {IOLog("K-bt ADD: conninfra_wakeup failed, stop\n"); return false;}
    struct Op {const char *name; uint64_t op, a2, a3;};
    const Op ops[] = {{"a_die_cfg", kOpAdie, curr, next}, {"subsys_status_update", kOpStatusUpdate, 1, kRadioBt},
                      {"spi_master_cfg", kOpSpiMaster, curr, next}, {"low_power_setting", kOpLowPower, curr, next}};
    bool ok = true;
    for (const Op &o : ops) if (ok && sip(o.name, o.op, o.a2, o.a3)) {IOLog("K-bt ADD: %s failed\n", o.name); ok = false;}
    if (sip("conninfra_sleep", kOpConninfraSleep, 0, 0)) {IOLog("K-bt ADD: conninfra_sleep failed\n"); ok = false;}
    if (ok) gRadios = (unsigned)next;
    return ok;
}

bool step_ring() {
    if (!gRing) {
        if (gMapped + kRingSize > kMapBudget) {IOLog("K-bt RING: map budget\n"); return false;}
        gRing = (volatile uint8_t *)ml_io_map(kRingPa, kRingSize);   // Device memory, as the vendor's ioremap
        if (!gRing) {IOLog("K-bt RING: ml_io_map %08lx+%#x failed\n", (unsigned long)kRingPa, kRingSize); return false;}
        gMapped += kRingSize;
    }
    ring_reset("before the MCU starts");   // 0086: "the MCU has never run without it"
    gRingUp = true;
    return ring_check("after reset");
}

bool slp_release(const char *name, vm_offset_t ctl) {   // 0086 btmtkbeif_slp_prot_release: receive side first
    IOLog("K-bt PWR %s sleep protection off\n", name);
    return rmw(ctl, kSlpRxEn, 0, "SLP RX_EN off") && poll(ctl + 4, kSlpRxAck, 0, 100, 500, "receive sleep protection") &&
           rmw(ctl, kSlpTxEn, 0, "SLP TX_EN off") && poll(ctl + 4, kSlpTxAck, 0, 100, 500, "transmit sleep protection");
}

bool step_pwr() {   // 0086 btmtkbeif_mcu_power_on up to the BGF version; vendor bgfsys_power_on
    mark("WAKEUP_BT + conninfra version");
    if (!conn_wake()) return false;
    IOLog("K-bt PWR before: BGF_PWR_CTL %08x CPU_SW_RST %08x OFF_PWR_ACK %08x BT_PWRCTLCR0 %08x C2B %08x/%08x B2C %08x/%08x "
          "EMI_CTL_BT %08x SW_IRQ %08x\n", rdv(kRguBgfPwrCtl), rdv(kRguBgfCpuSwRst), rdv(kRguBgfOffPwrAck), rdv(kCfgBtPwrctlcr0),
          rdv(kCfgConn2BtSlp), rdv(kCfgConn2BtSlp + 4), rdv(kCfgBt2ConnSlp), rdv(kCfgBt2ConnSlp + 4), rdv(kCfgEmiCtlBt),
          rdv(kBgfSwIrqStatus));
    if (!rmw(kRguBgfCpuSwRst, 1, 0, "BGF CPU reset")) return false;
    uint32_t v;
    if (!rd(kRguBgfPwrCtl, &v)) return false;
    mark("BGF top power on (BGF_PWR_CTL key 0x4254)");
    if (!wr(kRguBgfPwrCtl, (v & ~(kPwrKeyMask | kPwrEn)) | kPwrKey | kPwrEn, "BGF_PWR_CTL")) return false;
    if (!(rdv(kRguBgfPwrCtl) & kPwrEn)) {IOLog("K-bt PWR: BGF_PWR_CTL bit 7 did not take\n"); return false;}
    if (!poll(kCsrPwrStates, kIsoMask, kIsoVal, 100, 500, "BGF top isolation")) return false;
    if (!rmw(kCfgBtPwrctlcr0, 0, kFuncEn, "BT_FUNC_EN")) return false;
    if (!poll(kRguBgfOffPwrAck, kAckB, kAckB, 100, 500, "power ack") ||
        !poll(kRguBgfOffPwrAck, kAckS, kAckS, 100, 500, "second power ack")) return false;
    if (!slp_release("conn2bt", kCfgConn2BtSlp) || !slp_release("bt2conn", kCfgBt2ConnSlp)) return false;
    IODelay(440);
    if (bus_timed_out()) return false;
    gBgfOk = true;
    mark("first read of the BGF side (0x18812000)");
    const uint32_t ver = rdv(kBgfIpVersion);
    mt6897_bt_stats[2] = (int32_t)ver;
    IOLog("K-bt PWR BGF IP version %08x (want %08x)\n", ver, kBgfIpVal);
    if (ver != kBgfIpVal) {gBgfOk = false; return false;}
    return true;
}

bool step_rom() {   // 0086 btmtkbeif_mcu_power_on from the BGF version on
    bool ok = rmw(kBgfMccr, 1u << 31, 0, "BGF MCCR AHB_AUTO_DIS off") && wr(kBgfMccrSet, 1u << 2, "BGF MCCR_SET AHB_STOP", false) &&
              rmw(kBgfMcusysDlyChain, 0xfu << 16, 0x8u << 16, "BGF MCUSYS delay chain") &&
              rmw(kBgfHclkFrzWin, 0, 1u << 2, "BGF HCLK switch freeze window");
    uint32_t v = 0;
    ok = ok && rd(kCsrMonflgDbgSel, &v) && wr(kCsrMonflgDbgSel, (v & kDbgSelKeep) | kDbgSelBgfOn, "MONFLG_DBG_SEL BGF_ON");
    ok = ok && poll(kCsrMonflgOnOut, kConnRdy, kConnRdy, 100, 500, "conninfra restore (BGF view)");
    ok = ok && wr(kCsrBgfIrqStat, kIrqFwOwn, "BGF_IRQ_STAT", false) && wr(kCsrBgfIrqStat2, kIrqFwOwn, "BGF_IRQ_STAT2", false) &&
         wr(kCcif4Bgf2ApAck, 0xff, "CCIF4 BGF2AP ack", false);
    if (!ok) return false;
    mark("BGF CPU out of reset (mask ROM runs)");
    if (!rmw(kRguBgfCpuSwRst, 0, 1, "BGF CPU run")) return false;
    if (!rd(kCsrMonflgDbgSel, &v) || !wr(kCsrMonflgDbgSel, v & kDbgSelKeep, "MONFLG_DBG_SEL restore")) return false;
    if (!wr(kBgfDbgSel, kMcuPcSel, "BGF DBG_SEL MCU pc", false)) return false;
    unsigned i = 0;
    uint32_t idle = 0;
    for (; i < 100; i++) {   // 100 x 5 ms (0086 BTMTKBEIF_ROM_RETRIES)
        if (rdv(kCfgVersion) != kConnIpVal) {IOLog("K-bt ROM: conninfra stopped answering\n"); gBgfOk = false; return false;}
        if (bus_timed_out()) return false;
        idle = rdv(kBgfMcuSwDbgCtl);
        if (idle == kRomDone) break;
        IOSleep(5);
    }
    mt6897_bt_stats[3] = (int32_t)idle;
    mt6897_bt_stats[4] = (int32_t)i;
    if (i == 100) {
        bump(13);
        IOLog("K-bt ROM NOT done: SW_DBG_CTL %08x, pc %08x (LK did not load connsys_bt, or the EMI remap is wrong)\n", idle, rdv(kBgfDbgData));
        gBgfOk = false;   // nothing more on the BGF side after a timeout
        return false;
    }
    IOLog("K-bt ROM done after %u polls, pc %08x\n", i, rdv(kBgfDbgData));
    rmw(kBgfSwIrqReset, 0, kSwIrqFwLog, "SW_IRQ_RESET FW_LOG", false);
    rmw(kBgfSwIrqReset, 0, kSwIrqSubsys, "SW_IRQ_RESET SUBSYS", false);
    conn_sleep();
    ring_reset("after the ROM");
    log_fw_version("after ROM");
    return ring_check("after ROM");
}

bool step_own() {   // 0086 btmtkbeif_driver_own (fw own is never used: 0190)
    const uint64_t t0 = now_ms();
    uint32_t lp = 0;
    for (unsigned i = 0;; i++) {
        if (!(i % 16)) {const bool q = gQuiet; gQuiet = i > 0; wr(kCsrBgfLpctl, kClrFwOwn, "BGF_LPCTL CLR_FW_OWN", false); gQuiet = q;}
        if (!rd(kCsrBgfLpctl, &lp)) return false;
        if (!(lp & kOwnerSync)) break;
        if (now_ms() - t0 > 2000) {bump(13); IOLog("K-bt OWN: no driver own: %08x, MCU pc %08x\n", lp, rdv(kCsrMcuPc)); return false;}
        IOSleep(1);
    }
    mt6897_bt_stats[5] = (int32_t)lp;
    IOLog("K-bt OWN driver own after %llu ms: LPCTL %08x\n", now_ms() - t0, lp);
    return wr(kCsrBgfIrqStat, kIrqFwOwn, "BGF_IRQ_STAT fw-own clear", false);
}

bool step_irq() {
    if (!sw_irq_check(true)) return false;
    if (!ring_check("before the first command")) return false;
    gRunning = true;
    IOLog("K-bt IRQ path armed (polled), ring of %u bytes each way\n", kBufSize);
    return true;
}

bool step_wmt() {   // 0086 btmtkbeif_setup
    static const uint8_t antNone[2] = {0, 0};
    if (!wmt(kWmtAnt, 0, antNone, 2, 2000, "antenna") || gWant.status)
        IOLog("K-bt WMT antenna: no answer or status %u (goes on; a timeout here points at the ring or the doorbell)\n", gWant.status);
    if (gDead) return false;
    const uint8_t on = 1;
    mark("WMT function on (the firmware calibrates)");
    if (!wmt(kWmtFuncCtrl, 0, &on, 1, 10000, "function on")) return false;
    mt6897_bt_stats[6] = gWant.status;
    IOLog("K-bt WMT function on: status %u\n", gWant.status);
    if (gWant.status) return false;
    gFuncOn = true;
    clock_sec_t s; clock_usec_t us; clock_get_calendar_microtime(&s, &us);
    uint8_t utc[8];
    for (unsigned b = 0; b < 4; b++) {utc[b] = (uint8_t)((uint32_t)s >> (8 * b)); utc[4 + b] = (uint8_t)((uint32_t)us >> (8 * b));}
    if (!wmt(kWmtMisc, 2, utc, 8, 2000, "UTC")) IOLog("K-bt WMT UTC: no answer (goes on)\n");
    const uint8_t screenOn = 1;
    if (!gDead && !wmt(kWmtMisc, 3, &screenOn, 1, 2000, "screen state")) IOLog("K-bt WMT screen state: no answer (goes on)\n");
    if (!gDead && wmt(kWmtRfCal, 3, nullptr, 0, 2000, "calibration result") && gWant.len >= 11) {
        mt6897_bt_stats[7] = gWant.status;
        IOLog("K-bt WMT calibration: status %u, sub %u, %u bytes\n", gWant.status, gWant.data[0], (unsigned)(gWant.data[5] | gWant.data[6] << 8));
    } else if (!gDead) IOLog("K-bt WMT calibration: no word (goes on)\n");
    return !gDead;
}

bool step_rst() {
    if (!hci_cmd(kOpReset, nullptr, 0, 2000, "HCI_Reset")) return false;
    mt6897_bt_stats[8] = gWant.status;
    return gWant.status == 0;
}

bool step_ver() {
    if (!hci_cmd(kOpReadLocalVer, nullptr, 0, 2000, "Read_Local_Version_Information")) return false;
    if (gWant.status || gWant.len < 8) {IOLog("K-bt local version: status %u, %u bytes\n", gWant.status, gWant.len); return false;}
    const uint8_t *d = gWant.data;
    const unsigned hciVer = d[0], hciRev = d[1] | d[2] << 8, lmpVer = d[3], manuf = d[4] | d[5] << 8, lmpSub = d[6] | d[7] << 8;
    mt6897_bt_stats[9] = (int32_t)(hciVer << 16 | hciRev);
    mt6897_bt_stats[10] = (int32_t)(lmpVer << 16 | lmpSub);
    mt6897_bt_stats[11] = (int32_t)manuf;
    IOLog("K-bt HCI version %u rev %04x, LMP version %u subversion %04x, manufacturer %u (MediaTek = 70)\n", hciVer, hciRev, lmpVer,
          lmpSub, manuf);
    mt6897_bt_stats[12] = -1;
    if (!hci_cmd(kOpReadBdAddr, nullptr, 0, 2000, "Read_BD_ADDR")) return false;
    bool set = false;
    for (unsigned i = 0; i < 6 && i < gWant.len; i++) set = set || gWant.data[i];
    const bool full = gWant.len >= 6;
    wipe(gWant.data, sizeof gWant.data);   // the address is never logged or kept
    wipe(gAsm, sizeof gAsm);   // v111b (reviewer R1): the reassembled Read_BD_ADDR event too
    mt6897_bt_stats[12] = full ? (set ? 1 : 0) : -1;
    IOLog("K-bt BD_ADDR: status %u, %s (value not logged)\n", gWant.status, !full ? "short answer" : set ? "set" : "all zero");
    return gWant.status == 0 && full;
}

// Teardown (0086 btmtkbeif_shutdown + 0088 close): function off, MCU stays up and with the driver; rings stopped.
void teardown() {
    IOLog("K-bt OFF: teardown (BGF stays powered, MCU stays with the driver: 0088 / 0190)\n");
    if (gFuncOn && !gDead) {
        const uint8_t off = 0;
        if (wmt(kWmtFuncCtrl, 0, &off, 1, 2000, "function off")) IOLog("K-bt WMT function off: status %u\n", gWant.status);
        else IOLog("K-bt WMT function off: no answer\n");
    }
    gRunning = false;   // no more doorbells; the ring stays mapped (io_submap is never freed) and is left as it is
    if (gRingUp) {rx_drain(); ring_check("at the end");}
    if (!gDead || gBgfOk) sw_irq_check(true);   // not after a bus timeout / dead bus
    conn_sleep();
}

// 0086 btmtkbeif_mcu_power_off. BT-only runs only: with Wi-Fi holding CONNSYS a powered-off BGF does not come back (0088).
void power_down() {
    if (gRadios & kRadioBitWifi) {IOLog("K-bt PDN refused: Wi-Fi holds CONNSYS (radios %#x), BGF stays on (0088)\n", gRadios); return;}
    IOLog("K-bt PDN BGF power off (BT-only)\n");
    gRunning = false;
    if (!conn_wake()) return;
    bool quiet = true;
    auto slpSet = [&](vm_offset_t ctl, const char *name) {
        IOLog("K-bt PDN %s sleep protection on\n", name);
        rmw(ctl, 0, kSlpTxEn, "SLP TX_EN on");
        quiet = poll(ctl + 4, kSlpTxAck, kSlpTxAck, 100, 500, "transmit sleep protection on") && quiet;
        rmw(ctl, 0, kSlpRxEn, "SLP RX_EN on");
        quiet = poll(ctl + 4, kSlpRxAck, kSlpRxAck, 100, 500, "receive sleep protection on") && quiet;
    };
    slpSet(kCfgBt2ConnSlp, "bt2conn");
    slpSet(kCfgConn2BtSlp, "conn2bt");
    if (!quiet) IOLog("K-bt PDN: the bus to BGF is not quiet, going on without a reset (as buntOS)\n");
    gBgfOk = false;   // nothing on the BGF side from here
    rmw(kCfgBtPwrctlcr0, kFuncEn, 0, "BT_FUNC_EN off");
    uint32_t v = rdv(kRguBgfPwrCtl);
    wr(kRguBgfPwrCtl, (v & ~(kPwrKeyMask | kPwrEn)) | kPwrKey, "BGF_PWR_CTL off");
    rmw(kRguBgfCpuSwRst, 1, 0, "BGF CPU reset");
    IOSleep(1);
    if (!bus_timed_out()) {
        v = rdv(kBgfSwIrqStatus);
        if (v != kSwIrqBusDead && (v & kSwIrqAll)) rmw(kBgfSwIrqReset, 0, v & kSwIrqAll, "SW_IRQ_RESET", false);
    }
    rmw(kWtSlpTopCk2, 1, 0, "A-die clock off", false);
    poll(kWtSlpTopCk2, 1u << 1, 0, 100, 500, "A-die clock off");
    for (vm_offset_t r = kSemaM1RelFirst; r <= kSemaM1RelLast; r += 4) {const bool q = gQuiet; gQuiet = true; rmw(r, 0, 1, "sema release", false); gQuiet = q;}
    rmw(kRguSemaM1SwRst, 1, 0, "SEMA M1 reset", false);
    rmw(kRguSemaM1SwRst, 0, 1, "SEMA M1 run", false);
    // pulse away what it requested of the memory and the bus (0086; vendor bgfsys_power_off, conn_cfg.h EMI_CTL_BT 0x18011118)
    rmw(kCfgEmiCtlBt, 0, 1u << 0, "EMI_CTL_BT EMI_REQ", false);   rmw(kCfgEmiCtlBt, 1u << 0, 0, "EMI_CTL_BT EMI_REQ off", false);
    rmw(kCfgEmiCtlBt, 0, 1u << 1, "EMI_CTL_BT SRCCLKENA", false); rmw(kCfgEmiCtlBt, 1u << 1, 0, "EMI_CTL_BT SRCCLKENA off", false);
    rmw(kCfgEmiCtlBt, 1u << 2, 0, "EMI_CTL_BT AP_BUS_REQ off", false);
    rmw(kCfgEmiCtlBt, 1u << 3, 0, "EMI_CTL_BT APSRC_REQ off", false);
    rmw(kCfgEmiCtlBt, 0, 1u << 5, "EMI_CTL_BT INFRA_REQ", false); rmw(kCfgEmiCtlBt, 1u << 5, 0, "EMI_CTL_BT INFRA_REQ off", false);
    conn_sleep();
    IOLog("K-bt PDN done (the connsys domain, pads and rails stay on until the reboot)\n");
}

}  // namespace

// Called by Mt6897ConnsysProbe.cpp (hcs bit 0x2000), from its thread, after its CI step succeeded in this boot.
// radios = the connsys radio mask already powered: 0x8 = Wi-Fi went first (BT is added by ADD), 0x1 = BT was the S2 radio.
// Returns true if every requested chain step succeeded.
extern "C" bool mt6897_bt_start(unsigned radios) {
    unsigned mask = 0;
    if (!PE_parse_boot_argn("hbt", &mask, sizeof mask) || !mask) {IOLog("K-bt not requested (hbt=0)\n"); return false;}
    if (mask & 0x10000) mask |= 0x7ff;
    gMask = mask;
    gDry = mask & 0x8000;
    gRadios = radios;
    gConnOk = true;   // the caller's CI step read the conninfra version and cfg-ready in this boot
    gDeadline = now_ms() + 60000;
    IOLog("K-bt start mask=%#x dry=%d radios=%#x t=%llu ms\n", mask, gDry, radios, now_ms());
    if (gMask & 0x001) step_survey();
    struct Step {unsigned bit; const char *name; bool (*fn)(); bool bgf;};
    const Step chain[] = {{0x002, "ADD", step_add, false}, {0x004, "RING", step_ring, false}, {0x008, "PWR", step_pwr, true},
                          {0x010, "ROM", step_rom, true},  {0x020, "OWN", step_own, true},   {0x040, "IRQ", step_irq, true},
                          {0x080, "WMT", step_wmt, true},  {0x100, "RST", step_rst, true},   {0x200, "VER", step_ver, true}};
    bool ok = true;
    for (const Step &s : chain) {
        if (!(mask & s.bit)) {IOLog("K-bt stop before %s (bit %#x not set)\n", s.name, s.bit); break;}
        if (s.bgf && gDry) {IOLog("K-bt stop before %s (dry run: no BGF access)\n", s.name); break;}
        if (late()) {ok = false; mt6897_bt_stats[1] = (int32_t)s.bit; break;}
        IOLog("K-bt step %s t=%llu ms\n", s.name, now_ms());
        ok = s.fn();
        mt6897_bt_stats[0] = (int32_t)s.bit;
        IOLog("K-bt step %s %s t=%llu ms\n", s.name, ok ? "ok" : "FAILED", now_ms());
        if (!ok) {mt6897_bt_stats[1] = (int32_t)s.bit; break;}
    }
    if ((mask & 0x400) && !gDry) teardown();
    else {gRunning = false; conn_sleep();}
    if ((mask & 0x800) && !gDry) power_down();
    IOLog("K-bt result last=%#x failed=%#x bgf_ver=%08x rom=%08x/%d lpctl=%08x wmt_on=%d cal=%d reset=%d hci=%08x lmp=%08x manuf=%d "
          "addr=%d timeouts=%d tx=%d rx=%d radios=%#x mapped=%u dead=%d\n", mt6897_bt_stats[0], mt6897_bt_stats[1],
          mt6897_bt_stats[2], mt6897_bt_stats[3], mt6897_bt_stats[4], mt6897_bt_stats[5], mt6897_bt_stats[6], mt6897_bt_stats[7],
          mt6897_bt_stats[8], mt6897_bt_stats[9], mt6897_bt_stats[10], mt6897_bt_stats[11], mt6897_bt_stats[12], mt6897_bt_stats[13],
          mt6897_bt_stats[14], mt6897_bt_stats[15], gRadios, gMapped, gDead);
    IOLog("K-bt done\n");
    return ok && !gDead;
}
