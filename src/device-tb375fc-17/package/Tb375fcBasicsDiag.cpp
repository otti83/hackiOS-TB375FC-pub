// SPDX-License-Identifier: BSD-2-Clause-Patent
// HakiOS v104: read-only diagnostics of the TB375FC basics (notes/basics/v104-plan.md), all off unless boot-arg hbd=<mask> is set:
//   bit 1  keypad (0x1c00e000, volume-down on row 0 col 0): the controller's words at t=20/80/140 s (MMIO reads only)
//   bit 2  PMIF of the SPMI M bus (0x1cc04000): INIT_DONE, INF_EN, ARB_EN and the STA word of SWINF0..3 (MMIO reads only)
//   bit 4  SPMI register reads through the AP channel SWINF2 (writes go only to the PMIF's own command / valid-clear registers; the
//          PMICs are only read): MT6363 (SID 4) chip id and power-key status words, MT6685 (SID 9) RTC (0x514 CKPDN, 0x588 BBPU and the
//          six TC registers, twice 3 s apart). 0x58a (IRQ_STA, cleared by a read) and the P bus (0x1cc00000 / 0x1cc06000) are never touched.
//   bit 8  with bit 4: if the RTC reads a plausible UTC date (2025..2035), the kernel calendar is set from it (software only; the RTC is
//          never written). iPadOS then shows the real time instead of 1969.
//   bit 32 Wi-Fi A0: the CONNSYS EMI region (0x8cc00000, 12 MiB, outside XNU's window) read word by word with ml_phys_read_word: the
//          Wi-Fi and BT version pointers and the BEIF key, all at +0xb00000 or above (notes/wireless/survey.md, A0).
// v106 (each needs bit 4 for the PMIF map):
//   bit 64  buttons: after the bit 4/8 work, this thread polls every 20 ms for good and feeds NativeHidInput's button sink
//           (report 2: bit 1 Power, bit 2 Volume+, bit 3 Volume-; NativeHidInput.cpp:25-34, 332-344).
//           Volume- is the only keypad key: any bit of KP_MEM1..5 below its released value at start (MMIO reads only).
//           Power and Volume+ are MT6363 PSC interrupts (tb375fc.dts 1097-1110: hwirq 48/51 powerkey/_r, 49/52 homekey/_r = Volume+;
//           patch 0016 group PSC base 48, so PSC_TOP_INT_STATUS0 0x91b bits 0/3 Power press/release, 1/4 Volume+ press/release).
//           PMIC writes (SID 4 only): once, PSC_TOP_INT_CON0 0x90f |= 0x12 (Volume+ press/release enable; Linux mtk-spmi-pmic
//           regmap_assign_bits on CON0), and then write-1-to-clear of the 0x1b bits seen in 0x91b (Linux writes the status back).
//           Android's driver re-initialises CON/STA at its boot (0016:482-486), so nothing outlives the run.
//   bit 256 with 64: Power presses go to iPadOS (without it they are only logged; iPadOS sleeps the screen on Power).
//   bit 128 with 64: at t=240 s, the Wi-Fi firmware release string at EMI + (word at +0xb00024 & 0xffffff) (buntOS 0060:1086-1103).
// Register maps: buntOS TB375FC (mt6897.dtsi 2406-2413 / 2447-2466, tb375fc.dts 783-788 / 1067-1108 / 1478-1500, patch 0113 for the
// MT6685 RTC, 0060 / 0086 for the CONNSYS EMI), Linux drivers/spmi/spmi-mtk-pmif.c (MT8195 register table: SWINF2 ACC 0x880,
// WDATA 0x884, RDATA 0x894, VLD_CLR 0x8a4, STA 0x8a8; command (3 << 30) | sid << 24 | (len - 1) << 16 | addr; FSM in STA[3:1],
// 0 idle, 6 waiting for VLD_CLR). Own glue. Log lines start with "K-bd".
#include <IOKit/IOLib.h>
#include <kern/clock.h>
#include <mach/vm_types.h>
#include <pexpert/pexpert.h>

extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern "C" unsigned int ml_phys_read_word(vm_offset_t paddr);
extern "C" kern_return_t kernel_thread_start(void (*)(void *, wait_result_t), void *, thread_t *);
extern "C" void thread_deallocate(thread_t);
extern "C" void clock_set_calendar_microtime(clock_sec_t secs, clock_usec_t microsecs);

// [0] stage, [1] keypad mem1, [2] pmif init_done, [3] swinf2 sta, [4] mt6363 chip id, [5] spmi reads ok, [6] spmi reads failed,
// [7] rtc year, [8] rtc epoch low 31 bits, [9] calendar set (1) / refused (-1), [10] emi wifi ptr, [11] emi bt ptr, [12] beif key
extern "C" {volatile int32_t tb375fc_basics_stats[16];}

namespace {

constexpr vm_offset_t kKeypad = 0x1c00e000, kPmifM = 0x1cc04000;
constexpr unsigned kAcc = 0x880, kWdata = 0x884, kRdata = 0x894, kVldClr = 0x8a4, kSta = 0x8a8;
constexpr vm_offset_t kEmi = 0x8cc00000;
unsigned gMask;
volatile uint8_t *gPmif;
unsigned gErrLogs;   // v106: SPMI error lines are capped at 30 (the button loop polls every 20 ms)
bool gPending;   // a read this code issued on SWINF2 has not been valid-cleared yet

uint64_t now_ms() {
    uint64_t t = mach_absolute_time(), ns = 0;
    absolutetime_to_nanoseconds(t, &ns);
    return ns / 1000000ull;
}
inline uint32_t pr(unsigned off) {return *(volatile uint32_t *)(gPmif + off);}
inline void pw(unsigned off, uint32_t v) {*(volatile uint32_t *)(gPmif + off) = v;}
inline unsigned fsm(uint32_t sta) {return (sta >> 1) & 7;}

void keypad_read(unsigned when) {
    volatile uint32_t *kp = (volatile uint32_t *)ml_io_map(kKeypad, 0x1000);
    if (!kp) {IOLog("K-bd kpd t=%u map failed\n", when); return;}
    const uint32_t sta = kp[0], m1 = kp[1], m2 = kp[2], m3 = kp[3], m4 = kp[4], m5 = kp[5], deb = kp[6], sel = kp[8];
    tb375fc_basics_stats[1] = (int32_t)m1;
    IOLog("K-bd kpd t=%u sta=%08x mem=%04x,%04x,%04x,%04x,%04x deb=%04x sel=%04x\n", when, sta, m1, m2, m3, m4, m5, deb, sel);
}

// v107b (reviewer): two threads (basics, connsys) may map at once; the first mapping is published with a compare-and-swap (the loser's
// one-page mapping stays unused).
bool pmif_map() {
    if (__atomic_load_n(&gPmif, __ATOMIC_ACQUIRE)) return true;
    volatile uint8_t *m = (volatile uint8_t *)ml_io_map(kPmifM, 0x1000);
    if (!m) {IOLog("K-bd pmif map failed\n"); return false;}
    volatile uint8_t *expected = nullptr;
    if (!__atomic_compare_exchange_n(&gPmif, &expected, m, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) return true;
    tb375fc_basics_stats[2] = (int32_t)pr(0x000);
    tb375fc_basics_stats[3] = (int32_t)pr(kSta);
    IOLog("K-bd pmif init=%08x inf=%08x arb=%08x sta=%08x,%08x,%08x,%08x\n", pr(0x000), pr(0x024), pr(0x150), pr(0x828), pr(0x868),
          pr(0x8a8), pr(0x8e8));
    return true;
}

// One byte read from (sid, addr) through SWINF2: at most 3 tries, 5 ms each, VLD_CLR after every completed one. -1 on failure.
int spmi_read_raw(unsigned sid, unsigned addr) {
    if (!gPmif || !pr(0x000)) return -1;
    for (unsigned attempt = 1; attempt <= 3; attempt++) {
        uint32_t sta = pr(kSta);
        const uint64_t t0 = now_ms();
        while (fsm(sta) != 0 && now_ms() - t0 < 5) {   // clears only a result this code asked for (review C)
            if (fsm(sta) == 6 && gPending) {pw(kVldClr, 1); gPending = false;}
            IODelay(10);
            sta = pr(kSta);
        }
        if (fsm(sta) != 0) {if (__atomic_fetch_add(&gErrLogs, 1u, __ATOMIC_RELAXED) < 30) IOLog("K-bd spmi sid=%u reg=%03x err=idle-timeout try=%u st=%08x\n", sid, addr, attempt, sta); continue;}
        pw(kAcc, (3u << 30) | (sid << 24) | (0u << 16) | (addr & 0xffff));
        gPending = true;
        const uint64_t t1 = now_ms();
        sta = pr(kSta);
        while (fsm(sta) != 6 && !(sta & (1u << 18)) && now_ms() - t1 < 5) {IODelay(5); sta = pr(kSta);}
        if (fsm(sta) != 6) {
            if (__atomic_fetch_add(&gErrLogs, 1u, __ATOMIC_RELAXED) < 30) IOLog("K-bd spmi sid=%u reg=%03x err=%s try=%u st=%08x\n", sid, addr, (sta & (1u << 18)) ? "fsm-err" : "vld-timeout", attempt, sta);
            continue;
        }
        const uint32_t v = pr(kRdata) & 0xff;
        pw(kVldClr, 1);
        gPending = false;
        tb375fc_basics_stats[5] = tb375fc_basics_stats[5] + 1;
        return (int)v;
    }
    tb375fc_basics_stats[6] = tb375fc_basics_stats[6] + 1;
    return -1;
}

// v106: one byte written to (sid, addr) through SWINF2, as Linux pmif_spmi_write_cmd: wait for idle, WDATA, then the command with
// bit 29 (write). A write ends in idle without VLD_CLR. Only the button code calls it, only for SID 4 0x90f and 0x91b. false on failure.
// v107: the registers a write may go to. SID 4 (MT6363): the PSC key interrupt CON0 / STATUS0, and the CONNSYS core rails VRFIO18 /
// VCN13 (Mt6897ConnsysProbe.cpp, connsys-design.md §6). SID 5 (MT6368): the CONNSYS RF rails VCN33_1, VCN33_2, VANT18.
bool write_allowed(unsigned sid, unsigned addr) {
    static const uint16_t sid4[] = {0x90f, 0x91b, 0x1bcd, 0x1bd4, 0x1f2b, 0x1f2c, 0x1d07, 0x1d16, 0x1f88, 0x1b3f};
    static const uint16_t sid5[] = {0x1cc0, 0x1cc7, 0x1cce, 0x1cd5, 0x1c23, 0x1c2a};
    if (sid == 4) {for (uint16_t a : sid4) if (a == addr) return true;}
    if (sid == 5) {for (uint16_t a : sid5) if (a == addr) return true;}
    return false;
}

bool spmi_write_raw(unsigned sid, unsigned addr, uint8_t val) {
    if (!gPmif || !pr(0x000) || !write_allowed(sid, addr)) return false;
    uint32_t sta = pr(kSta);
    const uint64_t t0 = now_ms();
    while (fsm(sta) != 0 && now_ms() - t0 < 5) {
        if (fsm(sta) == 6 && gPending) {pw(kVldClr, 1); gPending = false;}
        IODelay(10);
        sta = pr(kSta);
    }
    if (fsm(sta) != 0) {if (__atomic_fetch_add(&gErrLogs, 1u, __ATOMIC_RELAXED) < 30) IOLog("K-bd spmi write sid=%u reg=%03x err=idle-timeout st=%08x\n", sid, addr, sta); return false;}
    pw(kWdata, val);
    pw(kAcc, (3u << 30) | (1u << 29) | (sid << 24) | (0u << 16) | (addr & 0xffff));
    return true;
}

// v107: one lock around each SPMI transaction, so the button loop and Mt6897ConnsysProbe never interleave on SWINF2. Created on first
// use (compare-and-swap; a loser frees its copy). gPending and gErrLogs are only touched under it.
IOLock *volatile gSpmiLock;
IOLock *spmi_lock() {
    IOLock *l = __atomic_load_n(&gSpmiLock, __ATOMIC_ACQUIRE);
    if (l) return l;
    IOLock *fresh = IOLockAlloc();
    if (!fresh) return nullptr;
    IOLock *expected = nullptr;
    if (!__atomic_compare_exchange_n(&gSpmiLock, &expected, fresh, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {IOLockFree(fresh); return expected;}
    return fresh;
}
int spmi_read(unsigned sid, unsigned addr);
int spmi_read(unsigned sid, unsigned addr) {
    IOLock *l = spmi_lock();
    if (!l) return -1;
    IOLockLock(l);
    const int v = spmi_read_raw(sid, addr);
    IOLockUnlock(l);
    return v;
}
bool spmi_write(unsigned sid, unsigned addr, uint8_t val) {
    IOLock *l = spmi_lock();
    if (!l) return false;
    IOLockLock(l);
    const bool ok = spmi_write_raw(sid, addr, val);
    IOLockUnlock(l);
    return ok;
}

int64_t days_from_civil(int y, unsigned m, unsigned d) {   // H. Hinnant's algorithm
    y -= m <= 2;
    const int64_t era = (y >= 0 ? y : y - 399) / 400;
    const unsigned yoe = (unsigned)(y - era * 400);
    const unsigned doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    const unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + (int64_t)doe - 719468;
}

struct Rtc {int sec, min, hour, day, mon, year; uint64_t epoch; bool ok;};
Rtc rtc_read(unsigned n) {
    Rtc r = {};
    const int ckpdn = spmi_read(9, 0x514), bbpu = spmi_read(9, 0x588);
    r.sec = spmi_read(9, 0x592); r.min = spmi_read(9, 0x594); r.hour = spmi_read(9, 0x596);
    r.day = spmi_read(9, 0x598); r.mon = spmi_read(9, 0x59c); r.year = spmi_read(9, 0x59e);
    r.ok = r.sec >= 0 && r.min >= 0 && r.hour >= 0 && r.day >= 0 && r.mon >= 0 && r.year >= 0;
    if (r.ok) {
        r.sec &= 0x3f; r.min &= 0x3f; r.hour &= 0x1f; r.day &= 0x1f; r.mon &= 0x0f; r.year = (r.year & 0x7f) + 1968;
        static const uint8_t kDays[12] = {31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
        r.ok = r.mon >= 1 && r.mon <= 12 && r.day >= 1 && r.day <= kDays[r.mon - 1] && r.hour < 24 && r.min < 60 && r.sec < 60;
    }
    if (r.ok) r.epoch = (uint64_t)(days_from_civil(r.year, (unsigned)r.mon, (unsigned)r.day) * 86400 + r.hour * 3600 + r.min * 60 + r.sec);
    IOLog("K-bd rtc n=%u ckpdn=%02x bbpu=%02x tc=%04d-%02d-%02d %02d:%02d:%02d epoch=%llu ok=%d t=%llu ms\n", n, ckpdn & 0xff, bbpu & 0xff,
          r.year, r.mon, r.day, r.hour, r.min, r.sec, r.epoch, r.ok, now_ms());
    return r;
}

void emi_read() {
    IOLog("K-bd emi reading 0x%lx (CONNSYS, outside the XNU window)\n", (unsigned long)kEmi);
    const uint32_t wifi = ml_phys_read_word(kEmi + 0xb00024), bt = ml_phys_read_word(kEmi + 0xb48024), key = ml_phys_read_word(kEmi + 0xba0000);
    tb375fc_basics_stats[10] = (int32_t)wifi; tb375fc_basics_stats[11] = (int32_t)bt; tb375fc_basics_stats[12] = (int32_t)key;
    IOLog("K-bd emi wifi_ptr=%08x bt_ptr=%08x beif_key=%08x\n", wifi, bt, key);
    for (int which = 0; which < 2; which++) {
        // v104 review A: only aligned words are read (ml_phys_read_word panics across a page, and a Device mapping faults when unaligned)
        const uint32_t raw = (which ? bt : wifi) & 0xffffff, off = raw & ~3u, skip = raw & 3u;
        if (off < 0xb00000 || off + 132 > 0xc00000) {IOLog("K-bd emi %s ptr out of range\n", which ? "bt" : "wifi"); continue;}
        char text[129];
        unsigned n = 0;
        for (unsigned i = 0; i < 132 && n < 128; i += 4) {
            const uint32_t w = ml_phys_read_word(kEmi + off + i);
            for (unsigned b = (i == 0 ? skip : 0); b < 4 && n < 128; b++) {
                const char c = (char)((w >> (8 * b)) & 0xff);
                if (!c) {i = 132; break;}
                text[n++] = (c >= 0x20 && c < 0x7f) ? c : '.';
            }
        }
        text[n] = 0;
        IOLog("K-bd emi %s version \"%s\"\n", which ? "bt" : "wifi", text);
    }
    // v104 review: the bottom of the region (the CONNSYS firmware) may be closed to the AP by the EMI MPU; only +0xb00000.. is read.
}

// v106 bit 128: the Wi-Fi firmware release string, where buntOS mt7921_soc_read_manifest reads it (EMI + (word at +0xb00024 & 0xffffff),
// below 0xb00000 in the firmware area). Aligned word reads only (v104 review A). v106b (reviewer): the window is buntOS's emi-size 0xc00000,
// a zero pointer is refused, and every word read (the last one included) lies inside it.
void wifi_manifest() {
    constexpr uint32_t kWin = 0xc00000, kWords = 17;   // 17 aligned words cover 64 characters after up to 3 skipped bytes
    const uint32_t ptr = ml_phys_read_word(kEmi + 0xb00024), raw = ptr & 0xffffff, off = raw & ~3u, skip = raw & 3u;
    IOLog("K-bd wifi manifest ptr=%08x: EMI+%06x\n", ptr, raw);
    if (!raw || off + 4 * kWords > kWin) {IOLog("K-bd wifi manifest refused (zero or outside 0..0xc00000)\n"); return;}
    char text[65];
    unsigned n = 0;
    bool end = false;
    for (unsigned i = 0; i < kWords && !end && n < 64; i++) {
        const uint32_t w = ml_phys_read_word(kEmi + off + 4 * i);
        for (unsigned b = (i == 0 ? skip : 0); b < 4 && n < 64; b++) {
            const char c = (char)((w >> (8 * b)) & 0xff);
            if (!c) {end = true; break;}
            text[n++] = (c >= 0x20 && c < 0x7f) ? c : '.';
        }
    }
    text[n] = 0;
    IOLog("K-bd wifi manifest \"%s\"\n", text);
}

// v106: NativeHidInput's button sink (was the empty stub in SiriusHidProbe.cpp). NativeHidInput::start sets it once (hakios-touch=3
// publishes the keyboard+touch device, which is not touch-only); stop() clears it. v106b (reviewer): a call in flight is counted, and
// clearing waits until none is, so the context is not used after stop(). stop() does not hold the work loop gate that
// buttonsNotify's runAction takes (NativeHidInput.cpp:434-438), so the wait cannot deadlock.
void (*volatile gSinkFn)(void *, uint32_t);
void *volatile gSinkCtx;
volatile uint32_t gSinkSeq, gSinkBusy;
unsigned gReportLogs;

void sink_call(uint32_t mask) {
    __atomic_fetch_add(&gSinkBusy, 1, __ATOMIC_ACQ_REL);
    void (*fn)(void *, uint32_t);
    void *ctx;
    uint32_t s;
    do {
        s = __atomic_load_n(&gSinkSeq, __ATOMIC_ACQUIRE);
        fn = __atomic_load_n(&gSinkFn, __ATOMIC_ACQUIRE);
        ctx = __atomic_load_n(&gSinkCtx, __ATOMIC_ACQUIRE);
    } while ((s & 1) || s != __atomic_load_n(&gSinkSeq, __ATOMIC_ACQUIRE));
    if (fn) fn(ctx, mask);
    __atomic_fetch_sub(&gSinkBusy, 1, __ATOMIC_ACQ_REL);
    if (gReportLogs++ < 200) IOLog("K-bd btn report mask=%x sink=%d t=%llu ms\n", mask, fn != nullptr, now_ms());
}

// The end state of one key from its press / release latches: both latched means press then release when it was up, and release then
// press when it was down (v106b, reviewer). Each change is reported.
void key_edges(bool press, bool release, uint32_t bit, uint32_t &held, uint32_t allowed, uint32_t &sent) {
    auto set = [&](bool down) {
        held = down ? (held | bit) : (held & ~bit);
        if ((held & allowed) != sent) {sent = held & allowed; sink_call(sent);}
    };
    if (press && release) {
        if (held & bit) {set(false); set(true);} else {set(true); set(false);}
    } else if (press) set(true);
    else if (release) set(false);
}

void buttons_loop() {
    volatile uint32_t *kp = (volatile uint32_t *)ml_io_map(kKeypad, 0x1000);
    if (!kp) {IOLog("K-bd btn keypad map failed\n"); return;}
    uint32_t last[5];
    for (unsigned i = 0; i < 5; i++) last[i] = kp[1 + i] & 0xffff;
    IOLog("K-bd btn start: keypad mem=%04x,%04x,%04x,%04x,%04x power to iPadOS=%d\n", last[0], last[1], last[2], last[3], last[4],
          (gMask & 256) != 0);
    // Volume+ needs its two PSC interrupts enabled; the read-back decides whether Volume+ is handled at all (v106b).
    uint32_t pscKeys = 0x09;   // status bits handled: Power press/release always (CON0 had them on, v104: 0x09)
    const int con = spmi_read(4, 0x90f);
    int conAfter = con;
    if (con >= 0 && (con & 0x12) != 0x12 && spmi_write(4, 0x90f, (uint8_t)(con | 0x12))) conAfter = spmi_read(4, 0x90f);
    if (conAfter >= 0 && (conAfter & 0x12) == 0x12) pscKeys |= 0x12;
    if (con < 0 || (con & 0x09) != 0x09) pscKeys &= ~0x09u;   // Power interrupts not on as expected: leave Power alone
    const int stale = spmi_read(4, 0x91b);
    if (stale < 0) pscKeys = 0;
    else if (stale & pscKeys) {   // v106c: the clear must be confirmed, or the PSC part stays off
        const int after = spmi_write(4, 0x91b, (uint8_t)(stale & pscKeys)) ? spmi_read(4, 0x91b) : -1;
        if (after < 0 || ((uint32_t)after & (uint32_t)stale & pscKeys)) pscKeys = 0;
    }
    IOLog("K-bd btn psc con0 %02x -> %02x, keys handled %02x, stale status %02x cleared\n", con & 0xff, conAfter & 0xff, pscKeys,
          stale & 0xff);
    const uint32_t allowed = (gMask & 256) ? 0xe : 0xc;
    uint32_t held = 0, sent = 0;
    unsigned kpLogs = 0, pscLogs = 0, readFails = 0, clearFails = 0;
    bool emiDone = false;
    for (;;) {
        IOSleep(20);
        // Volume-: keypad row 0 column 0, KP_MEM1 bit 0, active low (tb375fc.dts keypad node). Other MEM changes are only logged.
        uint32_t cur[5];
        bool changed = false;
        for (unsigned i = 0; i < 5; i++) {cur[i] = kp[1 + i] & 0xffff; changed |= cur[i] != last[i];}
        if (changed) {
            if (kpLogs++ < 40) IOLog("K-bd btn keypad mem=%04x,%04x,%04x,%04x,%04x\n", cur[0], cur[1], cur[2], cur[3], cur[4]);
            for (unsigned i = 0; i < 5; i++) last[i] = cur[i];
        }
        const bool vdn = !(cur[0] & 1);
        key_edges(vdn && !(held & 8), !vdn && (held & 8), 8, held, allowed, sent);
        // Power and Volume+: the MT6363 PSC interrupt status. A latch is acted on only after its write-1-to-clear is confirmed by a
        // read-back, so a failed clear does not report the same press twice. Ten failed reads in a row, or one clear that is not
        // confirmed in full (read-back failed or any bit left), stop the PSC part and release its keys (v106b / v106c / v106d).
        if (!pscKeys) continue;
        bool stopPsc = false;
        const int s = spmi_read(4, 0x91b);
        if (s < 0) {
            if (++readFails >= 10) stopPsc = true;   // ten failed reads in a row
        } else {
            readFails = 0;
            if (s & pscKeys) {
                const uint32_t bits = (uint32_t)s & pscKeys;
                const bool written = spmi_write(4, 0x91b, (uint8_t)bits);
                const int again = written ? spmi_read(4, 0x91b) : -1;
                if (again < 0) {
                    // v106c (reviewer): the clear cannot be confirmed (a release may be lost), so stop and release
                    if (pscLogs++ < 100) IOLog("K-bd btn psc status %02x: clear not confirmable\n", s);
                    stopPsc = true;
                } else if ((uint32_t)again & bits) {
                    // v106d (reviewer): any bit left after the clear (even one of several) could hide a release, so stop and release
                    if (pscLogs++ < 100) IOLog("K-bd btn psc status %02x not cleared (%02x)\n", s, again);
                    clearFails++;
                    stopPsc = true;
                } else {
                    clearFails = 0;
                    if (pscLogs++ < 100) IOLog("K-bd btn psc status %02x t=%llu ms\n", s, now_ms());
                    key_edges(bits & 1, bits & 8, 2, held, allowed, sent);
                    key_edges(bits & 2, bits & 0x10, 4, held, allowed, sent);
                }
            }
        }
        if (stopPsc) {
            IOLog("K-bd btn psc stopped (read fails %u, clear fails %u)\n", readFails, clearFails);
            pscKeys = 0;
            key_edges(false, (held & 2) != 0, 2, held, allowed, sent);
            key_edges(false, (held & 4) != 0, 4, held, allowed, sent);
        }
        if ((gMask & 128) && !emiDone && now_ms() >= 240000) {emiDone = true; wifi_manifest();}
    }
}

void basics_thread(void *, wait_result_t) {
    tb375fc_basics_stats[0] = 1;
    // v105: the SPMI reads (and the calendar) run at once, so the clock is right before the root mounts and launchd starts
    // (v104b set it at ~35 s, just after "BSD root"). The keypad and EMI reads still wait until t=20 s.
    if (gMask & 2) pmif_map();
    if (gMask & 4) {
        if (!pmif_map()) {if (__atomic_fetch_add(&gErrLogs, 1u, __ATOMIC_RELAXED) < 30) IOLog("K-bd spmi skipped(no pmif)\n");}
        else if (!pr(0x000)) {if (__atomic_fetch_add(&gErrLogs, 1u, __ATOMIC_RELAXED) < 30) IOLog("K-bd spmi skipped(init_done=0)\n");}
        else {
            const unsigned regs6363[] = {0x0b, 0x90f, 0x910, 0x91b, 0x91c, 0xa0e, 0xa0f};
            for (unsigned r : regs6363) {
                const int v = spmi_read(4, r);
                if (r == 0x0b) tb375fc_basics_stats[4] = v;
                IOLog("K-bd spmi sid=4 reg=%03x val=%02x ok=%d\n", r, v & 0xff, v >= 0);
            }
            IOLog("K-bd spmi sid=9 reg=008 val=%02x\n", spmi_read(9, 0x008) & 0xff);
            const Rtc a = rtc_read(1);
            IOSleep(3000);
            const Rtc b = rtc_read(2);
            const Rtc &use = b.ok ? b : a;
            if (use.ok) {
                tb375fc_basics_stats[7] = use.year;
                tb375fc_basics_stats[8] = (int32_t)(use.epoch & 0x7fffffff);
            }
            IOLog("K-bd rtc tick=%lld\n", (a.ok && b.ok) ? (long long)(b.epoch - a.epoch) : -1ll);
            if (gMask & 8) {   // review B: both reads valid and the RTC advanced 2..4 s over the 3 s gap (not a gated, frozen counter)
                const int64_t tick = (a.ok && b.ok) ? (int64_t)(b.epoch - a.epoch) : -1;
                if (a.ok && b.ok && tick >= 2 && tick <= 4 && use.year >= 2025 && use.year <= 2035) {
                    clock_set_calendar_microtime((clock_sec_t)use.epoch, 0);
                    tb375fc_basics_stats[9] = 1;
                    IOLog("K-bd rtc calendar set to %llu\n", use.epoch);
                } else {
                    tb375fc_basics_stats[9] = -1;
                    IOLog("K-bd rtc calendar not set (implausible)\n");
                }
            }
        }
    }
    if (gMask & 33) while (now_ms() < 20000) IOSleep(500);
    if (gMask & 1) keypad_read(20);
    if (gMask & 32) emi_read();
    tb375fc_basics_stats[0] = 2;
    if (gMask & 1) {
        while (now_ms() < 80000) IOSleep(1000);
        keypad_read(80);
        while (now_ms() < 140000) IOSleep(1000);
        keypad_read(140);
    }
    IOLog("K-bd done\n");
    tb375fc_basics_stats[0] = 3;
    if ((gMask & 64) && gPmif && pr(0x000)) buttons_loop();   // never returns
}

}  // namespace

extern "C" void native_buttons_set_sink(void (*fn)(void *, uint32_t), void *ctx) {
    __atomic_fetch_add(&gSinkSeq, 1, __ATOMIC_ACQ_REL);
    __atomic_store_n(&gSinkFn, fn, __ATOMIC_RELEASE);
    __atomic_store_n(&gSinkCtx, ctx, __ATOMIC_RELEASE);
    __atomic_fetch_add(&gSinkSeq, 1, __ATOMIC_ACQ_REL);
    // v106c (reviewer): clearing waits until no call is in flight, without a limit (stop() holds no gate the call needs)
    for (unsigned i = 1; !fn && __atomic_load_n(&gSinkBusy, __ATOMIC_ACQUIRE); i++) {IOSleep(1); if (i % 1000 == 0) IOLog("K-bd btn sink clear waiting\n");}
    IOLog("K-bd btn sink %s\n", fn ? "set" : "cleared");
}

extern "C" void tb375fc_basics_probe(void) {
    unsigned mask = 0;
    if (!PE_parse_boot_argn("hbd", &mask, sizeof mask) || !mask) return;
    gMask = mask;
    IOLog("K-bd start mask=%u\n", mask);
    thread_t thread;
    if (kernel_thread_start(basics_thread, nullptr, &thread) == KERN_SUCCESS) thread_deallocate(thread);
    else IOLog("K-bd thread start failed\n");
}

// v107 exports for Mt6897ConnsysProbe.cpp (connsys-design.md §6): they work without hbd.
extern "C" bool tb375fc_spmi_ready(void) {return pmif_map() && pr(0x000) != 0;}
extern "C" int tb375fc_spmi_read(unsigned sid, unsigned addr) {return spmi_read(sid, addr);}
extern "C" bool tb375fc_spmi_write(unsigned sid, unsigned addr, uint8_t v) {return spmi_write(sid, addr, v);}
