// SPDX-License-Identifier: BSD-2-Clause-Patent
// HakiOS (draft, not built): MT6897 Wi-Fi "stage B": start the firmware LK loaded and get MCU answers back, polled.
// Runs only when Mt6897ConnsysProbe.cpp has brought the WF MCU to ROM idle (0x1d1e) in the same boot and calls
// mt6897_wifi_fw_start() (hcs bit 0x1000). No IRQ (WFDMA host interrupts stay masked), no mac80211, no data frames.
// Design, sources and risks: wififw-design.md (next to this file). All off unless boot-arg hwf=<mask> is set.
//
//   bit 0x001 OWN   after-ROM hand-over (0060:735-760): FW own (info), PCCIF reset, host CSR IRQ enable, driver own   WRITE CONN
//   bit 0x002 RING  WFDMA disable+reset, rings in the 20 MiB DMA window, RX buffers, prefetch, DMA enable          DMA starts
//   bit 0x004 TS    DMASHDL bypass clear (0066) + ROM command INIT 0x09 time sync: first command, first ROM answer
//   bit 0x008 PHY   ROM command INIT 0x08 PHY action (calibration with NVRAM tags 7/8/21/9, FEM none)   needs NVRAM (or 0x100)
//   bit 0x010 START ROM command INIT 0x42 firmware start, poll N9_RDY (0x180600f0 [1:0] == 3), DMASHDL init (0061)
//   bit 0x020 CAP   firmware command CE 0x8a NIC capability: proof of the firmware command path (types/lengths logged only)
//   bit 0x040 NVR   CE 0x48 calibration data in pieces (mt7921_soc_set_nvram), no answer awaited
//   bit 0x080 DOWN  at the end: WFDMA TX/RX DMA off and idle (the firmware is left in its state until the reset)
//   bit 0x100 EXP   allow PHY action with an empty NVRAM tag (experiment; never by default)
//   bit 0x8000 DRY  log every write/command it would make, touch nothing but reads
// v109 (Mt6897WifiScan.cpp, successor of Mt6897WifiFw.cpp v108f; same entry point, replaces it in the build; wifiscan-design.md):
//   events are matched by event id AND seq (v108g took an unsolicited eid 0x07 SLEEPY_INFO with seq 4 as the CE 0x8a answer);
//   received frames (type 2/8, or type 7 with flag 1) are parsed on rings 0 and 2 for the scan tally.
//   bit 0x200  MODE  CE 0x28 DBDC off (answer eid 0x78), CE 0x0a RX filter directed|all-multicast|broadcast (0065:942-980)
//   bit 0x400  BSS   CE 0x11 BSS activate: bss 0, omac 0, the NVRAM MAC (never logged), bmc wcid 19 (0065:1219-1243)
//   bit 0x800  DOM   CE 0x0f channel domain "00" in the old form, passive set then all (0062)
//   bit 0x1000 SCAN  CE 0x03 scan request, 1192 bytes (0063), passive, 2.4 GHz 1-13 + 5 GHz 36-48, 149-165; poll rings 0 and 2
//                    up to 10 s or scan done (eid 0x0d); tally BSS: channel, best RSSI, SSID length only (no SSID, no BSSID)
//   bit 0x2000 MACEN EXT 0x46 MAC_INIT_CTRL band 0 enable before DOM (mt7921 __mt7921_start; not in the vendor table) - fallback
//   bit 0x4000 ACTIVE active scan (wildcard probe requests on the air) instead of passive - off by default
//   DOWN (0x080) now also: CE 0x1b scan cancel if no scan done came, CE 0x11 BSS deactivate, then DMA off.
// Chain: OWN -> RING -> TS -> PHY -> START -> CAP -> NVR -> MODE -> BSS -> DOM -> SCAN; each needs the previous one set and
// successful. DOWN runs whenever RING ran (also after a failure). Sources: buntOS-TB375FC 0060 (soc.c, soc_mcu.c, soc_dma.c),
// 0061, 0062, 0063, 0065, 0066; mainline mt76 (dma.c, mt792x_dma.c, mt792x_core.c, mt76_connac_mcu.c, mt792x_regs.h,
// mt76_connac2_mac.h, mt7921/mac.c) as in tb375fc-linux; gen4m soc7_0 event ids (wsys_cmd_handler_fw.h). Log lines "K-wf".
// NVRAM (device calibration data with the MAC address) is never logged beyond size, tags and lengths. Scan results are never
// logged with SSID or BSSID (they identify the user's place and networks).
// v110 (Mt6897WifiConn.cpp, successor of v109d; replaces Mt6897WifiFw.cpp in the build; wificonn-design.md): join the user's
// test AP and prove the data path, all on the legacy CE commands of buntOS 0065 plus host-built 802.11 frames on TX ring 0.
//   DOM/SCAN use the country of the private credentials ("JP": 2.4 GHz 1-13, 5 GHz 36-48, no DFS) when any bit >= 0x10000 is set;
//   the scan also records the target (SSID compared in memory only): channel, RSSI, capability, rates, RSN (cipher/AKM numbers).
//   bit 0x10000  JOIN   RX header translation off (MDP_DCR0), CE 0x13 STA record state 1 (wcid 1), CE 0x1c channel privilege
//                       JOIN + grant event 0x10, 802.11 Authentication (open system) out on TX ring 0, answer from the AP
//   bit 0x20000  ASSOC  Association Request (SSID, rates, our RSN element) / Response, CE 0x12 BSS connected, CE 0x13 state 3,
//                       channel privilege abort
//   bit 0x40000  4WAY   WPA2-PSK four-way handshake on the host (hakios_wpa.c from xnu-kernel-mtk-helio, MIT), EAPOL on ring 0
//   bit 0x80000  KEYS   CE 0x07 pairwise key (wcid 1, CCMP) and group key (wcid 19 - index, CCMP, RSC)
//   bit 0x100000 DHCP   one DHCP DISCOVER (broadcast, protected) and wait for an OFFER; only sizes/types are logged
//   bit 0x200000 HT     advertise HT capabilities + WMM in the Association Request and send QoS data (off by default)
//   DOWN (0x080) now also: Deauthentication (reason 3), CE 0x07 key removal, CE 0x14 STA remove, CE 0x12 BSS disconnected,
//   channel privilege abort, then what v109 did.
// Credentials (SSID, PMK computed at build time from the passphrase, country) are linked in from a private local file like the
// NVRAM; the passphrase is not in the image. SSID, passphrase, PMK, PTK/GTK, MAC/BSSID and IP addresses are never logged, and
// every buffer that held a key is wiped.
#include <IOKit/IOLib.h>
#include <kern/clock.h>
#include <mach/vm_types.h>
#include <pexpert/pexpert.h>

extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern "C" vm_offset_t ml_io_map_wcomb(vm_offset_t phys_addr, vm_size_t size);   // Normal non-cacheable, as buntOS MEMREMAP_WC
// Calibration data, linked in from a generated object built from a local file outside Git (design §6). Weak: absent = none.
extern "C" const uint8_t hakios_wifi_nvram[];
extern "C" const uint32_t hakios_wifi_nvram_len;
// v110: test-AP credentials from the generated object (scripts/gen-wifi-cred.py, wificonn-design.md §6). ssid_len 0 = none.
extern "C" const uint8_t hakios_wifi_ssid[32];
extern "C" const uint32_t hakios_wifi_ssid_len;
extern "C" const uint8_t hakios_wifi_pmk[32];     // PBKDF2-HMAC-SHA1(passphrase, SSID, 4096, 32), computed by the generator
extern "C" const char hakios_wifi_country[2];     // e.g. "JP"
extern "C" void read_random(void *buffer, unsigned int numBytes);   // bsd/sys/random.h
// hakios_wpa.c / sys/hakios_wpa.h (xnu-kernel-mtk-helio kernel/overlay/bsd, MIT): the four-way handshake arithmetic
extern "C" {
#include "hakios_wpa.h"
}
constexpr int kWpaBad = -1, kWpaNothing = 0, kWpaAnswer = 1, kWpaKeys = 2, kWpaGroup = 3;   // LX_WPA_* (hakios_wpa.h)
constexpr unsigned kWpaReplyMost = 256;

// [0] last step bit, [1] failed step bit, [2] seq of last answer, [3] last answer status/first byte, [4] N9_RDY misc word,
// [5] NIC capability element count, [6] commands sent, [7] answers seen, [8] unsolicited events seen, [9] ring-2 dma_idx,
// [10] ring-15 dma_idx, [11] GLO_CFG after enable, [12] v109: BSS found by the scan, [13] timeouts
extern "C" {volatile int32_t mt6897_wf_stats[16];}

namespace {

// ---- addresses -----------------------------------------------------------------------------------------------------------
// AXI window: chip/PCIe-style addresses translate as mt7921_soc_reg_addr (0060:342-383); only the results are used here.
constexpr vm_offset_t kBus = 0x18000000, kBusEnd = 0x18700000;
constexpr vm_offset_t kWfdma0 = 0x18024000;                         // PCIe MT_WFDMA0_BASE 0xd4000 -> window +0x24000
constexpr vm_offset_t kGloCfg = kWfdma0 + 0x208, kRst = kWfdma0 + 0x100, kRstDtx = kWfdma0 + 0x20c, kRstDrx = kWfdma0 + 0x280;
constexpr vm_offset_t kIntRxPri = kWfdma0 + 0x298, kGloCfgExt0 = kWfdma0 + 0x2b0, kPriDlyInt0 = kWfdma0 + 0x2f0;
constexpr vm_offset_t kHostIntEna = kWfdma0 + 0x204, kHostIntSta = kWfdma0 + 0x200, kMcu2HostSwIntEna = kWfdma0 + 0x1f4;
constexpr vm_offset_t kTxRingBase = kWfdma0 + 0x300, kRxRingBase = kWfdma0 + 0x500;   // MT_SOC_TX/RX_RING_BASE
constexpr vm_offset_t kDmashdl = 0x18026000;                        // MT_DMA_SHDL 0x7c026000 (CONN_INFRA map)
constexpr vm_offset_t kWfdmaDummyCr = 0x18402120;                   // MT_MCU_WPDMA0(0x120) 0x54000120 -> 0x402000 + 0x120
constexpr vm_offset_t kConnOnLpctl = 0x18060010, kConnOnMisc = 0x180600f0;   // 0x7c060010 / 0x7c0600f0
constexpr vm_offset_t kInfraWakeupWf = 0x180601a4, kInfraIpVersion = 0x18011000, kInfraCfgPwrctrl1 = 0x18001210;
constexpr vm_offset_t kHostCsrIrqEn = 0x18001600, kPccifRst = 0x10001bf0;   // 0060:195, 170 (infra reg 2 + 0xbf0)
constexpr uint32_t kGloTxEn = 1u << 0, kGloTxBusy = 1u << 1, kGloRxEn = 1u << 2, kGloRxBusy = 1u << 3;
constexpr uint32_t kGloEnableBits = (1u << 6) | (1u << 12) | (1u << 30) | (1u << 28) | (3u << 4) | (1u << 11) | (1u << 13) |
                                    (1u << 15) | (1u << 21);   // mt792x_dma_enable() first GLO_CFG set
constexpr uint32_t kGloDisableBits = kGloTxEn | kGloRxEn | (1u << 15) | (1u << 28) | (1u << 27) | (1u << 21);
// EMI firmware manifest (0060:250-251, 1086-1103) and the DMA window (survey §3.1: live FDT mblock-38, UEFI MemoryMapLib)
constexpr vm_offset_t kEmi = 0x8cc00000, kEmiSize = 0xd00000, kEmiFwVerOfs = 0xb00024;
// v108f: map the first 1 MiB only. v108c/v108d panicked with "kmem_alloc(614400) failed with 3" in the next large kernel_map
// allocation (K-temp's device-tree map) right after the 5 MiB io_map: io_map takes its VA from kernel_map, which is tight here.
constexpr vm_offset_t kWin = 0x8d900000, kWinSize = 0x1400000, kWinMapped = 0x100000;

// ---- window layout (offsets from kWin; design §4) ----------------------------------------------------------------------
struct Ring {
    const char *name; bool tx; unsigned hw, ndesc; uint32_t descOff, bufOff, bufSize;
    unsigned head, tail;   // tx: head = next free slot; rx: head = cpu_idx (first empty slot), tail = next to read
};
// v108f: smaller RX rings (the host chooses the ring size; this probe has no data path), all buffers below 0xa0000
// v110: TX ring 0 carries our 802.11 frames: 16 slots of 4 KiB at 0xa0000..0xb0000 (TXD + TXP at +0, frame at +0x100)
Ring gTx0  = {"tx-data0", true, 0, 1024, 0x000000, 0x0a0000, 0x1000, 0, 0};
Ring gTx15 = {"tx-mcu",   true, 15, 256, 0x004000, 0x010000, 0x1000, 0, 0};   // 16 command slots of 4 KiB (0x10000..0x20000)
Ring gTx16 = {"tx-fwdl",  true, 16, 128, 0x005000, 0, 0, 0, 0};          // allocated, never used (LK loaded the firmware)
Ring gRx0  = {"rx-data0", false, 0, 128, 0x006000, 0x040000, 2048, 0, 0};    // 0x40000..0x80000
Ring gRx2  = {"rx-event", false, 2, 64, 0x00a000, 0x020000, 2048, 0, 0};     // 0x20000..0x40000
Ring gRx3  = {"rx-txfree", false, 3, 64, 0x00c000, 0x080000, 2048, 0, 0};    // 0x80000..0xa0000
constexpr unsigned kCmdSlots = 16;

unsigned gMask;
bool gDry, gRingsUp;
bool gDryNoOwn;   // v108b: dry run without driver own
volatile uint8_t *gWinVa;
uint8_t gSeq;
struct Page {vm_offset_t pa; volatile uint8_t *va;};
Page gPages[32];
unsigned gNPages;

uint64_t now_ms() {uint64_t ns = 0; absolutetime_to_nanoseconds(mach_absolute_time(), &ns); return ns / 1000000ull;}
void bump(unsigned i) {mt6897_wf_stats[i] = mt6897_wf_stats[i] + 1;}

// ---- MMIO (only the AXI window, PCCIF reset, EMI read pages; the caller guarantees the WF side is on) ----------------------
bool allowed(vm_offset_t pa) {
    return (pa >= kBus && pa < kBusEnd) || pa == kPccifRst || (pa >= kEmi && pa < kEmi + kEmiSize);
}
volatile uint32_t *reg(vm_offset_t pa) {
    if (!allowed(pa) || (pa & 3)) {IOLog("K-wf REFUSED access %08lx\n", (unsigned long)pa); return nullptr;}
    const vm_offset_t page = pa & ~(vm_offset_t)0xfff;
    for (unsigned i = 0; i < gNPages; i++)
        if (gPages[i].pa == page) return (volatile uint32_t *)(gPages[i].va + (pa & 0xfff));
    if (gNPages == sizeof gPages / sizeof gPages[0]) {IOLog("K-wf page table full\n"); return nullptr;}
    volatile uint8_t *va = (volatile uint8_t *)ml_io_map(page, 0x1000);
    if (!va) {IOLog("K-wf map %08lx failed\n", (unsigned long)page); return nullptr;}
    gPages[gNPages++] = {page, va};
    return (volatile uint32_t *)(va + (pa & 0xfff));
}
uint32_t rd(vm_offset_t pa) {volatile uint32_t *p = reg(pa); return p ? *p : 0xdeadbeef;}
bool wr(vm_offset_t pa, uint32_t v, const char *what, bool quiet = false) {
    volatile uint32_t *p = reg(pa);
    if (!p) return false;
    if (gDry) {IOLog("K-wf would write %s %08lx = %08x\n", what, (unsigned long)pa, v); return true;}
    __asm__ volatile("dsb st" ::: "memory");   // descriptors / buffers in the window before the doorbell
    *p = v;
    __asm__ volatile("dsb sy" ::: "memory");
    if (!quiet) IOLog("K-wf w %s %08lx = %08x\n", what, (unsigned long)pa, v);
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
        if ((v & mask) == want) {if (last) *last = v; IOLog("K-wf poll %s ok %08x (%llu ms)\n", what, v, now_ms() - t0); return true;}
        if (now_ms() - t0 >= ms) break;
        IOSleep(1);
    }
    bump(13);
    if (last) *last = v;
    IOLog("K-wf poll %s TIMEOUT %08lx = %08x want %08x/%08x\n", what, (unsigned long)pa, v, want, mask);
    return false;
}
void mark(const char *what) {IOLog("K-wf mark about to %s\n", what); IOSleep(10);}

// ---- DMA window (Normal non-cacheable mapping; 32-bit accesses only, so a Device mapping would work too) ---------------------
inline uint32_t winPa(uint32_t off) {return (uint32_t)(kWin + off);}
inline volatile uint32_t *winW(uint32_t off) {return (volatile uint32_t *)(gWinVa + off);}
bool inWindow(uint64_t pa, uint32_t len) {return pa >= kWin && pa + len <= kWin + kWinMapped;}
void winZero(uint32_t off, uint32_t len) {for (uint32_t i = 0; i < len; i += 4) *winW(off + i) = 0;}
void winCopyIn(uint32_t off, const uint8_t *src, uint32_t len) {   // len padded to 4 with zeros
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
// struct mt76_desc {buf0, ctrl, buf1, info} (dma.h:116-121); ctrl: SD_LEN0 [29:16], LAST_SEC0 bit 30, DMA_DONE bit 31
constexpr uint32_t kDescDone = 1u << 31, kDescLast0 = 1u << 30;
inline uint32_t descOff(const Ring &r, unsigned i) {return r.descOff + 16 * i;}
inline uint32_t bufOff(const Ring &r, unsigned i) {return r.bufOff + r.bufSize * (r.tx ? (i % kCmdSlots) : i);}
inline vm_offset_t ringReg(const Ring &r) {return (r.tx ? kTxRingBase : kRxRingBase) + 0x10 * r.hw;}   // base,size,cpu,dma

// mt76_dma_alloc_queue + mt76_dma_queue_reset(reset_idx) + mt76_dma_sync_idx (dma.c:205-232, 802-850)
bool ring_program(Ring &r) {
    for (unsigned i = 0; i < r.ndesc; i++) {
        const uint32_t d = descOff(r, i);
        *winW(d + 0) = 0; *winW(d + 4) = kDescDone; *winW(d + 8) = 0; *winW(d + 12) = 0;
    }
    const vm_offset_t q = ringReg(r);
    const uint32_t base = winPa(r.descOff);
    if (!inWindow(base, 16 * r.ndesc)) {IOLog("K-wf ring %s outside the window\n", r.name); return false;}
    if (!wr(q + 8, 0, "cpu_idx", true) || !wr(q + 12, 0, "dma_idx", true) || !wr(q + 4, r.ndesc, "ring_size", true) ||
        !wr(q + 0, base, "desc_base", true)) return false;
    r.head = r.tail = gDry ? 0 : rd(q + 12);
    IOLog("K-wf ring %s hw %u at %08x x%u: regs %08x %08x %08x %08x\n", r.name, r.hw, base, r.ndesc, rd(q), rd(q + 4), rd(q + 8),
          rd(q + 12));
    return true;
}
// mt76_dma_rx_fill_buf / add_rx_buf (dma.c:235-308, 749-787): ndesc-1 buffers, then cpu_idx = head
bool rx_fill(Ring &r) {
    for (unsigned i = 0; i + 1 < r.ndesc; i++) {
        const uint32_t d = descOff(r, i), pa = winPa(bufOff(r, i));
        if (!inWindow(pa, r.bufSize)) {IOLog("K-wf rx buffer outside the window\n"); return false;}
        *winW(d + 0) = pa; *winW(d + 8) = 0; *winW(d + 12) = 0;
        *winW(d + 4) = (r.bufSize & 0x3fff) << 16;   // SD_LEN0 = buffer size, DMA_DONE clear
    }
    r.head = r.ndesc - 1;
    r.tail = 0;
    return wr(ringReg(r) + 8, r.head, "rx cpu_idx");
}

// ---- WFDMA bring-up ------------------------------------------------------------------------------------------------------
bool wfdma_disable(bool force) {   // mt792x_dma_disable (mt792x_dma.c:369-404)
    if (!rmw(kGloCfg, kGloDisableBits, 0, "GLO_CFG off")) return false;
    if (!gDry && !poll(kGloCfg, kGloTxBusy | kGloRxBusy, 0, 100, "WFDMA idle")) return false;
    if (!rmw(kGloCfgExt0, 1u << 6, 0, "DMASHDL off") || !rmw(kDmashdl + 0x004, 0, 1u << 28, "DMASHDL bypass")) return false;
    if (force && (!rmw(kRst, (1u << 5) | (1u << 4), 0, "WFDMA RST clr") || !rmw(kRst, 0, (1u << 5) | (1u << 4), "WFDMA RST set")))
        return false;
    return true;
}
void dump_rings(const char *when) {
    for (unsigned i = 0; i < 8; i++) {
        const vm_offset_t q = kRxRingBase + 0x10 * i;
        IOLog("K-wf %s rx%u %08x %08x %08x %08x\n", when, i, rd(q), rd(q + 4), rd(q + 8), rd(q + 12));
    }
    for (unsigned i = 0; i <= 16; i++) {   // v108b (reviewer C2): every TX ring, 3..14 included
        const vm_offset_t q = kTxRingBase + 0x10 * i;
        IOLog("K-wf %s tx%u %08x %08x %08x %08x\n", when, i, rd(q), rd(q + 4), rd(q + 8), rd(q + 12));
    }
}
bool step_rings() {
    if (!gWinVa && !gDry) {
        gWinVa = (volatile uint8_t *)ml_io_map_wcomb(kWin, kWinMapped);
        if (!gWinVa) {IOLog("K-wf window map failed\n"); return false;}
    }
    mark("first WFDMA read (ring dump)");   // v108b (reviewer C1)
    dump_rings("before");
    wr(kHostIntEna, 0, "host int ena");   // 0060:1384: interrupts off; this probe never turns them on
    mark("WFDMA disable + reset");
    if (!wfdma_disable(true)) return false;
    if (gDry) {IOLog("K-wf dry: rings not written\n"); return true;}
    winZero(gTx15.bufOff, kCmdSlots * gTx15.bufSize);
    winZero(gTx0.bufOff, kCmdSlots * gTx0.bufSize);   // v110: frame slots of TX ring 0
    Ring *const all[] = {&gTx0, &gTx15, &gTx16, &gRx0, &gRx2, &gRx3};
    for (Ring *r : all) if (!ring_program(*r)) return false;
    wr(kWfdma0 + 0x600, 0x4, "TX_RING0_EXT_CTRL");   // mt792x_dma_alloc_queues
    // v1 deviation (design §5 risk 2): rings the host does not use get an empty ring (cpu_idx 0) after the pointer reset below
    if (!rx_fill(gRx0) || !rx_fill(gRx2) || !rx_fill(gRx3)) return false;
    // mt7921_soc_dma_prefetch (0060:784-805): 17 EXT_CTRL words, PREFETCH(i * 0x40, 4)
    const vm_offset_t pf[] = {kWfdma0 + 0x680, kWfdma0 + 0x684, kWfdma0 + 0x688, kWfdma0 + 0x68c, kWfdma0 + 0x690, kWfdma0 + 0x694,
                              kWfdma0 + 0x698, kWfdma0 + 0x69c, kWfdma0 + 0x600, kWfdma0 + 0x604, kWfdma0 + 0x608, kWfdma0 + 0x63c,
                              kWfdma0 + 0x640, kWfdma0 + 0x620, kWfdma0 + 0x624, kWfdma0 + 0x628, kWfdma0 + 0x638};
    for (unsigned i = 0; i < sizeof pf / sizeof pf[0]; i++) if (!wr(pf[i], ((i * 0x40) << 16) | 4, "prefetch", true)) return false;
    rmw(kIntRxPri, 0, 0xf0, "INT_RX_PRI");
    wr(kRstDrx, ~0u, "RST_DRX_PTR");
    // mt792x_dma_enable (mt792x_dma.c:242-311)
    wr(kRstDtx, ~0u, "RST_DTX_PTR");
    const unsigned unusedRx[] = {1, 4, 5, 6, 7}, unusedTx[] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14};   // v108b (reviewer C2)
    for (unsigned i : unusedRx) wr(kRxRingBase + 0x10 * i + 8, 0, "unused rx cpu_idx");
    for (unsigned i : unusedTx) wr(kTxRingBase + 0x10 * i + 8, 0, "unused tx cpu_idx");
    gRx0.tail = gRx2.tail = gRx3.tail = 0;   // dma_idx are 0 after the pointer reset
    gTx0.head = gTx15.head = gTx16.head = 0;
    wr(kPriDlyInt0, 0, "PRI_DLY_INT_CFG0");
    rmw(kGloCfg, 0, kGloEnableBits, "GLO_CFG cfg");
    mark("WFDMA TX/RX DMA on");
    gRingsUp = true;
    rmw(kGloCfg, 0, kGloTxEn | kGloRxEn, "GLO_CFG DMA on");
    rmw(kWfdmaDummyCr, 0, 1u << 1, "DUMMY_CR NEED_REINIT");
    rmw(kMcu2HostSwIntEna, 0, 1u << 0, "MCU2HOST_SW_INT_ENA");
    mt6897_wf_stats[11] = (int32_t)rd(kGloCfg);
    dump_rings("after");
    return true;
}

// ---- MCU messages ----------------------------------------------------------------------------------------------------------
// struct mt76_connac2_mcu_txd (64 bytes) as mt76_connac2_mcu_fill_message (mt76_connac_mcu.c:3227-3300)
bool gWipeNext;   // v110: wipe the next command's staging and window copies after the DMA took it
enum Kind {kInit, kCe, kCeQuery, kExt};   // v109: kExt = MCU_EXT_CMD: cid 0xed, ext_cid = id, set, ext_cid_ack 1
uint8_t next_seq() {gSeq = (uint8_t)((gSeq + 1) & 0xf); if (!gSeq) gSeq = 1; return gSeq;}
uint8_t gCmdStage[64 + 1536];   // v110b (reviewer R2): file scope so wipe_secrets() can clear it
bool mcu_send(Kind kind, uint8_t cid, const uint8_t *payload, uint32_t len, uint8_t *seqOut) {
    uint8_t (&m)[64 + 1536] = gCmdStage;   // one thread only
    for (unsigned i = 0; i < 64; i++) m[i] = 0;
    if (len > sizeof m - 64) {IOLog("K-wf command too long\n"); return false;}
    const uint32_t total = 64 + len;
    const uint32_t txd0 = (total & 0xffff) | (2u << 23) | (0x20u << 25);   // TX_BYTES, PKT_FMT CMD, Q_IDX MCU_PORT_RX_Q0
    const uint32_t txd1 = (1u << 31) | (1u << 16);                          // LONG_FORMAT, HDR_FORMAT CMD
    const uint8_t seq = next_seq();
    for (unsigned b = 0; b < 4; b++) {m[b] = (uint8_t)(txd0 >> (8 * b)); m[4 + b] = (uint8_t)(txd1 >> (8 * b));}
    m[32] = (uint8_t)((total - 32) & 0xff); m[33] = (uint8_t)((total - 32) >> 8);   // len (excl. the 32-byte hw TXD)
    m[34] = 0x00; m[35] = 0x80;                                                       // pq_id = MCU_PQ_ID(1, 0x20) = 0x8000
    m[36] = kind == kExt ? 0xed : cid; m[37] = 0xa0;                                  // cid, pkt_type MCU_PKT_ID
    m[38] = kind == kInit ? 3 : (kind == kCeQuery ? 0 : 1);                           // set_query: NA / QUERY / SET
    m[39] = seq;                                                                       // uc_d2b0_rev 0, s2d H2N 0
    if (kind == kExt) {m[41] = cid; m[43] = 1;}                                       // ext_cid, ext_cid_ack (3280-3285)
    for (uint32_t i = 0; i < len; i++) m[64 + i] = payload[i];
    for (uint32_t i = len; i < len + 4 && 64 + i < sizeof m; i++) m[64 + i] = 0;   // padding of the last word
    Ring &r = gTx15;
    const vm_offset_t q = ringReg(r);
    const unsigned idx = r.head, next = (r.head + 1) % r.ndesc;
    const uint32_t boff = bufOff(r, idx), pa = winPa(boff);
    if (!inWindow(pa, total)) return false;
    if (gDry) {IOLog("K-wf would send cid %02x kind %d len %u seq %u\n", cid, kind, len, seq); if (seqOut) *seqOut = seq; return true;}
    winCopyIn(boff, m, (total + 3) & ~3u);
    const uint32_t d = descOff(r, idx);
    *winW(d + 0) = pa; *winW(d + 8) = 0; *winW(d + 12) = 0;
    *winW(d + 4) = ((total & 0x3fff) << 16) | kDescLast0;   // DMA_DONE clear
    r.head = next;
    if (!wr(q + 8, r.head, "tx-mcu cpu_idx", true)) return false;   // mt76_dma_kick_queue (dma.c:400-407)
    bump(6);
    IOLog("K-wf sent cid %02x kind %d len %u seq %u slot %u\n", cid, kind, len, seq, idx);
    // the command ring has no TX-done interrupt; wait for the DMA to take it (dma_idx catches up), 100 ms
    const uint64_t t0 = now_ms();
    while (rd(q + 12) != r.head && now_ms() - t0 < 100) IOSleep(1);
    mt6897_wf_stats[10] = (int32_t)rd(q + 12);
    const bool taken = rd(q + 12) == r.head;
    if (gWipeNext) {   // v110: a command that carried a key or the SSID: wipe the window slot and the staging buffer either way
        if (taken) winZero(boff, (total + 3) & ~3u);   // (not while the DMA may still be reading it)
        for (uint32_t i = 0; i < 64 + len && i < sizeof m; i++) m[i] = 0;
        gWipeNext = false;
    }
    if (!taken) {IOLog("K-wf tx-mcu not taken: dma_idx %u cpu_idx %u\n", rd(q + 12), r.head); return false;}
    if (seqOut) *seqOut = seq;
    return true;
}
// Re-arm one consumed event slot: the empty slot at head gets its own buffer back and head moves (dma.c fill + kick)
void rx_recycle(Ring &r) {
    const uint32_t d = descOff(r, r.head);
    *winW(d + 0) = winPa(bufOff(r, r.head)); *winW(d + 8) = 0; *winW(d + 12) = 0;
    *winW(d + 4) = (r.bufSize & 0x3fff) << 16;
    r.head = (r.head + 1) % r.ndesc;
    wr(ringReg(r) + 8, r.head, "rx cpu_idx", true);
}
// ---- v109: received packets ---------------------------------------------------------------------------------------------------
// RXD dword 0: length [15:0], PKT_FLAG [19:16], PKT_TYPE [31:27] (mt76_connac2_mac.h:185-187). Types: 2 NORMAL (frame),
// 7 RX_EVENT (MCU event; with PKT_FLAG 1 it is a frame: buntOS 0065:159-164), 8 NORMAL_MCU (frame) (mt76_connac.h:10-22).
// Event header (struct mt76_connac2_mcu_rxd, 36 bytes): eid at +28, seq at +29, option +30, ext_eid +32.
// Event ids are the vendor's legacy ones (gen4m wsys_cmd_handler_fw.h:380-541, nic_init_cmd_event.h:158):
//   ROM: 0x01 INIT CMD_RESULT (INIT 0x09, 0x42), 0x05 for INIT 0x08 (seen on the device); firmware: 0xEC NIC_CAPABILITY_V2
//   (answer to CE 0x8a), 0x78 DBDC_SWITCH_DONE (answer to CE 0x28, buntOS checklist :1122), 0xED + ext_eid (EXT answers);
//   unsolicited: 0x07 SLEEPY_INFO (periodic; its seq is the firmware's own counter, not ours), 0x0d SCAN_DONE, 0x0a/0x0b
//   RX_ADDBA/DELBA, 0x10 ROC grant, 0x13 beacon loss, 0x27 DEBUG_MSG, 0x96 RSSI, 0xf0 assert/coredump.
constexpr uint8_t kEidRomResult = 0x01, kEidPhyAction = 0x05, kEidSleepy = 0x07, kEidScanDone = 0x0d, kEidDbg = 0x27,
                  kEidDbdcDone = 0x78, kEidNicCapV2 = 0xec, kEidExt = 0xed, kEidAssert = 0xf0, kEidAny = 0xff;
bool unsolicited_eid(uint8_t eid) {
    return eid == kEidSleepy || eid == kEidScanDone || eid == 0x0a || eid == 0x0b || eid == 0x10 || eid == 0x13 || eid == kEidDbg ||
           eid == 0x96 || eid == kEidAssert;
}
unsigned gEidCount[256];   // unsolicited events seen, by id (logged in full only the first 3 times each)
bool gScanDone, gScanRunning;
uint8_t gScanDoneInfo[8];

// v109 scan tally. BSSIDs are kept here only to tell BSSs apart; they are never logged and are wiped at the end.
struct Bss {uint8_t bssid[6]; uint8_t chan, dsChan, ssidLen; int8_t rssi; uint16_t frames; bool probeResp;};
Bss gBss[64];
unsigned gNBss, gFrames, gFramesBad, gFramesOther;

int rssi_of(uint32_t v) {   // to_rssi(): (RCPI - 220) / 2 per chain; best negative of chains 0 and 1 (mt7921/mac.c:365-378)
    int best = -128;
    for (unsigned c = 0; c < 2; c++) {
        const int s = ((int)((v >> (8 * c)) & 0xff) - 220) / 2;
        if (s < 0 && s > best) best = s;
    }
    return best;
}
// One received 802.11 frame in a ring buffer (mt7921_mac_fill_rx, mt7921/mac.c:171-400): RXD 6 dwords, then groups 4 (4 dw),
// 1 (4 dw), 2 (2 dw), 3 (2 dw, P-RXV), 5 (18 dw), then 2 * HDR_OFFSET bytes of padding, then the header (not translated for
// management frames). Only beacons (fc 0x80) and probe responses (fc 0x50) are counted.
uint8_t gFrameBuf[2048], gAnswerBuf[2048];   // v109b: file scope so it can be wiped after the scan (reviewer rec. 4)

// ---- v110: the target AP and what comes back from it ---------------------------------------------------------------------------
// Everything identifying (BSSID, SSID, our MAC, addresses in frames) stays in these buffers and is wiped at the end.
struct Target {
    bool seen; uint8_t bssid[6]; uint8_t chan, band, rxChan; int rssi; uint16_t capab, beaconInt;
    uint8_t rates[8], nRates, extRates[16], nExt;     // Supported Rates / Extended Supported Rates as the AP sends them
    bool rsn, ht, wmm; uint8_t groupCipher, nPairwise, pairwise[4], nAkm, akm[4]; uint16_t rsnCaps;
};
Target gT;
uint8_t gOwn[6];                     // our MAC (NVRAM +4)
// Mailboxes filled while polling: the last management answer of each kind and the last EAPOL frame from the AP.
struct Mail {bool authSeen, assocSeen, deauthSeen, dhcpSeen; uint16_t authStatus, authSeq, assocStatus, aid, deauthReason;
             uint8_t dhcpType; uint16_t dhcpLen; bool eapolSeen; uint16_t eapolLen; uint8_t eapol[640];
             unsigned dataFrames, dataProtected, dataOther;};
Mail gMail;
uint32_t gDhcpXid;

void target_seen(const uint8_t *f, uint32_t o, uint32_t len, uint8_t chan, uint8_t ds, int rssi) {
    if (gT.seen && rssi <= gT.rssi) return;   // keep the strongest beacon of the network
    for (unsigned b = 0; b < 6; b++) gT.bssid[b] = f[o + 16 + b];
    gT.chan = ds ? ds : chan; gT.rxChan = chan; gT.band = gT.chan > 14 ? 2 : 1;   // v110b: rxChan = RXD3 channel the beacon came in on
    gT.rssi = rssi;
    gT.beaconInt = (uint16_t)(f[o + 32] | f[o + 33] << 8); gT.capab = (uint16_t)(f[o + 34] | f[o + 35] << 8);
    gT.nRates = gT.nExt = 0; gT.rsn = gT.ht = gT.wmm = false; gT.nPairwise = gT.nAkm = 0; gT.rsnCaps = 0; gT.groupCipher = 0;
    for (uint32_t ie = o + 36; ie + 2 <= len;) {
        const uint8_t id = f[ie], l = f[ie + 1];
        const uint8_t *v = f + ie + 2;
        if (ie + 2 + l > len) break;
        if (id == 1) {gT.nRates = l > 8 ? 8 : l; for (unsigned i = 0; i < gT.nRates; i++) gT.rates[i] = v[i];}
        if (id == 50) {gT.nExt = l > 16 ? 16 : l; for (unsigned i = 0; i < gT.nExt; i++) gT.extRates[i] = v[i];}
        if (id == 45) gT.ht = true;
        if (id == 221 && l >= 7 && v[0] == 0x00 && v[1] == 0x50 && v[2] == 0xf2 && v[3] == 2) gT.wmm = true;
        if (id == 48 && l >= 2) {   // RSN: version, group suite, pairwise count + suites, AKM count + suites, capabilities
            gT.rsn = true;
            uint32_t p = 2;
            if (p + 4 <= l) {gT.groupCipher = v[p + 3]; p += 4;}
            if (p + 2 <= l) {
                const unsigned n = v[p] | v[p + 1] << 8; p += 2;
                for (unsigned i = 0; i < n && p + 4 <= l; i++, p += 4) if (gT.nPairwise < 4) gT.pairwise[gT.nPairwise++] = v[p + 3];
            }
            if (p + 2 <= l) {
                const unsigned n = v[p] | v[p + 1] << 8; p += 2;
                for (unsigned i = 0; i < n && p + 4 <= l; i++, p += 4) if (gT.nAkm < 4) gT.akm[gT.nAkm++] = v[p + 3];
            }
            if (p + 2 <= l) gT.rsnCaps = (uint16_t)(v[p] | v[p + 1] << 8);
        }
        ie += 2 + l;
    }
    gT.seen = true;
}
bool from_target(const uint8_t *a) {for (unsigned b = 0; b < 6; b++) if (a[b] != gT.bssid[b]) return false; return true;}
bool to_us(const uint8_t *a) {
    bool bc = true, own = true;
    for (unsigned b = 0; b < 6; b++) {bc &= a[b] == 0xff; own &= a[b] == gOwn[b];}
    return bc || own;
}
// The payload of a data frame from the AP: EAPOL (88 8e) to the mailbox, a DHCP answer (UDP 67 -> 68, our xid) noted.
void data_payload(const uint8_t *p, uint32_t n) {
    if (n < 2) return;
    const uint16_t type = (uint16_t)(p[0] << 8 | p[1]);
    if (type == 0x888e && n - 2 <= sizeof gMail.eapol) {
        gMail.eapolLen = (uint16_t)(n - 2);
        for (uint32_t i = 0; i < n - 2; i++) gMail.eapol[i] = p[2 + i];
        gMail.eapolSeen = true;
        return;
    }
    if (type == 0x0800 && n >= 2 + 20 + 8 + 240) {   // IPv4 + UDP + BOOTP fixed part
        const uint8_t *ip = p + 2;
        const unsigned ihl = (ip[0] & 0xf) * 4;
        if ((ip[0] >> 4) != 4 || ip[9] != 17 || n < 2 + ihl + 8 + 240) return;
        const uint8_t *udp = ip + ihl;
        if ((udp[0] << 8 | udp[1]) != 67 || (udp[2] << 8 | udp[3]) != 68) return;
        const uint8_t *bootp = udp + 8;
        const uint32_t xid = (uint32_t)bootp[4] << 24 | bootp[5] << 16 | bootp[6] << 8 | bootp[7];
        if (bootp[0] != 2 || xid != gDhcpXid) return;
        uint8_t msgType = 0;
        const uint32_t L = n - 2 - ihl - 8;   // BOOTP bytes in the buffer
        for (uint32_t i = 240; i < L && bootp[i] != 255;) {   // options after the magic cookie
            if (bootp[i] == 0) {i++; continue;}
            if (i + 2 > L) break;
            if (bootp[i] == 53 && bootp[i + 1] >= 1 && i + 3 <= L) msgType = bootp[i + 2];   // v110b (reviewer R1)
            i += 2 + bootp[i + 1];
        }
        gMail.dhcpSeen = true; gMail.dhcpType = msgType; gMail.dhcpLen = (uint16_t)n;
    }
}
// Every non-beacon frame. Untranslated: 802.11 header at o. Translated (RXD2 bit 13): DA, SA, EtherType at o (mt76 8023 rx).
void join_frame(const uint8_t *f, uint32_t o, uint32_t len, uint32_t rxd1, uint32_t rxd2) {
    if (!gT.seen) {gFramesOther++; return;}
    if (rxd2 & (1u << 13)) {
        if (o + 14 > len || !from_target(f + o + 6) || !to_us(f + o)) {gFramesOther++; return;}
        gMail.dataFrames++;
        data_payload(f + o + 12, len - o - 12);
        return;
    }
    const uint8_t fc0 = f[o], fc1 = f[o + 1];
    const uint8_t type = (fc0 >> 2) & 3, sub = fc0 >> 4;
    if (!to_us(f + o + 4) || !from_target(f + o + 10)) {gFramesOther++; return;}
    if (type == 0) {   // management
        const uint8_t *b = f + o + 24;
        if (sub == 11 && o + 30 <= len) {gMail.authSeq = (uint16_t)(b[2] | b[3] << 8); gMail.authStatus = (uint16_t)(b[4] | b[5] << 8); gMail.authSeen = true;}
        if ((sub == 1 || sub == 3) && o + 30 <= len) {gMail.assocStatus = (uint16_t)(b[2] | b[3] << 8); gMail.aid = (uint16_t)((b[4] | b[5] << 8) & 0x3fff); gMail.assocSeen = true;}
        if ((sub == 12 || sub == 10) && o + 26 <= len) {gMail.deauthReason = (uint16_t)(b[0] | b[1] << 8); gMail.deauthSeen = true;}
        return;
    }
    if (type != 2) {gMail.dataOther++; return;}
    gMail.dataFrames++;
    uint32_t h = o + 24 + ((sub & 8) ? 2 : 0);   // QoS data has a 2-byte QoS control
    if (fc1 & 0x40) {
        gMail.dataProtected++;
        // decrypted by the hardware with the IV and MIC stripped (mt7921/mac.c:250-256) unless RXD1 says otherwise
        // MT_RXD1_NORMAL_SEC_MODE [20:16] != 0 and neither CM (bit 23) nor CLM (bit 24): decrypted, IV/MIC stripped
        if (!((rxd1 >> 16) & 0x1f) || (rxd1 & ((1u << 23) | (1u << 24)))) return;
    }
    if (h + 8 > len || f[h] != 0xaa || f[h + 1] != 0xaa || f[h + 2] != 0x03) {gMail.dataOther++; return;}
    data_payload(f + h + 6, len - h - 6);
}
void scan_frame(const Ring &r, uint32_t boff, uint32_t len) {
    uint8_t *const f = gFrameBuf;
    if (len < 24 || len > r.bufSize) {gFramesBad++; return;}
    winCopyOut(f, boff, (len + 3) & ~3u);
    auto dw = [&](uint32_t o) {return (uint32_t)(f[o] | f[o + 1] << 8 | f[o + 2] << 16 | (uint32_t)f[o + 3] << 24);};
    const uint32_t rxd1 = dw(4), rxd2 = dw(8), rxd3 = dw(12);
    if (rxd1 & (1u << 27)) {gFramesBad++; return;}   // FCS error
    uint32_t o = 24, rxvWord = 0;
    if (rxd1 & (1u << 14)) o += 16;   // group 4
    if (rxd1 & (1u << 11)) o += 16;   // group 1
    if (rxd1 & (1u << 12)) o += 8;    // group 2
    if (rxd1 & (1u << 13)) {if (o + 8 <= len) rxvWord = dw(o + 4); o += 8;}   // group 3: P-RXV, RCPI in dword 1
    if (rxd1 & (1u << 15)) {if ((rxd1 & (1u << 13)) && o + 28 <= len) rxvWord = dw(o + 24); o += 72;}   // group 5: RCPI 6 dwords in (mt7921/mac.c:350-361; v109c, reviewer)
    o += 2 * ((rxd2 >> 14) & 3);
    // v110: translated headers (data frames, if MDP_DCR0 still has header translation on) and short frames go to the join part
    if (rxd2 & (1u << 13)) {join_frame(f, o, len, rxd1, rxd2); return;}
    if (o + 24 > len) {gFramesOther++; return;}
    const uint8_t fc0 = f[o];
    if (fc0 != 0x80 && fc0 != 0x50) {join_frame(f, o, len, rxd1, rxd2); return;}   // v110: everything else goes to the join
    if (o + 36 > len) {gFramesOther++; return;}
    gFrames++;
    const uint8_t *bssid = f + o + 16;
    uint8_t ssidLen = 0xff, ds = 0;
    bool isTarget = false;
    for (uint32_t ie = o + 36; ie + 2 <= len;) {   // body: timestamp 8, interval 2, capability 2, then IEs
        const uint8_t id = f[ie], l = f[ie + 1];
        if (ie + 2 + l > len) break;
        if (id == 0 && ssidLen == 0xff) {
            ssidLen = l;
            // v110: the target is compared in memory only, never logged
            if (hakios_wifi_ssid_len && l == hakios_wifi_ssid_len) {
                bool same = true;
                for (unsigned b = 0; b < l; b++) same &= f[ie + 2 + b] == hakios_wifi_ssid[b];
                isTarget = same;
            }
        }
        if (id == 3 && l >= 1) ds = f[ie + 2];
        ie += 2 + l;
    }
    const int rssi = rssi_of(rxvWord);
    if (isTarget) target_seen(f, o, len, (uint8_t)((rxd3 >> 8) & 0xff), ds, rssi);
    unsigned i = 0;
    for (; i < gNBss; i++) {bool same = true; for (unsigned b = 0; b < 6; b++) same &= gBss[i].bssid[b] == bssid[b]; if (same) break;}
    if (i == gNBss) {
        if (gNBss == sizeof gBss / sizeof gBss[0]) return;
        for (unsigned b = 0; b < 6; b++) gBss[i].bssid[b] = bssid[b];
        gBss[i].chan = (uint8_t)((rxd3 >> 8) & 0xff); gBss[i].dsChan = ds; gBss[i].ssidLen = ssidLen == 0xff ? 0 : ssidLen;
        gBss[i].rssi = (int8_t)rssi; gBss[i].frames = 0; gBss[i].probeResp = false;
        gNBss++;
    }
    if (rssi > gBss[i].rssi) gBss[i].rssi = (int8_t)rssi;
    if (fc0 == 0x50) gBss[i].probeResp = true;
    gBss[i].frames++;
}
// Take one completed descriptor of a ring if there is one: classify, hand frames to the tally, recycle. Returns the event id
// (and copies its seq / buffer offset / length out) for events, -1 for nothing, -2 for a frame or a dropped packet.
// The buffer of an event stays valid until the next call on that ring (the slot is recycled only on the next call).
struct Pending {bool valid; Ring *r;};
Pending gPend[3];   // v110: [2] = ring 3 (TX-free notices of our ring-0 frames)
unsigned gTxFree;
int rx_take(Ring &r, Pending &p, uint8_t *seqOut, uint32_t *boffOut, uint32_t *lenOut, uint8_t *extOut) {
    if (p.valid) {rx_recycle(r); p.valid = false;}
    const uint32_t d = descOff(r, r.tail);
    const uint32_t ctrl = *winW(d + 4);
    if (!(ctrl & kDescDone)) return -1;
    __asm__ volatile("dsb ld" ::: "memory");
    const uint32_t len = (ctrl >> 16) & 0x3fff, boff = bufOff(r, r.tail);
    uint8_t hdr[36] = {};
    winCopyOut(hdr, boff, len < 36 ? (len & ~3u) : 36);
    const uint32_t rxd0 = hdr[0] | hdr[1] << 8 | hdr[2] << 16 | (uint32_t)hdr[3] << 24;
    const unsigned type = rxd0 >> 27, flag = (rxd0 >> 16) & 0xf;
    r.tail = (r.tail + 1) % r.ndesc;
    p.valid = true;
    if (&r == &gRx2) mt6897_wf_stats[9] = (int32_t)rd(ringReg(r) + 12);
    if (type == 2 || type == 8 || (type == 7 && flag == 1)) {scan_frame(r, boff, len); return -2;}
    if (type != 7 || len < 36) {gFramesOther++; return -2;}
    if (seqOut) *seqOut = hdr[29];
    if (boffOut) *boffOut = boff;
    if (lenOut) *lenOut = len;
    if (extOut) *extOut = hdr[32];
    return hdr[28];
}
void note_unsolicited(uint8_t eid, uint8_t seq, uint32_t boff, uint32_t len, uint8_t ext) {
    bump(8);
    if (gEidCount[eid]++ < 3) IOLog("K-wf event eid %02x seq %u len %u ext %02x (unsolicited, #%u)\n", eid, seq, len, ext, gEidCount[eid]);
    if (eid == kEidScanDone) {
        gScanDone = true; gScanRunning = false;
        uint8_t b[44] = {};
        winCopyOut(b, boff, len < 44 ? (len & ~3u) : 44);
        for (unsigned i = 0; i < 8; i++) gScanDoneInfo[i] = b[36 + i];
        IOLog("K-wf scan done: %02x %02x %02x %02x %02x %02x %02x %02x\n", b[36], b[37], b[38], b[39], b[40], b[41], b[42], b[43]);
    }
    if (eid == kEidAssert) IOLog("K-wf FIRMWARE ASSERT event (len %u)\n", len);
}
// Drain the data ring (frames only) without waiting.
void drain_data() {
    uint8_t seq, ext; uint32_t boff, len;
    for (unsigned n = 0; n < gRx0.ndesc; n++) {
        const int e = rx_take(gRx0, gPend[0], &seq, &boff, &len, &ext);
        if (e == -1) break;
        if (e >= 0) note_unsolicited((uint8_t)e, seq, boff, len, ext);   // an event on the data ring: count it
    }
    for (unsigned n = 0; n < gRx3.ndesc; n++) {   // v110: TX-free notices (PKT_TYPE_TXRX_NOTIFY) of ring-0 frames: count, recycle
        const int e = rx_take(gRx3, gPend[2], &seq, &boff, &len, &ext);
        if (e == -1) break;
        if (e >= 0) note_unsolicited((uint8_t)e, seq, boff, len, ext); else gTxFree++;
    }
}
// Poll ring 2 (and drain ring 0) for the answer: event id == expect (kEidAny: any id that is not an unsolicited one) AND seq ==
// ours. Copies up to outMax bytes from skip (32 for ROM answers, 36 for firmware events, 0060:873-890).
int mcu_wait(uint8_t expect, uint8_t seq, unsigned ms, uint32_t skip, uint8_t *out, uint32_t outMax) {
    Ring &r = gRx2;
    const uint64_t t0 = now_ms();
    while (now_ms() - t0 < ms) {
        drain_data();
        uint8_t rseq = 0, ext = 0; uint32_t boff = 0, len = 0;
        const int e = rx_take(r, gPend[1], &rseq, &boff, &len, &ext);
        if (e == -1) {IOSleep(1); continue;}
        if (e == -2) continue;
        const uint8_t eid = (uint8_t)e;
        const bool match = rseq == seq && (expect == kEidAny ? !unsolicited_eid(eid) : eid == expect);
        if (!match) {note_unsolicited(eid, rseq, boff, len, ext); continue;}
        IOLog("K-wf answer eid %02x seq %u len %u ext %02x\n", eid, rseq, len, ext);
        if (len < skip) return 0;
        const uint32_t n = len - skip < outMax ? len - skip : outMax;
        uint8_t *const tmp = gAnswerBuf;   // one thread only; kept off the kernel stack (v109b: wiped after the scan)
        if (out && n) {winCopyOut(tmp, boff, (skip + n + 3) & ~3u); for (uint32_t i = 0; i < n; i++) out[i] = tmp[skip + i];}
        bump(7);
        mt6897_wf_stats[2] = rseq;
        return (int)n;
    }
    bump(13);
    IOLog("K-wf no answer eid %02x seq %u in %u ms (rx-event dma_idx %u tail %u)\n", expect, seq, ms, rd(ringReg(r) + 12), r.tail);
    return -1;
}
// v110: wait for an event by id only (unsolicited ones such as the channel grant 0x10 carry no seq of ours); payload from +36.
int event_wait(uint8_t eid, unsigned ms, uint8_t *out, uint32_t outMax) {
    const uint64_t t0 = now_ms();
    while (now_ms() - t0 < ms) {
        drain_data();
        uint8_t rseq = 0, ext = 0; uint32_t boff = 0, len = 0;
        const int e = rx_take(gRx2, gPend[1], &rseq, &boff, &len, &ext);
        if (e == -1) {IOSleep(1); continue;}
        if (e < 0) continue;
        if ((uint8_t)e != eid) {note_unsolicited((uint8_t)e, rseq, boff, len, ext); continue;}
        IOLog("K-wf event eid %02x len %u (awaited)\n", eid, len);
        const uint32_t n = len > 36 ? (len - 36 < outMax ? len - 36 : outMax) : 0;
        if (out && n) {winCopyOut(gAnswerBuf, boff, (36 + n + 3) & ~3u); for (uint32_t i = 0; i < n; i++) out[i] = gAnswerBuf[36 + i];}
        return (int)n;
    }
    bump(13);
    IOLog("K-wf no event %02x in %u ms\n", eid, ms);
    return -1;
}
// Poll both rings for ms without waiting for anything (scan results, scan done).
void rx_poll_for(unsigned ms, bool stopAtScanDone) {
    const uint64_t t0 = now_ms();
    uint64_t doneAt = 0;
    while (now_ms() - t0 < ms) {
        drain_data();
        uint8_t seq, ext; uint32_t boff, len;
        const int e = rx_take(gRx2, gPend[1], &seq, &boff, &len, &ext);
        if (e >= 0) note_unsolicited((uint8_t)e, seq, boff, len, ext);
        if (stopAtScanDone && gScanDone && !doneAt) doneAt = now_ms();
        if (doneAt && now_ms() - doneAt >= 500) break;   // late frames of the last channel
        if (e == -1) IOSleep(1);
    }
}

// ---- NVRAM (0060:1992-2108) -------------------------------------------------------------------------------------------------
const uint8_t *gNv; uint32_t gNvSize, gNvTotal;
bool nvram_load() {
    if (!hakios_wifi_nvram_len) {   // v108: the generated object always exists (empty without the private file)
        IOLog("K-wf no calibration data linked in\n");
        return false;
    }
    gNv = hakios_wifi_nvram; gNvSize = hakios_wifi_nvram_len;
    if (gNvSize < 2048 || gNvSize > 8192 || gNv[256] != 0) {IOLog("K-wf calibration data rejected (%u bytes)\n", gNvSize); gNv = nullptr; return false;}
    gNvTotal = 256 + (gNv[260] | gNv[261] << 8);
    if (gNvTotal > gNvSize) gNvTotal = gNvSize;
    if (gNvTotal <= 256) {IOLog("K-wf calibration data without a list\n"); gNv = nullptr; return false;}
    const uint8_t *mac = gNv + 4;   // never logged; only whether it looks like a unicast address
    const bool macOk = !(mac[0] & 1) && (mac[0] | mac[1] | mac[2] | mac[3] | mac[4] | mac[5]);
    IOLog("K-wf calibration data %u bytes, list %u, MAC %s\n", gNvSize, gNvTotal, macOk ? "present" : "missing/invalid");
    return true;
}
int tlv_end(uint32_t ofs, uint32_t *end, uint8_t *tag) {   // -1 end of list, -2 bad, 0 ok
    if (ofs + 3 > gNvSize) return -1;
    *tag = gNv[ofs];
    const uint32_t len = gNv[ofs + 1] | gNv[ofs + 2] << 8;
    if (!*tag && !len) return -1;
    *end = ofs + 3 + len;
    return *end > gNvSize ? -2 : 0;
}
uint32_t nvram_for_cal(uint8_t *buf) {   // tags 7, 8, 21, 9 and bit 7, at most 1024 bytes, aligned to 4
    uint32_t ofs = 256, end = 0, n = 0;
    uint8_t tag;
    while (gNv && ofs < gNvTotal && tlv_end(ofs, &end, &tag) == 0) {
        if (tag == 7 || tag == 8 || tag == 21 || tag == 9 || (tag & 0x80)) {
            uint32_t l = end - ofs; if (l > 1024 - n) l = 1024 - n;
            for (uint32_t i = 0; i < l; i++) buf[n + i] = gNv[ofs + i];
            n += l;
            IOLog("K-wf cal tag %u len %u\n", tag, end - ofs - 3);
        }
        ofs = end;
    }
    return (n + 3) & ~3u;
}

// ---- steps ---------------------------------------------------------------------------------------------------------------
bool step_own() {   // mt7921_soc_wf_start (0060:735-760) after wf_power_on
    // FW own, only for the state to be known (0060:743-747): SET_OWN, OWN_SYNC must read 1
    for (unsigned i = 0; i < 10; i++) {
        wr(kConnOnLpctl, 1u << 0, "LPCTL SET_OWN");
        if (gDry || poll(kConnOnLpctl, 1u << 2, 1u << 2, 50, "fw own")) break;
    }
    wr(kPccifRst, 0x70000, "PCCIF RST WF");   // 0060:728-732
    // force_host_csr_irq (0060:678-698)
    rmw(kInfraWakeupWf, 0, 1, "INFRA_WAKEUP_WF");
    IODelay(1200);
    bool ok = gDry || (poll(kInfraIpVersion, ~0u, 0x02050400, 11, "conninfra version") &&
                       poll(kInfraCfgPwrctrl1, 1u << 16, 1u << 16, 6, "conninfra ready"));
    if (ok) wr(kHostCsrIrqEn, 0x3ff, "HOST_CSR_IRQ_EN");
    rmw(kInfraWakeupWf, 1, 0, "INFRA_WAKEUP_WF release");
    if (!ok) return false;
    // driver own (__mt792xe_mcu_drv_pmctrl, mt792x_core.c:905-926): CLR_OWN, OWN_SYNC must read 0, 10 tries x 50 ms
    for (unsigned i = 0; i < 10; i++) {
        wr(kConnOnLpctl, 1u << 1, "LPCTL CLR_OWN");
        if (gDry) {   // v108b (reviewer C3): the dry run takes no ownership, so the WFDMA is read only if the driver already owns it
            const uint32_t lp = rd(kConnOnLpctl);
            gDryNoOwn = (lp & (1u << 2)) != 0;
            IOLog("K-wf dry: LPCTL %08x, OWN_SYNC %u: %s\n", lp, (lp >> 2) & 1, gDryNoOwn ? "no WFDMA reads" : "WFDMA readable");
            return true;
        }
        if (poll(kConnOnLpctl, 1u << 2, 0, 50, "driver own")) return true;
    }
    return false;
}

bool step_time_sync() {   // 0066 then mt7921_soc_log_time_sync (0060:2196-2209)
    rmw(kDmashdl + 0x004, 1u << 28, 0, "DMASHDL bypass clear");
    IOLog("K-wf DMASHDL status %08x\n", rd(kDmashdl + 0x100));
    uint8_t cfg[328] = {};   // struct mt76_connac_config: id, type, resp_type, data_size, resv, data[320]
    clock_sec_t s; clock_usec_t us; clock_get_calendar_microtime(&s, &us);
    char text[48]; const int n = snprintf(text, sizeof text, "SyncTime %u %u", (unsigned)s, (unsigned)us);
    for (int i = 0; i < n; i++) cfg[8 + i] = (uint8_t)text[i];
    cfg[4] = (uint8_t)n; cfg[5] = 0;
    uint8_t seq = 0, ans[16] = {};
    mark("first ROM command (INIT 0x09 time sync)");
    if (!mcu_send(kInit, 0x09, cfg, sizeof cfg, &seq)) return false;
    if (gDry) return true;
    const int got = mcu_wait(kEidRomResult, seq, 3000, 32, ans, sizeof ans);
    if (got < 0) return false;
    mt6897_wf_stats[3] = ans[0];
    IOLog("K-wf ROM answered time sync: %d bytes, first %02x %02x %02x %02x\n", got, ans[0], ans[1], ans[2], ans[3]);
    return true;   // buntOS only warns on a failed time sync (0060:2299-2301)
}

bool step_phy() {   // mt7921_soc_phy_action (0060:2125-2194)
    static uint8_t cmd[1024 + 256];
    uint8_t nv[1024] = {};
    uint32_t n = 0;
    if (gNv) n = nvram_for_cal(nv);
    else if (!(gMask & 0x100)) {IOLog("K-wf PHY action needs calibration data (or hwf bit 0x100)\n"); return false;}
    for (unsigned i = 0; i < sizeof cmd; i++) cmd[i] = 0;
    uint32_t p = 8;
    auto tlv = [&](uint16_t tag, const uint8_t *data, uint32_t len) {
        cmd[p] = (uint8_t)tag; cmd[p + 1] = (uint8_t)(tag >> 8); cmd[p + 2] = (uint8_t)len; cmd[p + 3] = (uint8_t)(len >> 8);
        for (uint32_t i = 0; i < len; i++) cmd[p + 4 + i] = data ? data[i] : 0;
        p += 4 + len;
    };
    const uint8_t cal[4] = {1, 1, 0, 0};   // FORCE_CAL, save_result
    tlv(1, cal, 4);                        // MT7921_SOC_PHY_TAG_CAL
    tlv(0, nv, n);                         // NVRAM
    tlv(2, nullptr, 104);                  // COM_FEM: no front end parts on TB375FC (dts has no mediatek,fem-parts)
    tlv(3, nullptr, 40);                   // LAA
    const uint32_t magic = 0x556789aa;
    for (unsigned b = 0; b < 4; b++) cmd[b] = (uint8_t)(magic >> (8 * b));
    cmd[4] = 4; cmd[5] = 1; cmd[6] = (uint8_t)(p - 8); cmd[7] = (uint8_t)((p - 8) >> 8);
    IOLog("K-wf PHY action: calibrate, %u bytes of data, FEM 0\n", n);
    uint8_t seq = 0, rsp[28] = {};
    mark("ROM command INIT 0x08 PHY action");
    if (!mcu_send(kInit, 0x08, cmd, p, &seq)) return false;
    if (gDry) return true;
    const int got = mcu_wait(kEidPhyAction, seq, 10000, 32, rsp, sizeof rsp);
    if (got < 28) {IOLog("K-wf PHY action: no or short answer (%d)\n", got); return false;}
    const uint32_t m = rsp[0] | rsp[1] << 8 | rsp[2] << 16 | (uint32_t)rsp[3] << 24;
    const uint32_t temp = rsp[24] | rsp[25] << 8 | rsp[26] << 16 | (uint32_t)rsp[27] << 24;
    IOLog("K-wf PHY action answer: magic %08x event %02x status %u temperature %u\n", m, rsp[12], rsp[13], temp);
    return m == magic;   // the vendor does not stop at a bad status either (0060:2183-2188)
}

bool step_start() {   // mt7921_soc_fw_image_start + N9_RDY (0060:2211-2249, 2313-2321) + dmashdl_init (0061)
    char man[64] = {};
    const uint32_t ptr = rd(kEmi + kEmiFwVerOfs) & 0xffffff;
    if (ptr && ptr + 64 <= kEmiSize) {
        for (unsigned i = 0; i < 60; i += 4) {const uint32_t w = rd(kEmi + ptr + i); for (unsigned b = 0; b < 4; b++) man[i + b] = (char)(w >> (8 * b));}
        for (unsigned i = 0; i < 63; i++) if (man[i] && (man[i] < 0x20 || man[i] > 0x7e)) man[i] = '.';
    }
    IOLog("K-wf firmware in memory: \"%s\" (EMI+%06x)\n", man, ptr);
    const uint8_t req[8] = {};   // override 0, addr 0
    uint8_t seq = 0, res[4] = {};
    mark("ROM command INIT 0x42 firmware start");
    if (!mcu_send(kInit, 0x42, req, sizeof req, &seq)) return false;
    if (gDry) return true;
    const int got = mcu_wait(kEidRomResult, seq, 3000, 32, res, sizeof res);
    mt6897_wf_stats[3] = got >= 1 ? res[0] : -1;
    if (got < 1 || res[0]) {IOLog("K-wf firmware start refused: %d bytes, %02x %02x %02x %02x\n", got, res[0], res[1], res[2], res[3]); return false;}
    uint32_t misc = 0;
    const bool rdy = poll(kConnOnMisc, 0x3, 0x3, 2500, "firmware N9 ready", &misc);
    mt6897_wf_stats[4] = (int32_t)misc;
    if (!rdy) return false;
    IOLog("K-wf firmware running\n");
    // mt7921_soc_dmashdl_init (0061:40-94, minus the bypass clear moved by 0066)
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

bool step_cap() {   // mt7921_mcu_get_nic_capability (mt7921/mcu.c:554-620): CE 0x8a, no payload
    static uint8_t ev[1024];
    uint8_t seq = 0;
    mark("firmware command CE 0x8a NIC capability");
    if (!mcu_send(kCe, 0x8a, nullptr, 0, &seq)) return false;
    if (gDry) return true;
    const int got = mcu_wait(kEidNicCapV2, seq, 3000, 36, ev, sizeof ev);
    if (got < 4) {IOLog("K-wf NIC capability: no answer (%d)\n", got); return false;}
    const unsigned nEl = ev[0] | ev[1] << 8;
    mt6897_wf_stats[5] = (int32_t)nEl;
    IOLog("K-wf NIC capability: %d bytes, %u elements\n", got, nEl);
    // EVENT_NIC_CAPABILITY_V2: {u16 n_element, u8 rsv[2]} then {u32 tag, u32 len, body} (gen4m nic_cmd_event.h:999-1029 tags)
    static const char *const names[] = {"tx-resource", "efuse-addr", "coex", "single-sku", "csum", "hw-version", "sw-version",
                                        "mac-addr", "phy", "mac", "frame-buf", "beamform", "location", "mumimo", "buffer-mode"};
    uint32_t o = 4;
    for (unsigned i = 0; i < nEl && o + 8 <= (uint32_t)got; i++) {
        const uint32_t type = ev[o] | ev[o + 1] << 8 | ev[o + 2] << 16 | (uint32_t)ev[o + 3] << 24;
        const uint32_t len = ev[o + 4] | ev[o + 5] << 8 | ev[o + 6] << 16 | (uint32_t)ev[o + 7] << 24;
        const char *nm = type < sizeof names / sizeof names[0] ? names[type] : (type == 0x14 ? "adie-version" : "?");
        if (len > (uint32_t)got - o - 8) {IOLog("K-wf   cap type %u (%s) len %u: past the event\n", type, nm, len); break;}   // v108b C4
        // Body bytes only for the version tags (chip/firmware ids, nothing personal). TAG_CAP_MAC_ADDR (7) is never printed.
        if ((type == 5 || type == 6 || type == 0x14) && len >= 8) {
            const uint8_t *b = ev + o + 8;
            IOLog("K-wf   cap type %u (%s) len %u: %02x%02x%02x%02x %02x%02x%02x%02x\n", type, nm, len, b[3], b[2], b[1], b[0], b[7],
                  b[6], b[5], b[4]);
        } else {
            IOLog("K-wf   cap type %u (%s) len %u\n", type, nm, len);
        }
        o += 8 + len;
    }
    return true;
}

bool step_nvr() {   // mt7921_soc_set_nvram (0060:2330-2377): fixed part + first TLV, then one TLV per 1500-byte piece
    if (!gNv) {IOLog("K-wf no calibration data to send\n"); return false;}
    static uint8_t piece[1500];
    uint32_t start = 0, ofs = 256, end = 0, n = 0;
    uint8_t tag;
    int ret;
    while ((ret = tlv_end(ofs, &end, &tag)) == 0) {
        if (end - start > sizeof piece) {IOLog("K-wf calibration piece too big\n"); return false;}
        for (unsigned i = 0; i < sizeof piece; i++) piece[i] = i < end - start ? gNv[start + i] : 0;
        if (!mcu_send(kCe, 0x48, piece, sizeof piece, nullptr)) return false;
        if (!gDry) rx_poll_for(5, false);   // v109: keep the event ring drained (v108g: 22 events left unread, 0061 guess)
        start = ofs = end; n++;
    }
    IOLog("K-wf calibration data sent in %u pieces (%s)\n", n, ret == -1 ? "end of list" : "BAD list");
    return ret == -1;
}

// ---- v109: station basics and one scan (buntOS 0062, 0063, 0065; vendor order: DBDC, BSS, domain, RX filter, scan) ----------
constexpr uint8_t kBssIdx = 0, kOmacIdx = 0, kBmcWcid = 19;   // first interface: idx 0, omac 0, MT792x_WTBL_RESERVED - 0
bool gBssUp, gScanSent;
uint8_t gScanSeqNum;

bool step_mode() {
    // CE 0x28 DBDC off (0065:942-960): {enable 0, wmm_band_bitmap 0, update_next_ch_req 0, rsv, version 1, aa_mode 0, len 36}
    uint8_t dbdc[36] = {};
    dbdc[4] = 1; dbdc[6] = 36;
    uint8_t seq = 0;
    if (!mcu_send(kCe, 0x28, dbdc, sizeof dbdc, &seq)) return false;
    if (!gDry) {
        const int got = mcu_wait(kEidDbdcDone, seq, 1000, 36, nullptr, 0);
        IOLog("K-wf DBDC off: %s\n", got >= 0 ? "answered (eid 78)" : "no answer (buntOS does not wait either)");
    }
    // CE 0x0a RX filter (0065:466-489, 969-980): {le32 filter, u8 rsv[64]}, DIRECTED | ALL_MULTICAST | BROADCAST
    uint8_t filt[68] = {};
    filt[0] = 0x01 | 0x04 | 0x08;
    if (!mcu_send(kCe, 0x0a, filt, sizeof filt, nullptr)) return false;
    if (!gDry) rx_poll_for(20, false);
    return true;
}

bool step_bss(bool active) {   // CE 0x11 BSS_ACTIVATE (0065:1219-1243)
    uint8_t req[12] = {};
    req[0] = kBssIdx; req[1] = active ? 1 : 0; req[2] = 0; req[3] = kOmacIdx;
    if (gNv) for (unsigned i = 0; i < 6; i++) req[4 + i] = gNv[4 + i];   // the device's MAC (NVRAM +4); never logged
    req[10] = kBmcWcid; req[11] = 0;
    IOLog("K-wf BSS %u %s (MAC from calibration data: %s)\n", kBssIdx, active ? "activate" : "deactivate", gNv ? "yes" : "no");
    if (!mcu_send(kCe, 0x11, req, sizeof req, nullptr)) return false;
    if (!gDry) rx_poll_for(20, false);
    gBssUp = active;
    return true;
}
bool step_bss_on() {return step_bss(true);}

bool step_macen() {   // EXT 0x46 MAC_INIT_CTRL {enable 1, band 0, rsv[2]}, answered (mt76_connac_mcu.c:173-187) - only with bit 0x2000
    const uint8_t req[4] = {1, 0, 0, 0};
    uint8_t seq = 0;
    if (!mcu_send(kExt, 0x46, req, sizeof req, &seq)) return false;
    if (gDry) return true;
    return mcu_wait(kEidExt, seq, 3000, 36, nullptr, 0) >= 0;
}

// CE 0x0f channel domain in the old form (0062:103-231): {le16 country, le16 passive, 7 x {reg_class, band, span, first,
// n_chan, rsv[3]}, bw_2g, bw_5g, rsv[2]} = 64 bytes; first the passive set, then all. Country "00" (world, as mac80211 starts).
// All: 2.4 GHz 1-13 (class 81, span 1), 5 GHz 36-48 (115, span 4), 149-165 (125, span 4); no DFS channels. Passive: 12-13,
// 36-48, 149-165 (NO_IR in the world domain).
// v110: with a join requested (any hwf bit >= 0x10000) and the credentials' country "JP": all = 2.4 GHz 1-13 and 5 GHz 36-48
// (W52, no DFS), passive set empty (JP allows active use of both); 149-165 are not used in Japan.
bool join_wanted() {return (gMask & 0x3f0000) != 0 && hakios_wifi_ssid_len != 0;}
bool country_jp() {return join_wanted() && hakios_wifi_country[0] == 'J' && hakios_wifi_country[1] == 'P';}
bool step_domain() {
    if ((gMask & 0x2000) && !step_macen()) {IOLog("K-wf MAC_INIT_CTRL not answered\n"); return false;}
    struct Sub {uint8_t cls, band, span, first, n;};
    const bool jp = country_jp();
    const Sub passive[] = {{81, 1, 1, 12, 2}, {115, 2, 4, 36, 4}, {125, 2, 4, 149, 5}};
    const Sub all[] = {{81, 1, 1, 1, 13}, {115, 2, 4, 36, 4}, {125, 2, 4, 149, 5}};
    const Sub allJp[] = {{81, 1, 1, 1, 13}, {115, 2, 4, 36, 4}};
    if (join_wanted() && !jp) {IOLog("K-wf join wanted but the credentials' country is not JP: not supported in this draft\n"); return false;}
    IOLog("K-wf channel domain %s\n", jp ? "JP (1-13, 36-48)" : "00 (1-13, 36-48, 149-165; passive 12-13 and 5 GHz)");
    for (unsigned pass = 0; pass < 2; pass++) {
        uint8_t req[64] = {};
        req[0] = jp ? 'P' : '0'; req[1] = jp ? 'J' : '0';   // le16 country = alpha2[0] << 8 | alpha2[1] ("JP" = 0x4a50)
        req[2] = pass == 0 ? 1 : 0;                  // passive
        const Sub *s = pass == 0 ? passive : (jp ? allJp : all);
        const unsigned nSub = pass == 0 ? (jp ? 0 : 3) : (jp ? 2 : 3);
        for (unsigned i = 0; i < nSub; i++) {
            uint8_t *e = req + 4 + 8 * i;
            e[0] = s[i].cls; e[1] = s[i].band; e[2] = s[i].span; e[3] = s[i].first; e[4] = s[i].n;
        }
        req[60] = 0;   // bw_2g = 20/40
        req[61] = 2;   // bw_5g = 20/40/80
        if (!mcu_send(kCe, 0x0f, req, sizeof req, nullptr)) return false;
        if (!gDry) rx_poll_for(20, false);
    }
    return true;
}

// CE 0x03 scan request: struct mt76_connac_hw_scan_req (mt76_connac_mcu.h:1540-1586, 1186 bytes) as mt76_connac_mcu_hw_scan
// (mt76_connac_mcu.c:1752-1857), then the 0063 fixup to 1192 bytes (6 zero bytes at the end, bssid/random_mac 2 bytes later).
bool step_scan() {
    static uint8_t q[1192];
    for (unsigned i = 0; i < sizeof q; i++) q[i] = 0;
    const bool active = gMask & 0x4000;
    gScanSeqNum = 1;
    q[0] = gScanSeqNum;                 // seq_num | band_idx 0 << 7
    q[1] = kBssIdx;
    q[2] = active ? 1 : 0;              // scan_type
    q[3] = 1;                           // ssid_type BIT(0): wildcard
    q[4] = 0;                           // ssids_num (wildcard only)
    q[5] = active ? 2 : 0;              // probe_req_num
    q[6] = 1u << 5;                     // scan_func SPLIT_SCAN (connac2)
    q[7] = 1;                           // version
    // +152 probe_delay 0, +154 dwell 0, +156 timeout 0 (connac2: duration 0 = firmware default), +158 channel_type 4 (list)
    struct Ch {uint8_t band, ch;};
    Ch list[24]; unsigned n = 0;
    for (uint8_t c = 1; c <= 13; c++) list[n++] = {1, c};
    for (uint8_t c = 36; c <= 48; c += 4) list[n++] = {2, c};
    if (!country_jp()) for (uint8_t c = 149; c <= 165; c += 4) list[n++] = {2, c};   // v110: not in JP
    q[158] = 4; q[159] = (uint8_t)n;
    for (unsigned i = 0; i < n; i++) {q[160 + 2 * i] = list[i].band; q[161 + 2 * i] = list[i].ch;}
    // +224 ies_len 0, +826 ext_channels_num 0, +827 ext_ssids_num 0, +828 min dwell 0
    for (unsigned i = 0; i < 6; i++) q[1110 + 2 + i] = 0xff;   // bssid = broadcast, moved 2 bytes later (0063:36-38)
    // random_mac at 1118 stays 0 (no SCAN_FUNC_RANDOM_MAC); ssid_type_ext (+1185) 0 for a wildcard scan
    gT.seen = false;
    IOLog("K-wf scan: %s, %u channels, 1192 bytes\n", active ? "ACTIVE" : "passive", n);
    for (unsigned i = 0; i < gNBss; i++) for (unsigned b = 0; b < 6; b++) gBss[i].bssid[b] = 0;
    gNBss = gFrames = gFramesBad = gFramesOther = 0;
    gScanDone = false;
    mark("CE 0x03 scan request");
    if (!gDry) gScanRunning = true;   // v109b (reviewer rec. 3): set before the kick, so a failed send is still cancelled
    if (!mcu_send(kCe, 0x03, q, sizeof q, nullptr)) return false;   // buntOS does not wait for an answer (checklist :1124)
    gScanSent = true;
    if (gDry) return true;
    rx_poll_for(10000, true);
    for (unsigned i = 0; i < sizeof gFrameBuf; i++) gFrameBuf[i] = gAnswerBuf[i] = 0;   // v109b (reviewer rec. 4)
    IOLog("K-wf scan %s after the poll: %u BSS, %u beacon/probe-response frames, %u other, %u bad\n",
          gScanDone ? "done" : "NOT done", gNBss, gFrames, gFramesOther, gFramesBad);
    for (unsigned i = 0; i < gNBss; i++)   // channel, RSSI, SSID length only
        IOLog("K-wf   bss %2u: ch %3u (ds %3u) rssi %4d dBm ssid_len %2u frames %u%s\n", i, gBss[i].chan, gBss[i].dsChan, gBss[i].rssi,
              gBss[i].ssidLen, gBss[i].frames, gBss[i].probeResp ? " probe-resp" : "");
    for (unsigned i = 0; i < gNBss; i++) for (unsigned b = 0; b < 6; b++) gBss[i].bssid[b] = 0;   // wipe
    mt6897_wf_stats[12] = (int32_t)gNBss;
    if (join_wanted()) {   // v110: the target, by numbers only (00-0f-ac suite types: cipher 4 CCMP, 2 TKIP; AKM 2 PSK, 6 PSK-SHA256, 8 SAE)
        if (!gT.seen) {IOLog("K-wf target network not seen in the scan\n"); return false;}
        IOLog("K-wf target: ch %u rssi %d dBm capab %04x beacon %u TU rates %u+%u ht %d wmm %d rsn %d group %u pairwise %u:%u,%u "
              "akm %u:%u,%u rsn_caps %04x\n", gT.chan, gT.rssi, gT.capab, gT.beaconInt, gT.nRates, gT.nExt, gT.ht, gT.wmm, gT.rsn,
              gT.groupCipher, gT.nPairwise, gT.pairwise[0], gT.pairwise[1], gT.nAkm, gT.akm[0], gT.akm[1], gT.rsnCaps);
    }
    return gScanDone || gNBss > 0;
}

// ---- v110: frames out on TX ring 0 (CT mode: TXD + hw TXP in the slot, the frame behind it; mt7921e_tx_prepare_skb) ---------
constexpr uint8_t kStaWcid = 1;          // mt792x_init_wcid takes 0 for the global entry; the AP is the first station (main.c:819)
constexpr uint8_t kQVo = 3, kQBe = 1;    // MT_LMAC_AC03 (VO: management, EAPOL), MT_LMAC_AC01 (BE: DHCP) (mt76_connac2_mac.h:25-29)
uint16_t gToken;
bool tx_frame(const uint8_t *frm, uint32_t len, uint8_t wcid, uint8_t qIdx, bool protect, const char *what) {
    Ring &r = gTx0;
    if (len > r.bufSize - 0x100) return false;
    const unsigned idx = r.head, next = (r.head + 1) % r.ndesc;
    const uint32_t slot = bufOff(r, idx), frameOff = slot + 0x100;
    const uint8_t fc0 = frm[0], type = (fc0 >> 2) & 3, sub = fc0 >> 4;
    const uint32_t hdrLen = 24 + ((type == 2 && (sub & 8)) ? 2 : 0);
    const bool mcast = frm[4] & 1;
    const uint8_t rate = gT.band == 1 ? 0x00 : 0x4b;   // CCK 1M / OFDM 6M (MT7921_SOC_RATE_*, mt76_connac2_mac_tx_rate_val)
    uint8_t w[64] = {};
    auto put32 = [&](unsigned at, uint32_t v) {for (unsigned b = 0; b < 4; b++) w[at + b] = (uint8_t)(v >> (8 * b));};
    // mt76_connac2_mac_write_txwi + _80211 (mt76_connac_mac.c:410-503, 504-620): CT format, 802.11 header, fixed basic rate
    put32(0, ((len + 32) & 0xffff) | (0u << 23) | ((uint32_t)qIdx << 25));
    put32(4, (1u << 31) | (wcid & 0x3ff) | (2u << 16) | ((hdrLen / 2) << 11) | (0u << 20));
    put32(8, ((uint32_t)type << 4) | sub | (mcast ? 1u << 10 : 0) | (1u << 31) | (1u << 13));   // FIX_RATE, HTC_VLD
    put32(12, (15u << 11) | (protect ? 1u << 1 : 0) | (1u << 28));                              // REM_TX_COUNT 15, BA_DISABLE
    put32(24, (1u << 2) | ((uint32_t)rate << 16));                                              // FIXED_BW, TX_RATE
    put32(28, ((uint32_t)type << 20) | ((uint32_t)sub << 16));
    // mt76_connac_write_hw_txp (mt76_connac_mac.c:162-197): msdu_id[0] = token | VALID, ptr[0] = frame, LEN_LAST
    gToken = (uint16_t)(gToken % 1000 + 1);
    w[32] = (uint8_t)gToken; w[33] = (uint8_t)((gToken >> 8) | 0x80);
    put32(40, winPa(frameOff));
    w[44] = (uint8_t)len; w[45] = (uint8_t)(((len >> 8) & 0x0f) | 0x80);
    if (gDry) {IOLog("K-wf would send frame %s (%u bytes)\n", what, len); return true;}
    winCopyIn(slot, w, 64);
    winCopyIn(frameOff, frm, (len + 3) & ~3u);
    const uint32_t d = descOff(r, idx);
    *winW(d + 0) = winPa(slot); *winW(d + 8) = 0; *winW(d + 12) = 0;
    *winW(d + 4) = (64u << 16) | kDescLast0;
    r.head = next;
    if (!wr(ringReg(r) + 8, r.head, "tx-data0 cpu_idx", true)) return false;
    const uint64_t t0 = now_ms();
    while (rd(ringReg(r) + 12) != r.head && now_ms() - t0 < 100) IOSleep(1);
    const bool taken = rd(ringReg(r) + 12) == r.head;
    IOLog("K-wf frame out: %s, %u bytes, token %u, %s\n", what, len, gToken, taken ? "taken by the DMA" : "NOT taken");
    return taken;
}

bool gStaAdded, gRocHeld, gAssocd, gBssConnected, gAuthSent, gPtkIn, gGtkIn, gDmaOff;   // v110b: R3/R4/R2 state
uint64_t gGrantStart; uint32_t gGrantMs;   // v110b (reviewer C2): when the channel grant came and how long it lasts
// v110b (reviewer C2): a frame for the AP only inside the granted time, with 200 ms to spare
bool in_grant(const char *what) {
    if (gGrantStart && now_ms() + 200 <= gGrantStart + gGrantMs) return true;
    IOLog("K-wf %s not sent: outside the channel grant (%llu ms after it, grant %u ms)\n", what,
          gGrantStart ? now_ms() - gGrantStart : 0ull, gGrantMs);
    return false;
}
lx_wpa gWpa;
uint8_t gRsnIe[22] = {48, 20, 1, 0, 0x00, 0x0f, 0xac, 4, 1, 0, 0x00, 0x0f, 0xac, 4, 1, 0, 0x00, 0x0f, 0xac, 2, 0, 0};

uint16_t rate_bits(bool basicOnly) {   // the firmware's rate bits (0065:990-1013): AP's rates in 500 kb/s, 0x80 = basic
    static const uint8_t r500[] = {2, 4, 11, 22, 44, 66, 12, 18, 24, 36, 48, 72, 96, 108};
    uint16_t bits = 0;
    for (unsigned i = 0; i < gT.nRates + gT.nExt; i++) {
        const uint8_t v = i < gT.nRates ? gT.rates[i] : gT.extRates[i - gT.nRates];
        if (basicOnly && !(v & 0x80)) continue;
        for (unsigned j = 0; j < sizeof r500; j++) if ((v & 0x7f) == r500[j]) bits |= (uint16_t)(1u << j);
    }
    return bits;
}
bool ht_mode() {return (gMask & 0x200000) && gT.ht;}

bool sta_record(bool assoc, uint16_t aid, uint8_t *seqOut) {   // CE 0x13, 200 bytes (0065:754-832, 1276-1391)
    uint8_t s[200] = {};
    s[0] = kStaWcid; s[1] = 0x41;                                   // sta_idx, STA_TYPE_LEGACY_AP (BIT0 | BIT6)
    for (unsigned b = 0; b < 6; b++) s[2 + b] = gT.bssid[b];
    s[8] = (uint8_t)aid; s[9] = (uint8_t)(aid >> 8); s[10] = 10;    // aid, listen interval 10
    s[12] = kBssIdx;
    s[13] = (uint8_t)((gT.band == 1 ? 0x03 : 0x08) | (ht_mode() ? 0x10 : 0));   // phy types: HR_DSSS|ERP or OFDM (+HT)
    const uint16_t op = rate_bits(false), basic = rate_bits(true);
    s[14] = (uint8_t)op; s[15] = (uint8_t)(op >> 8); s[16] = (uint8_t)basic; s[17] = (uint8_t)(basic >> 8);
    s[18] = ht_mode() && gT.wmm;                                    // qos
    s[20] = assoc ? 2 : 0;                                          // STA_STATE_3 / STA_STATE_1
    if (ht_mode()) {s[21] = 0xff; s[24] = 0xff; s[25] = 0xff;}      // mcs_set, rx_mcs 0-15
    s[23] = 1;                                                      // version HE
    s[50] = (uint8_t)(gT.rssi * 2 + 220);                           // rcpi
    s[51] = assoc;                                                  // need_resp
    s[54] = kStaWcid; s[55] = 0xff;                                 // wlan_idx, bmc_wlan_idx
    s[68] = 3;                                                      // RTS_LEGACY
    s[74] = gT.band == 1 ? 0x00 : 0x4b;                             // fixed_rate
    s[76] = 1; s[77] = 1;                                           // tx_ampdu, rx_ampdu
    s[92] = 64; s[93] = 64;                                         // ba.ht tx/rx (BA_LEGACY)
    s[96] = 0xff; s[97] = 0xff;                                     // pfmu_id
    s[129] = 1;                                                     // rx_amsdu_in_ampdu
    IOLog("K-wf STA record wcid %u state %u aid %u\n", kStaWcid, assoc ? 3 : 1, aid);
    return mcu_send(kCe, 0x13, s, sizeof s, seqOut);
}
bool bss_info(bool connected) {   // CE 0x12, 116 bytes (0065:692-752, 1124-1209)
    uint8_t b[116] = {};
    b[0] = kBssIdx; b[1] = connected ? 0 : 1; b[2] = 0;             // conn_state CONNECTED / DISCONNECTED, op_mode INFRA
    if (connected) {
        b[3] = (uint8_t)hakios_wifi_ssid_len;
        for (unsigned i = 0; i < hakios_wifi_ssid_len && i < 32; i++) b[4 + i] = hakios_wifi_ssid[i];
        for (unsigned i = 0; i < 6; i++) b[36 + i] = gT.bssid[i];
        b[42] = ht_mode() && gT.wmm;                                // is_qbss
        const uint16_t op = rate_bits(false);
        b[44] = (uint8_t)op; b[45] = (uint8_t)(op >> 8);
        b[48] = kStaWcid;                                           // ap_sta_idx
        b[53] = 7; b[54] = 6;                                       // AUTH_WPA2_PSK, ENC_CCMP
        b[55] = (uint8_t)((gT.band == 1 ? 0x03 : 0x08) | (ht_mode() ? 0x10 : 0));
    } else {
        b[48] = 0xff; b[53] = 0; b[54] = 1;                         // STA_NONE, AUTH_OPEN, ENC_DISABLED
        b[55] = gT.band == 1 ? 0x03 : 0x08;
    }
    const uint16_t basic = rate_bits(true);
    b[46] = (uint8_t)basic; b[47] = (uint8_t)(basic >> 8);
    b[50] = gT.band == 1 ? 0x00 : 0x4b;                             // fixed_rate
    b[52] = gT.band == 1 ? 1 : 3;                                   // non_ht_phy ERP / OFDM
    b[58] = kBmcWcid;
    b[68] = kBssIdx; b[69] = gT.band; b[70] = gT.chan;              // rlm: bss, band, channel, sco 0 (20 MHz)
    b[81] = (gT.capab & 0x20) ? 1 : 0; b[82] = (gT.capab & 0x400) ? 1 : 0;   // short preamble, short slot
    b[88] = 2; b[89] = 2;                                           // tx_nss, rx_nss
    b[90] = 0xff; b[93] = 2;                                        // dbdc_band AUTO, nss
    IOLog("K-wf BSS info %s (ch %u)\n", connected ? "connected" : "disconnected", gT.chan);
    gWipeNext = connected;   // the SSID and BSSID were in it
    const bool ok = mcu_send(kCe, 0x12, b, sizeof b, nullptr);
    for (unsigned i = 0; i < sizeof b; i++) ((volatile uint8_t *)b)[i] = 0;   // v110b (reviewer R6)
    return ok;
}
bool ch_privilege(bool request) {   // CE 0x1c, 24 bytes (0065:850-865, 1482-1522); JOIN = req_type 0 (MT7921_ROC_REQ_JOIN)
    uint8_t c[24] = {};
    c[0] = kBssIdx; c[1] = 1; c[2] = request ? 0 : 1;               // token 1, CH_REQ / CH_ABORT
    if (request) {c[3] = gT.chan; c[5] = gT.band; c[9] = 0; c[12] = 0xd0; c[13] = 0x07;}   // chan, band, JOIN, 2000 ms
    c[10] = 0xff;                                                   // dbdc AUTO
    return mcu_send(kCe, 0x1c, c, sizeof c, nullptr);
}

bool step_join() {
    if (!gT.seen) {IOLog("K-wf no target from the scan\n"); return false;}
    if (!gNv) {IOLog("K-wf no MAC address (calibration data)\n"); return false;}
    // v110b (reviewer C1): only a channel of our JP domain, in the band the beacon was actually received on (the DS IE is the AP's
    // word; a DS of 14, 100 or 149 must not make us ask for that channel)
    const uint8_t c = gT.chan;
    const bool okChan = (c >= 1 && c <= 13) || c == 36 || c == 40 || c == 44 || c == 48;
    const bool okBand = gT.rxChan != 0 && ((c > 14) == (gT.rxChan > 14));
    if (!okChan || !okBand) {IOLog("K-wf target channel %u (received on %u) not allowed here\n", c, gT.rxChan); return false;}
    bool ccmp = false, psk = false;
    for (unsigned i = 0; i < gT.nPairwise; i++) ccmp |= gT.pairwise[i] == 4;
    for (unsigned i = 0; i < gT.nAkm; i++) psk |= gT.akm[i] == 2;
    if (!gT.rsn || !ccmp || !psk || gT.groupCipher != 4 || (gT.rsnCaps & 0x40)) {
        IOLog("K-wf target security not WPA2-PSK/CCMP without required MFP: not supported\n");
        return false;
    }
    for (unsigned b = 0; b < 6; b++) gOwn[b] = gNv[4 + b];
    // RX header translation off, as buntOS does (0065:114-123): MT_MDP_DCR0 0x820cd000 -> 0x40f000 bit 19
    rmw(0x1840f000, 1u << 19, 0, "MDP_DCR0 RX_HDR_TRANS off");
    if (!sta_record(false, 0, nullptr)) return false;
    gStaAdded = true;
    if (!gDry) rx_poll_for(20, false);
    mark("channel privilege JOIN");
    if (!ch_privilege(true)) return false;
    gRocHeld = true;
    if (gDry) return true;
    uint8_t g[24] = {};
    const int got = event_wait(0x10, 4000, g, sizeof g);   // the grant (0065:327-365): bss, token, status, chan, ..., interval
    if (got < 3 || g[1] != 1 || g[2] != 0) {IOLog("K-wf channel privilege: %s (status %u)\n", got < 0 ? "no grant" : "refused", got >= 3 ? g[2] : 0xff); return false;}
    gGrantStart = now_ms();
    gGrantMs = g[12] | g[13] << 8 | g[14] << 16 | (uint32_t)g[15] << 24;
    if (!gGrantMs || gGrantMs > 2000) gGrantMs = 2000;   // never beyond what was asked for
    IOLog("K-wf channel granted: ch %u, %u ms\n", g[3], gGrantMs);
    uint8_t a[30] = {0xb0, 0x00};                                    // Authentication, open system, seq 1
    for (unsigned b = 0; b < 6; b++) {a[4 + b] = gT.bssid[b]; a[10 + b] = gOwn[b]; a[16 + b] = gT.bssid[b];}
    a[26] = 1;
    for (unsigned attempt = 1; attempt <= 2; attempt++) {   // v110b (reviewer C2): 2 x 400 ms, all inside the grant
        gMail.authSeen = false;
        if (!in_grant("authentication")) return false;
        gAuthSent = true;   // v110b (reviewer R3): a deauthentication follows on teardown from here on
        if (!tx_frame(a, sizeof a, kStaWcid, kQVo, false, "authentication")) return false;
        const uint64_t t0 = now_ms();
        while (!gMail.authSeen && !gMail.deauthSeen && now_ms() - t0 < 400) rx_poll_for(10, false);
        if (gMail.authSeen) break;
    }
    if (!gMail.authSeen) {IOLog("K-wf no authentication answer (tx-free notices %u)\n", gTxFree); return false;}
    IOLog("K-wf authentication answer: seq %u status %u\n", gMail.authSeq, gMail.authStatus);
    return gMail.authSeq == 2 && gMail.authStatus == 0;
}

bool step_assoc() {
    static uint8_t q[256];
    for (unsigned i = 0; i < sizeof q; i++) q[i] = 0;
    q[0] = 0x00;                                                     // Association Request
    for (unsigned b = 0; b < 6; b++) {q[4 + b] = gT.bssid[b]; q[10 + b] = gOwn[b]; q[16 + b] = gT.bssid[b];}
    uint32_t p = 24;
    const uint16_t cap = gT.capab & (0x0001 | 0x0010 | 0x0020 | 0x0400);   // ESS, privacy, short preamble, short slot
    q[p++] = (uint8_t)cap; q[p++] = (uint8_t)(cap >> 8); q[p++] = 10; q[p++] = 0;   // capability, listen interval
    q[p++] = 0; q[p++] = (uint8_t)hakios_wifi_ssid_len;
    for (unsigned i = 0; i < hakios_wifi_ssid_len; i++) q[p++] = hakios_wifi_ssid[i];
    q[p++] = 1; q[p++] = gT.nRates; for (unsigned i = 0; i < gT.nRates; i++) q[p++] = gT.rates[i];
    if (gT.nExt) {q[p++] = 50; q[p++] = gT.nExt; for (unsigned i = 0; i < gT.nExt; i++) q[p++] = gT.extRates[i];}
    for (unsigned i = 0; i < sizeof gRsnIe; i++) q[p++] = gRsnIe[i];
    if (ht_mode()) {   // HT capabilities 0x016c: SM PS disabled, SGI-20/40, RX STBC 1; A-MPDU 0x17 (64K, 4 us); RX MCS 0-15
        const uint8_t ht[28] = {45, 26, 0x6c, 0x01, 0x17, 0xff, 0xff};
        for (unsigned i = 0; i < sizeof ht; i++) q[p++] = ht[i];
        if (gT.wmm) {const uint8_t wmm[9] = {221, 7, 0x00, 0x50, 0xf2, 2, 0, 1, 0}; for (unsigned i = 0; i < sizeof wmm; i++) q[p++] = wmm[i];}
    }
    mark("association request");
    gMail.eapolSeen = false;   // v110b: cleared here, not in step_4way, so a message 1 that comes right after the answer is kept
    for (unsigned attempt = 1; attempt <= 2; attempt++) {   // v110b (reviewer C2): 2 x 400 ms, inside the grant
        gMail.assocSeen = false;
        if (!in_grant("association request")) {for (unsigned i = 0; i < sizeof q; i++) q[i] = 0; return false;}
        if (!tx_frame(q, p, kStaWcid, kQVo, false, "association request")) {for (unsigned i = 0; i < sizeof q; i++) q[i] = 0; return false;}
        const uint64_t t0 = now_ms();
        while (!gMail.assocSeen && !gMail.deauthSeen && now_ms() - t0 < 400) rx_poll_for(10, false);
        if (gMail.assocSeen) break;
    }
    for (unsigned i = 0; i < sizeof q; i++) q[i] = 0;
    if (!gMail.assocSeen) {IOLog("K-wf no association answer%s\n", gMail.deauthSeen ? " (deauthenticated)" : "");
                           return false;}
    IOLog("K-wf association answer: status %u aid %u\n", gMail.assocStatus, gMail.aid);
    if (gMail.assocStatus != 0) return false;
    gAssocd = true;
    // as mac80211 + 0064/0065 at the ASSOC event: BSS connected (add_bss), then the station in state 3 (answered)
    if (!bss_info(true)) return false;
    gBssConnected = true;
    rx_poll_for(20, false);
    uint8_t seq = 0;
    if (!sta_record(true, gMail.aid, &seq)) return false;
    const int got = mcu_wait(kEidAny, seq, 3000, 36, nullptr, 0);
    IOLog("K-wf STA record state 3: %s\n", got >= 0 ? "answered" : "no answer");
    if (gRocHeld) {ch_privilege(false); gRocHeld = false;}           // mgd_complete_tx -> abort ROC
    return true;
}

bool eapol_out(const uint8_t *msg, unsigned len, const char *what) {   // EAPOL in a data frame to the AP (ToDS), unprotected
    static uint8_t d[400];
    if (len + 34 > sizeof d) return false;
    const bool qos = ht_mode() && gT.wmm;
    uint32_t p = 0;
    d[p++] = qos ? 0x88 : 0x08; d[p++] = 0x01;                        // data / QoS data, ToDS
    d[p++] = 0; d[p++] = 0;
    for (unsigned b = 0; b < 6; b++) d[p++] = gT.bssid[b];
    for (unsigned b = 0; b < 6; b++) d[p++] = gOwn[b];
    for (unsigned b = 0; b < 6; b++) d[p++] = gT.bssid[b];
    d[p++] = 0; d[p++] = 0;
    if (qos) {d[p++] = 7; d[p++] = 0;}                                 // TID 7, as mac80211 sends EAPOL
    const uint8_t llc[8] = {0xaa, 0xaa, 0x03, 0, 0, 0, 0x88, 0x8e};
    for (unsigned i = 0; i < 8; i++) d[p++] = llc[i];
    for (unsigned i = 0; i < len; i++) d[p++] = msg[i];
    const bool ok = tx_frame(d, p, kStaWcid, kQVo, false, what);
    for (unsigned i = 0; i < p; i++) d[i] = 0;
    return ok;
}
bool step_4way() {
    for (unsigned i = 0; i < sizeof gWpa; i++) ((uint8_t *)&gWpa)[i] = 0;
    for (unsigned i = 0; i < 32; i++) gWpa.pmk[i] = hakios_wifi_pmk[i];
    for (unsigned b = 0; b < 6; b++) {gWpa.own[b] = gOwn[b]; gWpa.peer[b] = gT.bssid[b];}
    read_random(gWpa.own_nonce, sizeof gWpa.own_nonce);
    gWpa.rsn = gRsnIe; gWpa.rsn_length = sizeof gRsnIe;
    static uint8_t reply[kWpaReplyMost];
    bool keys = false;
    for (unsigned msg = 0; msg < 4 && !keys; msg++) {   // v110b: eapolSeen is cleared before the association request and
        const uint64_t t0 = now_ms();                    // after each message handled, so an early message 1 is not lost
        while (!gMail.eapolSeen && !gMail.deauthSeen && now_ms() - t0 < 3000) rx_poll_for(10, false);
        if (!gMail.eapolSeen) {IOLog("K-wf no EAPOL message from the AP%s\n", gMail.deauthSeen ? " (deauthenticated)" : ""); break;}
        unsigned rlen = 0; const char *why = "";
        const int r = lx_wpa_message(&gWpa, gMail.eapol, gMail.eapolLen, reply, &rlen, &why);
        IOLog("K-wf EAPOL in: %u bytes -> %s%s\n", gMail.eapolLen,
              r == kWpaAnswer ? "message 1, answering with 2" : r == kWpaKeys ? "message 3, answering with 4" :
              r == kWpaGroup ? "group message" : r == kWpaNothing ? "not for us" : "BAD: ", r == kWpaBad ? why : "");
        for (unsigned i = 0; i < sizeof gMail.eapol; i++) gMail.eapol[i] = 0;
        gMail.eapolSeen = false;
        if (r == kWpaBad) break;
        if (r == kWpaAnswer || r == kWpaKeys || r == kWpaGroup) {
            if (!eapol_out(reply, rlen, r == kWpaAnswer ? "EAPOL message 2" : "EAPOL message 4")) break;
            if (r == kWpaKeys) keys = true;
        }
    }
    for (unsigned i = 0; i < sizeof reply; i++) reply[i] = 0;
    if (keys) IOLog("K-wf four-way handshake done: pairwise key 16 bytes, group key %u bytes index %u\n", gWpa.group_length, gWpa.group_index);
    return keys;
}

bool key_cmd(bool add, bool pairwise) {   // CE 0x07, 64 bytes (0065:834-848, 1406-1469)
    uint8_t k[64] = {};
    k[0] = add; k[1] = pairwise; k[2] = pairwise; k[3] = 0;
    for (unsigned b = 0; b < 6; b++) k[4 + b] = gT.bssid[b];
    k[10] = kBssIdx; k[11] = 4;                                       // CIPHER_CCMP
    k[12] = pairwise ? 0 : (uint8_t)gWpa.group_index;
    k[13] = 16;
    k[14] = pairwise ? kStaWcid : (uint8_t)(19 - gWpa.group_index);  // MT792x_WTBL_RESERVED - key index for a group key
    if (add) {
        const uint8_t *src = pairwise ? gWpa.pairwise : gWpa.group;
        for (unsigned i = 0; i < 16; i++) k[16 + i] = src[i];
        if (!pairwise) for (unsigned i = 0; i < 8; i++) k[48 + i] = gWpa.group_counter[i];   // RSC (buntOS leaves it 0)
    }
    gWipeNext = true;
    const bool ok = mcu_send(kCe, 0x07, k, sizeof k, nullptr);
    for (unsigned i = 0; i < sizeof k; i++) ((volatile uint8_t *)k)[i] = 0;   // v110b (reviewer R6)
    IOLog("K-wf key %s: %s, %s\n", add ? "installed" : "removed", pairwise ? "pairwise" : "group", ok ? "sent" : "NOT sent");
    return ok;
}
bool step_keys() {
    if (gWpa.group_length != 16) {IOLog("K-wf group key of %u bytes: not CCMP-128\n", gWpa.group_length); return false;}
    // v110b (reviewer R4): each key marked as soon as its command went out, so the teardown removes exactly what is in
    if (!key_cmd(true, true)) return false;
    gPtkIn = true;
    if (!key_cmd(true, false)) return false;
    gGtkIn = true;
    rx_poll_for(50, false);
    return true;
}

uint16_t ip_sum(const uint8_t *h, unsigned n) {uint32_t s = 0; for (unsigned i = 0; i < n; i += 2) s += (uint32_t)(h[i] << 8 | h[i + 1]); while (s >> 16) s = (s & 0xffff) + (s >> 16); return (uint16_t)~s;}
bool step_dhcp() {   // DHCPDISCOVER (RFC 2131): broadcast flag, options 53 = 1, 55 = 1 3 6; protected with the pairwise key
    static uint8_t d[400];
    for (unsigned i = 0; i < sizeof d; i++) d[i] = 0;
    const bool qos = ht_mode() && gT.wmm;
    uint32_t p = 0;
    d[p++] = qos ? 0x88 : 0x08; d[p++] = 0x41;                        // ToDS | Protected
    p += 2;
    for (unsigned b = 0; b < 6; b++) d[p++] = gT.bssid[b];
    for (unsigned b = 0; b < 6; b++) d[p++] = gOwn[b];
    for (unsigned b = 0; b < 6; b++) d[p++] = 0xff;                  // DA broadcast
    p += 2;
    if (qos) p += 2;                                                 // QoS control, TID 0
    const uint8_t llc[8] = {0xaa, 0xaa, 0x03, 0, 0, 0, 0x08, 0x00};
    for (unsigned i = 0; i < 8; i++) d[p++] = llc[i];
    uint8_t *ip = d + p, *udp = ip + 20, *bootp = udp + 8;
    const unsigned bootLen = 300, udpLen = 8 + bootLen, ipLen = 20 + udpLen;
    ip[0] = 0x45; ip[2] = (uint8_t)(ipLen >> 8); ip[3] = (uint8_t)ipLen; ip[8] = 64; ip[9] = 17;
    for (unsigned i = 16; i < 20; i++) ip[i] = 0xff;                 // 0.0.0.0 -> 255.255.255.255
    const uint16_t cs = ip_sum(ip, 20); ip[10] = (uint8_t)(cs >> 8); ip[11] = (uint8_t)cs;
    udp[1] = 68; udp[3] = 67; udp[4] = (uint8_t)(udpLen >> 8); udp[5] = (uint8_t)udpLen;   // checksum 0 (optional in IPv4)
    read_random(&gDhcpXid, sizeof gDhcpXid);
    bootp[0] = 1; bootp[1] = 1; bootp[2] = 6;
    bootp[4] = (uint8_t)(gDhcpXid >> 24); bootp[5] = (uint8_t)(gDhcpXid >> 16); bootp[6] = (uint8_t)(gDhcpXid >> 8); bootp[7] = (uint8_t)gDhcpXid;
    bootp[10] = 0x80;                                                // flags: broadcast
    for (unsigned b = 0; b < 6; b++) bootp[28 + b] = gOwn[b];        // chaddr
    bootp[236] = 99; bootp[237] = 130; bootp[238] = 83; bootp[239] = 99;   // magic cookie
    const uint8_t opt[] = {53, 1, 1, 55, 3, 1, 3, 6, 255};
    for (unsigned i = 0; i < sizeof opt; i++) bootp[240 + i] = opt[i];
    p += ipLen;
    gMail.dhcpSeen = false;
    bool ok = false;
    for (unsigned attempt = 1; attempt <= 2 && !gMail.dhcpSeen; attempt++) {
        if (!tx_frame(d, p, kStaWcid, kQBe, true, "DHCP DISCOVER")) break;
        const uint64_t t0 = now_ms();
        while (!gMail.dhcpSeen && !gMail.deauthSeen && now_ms() - t0 < 2500) rx_poll_for(10, false);
    }
    for (unsigned i = 0; i < sizeof d; i++) d[i] = 0;
    ok = gMail.dhcpSeen;
    IOLog("K-wf DHCP: %s (data frames from the AP %u, protected %u, other %u, tx-free %u)\n",
          ok ? (gMail.dhcpType == 2 ? "OFFER received" : "answer received") : "no answer", gMail.dataFrames, gMail.dataProtected,
          gMail.dataOther, gTxFree);
    if (ok) IOLog("K-wf DHCP answer: message type %u, %u bytes\n", gMail.dhcpType, gMail.dhcpLen);
    return ok;
}

void wipe_secrets() {   // v110: everything that identified the network or held a key
    for (unsigned i = 0; i < sizeof gWpa; i++) ((volatile uint8_t *)&gWpa)[i] = 0;
    for (unsigned i = 0; i < sizeof gT; i++) ((volatile uint8_t *)&gT)[i] = 0;
    for (unsigned i = 0; i < sizeof gMail; i++) ((volatile uint8_t *)&gMail)[i] = 0;
    for (unsigned i = 0; i < 6; i++) gOwn[i] = 0;
    for (unsigned i = 0; i < sizeof gFrameBuf; i++) gFrameBuf[i] = gAnswerBuf[i] = 0;
    for (unsigned i = 0; i < sizeof gCmdStage; i++) ((volatile uint8_t *)gCmdStage)[i] = 0;   // v110b (reviewer R2)
    // v110b (reviewer R2): the window copies only when the WFDMA is idle (after the teardown) or was never started
    if (gWinVa && !gDry && (!gRingsUp || gDmaOff)) {
        winZero(gTx0.bufOff, kCmdSlots * gTx0.bufSize);                 // 0xa0000..0xb0000 frame slots
        winZero(gTx15.bufOff, kCmdSlots * gTx15.bufSize);               // 0x10000..0x20000 command slots
        winZero(0x20000, 0xa0000 - 0x20000);                            // RX buffers of rings 2, 0, 3
    } else if (gWinVa && !gDry) {
        IOLog("K-wf window not wiped: WFDMA may still run (no teardown)\n");
    }
}

void teardown() {   // v109: scan cancel if still running, BSS off, then DMA off and idle; the WF MCU keeps running (design §7)
    // v110: leave the AP first, in the reverse order of the join. v110b (reviewer R3): a deauthentication whenever an
    // authentication went out (before the channel privilege is given back), and 100 ms before the station is removed.
    if (!gDry && gAuthSent) {
        uint8_t da[26] = {0xc0, 0x00};                               // Deauthentication, reason 3 (leaving)
        for (unsigned b = 0; b < 6; b++) {da[4 + b] = gT.bssid[b]; da[10 + b] = gOwn[b]; da[16 + b] = gT.bssid[b];}
        da[24] = 3;
        tx_frame(da, sizeof da, kStaWcid, kQVo, false, "deauthentication");
        rx_poll_for(100, false);
        gAuthSent = gAssocd = false;
    }
    if (!gDry && gPtkIn) {key_cmd(false, true); gPtkIn = false;}       // v110b (reviewer R4)
    if (!gDry && gGtkIn) {key_cmd(false, false); gGtkIn = false;}
    if (!gDry && gStaAdded) {const uint8_t rm[4] = {0, kStaWcid, kBssIdx, 0}; IOLog("K-wf STA remove\n"); mcu_send(kCe, 0x14, rm, sizeof rm, nullptr); gStaAdded = false;}
    if (!gDry && gBssConnected) {bss_info(false); gBssConnected = false;}
    if (!gDry && gRocHeld) {ch_privilege(false); gRocHeld = false;}
    if (!gDry) rx_poll_for(20, false);
    if (!gDry && gScanRunning) {   // CE 0x1b {seq_num, is_ext_channel 0, rsv[2]} (mt76_connac_mcu.c:1858-1880)
        const uint8_t req[4] = {gScanSeqNum, 0, 0, 0};
        IOLog("K-wf teardown: scan cancel\n");
        if (mcu_send(kCe, 0x1b, req, sizeof req, nullptr)) rx_poll_for(200, false);
        gScanRunning = false;
    }
    if (!gDry && gBssUp) {IOLog("K-wf teardown: BSS deactivate\n"); step_bss(false);}
    IOLog("K-wf teardown: WFDMA off (unsolicited by id: 07 %u, 0d %u, 27 %u, f0 %u)\n", gEidCount[kEidSleepy], gEidCount[kEidScanDone],
          gEidCount[kEidDbg], gEidCount[kEidAssert]);
    rmw(kGloCfg, kGloTxEn | kGloRxEn, 0, "GLO_CFG DMA off");
    if (!gDry) gDmaOff = poll(kGloCfg, kGloTxBusy | kGloRxBusy, 0, 100, "WFDMA idle");   // v110b: wipe_secrets() needs this
    dump_rings("end");
}

}  // namespace

// Called by Mt6897ConnsysProbe after its ROM step succeeded (hcs bit 0x1000), from its thread, with the WF side powered and
// the WF-side guard satisfied. Returns true if every requested step succeeded.
extern "C" bool mt6897_wifi_fw_start(void) {
    unsigned mask = 0;
    if (!PE_parse_boot_argn("hwf", &mask, sizeof mask) || !mask) {IOLog("K-wf not requested (hwf=0)\n"); return false;}
    gMask = mask;
    gDry = mask & 0x8000;
    IOLog("K-wf start mask=%#x dry=%d t=%llu ms\n", mask, gDry, now_ms());
    nvram_load();
    struct Step {unsigned bit; const char *name; bool (*fn)();};
    const Step chain[] = {{0x001, "OWN", step_own}, {0x002, "RING", step_rings}, {0x004, "TS", step_time_sync},
                          {0x008, "PHY", step_phy}, {0x010, "START", step_start}, {0x020, "CAP", step_cap}, {0x040, "NVR", step_nvr},
                          {0x200, "MODE", step_mode}, {0x400, "BSS", step_bss_on}, {0x800, "DOM", step_domain},
                          {0x1000, "SCAN", step_scan}, {0x10000, "JOIN", step_join}, {0x20000, "ASSOC", step_assoc},
                          {0x40000, "4WAY", step_4way}, {0x80000, "KEYS", step_keys}, {0x100000, "DHCP", step_dhcp}};
    bool ok = true;
    for (const Step &s : chain) {
        if (!(mask & s.bit)) {IOLog("K-wf stop before %s\n", s.name); break;}
        if (gDryNoOwn) {IOLog("K-wf dry: stop before %s (no driver own, WFDMA not read)\n", s.name); break;}
        IOLog("K-wf step %s t=%llu ms\n", s.name, now_ms());
        ok = s.fn();
        mt6897_wf_stats[0] = (int32_t)s.bit;
        IOLog("K-wf step %s %s\n", s.name, ok ? "ok" : "FAILED");
        if (!ok) {mt6897_wf_stats[1] = (int32_t)s.bit; break;}
    }
    // v110: with a join requested the teardown runs on every path (DOWN implied), then the secrets are wiped
    if (gRingsUp && ((mask & 0x080) || join_wanted())) teardown();
    wipe_secrets();
    IOLog("K-wf result last=%#x failed=%#x seq=%d first=%d misc=%08x caps=%d sent=%d answers=%d unsolicited=%d glo=%08x timeouts=%d "
          "bss=%d\n", mt6897_wf_stats[0], mt6897_wf_stats[1], mt6897_wf_stats[2], mt6897_wf_stats[3], mt6897_wf_stats[4],
          mt6897_wf_stats[5], mt6897_wf_stats[6], mt6897_wf_stats[7], mt6897_wf_stats[8], mt6897_wf_stats[11], mt6897_wf_stats[13],
          mt6897_wf_stats[12]);
    IOLog("K-wf done\n");
    return ok;
}
