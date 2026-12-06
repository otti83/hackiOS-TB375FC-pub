// SPDX-License-Identifier: BSD-2-Clause-Patent
// HakiOS a80211 (DRAFT: not built, not run): the MT6897 Wi-Fi station as a persistent driver behind
// hakios_sta_ops (HakiosSta.c) and en0 (HakiosNet.c). Design: a80211-port.md (next to this file).
//
// Derived from package/Mt6897WifiFw.cpp v110f (the one-shot probe that, on the device, ran firmware start -> scan ->
// auth/assoc -> WPA2 4-way -> keys -> DHCP OFFER -> teardown; logs/stage2b-v110f-run1). The register and command code is the
// probe's, unchanged in values and order: WFDMA bring-up (step_rings), ROM/firmware commands (mcu_post = mcu_send), PHY
// action, firmware start + DMASHDL, NIC capability, calibration pieces, DBDC/RX filter, BSS activate, channel domain,
// scan request (1192 B), STA record (CE 0x13, 200 B), BSS info (CE 0x12, 116 B), channel privilege (CE 0x1c, 24 B),
// keys (CE 0x07, 64 B), the CT-mode TXD/TXP for host frames on TX ring 0, the RXD group walk. Sources of those values are
// the probe's (buntOS-TB375FC 0060-0066, mainline mt76); they are not repeated here.
//
// What changes against the probe (a80211-port.md section 2):
//   - one-shot chain -> functions: bring_up_locked (once), scan_locked, join_locked (auth, assoc, 4-way with the PMK from
//     Apple80211 ASSOCIATE or lx_wpa_pmk(passphrase)), leave_locked, power on/off (BSS activate/deactivate), data TX;
//   - RX: one pump (pump_locked) that drains rings 2, 0, 3 and dispatches into mailboxes (MCU answer, ROC grant, scan done,
//     management, EAPOL), the heard table, and a queue of 802.3 frames for the stack; a poll thread runs it every 5 ms
//     (hwlan-poll=<ms>), no IRQ; whoever waits (the station thread) pumps too;
//   - every wait releases the hardware lock (nap), so the network stack's transmit and the poll thread are not blocked for
//     the length of a scan or a join; an MCU answer is matched by a waiter armed BEFORE the command is kicked;
//   - TX ring 0: 128 frame slots of 2 KiB (0xa0000..0xe0000 of the mapped first MiB) instead of 16 x 4 KiB; a slot is
//     reused only after the firmware's TX-free notice (format version 3) for its current token (slot | generation << 7);
//     v112: no time-based reuse, stale generations ignored, an unparseable notice stops TX (reviewer BLOCK, v112-wlan-reviewer.txt);
//   - v112: RX drops frames with RXD1 ICV/TKIP-MIC/FCS errors and RXD2 A-MSDU/length/translation/fragment errors; the
//     stop (hwlan-stop) closes data TX and the ops first, aborts other threads' waits, takes the lock with a bound, then
//     leaves the AP, clears and confirms the DMA enable and idle, and wipes the standing PMK and key copies;
//   - 802.3 <-> 802.11: data frames FromDS with LLC/SNAP -> Ethernet (A1, A3, type); Ethernet -> data ToDS + LLC/SNAP;
//     protected frames with hardware CCMP exactly as the probe's DHCP (FC Protected + TXD3 PROTECT_FRAME, no IV) and as its
//     RX (RXD1 SEC_MODE != 0, no CM/CLM: decrypted, IV/MIC stripped);
//   - the SSID/BSSID/security come from the join request and the heard table, not from the build-time credentials (those
//     are used only for hwlan bit 0x2, the standing test join); the channel domain is JP (the only one implemented);
//   - no dry-run, no hwf bits, no DHCP self-test, no HT (legacy rates, FIX_RATE basic rate as proven; data frames at OFDM 6M);
//   - nothing is torn down at the end: the driver stays up until the reboot (or hwlan-stop=<s>, which leaves the AP,
//     deactivates the BSS and stops the DMA).
//
// hwlan=<bits>: 0x1 START  run the driver (CONNSYS bring-up by Mt6897ConnsysProbe.cpp without the probe's teardown)
//               0x2 AJOIN  standing join of the private test network (scripts/gen-wifi-cred.py: SSID + PMK), as hakios'
//                          fw/network: joined at start and whenever Wi-Fi is switched on, until Settings asks for another
//               0x4 JSCAN  allow firmware scans while joined (default: a scan request while joined is answered from the
//                          heard table; an off-channel scan while associated is untested)
//               0x8 VERB   log every register write and command as the probe did
//               0x10 ARATE data frames without FIX_RATE (firmware rate choice; UNVERIFIED)
//               0x20 PSCAM CE 0x05 power-save profile CAM after a join (gen4m CMD_ID_POWER_SAVE_MODE as MT6768 run 458;
//                          UNVERIFIED on soc7_0)
// hwlan-poll=<ms> (1..50, default 5), hwlan-stop=<s> (0 = never).
// Log lines "K-wl". Never logged: SSID, passphrase, PMK, PTK/GTK, our MAC, BSSIDs, IP addresses, frame contents.
#include <IOKit/IOLib.h>
#include <kern/clock.h>
#include <mach/vm_types.h>
#include <pexpert/pexpert.h>
#include <sys/errno.h>
#include "hakios_net.h"
#include "hakios_sta.h"
#include "hakios_wlan.h"
extern "C" {
#include "hakios_wpa.h"
}

extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern "C" vm_offset_t ml_io_map_wcomb(vm_offset_t phys_addr, vm_size_t size);
extern "C" kern_return_t kernel_thread_start(void (*)(void *, wait_result_t), void *, thread_t *);
extern "C" void thread_deallocate(thread_t);
extern "C" void read_random(void *buffer, unsigned int numBytes);
extern "C" thread_t current_thread(void);
// Calibration data (with the MAC at +4) and the private test credentials, linked in from generated objects built from
// local files outside Git (build-tb375fc-legacy-display.py v108/v110). Same symbols as the probe uses.
extern "C" const uint8_t hakios_wifi_nvram[];
extern "C" const uint32_t hakios_wifi_nvram_len;
extern "C" const uint8_t hakios_wifi_ssid[32];
extern "C" const uint32_t hakios_wifi_ssid_len;
extern "C" const uint8_t hakios_wifi_pmk[32];

// [0] phase, [1] bring-up step that failed (1-based), [2] commands, [3] answers, [4] unsolicited events, [5] frames to the
// stack, [6] data frames out, [7] tx refused (no slot / TX closed / TX suspect), [8] rx queue drops, [9] tx-free notices,
// [10] tx-free entries ignored (generation or slot does not match: stale/duplicate), [11] joins ok, [12] joins failed,
// [13] timeouts, [14] links lost, [15] firmware asserts
extern "C" {volatile int32_t mt6897_wl_stats[16];}

namespace {

enum {kStPhase, kStFailed, kStCmds, kStAnswers, kStUnsol, kStRxUp, kStTxData, kStTxNoSlot, kStRxqDrop, kStTxFree, kStTxFreeStale,
      kStJoinOk, kStJoinFail, kStTimeouts, kStLost, kStAssert};
constexpr unsigned kBitStart = 0x1, kBitAutoJoin = 0x2, kBitJoinedScan = 0x4, kBitVerbose = 0x8, kBitAutoRate = 0x10, kBitPsCam = 0x20,
                   kBitKeepAlive = 0x40, kBitTrustBcnLoss = 0x80;
// v112d: 0x40 KEEP  a null-data frame to the AP after 25 s without any TX of ours (mac80211's connection monitor probe;
//                   UNVERIFIED: the probe never sent a null frame); 0x80 BCNL  treat firmware event 0x13 as link loss
//                   (v112c: it came 29.5 s after an idle join while the AP's frames kept arriving; buntOS ignores it).

// ---- addresses (unchanged from Mt6897WifiFw.cpp v110f) ----------------------------------------------------------------------
constexpr vm_offset_t kBus = 0x18000000, kBusEnd = 0x18700000;
constexpr vm_offset_t kWfdma0 = 0x18024000;
constexpr vm_offset_t kGloCfg = kWfdma0 + 0x208, kRst = kWfdma0 + 0x100, kRstDtx = kWfdma0 + 0x20c, kRstDrx = kWfdma0 + 0x280;
constexpr vm_offset_t kIntRxPri = kWfdma0 + 0x298, kGloCfgExt0 = kWfdma0 + 0x2b0, kPriDlyInt0 = kWfdma0 + 0x2f0;
constexpr vm_offset_t kHostIntEna = kWfdma0 + 0x204, kMcu2HostSwIntEna = kWfdma0 + 0x1f4;
constexpr vm_offset_t kTxRingBase = kWfdma0 + 0x300, kRxRingBase = kWfdma0 + 0x500;
constexpr vm_offset_t kDmashdl = 0x18026000;
constexpr vm_offset_t kWfdmaDummyCr = 0x18402120;
constexpr vm_offset_t kConnOnLpctl = 0x18060010, kConnOnMisc = 0x180600f0;
constexpr vm_offset_t kInfraWakeupWf = 0x180601a4, kInfraIpVersion = 0x18011000, kInfraCfgPwrctrl1 = 0x18001210;
constexpr vm_offset_t kHostCsrIrqEn = 0x18001600, kPccifRst = 0x10001bf0;
constexpr vm_offset_t kMdpDcr0 = 0x1840f000;   // MT_MDP_DCR0 (0x820cd000) bit 19 RX_HDR_TRANS (probe step_join)
constexpr uint32_t kGloTxEn = 1u << 0, kGloTxBusy = 1u << 1, kGloRxEn = 1u << 2, kGloRxBusy = 1u << 3;
constexpr uint32_t kGloEnableBits = (1u << 6) | (1u << 12) | (1u << 30) | (1u << 28) | (3u << 4) | (1u << 11) | (1u << 13) |
                                    (1u << 15) | (1u << 21);
constexpr uint32_t kGloDisableBits = kGloTxEn | kGloRxEn | (1u << 15) | (1u << 28) | (1u << 27) | (1u << 21);
constexpr vm_offset_t kEmi = 0x8cc00000, kEmiSize = 0xd00000, kEmiFwVerOfs = 0xb00024;
constexpr vm_offset_t kWin = 0x8d900000, kWinMapped = 0x100000;   // first MiB of the 20 MiB DMA window only (v108f)

// ---- window layout ----------------------------------------------------------------------------------------------------------
struct Ring {
    const char *name; bool tx; unsigned hw, ndesc; uint32_t descOff, bufOff, bufSize, slots;
    unsigned head, tail;   // tx: head = next free descriptor; rx: head = cpu_idx (first empty slot), tail = next to read
};
// a80211: TX ring 0 = 128 frame slots of 2 KiB (TXD + TXP at +0, the frame at +0x100, up to 1792 bytes), 0xa0000..0xe0000
Ring gTx0  = {"tx-data0", true, 0, 1024, 0x000000, 0x0a0000, 0x800, 128, 0, 0};
Ring gTx15 = {"tx-mcu",   true, 15, 256, 0x004000, 0x010000, 0x1000, 16, 0, 0};
Ring gTx16 = {"tx-fwdl",  true, 16, 128, 0x005000, 0, 0, 1, 0, 0};             // allocated, never used (LK loaded the firmware)
Ring gRx0  = {"rx-data0", false, 0, 128, 0x006000, 0x040000, 2048, 0, 0, 0};
Ring gRx2  = {"rx-event", false, 2, 64, 0x00a000, 0x020000, 2048, 0, 0, 0};
Ring gRx3  = {"rx-txfree", false, 3, 64, 0x00c000, 0x080000, 2048, 0, 0, 0};

unsigned gBits;
uint32_t gPollMs = 5, gStopAfterS;
uint32_t gSilenceS = 60;                   // v112d: no frame at all from the joined AP for this long = link lost (hwlan-silence=<s>)
uint64_t gLastApRxMs, gLastTxMs;           // (gHw held) last frame from the joined AP / last frame of ours taken by tx_frame
bool gVerbose = true;          // the bring-up logs like the probe; quiet afterwards unless hwlan bit 0x8
IOLock *gHw;                   // every ring, register and mailbox below (but the snapshot and the RX queue)
IOSimpleLock *gSnapLock;       // the station snapshot for state(), any thread, never sleeps
IOLock *gRxqLock;              // the queue of frames for the stack
volatile uint8_t *gWinVa;
bool gRingsUp, gDmaOff, gFwDead, gStarted, gStopped;
// v112 (reviewer BLOCK): TX gates and the stop's abort.
//   gTxSuspect   a TX-free notice could not be parsed (unknown version, count past the notice): no new TX at all, because a
//                frame slot can then no longer be proven free (there is no time-based reuse any more).
//   gDataClosed  the stop closed the data path (en0 output refused before anything else happens).
//   gOpsClosed   the stop closed the station ops (they refuse on entry).
//   gAbort       the stop is running: every wait loop of any OTHER thread gives up at its next turn (aborting()).
volatile bool gTxSuspect, gDataClosed, gOpsClosed, gAbort;
thread_t gStopThread;
bool aborting() {return gAbort && current_thread() != gStopThread;}
uint8_t gSeq;
struct Page {vm_offset_t pa; volatile uint8_t *va;};
Page gPages[32];
unsigned gNPages;
uint8_t gOwn[6];               // our MAC (calibration data +4); never logged
bool gOwnOk;

uint64_t now_ms() {uint64_t ns = 0; absolutetime_to_nanoseconds(mach_absolute_time(), &ns); return ns / 1000000ull;}
void bump(unsigned i) {mt6897_wl_stats[i] = mt6897_wl_stats[i] + 1;}
uint32_t dw(const uint8_t *p, uint32_t o) {return (uint32_t)(p[o] | p[o + 1] << 8 | p[o + 2] << 16 | (uint32_t)p[o + 3] << 24);}
bool same6(const uint8_t *a, const uint8_t *b) {for (unsigned i = 0; i < 6; i++) if (a[i] != b[i]) return false; return true;}
void wipe(void *p, size_t n) {volatile uint8_t *v = (volatile uint8_t *)p; for (size_t i = 0; i < n; i++) v[i] = 0;}

// ---- MMIO (probe, without the dry run) --------------------------------------------------------------------------------------
bool allowed(vm_offset_t pa) {return (pa >= kBus && pa < kBusEnd) || pa == kPccifRst || (pa >= kEmi && pa < kEmi + kEmiSize);}
volatile uint32_t *reg(vm_offset_t pa) {
    if (!allowed(pa) || (pa & 3)) {IOLog("K-wl REFUSED access %08lx\n", (unsigned long)pa); return nullptr;}
    const vm_offset_t page = pa & ~(vm_offset_t)0xfff;
    for (unsigned i = 0; i < gNPages; i++)
        if (gPages[i].pa == page) return (volatile uint32_t *)(gPages[i].va + (pa & 0xfff));
    if (gNPages == sizeof gPages / sizeof gPages[0]) {IOLog("K-wl page table full\n"); return nullptr;}
    volatile uint8_t *va = (volatile uint8_t *)ml_io_map(page, 0x1000);
    if (!va) {IOLog("K-wl map %08lx failed\n", (unsigned long)page); return nullptr;}
    gPages[gNPages++] = {page, va};
    return (volatile uint32_t *)(va + (pa & 0xfff));
}
uint32_t rd(vm_offset_t pa) {volatile uint32_t *p = reg(pa); return p ? *p : 0xdeadbeef;}
bool wr(vm_offset_t pa, uint32_t v, const char *what, bool quiet = false) {
    volatile uint32_t *p = reg(pa);
    if (!p) return false;
    __asm__ volatile("dsb st" ::: "memory");   // descriptors / buffers in the window before the doorbell
    *p = v;
    __asm__ volatile("dsb sy" ::: "memory");
    if (!quiet && gVerbose) IOLog("K-wl w %s %08lx = %08x\n", what, (unsigned long)pa, v);
    return true;
}
bool rmw(vm_offset_t pa, uint32_t clr, uint32_t set, const char *what) {
    volatile uint32_t *p = reg(pa);
    if (!p) return false;
    return wr(pa, (*p & ~clr) | set, what);
}
bool poll(vm_offset_t pa, uint32_t mask, uint32_t want, unsigned ms, const char *what, uint32_t *last = nullptr) {
    const uint64_t t0 = now_ms();
    uint32_t v = 0;
    for (;;) {
        volatile uint32_t *p = reg(pa);
        if (!p) return false;
        v = *p;
        if ((v & mask) == want) {if (last) *last = v; if (gVerbose) IOLog("K-wl poll %s ok %08x (%llu ms)\n", what, v, now_ms() - t0); return true;}
        if (now_ms() - t0 >= ms) break;
        IOSleep(1);   // (bring-up / teardown only: nothing else wants the lock then)
    }
    bump(kStTimeouts);
    if (last) *last = v;
    IOLog("K-wl poll %s TIMEOUT %08lx = %08x want %08x/%08x\n", what, (unsigned long)pa, v, want, mask);
    return false;
}

// ---- the lock: whoever waits gives it up while it sleeps ---------------------------------------------------------------------
void nap(unsigned ms) {IOLockUnlock(gHw); IOSleep(ms); IOLockLock(gHw);}

// ---- DMA window (probe) -------------------------------------------------------------------------------------------------------
inline uint32_t winPa(uint32_t off) {return (uint32_t)(kWin + off);}
inline volatile uint32_t *winW(uint32_t off) {return (volatile uint32_t *)(gWinVa + off);}
bool inWindow(uint64_t pa, uint32_t len) {return pa >= kWin && pa + len <= kWin + kWinMapped;}
void winZero(uint32_t off, uint32_t len) {for (uint32_t i = 0; i < len; i += 4) *winW(off + i) = 0;}
void winCopyIn(uint32_t off, const uint8_t *src, uint32_t len) {
    for (uint32_t i = 0; i < len; i += 4) {
        uint32_t w = 0;
        for (uint32_t b = 0; b < 4 && i + b < len; b++) w |= (uint32_t)src[i + b] << (8 * b);
        *winW(off + i) = w;
    }
}
void winCopyOut(uint8_t *dst, uint32_t off, uint32_t len) {
    for (uint32_t i = 0; i < len; i += 4) {
        const uint32_t w = *winW(off + i);
        for (uint32_t b = 0; b < 4 && i + b < len; b++) dst[i + b] = (uint8_t)(w >> (8 * b));
    }
}
constexpr uint32_t kDescDone = 1u << 31, kDescLast0 = 1u << 30;
inline uint32_t descOff(const Ring &r, unsigned i) {return r.descOff + 16 * i;}
inline uint32_t bufOff(const Ring &r, unsigned i) {return r.bufOff + r.bufSize * (r.tx ? (i % r.slots) : i);}
inline vm_offset_t ringReg(const Ring &r) {return (r.tx ? kTxRingBase : kRxRingBase) + 0x10 * r.hw;}   // base,size,cpu,dma
// a80211: descriptors handed to the DMA and not taken yet; whether the descriptor `idx` was taken (dma_idx moved past it).
// (The probe compared dma_idx == head; with the lock given up while waiting, another sender may have moved head since.)
unsigned inflight(const Ring &r) {const unsigned n = r.ndesc, dma = rd(ringReg(r) + 12) % n; return (r.head + n - dma) % n;}
bool consumed(const Ring &r, unsigned idx) {
    const unsigned n = r.ndesc, dma = rd(ringReg(r) + 12) % n;
    return ((dma + n - idx - 1) % n) < ((r.head + n - idx) % n);
}

// ---- WFDMA bring-up (probe step_rings, unchanged but for the frame slots) ------------------------------------------------------
bool ring_program(Ring &r) {
    for (unsigned i = 0; i < r.ndesc; i++) {
        const uint32_t d = descOff(r, i);
        *winW(d + 0) = 0; *winW(d + 4) = kDescDone; *winW(d + 8) = 0; *winW(d + 12) = 0;
    }
    const vm_offset_t q = ringReg(r);
    const uint32_t base = winPa(r.descOff);
    if (!inWindow(base, 16 * r.ndesc)) {IOLog("K-wl ring %s outside the window\n", r.name); return false;}
    if (!wr(q + 8, 0, "cpu_idx", true) || !wr(q + 12, 0, "dma_idx", true) || !wr(q + 4, r.ndesc, "ring_size", true) ||
        !wr(q + 0, base, "desc_base", true)) return false;
    r.head = r.tail = rd(q + 12);
    IOLog("K-wl ring %s hw %u at %08x x%u: regs %08x %08x %08x %08x\n", r.name, r.hw, base, r.ndesc, rd(q), rd(q + 4), rd(q + 8),
          rd(q + 12));
    return true;
}
bool rx_fill(Ring &r) {
    for (unsigned i = 0; i + 1 < r.ndesc; i++) {
        const uint32_t d = descOff(r, i), pa = winPa(bufOff(r, i));
        if (!inWindow(pa, r.bufSize)) {IOLog("K-wl rx buffer outside the window\n"); return false;}
        *winW(d + 0) = pa; *winW(d + 8) = 0; *winW(d + 12) = 0;
        *winW(d + 4) = (r.bufSize & 0x3fff) << 16;
    }
    r.head = r.ndesc - 1;
    r.tail = 0;
    return wr(ringReg(r) + 8, r.head, "rx cpu_idx");
}
bool wfdma_disable(bool force) {
    if (!rmw(kGloCfg, kGloDisableBits, 0, "GLO_CFG off")) return false;
    if (!poll(kGloCfg, kGloTxBusy | kGloRxBusy, 0, 100, "WFDMA idle")) return false;
    if (!rmw(kGloCfgExt0, 1u << 6, 0, "DMASHDL off") || !rmw(kDmashdl + 0x004, 0, 1u << 28, "DMASHDL bypass")) return false;
    if (force && (!rmw(kRst, (1u << 5) | (1u << 4), 0, "WFDMA RST clr") || !rmw(kRst, 0, (1u << 5) | (1u << 4), "WFDMA RST set")))
        return false;
    return true;
}
bool step_rings() {
    if (!gWinVa) {
        gWinVa = (volatile uint8_t *)ml_io_map_wcomb(kWin, kWinMapped);
        if (!gWinVa) {IOLog("K-wl window map failed\n"); return false;}
    }
    wr(kHostIntEna, 0, "host int ena");   // interrupts off: polled driver
    if (!wfdma_disable(true)) return false;
    winZero(gTx15.bufOff, gTx15.slots * gTx15.bufSize);
    winZero(gTx0.bufOff, gTx0.slots * gTx0.bufSize);
    Ring *const all[] = {&gTx0, &gTx15, &gTx16, &gRx0, &gRx2, &gRx3};
    for (Ring *r : all) if (!ring_program(*r)) return false;
    wr(kWfdma0 + 0x600, 0x4, "TX_RING0_EXT_CTRL");
    if (!rx_fill(gRx0) || !rx_fill(gRx2) || !rx_fill(gRx3)) return false;
    const vm_offset_t pf[] = {kWfdma0 + 0x680, kWfdma0 + 0x684, kWfdma0 + 0x688, kWfdma0 + 0x68c, kWfdma0 + 0x690, kWfdma0 + 0x694,
                              kWfdma0 + 0x698, kWfdma0 + 0x69c, kWfdma0 + 0x600, kWfdma0 + 0x604, kWfdma0 + 0x608, kWfdma0 + 0x63c,
                              kWfdma0 + 0x640, kWfdma0 + 0x620, kWfdma0 + 0x624, kWfdma0 + 0x628, kWfdma0 + 0x638};
    for (unsigned i = 0; i < sizeof pf / sizeof pf[0]; i++) if (!wr(pf[i], ((i * 0x40) << 16) | 4, "prefetch", true)) return false;
    rmw(kIntRxPri, 0, 0xf0, "INT_RX_PRI");
    wr(kRstDrx, ~0u, "RST_DRX_PTR");
    wr(kRstDtx, ~0u, "RST_DTX_PTR");
    const unsigned unusedRx[] = {1, 4, 5, 6, 7}, unusedTx[] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14};
    for (unsigned i : unusedRx) wr(kRxRingBase + 0x10 * i + 8, 0, "unused rx cpu_idx");
    for (unsigned i : unusedTx) wr(kTxRingBase + 0x10 * i + 8, 0, "unused tx cpu_idx");
    gRx0.tail = gRx2.tail = gRx3.tail = 0;
    gTx0.head = gTx15.head = gTx16.head = 0;
    wr(kPriDlyInt0, 0, "PRI_DLY_INT_CFG0");
    rmw(kGloCfg, 0, kGloEnableBits, "GLO_CFG cfg");
    gRingsUp = true;
    rmw(kGloCfg, 0, kGloTxEn | kGloRxEn, "GLO_CFG DMA on");
    rmw(kWfdmaDummyCr, 0, 1u << 1, "DUMMY_CR NEED_REINIT");
    rmw(kMcu2HostSwIntEna, 0, 1u << 0, "MCU2HOST_SW_INT_ENA");
    return true;
}

// ---- MCU messages (probe mcu_send; a waiter is armed before the kick) -----------------------------------------------------------
enum Kind {kInit, kCe, kCeQuery, kExt};
constexpr uint8_t kEidRomResult = 0x01, kEidPhyAction = 0x05, kEidSleepy = 0x07, kEidScanDone = 0x0d, kEidRocGrant = 0x10,
                  kEidBcnLoss = 0x13, kEidDbg = 0x27, kEidDbdcDone = 0x78, kEidNicCapV2 = 0xec, kEidExt = 0xed, kEidAssert = 0xf0,
                  kEidAny = 0xff;
bool unsolicited_eid(uint8_t eid) {
    return eid == kEidSleepy || eid == kEidScanDone || eid == 0x0a || eid == 0x0b || eid == kEidRocGrant || eid == kEidBcnLoss ||
           eid == kEidDbg || eid == 0x96 || eid == kEidAssert;
}
uint8_t next_seq() {gSeq = (uint8_t)((gSeq + 1) & 0xf); if (!gSeq) gSeq = 1; return gSeq;}
uint8_t gCmdStage[64 + 1536];
bool gWipeNext;   // the next command carried a key or the SSID: wipe its staging and window copies
struct Wait {bool armed, done; uint8_t eid, seq; uint32_t skip, cap; int got; uint8_t *out;};
Wait gWait;       // the one MCU answer awaited (only the station thread, or the CONNSYS thread during bring-up, waits)

bool mcu_post(Kind kind, uint8_t cid, const uint8_t *payload, uint32_t len, bool arm = false, uint8_t expect = 0,
              uint32_t skip = 0, uint8_t *out = nullptr, uint32_t cap = 0) {
    uint8_t (&m)[64 + 1536] = gCmdStage;
    if (!gRingsUp || gDmaOff || gFwDead || aborting()) return false;
    if (len > sizeof m - 64) {IOLog("K-wl command too long\n"); return false;}
    Ring &r = gTx15;
    for (unsigned t = 0;; t++) {   // a free command slot (16 in turn)
        // v112c (reviewer): the refusals first, on every round (a stop or a dead firmware may have come during the nap)
        if (!gRingsUp || gDmaOff || gFwDead || aborting()) return false;
        if (inflight(r) < r.slots - 1) break;
        if (t >= 100) {IOLog("K-wl tx-mcu full\n"); bump(kStTimeouts); return false;}
        nap(1);
    }
    for (unsigned i = 0; i < 64; i++) m[i] = 0;
    const uint32_t total = 64 + len;
    const uint32_t txd0 = (total & 0xffff) | (2u << 23) | (0x20u << 25);
    const uint32_t txd1 = (1u << 31) | (1u << 16);
    const uint8_t seq = next_seq();
    for (unsigned b = 0; b < 4; b++) {m[b] = (uint8_t)(txd0 >> (8 * b)); m[4 + b] = (uint8_t)(txd1 >> (8 * b));}
    m[32] = (uint8_t)((total - 32) & 0xff); m[33] = (uint8_t)((total - 32) >> 8);
    m[34] = 0x00; m[35] = 0x80;
    m[36] = kind == kExt ? 0xed : cid; m[37] = 0xa0;
    m[38] = kind == kInit ? 3 : (kind == kCeQuery ? 0 : 1);
    m[39] = seq;
    if (kind == kExt) {m[41] = cid; m[43] = 1;}
    for (uint32_t i = 0; i < len; i++) m[64 + i] = payload[i];
    for (uint32_t i = len; i < len + 4 && 64 + i < sizeof m; i++) m[64 + i] = 0;
    const vm_offset_t q = ringReg(r);
    const unsigned idx = r.head;
    const uint32_t boff = bufOff(r, idx), pa = winPa(boff);
    if (!inWindow(pa, total)) return false;
    if (arm) gWait = {true, false, expect, seq, skip, cap, -1, out};
    winCopyIn(boff, m, total);   // v112: the real length (winCopyIn zero-pads the last word; nothing read past the source)
    const uint32_t d = descOff(r, idx);
    *winW(d + 0) = pa; *winW(d + 8) = 0; *winW(d + 12) = 0;
    *winW(d + 4) = ((total & 0x3fff) << 16) | kDescLast0;
    r.head = (r.head + 1) % r.ndesc;
    if (!wr(q + 8, r.head, "tx-mcu cpu_idx", true)) {gWait.armed = false; return false;}
    bump(kStCmds);
    if (gVerbose) IOLog("K-wl sent cid %02x kind %d len %u seq %u slot %u\n", cid, kind, len, seq, idx % r.slots);
    const uint64_t t0 = now_ms();
    while (!consumed(r, idx) && now_ms() - t0 < 100 && !aborting()) nap(1);
    const bool taken = consumed(r, idx);
    if (gWipeNext) {
        if (taken) winZero(boff, (total + 3) & ~3u);
        wipe(m, 64 + len);
        gWipeNext = false;
    }
    if (!taken) {IOLog("K-wl tx-mcu not taken (cid %02x)\n", cid); gWait.armed = false; bump(kStTimeouts); return false;}
    return true;
}
void pump_locked();
int mcu_wait(unsigned ms) {   // the armed answer: payload bytes copied (from `skip`), or -1
    const uint64_t t0 = now_ms();
    while (!gWait.done && now_ms() - t0 < ms && !aborting()) {
        pump_locked();
        if (!gWait.done) nap(1);
    }
    const int got = gWait.done ? gWait.got : -1;
    if (!gWait.done) {bump(kStTimeouts); IOLog("K-wl no answer eid %02x seq %u in %u ms\n", gWait.eid, gWait.seq, ms);}
    gWait.armed = false;
    return got;
}
int mcu_call(Kind kind, uint8_t cid, const uint8_t *payload, uint32_t len, uint8_t expect, unsigned ms, uint32_t skip,
             uint8_t *out, uint32_t cap) {
    if (!mcu_post(kind, cid, payload, len, true, expect, skip, out, cap)) return -1;
    return mcu_wait(ms);
}

// ---- RX: one packet at a time out of a ring, recycled at once -------------------------------------------------------------------
uint8_t gPkt[2048];   // (gHw held)
void rx_recycle(Ring &r) {   // probe: the empty slot at head gets its own buffer back and head moves
    const uint32_t d = descOff(r, r.head);
    *winW(d + 0) = winPa(bufOff(r, r.head)); *winW(d + 8) = 0; *winW(d + 12) = 0;
    *winW(d + 4) = (r.bufSize & 0x3fff) << 16;
    r.head = (r.head + 1) % r.ndesc;
    wr(ringReg(r) + 8, r.head, "rx cpu_idx", true);
}
bool rx_take(Ring &r, uint32_t &len) {
    if (!gRingsUp || gDmaOff) return false;
    const uint32_t d = descOff(r, r.tail);
    const uint32_t ctrl = *winW(d + 4);
    if (!(ctrl & kDescDone)) return false;
    __asm__ volatile("dsb ld" ::: "memory");
    len = (ctrl >> 16) & 0x3fff;
    if (len > r.bufSize) len = r.bufSize;   // (the descriptor's length is the hardware's word)
    winCopyOut(gPkt, bufOff(r, r.tail), (len + 3) & ~3u);
    r.tail = (r.tail + 1) % r.ndesc;
    rx_recycle(r);
    return true;
}

// ---- mailboxes ----------------------------------------------------------------------------------------------------------------
struct Grant {bool seen; uint8_t buf[24];};
Grant gGrant;
bool gScanDone, gScanRecording;
unsigned gEidCount[256];
enum {kLostNone, kLostDeauth, kLostBeacon, kLostAssert, kLostSilence};
unsigned gLostReason;
struct Mail {bool authSeen, assocSeen, deauthSeen; uint16_t authStatus, authSeq, assocStatus, aid, deauthReason;
             bool eapolSeen; uint16_t eapolLen; uint8_t eapol[640];};
Mail gMail;

// The joined (or joining) network, built from the heard table entry (probe Target + the SSID of the join request).
struct Target {
    bool seen; uint8_t bssid[6]; uint8_t ssid[32], ssidLen; uint8_t chan, band, rxChan; int rssi; uint16_t capab, beaconInt;
    uint8_t rates[8], nRates, extRates[16], nExt;
    bool rsn, wmm; uint8_t groupCipher, nPairwise, pairwise[4], nAkm, akm[4]; uint16_t rsnCaps;
};
Target gT;
enum Phase {kOff, kIdle, kScanning, kJoining, kJoined};
Phase gPhase = kOff;
bool gStaAdded, gRocHeld, gAssocd, gBssConnected, gAuthSent, gPtkIn, gGtkIn, gBssUp, gKeyed, gLinked, gSecure;
uint64_t gGrantStart; uint32_t gGrantMs;
lx_wpa gWpa;
uint8_t gPtkCopy[16], gGtkCopy[32]; unsigned gGtkCopyLen, gGtkCopyIdx;   // the keys in the firmware (no reinstall: KRACK)

// heard table: by the last scan; read by op_heard
struct Heard {bool used; uint8_t rxChan; uint64_t lastMs; hakios_sta_bss bss;};
constexpr unsigned kHeardMost = 64;
Heard *gHeard;
unsigned gNHeard;

uint16_t chan_freq(unsigned c) {return (uint16_t)(c == 14 ? 2484 : c <= 13 ? 2407 + 5 * c : 5000 + 5 * c);}
unsigned freq_chan(unsigned f) {return f == 2484 ? 14 : f < 4000 ? (f - 2407) / 5 : (f - 5000) / 5;}

int rssi_of(uint32_t v) {   // probe: (RCPI - 220) / 2 per chain, best of chains 0 and 1
    int best = -128;
    for (unsigned c = 0; c < 2; c++) {
        const int s = ((int)((v >> (8 * c)) & 0xff) - 220) / 2;
        if (s < 0 && s > best) best = s;
    }
    return best;
}

// probe target_seen's element walk: rates, WMM, RSN (group, pairwise, AKM, capabilities)
void parse_ies(Target &t, const uint8_t *ie, uint32_t n) {
    t.nRates = t.nExt = 0; t.rsn = t.wmm = false; t.nPairwise = t.nAkm = 0; t.rsnCaps = 0; t.groupCipher = 0;
    for (uint32_t at = 0; at + 2 <= n;) {
        const uint8_t id = ie[at], l = ie[at + 1];
        const uint8_t *v = ie + at + 2;
        if (at + 2 + l > n) break;
        if (id == 1) {t.nRates = l > 8 ? 8 : l; for (unsigned i = 0; i < t.nRates; i++) t.rates[i] = v[i];}
        if (id == 50) {t.nExt = l > 16 ? 16 : l; for (unsigned i = 0; i < t.nExt; i++) t.extRates[i] = v[i];}
        if (id == 221 && l >= 7 && v[0] == 0x00 && v[1] == 0x50 && v[2] == 0xf2 && v[3] == 2) t.wmm = true;
        if (id == 48 && l >= 2) {
            t.rsn = true;
            uint32_t p = 2;
            if (p + 4 <= l) {t.groupCipher = v[p + 3]; p += 4;}
            if (p + 2 <= l) {
                const unsigned c = v[p] | v[p + 1] << 8; p += 2;
                for (unsigned i = 0; i < c && p + 4 <= l; i++, p += 4) if (t.nPairwise < 4) t.pairwise[t.nPairwise++] = v[p + 3];
            }
            if (p + 2 <= l) {
                const unsigned c = v[p] | v[p + 1] << 8; p += 2;
                for (unsigned i = 0; i < c && p + 4 <= l; i++, p += 4) if (t.nAkm < 4) t.akm[t.nAkm++] = v[p + 3];
            }
            if (p + 2 <= l) t.rsnCaps = (uint16_t)(v[p] | v[p + 1] << 8);
        }
        at += 2 + l;
    }
}

// a beacon or probe response (probe scan_frame's part), kept while a scan records; the joined network's RSSI any time
void beacon_in(const uint8_t *f, uint32_t o, uint32_t len, uint8_t rxChan, int rssi) {
    const uint8_t *bssid = f + o + 16;
    if (gPhase == kJoined && same6(bssid, gT.bssid)) {gT.rssi = rssi; gLastApRxMs = now_ms();}
    if (!gScanRecording || !gHeard) return;
    uint8_t ds = 0; const uint8_t *ssid = nullptr; uint8_t ssidLen = 0;
    for (uint32_t ie = o + 36; ie + 2 <= len;) {
        const uint8_t id = f[ie], l = f[ie + 1];
        if (ie + 2 + l > len) break;
        if (id == 0 && !ssid) {ssid = f + ie + 2; ssidLen = l > 32 ? 32 : l;}
        if (id == 3 && l >= 1) ds = f[ie + 2];
        ie += 2 + l;
    }
    unsigned i = 0;
    for (; i < gNHeard; i++) if (same6(gHeard[i].bss.bssid, bssid)) break;
    if (i == gNHeard) {
        if (gNHeard == kHeardMost) return;
        gNHeard++;
    }
    Heard &h = gHeard[i];
    h.used = true; h.rxChan = rxChan; h.lastMs = now_ms();
    hakios_sta_bss &b = h.bss;
    for (unsigned k = 0; k < 6; k++) b.bssid[k] = bssid[k];
    b.ssid_length = ssidLen;
    for (unsigned k = 0; k < 32; k++) b.ssid[k] = k < ssidLen ? ssid[k] : 0;
    b.frequency = chan_freq(ds ? ds : rxChan);
    b.rssi = (int16_t)rssi;
    b.beacon_interval = (uint16_t)(f[o + 32] | f[o + 33] << 8);
    b.capability = (uint16_t)(f[o + 34] | f[o + 35] << 8);
    // the elements up to the last whole one that fits in 1024 bytes (a cut element would mislead the framework)
    const uint32_t n = len - (o + 36);
    uint32_t keep = 0;
    for (uint32_t at = 0; at + 2 <= n && at + 2 + f[o + 36 + at + 1] <= n;) {
        const uint32_t next = at + 2 + f[o + 36 + at + 1];
        if (next > HAKIOS_STA_ELEMENTS_MOST) break;
        keep = at = next;
    }
    b.elements_length = (uint16_t)keep;
    for (uint32_t k = 0; k < keep; k++) b.elements[k] = f[o + 36 + k];
}

// ---- frames for the stack: a small queue, filled under gHw, emptied by the poll thread without gHw ------------------------------
struct RxSlot {uint16_t len; uint8_t frame[HAKIOS_NET_FRAME_MAX];};
constexpr unsigned kRxqMost = 48;
RxSlot gRxq[kRxqMost];
unsigned gRxqHead, gRxqTail;
uint8_t gRxFlush[HAKIOS_NET_FRAME_MAX];   // (poll thread only)
void rxq_put(const uint8_t *da, const uint8_t *sa, const uint8_t *typeAndPayload, uint32_t n) {
    if (n < 2 || 12 + n > HAKIOS_NET_FRAME_MAX) {bump(kStRxqDrop); return;}
    IOLockLock(gRxqLock);
    const unsigned next = (gRxqHead + 1) % kRxqMost;
    if (next == gRxqTail) {IOLockUnlock(gRxqLock); bump(kStRxqDrop); return;}
    RxSlot &s = gRxq[gRxqHead];
    memcpy(s.frame, da, 6); memcpy(s.frame + 6, sa, 6); memcpy(s.frame + 12, typeAndPayload, n);
    s.len = (uint16_t)(12 + n);
    gRxqHead = next;
    IOLockUnlock(gRxqLock);
}
void rxq_flush() {   // one frame at a time out of the queue, handed up with no lock of ours held
    for (;;) {
        IOLockLock(gRxqLock);
        if (gRxqTail == gRxqHead) {IOLockUnlock(gRxqLock); return;}
        const uint16_t n = gRxq[gRxqTail].len;
        memcpy(gRxFlush, gRxq[gRxqTail].frame, n);
        gRxqTail = (gRxqTail + 1) % kRxqMost;
        IOLockUnlock(gRxqLock);
        hakios_net_input(gRxFlush, n);
        bump(kStRxUp);
    }
}

bool to_us(const uint8_t *a) {return (a[0] & 1) || same6(a, gOwn);}   // a80211: any group address (probe: own or broadcast)

// type + payload of a data frame (after LLC/SNAP): EAPOL to the mailbox, the rest to the stack once linked
void payload_in(const uint8_t *da, const uint8_t *sa, const uint8_t *p, uint32_t n) {
    if (n < 2) return;
    if (p[0] == 0x88 && p[1] == 0x8e) {
        if (n - 2 <= sizeof gMail.eapol && same6(sa, gT.bssid)) {
            gMail.eapolLen = (uint16_t)(n - 2);
            memcpy(gMail.eapol, p + 2, n - 2);
            gMail.eapolSeen = true;
        }
        return;
    }
    if (gLinked) rxq_put(da, sa, p, n);
}

// v112 (reviewer BLOCK): RXD error bits, mt76 mt76_connac2_mac.h (tb375fc-linux) and mt7921/mac.c fill_rx (:201-259).
// RXD1: CM 23 (cipher mismatch), CLM 24 (cipher length mismatch), ICV_ERR 25, TKIP_MIC_ERR 26, FCS_ERR 27.
// RXD2: AMSDU_ERR 23, MAX_LEN_ERROR 24, HDR_TRANS_ERROR 25, FRAG 27 (no reassembly here: a fragment is dropped).
constexpr uint32_t kRxd1CipherErr = (1u << 23) | (1u << 24);
constexpr uint32_t kRxd1Errors = (1u << 25) | (1u << 26) | (1u << 27);
constexpr uint32_t kRxd2Errors = (1u << 23) | (1u << 24) | (1u << 25) | (1u << 27);
unsigned gRxErrDrops;

// every non-beacon frame (probe join_frame + 802.11 -> 802.3)
void frame_rest(const uint8_t *f, uint32_t o, uint32_t len, uint32_t rxd1, uint32_t rxd2) {
    if (gPhase != kJoining && gPhase != kJoined) return;
    if (rxd2 & (1u << 13)) {   // translated header: DA, SA, EtherType (header translation is switched off at bring-up)
        if (o + 14 > len || !to_us(f + o) || same6(f + o + 6, gOwn)) return;
        if (rxd1 & kRxd1CipherErr) return;                   // (mt7921 fill_rx: hdr_trans && CM -> drop; CLM too)
        if (gKeyed && !((rxd1 >> 16) & 0x1f)) return;
        payload_in(f + o, f + o + 6, f + o + 12, len - o - 12);
        return;
    }
    const uint8_t fc0 = f[o], fc1 = f[o + 1];
    const uint8_t type = (fc0 >> 2) & 3, sub = fc0 >> 4;
    if (!to_us(f + o + 4) || !same6(f + o + 10, gT.bssid)) return;
    gLastApRxMs = now_ms();   // v112d: the AP is alive (our own liveness, not the firmware's event 0x13)
    if (type == 0) {
        const uint8_t *b = f + o + 24;
        if (sub == 11 && o + 30 <= len) {gMail.authSeq = (uint16_t)(b[2] | b[3] << 8); gMail.authStatus = (uint16_t)(b[4] | b[5] << 8); gMail.authSeen = true;}
        if ((sub == 1 || sub == 3) && o + 30 <= len) {gMail.assocStatus = (uint16_t)(b[2] | b[3] << 8); gMail.aid = (uint16_t)((b[4] | b[5] << 8) & 0x3fff); gMail.assocSeen = true;}
        if ((sub == 12 || sub == 10) && o + 26 <= len) {
            gMail.deauthReason = (uint16_t)(b[0] | b[1] << 8); gMail.deauthSeen = true;
            if (gPhase == kJoined && !gLostReason) gLostReason = kLostDeauth;
        }
        return;
    }
    if (type != 2 || (fc1 & 3) != 2) return;                 // data, FromDS only
    if (sub & 4) return;                                     // null / QoS null: nothing in them
    const uint32_t h = o + 24 + ((sub & 8) ? 2 : 0);
    if (fc1 & 0x40) {   // decrypted by the hardware, IV and MIC stripped, unless RXD1 says otherwise (probe)
        if (!((rxd1 >> 16) & 0x1f) || (rxd1 & kRxd1CipherErr)) return;   // (ICV/MIC/FCS errors already dropped in frame_in)
    } else if (gKeyed) {
        return;                                              // once the keys are in: nothing that came in the clear
    }
    if (h + 8 > len || f[h] != 0xaa || f[h + 1] != 0xaa || f[h + 2] != 0x03 || f[h + 3] || f[h + 4] || f[h + 5]) return;
    const uint8_t *da = f + o + 4, *sa = f + o + 16;
    if (same6(sa, gOwn)) return;                             // our own group frames, relayed back by the AP (IPv6 DAD)
    payload_in(da, sa, f + h + 6, len - h - 6);
}

// One received 802.11 frame (probe scan_frame: RXD 6 dwords, groups 4, 1, 2, 3, 5, then 2 * HDR_OFFSET)
void frame_in(uint32_t len) {
    const uint8_t *const f = gPkt;
    if (len < 24) return;
    const uint32_t rxd1 = dw(f, 4), rxd2 = dw(f, 8), rxd3 = dw(f, 12);
    if ((rxd1 & kRxd1Errors) || (rxd2 & kRxd2Errors)) {gRxErrDrops++; return;}   // v112: ICV / TKIP MIC / FCS, A-MSDU, length, translation, fragment
    uint32_t o = 24, rxvWord = 0;
    if (rxd1 & (1u << 14)) o += 16;
    if (rxd1 & (1u << 11)) o += 16;
    if (rxd1 & (1u << 12)) o += 8;
    if (rxd1 & (1u << 13)) {if (o + 8 <= len) rxvWord = dw(f, o + 4); o += 8;}
    if (rxd1 & (1u << 15)) {if ((rxd1 & (1u << 13)) && o + 28 <= len) rxvWord = dw(f, o + 24); o += 72;}
    o += 2 * ((rxd2 >> 14) & 3);
    if (rxd2 & (1u << 13)) {frame_rest(f, o, len, rxd1, rxd2); return;}
    if (o + 24 > len) return;
    const uint8_t fc0 = f[o];
    if (fc0 == 0x80 || fc0 == 0x50) {if (o + 36 <= len) beacon_in(f, o, len, (uint8_t)((rxd3 >> 8) & 0xff), rssi_of(rxvWord)); return;}
    frame_rest(f, o, len, rxd1, rxd2);
}

// ---- TX frame slots ------------------------------------------------------------------------------------------------------------
// v112 (reviewer BLOCK): a slot is given back ONLY by a TX-free notice that names its current token. There is no time-based
// reuse any more: a slot whose notice never comes stays busy (TX then runs out of slots and refuses, counted), because a late
// notice for an old use could otherwise free a slot that holds a newer frame.
// Token (15-bit MSDU id, the TXP msdu_id field carries it with bit 15 VALID): slot (7 bits, 0..127) | generation << 7
// (8 bits, 1..255, advanced at every use of the slot). A notice whose generation is not the slot's current one is stale or a
// duplicate: ignored and counted. Generation 0 is never issued.
struct Slot {bool busy; uint8_t gen; uint64_t since;};
Slot gSlot[128];
unsigned gTxFreeSaid, gStaleSaid;
bool gStallSaid;
bool slot_free(unsigned s) {
    if (!gSlot[s].busy) return true;
    if (!gStallSaid && now_ms() - gSlot[s].since > 2000) {   // (said once; the slot is NOT freed)
        gStallSaid = true;
        IOLog("K-wl TX slot %u has had no TX-free notice for 2 s: it stays busy (no time-based reuse)\n", s);
    }
    return false;
}
void tx_suspect(const char *why) {
    if (!gTxSuspect) IOLog("K-wl TX STOPPED: %s (no new frame goes out until the reboot)\n", why);
    gTxSuspect = true;
}
// PKT_TYPE_TXRX_NOTIFY (6), format version 3 (gen4m HW_MAC_MSDU_REPORT, TFD_EVT_VER_3; = mt76 connac2 struct
// mt76_connac_tx_free): DW0 [15:0] byte count, [25:16] MSDU count, [31:27] packet type; DW1 [18:16] version; from DW2 one
// word per entry: bit 31 PAIR = a new WLAN/queue pair word (P1: NOT a completion, not part of the MSDU count), else P0 with
// the MSDU id in [30:16]. The loop walks words until `count` P0 entries were taken. Anything else (other version, count past
// the notice, byte count past the buffer) marks the TX path suspect. UNVERIFIED on this firmware which version it reports:
// the first three notices are logged as raw header words (tokens only, no addresses).
void tx_free_in(uint32_t len) {
    bump(kStTxFree);
    const uint32_t dw0 = len >= 4 ? dw(gPkt, 0) : 0, dw1 = len >= 8 ? dw(gPkt, 4) : 0;
    const unsigned bytes = dw0 & 0xffff, count = (dw0 >> 16) & 0x3ff, ver = (dw1 >> 16) & 7;
    if (gTxFreeSaid++ < 3)
        IOLog("K-wl tx-free: %u bytes (field %u), version %u, count %u, words %08x %08x %08x\n", len, bytes, ver, count, dw0, dw1,
              len >= 12 ? dw(gPkt, 8) : 0);
    if (len < 8 || ver != 3 || bytes < 8 || bytes > len) {tx_suspect("TX-free notice of an unknown format"); return;}
    unsigned taken = 0;
    for (uint32_t at = 8; taken < count && at + 4 <= bytes; at += 4) {
        const uint32_t info = dw(gPkt, at);
        if (info & (1u << 31)) continue;              // PAIR word
        taken++;
        const unsigned id = (info >> 16) & 0x7fff, slot = id & 0x7f, gen = id >> 7;
        if (slot < gTx0.slots && gen != 0 && gSlot[slot].busy && gSlot[slot].gen == gen) {
            gSlot[slot].busy = false;
        } else {
            bump(kStTxFreeStale);
            if (gStaleSaid++ < 5) IOLog("K-wl tx-free entry ignored: slot %u generation %u (slot %s, generation %u)\n", slot, gen,
                                        slot < gTx0.slots && gSlot[slot].busy ? "busy" : "free", slot < gTx0.slots ? gSlot[slot].gen : 0);
        }
    }
    if (taken != count) tx_suspect("TX-free notice shorter than its MSDU count");
}

void event_in(uint32_t len) {
    const uint8_t eid = gPkt[28], seq = gPkt[29];
    if (gWait.armed && !gWait.done && seq == gWait.seq && (gWait.eid == kEidAny ? !unsolicited_eid(eid) : eid == gWait.eid)) {
        uint32_t n = 0;
        if (len > gWait.skip) {n = len - gWait.skip; if (n > gWait.cap) n = gWait.cap;}
        if (gWait.out && n) memcpy(gWait.out, gPkt + gWait.skip, n);
        gWait.got = (int)n; gWait.done = true;
        bump(kStAnswers);
        if (gVerbose) IOLog("K-wl answer eid %02x seq %u len %u\n", eid, seq, len);
        return;
    }
    bump(kStUnsol);
    if (gEidCount[eid]++ < 3) IOLog("K-wl event eid %02x seq %u len %u (unsolicited, #%u)\n", eid, seq, len, gEidCount[eid]);
    // v112e (reviewer v112d): no event payload and no firmware debug text in the log (either could carry an SSID or key bytes);
    // only the id, the length and, for 0x13 / 0x11, the time since the AP was last heard
    if (eid == kEidBcnLoss || eid == 0x11)
        IOLog("K-wl event %02x len %u (%llu ms since the AP was last heard)\n", eid, len, gLastApRxMs ? now_ms() - gLastApRxMs : 0ull);
    if (eid == kEidRocGrant) {   // channel privilege grant (probe event_wait 0x10): bss, token, status, chan, ..., interval
        for (unsigned i = 0; i < sizeof gGrant.buf; i++) gGrant.buf[i] = 36 + i < len ? gPkt[36 + i] : 0;
        gGrant.seen = true;
    }
    if (eid == kEidScanDone) gScanDone = true;
    // v112d: event 0x13 is only logged (above) unless hwlan bit 0x80: buntOS (patch 0068) does not let this firmware watch the
    // link at all and keeps a stable connection; the driver's own liveness (gSilenceS without any frame from the AP) decides.
    if (eid == kEidBcnLoss && (gBits & kBitTrustBcnLoss) && gPhase == kJoined && !gLostReason) gLostReason = kLostBeacon;
    if (eid == kEidAssert) {bump(kStAssert); IOLog("K-wl FIRMWARE ASSERT event (len %u): the driver stops using the radio\n", len); gFwDead = true;
                            if (gPhase == kJoined && !gLostReason) gLostReason = kLostAssert;}
}

void rx_dispatch(uint32_t len) {
    if (len < 8) return;
    const uint32_t rxd0 = dw(gPkt, 0);
    const unsigned type = rxd0 >> 27, flag = (rxd0 >> 16) & 0xf;
    if (type == 2 || type == 8 || (type == 7 && flag == 1)) {frame_in(len); return;}
    if (type == 6) {tx_free_in(len); return;}
    if (type == 7 && len >= 36) {event_in(len); return;}
}

void pump_locked() {   // everything the three RX rings hold right now (events first)
    uint32_t len = 0;
    for (unsigned i = 0; i < gRx2.ndesc && rx_take(gRx2, len); i++) rx_dispatch(len);
    for (unsigned i = 0; i < gRx0.ndesc && rx_take(gRx0, len); i++) rx_dispatch(len);
    for (unsigned i = 0; i < gRx3.ndesc && rx_take(gRx3, len); i++) rx_dispatch(len);
}
bool wait_until(bool (*done)(), unsigned ms) {
    const uint64_t t0 = now_ms();
    for (;;) {
        pump_locked();
        if (done()) return true;
        if (now_ms() - t0 >= ms || aborting()) return false;
        nap(1);
    }
}
void settle(unsigned ms) {wait_until([] {return false;}, ms);}   // probe rx_poll_for(ms, false)

// ---- NVRAM and our address (probe nvram_load; the MAC never logged) -------------------------------------------------------------
const uint8_t *gNv; uint32_t gNvSize, gNvTotal;
bool nvram_load() {
    if (gNv) return true;
    if (!hakios_wifi_nvram_len) {IOLog("K-wl no calibration data linked in\n"); return false;}
    gNv = hakios_wifi_nvram; gNvSize = hakios_wifi_nvram_len;
    if (gNvSize < 2048 || gNvSize > 8192 || gNv[256] != 0) {IOLog("K-wl calibration data rejected (%u bytes)\n", gNvSize); gNv = nullptr; return false;}
    gNvTotal = 256 + (gNv[260] | gNv[261] << 8);
    if (gNvTotal > gNvSize) gNvTotal = gNvSize;
    if (gNvTotal <= 256) {IOLog("K-wl calibration data without a list\n"); gNv = nullptr; return false;}
    const uint8_t *mac = gNv + 4;
    gOwnOk = !(mac[0] & 1) && (mac[0] | mac[1] | mac[2] | mac[3] | mac[4] | mac[5]);
    if (gOwnOk) memcpy(gOwn, mac, 6);
    IOLog("K-wl calibration data %u bytes, list %u, MAC %s\n", gNvSize, gNvTotal, gOwnOk ? "present" : "missing/invalid");
    return true;
}
int tlv_end(uint32_t ofs, uint32_t *end, uint8_t *tag) {
    if (ofs + 3 > gNvSize) return -1;
    *tag = gNv[ofs];
    const uint32_t len = gNv[ofs + 1] | gNv[ofs + 2] << 8;
    if (!*tag && !len) return -1;
    *end = ofs + 3 + len;
    return *end > gNvSize ? -2 : 0;
}
uint32_t nvram_for_cal(uint8_t *buf) {
    uint32_t ofs = 256, end = 0, n = 0;
    uint8_t tag;
    while (gNv && ofs < gNvTotal && tlv_end(ofs, &end, &tag) == 0) {
        if (tag == 7 || tag == 8 || tag == 21 || tag == 9 || (tag & 0x80)) {
            uint32_t l = end - ofs; if (l > 1024 - n) l = 1024 - n;
            for (uint32_t i = 0; i < l; i++) buf[n + i] = gNv[ofs + i];
            n += l;
        }
        ofs = end;
    }
    return (n + 3) & ~3u;
}

// ---- bring-up steps (probe, same order; the scan is not part of it) --------------------------------------------------------------
bool step_own() {
    for (unsigned i = 0; i < 10; i++) {
        wr(kConnOnLpctl, 1u << 0, "LPCTL SET_OWN");
        if (poll(kConnOnLpctl, 1u << 2, 1u << 2, 50, "fw own")) break;
    }
    wr(kPccifRst, 0x70000, "PCCIF RST WF");
    rmw(kInfraWakeupWf, 0, 1, "INFRA_WAKEUP_WF");
    IODelay(1200);
    const bool ok = poll(kInfraIpVersion, ~0u, 0x02050400, 11, "conninfra version") &&
                    poll(kInfraCfgPwrctrl1, 1u << 16, 1u << 16, 6, "conninfra ready");
    if (ok) wr(kHostCsrIrqEn, 0x3ff, "HOST_CSR_IRQ_EN");
    rmw(kInfraWakeupWf, 1, 0, "INFRA_WAKEUP_WF release");
    if (!ok) return false;
    for (unsigned i = 0; i < 10; i++) {
        wr(kConnOnLpctl, 1u << 1, "LPCTL CLR_OWN");
        if (poll(kConnOnLpctl, 1u << 2, 0, 50, "driver own")) return true;
    }
    return false;
}
bool step_time_sync() {
    rmw(kDmashdl + 0x004, 1u << 28, 0, "DMASHDL bypass clear");
    uint8_t cfg[328] = {};
    clock_sec_t s; clock_usec_t us; clock_get_calendar_microtime(&s, &us);
    char text[48]; const int n = snprintf(text, sizeof text, "SyncTime %u %u", (unsigned)s, (unsigned)us);
    for (int i = 0; i < n; i++) cfg[8 + i] = (uint8_t)text[i];
    cfg[4] = (uint8_t)n; cfg[5] = 0;
    uint8_t ans[16] = {};
    const int got = mcu_call(kInit, 0x09, cfg, sizeof cfg, kEidRomResult, 3000, 32, ans, sizeof ans);
    if (got < 0) return false;
    IOLog("K-wl ROM answered time sync: %d bytes, first %02x\n", got, ans[0]);
    return true;
}
bool step_phy() {
    static uint8_t cmd[1024 + 256];
    uint8_t nv[1024] = {};
    if (!gNv) {IOLog("K-wl PHY action needs calibration data\n"); return false;}
    const uint32_t n = nvram_for_cal(nv);
    for (unsigned i = 0; i < sizeof cmd; i++) cmd[i] = 0;
    uint32_t p = 8;
    auto tlv = [&](uint16_t tag, const uint8_t *data, uint32_t len) {
        cmd[p] = (uint8_t)tag; cmd[p + 1] = (uint8_t)(tag >> 8); cmd[p + 2] = (uint8_t)len; cmd[p + 3] = (uint8_t)(len >> 8);
        for (uint32_t i = 0; i < len; i++) cmd[p + 4 + i] = data ? data[i] : 0;
        p += 4 + len;
    };
    const uint8_t cal[4] = {1, 1, 0, 0};
    tlv(1, cal, 4);
    tlv(0, nv, n);
    tlv(2, nullptr, 104);
    tlv(3, nullptr, 40);
    const uint32_t magic = 0x556789aa;
    for (unsigned b = 0; b < 4; b++) cmd[b] = (uint8_t)(magic >> (8 * b));
    cmd[4] = 4; cmd[5] = 1; cmd[6] = (uint8_t)(p - 8); cmd[7] = (uint8_t)((p - 8) >> 8);
    uint8_t rsp[28] = {};
    const int got = mcu_call(kInit, 0x08, cmd, p, kEidPhyAction, 10000, 32, rsp, sizeof rsp);
    if (got < 28) {IOLog("K-wl PHY action: no or short answer (%d)\n", got); return false;}
    const uint32_t m = dw(rsp, 0), temp = dw(rsp, 24);
    IOLog("K-wl PHY action answer: magic %08x event %02x status %u temperature %u\n", m, rsp[12], rsp[13], temp);
    return m == magic;
}
bool step_start() {
    const uint32_t ptr = rd(kEmi + kEmiFwVerOfs) & 0xffffff;
    char man[64] = {};
    if (ptr && ptr + 64 <= kEmiSize) {
        for (unsigned i = 0; i < 60; i += 4) {const uint32_t w = rd(kEmi + ptr + i); for (unsigned b = 0; b < 4; b++) man[i + b] = (char)(w >> (8 * b));}
        for (unsigned i = 0; i < 63; i++) if (man[i] && (man[i] < 0x20 || man[i] > 0x7e)) man[i] = '.';
    }
    IOLog("K-wl firmware in memory: \"%s\"\n", man);
    const uint8_t req[8] = {};
    uint8_t res[4] = {};
    const int got = mcu_call(kInit, 0x42, req, sizeof req, kEidRomResult, 3000, 32, res, sizeof res);
    if (got < 1 || res[0]) {IOLog("K-wl firmware start refused: %d bytes, %02x\n", got, got >= 1 ? res[0] : 0xff); return false;}
    uint32_t misc = 0;
    if (!poll(kConnOnMisc, 0x3, 0x3, 2500, "firmware N9 ready", &misc)) return false;
    IOLog("K-wl firmware running\n");
    rmw(kDmashdl + 0x01c, 0x0fff0fff, 0x1 | (0x18u << 16), "DMASHDL pkt max");
    rmw(kDmashdl + 0x010, 0xffff0000, 0xfff00000, "DMASHDL refill");
    for (unsigned i = 0; i < 16; i++) {
        uint32_t mn = 0, mx = 0;
        if (i < 4) {mn = 0x10; mx = i < 3 ? 0x200 : 0x1ff;} else if (i == 15) {mn = 0x30; mx = 0x30;}
        wr(kDmashdl + 0x020 + 4 * i, mn | (mx << 16), "DMASHDL quota", true);
    }
    wr(kDmashdl + 0x060, 0x21112000, "DMASHDL qmap0"); wr(kDmashdl + 0x064, 0x21112000, "DMASHDL qmap1");
    wr(kDmashdl + 0x068, 0x11111000, "DMASHDL qmap2"); wr(kDmashdl + 0x06c, 0x11111000, "DMASHDL qmap3");
    wr(kDmashdl + 0x070, 0x76543210, "DMASHDL sched0"); wr(kDmashdl + 0x074, 0xfedcba98, "DMASHDL sched1");
    rmw(kDmashdl + 0x00c, 1u << 16, 0, "DMASHDL page order");
    wr(kDmashdl + 0x008, 0x00048007, "DMASHDL optional");
    rmw(kGloCfgExt0, 0, 1u << 6, "DMASHDL enable");
    return true;
}
// CE 0x8a NIC capability (probe step_cap) + a80211: TAG_CAP_MAC_ADDR (7) compared in memory with the calibration data's MAC
bool step_cap() {
    static uint8_t ev[1024];
    const int got = mcu_call(kCe, 0x8a, nullptr, 0, kEidNicCapV2, 3000, 36, ev, sizeof ev);
    if (got < 4) {IOLog("K-wl NIC capability: no answer (%d)\n", got); return false;}
    const unsigned nEl = ev[0] | ev[1] << 8;
    const char *macWord = "absent";
    uint32_t o = 4;
    for (unsigned i = 0; i < nEl && o + 8 <= (uint32_t)got; i++) {
        const uint32_t type = dw(ev, o), len = dw(ev, o + 4);
        if (len > (uint32_t)got - o - 8) break;
        if (type == 7 && len >= 6) {
            const uint8_t *m = ev + o + 8;
            const bool valid = !(m[0] & 1) && (m[0] | m[1] | m[2] | m[3] | m[4] | m[5]);
            macWord = !valid ? "zero/invalid" : !gOwnOk ? "valid (calibration MAC invalid: firmware's used)" :
                      same6(m, gOwn) ? "same as the calibration data" : "DIFFERENT from the calibration data (calibration MAC kept)";
            if (valid && !gOwnOk) {memcpy(gOwn, m, 6); gOwnOk = true;}
        }
        o += 8 + len;
    }
    IOLog("K-wl NIC capability: %d bytes, %u elements, MAC element %s\n", got, nEl, macWord);
    wipe(ev, sizeof ev);
    return gOwnOk;
}
bool step_nvr() {
    static uint8_t piece[1500];
    uint32_t start = 0, ofs = 256, end = 0, n = 0;
    uint8_t tag;
    int ret;
    while ((ret = tlv_end(ofs, &end, &tag)) == 0) {
        if (end - start > sizeof piece) {IOLog("K-wl calibration piece too big\n"); return false;}
        for (unsigned i = 0; i < sizeof piece; i++) piece[i] = i < end - start ? gNv[start + i] : 0;
        if (!mcu_post(kCe, 0x48, piece, sizeof piece)) return false;
        settle(5);
        start = ofs = end; n++;
    }
    wipe(piece, sizeof piece);
    IOLog("K-wl calibration data sent in %u pieces (%s)\n", n, ret == -1 ? "end of list" : "BAD list");
    return ret == -1;
}
constexpr uint8_t kBssIdx = 0, kOmacIdx = 0, kBmcWcid = 19, kStaWcid = 1;
constexpr uint8_t kQVo = 3, kQBe = 1;
bool step_mode() {
    uint8_t dbdc[36] = {};
    dbdc[4] = 1; dbdc[6] = 36;
    const int got = mcu_call(kCe, 0x28, dbdc, sizeof dbdc, kEidDbdcDone, 1000, 36, nullptr, 0);
    IOLog("K-wl DBDC off: %s\n", got >= 0 ? "answered" : "no answer (buntOS does not wait either)");
    uint8_t filt[68] = {};
    filt[0] = 0x01 | 0x04 | 0x08;   // DIRECTED | ALL_MULTICAST | BROADCAST
    if (!mcu_post(kCe, 0x0a, filt, sizeof filt)) return false;
    settle(20);
    return true;
}
bool step_bss(bool active) {
    uint8_t req[12] = {};
    req[0] = kBssIdx; req[1] = active ? 1 : 0; req[2] = 0; req[3] = kOmacIdx;
    memcpy(req + 4, gOwn, 6);
    req[10] = kBmcWcid; req[11] = 0;
    IOLog("K-wl BSS %u %s\n", kBssIdx, active ? "activate" : "deactivate");
    if (!mcu_post(kCe, 0x11, req, sizeof req)) return false;
    settle(20);
    gBssUp = active;
    return true;
}
bool step_bss_on() {return step_bss(true);}
// CE 0x0f channel domain, old form (probe step_domain with the JP branch only): passive set empty, then 2.4 GHz 1-13, 5 GHz 36-48
bool step_domain() {
    struct Sub {uint8_t cls, band, span, first, n;};
    const Sub allJp[] = {{81, 1, 1, 1, 13}, {115, 2, 4, 36, 4}};
    IOLog("K-wl channel domain JP (1-13, 36-48)\n");
    for (unsigned pass = 0; pass < 2; pass++) {
        uint8_t req[64] = {};
        req[0] = 'P'; req[1] = 'J';
        req[2] = pass == 0 ? 1 : 0;
        const unsigned nSub = pass == 0 ? 0 : 2;
        for (unsigned i = 0; i < nSub; i++) {
            uint8_t *e = req + 4 + 8 * i;
            e[0] = allJp[i].cls; e[1] = allJp[i].band; e[2] = allJp[i].span; e[3] = allJp[i].first; e[4] = allJp[i].n;
        }
        req[60] = 0; req[61] = 2;
        if (!mcu_post(kCe, 0x0f, req, sizeof req)) return false;
        settle(20);
    }
    return true;
}
bool step_hdr_trans_off() {return rmw(kMdpDcr0, 1u << 19, 0, "MDP_DCR0 RX_HDR_TRANS off");}   // (probe step_join, buntOS 0065:114-123)

// ---- station commands (probe, with the join's SSID instead of the build-time one) --------------------------------------------------
uint16_t rate_bits(bool basicOnly) {
    static const uint8_t r500[] = {2, 4, 11, 22, 44, 66, 12, 18, 24, 36, 48, 72, 96, 108};
    uint16_t bits = 0;
    for (unsigned i = 0; i < gT.nRates + gT.nExt; i++) {
        const uint8_t v = i < gT.nRates ? gT.rates[i] : gT.extRates[i - gT.nRates];
        if (basicOnly && !(v & 0x80)) continue;
        for (unsigned j = 0; j < sizeof r500; j++) if ((v & 0x7f) == r500[j]) bits |= (uint16_t)(1u << j);
    }
    return bits;
}
bool sta_record(bool assoc, uint16_t aid, uint8_t *answer = nullptr) {   // CE 0x13, 200 bytes; state 3 answered (any id, our seq)
    uint8_t s[200] = {};
    s[0] = kStaWcid; s[1] = 0x41;
    memcpy(s + 2, gT.bssid, 6);
    s[8] = (uint8_t)aid; s[9] = (uint8_t)(aid >> 8); s[10] = 10;
    s[12] = kBssIdx;
    s[13] = (uint8_t)(gT.band == 1 ? 0x03 : 0x08);
    const uint16_t op = rate_bits(false), basic = rate_bits(true);
    s[14] = (uint8_t)op; s[15] = (uint8_t)(op >> 8); s[16] = (uint8_t)basic; s[17] = (uint8_t)(basic >> 8);
    s[18] = 0;
    s[20] = assoc ? 2 : 0;
    s[23] = 1;
    s[50] = (uint8_t)(gT.rssi * 2 + 220);
    s[51] = assoc;
    s[54] = kStaWcid; s[55] = 0xff;
    s[68] = 3;
    s[74] = gT.band == 1 ? 0x00 : 0x4b;
    s[76] = 1; s[77] = 1;
    s[92] = 64; s[93] = 64;
    s[96] = 0xff; s[97] = 0xff;
    s[129] = 1;
    if (!assoc) return mcu_post(kCe, 0x13, s, sizeof s);
    const int got = mcu_call(kCe, 0x13, s, sizeof s, kEidAny, 3000, 36, answer, answer ? 8 : 0);
    IOLog("K-wl STA record state 3: %s\n", got >= 0 ? "answered" : "no answer");
    return true;   // (the probe went on without the answer too)
}
bool bss_info(bool connected) {   // CE 0x12, 116 bytes
    uint8_t b[116] = {};
    b[0] = kBssIdx; b[1] = connected ? 0 : 1; b[2] = 0;
    if (connected) {
        b[3] = gT.ssidLen;
        memcpy(b + 4, gT.ssid, gT.ssidLen);
        memcpy(b + 36, gT.bssid, 6);
        b[42] = 0;
        const uint16_t op = rate_bits(false);
        b[44] = (uint8_t)op; b[45] = (uint8_t)(op >> 8);
        b[48] = kStaWcid;
        b[53] = gSecure ? 7 : 0; b[54] = gSecure ? 6 : 1;   // AUTH_WPA2_PSK + ENC_CCMP, or AUTH_OPEN + ENC_DISABLED (open: UNVERIFIED)
        b[55] = (uint8_t)(gT.band == 1 ? 0x03 : 0x08);
    } else {
        b[48] = 0xff; b[53] = 0; b[54] = 1;
        b[55] = gT.band == 1 ? 0x03 : 0x08;
    }
    const uint16_t basic = rate_bits(true);
    b[46] = (uint8_t)basic; b[47] = (uint8_t)(basic >> 8);
    b[50] = gT.band == 1 ? 0x00 : 0x4b;
    b[52] = gT.band == 1 ? 1 : 3;
    b[58] = kBmcWcid;
    b[68] = kBssIdx; b[69] = gT.band; b[70] = gT.chan;
    b[81] = (gT.capab & 0x20) ? 1 : 0; b[82] = (gT.capab & 0x400) ? 1 : 0;
    b[88] = 2; b[89] = 2;
    b[90] = 0xff; b[93] = 2;
    gWipeNext = connected;
    const bool ok = mcu_post(kCe, 0x12, b, sizeof b);
    wipe(b, sizeof b);
    return ok;
}
bool ch_privilege(bool request) {   // CE 0x1c, 24 bytes; JOIN, 2000 ms
    uint8_t c[24] = {};
    c[0] = kBssIdx; c[1] = 1; c[2] = request ? 0 : 1;
    if (request) {c[3] = gT.chan; c[5] = gT.band; c[9] = 0; c[12] = 0xd0; c[13] = 0x07;}
    c[10] = 0xff;
    return mcu_post(kCe, 0x1c, c, sizeof c);
}
bool key_cmd(bool add, bool pairwise) {   // CE 0x07, 64 bytes
    uint8_t k[64] = {};
    k[0] = add; k[1] = pairwise; k[2] = pairwise; k[3] = 0;
    memcpy(k + 4, gT.bssid, 6);
    k[10] = kBssIdx; k[11] = 4;
    k[12] = pairwise ? 0 : (uint8_t)gWpa.group_index;
    k[13] = 16;
    k[14] = pairwise ? kStaWcid : (uint8_t)(19 - gWpa.group_index);
    if (add) {
        const uint8_t *src = pairwise ? gWpa.pairwise : gWpa.group;
        for (unsigned i = 0; i < 16; i++) k[16 + i] = src[i];
        if (!pairwise) for (unsigned i = 0; i < 8; i++) k[48 + i] = gWpa.group_counter[i];
    }
    gWipeNext = true;
    const bool ok = mcu_post(kCe, 0x07, k, sizeof k);
    wipe(k, sizeof k);
    IOLog("K-wl key %s: %s, %s\n", add ? "installed" : "removed", pairwise ? "pairwise" : "group", ok ? "sent" : "NOT sent");
    return ok;
}

// A host-built 802.11 frame on TX ring 0 (probe tx_frame: CT mode, TXD + hw TXP, the frame behind it). `wait`: management and
// EAPOL frames wait (lock given up) for a slot and for the DMA to take the descriptor; data frames do not.
bool tx_frame(const uint8_t *frm, uint32_t len, uint8_t wcid, uint8_t qIdx, bool protect, const char *what, bool wait) {
    Ring &r = gTx0;
    if (!gRingsUp || gDmaOff || gFwDead || len > r.bufSize - 0x100 || len < 24) return false;
    // v112: no TX once a TX-free notice could not be parsed; no data once the stop closed the data path; nothing from another
    // thread while the stop runs
    if (gTxSuspect || aborting() || (((frm[0] >> 2) & 3) == 2 && gDataClosed)) {bump(kStTxNoSlot); return false;}
    for (unsigned t = 0;; t++) {
        // v112c (reviewer): every refusal again on every round, before the slot check (pump_locked may have marked TX suspect,
        // the stop may have started during the nap)
        if (!gRingsUp || gDmaOff || gFwDead || gTxSuspect || aborting() || (((frm[0] >> 2) & 3) == 2 && gDataClosed)) {
            bump(kStTxNoSlot); return false;
        }
        if (inflight(r) < r.ndesc - 1 && slot_free(r.head % r.slots)) break;
        if (!wait || t >= 50) {bump(kStTxNoSlot); return false;}
        pump_locked();
        nap(1);
    }
    const unsigned idx = r.head, slot = idx % r.slots;
    const uint32_t slotOff = bufOff(r, idx), frameOff = slotOff + 0x100;
    const uint8_t fc0 = frm[0], type = (fc0 >> 2) & 3, sub = fc0 >> 4;
    const uint32_t hdrLen = 24 + ((type == 2 && (sub & 8)) ? 2 : 0);
    const bool mcast = frm[4] & 1;
    const bool fixed = !(type == 2 && (gBits & kBitAutoRate));
    const uint8_t rate = (gT.band == 1 && type != 2) ? 0x00 : 0x4b;   // CCK 1M for 2.4 GHz management (probe), else OFDM 6M
    uint8_t w[64] = {};
    auto put32 = [&](unsigned at, uint32_t v) {for (unsigned b = 0; b < 4; b++) w[at + b] = (uint8_t)(v >> (8 * b));};
    put32(0, ((len + 32) & 0xffff) | (0u << 23) | ((uint32_t)qIdx << 25));
    put32(4, (1u << 31) | (wcid & 0x3ff) | (2u << 16) | ((hdrLen / 2) << 11) | (0u << 20));
    put32(8, ((uint32_t)type << 4) | sub | (mcast ? 1u << 10 : 0) | (fixed ? 1u << 31 : 0) | (1u << 13));
    put32(12, (15u << 11) | (protect ? 1u << 1 : 0) | (1u << 28));
    if (fixed) put32(24, (1u << 2) | ((uint32_t)rate << 16));
    put32(28, ((uint32_t)type << 20) | ((uint32_t)sub << 16));
    const uint8_t gen = (uint8_t)(gSlot[slot].gen % 255 + 1);            // v112: 1..255, a new generation at every use
    const uint16_t token = (uint16_t)(slot | (uint16_t)gen << 7);         // 15 bits: slot | generation << 7
    w[32] = (uint8_t)token; w[33] = (uint8_t)((token >> 8) | 0x80);      // msdu_id | MT_MSDU_ID_VALID
    put32(40, winPa(frameOff));
    w[44] = (uint8_t)len; w[45] = (uint8_t)(((len >> 8) & 0x0f) | 0x80);
    winCopyIn(slotOff, w, 64);
    winCopyIn(frameOff, frm, len);   // v112: the real length (winCopyIn zero-pads the last word; no read past `frm`)
    const uint32_t d = descOff(r, idx);
    *winW(d + 0) = winPa(slotOff); *winW(d + 8) = 0; *winW(d + 12) = 0;
    *winW(d + 4) = (64u << 16) | kDescLast0;
    gSlot[slot] = {true, gen, now_ms()};
    r.head = (r.head + 1) % r.ndesc;
    if (!wr(ringReg(r) + 8, r.head, "tx-data0 cpu_idx", true)) return false;
    gLastTxMs = now_ms();
    if (!wait) return true;
    const uint64_t t0 = now_ms();
    while (!consumed(r, idx) && now_ms() - t0 < 100 && !aborting()) nap(1);
    const bool taken = consumed(r, idx);
    if (gVerbose || !taken) IOLog("K-wl frame out: %s, %u bytes, token %u, %s\n", what, len, token, taken ? "taken by the DMA" : "NOT taken");
    return taken;
}
bool in_grant(const char *what) {
    if (gGrantStart && now_ms() + 200 <= gGrantStart + gGrantMs) return true;
    IOLog("K-wl %s not sent: outside the channel grant\n", what);
    return false;
}
uint8_t gRsnIe[22] = {48, 20, 1, 0, 0x00, 0x0f, 0xac, 4, 1, 0, 0x00, 0x0f, 0xac, 4, 1, 0, 0x00, 0x0f, 0xac, 2, 0, 0};
bool eapol_out(const uint8_t *msg, unsigned len, const char *what) {   // ToDS data with LLC/SNAP 88 8e; protected once keyed
    static uint8_t d[400];
    if (len + 32 > sizeof d) return false;
    uint32_t p = 0;
    d[p++] = 0x08; d[p++] = (uint8_t)(0x01 | (gKeyed ? 0x40 : 0));
    d[p++] = 0; d[p++] = 0;
    memcpy(d + p, gT.bssid, 6); p += 6;
    memcpy(d + p, gOwn, 6); p += 6;
    memcpy(d + p, gT.bssid, 6); p += 6;
    d[p++] = 0; d[p++] = 0;
    const uint8_t llc[8] = {0xaa, 0xaa, 0x03, 0, 0, 0, 0x88, 0x8e};
    memcpy(d + p, llc, 8); p += 8;
    memcpy(d + p, msg, len); p += len;
    const bool ok = tx_frame(d, p, kStaWcid, kQVo, gKeyed, what, true);
    wipe(d, p);
    return ok;
}

// ---- data: Ethernet <-> 802.11 ------------------------------------------------------------------------------------------------
uint8_t gEthTx[HAKIOS_NET_FRAME_MAX], gWifiTx[24 + 8 + HAKIOS_NET_FRAME_MAX];
bool data_out_locked(const uint8_t *eth, uint32_t len) {
    if (gDataClosed || !gLinked || len < 14 || !same6(eth + 6, gOwn)) return false;   // (only our own source address: no bridging)
    uint8_t *d = gWifiTx;
    uint32_t p = 0;
    d[p++] = 0x08; d[p++] = (uint8_t)(0x01 | (gKeyed ? 0x40 : 0));    // data, ToDS (+ Protected: hardware CCMP, no IV)
    d[p++] = 0; d[p++] = 0;
    memcpy(d + p, gT.bssid, 6); p += 6;     // A1 receiver = the AP
    memcpy(d + p, gOwn, 6); p += 6;         // A2 transmitter = us
    memcpy(d + p, eth, 6); p += 6;          // A3 = the Ethernet destination
    d[p++] = 0; d[p++] = 0;                 // sequence: the hardware's
    const uint8_t llc[6] = {0xaa, 0xaa, 0x03, 0, 0, 0};
    memcpy(d + p, llc, 6); p += 6;
    memcpy(d + p, eth + 12, len - 12); p += len - 12;   // EtherType + payload
    const bool eapol = eth[12] == 0x88 && eth[13] == 0x8e;
    const bool ok = tx_frame(d, p, kStaWcid, eapol ? kQVo : kQBe, gKeyed, "data", false);
    if (ok) bump(kStTxData);
    return ok;
}

// ---- scan / join / leave (probe step_scan, step_join, step_assoc, step_4way, step_keys, teardown's first half) -------------------
uint8_t gScanSeqNum;
bool scan_locked(const hakios_sta_scan *what) {
    static uint8_t q[1192];
    for (unsigned i = 0; i < sizeof q; i++) q[i] = 0;
    const bool active = !what->passive;
    gScanSeqNum = (uint8_t)(gScanSeqNum % 0x7f + 1);
    q[0] = gScanSeqNum;
    q[1] = kBssIdx;
    q[2] = active ? 1 : 0;
    q[3] = 1;                           // wildcard SSID (a directed SSID is not implemented: hidden networks are not found)
    q[4] = 0;
    q[5] = active ? 2 : 0;
    q[6] = 1u << 5;
    q[7] = 1;
    struct Ch {uint8_t band, ch;};
    Ch list[24]; unsigned n = 0;
    auto wanted = [&](unsigned c) {
        if (!what->frequency_count) return true;
        for (unsigned i = 0; i < what->frequency_count && i < 64; i++) if (freq_chan(what->frequencies[i]) == c) return true;
        return false;
    };
    for (uint8_t c = 1; c <= 13; c++) if (wanted(c)) list[n++] = {1, c};
    for (uint8_t c = 36; c <= 48; c += 4) if (wanted(c)) list[n++] = {2, c};
    if (!n) return false;
    q[158] = 4; q[159] = (uint8_t)n;
    for (unsigned i = 0; i < n; i++) {q[160 + 2 * i] = list[i].band; q[161 + 2 * i] = list[i].ch;}
    for (unsigned i = 0; i < 6; i++) q[1110 + 2 + i] = 0xff;
    for (unsigned i = 0; i < gNHeard; i++) wipe(&gHeard[i], sizeof gHeard[i]);
    gNHeard = 0;
    gScanDone = false;
    gScanRecording = true;
    if (!mcu_post(kCe, 0x03, q, sizeof q)) {gScanRecording = false; return false;}
    const bool done = wait_until([] {return gScanDone;}, 10000);
    settle(500);                        // late frames of the last channel
    gScanRecording = false;
    if (!done) {                        // CE 0x1b scan cancel (probe teardown)
        const uint8_t req[4] = {gScanSeqNum, 0, 0, 0};
        if (mcu_post(kCe, 0x1b, req, sizeof req)) settle(200);
    }
    IOLog("K-wl scan %s: %u BSS on %u channels (%s)\n", done ? "done" : "NOT done", gNHeard, n, active ? "active" : "passive");
    return done || gNHeard > 0;
}
const Heard *find_heard(const hakios_sta_join *what) {
    const bool anyBssid = !(what->bssid[0] | what->bssid[1] | what->bssid[2] | what->bssid[3] | what->bssid[4] | what->bssid[5]);
    const Heard *best = nullptr;
    for (unsigned i = 0; i < gNHeard; i++) {
        const Heard &h = gHeard[i];
        if (!h.used || h.bss.ssid_length != what->ssid_length || memcmp(h.bss.ssid, what->ssid, what->ssid_length)) continue;
        if (!anyBssid && !same6(h.bss.bssid, what->bssid)) continue;
        if (!best || h.bss.rssi > best->bss.rssi) best = &h;
    }
    return best;
}
void target_from(const Heard &h) {
    wipe(&gT, sizeof gT);
    memcpy(gT.bssid, h.bss.bssid, 6);
    gT.ssidLen = h.bss.ssid_length; memcpy(gT.ssid, h.bss.ssid, gT.ssidLen);
    gT.chan = (uint8_t)freq_chan(h.bss.frequency); gT.rxChan = h.rxChan; gT.band = gT.chan > 14 ? 2 : 1;
    gT.rssi = h.bss.rssi; gT.beaconInt = h.bss.beacon_interval; gT.capab = h.bss.capability;
    parse_ies(gT, h.bss.elements, h.bss.elements_length);
    gT.seen = true;
}
hakios_sta_bss gJoinedBss;   // the heard entry of the network joined (for state())

void leave_locked(bool deauth) {
    if (aborting()) return;   // v112: the stop does the leave (with the flags below still telling it what is in)
    if (deauth && gAuthSent && !gFwDead) {
        uint8_t da[26] = {0xc0, 0x00};
        memcpy(da + 4, gT.bssid, 6); memcpy(da + 10, gOwn, 6); memcpy(da + 16, gT.bssid, 6);
        da[24] = 3;
        tx_frame(da, sizeof da, kStaWcid, kQVo, false, "deauthentication", true);   // (never protected: no MFP here)
        settle(100);
    }
    if (!gFwDead) {
        if (gPtkIn) key_cmd(false, true);
        if (gGtkIn) key_cmd(false, false);
        if (gStaAdded) {const uint8_t rm[4] = {0, kStaWcid, kBssIdx, 0}; mcu_post(kCe, 0x14, rm, sizeof rm);}
        if (gBssConnected) bss_info(false);
        if (gRocHeld) ch_privilege(false);
        settle(20);
    }
    gPtkIn = gGtkIn = gStaAdded = gBssConnected = gRocHeld = gAuthSent = gAssocd = gKeyed = gLinked = false;
    gGrantStart = 0;
    wipe(&gWpa, sizeof gWpa); wipe(&gMail, sizeof gMail); wipe(gPtkCopy, sizeof gPtkCopy); wipe(gGtkCopy, sizeof gGtkCopy);
    gGtkCopyLen = gGtkCopyIdx = 0;
    const uint8_t band = gT.band, chan = gT.chan;
    wipe(&gT, sizeof gT);
    gT.band = band; gT.chan = chan;   // (the next bss_info(false) still names a band)
    wipe(&gJoinedBss, sizeof gJoinedBss);
}

bool install_keys_locked() {   // probe step_keys + no reinstallation of a key already in (KRACK), as MT6768 wf_eapol
    if (gWpa.group_length != 16) {IOLog("K-wl group key of %u bytes: not CCMP-128\n", gWpa.group_length); return false;}
    if (!gPtkIn || memcmp(gPtkCopy, gWpa.pairwise, 16)) {
        if (!key_cmd(true, true)) return false;
        gPtkIn = true; memcpy(gPtkCopy, gWpa.pairwise, 16);
    }
    if (!gGtkIn || gGtkCopyLen != gWpa.group_length || gGtkCopyIdx != gWpa.group_index || memcmp(gGtkCopy, gWpa.group, 16)) {
        if (!key_cmd(true, false)) return false;
        gGtkIn = true; memcpy(gGtkCopy, gWpa.group, 16); gGtkCopyLen = gWpa.group_length; gGtkCopyIdx = gWpa.group_index;
    }
    return true;
}

int join_locked(const hakios_sta_join *what, const uint8_t pmk[32]) {
    const Heard *best = find_heard(what);
    if (!best) {hakios_sta_scan all = {}; scan_locked(&all); best = find_heard(what);}
    if (!best) {IOLog("K-wl join: the network asked for is not heard\n"); return ENOENT;}
    target_from(*best);
    gJoinedBss = best->bss;
    // probe v110b C1: only a channel of our JP domain, in the band the beacon was received on
    const uint8_t c = gT.chan;
    const bool okChan = (c >= 1 && c <= 13) || c == 36 || c == 40 || c == 44 || c == 48;
    const bool okBand = gT.rxChan != 0 && ((c > 14) == (gT.rxChan > 14));
    if (!okChan || !okBand) {IOLog("K-wl join: channel %u (received on %u) not allowed here\n", c, gT.rxChan); return EOPNOTSUPP;}
    gSecure = what->security == HAKIOS_STA_WPA2_PSK;
    if (gSecure) {
        bool ccmp = false, psk = false;
        for (unsigned i = 0; i < gT.nPairwise; i++) ccmp |= gT.pairwise[i] == 4;
        for (unsigned i = 0; i < gT.nAkm; i++) psk |= gT.akm[i] == 2;
        if (!gT.rsn || !ccmp || !psk || gT.groupCipher != 4 || (gT.rsnCaps & 0x40)) {
            IOLog("K-wl join: not WPA2-PSK/CCMP without required MFP: not supported\n");
            return EPROTONOSUPPORT;
        }
    } else if (gT.rsn || (gT.capab & 0x10)) {
        IOLog("K-wl join: an open join asked for a protected network\n");
        return EPROTONOSUPPORT;
    }
    IOLog("K-wl join: ch %u rssi %d dBm capab %04x rates %u+%u %s\n", gT.chan, gT.rssi, gT.capab, gT.nRates, gT.nExt,
          gSecure ? "WPA2-PSK/CCMP" : "open");
    // STA record state 1, channel privilege JOIN and its grant
    if (!sta_record(false, 0)) return EIO;
    gStaAdded = true;
    settle(20);
    gGrant.seen = false;
    if (!ch_privilege(true)) return EIO;
    gRocHeld = true;
    if (!wait_until([] {return gGrant.seen;}, 4000) || gGrant.buf[1] != 1 || gGrant.buf[2] != 0) {
        IOLog("K-wl join: channel privilege %s\n", gGrant.seen ? "refused" : "not granted");
        return ETIMEDOUT;
    }
    gGrantStart = now_ms();
    gGrantMs = dw(gGrant.buf, 12);
    if (!gGrantMs || gGrantMs > 2000) gGrantMs = 2000;
    // Authentication, open system
    uint8_t a[30] = {0xb0, 0x00};
    memcpy(a + 4, gT.bssid, 6); memcpy(a + 10, gOwn, 6); memcpy(a + 16, gT.bssid, 6);
    a[26] = 1;
    gMail.deauthSeen = false;
    for (unsigned attempt = 1; attempt <= 2; attempt++) {
        gMail.authSeen = false;
        if (!in_grant("authentication")) return ETIMEDOUT;
        gAuthSent = true;
        if (!tx_frame(a, sizeof a, kStaWcid, kQVo, false, "authentication", true)) return EIO;
        if (wait_until([] {return gMail.authSeen || gMail.deauthSeen;}, 400) && gMail.authSeen) break;
    }
    if (!gMail.authSeen) {IOLog("K-wl join: no authentication answer\n"); return ETIMEDOUT;}
    if (gMail.authSeq != 2 || gMail.authStatus != 0) {IOLog("K-wl join: authentication refused, status %u\n", gMail.authStatus); return ECONNREFUSED;}
    // Association Request
    static uint8_t q[256];
    for (unsigned i = 0; i < sizeof q; i++) q[i] = 0;
    memcpy(q + 4, gT.bssid, 6); memcpy(q + 10, gOwn, 6); memcpy(q + 16, gT.bssid, 6);
    uint32_t p = 24;
    const uint16_t cap = gT.capab & (0x0001 | 0x0010 | 0x0020 | 0x0400);
    q[p++] = (uint8_t)cap; q[p++] = (uint8_t)(cap >> 8); q[p++] = 10; q[p++] = 0;
    q[p++] = 0; q[p++] = gT.ssidLen; memcpy(q + p, gT.ssid, gT.ssidLen); p += gT.ssidLen;
    q[p++] = 1; q[p++] = gT.nRates; memcpy(q + p, gT.rates, gT.nRates); p += gT.nRates;
    if (gT.nExt) {q[p++] = 50; q[p++] = gT.nExt; memcpy(q + p, gT.extRates, gT.nExt); p += gT.nExt;}
    if (gSecure) {memcpy(q + p, gRsnIe, sizeof gRsnIe); p += sizeof gRsnIe;}
    gMail.eapolSeen = false;   // (cleared here so a message 1 right after the answer is kept: probe v110b)
    for (unsigned attempt = 1; attempt <= 2; attempt++) {
        gMail.assocSeen = false;
        if (!in_grant("association request")) {wipe(q, sizeof q); return ETIMEDOUT;}
        if (!tx_frame(q, p, kStaWcid, kQVo, false, "association request", true)) {wipe(q, sizeof q); return EIO;}
        if (wait_until([] {return gMail.assocSeen || gMail.deauthSeen;}, 400) && gMail.assocSeen) break;
    }
    wipe(q, sizeof q);
    if (!gMail.assocSeen) {IOLog("K-wl join: no association answer%s\n", gMail.deauthSeen ? " (deauthenticated)" : ""); return ETIMEDOUT;}
    IOLog("K-wl join: association answer: status %u aid %u\n", gMail.assocStatus, gMail.aid);
    if (gMail.assocStatus != 0) return ECONNREFUSED;
    gAssocd = true;
    if (!bss_info(true)) return EIO;
    gBssConnected = true;
    settle(20);
    sta_record(true, gMail.aid);
    if (gRocHeld) {ch_privilege(false); gRocHeld = false;}
    // WPA2 four-way handshake on the host (hakios_wpa.c), the keys into the firmware
    if (gSecure) {
        wipe(&gWpa, sizeof gWpa);
        memcpy(gWpa.pmk, pmk, 32);
        memcpy(gWpa.own, gOwn, 6); memcpy(gWpa.peer, gT.bssid, 6);
        read_random(gWpa.own_nonce, sizeof gWpa.own_nonce);
        gWpa.rsn = gRsnIe; gWpa.rsn_length = sizeof gRsnIe;
        static uint8_t reply[LX_WPA_REPLY_MOST];
        bool keys = false, any = false;
        for (unsigned msg = 0; msg < 4 && !keys; msg++) {
            if (!wait_until([] {return gMail.eapolSeen || gMail.deauthSeen;}, 3000) || !gMail.eapolSeen) {
                IOLog("K-wl join: no EAPOL message from the AP%s\n", gMail.deauthSeen ? " (deauthenticated)" : "");
                break;
            }
            any = true;
            unsigned rlen = 0; const char *why = "";
            const int r = lx_wpa_message(&gWpa, gMail.eapol, gMail.eapolLen, reply, &rlen, &why);
            IOLog("K-wl EAPOL in: %u bytes -> %s%s\n", gMail.eapolLen, r == LX_WPA_ANSWER ? "message 1, answering" :
                  r == LX_WPA_KEYS ? "message 3, answering" : r == LX_WPA_GROUP ? "group message" : r == LX_WPA_NOTHING ?
                  "not for us" : "BAD: ", r == LX_WPA_BAD ? why : "");
            wipe(gMail.eapol, sizeof gMail.eapol);
            gMail.eapolSeen = false;
            if (r == LX_WPA_BAD) break;
            if (r == LX_WPA_ANSWER || r == LX_WPA_KEYS || r == LX_WPA_GROUP) {
                if (!eapol_out(reply, rlen, r == LX_WPA_ANSWER ? "EAPOL message 2" : "EAPOL message 4")) break;
                if (r == LX_WPA_KEYS) keys = true;
            }
        }
        wipe(reply, sizeof reply);
        if (!keys) return any ? EAUTH : ETIMEDOUT;   // (EAUTH -> ASSOCIATE_RESULT 21 "invalid PMK": a wrong passphrase)
        if (!install_keys_locked()) return EIO;
        gKeyed = true;
        settle(50);
    }
    if (gBits & kBitPsCam) {const uint8_t cam[4] = {kBssIdx, 0, 0, 0}; mcu_post(kCe, 0x05, cam, sizeof cam);}   // UNVERIFIED on soc7_0
    gLinked = true;
    gLastApRxMs = gLastTxMs = now_ms();
    return 0;
}

// a group-key (or PTK) rekey while joined, from the poll thread (lx_wpa_message GROUP / KEYS)
void rekey_locked() {
    static uint8_t reply[LX_WPA_REPLY_MOST];
    unsigned rlen = 0; const char *why = "";
    const int r = lx_wpa_message(&gWpa, gMail.eapol, gMail.eapolLen, reply, &rlen, &why);
    wipe(gMail.eapol, sizeof gMail.eapol);
    gMail.eapolSeen = false;
    IOLog("K-wl EAPOL while joined: %s%s\n", r == LX_WPA_GROUP ? "group rekey" : r == LX_WPA_KEYS ? "pairwise rekey" :
          r == LX_WPA_ANSWER ? "message 1 again" : r == LX_WPA_NOTHING ? "not for us" : "BAD: ", r == LX_WPA_BAD ? why : "");
    if (r == LX_WPA_ANSWER || r == LX_WPA_KEYS || r == LX_WPA_GROUP) {
        if (eapol_out(reply, rlen, "EAPOL rekey answer") && r != LX_WPA_ANSWER) install_keys_locked();
    }
    wipe(reply, sizeof reply);
}

// probe teardown's end: BSS off if up (withBss), WFDMA TX/RX enable cleared AND confirmed cleared, then idle confirmed; only
// then the frame, command and RX slots are wiped. v112 (reviewer): both conditions are checked and logged separately.
void dma_off_locked(bool withBss = true, bool wipeShared = true) {
    if (withBss && gBssUp && !gFwDead) step_bss(false);
    rmw(kGloCfg, kGloTxEn | kGloRxEn, 0, "GLO_CFG DMA off");
    const uint32_t g = rd(kGloCfg);
    const bool enOff = g != 0xdeadbeef && !(g & (kGloTxEn | kGloRxEn));
    const bool idle = poll(kGloCfg, kGloTxBusy | kGloRxBusy, 0, 100, "WFDMA idle");
    gDmaOff = enOff && idle;
    IOLog("K-wl DMA off: enable bits %s (GLO_CFG %08x), %s\n", enOff ? "cleared" : "NOT cleared", g, idle ? "idle" : "NOT idle");
    if (!wipeShared) return;   // v112c (reviewer): FORCED stop without the lock: the lock owner may still touch these buffers
    if (gDmaOff && gWinVa) {
        winZero(gTx0.bufOff, gTx0.slots * gTx0.bufSize);
        winZero(gTx15.bufOff, gTx15.slots * gTx15.bufSize);
        winZero(0x20000, 0xa0000 - 0x20000);
    }
    wipe(gCmdStage, sizeof gCmdStage); wipe(gPkt, sizeof gPkt); wipe(gEthTx, sizeof gEthTx); wipe(gWifiTx, sizeof gWifiTx);
}

// ---- the snapshot state() reads (any thread, a spin lock only) ----------------------------------------------------------------------
struct Snap {Phase phase; hakios_sta_bss bss; int lastError;};
Snap gSnap;
int gLastError;
void snap_locked() {   // (gHw held)
    IOSimpleLockLock(gSnapLock);
    gSnap.phase = gPhase;
    if (gPhase == kJoined) {gSnap.bss = gJoinedBss; gSnap.bss.rssi = (int16_t)gT.rssi;}
    else wipe(&gSnap.bss, sizeof gSnap.bss);
    gSnap.lastError = gLastError;
    IOSimpleLockUnlock(gSnapLock);
    mt6897_wl_stats[kStPhase] = gPhase;
}

// the link state the stack has been told, brought in line with gLinked (outside gHw: ifnet_event may block)
bool gNetLinkShown;
IOLock *gLinkLock;   // (station thread and poll thread both apply; taken without gHw held)
void apply_link_to(bool want) {
    IOLockLock(gLinkLock);
    if (want != gNetLinkShown) {gNetLinkShown = want; hakios_net_link_state(want);}
    IOLockUnlock(gLinkLock);
}
void apply_link() {
    IOLockLock(gHw);
    const bool want = gLinked;
    IOLockUnlock(gHw);
    apply_link_to(want);
}

// ---- hakios_sta_ops ------------------------------------------------------------------------------------------------------------
int op_power(bool on) {
    int e = 0;
    if (gOpsClosed) return ENETDOWN;   // v112: closed by the stop
    IOLockLock(gHw);
    if (gOpsClosed) {IOLockUnlock(gHw); return ENETDOWN;}
    if (gFwDead) e = EIO;
    else if (!on) {if (gPhase == kJoined || gStaAdded) leave_locked(true); if (gBssUp) step_bss(false); gPhase = kOff;}
    else if (!gBssUp && !step_bss(true)) e = EIO;
    else gPhase = kIdle;
    snap_locked();
    IOLockUnlock(gHw);
    apply_link();
    IOLog("K-wl power %s: %d\n", on ? "on" : "off", e);
    return e;
}
int op_scan(const hakios_sta_scan *what) {
    int e = 0;
    if (gOpsClosed) return ENETDOWN;
    IOLockLock(gHw);
    if (gOpsClosed) e = ENETDOWN;
    else if (gPhase == kOff) e = ENETDOWN;
    else if (gFwDead) e = EIO;
    else if (gPhase == kJoined && !(gBits & kBitJoinedScan)) e = 0;   // answered from the heard table (joined: no off-channel scan)
    else {
        const Phase was = gPhase;
        gPhase = kScanning; snap_locked();
        e = scan_locked(what) ? 0 : EIO;
        if (aborting()) {IOLockUnlock(gHw); return EIO;}
        gPhase = was == kJoined && gLinked ? kJoined : kIdle; snap_locked();
    }
    IOLockUnlock(gHw);
    return e;
}
void op_heard(void (*each)(const hakios_sta_bss *bss, void *context), void *context) {
    static hakios_sta_bss one;   // (station thread only)
    if (gOpsClosed) return;
    IOLockLock(gHw);
    const uint64_t now = now_ms();
    bool joinedListed = false;
    for (unsigned i = 0; i < gNHeard; i++) {
        if (!gHeard[i].used) continue;
        one = gHeard[i].bss;
        one.age_ms = (uint32_t)(now - gHeard[i].lastMs);
        joinedListed |= gPhase == kJoined && same6(one.bssid, gJoinedBss.bssid);
        each(&one, context);
    }
    if (gPhase == kJoined && !joinedListed) {one = gJoinedBss; one.rssi = (int16_t)gT.rssi; one.age_ms = 0; each(&one, context);}
    IOLockUnlock(gHw);
}
int op_join(const hakios_sta_join *what) {
    uint8_t pmk[32];
    if (what->security == HAKIOS_STA_WPA2_PSK && what->passphrase_length)   // slow on purpose (8192 HMAC-SHA1): outside the lock
        lx_wpa_pmk(what->passphrase, what->passphrase_length, what->ssid, what->ssid_length, pmk);
    else
        memcpy(pmk, what->pmk, sizeof pmk);
    int e;
    if (gOpsClosed) {wipe(pmk, sizeof pmk); return ENETDOWN;}
    IOLockLock(gHw);
    if (gOpsClosed) e = ENETDOWN;
    else if (gPhase == kOff) e = ENETDOWN;
    else if (gFwDead) e = EIO;
    else {
        if (gPhase == kJoined || gStaAdded) leave_locked(true);
        gPhase = kJoining; snap_locked();
        e = join_locked(what, pmk);
        if (aborting()) {IOLockUnlock(gHw); wipe(pmk, sizeof pmk); return EIO;}   // v112: the stop leaves, not this thread
        if (e) leave_locked(gAuthSent);
        gLastError = e;
        gPhase = e ? kIdle : kJoined;
        bump(e ? kStJoinFail : kStJoinOk);
        snap_locked();
    }
    IOLockUnlock(gHw);
    wipe(pmk, sizeof pmk);
    apply_link();
    IOLog("K-wl join: %s (%d)\n", e ? "FAILED" : "joined, keys in", e);
    return e;
}
int op_leave() {
    if (gOpsClosed) return 0;
    IOLockLock(gHw);
    if (gOpsClosed) {IOLockUnlock(gHw); return 0;}
    if (gPhase == kJoined || gStaAdded) leave_locked(true);
    if (gPhase != kOff) gPhase = kIdle;
    snap_locked();
    IOLockUnlock(gHw);
    apply_link();
    return 0;
}
void op_state(struct hakios_sta_state *state) {
    IOSimpleLockLock(gSnapLock);
    state->phase = gSnap.phase == kOff ? HAKIOS_STA_OFF : gSnap.phase == kScanning ? HAKIOS_STA_SCANNING :
                   gSnap.phase == kJoining ? HAKIOS_STA_JOINING : gSnap.phase == kJoined ? HAKIOS_STA_JOINED : HAKIOS_STA_IDLE;
    state->bss = gSnap.bss;
    state->last_error = gSnap.lastError;
    IOSimpleLockUnlock(gSnapLock);
}
unsigned op_channels(hakios_sta_channel *channels, unsigned most) {   // the JP domain of step_domain: all active
    unsigned n = 0;
    for (unsigned c = 1; c <= 13 && n < most; c++) channels[n++] = {chan_freq(c), 0};
    for (unsigned c = 36; c <= 48 && n < most; c += 4) channels[n++] = {chan_freq(c), 0};
    return n;
}
hakios_sta_ops gOps = {op_power, op_scan, op_heard, op_join, op_leave, op_state, op_channels, {}};

bool link_transmit(mbuf_t packet, size_t length) {   // HakiosNet.c net_output (net_tx_lock held: one at a time)
    if (gDataClosed) return false;   // v112: the stop closes the data path before it takes the hardware lock
    if (length < 14 || length > sizeof gEthTx || mbuf_copydata(packet, 0, length, gEthTx) != 0) return false;
    IOLockLock(gHw);
    const bool ok = data_out_locked(gEthTx, (uint32_t)length);
    IOLockUnlock(gHw);
    return ok;
}
hakios_net_link gLink = {"MT6897 CONNSYS Wi-Fi", {}, true, false, link_transmit, nullptr};

// ---- the poll thread ------------------------------------------------------------------------------------------------------------
// hwlan-stop=<s> (v112, reviewer BLOCK): (1) close the data path and the station ops, and make every other thread's wait give up;
// (2) forget the standing join (its PMK) in HakiosSta.c; (3) take the hardware lock, bounded (3 s): with it, deauthenticate,
// remove the keys, the STA/BSS records and the channel privilege, BSS off, DMA enable cleared and confirmed, idle confirmed;
// without it (another thread stuck), FORCED: DMA enable cleared and idle checked without the deauth/key removal; (4) wipe the
// key copies; (5) the link down to the stack and to Apple80211. Does not wait for the station thread (hakios_sta_attach(NULL)
// would). A CONN bus that hangs an MMIO access cannot be bounded in software: that case ends in the watchdog / the 300 s reset.
void stop_all() {
    gDataClosed = true;
    gOpsClosed = true;
    gStopThread = current_thread();
    gAbort = true;
    hakios_sta_forget();
    bool locked = false;
    for (const uint64_t t0 = now_ms(); !(locked = IOLockTryLock(gHw)) && now_ms() - t0 < 3000;) IOSleep(1);
    const bool wasLinked = gLinked;
    if (locked) {
        if (gPhase == kJoined || gStaAdded || gAuthSent) leave_locked(true);
        dma_off_locked();
    } else {
        IOLog("K-wl stop: the hardware lock is not free after 3 s: FORCED (no deauthentication, no key removal)\n");
        gFwDead = true;   // (everything else refuses from here on)
        dma_off_locked(false, false);   // v112c (reviewer): DMA enable cleared and checked only; nothing shared is wiped
    }
    gRingsUp = false;     // (the pump and every sender stop, whatever the DMA reported)
    gLinked = gKeyed = false;
    if (locked) {   // v112c (reviewer): the WPA state, mail and key copies are wiped only while this thread holds the lock
        wipe(&gWpa, sizeof gWpa); wipe(&gMail, sizeof gMail); wipe(gPtkCopy, sizeof gPtkCopy); wipe(gGtkCopy, sizeof gGtkCopy);
        gGtkCopyLen = gGtkCopyIdx = 0;
        wipe(&gJoinedBss, sizeof gJoinedBss);
    } else {
        IOLog("K-wl stop: FORCED: key state left in RAM (the lock owner may still use it); nothing logged\n");
    }
    gPhase = kOff; snap_locked();
    if (locked) IOLockUnlock(gHw);
    apply_link_to(false);
    if (wasLinked) hakios_sta_lost(ECONNRESET);
    hakios_apple80211_summary();
    IOLog("K-wl stopped (hwlan-stop, %s): DMA %s; rx error drops %u, tx-free ignored %d, TX %s\n", locked ? "clean" : "FORCED",
          gDmaOff ? "enable cleared and idle" : "NOT confirmed off", gRxErrDrops, mt6897_wl_stats[kStTxFreeStale],
          gTxSuspect ? "had been STOPPED (suspect)" : "ok");
}
void poll_thread(void *, wait_result_t) {
    uint64_t lastLine = now_ms();
    for (;;) {
        bool lost = false, looked = false, linked = false;
        if (IOLockTryLock(gHw)) {
            looked = true;
            pump_locked();
            if (gLostReason && gPhase == kJoined) {
                IOLog("K-wl link lost: %s\n", gLostReason == kLostDeauth ? "deauthenticated/disassociated by the AP" :
                      gLostReason == kLostBeacon ? "beacon loss (firmware event 0x13, hwlan bit 0x80)" :
                      gLostReason == kLostSilence ? "nothing heard from the AP (hwlan-silence)" : "firmware assert");
                leave_locked(gLostReason == kLostBeacon || gLostReason == kLostSilence);
                gPhase = kIdle; gLastError = ECONNRESET; snap_locked();
                bump(kStLost); lost = true;
            }
            gLostReason = kLostNone;
            if (gPhase == kJoined && gSilenceS && now_ms() - gLastApRxMs > (uint64_t)gSilenceS * 1000) gLostReason = kLostSilence;
            // v112d (bit 0x40): a null-data frame (ToDS, no body, never protected) after 25 s without TX, so an idle station is
            // not aged out by the AP and the AP answers with frames our liveness sees
            if (gPhase == kJoined && (gBits & kBitKeepAlive) && now_ms() - gLastTxMs > 25000) {
                uint8_t nf[24] = {0x48, 0x01};
                memcpy(nf + 4, gT.bssid, 6); memcpy(nf + 10, gOwn, 6); memcpy(nf + 16, gT.bssid, 6);
                if (!tx_frame(nf, sizeof nf, kStaWcid, kQBe, false, "null-data keepalive", false)) gLastTxMs = now_ms();
            }
            if (gMail.eapolSeen && gPhase == kJoined && gSecure) rekey_locked();
            linked = gLinked;
            IOLockUnlock(gHw);
        }
        rxq_flush();
        if (looked) apply_link_to(linked);
        if (lost) hakios_sta_lost(ECONNRESET);
        const uint64_t now = now_ms();
        if (gStopAfterS && now >= (uint64_t)gStopAfterS * 1000 && !gStopped) {gStopped = true; stop_all(); return;}
        if (now - lastLine >= 30000) {
            lastLine = now;
            IOLog("K-wl carried: phase %d, out %d (refused %d, TX %s), to the stack %d (queue drops %d, rx error drops %u), tx-free %d "
                  "(entries ignored %d), events %d, joins %d ok %d failed, lost %d, IPv4 %s\n", mt6897_wl_stats[kStPhase],
                  mt6897_wl_stats[kStTxData], mt6897_wl_stats[kStTxNoSlot], gTxSuspect ? "STOPPED" : "ok", mt6897_wl_stats[kStRxUp],
                  mt6897_wl_stats[kStRxqDrop], gRxErrDrops, mt6897_wl_stats[kStTxFree], mt6897_wl_stats[kStTxFreeStale],
                  mt6897_wl_stats[kStUnsol], mt6897_wl_stats[kStJoinOk], mt6897_wl_stats[kStJoinFail], mt6897_wl_stats[kStLost],
                  hakios_net_has_ipv4() ? "yes" : "no");
        }
        IOSleep(gPollMs);
    }
}

// ---- bring-up, once ----------------------------------------------------------------------------------------------------------------
bool bring_up_locked() {
    struct Step {const char *name; bool (*fn)();};
    const Step chain[] = {{"OWN", step_own}, {"RING", step_rings}, {"TS", step_time_sync}, {"PHY", step_phy}, {"START", step_start},
                          {"CAP", step_cap}, {"NVR", step_nvr}, {"MODE", step_mode}, {"BSS", step_bss_on}, {"DOM", step_domain},
                          {"HDRTRANS", step_hdr_trans_off}};
    for (unsigned i = 0; i < sizeof chain / sizeof chain[0]; i++) {
        IOLog("K-wl step %s t=%llu ms\n", chain[i].name, now_ms());
        const bool ok = chain[i].fn();
        IOLog("K-wl step %s %s\n", chain[i].name, ok ? "ok" : "FAILED");
        if (!ok) {mt6897_wl_stats[kStFailed] = (int32_t)(i + 1); return false;}
    }
    return true;
}

}  // namespace

// Late-probe time (Mt6897ConnsysProbe.cpp mt6897_connsys_probe, hwlan bit 0x1): the address into the device tree before
// userland reads it. No hardware access, no classes: the calibration data is linked into the kernel.
extern "C" void mt6897_wifi_drv_early(void) {
    unsigned bits = 0;
    if (!PE_parse_boot_argn("hwlan", &bits, sizeof bits) || !(bits & kBitStart)) return;
    if (!nvram_load() || !gOwnOk) {IOLog("K-wl early: no valid MAC in the calibration data: nothing published\n"); return;}
    HakiosWLANPublishMac(gOwn);
}

// CONNSYS thread (Mt6897ConnsysProbe.cpp cs_thread) after a clean ROM step, WF side powered, conninfra wake released.
// en0 and the registry first (link down), then the firmware, then the station and the poll thread. Returns true if the
// station is attached. Nothing is torn down at the end (hwlan-stop=<s> does it on request).
extern "C" bool mt6897_wifi_drv_start(void) {
    unsigned bits = 0;
    if (!PE_parse_boot_argn("hwlan", &bits, sizeof bits) || !(bits & kBitStart)) return false;
    if (gStarted) return false;
    gStarted = true;
    gBits = bits;
    uint32_t v = 0;
    if (PE_parse_boot_argn("hwlan-poll", &v, sizeof v) && v >= 1 && v <= 50) gPollMs = v;
    v = 0;
    {   // v113d: without hwlan-stop, stop 60 s before hakios-stop-after (the reboot to Android), so the args need no hwlan-stop
        uint32_t after = 0;
        if (PE_parse_boot_argn("hakios-stop-after", &after, sizeof after) && after > 60) gStopAfterS = after - 60;
    }
    if (PE_parse_boot_argn("hwlan-stop", &v, sizeof v)) gStopAfterS = v;
    v = 0;
    if (PE_parse_boot_argn("hwlan-silence", &v, sizeof v)) gSilenceS = v;   // 0 = never
    IOLog("K-wl start bits=%#x poll=%u ms stop=%u s t=%llu ms\n", bits, gPollMs, gStopAfterS, now_ms());
    gHw = IOLockAlloc(); gRxqLock = IOLockAlloc(); gLinkLock = IOLockAlloc(); gSnapLock = IOSimpleLockAlloc();
    gHeard = (Heard *)IOMallocZero(sizeof(Heard) * kHeardMost);
    if (!gHw || !gRxqLock || !gLinkLock || !gSnapLock || !gHeard) {IOLog("K-wl no memory for the driver\n"); return false;}
    if (!nvram_load() || !gOwnOk) {IOLog("K-wl no valid MAC (calibration data): no interface\n"); return false;}
    memcpy(gLink.address, gOwn, 6);
    memcpy(gOps.address, gOwn, 6);
    if (!hakios_net_attach(&gLink)) IOLog("K-wl en0 NOT made (the station still comes up for the log)\n");
    IOLockLock(gHw);
    const bool ok = bring_up_locked();
    if (!ok && gRingsUp) dma_off_locked();
    gVerbose = (bits & kBitVerbose) != 0;
    gPhase = ok ? kIdle : kOff;
    snap_locked();
    IOLockUnlock(gHw);
    if (!ok) {IOLog("K-wl bring-up FAILED: en0 stays without a station\n"); return false;}
    thread_t t;
    if (kernel_thread_start(poll_thread, nullptr, &t) != KERN_SUCCESS) {
        IOLog("K-wl no poll thread: DMA off\n");
        IOLockLock(gHw); dma_off_locked(); gPhase = kOff; snap_locked(); IOLockUnlock(gHw);
        return false;
    }
    thread_deallocate(t);
    hakios_sta_attach(&gOps);
    IOLog("K-wl the radio is the station behind en0 (t=%llu ms)\n", now_ms());
    if ((bits & kBitAutoJoin) && hakios_wifi_ssid_len && hakios_wifi_ssid_len <= 32) {
        static hakios_sta_join given;
        wipe(&given, sizeof given);
        memcpy(given.ssid, hakios_wifi_ssid, hakios_wifi_ssid_len);
        given.ssid_length = (uint8_t)hakios_wifi_ssid_len;
        given.security = HAKIOS_STA_WPA2_PSK;
        memcpy(given.pmk, hakios_wifi_pmk, 32);
        IOLog("K-wl standing join of the private test network asked: %d\n", hakios_sta_ask_join_standing(&given));
        wipe(&given, sizeof given);
    }
    return true;
}
