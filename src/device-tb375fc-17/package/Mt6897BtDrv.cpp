// SPDX-License-Identifier: GPL-2.0-only
// HakiOS btk (DRAFT: not built, not run): the MT6897 Bluetooth controller (BGF + BEIF) as a persistent H4
// device for iPadOS 17.7.11's bluetoothd, polled, in-kernel. Design, sources, open points and risks: btk-design.md.
//
// Derived from package/Mt6897BtProbe.cpp v111b, which ran on the device (logs/stage2b-v111b-run1: WMT function on status 0,
// HCI_Reset status 0, HCI 14 rev 1313, LMP 14 sub 2503, manufacturer 70, controller BD_ADDR "set"). The register, ring and
// WMT code below is the probe's, unchanged in values and order: add-radio SIP (0057), BEIF header (0086), BGF power-on, ROM,
// driver own, polled SW IRQ, WMT antenna / function on / UTC / screen / calibration, HCI_Reset, Read_Local_Version,
// Read_BD_ADDR. The probe's sources (buntOS-TB375FC 0086/0088/0190/0057, vendor platform_mt6897.h, conn_cfg.h) apply here.
//
// What changes against the probe (btk-design.md section 2):
//   - bring-up once per boot, no 60 s deadline after it, no OFF teardown, never PDN (BGF stays powered: 0088), never fw own
//     (0190); a failed bring-up leaves the probe's state (wake released, no doorbells);
//   - one worker thread owns the BEIF ring, the CONN/BGF registers and every bridge state after bring-up: it polls C2H every
//     1 ms while traffic is recent and every hbtd-poll ms (default 4) when idle, and the SW IRQ status every hbtd-irq ms
//     (default 20) as the probe did; the transport's "wake" cuts the sleep short when bluetoothd writes;
//   - host -> controller: bytes from HakiosBtTransport.c are reassembled into H4 frames (types 1, 2, 3, 5), commands go
//     through the vendor filter, whole frames go to the H2C ring (one pending frame when the ring is full; 1 s = fatal);
//   - controller -> host: the probe's reassembler, then the event filter, then an up-queue drained into the transport;
//   - vendor filter (bluetoothd-17-bridge.md section 2.4): NO OGF-0x3f command from bluetoothd reaches the MT6897 firmware.
//       * 0xFC01 (Broadcom Write_BD_ADDR, 6 bytes) -> MediaTek 0xFC1A with the same 6 bytes; its completion goes back as
//         0xFC01, status forced to 0 (the real status is logged); no answer in 2 s -> a local 0xFC01 success;
//       * every other OGF-0x3f command is answered locally: Command Complete, status 0, and the 16.5 (MT6631) reply
//         lengths: 0xFD48 1 byte, 0xFCE2 16 bytes for sub-command 0x15/0x36, 0xFD1B 64 bytes (first 0x51), else 0;
//       * after each HCI_Reset completes with status 0, the address bluetoothd wrote is written again (0xFC1A) and the Reset
//         completion is held back until that answer (or 500 ms), so bluetoothd's next command comes after it;
//       * 0x0c5b Write_Default_Erroneous_Data_Reporting refused by the controller -> answered as done (16.5 rule);
//       * events 0xE4 (WMT) and 0xFF (vendor) from the firmware are not forwarded; neither are completions of OGF-0x3f
//         commands bluetoothd did not send through us;
//       * Read_Local_Supported_Commands: octets 24-28 are logged once; OR-ed as on 16.5 only with hbtd bit LECMD.
//   - BD address (never logged): private bt-addr (build object, optional) > Wi-Fi MAC from the linked calibration data with
//     the last byte + 1 (MT6768 16.5 rule) > the controller's own Read_BD_ADDR value. hbtd bit CADDR prefers the controller's.
//
// hbtd=<bits>: 0x1  START run the driver (CONNSYS by Mt6897ConnsysProbe.cpp: after hwlan's Wi-Fi driver, or BT-only)
//              0x2  VERB  keep the bring-up's register log after it (default: quiet once the worker runs)
//              0x4  LECMD OR the LE bits into Read_Local_Supported_Commands as 16.5 did (UNVERIFIED need on MT6897)
//              0x8  CADDR use the controller's own address (Read_BD_ADDR at bring-up) instead of Wi-Fi + 1
//              0x10 EARLY register com.apple.uart.sk.bluetooth at late-probe time (I/O answers EAGAIN until bring-up)
//              0x20 SELF  while no client: HCI_Reset every 30 s, answer checked (the plan's step (b) self-test)
//              0x40 TRACE log every host opcode and every event code (never parameters), not only the first 64
//              0x80 TENC  set transport-encoding = 3 on the service (default: absent, which bluetoothd reads as 3)
// hbtd-poll=<ms> idle poll 1..4 (default 4), hbtd-irq=<ms> SW IRQ check 5..100 (default 20).
// Log lines "K-btd" (this file), "K-btsk" (transport), "K-btreg" (IOService). Never logged: any BD address, ACL/SCO/ISO
// payloads, event or command parameters (except the 0xFCE2 sub-command byte and Supported-Commands octets 24-28).
#include <IOKit/IOLib.h>
#include <kern/clock.h>
#include <libkern/libkern.h>
#include <mach/vm_types.h>
#include <pexpert/pexpert.h>
#include <sys/errno.h>
#include "hakios_bt.h"

extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern "C" unsigned int ml_phys_read_word(vm_offset_t paddr);
extern "C" kern_return_t kernel_thread_start(void (*)(void *, wait_result_t), void *, thread_t *);
extern "C" void thread_deallocate(thread_t);
// Wi-Fi calibration data (MAC at +4), linked from a private local file (build script v108; len 0 when absent)
extern "C" const uint8_t hakios_wifi_nvram[];
extern "C" const uint32_t hakios_wifi_nvram_len;
// btk: optional private BD address (6 bytes, /root/stage2/private/bt-addr.bin; len 0 when absent). Never printed.
extern "C" const uint8_t hakios_bt_addr[];
extern "C" const uint32_t hakios_bt_addr_len;

// [0] phase (0 off, 1 bring-up, 2 bridge, 3 dead), [1] failed bring-up step bit, [2] host commands, [3] commands forwarded,
// [4] vendor commands answered locally, [5] 0xFC01 translated, [6] address re-applied after Reset, [7] events to the host,
// [8] ACL/SCO/ISO to the host, [9] ACL/SCO/ISO to the chip, [10] 0xE4/0xFF events dropped, [11] host bytes dropped (framing),
// [12] up-queue drops, [13] timeouts, [14] bytes to chip, [15] bytes from chip
extern "C" {volatile int32_t mt6897_btd_stats[16];}

namespace {

enum {kStPhase, kStFailed, kStHostCmd, kStFwdCmd, kStVscLocal, kStXlat, kStReapply, kStEvUp, kStDataUp, kStDataDown, kStEvDrop,
      kStHostDrop, kStUpDrop, kStTimeouts, kStTx, kStRx};
constexpr unsigned kBitStart = 0x1, kBitVerbose = 0x2, kBitLeCmds = 0x4, kBitCtrlAddr = 0x8, kBitEarly = 0x10, kBitSelfTest = 0x20,
                   kBitTrace = 0x40, kBitTenc = 0x80;

// ---- registers (unchanged from Mt6897BtProbe.cpp v111b) -----------------------------------------------------------------
constexpr vm_offset_t kConn = 0x18000000, kConnEnd = 0x18080000, kBgf = 0x18800000, kBgfEnd = 0x18821000;
constexpr vm_offset_t kRguBgfPwrCtl = kConn + 0x00020, kRguBgfCpuSwRst = kConn + 0x00124;
constexpr vm_offset_t kRguBgfOffPwrAck = kConn + 0x00424;
constexpr vm_offset_t kCfgBtPwrctlcr0 = kConn + 0x01208, kCfgPwrctrl1 = kConn + 0x01210;
constexpr vm_offset_t kCfgConn2BtSlp = kConn + 0x01450, kCfgBt2ConnSlp = kConn + 0x01460;   // status = ctl + 4
constexpr vm_offset_t kCfgVersion = kConn + 0x11000, kCfgEmiCtlBt = kConn + 0x11118;
constexpr vm_offset_t kBgfDbgData = kConn + 0x23a00, kBgfDbgSel = kConn + 0x23a04;
constexpr vm_offset_t kCcif4Bgf2ApAck = kConn + 0x3e014;
constexpr vm_offset_t kBgfMcuCirq = kConn + 0x3f00c, kBgfSwIrqStatus = kConn + 0x3f010, kBgfSwIrqReset = kConn + 0x3f014;
constexpr vm_offset_t kCsrBgfLpctl = kConn + 0x60030, kCsrBgfIrqStat = kConn + 0x60034, kCsrBgfIrqStat2 = kConn + 0x6003c;
constexpr vm_offset_t kCsrWakeupBt = kConn + 0x601a8, kCsrMcuPc = kConn + 0x6022c, kCsrBusTimeout = kConn + 0x60268;
constexpr vm_offset_t kCsrPwrStates = kConn + 0x60a10, kCsrMonflgOnOut = kConn + 0x60c00, kCsrMonflgDbgSel = kConn + 0x60c04;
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

// ---- EMI / BEIF (unchanged) -------------------------------------------------------------------------------------------------
constexpr vm_offset_t kEmi = 0x8cc00000, kEmiWinOfs = 0xb00000, kEmiWinSize = 0x100000, kFwVerPtrOfs = 0xb48024;
constexpr uint32_t kFwVerLen = 128;
constexpr vm_offset_t kRingPa = kEmi + 0xba0000;
constexpr uint32_t kRingSize = 0x8000;
constexpr uint32_t kBeifKey = 0x55665566u, kBeifGuard = 0xdeadbeefu;
constexpr uint32_t kHdrKey = 0, kHdrVersion = 4, kHdrHostCtrl = 8, kHdrFwCtrl = 12, kHdrH2c = 16, kHdrH2cSize = 20, kHdrC2h = 24,
                   kHdrC2hSize = 28, kHdrLen = 32;
constexpr uint32_t kCtrlTxPush = 0, kCtrlRxPop = 4, kCtrlGuard = 28, kCtrlLen = 32, kGuardLen = 32;
constexpr uint32_t kHostCtrl = kHdrLen, kFwCtrl = kHostCtrl + kCtrlLen, kH2c = kFwCtrl + kCtrlLen;
constexpr uint32_t kBufSize = (kRingSize - kH2c - 2 * kGuardLen) / 2;   // 16304
constexpr uint32_t kH2cGuard = kH2c + kBufSize, kC2h = kH2cGuard + kGuardLen, kC2hGuard = kC2h + kBufSize;
static_assert(kC2hGuard + kGuardLen == kRingSize, "BEIF layout");

// ---- SIP (0057, unchanged) ----------------------------------------------------------------------------------------------------
constexpr uint64_t kSipConnsys = 0xC2000534ULL;
enum : uint64_t {kOpSpiMaster = 12, kOpAdie = 13, kOpLowPower = 17, kOpConninfraWakeup = 18, kOpConninfraSleep = 19,
                 kOpStatusUpdate = 24};
constexpr uint64_t kRadioBt = 0, kRadioBitBt = 1u << 0, kRadioBitWifi = 1u << 3;

// ---- WMT / HCI ------------------------------------------------------------------------------------------------------------------
constexpr uint8_t kH4Cmd = 1, kH4Acl = 2, kH4Sco = 3, kH4Evt = 4, kH4Iso = 5;
constexpr uint16_t kOpWmt = 0xfc6f, kOpReset = 0x0c03, kOpReadLocalVer = 0x1001, kOpReadBdAddr = 0x1009;
constexpr uint16_t kOpBcmWriteBdAddr = 0xfc01, kOpMtkSetBdAddr = 0xfc1a;   // Linux btbcm_set_bdaddr / btmtk_set_bdaddr
constexpr uint16_t kOpErrDataReporting = 0x0c5b, kOpReadLocalCmds = 0x1002;
constexpr uint16_t kOpBcmFd48 = 0xfd48, kOpBcmFce2 = 0xfce2, kOpBcmFd1b = 0xfd1b;
constexpr uint8_t kEvCmdComplete = 0x0e, kEvCmdStatus = 0x0f, kEvHwError = 0x10, kEvWmt = 0xe4, kEvVendor = 0xff;
constexpr uint8_t kWmtDirHost = 1, kWmtDirChip = 2, kWmtFuncCtrl = 0x06, kWmtRfCal = 0x14, kWmtAnt = 0x55, kWmtMisc = 0xf0;
constexpr bool is_vendor(uint16_t op) {return (op >> 10) == 0x3f;}

// ---- state ------------------------------------------------------------------------------------------------------------------------
unsigned gBits, gRadios;
uint32_t gIdleMs = 4, gIrqMs = 20;
bool gDry, gConnOk, gBgfOk, gWake, gDead, gRingUp, gRunning, gFuncOn, gQuiet, gBridge, gStarted, gEarlyDone;
uint64_t gDeadline;   // bring-up only (60 s, as the probe)
volatile uint8_t *gRing;
struct Page {vm_offset_t pa; volatile uint8_t *va;};
Page gPages[12];
unsigned gNPages, gMapped;
constexpr unsigned kMapBudget = 80 * 1024;
uint32_t gTxPush, gRxPop;
uint8_t gAddr[6], gCtrlAddr[6];   // the address published / the controller's own (bring-up). Never logged.
bool gAddrSet, gCtrlAddrOk;
char gLabel[64] = "MT6897 BGF";

uint64_t now_ms() {uint64_t ns = 0; absolutetime_to_nanoseconds(mach_absolute_time(), &ns); return ns / 1000000ull;}
void bump(unsigned i, int32_t by = 1) {mt6897_btd_stats[i] = mt6897_btd_stats[i] + by;}
void mark(const char *what) {IOLog("K-btd mark about to %s\n", what); IOSleep(10);}
void wipe(volatile uint8_t *p, unsigned n) {for (unsigned i = 0; i < n; i++) p[i] = 0;}
bool late() {
    if (gBridge || now_ms() <= gDeadline) return false;
    IOLog("K-btd bring-up deadline (60 s) passed: stop\n");
    gDead = true;
    return true;
}
void fatal(const char *why) {
    if (gDead) return;
    gDead = true;
    mt6897_btd_stats[kStPhase] = 3;
    IOLog("K-btd FATAL: %s\n", why);
}

// ---- MMIO with the CONN / BGF guard (unchanged) -----------------------------------------------------------------------------
bool allowed(vm_offset_t pa) {
    if (pa & 3) return false;
    if (pa >= kConn && pa < kConnEnd) return gConnOk;
    if (pa >= kBgf && pa < kBgfEnd) return gBgfOk;
    return false;
}
volatile uint32_t *reg(vm_offset_t pa) {
    if (!allowed(pa)) {IOLog("K-btd REFUSED access %08lx (conn %d bgf %d)\n", (unsigned long)pa, gConnOk, gBgfOk); return nullptr;}
    const vm_offset_t page = pa & ~(vm_offset_t)0xfff;
    for (unsigned i = 0; i < gNPages; i++)
        if (gPages[i].pa == page) return (volatile uint32_t *)(gPages[i].va + (pa & 0xfff));
    if (gNPages == sizeof gPages / sizeof gPages[0] || gMapped + 0x1000 > kMapBudget) {
        IOLog("K-btd map budget exhausted at %08lx (%u pages, %u bytes)\n", (unsigned long)pa, gNPages, gMapped);
        return nullptr;
    }
    volatile uint8_t *va = (volatile uint8_t *)ml_io_map(page, 0x1000);
    if (!va) {IOLog("K-btd map %08lx failed\n", (unsigned long)page); return nullptr;}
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
bool wr(vm_offset_t pa, uint32_t v, const char *what, bool readback = true) {
    volatile uint32_t *p = reg(pa);
    if (!p) return false;
    if (gDry) {IOLog("K-btd would write %s %08lx = %08x\n", what, (unsigned long)pa, v); return true;}
    *p = v;
    __asm__ volatile("dsb sy" ::: "memory");
    if (gQuiet) return true;
    if (readback) IOLog("K-btd w %s %08lx = %08x (reads %08x)\n", what, (unsigned long)pa, v, *p);
    else IOLog("K-btd w %s %08lx = %08x\n", what, (unsigned long)pa, v);
    return true;
}
bool rmw(vm_offset_t pa, uint32_t clr, uint32_t set, const char *what, bool verify = true) {
    uint32_t v;
    if (!rd(pa, &v)) return false;
    if (!wr(pa, (v & ~clr) | set, what, verify)) return false;
    if (gDry || !verify) return true;
    uint32_t rb;
    if (!rd(pa, &rb)) return false;
    if ((rb & (clr | set)) != set) {
        IOLog("K-btd MISMATCH %s %08lx: reads %08x, bits %08x should be %08x\n", what, (unsigned long)pa, rb, clr | set, set);
        return false;
    }
    return true;
}
bool poll(vm_offset_t pa, uint32_t mask, uint32_t want, unsigned tries, unsigned us, const char *what, uint32_t *last = nullptr) {
    uint32_t v = 0;
    const uint64_t t0 = now_ms();
    for (unsigned i = 0;; i++) {
        if (!rd(pa, &v)) return false;
        if ((v & mask) == want) {
            if (!gQuiet) IOLog("K-btd poll %s ok: %08lx = %08x after %u tries %llu ms\n", what, (unsigned long)pa, v, i, now_ms() - t0);
            if (last) *last = v;
            return true;
        }
        if (i >= tries) break;
        if (us >= 1000) IOSleep(us / 1000); else IODelay(us);
    }
    bump(kStTimeouts);
    IOLog("K-btd poll %s TIMEOUT: %08lx = %08x, want %08x in %08x (%llu ms)\n", what, (unsigned long)pa, v, want, mask, now_ms() - t0);
    if (last) *last = v;
    return false;
}

// ---- SIP (unchanged) ----------------------------------------------------------------------------------------------------------
int32_t sip(const char *name, uint64_t op, uint64_t a2, uint64_t a3) {
    if (gDry) {IOLog("K-btd would SIP %s(op %llu, %llu, %llu)\n", name, op, a2, a3); return 0;}
    IOLog("K-btd SIP %s(op %llu, %llu, %llu)\n", name, op, a2, a3);
    const uint64_t t0 = now_ms();
    register uint64_t x0 __asm__("x0") = kSipConnsys;
    register uint64_t x1 __asm__("x1") = op;
    register uint64_t x2 __asm__("x2") = a2, x3 __asm__("x3") = a3;
    register uint64_t x4 __asm__("x4") = 0, x5 __asm__("x5") = 0, x6 __asm__("x6") = 0, x7 __asm__("x7") = 0;
    __asm__ volatile("smc #0" : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3), "+r"(x4), "+r"(x5), "+r"(x6), "+r"(x7) : :
                     "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x16", "x17", "memory");
    IOLog("K-btd SIP %s returned %d a1=%llx (%llu ms)\n", name, (int32_t)x0, (unsigned long long)x1, now_ms() - t0);
    return (int32_t)x0;
}

// ---- conninfra wake / bus timeout (unchanged) -----------------------------------------------------------------------------------
void conn_sleep() {
    if (!gWake) return;
    rmw(kCsrWakeupBt, 1, 0, "WAKEUP_BT release", false);
    gWake = false;
}
bool conn_wake() {
    if (!rmw(kCsrWakeupBt, 0, 1, "WAKEUP_BT", false)) return false;
    gWake = true;
    if (gDry) return true;
    IODelay(250);
    if (!poll(kCfgVersion, ~0u, kConnIpVal, 10, 1000, "conninfra version") ||
        !poll(kCfgPwrctrl1, kCfgRdy, kCfgRdy, 10, 500, "conninfra ready")) {conn_sleep(); return false;}
    return true;
}
bool bus_timed_out() {
    uint32_t v;
    if (!rd(kCsrBusTimeout, &v)) return true;
    if (!v || (v & kBusTimeoutOkMask) == kBusTimeoutOk) return false;
    IOLog("K-btd BGF bus timeout word %08x: no more BGF-side access\n", v);
    gBgfOk = false;
    return true;
}

// ---- BEIF ring (unchanged) ----------------------------------------------------------------------------------------------------
uint32_t ring_r32(uint32_t off) {return *(volatile uint32_t *)(gRing + off);}
void ring_w32(uint32_t off, uint32_t v) {*(volatile uint32_t *)(gRing + off) = v;}
void ring_reset(const char *why) {
    ring_w32(kHdrKey, kBeifKey);      ring_w32(kHdrVersion, 0);
    ring_w32(kHdrHostCtrl, kHostCtrl); ring_w32(kHdrFwCtrl, kFwCtrl);
    ring_w32(kHdrH2c, kH2c);          ring_w32(kHdrH2cSize, kBufSize);
    ring_w32(kHdrC2h, kC2h);          ring_w32(kHdrC2hSize, kBufSize);
    const uint32_t ctrls[2] = {kHostCtrl, kFwCtrl};
    for (uint32_t c : ctrls) {
        ring_w32(c + kCtrlTxPush, 0); ring_w32(c + kCtrlRxPop, 0);
        for (uint32_t i = 8; i < kCtrlGuard; i += 4) ring_w32(c + i, 0);
        ring_w32(c + kCtrlGuard, kBeifGuard);
    }
    for (uint32_t i = 0; i < kBufSize; i += 4) {ring_w32(kH2c + i, 0); ring_w32(kC2h + i, 0);}
    for (uint32_t i = 0; i < kGuardLen; i += 4) {ring_w32(kH2cGuard + i, kBeifGuard); ring_w32(kC2hGuard + i, kBeifGuard);}
    __asm__ volatile("dsb sy" ::: "memory");
    gTxPush = gRxPop = 0;
    IOLog("K-btd BEIF header written (%s): key %08x H2C %u+%u C2H %u+%u\n", why, ring_r32(kHdrKey), ring_r32(kHdrH2c),
          ring_r32(kHdrH2cSize), ring_r32(kHdrC2h), ring_r32(kHdrC2hSize));
}
bool ring_check(const char *why) {
    const uint32_t key = ring_r32(kHdrKey), g0 = ring_r32(kH2cGuard), g1 = ring_r32(kC2hGuard);
    const uint32_t fwPop = ring_r32(kFwCtrl + kCtrlRxPop), fwPush = ring_r32(kFwCtrl + kCtrlTxPush);
    IOLog("K-btd BEIF %s: key %08x guards %08x %08x, to chip %u/%u, from chip %u/%u\n", why, key, g0, g1, gTxPush, fwPop, fwPush, gRxPop);
    if (key != kBeifKey || g0 != kBeifGuard || g1 != kBeifGuard || fwPop >= kBufSize || fwPush >= kBufSize) {
        IOLog("K-btd BEIF %s: header, guard or position wrong\n", why);
        return false;
    }
    return true;
}
void log_fw_version(const char *when) {   // probe log_fw_version: read-only, inside the upper EMI MiB, printable text only
    const uint32_t ptr = ml_phys_read_word(kEmi + kFwVerPtrOfs);
    IOLog("K-btd BT version pointer (%s) EMI+%06x = %08x\n", when, (unsigned)kFwVerPtrOfs, ptr);
    const uint32_t cands[2] = {ptr, (uint32_t)kEmiWinOfs + ptr};
    for (unsigned c = 0; c < 2; c++) {
        const uint32_t ofs = cands[c];
        if (c == 1 && ptr >= kEmiWinSize) break;
        if (ofs < kEmiWinOfs || ofs > kEmiWinOfs + kEmiWinSize - kFwVerLen) continue;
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
        if (n >= 8) IOLog("K-btd   candidate %u EMI+%06x: \"%s\"\n", c, ofs, t);
    }
}

// ---- up-queue (controller -> host, and local answers); worker only ----------------------------------------------------------------
constexpr uint32_t kUpSize = 32768;
uint8_t gUp[kUpSize];
uint32_t gUpHead, gUpLen;
bool up_room(uint32_t n) {return kUpSize - gUpLen >= n;}
void up_put(const uint8_t *d, uint32_t n) {
    if (!up_room(n)) {bump(kStUpDrop); return;}   // whole packets or nothing
    for (uint32_t i = 0; i < n; i++) gUp[(gUpHead + gUpLen + i) % kUpSize] = d[i];
    gUpLen += n;
}
void up_put2(uint8_t type, const uint8_t *d, uint32_t n) {   // type byte + body, as one packet
    if (!up_room(n + 1)) {bump(kStUpDrop); return;}
    up_put(&type, 1);
    up_put(d, n);
}
void up_flush() {
    while (gUpLen) {
        const uint32_t chunk = gUpLen < kUpSize - gUpHead ? gUpLen : kUpSize - gUpHead;
        const uint32_t took = hbt_transport_receive(gUp + gUpHead, chunk);   // all of it (dropped) while no client
        if (!took) return;
        gUpHead = (gUpHead + took) % kUpSize;
        gUpLen -= took;
    }
}
void up_cc(uint16_t op, uint8_t status, const uint8_t *data, uint8_t dlen) {   // Command Complete, Num_HCI_Command_Packets 1
    uint8_t e[7 + 64];
    if (dlen > 64) dlen = 64;
    e[0] = kH4Evt; e[1] = kEvCmdComplete; e[2] = (uint8_t)(4 + dlen); e[3] = 1; e[4] = (uint8_t)op; e[5] = (uint8_t)(op >> 8); e[6] = status;
    for (unsigned i = 0; i < dlen; i++) e[7 + i] = data ? data[i] : 0;
    up_put(e, 7u + dlen);
    bump(kStEvUp);
}

// ---- H:4 from the chip (C2H) ----------------------------------------------------------------------------------------------------
struct Want {uint8_t kind; uint16_t opcode; uint8_t wmtOp; bool got; uint8_t status; uint8_t len; uint8_t data[64];};
Want gWant;   // bring-up only: kind 0 none, 1 HCI command, 2 WMT event
constexpr uint32_t kAsmMax = 4100;   // ACL 4 + 4096 (the MT6897 ACL buffer size is far below; UNVERIFIED, logged when exceeded)
uint8_t gAsm[kAsmMax], gAsmType;
uint32_t gAsmLen, gAsmNeed;
bool gAsmHdr;
unsigned gUnsolicited;
void bridge_packet(uint8_t type, uint8_t *p, uint32_t len);

void probe_packet() {   // the probe's packet_done (bring-up)
    if (gAsmType != kH4Evt) {IOLog("K-btd from chip: H4 type %u, %u bytes (ignored)\n", gAsmType, gAsmLen); return;}
    const uint8_t code = gAsm[0], plen = gAsm[1];
    const uint8_t *p = gAsm + 2;
    Want &w = gWant;
    if (code == kEvWmt && plen >= 5 && w.kind == 2 && p[0] == kWmtDirChip && p[1] == w.wmtOp) {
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
        IOLog("K-btd Command Status %02x for %04x\n", p[0], (unsigned)(p[2] | p[3] << 8));
        if (p[0]) {w.status = p[0]; w.len = 0; w.got = true;}
        return;
    }
    if (code == kEvHwError) {IOLog("K-btd Hardware Error event, code %02x\n", plen ? p[0] : 0xff); fatal("chip reported a hardware error"); return;}
    if (++gUnsolicited <= 16) IOLog("K-btd unsolicited event %02x, %u bytes\n", code, plen);
}
uint32_t hdr_len(uint8_t t) {return t == kH4Evt ? 2 : t == kH4Sco ? 3 : 4;}
uint32_t body_len(uint8_t t, const uint8_t *h) {
    if (t == kH4Evt) return h[1];
    if (t == kH4Sco) return h[2];
    if (t == kH4Iso) return (uint32_t)(h[2] | h[3] << 8) & 0x3fff;
    return (uint32_t)(h[2] | h[3] << 8);
}
void asm_byte(uint8_t b) {
    if (!gAsmType) {
        if (b < kH4Acl || b > kH4Iso) {IOLog("K-btd from chip: H4 type byte %02x\n", b); fatal("BEIF: the stream from the chip is broken"); return;}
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
    if (gAsmLen > sizeof gAsm) {
        static unsigned said;
        if (said++ < 8) IOLog("K-btd from chip: H4 type %u packet of %u bytes is longer than %u: dropped\n", gAsmType, gAsmLen, (unsigned)sizeof gAsm);
    } else if (gBridge) {
        bridge_packet(gAsmType, gAsm, gAsmLen);
    } else {
        probe_packet();
    }
    gAsmType = 0;
}
// Empty the C2H ring (0086 btmtkbeif_rx). In the bridge: stop at a packet boundary while the up-queue has no room for a
// whole packet (the firmware's ring then fills; its flow control is its own).
void rx_drain() {
    uint32_t budget = 2 * kBufSize;
    while (budget && !gDead) {
        const uint32_t push = ring_r32(kFwCtrl + kCtrlTxPush);
        if (push >= kBufSize) {IOLog("K-btd BEIF from-chip position %u\n", push); fatal("BEIF: the firmware has lost its place"); return;}
        if (push == gRxPop) return;
        const uint32_t n = push > gRxPop ? push - gRxPop : kBufSize - gRxPop;
        uint32_t used = 0;
        for (; used < n && !gDead; used++) {
            if (gBridge && !gAsmType && !up_room(kAsmMax + 8)) break;
            asm_byte(gRing[kC2h + gRxPop + used]);
        }
        bump(kStRx, (int32_t)used);
        budget = budget > used ? budget - used : 0;
        gRxPop = (gRxPop + used) % kBufSize;
        ring_w32(kHostCtrl + kCtrlRxPop, gRxPop);
        __asm__ volatile("dsb sy" ::: "memory");
        if (used < n) return;   // up-queue full
    }
}
// SW IRQ status, polled (unchanged from the probe v111b)
bool sw_irq_check(bool verbose) {
    const bool q = gQuiet;
    gQuiet = !verbose;
    bool ok = conn_wake();
    if (!ok) fatal("BGF: can't wake conninfra");
    uint32_t st = 0;
    if (ok && bus_timed_out()) {fatal("BGF: bus timeout"); ok = false;}
    if (ok && !rd(kBgfSwIrqStatus, &st)) ok = false;
    if (ok && (st == kSwIrqBusDead || (st & ~kSwIrqAll))) {IOLog("K-btd SW IRQ status %08x\n", st); fatal("BGF: the bus has gone away"); ok = false;}
    if (ok && st) {
        wr(kBgfSwIrqReset, st & kSwIrqAll, "SW_IRQ_RESET", false);
        (void)rdv(kBgfSwIrqStatus);
    }
    conn_sleep();
    gQuiet = q;
    if (verbose || (st & ~kSwIrqFw2Ap)) IOLog("K-btd SW IRQ status %08x\n", st);
    if (ok && (st & (kSwIrqSubsys | kSwIrqChip))) {
        IOLog("K-btd MCU pc %08x\n", rdv(kCsrMcuPc));
        fatal(st & kSwIrqSubsys ? "BGF: firmware assert" : "BGF: the firmware asks for a whole connsys reset");
        ok = false;
    }
    return ok;
}
// One whole H:4 frame into the H2C ring + doorbell, or nothing (the ring is full). Unchanged store order (0086).
// Returns 1 sent, 0 no room, -1 fatal.
int tx_try(const uint8_t *data, uint32_t len) {
    if (!gRunning || gDead || len >= kBufSize) return -1;
    const uint32_t pop = ring_r32(kFwCtrl + kCtrlRxPop);
    if (pop >= kBufSize) {IOLog("K-btd BEIF to-chip position %u\n", pop); fatal("BEIF: the firmware has lost its place"); return -1;}
    if ((pop + kBufSize - gTxPush - 1) % kBufSize < len) return 0;
    for (uint32_t i = 0; i < len; i++) gRing[kH2c + (gTxPush + i) % kBufSize] = data[i];
    __asm__ volatile("dsb sy" ::: "memory");
    gTxPush = (gTxPush + len) % kBufSize;
    ring_w32(kHostCtrl + kCtrlTxPush, gTxPush);
    (void)ring_r32(kHostCtrl + kCtrlTxPush);
    __asm__ volatile("dsb sy" ::: "memory");
    const bool q = gQuiet; gQuiet = true;
    const bool ok = wr(kBgfMcuCirq, kMcuCirqWake, "BGF_MCUCIRQ doorbell", false);
    gQuiet = q;
    bump(kStTx, (int32_t)len);
    return ok ? 1 : -1;
}
bool tx_frame(const uint8_t *data, uint32_t len) {   // bring-up: wait 1 s for room, as the probe
    const uint64_t t0 = now_ms();
    for (;;) {
        if (late()) return false;
        const int r = tx_try(data, len);
        if (r) return r > 0;
        if (now_ms() - t0 > 1000) {ring_check("full"); fatal("BEIF: the firmware does not read"); return false;}
        IOSleep(1);
    }
}
bool wait_answer(unsigned ms, const char *what) {
    const uint64_t t0 = now_ms();
    uint64_t lastIrq = t0;
    while (!gDead) {
        rx_drain();
        if (gWant.got) {IOLog("K-btd %s answered after %llu ms: status %u, %u bytes\n", what, now_ms() - t0, gWant.status, gWant.len); return true;}
        if (now_ms() - lastIrq >= 20) {lastIrq = now_ms(); if (!sw_irq_check(false)) break;}
        if (now_ms() - t0 >= ms || late()) {
            bump(kStTimeouts);
            IOLog("K-btd %s timed out (%u ms)\n", what, ms);
            ring_check("after timeout");
            IOLog("K-btd MCU pc %08x LPCTL %08x\n", rdv(kCsrMcuPc), rdv(kCsrBgfLpctl));
            return false;
        }
        IOSleep(1);
    }
    return false;
}
bool hci_cmd(uint16_t op, const uint8_t *par, uint8_t plen, unsigned ms, const char *what) {
    uint8_t f[4 + 255];
    f[0] = kH4Cmd; f[1] = (uint8_t)op; f[2] = (uint8_t)(op >> 8); f[3] = plen;
    for (unsigned i = 0; i < plen; i++) f[4 + i] = par[i];
    gWant = {}; gWant.kind = 1; gWant.opcode = op;
    IOLog("K-btd HCI %s (%04x, %u bytes)\n", what, op, plen);
    if (!tx_frame(f, 4u + plen)) return false;
    return wait_answer(ms, what);
}
bool wmt(uint8_t op, uint8_t flag, const uint8_t *data, uint8_t dlen, unsigned ms, const char *what) {
    uint8_t p[5 + 64];
    if (dlen > 64) return false;
    p[0] = kWmtDirHost; p[1] = op; p[2] = (uint8_t)(dlen + 1); p[3] = 0; p[4] = flag;
    for (unsigned i = 0; i < dlen; i++) p[5 + i] = data[i];
    uint8_t f[4 + sizeof p];
    f[0] = kH4Cmd; f[1] = (uint8_t)kOpWmt; f[2] = (uint8_t)(kOpWmt >> 8); f[3] = (uint8_t)(5 + dlen);
    for (unsigned i = 0; i < 5u + dlen; i++) f[4 + i] = p[i];
    gWant = {}; gWant.kind = 2; gWant.wmtOp = op;
    IOLog("K-btd WMT %s (op %#x flag %u, %u bytes)\n", what, op, flag, dlen);
    if (!tx_frame(f, 4u + 5u + dlen)) return false;
    return wait_answer(ms, what);
}

// ---- bring-up steps (probe v111b, unchanged but for: no dry run, no OFF/PDN, VER keeps the controller address) --------------------
bool step_add() {
    if (!(gRadios & kRadioBitWifi)) {IOLog("K-btd ADD: BT was the radio of the connsys S2 sequence (radios %#x): nothing to add\n", gRadios); return true;}
    const uint64_t curr = gRadios, next = gRadios | kRadioBitBt;
    mark("SIP conninfra_wakeup (add BT next to Wi-Fi)");
    if (sip("conninfra_wakeup", kOpConninfraWakeup, 0, 0)) {IOLog("K-btd ADD: conninfra_wakeup failed, stop\n"); return false;}
    struct Op {const char *name; uint64_t op, a2, a3;};
    const Op ops[] = {{"a_die_cfg", kOpAdie, curr, next}, {"subsys_status_update", kOpStatusUpdate, 1, kRadioBt},
                      {"spi_master_cfg", kOpSpiMaster, curr, next}, {"low_power_setting", kOpLowPower, curr, next}};
    bool ok = true;
    for (const Op &o : ops) if (ok && sip(o.name, o.op, o.a2, o.a3)) {IOLog("K-btd ADD: %s failed\n", o.name); ok = false;}
    if (sip("conninfra_sleep", kOpConninfraSleep, 0, 0)) {IOLog("K-btd ADD: conninfra_sleep failed\n"); ok = false;}
    if (ok) gRadios = (unsigned)next;
    return ok;
}
bool step_ring() {
    if (!gRing) {
        if (gMapped + kRingSize > kMapBudget) {IOLog("K-btd RING: map budget\n"); return false;}
        gRing = (volatile uint8_t *)ml_io_map(kRingPa, kRingSize);
        if (!gRing) {IOLog("K-btd RING: ml_io_map %08lx+%#x failed\n", (unsigned long)kRingPa, kRingSize); return false;}
        gMapped += kRingSize;
    }
    ring_reset("before the MCU starts");
    gRingUp = true;
    return ring_check("after reset");
}
bool slp_release(const char *name, vm_offset_t ctl) {
    IOLog("K-btd PWR %s sleep protection off\n", name);
    return rmw(ctl, kSlpRxEn, 0, "SLP RX_EN off") && poll(ctl + 4, kSlpRxAck, 0, 100, 500, "receive sleep protection") &&
           rmw(ctl, kSlpTxEn, 0, "SLP TX_EN off") && poll(ctl + 4, kSlpTxAck, 0, 100, 500, "transmit sleep protection");
}
bool step_pwr() {
    mark("WAKEUP_BT + conninfra version");
    if (!conn_wake()) return false;
    IOLog("K-btd PWR before: BGF_PWR_CTL %08x CPU_SW_RST %08x OFF_PWR_ACK %08x BT_PWRCTLCR0 %08x C2B %08x/%08x B2C %08x/%08x "
          "EMI_CTL_BT %08x SW_IRQ %08x\n", rdv(kRguBgfPwrCtl), rdv(kRguBgfCpuSwRst), rdv(kRguBgfOffPwrAck), rdv(kCfgBtPwrctlcr0),
          rdv(kCfgConn2BtSlp), rdv(kCfgConn2BtSlp + 4), rdv(kCfgBt2ConnSlp), rdv(kCfgBt2ConnSlp + 4), rdv(kCfgEmiCtlBt),
          rdv(kBgfSwIrqStatus));
    if (!rmw(kRguBgfCpuSwRst, 1, 0, "BGF CPU reset")) return false;
    uint32_t v;
    if (!rd(kRguBgfPwrCtl, &v)) return false;
    mark("BGF top power on (BGF_PWR_CTL key 0x4254)");
    if (!wr(kRguBgfPwrCtl, (v & ~(kPwrKeyMask | kPwrEn)) | kPwrKey | kPwrEn, "BGF_PWR_CTL")) return false;
    if (!(rdv(kRguBgfPwrCtl) & kPwrEn)) {IOLog("K-btd PWR: BGF_PWR_CTL bit 7 did not take\n"); return false;}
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
    IOLog("K-btd PWR BGF IP version %08x (want %08x)\n", ver, kBgfIpVal);
    if (ver != kBgfIpVal) {gBgfOk = false; return false;}
    return true;
}
bool step_rom() {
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
    for (; i < 100; i++) {
        if (rdv(kCfgVersion) != kConnIpVal) {IOLog("K-btd ROM: conninfra stopped answering\n"); gBgfOk = false; return false;}
        if (bus_timed_out()) return false;
        idle = rdv(kBgfMcuSwDbgCtl);
        if (idle == kRomDone) break;
        IOSleep(5);
    }
    if (i == 100) {
        bump(kStTimeouts);
        IOLog("K-btd ROM NOT done: SW_DBG_CTL %08x, pc %08x\n", idle, rdv(kBgfDbgData));
        gBgfOk = false;
        return false;
    }
    IOLog("K-btd ROM done after %u polls, pc %08x\n", i, rdv(kBgfDbgData));
    rmw(kBgfSwIrqReset, 0, kSwIrqFwLog, "SW_IRQ_RESET FW_LOG", false);
    rmw(kBgfSwIrqReset, 0, kSwIrqSubsys, "SW_IRQ_RESET SUBSYS", false);
    conn_sleep();
    ring_reset("after the ROM");
    log_fw_version("after ROM");
    return ring_check("after ROM");
}
bool step_own() {
    const uint64_t t0 = now_ms();
    uint32_t lp = 0;
    for (unsigned i = 0;; i++) {
        if (!(i % 16)) {const bool q = gQuiet; gQuiet = i > 0; wr(kCsrBgfLpctl, kClrFwOwn, "BGF_LPCTL CLR_FW_OWN", false); gQuiet = q;}
        if (!rd(kCsrBgfLpctl, &lp)) return false;
        if (!(lp & kOwnerSync)) break;
        if (now_ms() - t0 > 2000) {bump(kStTimeouts); IOLog("K-btd OWN: no driver own: %08x, MCU pc %08x\n", lp, rdv(kCsrMcuPc)); return false;}
        IOSleep(1);
    }
    IOLog("K-btd OWN driver own after %llu ms: LPCTL %08x\n", now_ms() - t0, lp);
    return wr(kCsrBgfIrqStat, kIrqFwOwn, "BGF_IRQ_STAT fw-own clear", false);
}
bool step_irq() {
    if (!sw_irq_check(true)) return false;
    if (!ring_check("before the first command")) return false;
    gRunning = true;
    IOLog("K-btd IRQ path armed (polled), ring of %u bytes each way\n", kBufSize);
    return true;
}
bool step_wmt() {
    static const uint8_t antNone[2] = {0, 0};
    if (!wmt(kWmtAnt, 0, antNone, 2, 2000, "antenna") || gWant.status)
        IOLog("K-btd WMT antenna: no answer or status %u (goes on)\n", gWant.status);
    if (gDead) return false;
    const uint8_t on = 1;
    mark("WMT function on (the firmware calibrates)");
    if (!wmt(kWmtFuncCtrl, 0, &on, 1, 10000, "function on")) return false;
    IOLog("K-btd WMT function on: status %u\n", gWant.status);
    if (gWant.status) return false;
    gFuncOn = true;
    clock_sec_t s; clock_usec_t us; clock_get_calendar_microtime(&s, &us);
    uint8_t utc[8];
    for (unsigned b = 0; b < 4; b++) {utc[b] = (uint8_t)((uint32_t)s >> (8 * b)); utc[4 + b] = (uint8_t)((uint32_t)us >> (8 * b));}
    if (!wmt(kWmtMisc, 2, utc, 8, 2000, "UTC")) IOLog("K-btd WMT UTC: no answer (goes on)\n");
    const uint8_t screenOn = 1;
    if (!gDead && !wmt(kWmtMisc, 3, &screenOn, 1, 2000, "screen state")) IOLog("K-btd WMT screen state: no answer (goes on)\n");
    if (!gDead && wmt(kWmtRfCal, 3, nullptr, 0, 2000, "calibration result") && gWant.len >= 11)
        IOLog("K-btd WMT calibration: status %u, sub %u, %u bytes\n", gWant.status, gWant.data[0], (unsigned)(gWant.data[5] | gWant.data[6] << 8));
    else if (!gDead) IOLog("K-btd WMT calibration: no word (goes on)\n");
    return !gDead;
}
bool step_rst() {
    return hci_cmd(kOpReset, nullptr, 0, 2000, "HCI_Reset") && gWant.status == 0;
}
bool valid_addr(const uint8_t *a) {
    bool zero = true, ones = true;
    for (unsigned i = 0; i < 6; i++) {zero = zero && !a[i]; ones = ones && a[i] == 0xff;}
    return !zero && !ones;
}
bool step_ver() {
    if (!hci_cmd(kOpReadLocalVer, nullptr, 0, 2000, "Read_Local_Version_Information")) return false;
    if (gWant.status || gWant.len < 8) {IOLog("K-btd local version: status %u, %u bytes\n", gWant.status, gWant.len); return false;}
    const uint8_t *d = gWant.data;
    const unsigned hciVer = d[0], hciRev = d[1] | d[2] << 8, lmpVer = d[3], manuf = d[4] | d[5] << 8, lmpSub = d[6] | d[7] << 8;
    IOLog("K-btd HCI version %u rev %04x, LMP version %u subversion %04x, manufacturer %u (MediaTek = 70)\n", hciVer, hciRev, lmpVer,
          lmpSub, manuf);
    snprintf(gLabel, sizeof gLabel, "MT6897 HCI %u rev %04x LMP %04x", hciVer, hciRev, lmpSub);
    if (!hci_cmd(kOpReadBdAddr, nullptr, 0, 2000, "Read_BD_ADDR")) return false;
    gCtrlAddrOk = gWant.status == 0 && gWant.len >= 6 && valid_addr(gWant.data);
    if (gCtrlAddrOk) for (unsigned i = 0; i < 6; i++) gCtrlAddr[5 - i] = gWant.data[i];   // HCI is little-endian; the registry wants MSB first
    wipe(gWant.data, sizeof gWant.data);
    wipe(gAsm, sizeof gAsm);
    IOLog("K-btd controller BD_ADDR: status %u, %s (value not logged)\n", gWant.status, gCtrlAddrOk ? "usable" : "zero/absent");
    return true;   // (an unusable controller address is not a bring-up failure)
}

// ---- the BD address (never logged) -----------------------------------------------------------------------------------------------
// Registry order (local-mac-address) is MSB first, as Wi-Fi's IOMACAddress and 16.5's HakiosBluetoothAddress (Wi-Fi bytes + 1
// on [5]). bluetoothd then sends 0xFC01 with the HCI little-endian form; that reaches the chip unchanged (0xFC1A takes the same
// bdaddr_t). UNVERIFIED: the byte order bluetoothd reads local-mac-address in (16.5 used this order and paired).
const char *pick_address(uint8_t out[6], bool atStart) {
    if (!(gBits & kBitCtrlAddr)) {
        if (hakios_bt_addr_len == 6 && valid_addr(hakios_bt_addr) && !(hakios_bt_addr[0] & 1)) {
            for (unsigned i = 0; i < 6; i++) out[i] = hakios_bt_addr[i];
            return "private bt-addr";
        }
        if (hakios_wifi_nvram_len >= 2048 && hakios_wifi_nvram_len <= 8192) {
            const uint8_t *mac = hakios_wifi_nvram + 4;
            if (!(mac[0] & 1) && valid_addr(mac)) {
                for (unsigned i = 0; i < 6; i++) out[i] = mac[i];
                out[5] = (uint8_t)(out[5] + 1);   // MT6768 16.5 rule (no carry)
                return "Wi-Fi + 1";
            }
        }
    }
    if (atStart && gCtrlAddrOk) {
        for (unsigned i = 0; i < 6; i++) out[i] = gCtrlAddr[i];
        return "controller";
    }
    return nullptr;
}
void publish_address(bool atStart) {
    if (gAddrSet) return;
    uint8_t a[6];
    const char *src = pick_address(a, atStart);
    if (!src) {IOLog("K-btd no BD address source yet (bluetoothd would self-generate one)\n"); return;}
    for (unsigned i = 0; i < 6; i++) gAddr[i] = a[i];
    gAddrSet = true;
    HakiosBluetoothAddress(a);
    wipe(a, 6);
    IOLog("K-btd BD address from %s published (value not logged)\n", src);
}

// ---- the bridge (worker thread only) -------------------------------------------------------------------------------------------------
// Host side H4 assembler: a linear buffer of bytes taken from the transport.
constexpr uint32_t kHostMax = 4 + 4096 + 1;   // bluetoothd writes one packet of <= 4096 B incl. the type byte
uint8_t gHost[kHostMax + 1024];
uint32_t gHostLen;
uint8_t gPend[kHostMax];   // one frame for the chip that did not fit yet
uint32_t gPendLen;
uint64_t gPendSince;
uint8_t gInt[16];          // our own frame for the chip (0xFC1A re-apply / self-test Reset), sent before gPend
uint32_t gIntLen;
enum IntKind : uint8_t {kIntNone, kIntReapply, kIntSelfReset, kIntScanOff, kIntScanRetry};
uint8_t gScanEn[2]; bool gScanEnSet;   // v114n: bluetoothd's last LE_Set_Scan_Enable parameters
IntKind gIntKind;
uint64_t gIntSince;
uint8_t gHeld[8];          // the held HCI_Reset Command Complete (04 0e 04 01 03 0c 00): 7 bytes
uint32_t gHeldLen;
bool gXlat;                // a host 0xFC01 went out as 0xFC1A; its answer is due
uint64_t gXlatSince;
uint8_t gHostAddr[6];      // what bluetoothd wrote with 0xFC01 (HCI order). Never logged.
bool gHostAddrSet;
uint8_t gFce2Sub;
unsigned gCmdsLogged, gEvLogged, gVendorDropLogged;
uint16_t gVscSeen[64];
unsigned gNVscSeen;
bool gCmdsBitmapLogged;
uint32_t gSession;
// v114k: the last 16 host commands of a session (opcode, parameter length, first parameter byte, local or not), said when the session
// ends, so the command bluetoothd gave up after is in the log whatever the log cap
struct LastOp {uint16_t op; uint8_t plen, p0; bool local; uint32_t ms;};
LastOp gLast[16];
unsigned gLastN;
uint64_t gLastTraffic, gLastSelf;

const char *addr_note(uint16_t op) {return op == kOpBcmWriteBdAddr ? " (address not logged)" : "";}
void log_cmd(uint16_t op, uint8_t plen, const char *what) {
    if (gCmdsLogged < 64 || (gBits & kBitTrace)) {
        gCmdsLogged++;
        IOLog("K-btd host cmd %04x plen %u -> %s%s\n", op, plen, what, addr_note(op));
    }
}
uint8_t vsc_reply_len(uint16_t op) {   // 16.5 skel_quirks (MT6631), the starting table; 17.7.11's needs are UNVERIFIED
    if (op == kOpBcmFd48) return 1;
    if (op == kOpBcmFce2) {
        if (gFce2Sub == 0x15 || gFce2Sub == 0x36) return 16;
        // v114p: 17.7.11 bluetoothd (bcm_vsc.c) parsers, no sub-command echo (sub 0x1e works with 0 bytes):
        // 0x0d _BCM_OlympicReadProfilingStats reads four uint16 (assert "NumReadBytesAvail >= 2" -> abort with fewer);
        // 0x05 / 0x0a read one byte
        if (gFce2Sub == 0x0d) return 8;
        if (gFce2Sub == 0x05 || gFce2Sub == 0x0a) return 1;
        return 0;
    }
    if (op == kOpBcmFd1b) return 64;
    return 0;   // incl. 0xFCE9: data there left 16.5's next command unsent
}
void vsc_local(uint16_t op, const uint8_t *par, uint8_t plen) {
    if (op == kOpBcmFce2) {   // v114o: each new sub-command once
        gFce2Sub = plen ? par[0] : 0xff;
        static uint32_t seen[8];
        if (!(seen[gFce2Sub >> 5] & (1u << (gFce2Sub & 31)))) {
            seen[gFce2Sub >> 5] |= 1u << (gFce2Sub & 31);
            IOLog("K-btd fce2 sub %02x plen %u par %02x %02x %02x %02x -> %u bytes\n", gFce2Sub, plen, plen > 1 ? par[1] : 0, plen > 2 ? par[2] : 0, plen > 3 ? par[3] : 0, plen > 4 ? par[4] : 0, vsc_reply_len(op));
        }
    }
    const uint8_t n = vsc_reply_len(op);
    uint8_t data[64] = {};
    if (op == kOpBcmFd1b) data[0] = 0x51;   // 16.5: "the table's number (a guess that bluetoothd took)"
    up_cc(op, 0, data, n);
    bump(kStVscLocal);
    bool seen = false;
    for (unsigned i = 0; i < gNVscSeen; i++) seen = seen || gVscSeen[i] == op;
    if (!seen && gNVscSeen < 64) {
        gVscSeen[gNVscSeen++] = op;
        if (op == kOpBcmFce2) IOLog("K-btd VSC %04x (sub %02x, plen %u) answered locally: status 0, %u bytes\n", op, gFce2Sub, plen, n);
        else IOLog("K-btd VSC %04x (plen %u) answered locally: status 0, %u bytes\n", op, plen, n);
    }
}
bool make_fc1a(const uint8_t addr[6]) {   // into gInt; false if gInt is busy
    if (gIntLen) return false;
    gInt[0] = kH4Cmd; gInt[1] = (uint8_t)kOpMtkSetBdAddr; gInt[2] = (uint8_t)(kOpMtkSetBdAddr >> 8); gInt[3] = 6;
    for (unsigned i = 0; i < 6; i++) gInt[4 + i] = addr[i];
    gIntLen = 10;
    return true;
}
void release_held(const char *why) {
    if (!gHeldLen) return;
    up_put(gHeld, gHeldLen);
    bump(kStEvUp);
    gHeldLen = 0;
    if (gBits & kBitTrace) IOLog("K-btd HCI_Reset completion released (%s)\n", why);
}
// A whole host frame (type byte first). Commands go through the vendor filter; data goes to the chip as it is.
// Called only while gPend is empty (host_pump); fills gPend, or answers locally and leaves it empty.
void host_frame(const uint8_t *f, uint32_t n) {
    if (f[0] == kH4Cmd) {
        const uint16_t op = (uint16_t)(f[1] | f[2] << 8);
        const uint8_t plen = f[3];
        bump(kStHostCmd);
        if (op == 0x200c && plen == 2) {gScanEn[0] = f[4]; gScanEn[1] = f[5]; gScanEnSet = true;}   // v114n
        gLast[gLastN++ % 16] = {op, plen, (uint8_t)(plen && op != kOpBcmWriteBdAddr ? f[4] : 0), is_vendor(op), (uint32_t)now_ms()};   // v114k
        if (is_vendor(op)) {
            if (op == kOpBcmWriteBdAddr && plen == 6) {
                for (unsigned i = 0; i < 6; i++) gHostAddr[i] = f[4 + i];
                gHostAddrSet = true;
                // as 0xFC1A on the pending path (the chip has its own queue; gPend is free: the caller checked)
                gPend[0] = kH4Cmd; gPend[1] = (uint8_t)kOpMtkSetBdAddr; gPend[2] = (uint8_t)(kOpMtkSetBdAddr >> 8); gPend[3] = 6;
                for (unsigned i = 0; i < 6; i++) gPend[4 + i] = f[4 + i];
                gPendLen = 10; gPendSince = now_ms();
                gXlat = true; gXlatSince = now_ms();
                bump(kStXlat);
                log_cmd(op, plen, "translated to fc1a");
                return;
            }
            log_cmd(op, plen, "answered locally");
            vsc_local(op, f + 4, plen);
            return;
        }
        log_cmd(op, plen, "controller");
        bump(kStFwdCmd);
        if (op == 0x200b && plen == 7) {   // v114l: MT6897 answers bluetoothd's LE_Set_Scan_Parameters with 0x12; keep it in range
            static unsigned said;
            uint8_t *q = (uint8_t *)f + 4;
            const unsigned iv = q[1] | q[2] << 8, wn = q[3] | q[4] << 8;
            if (said++ < 3) IOLog("K-btd 200b params: type %u interval %u window %u own %u filter %u\n", q[0], iv, wn, q[5], q[6]);
            if (q[5] > 1) q[5] = 1;                       // RPA own-address types need controller privacy
            if (q[6] > 1) q[6] &= 1;                      // extended filter policies
            if (wn > iv) {q[3] = q[1]; q[4] = q[2];}      // window never above the interval
        }
    } else {
        bump(kStDataDown);
    }
    for (uint32_t i = 0; i < n; i++) gPend[i] = f[i];
    gPendLen = n; gPendSince = now_ms();
}
uint32_t host_need(const uint8_t *h, uint32_t have) {   // total frame length incl. type byte, 0 = header incomplete
    const uint8_t t = h[0];
    const uint32_t hl = t == kH4Cmd ? 4 : t == kH4Sco ? 4 : 5;
    if (have < hl) return 0;
    if (t == kH4Cmd) return 4 + h[3];
    if (t == kH4Sco) return 4 + h[3];
    if (t == kH4Iso) return 5 + ((uint32_t)(h[3] | h[4] << 8) & 0x3fff);
    return 5 + (uint32_t)(h[3] | h[4] << 8);   // ACL
}
void host_drop(uint32_t n, const char *why) {
    static unsigned said;
    if (said++ < 8) IOLog("K-btd host stream: %s, %u bytes dropped\n", why, n);
    bump(kStHostDrop, (int32_t)n);
    for (uint32_t i = n; i < gHostLen; i++) gHost[i - n] = gHost[i];
    gHostLen -= n;
}
// Take host bytes and turn at most one frame into gPend.
void host_pump() {
    if (gPendLen) return;
    if (gHostLen < sizeof gHost) gHostLen += hbt_transport_tx_take(gHost + gHostLen, (uint32_t)sizeof gHost - gHostLen);
    while (gHostLen && !gPendLen) {
        const uint8_t t = gHost[0];
        if (t != kH4Cmd && t != kH4Acl && t != kH4Sco && t != kH4Iso) {host_drop(1, "unknown H4 type byte"); continue;}
        const uint32_t need = host_need(gHost, gHostLen);
        if (!need) return;
        if (need > kHostMax) {host_drop(1, "frame longer than 4101 bytes"); continue;}
        if (need > gHostLen) return;
        host_frame(gHost, need);
        for (uint32_t i = need; i < gHostLen; i++) gHost[i - need] = gHost[i];
        gHostLen -= need;
        gLastTraffic = now_ms();
    }
}
// Our own frame first, then the host's. A frame that waits more than 1 s for room = the firmware does not read: fatal.
void tx_pump() {
    if (gIntLen) {
        const int r = tx_try(gInt, gIntLen);
        if (r > 0) {gIntLen = 0; gIntSince = now_ms();}
        else if (r < 0) return;
        else if (now_ms() - gIntSince > 1000) {ring_check("full"); fatal("BEIF: the firmware does not read"); return;}
        else return;
    }
    if (gPendLen) {
        const int r = tx_try(gPend, gPendLen);
        if (r > 0) {gPendLen = 0; gLastTraffic = now_ms();}
        else if (r == 0 && now_ms() - gPendSince > 1000) {ring_check("full"); fatal("BEIF: the firmware does not read");}
    }
}
// Controller -> host, one whole packet (p without the type byte).
void bridge_packet(uint8_t type, uint8_t *p, uint32_t len) {
    gLastTraffic = now_ms();
    if (type != kH4Evt) {up_put2(type, p, len); bump(kStDataUp); return;}
    const uint8_t code = p[0], plen = p[1];
    uint8_t *q = p + 2;
    if (gBits & kBitTrace) IOLog("K-btd event %02x, %u bytes\n", code, plen);
    if (code == kEvWmt || code == kEvVendor) {
        bump(kStEvDrop);
        if (gVendorDropLogged++ < 8) IOLog("K-btd vendor event %02x (%u bytes) not forwarded\n", code, plen);
        return;
    }
    uint16_t op = 0;
    uint8_t status = 0;
    const bool cc = code == kEvCmdComplete && plen >= 4, cs = code == kEvCmdStatus && plen >= 4;
    if (cc) {op = (uint16_t)(q[1] | q[2] << 8); status = q[3];}
    if (cs) {op = (uint16_t)(q[2] | q[3] << 8); status = q[0];}
    if (cc || cs) {
        if (op == kOpReset && gIntKind == kIntSelfReset) {   // our self-test Reset (SELF is for runs without bluetoothd)
            gIntKind = kIntNone;
            IOLog("K-btd self-test HCI_Reset: %s status %u\n", cc ? "complete" : "command status", status);
            return;
        }
        if (op == kOpMtkSetBdAddr) {
            if (gIntKind == kIntReapply) {   // our re-apply after a Reset: swallowed, then the Reset completion goes out
                gIntKind = kIntNone;
                static unsigned said;
                if (said++ < 4 || status) IOLog("K-btd address re-applied after HCI_Reset: fc1a status %u\n", status);
                release_held("fc1a answered");
                return;
            }
            if (gXlat) {   // bluetoothd's 0xFC01, translated
                gXlat = false;
                IOLog("K-btd fc01 -> fc1a answered: %s status %u (fc01 answered with status 0)\n", cc ? "complete" : "command status", status);
                up_cc(kOpBcmWriteBdAddr, 0, nullptr, 0);
                return;
            }
            IOLog("K-btd late fc1a answer (status %u) dropped\n", status);
            return;
        }
        if (is_vendor(op)) {IOLog("K-btd completion for vendor command %04x not sent by bluetoothd: dropped\n", op); return;}
        if (op == 0x200c && (gIntKind == kIntScanOff || gIntKind == kIntScanRetry)) {   // v114n: our own scan off / retry
            const bool retry = gIntKind == kIntScanRetry;
            gIntKind = kIntNone;
            static unsigned said;
            if (said++ < 6) IOLog("K-btd 200c %s: status %#x\n", retry ? "retry" : "scan off", status);
            if (!retry && !gIntLen) {   // now the host's own 200c again
                gInt[0] = kH4Cmd; gInt[1] = 0x0c; gInt[2] = 0x20; gInt[3] = 2; gInt[4] = gScanEn[0]; gInt[5] = gScanEn[1];
                gIntLen = 6; gIntKind = kIntScanRetry; gIntSince = now_ms();
                return;
            }
            up_cc(0x200c, 0, nullptr, 0);   // the retry's answer (or no room for it): bluetoothd gets done either way
            return;
        }
        if (op == 0x200c && status == 0x0c && gScanEnSet && gScanEn[0] && !gIntLen && gIntKind == kIntNone) {
            // v114n: MT6897 refuses bluetoothd's LE_Set_Scan_Enable(1) with Command Disallowed (bluetoothd restarts every 11 s);
            // Linux treats 0x0c as "scan state", so turn scanning off first and send the host's command once more
            gInt[0] = kH4Cmd; gInt[1] = 0x0c; gInt[2] = 0x20; gInt[3] = 2; gInt[4] = 0; gInt[5] = 0;
            gIntLen = 6; gIntKind = kIntScanOff; gIntSince = now_ms();
            return;
        }
        if (op == 0x200c && status) {   // v114n: anything else refused: answered as done
            static unsigned said;
            if (said++ < 2) IOLog("K-btd 200c refused (status %#x): answered as done\n", status);
            up_cc(0x200c, 0, nullptr, 0);
            return;
        }
        if (op == 0x200b && status) {   // v114m (status was 0x0c, Command Disallowed) / v114l: still refused after the range fix: answered as done (bluetoothd restarts otherwise)
            static unsigned said;
            if (said++ < 2) IOLog("K-btd 200b refused by the controller (status %#x): answered as done\n", status);
            up_cc(0x200b, 0, nullptr, 0);
            return;
        }
        if (op == kOpErrDataReporting && status) {   // 16.5: answered as done
            static unsigned said;
            if (said++ < 2) IOLog("K-btd 0c5b refused by the controller (status %u): answered as done\n", status);
            up_cc(kOpErrDataReporting, 0, nullptr, 0);
            return;
        }
        if (op == kOpReadLocalCmds && cc && plen >= 4 + 64) {
            // v114j (notes/wireless/bluetoothd-exit1.md): MT6897 leaves octet 18 bit 3 (Write_Default_Erroneous_Data_Reporting,
            // 0x0c5b) clear; bluetoothd's last init step then refuses to send 0c5b (status 628), "HCI initialization failed" and
            // _exit(1). The bit is set; 0c5b is answered locally with status 0 (host side, below), as the 16.5 port did.
            q[4 + 18] |= 0x08;
            if (!gCmdsBitmapLogged) {
                gCmdsBitmapLogged = true;
                IOLog("K-btd supported commands octets 24-28: %02x %02x %02x %02x %02x%s\n", q[4 + 24], q[4 + 25], q[4 + 26], q[4 + 27],
                      q[4 + 28], (gBits & kBitLeCmds) ? " (LE bits OR-ed as 16.5)" : "");
            }
            if (gBits & kBitLeCmds) {
                static const uint8_t le[4] = {0xf7, 0xff, 0xff, 0x7f};
                for (unsigned i = 0; i < 4; i++) q[4 + 25 + i] |= le[i];
                q[4 + 24] |= 0x60;
            }
        }
        {   // v114e: every refused host command (opcode and status byte only), to find what makes bluetoothd restart
            static unsigned said;
            if (status && said++ < 60) IOLog("K-btd host cmd %04x answered: %s status %u\n", op, cc ? "complete" : "command status", status);
        }
        if (op == kOpReset && cc && plen == 4 && status == 0 && gHostAddrSet && !gHeldLen && make_fc1a(gHostAddr)) {
            for (unsigned i = 0; i < 7; i++) gHeld[i] = i ? p[i - 1] : kH4Evt;   // 04 0e 04 01 03 0c 00
            gHeldLen = 7;
            gIntKind = kIntReapply; gIntSince = now_ms();
            bump(kStReapply);
            return;
        }
    }
    if (code == kEvHwError) IOLog("K-btd Hardware Error event, code %02x (forwarded)\n", plen ? q[0] : 0xff);
    if (gEvLogged < 16 && !cc && !cs && !(gBits & kBitTrace)) {gEvLogged++; IOLog("K-btd event %02x, %u bytes\n", code, plen);}
    up_put2(kH4Evt, p, len);
    bump(kStEvUp);
}
void bridge_timers() {
    const uint64_t now = now_ms();
    if (gIntKind == kIntReapply && !gIntLen && now - gIntSince > 500) {
        gIntKind = kIntNone;
        bump(kStTimeouts);
        IOLog("K-btd fc1a re-apply not answered in 500 ms\n");
        release_held("timeout");
    }
    if (gIntKind == kIntSelfReset && !gIntLen && now - gIntSince > 2000) {
        gIntKind = kIntNone;
        bump(kStTimeouts);
        IOLog("K-btd self-test HCI_Reset not answered in 2 s\n");
    }
    if ((gIntKind == kIntScanOff || gIntKind == kIntScanRetry) && !gIntLen && now - gIntSince > 1000) {   // v114n
        gIntKind = kIntNone;
        bump(kStTimeouts);
        IOLog("K-btd own 200c not answered in 1 s: 200c answered locally\n");
        up_cc(0x200c, 0, nullptr, 0);
    }
    if (gXlat && now - gXlatSince > 2000) {
        gXlat = false;
        bump(kStTimeouts);
        IOLog("K-btd fc1a (from fc01) not answered in 2 s: fc01 answered locally\n");
        up_cc(kOpBcmWriteBdAddr, 0, nullptr, 0);
    }
    if ((gBits & kBitSelfTest) && gIntKind == kIntNone && !gIntLen && now - gLastSelf >= 30000 && !hbt_transport_active()) {
        gLastSelf = now;
        gInt[0] = kH4Cmd; gInt[1] = (uint8_t)kOpReset; gInt[2] = (uint8_t)(kOpReset >> 8); gInt[3] = 0;
        gIntLen = 4; gIntKind = kIntSelfReset; gIntSince = now;
    }
}
void new_session() {   // bluetoothd went away: nothing half-done of the old client survives
    gHostLen = 0;
    if (gPendLen && gPend[0] != kH4Cmd) gPendLen = 0;   // (a command already taken still goes out; its answer is dropped)
    gHeldLen = 0;
    if (gIntKind == kIntReapply) gIntKind = kIntNone;
    gXlat = false;
    gHostAddrSet = false;
    gFce2Sub = 0;
    gUpHead = gUpLen = 0;
    IOLog("K-btd client session ended: bridge state cleared\n");
    {   // v114k: the session's last host commands (L = answered locally, C = to the controller)
        char line[16 * 24 + 64]; unsigned used = 0;
        const unsigned n = gLastN < 8 ? gLastN : 8;   // v114o: 8 fit one IOLog line
        for (unsigned i = 0; i < n && used + 24 < sizeof line; i++) {
            const LastOp &o = gLast[(gLastN - n + i) % 16];
            used += (unsigned)snprintf(line + used, sizeof line - used, " %04x/%u/%02x%c", o.op, o.plen, o.p0, o.local ? 'L' : 'C');
        }
        line[used] = 0;
        IOLog("K-btd session's last host cmds (op/plen/p0, L local, C chip), last at %u ms, end at %u ms:%s\n", n ? gLast[(gLastN - 1) % 16].ms : 0, (unsigned)now_ms(), line);
        gLastN = 0;
    }
}

// ---- worker ----------------------------------------------------------------------------------------------------------------------------
IOLock *gWakeLock;
bool gKicked;
volatile int gPowerReq;   // 1 = on asked (transport connect / kern.hbt_power_on)
void op_wake(void *) {
    if (!gWakeLock) return;
    IOLockLock(gWakeLock);
    gKicked = true;
    IOLockWakeup(gWakeLock, &gKicked, true);
    IOLockUnlock(gWakeLock);
}
int op_power(void *, bool on) {
    if (on) __atomic_store_n(&gPowerReq, 1, __ATOMIC_RELEASE);
    else IOLog("K-btd power off asked: the controller stays on (BGF is never powered off while CONNSYS is held)\n");
    op_wake(nullptr);
    return 0;
}
void nap(uint32_t ms) {
    IOLockLock(gWakeLock);
    if (!gKicked) {
        uint64_t deadline = 0;
        clock_interval_to_deadline(ms, kMillisecondScale, &deadline);
        (void)IOLockSleepDeadline(gWakeLock, &gKicked, deadline, THREAD_UNINT);
    }
    gKicked = false;
    IOLockUnlock(gWakeLock);
}
void worker(void *, wait_result_t) {
    uint64_t lastIrq = now_ms(), lastLine = now_ms();
    bool saidDead = false;
    for (;;) {
        if (__atomic_exchange_n(&gPowerReq, 0, __ATOMIC_ACQ_REL))
            hbt_transport_power_result(true, gDead ? EIO : 0, gLabel, 2400000);
        if (gDead) {
            if (!saidDead) {
                saidDead = true;
                gRunning = false;
                hbt_transport_power_result(true, EIO, gLabel, 2400000);   // the client sees EIO on its next sync
                IOLog("K-btd the controller is dead: no more doorbells (no recovery in this version)\n");
            }
            IOSleep(100);
            continue;
        }
        const uint32_t s = hbt_transport_session();
        if (s != gSession) {gSession = s; new_session();}
        host_pump();
        tx_pump();
        host_pump();                   // (a frame that went out frees gPend for the next one at once)
        tx_pump();
        rx_drain();
        bridge_timers();
        tx_pump();
        up_flush();
        const uint64_t now = now_ms();
        if (now - lastIrq >= gIrqMs) {lastIrq = now; sw_irq_check(false);}
        if (now - lastLine >= 30000) {
            lastLine = now;
            IOLog("K-btd carried: client %s, host cmds %d (to chip %d, local VSC %d, fc01 %d, re-apply %d), events up %d, data up %d "
                  "down %d, vendor events dropped %d, host drops %d, up drops %d, timeouts %d, bytes %d/%d\n",
                  hbt_transport_active() ? "yes" : "no", mt6897_btd_stats[kStHostCmd], mt6897_btd_stats[kStFwdCmd],
                  mt6897_btd_stats[kStVscLocal], mt6897_btd_stats[kStXlat], mt6897_btd_stats[kStReapply], mt6897_btd_stats[kStEvUp],
                  mt6897_btd_stats[kStDataUp], mt6897_btd_stats[kStDataDown], mt6897_btd_stats[kStEvDrop], mt6897_btd_stats[kStHostDrop],
                  mt6897_btd_stats[kStUpDrop], mt6897_btd_stats[kStTimeouts], mt6897_btd_stats[kStTx], mt6897_btd_stats[kStRx]);
        }
        const bool busy = gPendLen || gIntLen || gUpLen || gHostLen || gHeldLen || now - gLastTraffic < 100;
        nap(busy ? 1 : gIdleMs);
    }
}

bool bring_up() {
    struct Step {unsigned bit; const char *name; bool (*fn)();};
    const Step chain[] = {{0x002, "ADD", step_add}, {0x004, "RING", step_ring}, {0x008, "PWR", step_pwr}, {0x010, "ROM", step_rom},
                          {0x020, "OWN", step_own}, {0x040, "IRQ", step_irq}, {0x080, "WMT", step_wmt}, {0x100, "RST", step_rst},
                          {0x200, "VER", step_ver}};
    for (const Step &st : chain) {
        if (late()) {mt6897_btd_stats[kStFailed] = (int32_t)st.bit; return false;}
        IOLog("K-btd step %s t=%llu ms\n", st.name, now_ms());
        const bool ok = st.fn();
        IOLog("K-btd step %s %s t=%llu ms\n", st.name, ok ? "ok" : "FAILED", now_ms());
        if (!ok || gDead) {mt6897_btd_stats[kStFailed] = (int32_t)st.bit; return false;}
    }
    return true;
}

// v113b (reviewer): hbtd, or hwlan bit 0x100 standing for hbtd bit 1 (the boot-args are at their 1000-byte limit)
unsigned btd_bits() {
    unsigned bits = 0, wlan = 0;
    PE_parse_boot_argn("hbtd", &bits, sizeof bits);
    if (PE_parse_boot_argn("hwlan", &wlan, sizeof wlan) && (wlan & 0x100)) bits |= kBitStart;
    return bits;
}

}  // namespace

// Late-probe time (Mt6897ConnsysProbe.cpp mt6897_connsys_probe, hbtd bit 0x1), before userland: the address and the
// "bluetooth" service; the control too with bit EARLY. No hardware access.
extern "C" void mt6897_bt_drv_early(void) {
    const unsigned bits = btd_bits();
    if (!(bits & kBitStart) || gEarlyDone) return;
    gEarlyDone = true;
    gBits = bits;
    publish_address(false);
    HakiosBluetoothNode((bits & kBitTenc) != 0);
    if (bits & kBitEarly) hbt_transport_register();
}

// CONNSYS thread (Mt6897ConnsysProbe.cpp cs_thread): after hwlan's Wi-Fi driver (radios 0x8: BT is added) or BT-only
// (radios 0x1: S2 powered BT). Brings the controller up (about 1.5 s on v111b), then starts the worker and returns.
extern "C" bool mt6897_bt_drv_start(unsigned radios) {
    const unsigned bits = btd_bits();
    if (!(bits & kBitStart) || gStarted) return false;
    gStarted = true;
    gBits = bits;
    uint32_t v = 0;
    if (PE_parse_boot_argn("hbtd-poll", &v, sizeof v) && v >= 1 && v <= 4) gIdleMs = v;
    v = 0;
    if (PE_parse_boot_argn("hbtd-irq", &v, sizeof v) && v >= 5 && v <= 100) gIrqMs = v;
    gRadios = radios;
    gConnOk = true;   // the caller's CI step read the conninfra version and cfg-ready in this boot
    gDeadline = now_ms() + 60000;
    mt6897_btd_stats[kStPhase] = 1;
    IOLog("K-btd start bits=%#x radios=%#x poll=%u ms irq=%u ms t=%llu ms\n", bits, radios, gIdleMs, gIrqMs, now_ms());
    gWakeLock = IOLockAlloc();
    static const hbt_transport_ops ops = {nullptr, op_wake, op_power};
    if (!gWakeLock || hbt_transport_init(&ops)) {IOLog("K-btd no lock / transport init failed\n"); return false;}
    const bool ok = bring_up();
    if (!ok) {
        gRunning = false;
        conn_sleep();
        mt6897_btd_stats[kStPhase] = gDead ? 3 : 0;
        IOLog("K-btd bring-up FAILED (step %#x): no Bluetooth this boot\n", mt6897_btd_stats[kStFailed]);
        if (bits & kBitEarly) hbt_transport_power_result(true, ENXIO, gLabel, 2400000);   // a waiting client gets an error
        return false;
    }
    conn_sleep();
    if (!(bits & kBitVerbose)) gQuiet = true;
    if (!gEarlyDone) {HakiosBluetoothNode((bits & kBitTenc) != 0); gEarlyDone = true;}
    publish_address(true);
    gBridge = true;
    gLastSelf = now_ms();
    gSession = hbt_transport_session();
    mt6897_btd_stats[kStPhase] = 2;
    thread_t t;
    if (kernel_thread_start(worker, nullptr, &t) != KERN_SUCCESS) {
        IOLog("K-btd no worker thread: no Bluetooth this boot\n");
        gRunning = false;
        mt6897_btd_stats[kStPhase] = 0;
        return false;
    }
    thread_deallocate(t);
    hbt_transport_power_result(true, 0, gLabel, 2400000);   // registers com.apple.uart.sk.bluetooth if not yet
    IOLog("K-btd bridge running (t=%llu ms)\n", now_ms());
    return true;
}
