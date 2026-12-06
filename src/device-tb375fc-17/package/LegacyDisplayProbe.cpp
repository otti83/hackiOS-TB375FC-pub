// SPDX-License-Identifier: BSD-2-Clause-Patent
// TB375FC (MT6897) GOP framebuffer display probe and lifecycle integration.
// HakiOS v19: UniXNU-sirius ac0c900 package/LegacyDisplayProbe.cpp (BSD-2-Clause-Patent), unchanged except: the sirius
// touch/GPU/HID probe calls and the GPU DMA helper are removed (no such hardware code on this board), and the log prefix.
// Adapted from sheng / asteroids for the Xiaomi Mi 8 SE (SDM710).
#include <stdarg.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IODeviceMemory.h>
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IODeviceTreeSupport.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOUserClient.h>
#include <libkern/c++/OSMetaClass.h>
#include <libkern/c++/OSSerialize.h>
#include <libkern/c++/OSData.h>
#include <kern/task.h>
#include <sys/proc.h>
#include <pexpert/pexpert.h>
#include <mach/kmod.h>
#include <machine/machine_routines.h>

extern "C" kmod_info_t g_kernel_kmod_info;
extern "C" void native_legacy_display_static_init(void) __asm__("__GLOBAL__sub_I_NativeLegacyDisplay.cpp");
extern "C" IOService *native_legacy_display_allocate(void);
extern "C" void native_gop_presenter_static_init(void) __asm__("__GLOBAL__sub_I_NativeGOPPresenter.cpp");
extern "C" IOService *native_gop_presenter_create(void);

static IOService *pendingLegacyDisplay;
static IOService *activeGOPPresenter, *activeGOPNub;
static IOService *gpuHandoffPresenter;
#include "NativeGOPHandoff.h"   // v40: the shared declaration of the GPU hand-off relay (drivers/GopFramebuffer board copy)
extern "C" void native_gop_presenter_set_source(IOService *presenter, IOService *nub);
volatile uint32_t native_legacy_gpu_fallbacks, native_legacy_gpu_last_status;
static IOService *activeLegacyDisplay;
// HakiOS v51 (option D stage 1): the GPU hand-off presenter next to the display driver. NativeGOPPresenter was only ever created in the
// display-less phase 3; with the display driver (phase 4) nothing set gpuHandoffPresenter, so every offer was refused. The presenter gets
// its own nub (same framebuffer range) attached to the resource service, away from the display subsystem's node.
// ---- HakiOS v53: CPU / DRAM frequency measurement and optional highest-OPP requests (see patches/v53-patch.py) ----
extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern "C" int hk_kernel_thread_start(void (*)(void *, int), void *, void **) __asm__("_kernel_thread_start");
extern "C" void hk_thread_deallocate(void *) __asm__("_thread_deallocate");
extern "C" void *hk_thread_bind(void *) __asm__("_thread_bind");
extern "C" void *hk_cpu_to_processor(int) __asm__("_cpu_to_processor");
extern "C" void hakios_gpu_thermal_fallback(void) __attribute__((weak));   // v67 (Mali.cpp)
extern "C" int hk_max_cpu(void) __asm__("_ml_get_max_cpu_number");   // v65h: cpu_to_processor() asserts cpu <= this
extern "C" int hk_thread_block(void *) __asm__("_thread_block");
extern "C" uint32_t hk_snprintf(char *, size_t, const char *, ...) __asm__("_snprintf");

static uint64_t hkSpeedMhz(void) {   // a chain of dependent adds retires one per cycle on the A510 and the A715 alike
    uint64_t freq, best = 0;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));
    for (unsigned pass = 0; pass < 3; pass++) {
        const uint64_t n = 250000;   // 8 adds per iteration
        uint64_t chain = 0, k = n, t0, t1;
        __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(t0));
        __asm__ volatile("1:\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tsubs %1, %1, #1\n\tb.ne 1b"
                         : "+r"(chain), "+r"(k) : : "cc");
        __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(t1));
        const uint64_t mhz = t1 > t0 ? 8 * n * freq / (t1 - t0) / 1000000 : 0;
        if (mhz > best) best = mhz;
    }
    return best;
}
static void hkPerfSpeeds(const char *tag) {
    uint64_t mhz[8] = {};
    uint32_t seen[8] = {};
    const int maxCpu = hk_max_cpu();   // v65h: a run with fewer CPUs than 8 (cpus=1 in entry g) asserted in cpu_to_processor: clamp, and skip CPUs that are not up
    for (unsigned c = 0; c < 8 && (int)c <= maxCpu; c++) {
        void *proc = hk_cpu_to_processor((int)c);
        if (!proc) continue;
        const int state = *(const volatile int *)proc;   // struct processor starts with its state: 4 idle, 5 dispatching, 6 running (a bound thread would wait forever on an off-line one)
        if (state < 4 || state > 6) continue;
        hk_thread_bind(proc);
        hk_thread_block(nullptr);
        uint64_t mpidr;
        __asm__ volatile("mrs %0, mpidr_el1" : "=r"(mpidr));
        seen[c] = (uint32_t)((mpidr >> 8) & 0xff);
        mhz[c] = hkSpeedMhz();
    }
    hk_thread_bind(nullptr);
    hk_thread_block(nullptr);
    IOLog("K-perf: %s cpu speed MHz (dependent adds; bound core in brackets) c0 %llu[%u] c1 %llu[%u] c2 %llu[%u] c3 %llu[%u] c4 %llu[%u] c5 %llu[%u] c6 %llu[%u] c7 %llu[%u]\n", tag,
          mhz[0], seen[0], mhz[1], seen[1], mhz[2], seen[2], mhz[3], seen[3], mhz[4], seen[4], mhz[5], seen[5], mhz[6], seen[6], mhz[7], seen[7]);
}
static volatile uint32_t *hkCsram;
static uint32_t hkBootPerf[3];
static bool hkRequested[3];
// v54: which domains this run touches at all (hperf bits 0..2), the lock that serialises request and restore, and the restore gate.
static unsigned hkMask;
static IOLock *hkLock;
static bool hkRestoreReady, hkClosed;   // v54b: only __atomic accesses
static uint64_t hkDeadlineS;
static bool hkMarked[3];
static bool hkTempValid, hkTempChecked;   // v55: the LVTS decode passed its checks / the check has been made
static uint64_t hkUptimeS(void) {
    uint64_t ns = 0;
    absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
    return ns / 1000000000ULL;
}
static void hkPerfDomains(const char *tag, unsigned mask, bool request) {
    static const uint64_t dom[3] = {0x11bc10ULL, 0x11bd30ULL, 0x11be50ULL};
    (void)mask;
    if (!hkMask) return;
    if (!hkCsram) {
        IOLog("K-perf: marker: about to map the CSRAM page 0x11b000\n");
        hkCsram = (volatile uint32_t *)ml_io_map((vm_offset_t)0x11b000, 0x1000);
    }
    if (!hkCsram) {IOLog("K-perf: %s ml_io_map of CSRAM failed\\n", tag); return;}
    for (unsigned i = 0; i < 3; i++) {   // v54: only the domains of hperf (default 3: 0 and 1)
        if (!(hkMask & (1u << i))) continue;
        volatile uint32_t *d = (volatile uint32_t *)((uintptr_t)hkCsram + (uintptr_t)(dom[i] - 0x11b000ULL));
        if (!hkMarked[i]) {hkMarked[i] = true; IOLog("K-perf: marker: about to read dom%u @%#llx (first access of this domain)\n", i, dom[i]);}
        uint32_t lut[32];
        unsigned rows = 0, best = 0;
        for (unsigned r = 0; r < 32; r++) {
            lut[r] = d[r] & 0xfff;
            if (r && lut[r] == lut[r - 1]) break;
            rows = r + 1;
            if (lut[r] > lut[best]) best = r;
        }
        char text[300];
        unsigned at = 0;
        for (unsigned r = 0; r < rows && at + 12 < sizeof text; r++) at += hk_snprintf(text + at, sizeof text - at, "%u:%u ", r, lut[r]);
        const uint32_t en = d[0x84 / 4], perf = d[0x88 / 4], hw = d[0x8c / 4], lat = d[0x110 / 4];
        IOLog("K-perf: %s cpufreq-hw dom%u @%#llx ENABLE %08x PERF_STATE %u HW_STATE %08x LATENCY %u -> expected %u MHz; LUT (row:MHz) %s\n", tag, i, dom[i], en, perf, hw, lat,
              lut[perf < rows ? perf : 0], text);
        if (!request) continue;
        if (!(hw & 1)) {IOLog("K-perf: %s dom%u: HW_STATE bit0 is clear: skipped (ENABLE is never written)\n", tag, i); continue;}
        // v90: boot-arg hpct=<percent> (default 75; dom1 / dom2 only): the row closest to that share of the maximum; 99 or 100 = the top row. The thermal guard is unchanged.
        static unsigned pct = 0;
        if (!pct) {pct = 75; PE_parse_boot_argn("hpct", &pct, sizeof pct); if (pct < 50 || pct > 100) pct = 75;}
        unsigned want = lut[best] * (i >= 1 ? pct : 75u) / 100, pick = best, bestDiff = ~0u;
        for (unsigned r = 0; r < rows; r++) {
            const unsigned diff = lut[r] > want ? lut[r] - want : want - lut[r];
            if (diff < bestDiff) {bestDiff = diff; pick = r;}
        }
        if (i == 2 && !__atomic_load_n(&hkTempValid, __ATOMIC_ACQUIRE)) {IOLog("K-perf: %s dom2: NOT requested: no validated thermal guard\n", tag); continue;}
        bool ok = false;
        if (hkLock) {
            IOLockLock(hkLock);
            ok = __atomic_load_n(&hkRestoreReady, __ATOMIC_ACQUIRE) && !__atomic_load_n(&hkClosed, __ATOMIC_ACQUIRE) && hkUptimeS() < __atomic_load_n(&hkDeadlineS, __ATOMIC_ACQUIRE);   // v54: no request without a live restore, none after its deadline
            if (ok) {hkBootPerf[i] = perf; hkRequested[i] = true; d[0x88 / 4] = pick;}
            IOLockUnlock(hkLock);
        }
        if (!ok) {IOLog("K-perf: %s dom%u: NOT requested (restore thread not ready, gate closed or deadline passed)\n", tag, i); continue;}
        IOLog("K-perf: %s dom%u: requested row %u (%u MHz): the row closest to 75 %% (%u MHz) of the maximum %u MHz (row %u); boot row %u\n", tag, i, pick, lut[pick], want, lut[best], best, perf);
    }
}
// Write the boot PERF_STATE back to every domain that was requested (the max request is kept during the run).
static void hkPerfRestore(void) {
    static const uint64_t dom[3] = {0x11bc10ULL, 0x11bd30ULL, 0x11be50ULL};
    if (!hkLock) return;
    IOLockLock(hkLock);
    __atomic_store_n(&hkClosed, true, __ATOMIC_RELEASE);   // v54: from here on no request can be made
    for (unsigned i = 0; i < 3 && hkCsram; i++) {
        if (!hkRequested[i]) continue;
        volatile uint32_t *d = (volatile uint32_t *)((uintptr_t)hkCsram + (uintptr_t)(dom[i] - 0x11b000ULL));
        unsigned tries = 0;
        for (; tries < 3; tries++) {   // v54b: confirmed by reading it back
            d[0x88 / 4] = hkBootPerf[i];
            IOSleep(2);
            if (d[0x88 / 4] == hkBootPerf[i]) break;
        }
        if (tries < 3) {
            hkRequested[i] = false;
            IOLog("K-perf: restore dom%u: PERF_STATE written back to the boot value %u (now %u, %u write(s))\n", i, hkBootPerf[i], d[0x88 / 4], tries + 1);
        } else {
            IOLog("K-perf: restore dom%u: RESTORE NOT CONFIRMED (boot value %u, reads %u): will retry\n", i, hkBootPerf[i], d[0x88 / 4]);
        }
    }
    IOLockUnlock(hkLock);
}
// ---- HakiOS v55: LVTS (MCU domain) temperature, read only (buntOS-TB375FC patch 0078; see patches/v55-patch.py) ----
// --- hk-lvts-decode begin ---
struct HkSens {uint8_t lo, hi, ctrl, idx;};   // the byte offsets of the 16-bit calibration count in the blob, the controller (x 0x100) and the sensor in it
static const HkSens hkSens[16] = {
    {0x06, 0x07, 0, 0}, {0x04, 0x05, 0, 1}, {0x0A, 0x0B, 0, 2}, {0x08, 0x09, 0, 3},   // medium cpu4-0, cpu4-1, cpu5-0, cpu5-1
    {0x0E, 0x0F, 1, 0}, {0x0C, 0x0D, 1, 1}, {0x12, 0x13, 1, 2}, {0x10, 0x11, 1, 3},   // little cpu2, cpu3, medium cpu6-0, cpu6-1
    {0x16, 0x17, 2, 0}, {0x14, 0x15, 2, 1}, {0x1A, 0x1B, 2, 2}, {0x18, 0x19, 2, 3},   // dsu0, little cpu0, cpu1, dsu1
    {0x1E, 0x1F, 3, 0}, {0x1C, 0x1D, 3, 1}, {0x22, 0x23, 3, 2}, {0x20, 0x21, 3, 3}};  // big cpu7-0, cpu7-1, dsu2, dsu3
// The 116-byte blob: returns 0 and fills coeff[16] / goldenMc, or a negative number (-1 golden out of range, -2 - sensor: count out of range).
static int hkLvtsCalib(const uint8_t *cal, int32_t *coeff, int32_t *goldenMc, bool *ht) {
    const uint32_t w0 = (uint32_t)cal[0] | (uint32_t)cal[1] << 8 | (uint32_t)cal[2] << 16 | (uint32_t)cal[3] << 24;
    const bool hi = (w0 >> 31) & 1;
    const uint32_t golden = hi ? (w0 >> 8) & 0xff : w0 & 0xff;
    if (hi ? (golden < 140 || golden > 200) : (golden < 40 || golden > 90)) return -1;
    const uint32_t slope = hi ? 279280 : 224280, scale = hi ? 170000 : 280000, nom = hi ? 18302 : 14698, delta = nom / 4;
    for (unsigned i = 0; i < 16; i++) {
        const uint32_t count = (uint32_t)cal[hkSens[i].lo] | (uint32_t)cal[hkSens[i].hi] << 8;
        if (count < nom - delta || count > nom + delta) return -2 - (int)i;
        coeff[i] = (int32_t)(slope - scale + (uint32_t)((uint64_t)scale * count / nom));
    }
    *goldenMc = (int32_t)golden * 500;
    *ht = hi;
    return 0;
}
static int32_t hkLvtsTemp(int32_t coeff, int32_t goldenMc, uint32_t raw) {   // raw != 0; milli-degrees C
    return (int32_t)(((int64_t)coeff << 14) / (int64_t)raw) + goldenMc - coeff;
}
// --- hk-lvts-decode end ---
// --- hk-fdt begin ---
// A flattened device tree read through 32-bit loads only (it is mapped as device memory: no unaligned access). Only the property /chosen/atag,devinfo is looked for.
static uint32_t hkBe(uint32_t v) {return __builtin_bswap32(v);}
static uint8_t hkB(const volatile uint32_t *b, uint32_t off) {return (uint8_t)(b[off >> 2] >> (8 * (off & 3)));}
static bool hkStrEq(const volatile uint32_t *b, uint32_t off, uint32_t limit, const char *str) {
    for (;;) {
        if (off >= limit) return false;
        const uint8_t c = hkB(b, off);
        if (c != (uint8_t)*str) return false;
        if (!c) return true;
        off++; str++;
    }
}
// Returns the byte offset of the data of /chosen/atag,devinfo (4-aligned) and its length in *len, or 0.
static uint32_t hkFdtFindDevinfo(const volatile uint32_t *b, uint32_t size, uint32_t *len) {
    if (hkBe(b[0]) != 0xd00dfeedu) return 0;
    const uint32_t total = hkBe(b[1]), os = hkBe(b[2]), ostr = hkBe(b[3]), sstr = hkBe(b[8]), sstruct = hkBe(b[9]);
    if (total > size || (os & 3) || (uint64_t)os + sstruct > total || (uint64_t)ostr + sstr > total) return 0;
    uint32_t p = os;
    const uint32_t end = os + sstruct;
    int depth = 0;
    bool inChosen = false;
    while (p + 4 <= end) {
        const uint32_t tok = hkBe(b[p >> 2]);
        p += 4;
        if (tok == 1) {   // FDT_BEGIN_NODE: the name, NUL-terminated, padded to 4
            uint32_t n = p;
            while (n < end && hkB(b, n)) n++;
            depth++;
            if (depth == 2 && hkStrEq(b, p, end, "chosen")) inChosen = true;
            p = (n + 1 + 3) & ~3u;
        } else if (tok == 2) {   // FDT_END_NODE
            if (depth == 2) inChosen = false;
            depth--;
        } else if (tok == 3) {   // FDT_PROP: length, name offset, data
            if (p + 8 > end) return 0;
            const uint32_t l = hkBe(b[p >> 2]), no = hkBe(b[(p + 4) >> 2]);
            p += 8;
            if (l > end - p) return 0;   // the length must fit in what is left, before anything else is done with it (no 32-bit wrap)
            if (inChosen && depth == 2 && no < sstr && hkStrEq(b, ostr + no, ostr + sstr, "atag,devinfo")) {
                if ((uint64_t)p + l > end) return 0;
                *len = l;
                return p;
            }
            p = (p + l + 3) & ~3u;
        } else if (tok == 4) {   // FDT_NOP
            continue;
        } else {
            return 0;   // FDT_END or garbage
        }
    }
    return 0;
}
// --- hk-fdt end ---
static volatile uint32_t *hkLvts;
static int32_t hkCoeff[16], hkGoldenMc;
// Reads the 16 sensors: 0 = all usable (t[] filled, milli-degrees C), else the number of unusable ones (the buntOS checks: controller clocked,
// no PROTCTL offset, sensor enabled in MONCTL0, raw not 0, not colder than -40 C).
static unsigned hkTempRead(int32_t *t) {
    unsigned bad = 0;
    for (unsigned i = 0; i < 16; i++) {
        volatile uint32_t *c = hkLvts + (uintptr_t)hkSens[i].ctrl * 0x100 / 4;
        const uint32_t raw = c[(0x90 + 4 * hkSens[i].idx) / 4] & 0xffff;
        const bool clocked = c[0xE4 / 4] & 1, offset = c[0xC0 / 4] & 0xffff, monitored = c[0x0 / 4] & (1u << hkSens[i].idx);
        t[i] = 0;
        if (!clocked || offset || !monitored || !raw) {bad++; continue;}
        t[i] = hkLvtsTemp(hkCoeff[i], hkGoldenMc, raw);
        if (t[i] < -40000) {t[i] = 0; bad++;}
    }
    return bad;
}
static void hkTempThread(void *, int) {
    IOSleep(3500);
    // v55r: LK's device tree at 0x47c80000 (kept by our UEFI as a Reserved run): only /chosen/atag,devinfo is taken from it
    IOLog("K-temp: marker: about to map the first page of the LK device tree (0x47c80000)\n");
    volatile uint32_t *fh = (volatile uint32_t *)ml_io_map((vm_offset_t)0x47C80000, 0x1000);
    if (!fh) {IOLog("K-temp: ml_io_map of the LK device tree failed: no thermal guard\n"); __atomic_store_n(&hkTempChecked, true, __ATOMIC_RELEASE); return;}
    IOLog("K-temp: marker: about to read the device tree header\n");
    const uint32_t fmagic = hkBe(fh[0]), ftotal = hkBe(fh[1]);
    if (fmagic != 0xd00dfeedu || ftotal < 0x1000 || ftotal > 0x200000) {
        IOLog("K-temp: the LK device tree is not intact (magic %08x, size %u): no thermal guard\n", fmagic, ftotal);
        __atomic_store_n(&hkTempChecked, true, __ATOMIC_RELEASE);
        return;
    }
    const uint32_t fmap = (ftotal + 0xfffu) & ~0xfffu;
    IOLog("K-temp: marker: about to map the whole device tree (%u bytes)\n", fmap);
    volatile uint32_t *fd = (volatile uint32_t *)ml_io_map((vm_offset_t)0x47C80000, fmap);
    if (!fd) {IOLog("K-temp: ml_io_map of the whole LK device tree failed: no thermal guard\n"); __atomic_store_n(&hkTempChecked, true, __ATOMIC_RELEASE); return;}
    IOLog("K-temp: marker: about to walk the device tree to /chosen/atag,devinfo\n");
    uint32_t dlen = 0;
    const uint32_t doff = hkFdtFindDevinfo(fd, ftotal, &dlen);
    if (!doff || dlen != 1284 || fd[doff >> 2] != 320u) {
        IOLog("K-temp: no usable atag,devinfo in the LK device tree (offset %u, length %u): no thermal guard\n", doff, dlen);
        __atomic_store_n(&hkTempChecked, true, __ATOMIC_RELEASE);
        return;
    }
    IOLog("K-temp: atag,devinfo found (length %u): the LVTS calibration cells are taken from it\n", dlen);
    static const uint16_t cellOff[4] = {0x310, 0x2d4, 0x364, 0x2fc}, cellLen[4] = {0x38, 0x28, 0x04, 0x10};
    uint8_t cal[116];
    unsigned at = 0;
    for (unsigned c = 0; c < 4; c++) {
        for (unsigned w = 0; w < cellLen[c] / 4u; w++) {
            const uint32_t v = fd[(doff + 4 + cellOff[c] + 4 * w) >> 2];
            cal[at++] = (uint8_t)v; cal[at++] = (uint8_t)(v >> 8); cal[at++] = (uint8_t)(v >> 16); cal[at++] = (uint8_t)(v >> 24);
        }
    }
    bool ht = false;
    const int rc = hkLvtsCalib(cal, hkCoeff, &hkGoldenMc, &ht);
    IOLog("K-temp: the decode of the devinfo cells: rc %d (word0 %02x%02x%02x%02x)\n", rc, cal[3], cal[2], cal[1], cal[0]);
    if (rc) {
        IOLog("K-temp: the calibration is not usable: no thermal guard\n");
        __atomic_store_n(&hkTempChecked, true, __ATOMIC_RELEASE);
        return;
    }
    // A cross-check only (not a gate): the MMIO page at 0x11e80000 holds a copy of cells 2, 3 and 4 at +0x300 (v55q read it without trouble)
    {
        IOLog("K-temp: marker: about to read the efuse page +0x300..+0x338 (cross-check)\n");
        volatile uint32_t *ef = (volatile uint32_t *)ml_io_map((vm_offset_t)0x11e80000, 0x1000);
        unsigned same = 0;
        if (ef) {
            for (unsigned i = 0; i < 15; i++) {
                const uint32_t dofs = i < 10 ? 0x2d4 + 4 * i : i == 10 ? 0x364 : 0x2fc + 4 * (i - 11);
                if (ef[(0x300 + 4 * i) / 4] == fd[(doff + 4 + dofs) >> 2]) same++;
            }
        }
        IOLog("K-temp: cross-check: %u of 15 words of the efuse window equal the devinfo words\n", same);
    }
    IOLog("K-temp: calibration ok: %s calibration, golden %d.%d C, coefficients %d..%d\n", ht ? "high-temperature" : "normal", hkGoldenMc / 1000, (hkGoldenMc % 1000) / 100,
          hkCoeff[0], hkCoeff[15]);
    IOLog("K-temp: marker: about to map the LVTS MCU domain 0x10316000\n");
    hkLvts = (volatile uint32_t *)ml_io_map((vm_offset_t)0x10316000, 0x1000);
    if (!hkLvts) {IOLog("K-temp: ml_io_map of the LVTS failed: no thermal guard\n"); __atomic_store_n(&hkTempChecked, true, __ATOMIC_RELEASE); return;}
    IOLog("K-temp: marker: about to read the LVTS controller 0 and its sensors\n");
    int32_t t[16];
    unsigned bad = hkTempRead(t);
    int32_t lo = 1000000, hi = -1000000;
    for (unsigned i = 0; i < 16; i++) {if (t[i] < lo) lo = t[i]; if (t[i] > hi) hi = t[i];}
    bool valid = !bad && lo >= 20000 && hi <= 55000 && hi - lo <= 12000;
    IOLog("K-temp: first read: %u unusable, %d.%d .. %d.%d C: the guard is %s\n", bad, lo / 1000, (lo % 1000) / 100, hi / 1000, (hi % 1000) / 100,
          valid ? "VALIDATED (all 16 sensors 20..55 C within 12 K)" : "NOT validated (prime domain will not be requested)");
    __atomic_store_n(&hkTempValid, valid, __ATOMIC_RELEASE);
    __atomic_store_n(&hkTempChecked, true, __ATOMIC_RELEASE);
    unsigned stop = 0, badRun = 0;
    PE_parse_boot_argn("hakios-stop-after", &stop, sizeof stop);
    for (;;) {
        const uint64_t now = hkUptimeS();
        bad = hkTempRead(t);
        hi = -1000000;
        unsigned hot = 0;
        for (unsigned i = 0; i < 16; i++) if (t[i] > hi) {hi = t[i]; hot = i;}
        IOLog("K-temp: t=%llu s valid %u unusable %u max %d.%d C (sensor %u) | %d.%d %d.%d %d.%d %d.%d %d.%d %d.%d %d.%d %d.%d %d.%d %d.%d %d.%d %d.%d %d.%d %d.%d %d.%d %d.%d\n",
              now, valid, bad, hi / 1000, (hi % 1000) / 100, hot, t[0] / 1000, (t[0] % 1000) / 100, t[1] / 1000, (t[1] % 1000) / 100, t[2] / 1000, (t[2] % 1000) / 100,
              t[3] / 1000, (t[3] % 1000) / 100, t[4] / 1000, (t[4] % 1000) / 100, t[5] / 1000, (t[5] % 1000) / 100, t[6] / 1000, (t[6] % 1000) / 100, t[7] / 1000, (t[7] % 1000) / 100,
              t[8] / 1000, (t[8] % 1000) / 100, t[9] / 1000, (t[9] % 1000) / 100, t[10] / 1000, (t[10] % 1000) / 100, t[11] / 1000, (t[11] % 1000) / 100,
              t[12] / 1000, (t[12] % 1000) / 100, t[13] / 1000, (t[13] % 1000) / 100, t[14] / 1000, (t[14] % 1000) / 100, t[15] / 1000, (t[15] % 1000) / 100);
        if (valid) {
            badRun = bad ? badRun + 1 : 0;
            if (hi >= 85000 || badRun >= 3) {
                IOLog("K-temp: GUARD: %s: every requested domain goes back to its boot row\n", hi >= 85000 ? "a sensor reads 85 C or more" : "3 unusable reads in a row");
                hkPerfRestore();
                if (hakios_gpu_thermal_fallback) hakios_gpu_thermal_fallback();   // v67: the GPU too
                valid = false;   // the gate is closed for good; keep logging
            }
        }
        if (stop && now + 10 >= stop) break;
        IOSleep(10000);
    }
}
// ---- HakiOS v56: DVFSRC state (read only) and the opt-in INIT call (hperf bit 3) ----
static unsigned hkDdr;   // hperf bit 3
static volatile uint32_t *hkDv;
// The vendor OPP table (Android /sys/kernel/helio-dvfsrc/dvfsrc_opp_table): vcore in mV and DRAM data rate in Mbit/s per OPP number (0 = the highest).
static const uint16_t hkOppMv[42] = {800, 750, 800, 750, 800, 750, 800, 750, 725, 800, 750, 725, 650, 800, 750, 725, 650, 600, 800, 750, 725, 650, 600, 575, 800, 750, 725, 650, 600, 575,
                                     800, 750, 725, 650, 600, 575, 800, 750, 725, 650, 600, 575};
static const uint16_t hkOppMbps[42] = {8533, 6400, 8533, 6400, 6400, 6400, 5500, 5500, 5500, 4100, 4100, 4100, 4100, 3094, 3094, 3094, 3094, 3094, 2133, 2133, 2133, 2133, 2133, 2133,
                                       1866, 1866, 1866, 1866, 1866, 1866, 1600, 1600, 1600, 1600, 1600, 1600, 800, 800, 800, 800, 800, 800};
static bool hkDvMap(void) {
    if (hkDv) return true;
    IOLog("K-mem: marker: about to map the DVFSRC page 0x1c00f000\n");
    hkDv = (volatile uint32_t *)ml_io_map((vm_offset_t)0x1c00f000, 0x1000);
    return hkDv != nullptr;
}
static void hkMemLine(const char *tag) {
    if (!hkDvMap()) {IOLog("K-mem: %s ml_io_map of the DVFSRC failed\n", tag); return;}
    static bool first = true;
    if (first) {first = false; IOLog("K-mem: marker: about to read the DVFSRC registers (+0x0, +0x8, +0x18, +0x80, +0x5f0)\n");}
    const uint32_t c0 = hkDv[0x0 / 4], c8 = hkDv[0x8 / 4], rq = hkDv[0x18 / 4], v80 = hkDv[0x80 / 4], lvl = hkDv[0x5f0 / 4];
    const unsigned opp = lvl & 0x3f;
    const bool known = opp < 42;
    IOLog("K-mem: t=%llu s %s dvfsrc +0x0 %08x +0x8 %08x SW_REQ %08x +0x80 %08x LEVEL %08x -> OPP %u: vcore %u mV, DRAM %u Mbit/s%s\n", hkUptimeS(), tag, c0, c8, rq, v80, lvl, opp,
          known ? hkOppMv[opp] : 0u, known ? hkOppMbps[opp] : 0u, known ? "" : " (not an OPP number)");
}
static void hkMemThread(void *, int) {
    IOSleep(3500);
    hkMemLine("boot");
    unsigned stop = 0;
    PE_parse_boot_argn("hakios-stop-after", &stop, sizeof stop);
    for (;;) {
        IOSleep(10000);
        hkMemLine("10s");
        if (stop && hkUptimeS() + 10 >= stop) break;
    }
}
// hperf bit 3: the DVFSRC INIT SIP call (mtk-dvfsrc.c probe; buntOS-TB375FC 0220 / DESIGN v1.80: it turns the block on and holds the top level; START is not sent).
static void hkDvfsrcInit(void) {
    if (!__atomic_load_n(&hkTempValid, __ATOMIC_ACQUIRE)) {IOLog("K-mem: DVFSRC INIT NOT made: no validated thermal guard\n"); return;}
    if (!hkDvMap()) return;
    hkMemLine("before-init");
    IOLog("K-mem: marker: about to make the DVFSRC INIT SMC (0xc2000506, 0; x2..x7 = 0 as arm_smccc_smc passes them)\n");
    // x0..x7 are all inputs and outputs (Linux's arm_smccc_smc passes zeros in x2..x7), x8..x17 are clobbered; nothing between the declarations and the SMC.
    register uint64_t x0 __asm__("x0") = 0xC2000506ULL;   // MTK_SIP_SMC_CMD(0x506), SMC64, fast, SIP owner
    register uint64_t x1 __asm__("x1") = 0;               // MTK_SIP_DVFSRC_INIT
    register uint64_t x2 __asm__("x2") = 0, x3 __asm__("x3") = 0, x4 __asm__("x4") = 0, x5 __asm__("x5") = 0, x6 __asm__("x6") = 0, x7 __asm__("x7") = 0;
    __asm__ volatile("smc #0" : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3), "+r"(x4), "+r"(x5), "+r"(x6), "+r"(x7) : : "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x16", "x17", "memory");
    IOLog("K-mem: DVFSRC INIT returned %llx (0 = ok), DRAM type %llx\n", (unsigned long long)x0, (unsigned long long)x1);
    IOSleep(50);
    hkMemLine("after-init");
}
static void hkPerfThread(void *, int) {
    const unsigned perf = hkMask;
    if (!perf) return;   // v65h: hperf=0: nothing at all (no measurement, no log)
    IOSleep(3000);
    IOLog("K-perf: start, hperf=%u\n", perf);
    for (unsigned w = 0; w < 50 && !__atomic_load_n(&hkRestoreReady, __ATOMIC_ACQUIRE); w++) IOSleep(100);   // v54: the restore thread must be up before any request
    hkPerfDomains("before", perf, false);
    hkPerfSpeeds("before");
    if (perf) {
        for (unsigned w = 0; w < 150 && !__atomic_load_n(&hkTempChecked, __ATOMIC_ACQUIRE); w++) IOSleep(100);   // v55: the thermal check first
        if (hkDdr) hkDvfsrcInit();   // v56: hperf bit 3
        hkPerfDomains("request", perf, true);
        IOSleep(300);
        hkPerfDomains("after", 0, false);
        hkPerfSpeeds("after");
    }
    IOSleep(60000);
    hkPerfDomains("+60s", 0, false);
    hkPerfSpeeds("+60s");
}
// The restore does not depend on the measurement thread: it waits on the uptime clock and writes the boot PERF_STATE back 15 s before the STOP.
static void hkPerfRestoreThread(void *, int) {
    unsigned stop = 0;
    PE_parse_boot_argn("hakios-stop-after", &stop, sizeof stop);
    const uint64_t at = stop > 15 ? stop - 15 : 150;
    __atomic_store_n(&hkDeadlineS, at, __ATOMIC_RELEASE);
    __atomic_store_n(&hkRestoreReady, true, __ATOMIC_RELEASE);   // v54: published before any request is possible
    for (;;) {
        if (hkUptimeS() >= at) break;
        IOSleep(500);
    }
    hkPerfRestore();
    IOSleep(300);
    hkPerfRestore();   // v54b: retries what did not read back (nothing left in the normal case)
    hkPerfDomains("restored", 0, false);
    IOSleep(5000);
    hkPerfRestore();
}
static void hakios_perf_start(void) {
    unsigned perf = 0;
    PE_parse_boot_argn("hperf", &perf, sizeof perf);
    hkMask = perf & 7;   // v54: bit 2 = the prime domain
    hkDdr = (perf >> 3) & 1;   // v56: bit 3 = the DVFSRC INIT call, only with a validated thermal guard
    hkLock = IOLockAlloc();
    void *th = nullptr;
    // v54: the restore thread first, so that it is the one that opens the gate for the requests
    if (hk_kernel_thread_start(hkPerfRestoreThread, nullptr, &th) == 0) hk_thread_deallocate(th);
    else IOLog("K-perf: restore kernel_thread_start failed: no request will be made\n");
    th = nullptr;
    if (hk_kernel_thread_start(hkMemThread, nullptr, &th) == 0) hk_thread_deallocate(th);   // v56: K-mem
    else IOLog("K-mem: kernel_thread_start failed\n");
    th = nullptr;
    if (hk_kernel_thread_start(hkTempThread, nullptr, &th) == 0) hk_thread_deallocate(th);
    else {IOLog("K-temp: kernel_thread_start failed: no thermal guard\n"); __atomic_store_n(&hkTempChecked, true, __ATOMIC_RELEASE);}
    th = nullptr;
    if (hk_kernel_thread_start(hkPerfThread, nullptr, &th) == 0) hk_thread_deallocate(th);
    else IOLog("K-perf: kernel_thread_start failed\n");
}

// HakiOS v52: one attempt; flipOff != 0 makes the nub's range (and with it the presenter's scanout descriptor) span both LK buffers.
static bool hakiosAttachTry(const PE_Video &video, IOService *parent, uint64_t flipOff, const char **stepOut) {
    IOPlatformDevice *nub2 = new IOPlatformDevice;
    IODeviceMemory *mem = IODeviceMemory::withRange(video.v_baseAddr, video.v_rowBytes * video.v_height + flipOff);
    OSArray *ranges = OSArray::withCapacity(1);
    IOService *presenter = native_gop_presenter_create();
    bool a2 = false, s2 = false, pa = false, ok = false;
    const char *step = "alloc";
    native_gop_flip_offset = flipOff;
    if (nub2 && mem && ranges && parent && presenter && nub2->init()) {
        ranges->setObject(mem);
        nub2->setDeviceMemory(ranges);
        nub2->setName("NativeGOPHandoffFramebuffer");
        step = "nub attach";
        if ((a2 = nub2->attach(parent))) {
            step = "nub start";
            if ((s2 = nub2->start(parent))) {
                step = "presenter init";
                if (presenter->init()) {
                    step = "presenter attach";
                    if ((pa = presenter->attach(nub2))) {
                        native_gop_presenter_set_source(presenter, nub2);
                        step = "presenter start (mapping/mode check or gate)";
                        ok = presenter->start(nub2);
                    }
                }
            }
        }
    }
    *stepOut = step;
    if (ok) {gpuHandoffPresenter = presenter; return true;}
    if (pa) presenter->detach(nub2);
    if (s2) nub2->stop(parent);
    if (a2) nub2->detach(parent);
    OSSafeReleaseNULL(presenter);
    OSSafeReleaseNULL(nub2);
    OSSafeReleaseNULL(ranges);
    OSSafeReleaseNULL(mem);
    native_gop_flip_offset = 0;
    return false;
}
static void hakiosAttachGpuPresenter(const PE_Video &video, IOService *parent) {
    unsigned hkFlip = 0;
    PE_parse_boot_argn("sheng-fb-flip", &hkFlip, sizeof hkFlip);
    uint64_t off = hkFlip == 1 ? hakios_flip_prepare(video.v_baseAddr, (uint64_t)video.v_rowBytes * video.v_height) : 0;
    const char *step = "";
    if (off) {
        if (hakiosAttachTry(video, parent, off, &step)) {
            IOLog("TB375FC DISPLAY: GPU hand-off presenter attached with two LK buffers (flip offset %#llx)\n", off);
            return;
        }
        IOLog("TB375FC DISPLAY: two-buffer presenter NOT attached (step %s): trying the single buffer\n", step);
    }
    if (hakiosAttachTry(video, parent, 0, &step)) {
        IOLog("TB375FC DISPLAY: GPU hand-off presenter attached (sheng-fb-gpu=1)\n");
        return;
    }
    IOLog("TB375FC DISPLAY: GPU hand-off presenter NOT attached (step %s): the CPU copy stays\n", step);
}

static IOMemoryMap *diagnosticAnchorMapping;
extern "C" int boot_progress_pulse_anchor(uintptr_t, uint64_t, unsigned, unsigned, unsigned) __attribute__((weak_import));

static IORegistryEntry *unitScaleChosen;
static bool unitScaleAdded, unitRotationAdded;

static void finishUnitScalePolicy(bool keep) {
    if (unitScaleChosen && !keep) {
        if (unitScaleAdded) unitScaleChosen->removeProperty("display-scale");
        if (unitRotationAdded) unitScaleChosen->removeProperty("display-rotation");
    }
    OSSafeReleaseNULL(unitScaleChosen);
    unitScaleAdded = false;
    unitRotationAdded = false;
}

static bool publishOrMatchWord(IORegistryEntry *entry, const char *key, uint32_t value, bool &added) {
    OSObject *previous = entry->getProperty(key);
    if (previous) {
        OSData *data = OSDynamicCast(OSData, previous);
        uint32_t word = 0;
        if (!data || data->getLength() != sizeof(word)) return false;
        memcpy(&word, data->getBytesNoCopy(), sizeof(word));
        return word == value;
    }
    OSData *data = OSData::withBytes(&value, sizeof(value));
    bool result = data && entry->setProperty(key, data);
    OSSafeReleaseNULL(data);
    added = result;
    return result;
}

extern "C" {
volatile uint32_t native_legacy_stage;
volatile int native_legacy_meta_status = -1;
volatile uint32_t native_legacy_init_result, native_legacy_start_result, native_legacy_probe_match;
volatile uint32_t native_legacy_parent_match, native_legacy_object_size, native_legacy_released;
volatile uint64_t native_legacy_object, native_legacy_nub, native_legacy_workloop;
volatile uint32_t native_legacy_guard_slot;
volatile uint64_t native_legacy_guard_object, native_legacy_guard_caller;
volatile int native_legacy_surface_status = -1;
volatile uint32_t native_legacy_surface_found;
volatile uint64_t native_legacy_video_base, native_legacy_video_bytes;
volatile uint64_t native_legacy_gop_map, native_legacy_gop_virtual, native_legacy_gop_physical, native_legacy_gop_bytes;
volatile uint32_t native_legacy_gop_width, native_legacy_gop_height;
volatile uint32_t native_legacy_registration_calls, native_legacy_properties_length;
volatile uint32_t native_legacy_dt_attached;
volatile int native_legacy_unit_scale_status = -1;
volatile uint32_t native_legacy_unit_scale_calls, native_legacy_chosen_scale, native_legacy_chosen_rotation;
volatile uint32_t native_legacy_pm_stage, native_legacy_pm_calls, native_legacy_pm_callbacks, native_legacy_pm_ordinal;
volatile int native_legacy_pm_status = -1;
volatile uint32_t native_legacy_swap_validation_calls, native_legacy_swap_validation_result, native_legacy_swap_validation_reason;
volatile uint64_t native_legacy_swap_request, native_legacy_swap_surface;
volatile uint32_t native_legacy_transfer_calls;
volatile int native_legacy_transfer_status = -1;
volatile uint64_t native_legacy_transfer_bytes, native_legacy_transfer_request;
volatile uint32_t native_legacy_retirement_calls, native_legacy_retired_generation, native_legacy_presented_generation, native_legacy_retired_frames;
volatile uint64_t native_legacy_retired_current, native_legacy_retired_pending;
char native_legacy_properties[4096];
volatile uint32_t native_legacy_client_calls, native_legacy_client_type;
volatile int native_legacy_client_pid, native_legacy_client_status = -1;
volatile uint64_t native_legacy_client_task, native_legacy_client_object;
char native_legacy_client_class[64];

extern int boot_progress_prepare_scanout(void) __attribute__((weak_import));
extern void boot_progress_cancel_scanout(void) __attribute__((weak_import));
extern void boot_progress_stage(const char *) __attribute__((weak_import));

volatile uint32_t native_legacy_prepare_calls, native_legacy_prepare_failures, native_legacy_prepare_retried, native_legacy_prepare_max_attempts;
volatile uint32_t native_legacy_prepare_reason, native_legacy_prepare_attempts;
volatile uint64_t native_legacy_prepare_wait_us;

static inline uint64_t probeNowUs(void) {
    uint64_t now, freq;
    __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(now));   // v39: was cntpct_el0 (jumps at EL1 on this board, notes/cpu/v38-build.md)
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));
    // v39 review fix (reviewer item 4): now * 1e6 overflowed after ~16.4 days of counter at 13 MHz; split into whole seconds and the rest.
    return freq ? (now / freq) * 1000000ULL + ((now % freq) * 1000000ULL) / freq : 0;
}

bool native_legacy_prepare_scanout(void) {
    native_legacy_prepare_calls = native_legacy_prepare_calls + 1;
    if (!boot_progress_prepare_scanout) return true;
    const uint64_t began = probeNowUs();
    for (unsigned attempt = 0; attempt < 50; ++attempt) {
        native_legacy_prepare_attempts = attempt + 1;
        if (boot_progress_prepare_scanout()) {
            if (attempt) {
                native_legacy_prepare_retried = native_legacy_prepare_retried + 1;
                native_legacy_prepare_wait_us = native_legacy_prepare_wait_us + (probeNowUs() - began);
                if (attempt + 1 > native_legacy_prepare_max_attempts) native_legacy_prepare_max_attempts = attempt + 1;
            }
            return true;
        }
        IOSleep(1);
    }
    native_legacy_prepare_failures = native_legacy_prepare_failures + 1;
    native_legacy_prepare_wait_us = native_legacy_prepare_wait_us + (probeNowUs() - began);
    native_legacy_prepare_reason = 3;
    if (boot_progress_cancel_scanout) boot_progress_cancel_scanout();
    return false;
}

__attribute__((noinline)) void native_legacy_display_checkpoint(void) { __asm__ volatile("" ::: "memory"); }
__attribute__((noinline)) void native_legacy_gop_mapping_checkpoint(void) { __asm__ volatile("" ::: "memory"); }
__attribute__((noinline)) void native_legacy_client_checkpoint(void) { __asm__ volatile("" ::: "memory"); }

void native_legacy_pm_observed(unsigned stage, IOReturn status, unsigned long ordinal) {
    native_legacy_pm_stage = stage;
    native_legacy_pm_status = status;
    native_legacy_pm_ordinal = (uint32_t)ordinal;
    native_legacy_pm_calls = native_legacy_pm_calls + 1;
    if (stage == 3) native_legacy_pm_callbacks = native_legacy_pm_callbacks + 1;
}

__attribute__((noinline)) void native_legacy_swap_validation_checkpoint(bool, unsigned, const void *, const void *) { __asm__ volatile("" ::: "memory"); }

volatile uint32_t native_legacy_swap_accepted_count, native_legacy_swap_rejected_count, native_legacy_rej_reason;
volatile uint64_t native_legacy_rej_surfaces[4];
volatile uint32_t native_legacy_rej_state[3], native_legacy_rej_options[3], native_legacy_rej_size[2], native_legacy_rej_rects[2][4];
char native_legacy_rej_class[32];
volatile uint64_t native_legacy_rej_surface[7];

void native_legacy_surface_rejected(uint64_t width, uint64_t height, uint32_t format, uint32_t planes, uint64_t stride, uint64_t allocation, uint64_t bytes) {
    native_legacy_rej_surface[0] = width;
    native_legacy_rej_surface[1] = height;
    native_legacy_rej_surface[2] = format;
    native_legacy_rej_surface[3] = planes;
    native_legacy_rej_surface[4] = stride;
    native_legacy_rej_surface[5] = allocation;
    native_legacy_rej_surface[6] = bytes;
}

static void recordRejectedSwap(unsigned reason, const void *request, const void *surface) {
    const unsigned char *bytes = reinterpret_cast<const unsigned char *>(request);
    if (!bytes) return;
    native_legacy_rej_reason = reason;
    uint64_t surfaces[4] = {};
    memcpy(surfaces, bytes + 2624, sizeof(surfaces));
    for (unsigned i = 0; i < 4; ++i) native_legacy_rej_surfaces[i] = surfaces[i];
    const unsigned stateOffsets[3] = {792, 796, 800}, optionOffsets[3] = {804, 808, 812};
    for (unsigned i = 0; i < 3; ++i) {
        uint32_t a = 0, b = 0;
        memcpy(&a, bytes + stateOffsets[i], 4);
        memcpy(&b, bytes + optionOffsets[i], 4);
        native_legacy_rej_state[i] = a;
        native_legacy_rej_options[i] = b;
    }
    uint32_t w = 0, h = 0;
    memcpy(&w, bytes + 816, 4);
    memcpy(&h, bytes + 820, 4);
    native_legacy_rej_size[0] = w;
    native_legacy_rej_size[1] = h;
    const unsigned rectOffsets[2] = {17, 81};
    for (unsigned r = 0; r < 2; ++r) {
        uint32_t rect[4] = {};
        memcpy(rect, bytes + rectOffsets[r], sizeof(rect));
        for (unsigned i = 0; i < 4; ++i) native_legacy_rej_rects[r][i] = rect[i];
    }
    char name[32] = {};
    if (surface) {
        const OSObject *object = reinterpret_cast<const OSObject *>(surface);
        const OSMetaClass *meta = object->getMetaClass();
        const char *cls = meta ? meta->getClassName() : nullptr;
        if (cls) strlcpy(name, cls, sizeof(name));
    }
    memcpy(native_legacy_rej_class, name, sizeof(name));
}

#define NATIVE_LEGACY_FRAMES 32
volatile uint32_t native_legacy_frame_count;
volatile uint32_t native_legacy_frame_kind[NATIVE_LEGACY_FRAMES];
volatile uint32_t native_legacy_frame_time[NATIVE_LEGACY_FRAMES];
volatile uint64_t native_legacy_frame_stats[NATIVE_LEGACY_FRAMES][5];
static uint64_t frameEpoch;

void native_legacy_frame_observed(unsigned kind, uint64_t count, uint64_t minx, uint64_t miny, uint64_t maxx, uint64_t maxy) {
    uint32_t n = native_legacy_frame_count;
    uint64_t now, freq;
    __asm__ volatile("isb\n\tmrs %0, cntpct_el0" : "=r"(now));
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));
    if (!frameEpoch) frameEpoch = now;
    if (n < NATIVE_LEGACY_FRAMES) {
        native_legacy_frame_kind[n] = kind;
        native_legacy_frame_time[n] = freq ? (uint32_t)((now - frameEpoch) / freq) : 0;
        native_legacy_frame_stats[n][0] = count;
        native_legacy_frame_stats[n][1] = minx;
        native_legacy_frame_stats[n][2] = miny;
        native_legacy_frame_stats[n][3] = maxx;
        native_legacy_frame_stats[n][4] = maxy;
    }
    native_legacy_frame_count = n + 1;
}

volatile uint32_t native_legacy_frame_colors[8][4];
volatile uint64_t native_legacy_frame_color_counts[8][4], native_legacy_frame_color_other[8];

void native_legacy_frame_colors_observed(const uint32_t *colors, const uint64_t *counts, uint64_t other) {
    uint32_t n = native_legacy_frame_count;
    if (!n || n > 8) return;
    n -= 1;
    for (unsigned i = 0; i < 4; ++i) {
        native_legacy_frame_colors[n][i] = colors[i];
        native_legacy_frame_color_counts[n][i] = counts[i];
    }
    native_legacy_frame_color_other[n] = other;
}

// HakiOS v39 (own diagnostic, notes/cpu/v39-build.md §K-disp2): v38f frames came ~60 ms apart although CPU + GPU + commit-to-complete were
// ~20 ms. Since-boot intervals (CNTVCT us) between consecutive accepted swaps, finished copies and vsync ticks; per-path waits of each
// swap (submit -> offer -> copy end, matched by request, below) and the unlock window's single time series (K-dtr, below). Gaps of 1 s or
// more (idle screen) only count in the last bucket. Plain counters, racy by design (diagnostic only); a reordered pair is skipped.
struct HkGap { uint64_t last, n, sum, max, b[6]; };
static HkGap hkGapSwap, hkGapCopy, hkGapTick;
static void hkGap(HkGap &g, uint64_t now) {
    const uint64_t last = g.last;
    g.last = now;
    if (!last || last >= now) return;
    const uint64_t d = now - last;
    const unsigned k = d < 20000 ? 0 : d < 40000 ? 1 : d < 70000 ? 2 : d < 150000 ? 3 : d < 1000000 ? 4 : 5;
    g.b[k] = g.b[k] + 1;
    if (k == 5) return;
    g.n = g.n + 1;
    g.sum = g.sum + d;
    if (d > g.max) g.max = d;
}

// v40: swaps are tracked by generation. validateSwap opens one per acceptance (stamped at its entry: the first point where this driver
// sees the client's swap; any wait before it is in the client or inside the family). kickOnce's transfer start takes the generation of
// the request it transfers and passes it to the offer; the driver carries it to the completion. States: 0 open, 1 offered, 2 done,
// 3 cancelled, 4 dropped (lost or rejected later), 5 attempt failed (a retry may follow), 6 revalidated (replaced by a newer generation
// of the same request). Paths: 0 direct flip, 1 GPU copy, 2 CPU copy, 3 blank fill, 4 retry after a failed attempt. Only generations
// with submit, offer and end count in the waits. Numbering and state changes under hkGenLock (interrupts masked, short).
struct SwapEvent { const void *req; uint64_t submitted, offered, done; uint32_t gen; uint8_t state, path; };
static SwapEvent swapEvents[64];
static uint32_t swapEventCount, hkGenNext;
struct HkWait { uint64_t n, offer, offerMax, copy, copyMax; };
static HkWait hkWait[5];
static uint64_t hkSwapCancelled, hkSwapDropped, hkSwapFailed, hkSwapUnknown, hkSwapRevalidated, hkSwapStale;
static uint32_t hkCurGen;   // the CPU copy / blank fill in progress (ended by native_legacy_transfer_observed)
static uint32_t hkGenLockFlag;
extern "C" volatile uint32_t hakios_gpu_stale_completions;   // drivers/GopFramebuffer/NativeLegacyDisplay.cpp (board copy)
extern "C" volatile uint64_t hakios_fastcopy[16];
extern "C" volatile uint64_t hakios_fcx[4];                   // v47: source flush timing and attribute             // v42: the board copy's fast-copy counters (gopfb-fastcopy=1)
extern "C" volatile uint32_t armcpu_core_timer[8], armcpu_tmr_fast[8], armcpu_tmr_spurious[8], armcpu_tmr_past[8],
                             armcpu_tmr_disabled[8], armcpu_tmr_masked[8];   // v42: ArmCpu
extern "C" volatile uint64_t armcpu_tmr_tid[8];
extern "C" volatile int32_t armcpu_tmr_pid[8];
extern "C" uint32_t hakios_texp_count[8], hakios_texp_delay[8];               // v43: kernel gen43.py (sched_prim.c)
// vm_kernel_slide (mach/vm_param.h) and clock_delay_until (kern/clock.h) come from the XNU headers.

static inline boolean_t hkGenLock(void) {
    const boolean_t ie = ml_set_interrupts_enabled(FALSE);
    while (__atomic_exchange_n(&hkGenLockFlag, 1u, __ATOMIC_ACQUIRE)) {
        __asm__ volatile("yield" ::: "memory");
    }
    return ie;
}
static inline void hkGenUnlock(boolean_t ie) {
    __atomic_store_n(&hkGenLockFlag, 0u, __ATOMIC_RELEASE);
    ml_set_interrupts_enabled(ie);
}

static inline uint64_t hkTicks(void) {
    uint64_t now;
    __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(now));   // "\n\t": ';' would start a comment for this assembler
    return now;
}
static inline uint64_t hkTicksToUs(uint64_t d) {   // a difference of ticks (no overflow for any difference below ~16 days)
    uint64_t freq;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));
    return freq ? (d * 1000000ULL) / freq : 0;
}

// Under hkGenLock: the newest generation of req whose state is in the mask (bit = state); a generation by number.
static SwapEvent *hkFindReq(const void *req, unsigned mask) {
    const uint32_t total = swapEventCount;
    for (uint32_t i = total; i-- > (total > 64 ? total - 64 : 0);) {
        SwapEvent &e = swapEvents[i % 64];
        if (e.req == req && ((mask >> e.state) & 1)) return &e;
    }
    return nullptr;
}
static SwapEvent *hkFindGen(uint32_t gen) {
    if (!gen) return nullptr;
    SwapEvent &e = swapEvents[(gen - 1) % 64];   // generation g lives in slot (g - 1) % 64 until overwritten
    return e.gen == gen ? &e : nullptr;
}

// --- K-dtr: one time series for the unlock window. Armed by the touch diagnostics at the first synthetic swipe; records up to 768
// events or 10 s, printed once at the first fb shot after that, in time order. Event time = CNTVCT us since arming.
struct HkDtr { uint32_t t, aux, gen; char type; uint8_t ready; };
static HkDtr hkDtr[768];
static uint32_t hkDtrN;
static volatile uint64_t hkDtrArm;   // CNTVCT ticks of the arming (0 = not armed)
static uint32_t hkDtrDumped;
static uint16_t hkDtrOrder[768];

extern "C" void hakios_disp_trace_arm(void) {
    if (!hkDtrArm) hkDtrArm = hkTicks();
}
extern "C" uint64_t native_legacy_disp_ticks(void) { return hkTicks(); }
static void hkDtrPut(char type, uint64_t t0, uint32_t aux, uint32_t gen) {
    const uint64_t arm = hkDtrArm;
    if (!arm || t0 < arm) return;
    const uint64_t at = hkTicksToUs(t0 - arm);
    if (at >= 10000000ULL) return;
    const uint32_t i = __atomic_fetch_add(&hkDtrN, 1, __ATOMIC_RELAXED);   // reserves the slot
    if (i >= sizeof hkDtr / sizeof hkDtr[0]) return;
    HkDtr &e = hkDtr[i];
    e.t = (uint32_t)at; e.aux = aux; e.gen = gen; e.type = type;
    __atomic_store_n(&e.ready, (uint8_t)1, __ATOMIC_RELEASE);               // publishes it
}
// Event stamped t0 (CNTVCT); aux = us from t0 to this call (for 'T': vsync timer entry to after the notification).
extern "C" void native_legacy_disp_trace(unsigned type, uint64_t t0) {
    const uint64_t now = hkTicks();
    hkDtrPut((char)type, t0, now > t0 ? (uint32_t)hkTicksToUs(now - t0) : 0, 0);
}
// Transfer start: returns the generation kickOnce is about to transfer (the newest open or failed one of the request), for its offer.
extern "C" uint32_t native_legacy_disp_trace_req(unsigned type, const void *req) {
    const boolean_t ie = hkGenLock();
    const SwapEvent *e = hkFindReq(req, (1u << 0) | (1u << 5));
    const uint32_t gen = e ? e->gen : 0;
    hkGenUnlock(ie);
    hkDtrPut((char)type, hkTicks(), 0, gen);
    return gen;
}

// validateSwap (t0 = its entry). Returns the new generation (0 = rejected).
extern "C" uint32_t native_legacy_disp_validated(uint64_t t0, bool accepted, const void *req) {
    const uint64_t now = hkTicks();
    uint32_t gen = 0;
    const boolean_t ie = hkGenLock();
    SwapEvent *open = hkFindReq(req, (1u << 0) | (1u << 5));
    if (open) {   // an open generation of this request is replaced (accepted again) or rejected now: out of the waits
        open->state = accepted ? 6 : 4;
        if (accepted) hkSwapRevalidated = hkSwapRevalidated + 1; else hkSwapDropped = hkSwapDropped + 1;
    }
    if (accepted) {
        gen = ++hkGenNext;
        swapEvents[(gen - 1) % 64] = {req, t0, 0, 0, gen, 0, 0};
        swapEventCount = gen;
    }
    hkGenUnlock(ie);
    hkDtrPut(accepted ? 'A' : 'R', t0, now > t0 ? (uint32_t)hkTicksToUs(now - t0) : 0, gen);
    return gen;
}

// The driver chose a path for the generation it took at the transfer start. Returns it (0 = unknown: no such open generation of this
// request), which the driver carries to native_legacy_swap_end (direct flip, GPU); for the CPU copy and the blank fill it is kept here
// until native_legacy_transfer_observed.
extern "C" uint32_t native_legacy_swap_offer(uint32_t qgen, const void *req, unsigned path) {
    const uint64_t now = hkTicks();
    static const char kind[5] = {'D', 'G', 'P', 'B', 'Y'};
    uint32_t gen = 0;
    const boolean_t ie = hkGenLock();
    SwapEvent *e = hkFindGen(qgen);
    if (e && e->req == req && (e->state == 0 || e->state == 5)) {
        if (e->state == 5 && path == 2) path = 4;   // the CPU copy after a failed attempt: path "retry"
        e->offered = now; e->path = (uint8_t)(path > 4 ? 4 : path); e->state = 1; gen = e->gen;
    } else hkSwapUnknown = hkSwapUnknown + 1;
    if (path == 2 || path == 3 || path == 4) hkCurGen = gen;
    hkGenUnlock(ie);
    hkDtrPut(kind[path > 4 ? 4 : path], now, 0, gen);
    return gen;
}

// how: 0 done (copy end, latch, GPU completion), 1 attempt failed (a retry of the same generation may follow), 2 dropped (lost).
extern "C" void native_legacy_swap_end(uint32_t gen, unsigned how) {
    const uint64_t now = hkTicks();
    const boolean_t ie = hkGenLock();
    SwapEvent *e = hkFindGen(gen);
    if (!e || e->state != 1) {
        if (gen) hkSwapStale = hkSwapStale + 1;
    } else if (how == 1) {
        e->state = 5; hkSwapFailed = hkSwapFailed + 1;
    } else if (how == 2) {
        e->state = 4; hkSwapDropped = hkSwapDropped + 1;
    } else {
        e->done = now; e->state = 2;
        if (e->submitted <= e->offered && e->offered <= now) {
            HkWait &w = hkWait[e->path < 5 ? e->path : 4];
            const uint64_t o = hkTicksToUs(e->offered - e->submitted), c = hkTicksToUs(now - e->offered);
            w.n = w.n + 1; w.offer = w.offer + o; w.copy = w.copy + c;
            if (o > w.offerMax) w.offerMax = o;
            if (c > w.copyMax) w.copyMax = c;
        }
    }
    hkGenUnlock(ie);
    hkDtrPut(how == 0 ? 'C' : 'F', now, how, gen);
}

// cancelSwapsAfterTimeout: every open, offered or failed generation is cancelled (a later completion naming it is stale).
extern "C" void native_legacy_swap_cancel(void) {
    const boolean_t ie = hkGenLock();
    hkCurGen = 0;
    const uint32_t total = swapEventCount;
    for (uint32_t i = total > 64 ? total - 64 : 0; i < total; ++i) {
        SwapEvent &e = swapEvents[i % 64];
        if (e.state == 0 || e.state == 1 || e.state == 5) { e.state = 3; hkSwapCancelled = hkSwapCancelled + 1; }
    }
    hkGenUnlock(ie);
    hkDtrPut('X', hkTicks(), 0, 0);
}

// Kept for the upstream ABI (the board copy of GopFramebuffer no longer calls them).
void native_legacy_swap_stage(unsigned) {}
extern "C" void native_legacy_swap_mark(unsigned, const void *, unsigned) {}

static volatile uint64_t vsyncEvents[6];
static volatile unsigned vsyncHz;
void native_legacy_vsync_observed(unsigned event, unsigned hz) {
    if (event < 6) vsyncEvents[event] = vsyncEvents[event] + 1;
    if (event == 1) hkGap(hkGapTick, probeNowUs());   // v39 (since boot; the unlock window's ticks are in K-dtr)
    vsyncHz = hz;
}

void native_legacy_swap_validation_observed(bool accepted, unsigned reason, const void *request, const void *surface) {
    if (accepted) hkGap(hkGapSwap, probeNowUs());   // v39 (accepted swaps only; the request tracking is in native_legacy_disp_validated)
    if (accepted) native_legacy_swap_accepted_count = native_legacy_swap_accepted_count + 1;
    else {
        native_legacy_swap_rejected_count = native_legacy_swap_rejected_count + 1;
        recordRejectedSwap(reason, request, surface);
    }
    native_legacy_swap_validation_calls = native_legacy_swap_validation_calls + 1;
    native_legacy_swap_validation_result = accepted;
    native_legacy_swap_validation_reason = reason;
    native_legacy_swap_request = (uintptr_t)request;
    native_legacy_swap_surface = (uintptr_t)surface;
    native_legacy_swap_validation_checkpoint(accepted, reason, request, surface);
}

volatile uint64_t native_legacy_copy_n, native_legacy_copy_last, native_legacy_copy_max, native_legacy_copy_sum;
volatile uint64_t native_legacy_copy_bytes_last, native_legacy_copy_bytes_sum;

// HakiOS v33 (own diagnostic, notes/gpu/v33-build.md §display sync): the CPU copy of a swapped surface (GopFramebuffer kickOnce) waits for no
// GPU fence: the render server submits the swap when its command buffer is "scheduled" (with the Metal plug-in's mali-sched-wait=2, when the
// GPU has finished it). Right after each copy, Ken-u/Mali's mali_fence_done(nullptr, ~0u) (the display fence of UniXNU-evb10, Mali.cpp) says
// whether any of backboardd's GPU queues still had work: [0] it had (the copied frame may have been unfinished, or a newer frame was being
// drawn: an upper bound of the race), [1] all idle, [2] the driver was busy or not registered (no answer). Counting only; nothing waits.
extern "C" int mali_fence_done(const uint64_t *entries, unsigned count);
volatile uint32_t hakios_copy_gpu[3];

void native_legacy_copy_timing_observed(uint64_t ticks, uint64_t bytes) {
    {
        const int done = mali_fence_done(nullptr, ~0u);
        const unsigned k = done == 0 ? 0 : done == 1 ? 1 : 2;
        hakios_copy_gpu[k] = hakios_copy_gpu[k] + 1;
    }
    hkGap(hkGapCopy, probeNowUs());   // v39
    native_legacy_copy_bytes_last = bytes;
    native_legacy_copy_bytes_sum = native_legacy_copy_bytes_sum + bytes;
    native_legacy_copy_n = native_legacy_copy_n + 1;
    native_legacy_copy_last = ticks;
    native_legacy_copy_sum = native_legacy_copy_sum + ticks;
    if (ticks > native_legacy_copy_max) native_legacy_copy_max = ticks;
}

// HakiOS v49 (read-only diagnostic, notes/cpu/v49-build.md): can the panel scan the render server's surfaces directly (no M4U)? Needs the
// surfaces physically contiguous and OVL's L0_ADDR to take physical addresses. Reports at most twice, from the first shots after surfaces were seen.
extern "C" volatile uint32_t native_legacy_surfaces[14];
extern "C" volatile uint64_t native_legacy_surf2[16];
extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
static void hakios_ovl_line(const char *name, uint64_t phys, volatile uint32_t **map, unsigned shot) {
    if (!*map) *map = (volatile uint32_t *)ml_io_map((vm_offset_t)phys, 0x1000);   // one page, device mapping, only ever read
    volatile uint32_t *r = *map;
    if (!r) {IOLog("K-scan: shot %u %s @%#llx ml_io_map failed\n", shot, name, phys); return;}
    // mtk_disp_ovl.c: STA 0x000, EN 0x00c, ROI_SIZE 0x020, DATAPATH_CON 0x024, SRC_CON 0x02c, L0_CON 0x030, L0_SRC_SIZE 0x038, L0_OFFSET 0x03c,
    // L0_PITCH 0x044, L0_ADDR 0xf40.
    const uint32_t sta = r[0x000 / 4], en = r[0x00c / 4], roi = r[0x020 / 4], dp = r[0x024 / 4], src = r[0x02c / 4], con = r[0x030 / 4];
    const uint32_t ssz = r[0x038 / 4], off = r[0x03c / 4], pitch = r[0x044 / 4], addr = r[0xf40 / 4], addr1 = r[0xf60 / 4];
    IOLog("K-scan: shot %u %s @%#llx STA %08x EN %08x ROI %08x DATAPATH %08x SRC_CON %08x (layers %x) L0_CON %08x L0_SRC_SIZE %08x L0_OFFSET %08x "
          "L0_PITCH %08x L0_ADDR %08x L1_ADDR %08x\n", shot, name, phys, sta, en, roi, dp, src, src & 0xf, con, ssz, off, pitch, addr, addr1);
}
void hakios_scan_report(unsigned shot) {
    static unsigned reported;
    static volatile uint32_t *ovl0, *ovl1;
    const uint32_t seen = native_legacy_surfaces[0];
    if (reported >= 2 || !seen) return;
    ++reported;
    IOLog("K-scan: shot %u render-server surfaces seen %u (%u swaps); LK scanout 0xfc16f000 2944x1840 stride 11776\n", shot, seen, native_legacy_surfaces[1]);
    for (unsigned k = 0; k < 4 && k < seen; k++) {
        const uint32_t size = native_legacy_surfaces[2 + 3 * k], segs = native_legacy_surfaces[3 + 3 * k], big = native_legacy_surfaces[4 + 3 * k];
        const uint64_t pa = native_legacy_surf2[4 * k], len = native_legacy_surf2[4 * k + 1], runs = native_legacy_surf2[4 * k + 2], walked = native_legacy_surf2[4 * k + 3];
        IOLog("K-scan: shot %u surface %u size %u B segments %u runs %llu first PA %#llx first len %llu B largest %u KiB walked %llu B one-contiguous-range %s\n",
              shot, k, size, segs, runs, pa, len, big, walked, (runs == 1 && walked >= size) ? "YES" : "NO");
    }
    hakios_ovl_line("OVL0", 0x14402000ULL, &ovl0, shot);
    hakios_ovl_line("OVL1", 0x14602000ULL, &ovl1, shot);
}

// HakiOS v50 (m4u-plan.md stage 1, READ ONLY: no write, no SMC): the display IOMMUs' and larbs' current state. Every access is a 32-bit read
// of a page mapped with ml_io_map; a "reading" line goes out first so a stop can be localized from the ring. Nothing is read unless the
// power voter says the display domain is on.
extern "C" volatile uint64_t native_legacy_surf_maxpa;
static volatile uint32_t *hakios_m4u_map(uint64_t phys) {return (volatile uint32_t *)ml_io_map((vm_offset_t)phys, 0x1000);}
// ---- HakiOS v52: the OVL flip (ported from buntOS-TB375FC patch 0197 mtk_ovl_layers_latched / the two-pipe commit; registers: mtk_disp_ovl.c) ----
volatile uint64_t hakios_flip_shown_off;
static volatile uint32_t *flipOvl[2];
static uint32_t flipBase[2], flipOffset;
static const uint64_t flipPhys[2] = {0x14402000ULL, 0x14602000ULL};
enum {FLIP_EN = 0x00c, FLIP_SRC_CON = 0x02c, FLIP_L0_PITCH = 0x044, FLIP_FLOW = 0x240, FLIP_ADDR = 0xf40, FLIP_ADDR_STEP = 0x20};
// Whether the overlay is done with what its layers had before the last writes: between two frames (the next starts with the new layers) or the
// working copy already holds the new values (mtk_ovl_layers_latched). The only write here is EN's READ_WORK_REG bit, restored at once.
static bool flipLatched(volatile uint32_t *r) {
    const uint32_t state = r[FLIP_FLOW / 4] & 0x3ff;
    if (state == 0x1 || state == 0x2) return true;   // FSM IDLE or WAIT_SOF
    const uint32_t shadowSrc = r[FLIP_SRC_CON / 4];
    uint32_t shadow[4];
    for (unsigned i = 0; i < 4; i++) shadow[i] = r[(FLIP_ADDR + FLIP_ADDR_STEP * i) / 4];
    const uint32_t en = r[FLIP_EN / 4];
    r[FLIP_EN / 4] = en | (1u << 20);
    bool same = r[FLIP_SRC_CON / 4] == shadowSrc;
    for (unsigned i = 0; i < 4 && same; i++) same = r[(FLIP_ADDR + FLIP_ADDR_STEP * i) / 4] == shadow[i];
    r[FLIP_EN / 4] = en;
    return same;
}
extern "C" uint64_t hakios_flip_prepare(uint64_t fbBase, uint64_t fbBytes) {
    for (unsigned i = 0; i < 2; i++) {
        if (!flipOvl[i]) flipOvl[i] = (volatile uint32_t *)ml_io_map((vm_offset_t)flipPhys[i], 0x1000);
        if (!flipOvl[i]) {IOLog("K-flip: prepare: ml_io_map of OVL%u failed, no flip\n", i); return 0;}
    }
    volatile uint32_t *o0 = flipOvl[0], *o1 = flipOvl[1];
    const uint32_t a0 = o0[FLIP_ADDR / 4], a1 = o1[FLIP_ADDR / 4];
    const uint32_t b0 = o0[(FLIP_ADDR + FLIP_ADDR_STEP) / 4], b1 = o1[(FLIP_ADDR + FLIP_ADDR_STEP) / 4];
    const uint32_t s0 = o0[FLIP_SRC_CON / 4], s1 = o1[FLIP_SRC_CON / 4];
    const uint32_t p0 = o0[FLIP_L0_PITCH / 4], p1 = o1[FLIP_L0_PITCH / 4], q0 = o0[(FLIP_L0_PITCH + FLIP_ADDR_STEP) / 4], q1 = o1[(FLIP_L0_PITCH + FLIP_ADDR_STEP) / 4];
    const uint32_t off = b0 - a0;
    IOLog("K-flip: prepare: OVL0 L0_ADDR %08x L1_ADDR %08x SRC_CON %08x L0_PITCH %08x L1_PITCH %08x | OVL1 L0_ADDR %08x L1_ADDR %08x SRC_CON %08x L0_PITCH %08x L1_PITCH %08x | fb %#llx +%#llx, back buffer offset %#x\n",
          a0, b0, s0, p0, q0, a1, b1, s1, p1, q1, fbBase, fbBytes, off);
    // LK's framebuffer reservation is 0x3e90000 from the first buffer (/reserved-memory framebuffer@fc16f000); the back buffer must be a whole
    // second frame inside it, after the first, with layer 0 the only layer on and both overlays showing the same geometry.
    if (a0 != fbBase || (s0 & 0xf) != 1 || (s1 & 0xf) != 1 || p0 != p1 || b1 - a1 != off || (off & 0xfff) || off < fbBytes ||
        (uint64_t)off + fbBytes > 0x3e90000ULL || b0 < a0) {
        IOLog("K-flip: prepare: the overlays/back buffer are not as expected, no flip\n");
        return 0;
    }
    flipBase[0] = a0; flipBase[1] = a1; flipOffset = off;
    return off;
}
extern "C" int hakios_flip_show(int index) {
    if (!flipOvl[0] || !flipOvl[1] || !flipOffset) return 1;
    const uint32_t add = index ? flipOffset : 0;
    flipOvl[0][FLIP_ADDR / 4] = flipBase[0] + add;
    flipOvl[1][FLIP_ADDR / 4] = flipBase[1] + add;
    __asm__ volatile("dsb sy" ::: "memory");
    for (unsigned i = 0; i < 400; i++) {   // 40 ms, more than two frames
        if (flipLatched(flipOvl[0]) && flipLatched(flipOvl[1])) return 0;
        IODelay(100);
    }
    return 1;
}
extern "C" volatile uint64_t native_gop_flip_stats[12];
static void hakios_flip_line(unsigned shot) {
    const volatile uint64_t *f = native_gop_flip_stats;
    if (!f[0] && !f[9]) return;
    const uint64_t n = f[0], l = f[1];
    IOLog("K-flip: shot %u on %llu shown %llu frames %llu latched %llu not-latched %llu restores %llu flip mean %llu max %llu us offer->done mean %llu max %llu us lines %llu\n",
          shot, f[9], hakios_flip_shown_off ? 1ULL : 0ULL, n, l, f[2], f[5], l + f[2] ? f[3] / (l + f[2]) : 0, f[4], n ? f[6] / n : 0, f[7], f[8]);
}

static void hakios_m4u_ovl(unsigned shot) {
    static const struct {const char *name; uint64_t base;} ovl[2] = {{"OVL0", 0x14402000ULL}, {"OVL1", 0x14602000ULL}};
    for (unsigned i = 0; i < 2; i++) {
        volatile uint32_t *r = hakios_m4u_map(ovl[i].base);
        if (!r) {IOLog("K-m4u: shot %u %s map failed\n", shot, ovl[i].name); continue;}
        IOLog("K-m4u: shot %u %s EN %08x L0_CON %08x FLOW_CTRL_DBG(+240) %08x (low 10 bits: bit0 IDLE, bit1 WAIT_SOF)\n", shot, ovl[i].name, r[0x00c / 4], r[0x030 / 4], r[0x240 / 4]);
    }
}
void hakios_m4u_report(unsigned shot) {
    static unsigned done;
    if (done || !native_legacy_surfaces[0]) return;
    done = 1;
    const uint64_t maxpa = native_legacy_surf_maxpa;
    IOLog("K-m4u: shot %u render-server surfaces: highest segment end PA %#llx (%s 4 GiB)\n", shot, maxpa, maxpa > 0x100000000ULL ? "ABOVE" : "below");
    volatile uint32_t *hv = hakios_m4u_map(0x10321000ULL);
    if (!hv) {IOLog("K-m4u: shot %u power voter map failed, nothing else read\n", shot); return;}
    const uint32_t pw = hv[0x410 / 4];   // hardware voter EN: 0x80000079 with MM_INFRA / DISP on (m4u-plan.md section 5)
    const bool on = (pw & 0x80000079u) == 0x80000079u;
    IOLog("K-m4u: shot %u power voter 0x10321410 = %08x (raw; v50 read 0x80000000 with the display running, so 0x80000079 is no gate) %s\n", shot, pw, on ? "" : "");
    hakios_m4u_ovl(shot);   // v51: OVL is proven readable (v49), always
    unsigned hm4u = 0;
    PE_parse_boot_argn("hm4u", &hm4u, sizeof hm4u);
    if (hm4u != 1) {IOLog("K-m4u: shot %u larb/IOMMU/SMI reads skipped (no per-block clock/power status can be checked; hm4u=1 forces them)\n", shot); return;}
    static const struct {const char *name; uint64_t base;} larb[4] = {{"larb0", 0x1440c000ULL}, {"larb1", 0x1440d000ULL}, {"larb20", 0x1460c000ULL}, {"larb21", 0x1460d000ULL}};
    for (unsigned i = 0; i < 4; i++) {
        IOLog("K-m4u: shot %u reading %s @%#llx\n", shot, larb[i].name, larb[i].base);
        volatile uint32_t *r = hakios_m4u_map(larb[i].base);
        if (!r) {IOLog("K-m4u: shot %u %s map failed\n", shot, larb[i].name); continue;}
        IOLog("K-m4u: shot %u %s NONSEC_CON[0..7] (+0x380) %08x %08x %08x %08x %08x %08x %08x %08x (bit0 MMU_EN, 15:8 BANK_SEL)\n", shot, larb[i].name,
              r[0x380 / 4], r[0x384 / 4], r[0x388 / 4], r[0x38c / 4], r[0x390 / 4], r[0x394 / 4], r[0x398 / 4], r[0x39c / 4]);
    }
    static const struct {const char *name; uint64_t base, bank1;} mmu[2] = {{"disp-iommu", 0x1e802000ULL, 0x1e803000ULL}, {"mdp-iommu", 0x1e810000ULL, 0x1e811000ULL}};
    for (unsigned i = 0; i < 2; i++) {
        IOLog("K-m4u: shot %u reading %s @%#llx\n", shot, mmu[i].name, mmu[i].base);
        volatile uint32_t *r = hakios_m4u_map(mmu[i].base);
        if (!r) {IOLog("K-m4u: shot %u %s map failed\n", shot, mmu[i].name); continue;}
        IOLog("K-m4u: shot %u %s PT_BASE %08x +020 %08x +02c %08x MISC(+048) %08x DCM(+050) %08x +054 %08x CTRL(+110) %08x IVRP(+114) %08x +118 %08x\n", shot, mmu[i].name,
              r[0x000 / 4], r[0x020 / 4], r[0x02c / 4], r[0x048 / 4], r[0x050 / 4], r[0x054 / 4], r[0x110 / 4], r[0x114 / 4], r[0x118 / 4]);
        const uint32_t i120 = r[0x120 / 4], i124 = r[0x124 / 4], f134 = r[0x134 / 4], f13c = r[0x13c / 4], f140 = r[0x140 / 4], f150 = r[0x150 / 4];
        IOLog("K-m4u: shot %u reading %s bank1 @%#llx\n", shot, mmu[i].name, mmu[i].bank1);
        volatile uint32_t *b1 = hakios_m4u_map(mmu[i].bank1);
        IOLog("K-m4u: shot %u %s INT(+120) %08x INT(+124) %08x FAULT_ST1(+134) %08x fault VA(+13c) %08x PA(+140) %08x ID(+150) %08x | bank1 PT_BASE %08x INT(+120) %08x\n",
              shot, mmu[i].name, i120, i124, f134, f13c, f140, f150, b1 ? b1[0] : 0xdeadbeef, b1 ? b1[0x120 / 4] : 0xdeadbeef);
    }
    static const struct {const char *name; uint64_t base;} smi[2] = {{"smi-common-disp", 0x1e801000ULL}, {"smi-common-mdp", 0x1e80f000ULL}};
    for (unsigned i = 0; i < 2; i++) {
        IOLog("K-m4u: shot %u reading %s @%#llx\n", shot, smi[i].name, smi[i].base);
        volatile uint32_t *r = hakios_m4u_map(smi[i].base);
        if (!r) {IOLog("K-m4u: shot %u %s map failed\n", shot, smi[i].name); continue;}
        IOLog("K-m4u: shot %u %s +100 %08x +220 %08x +300 %08x +304 %08x +308 %08x +30c %08x\n", shot, smi[i].name,
              r[0x100 / 4], r[0x220 / 4], r[0x300 / 4], r[0x304 / 4], r[0x308 / 4], r[0x30c / 4]);
    }
    IOLog("K-m4u: shot %u done\n", shot);
}

// v39: one line per fb shot (from Tb375fcTouchDiag.cpp dispLine), next to K-disp.
void hakios_disp_pacing_line(unsigned shot) {
    const HkGap *g[3] = {&hkGapSwap, &hkGapCopy, &hkGapTick};
    const char *name[3] = {"swap", "copy", "tick"};
    for (unsigned i = 0; i < 3; i++) {
        const HkGap &x = *g[i];
        IOLog("K-disp2: shot %u %s gaps n %llu mean %llu us max %llu us [<20 %llu <40 %llu <70 %llu <150 %llu <1000 %llu >=1000 ms %llu]\n",
              shot, name[i], x.n, x.n ? x.sum / x.n : 0, x.max, x.b[0], x.b[1], x.b[2], x.b[3], x.b[4], x.b[5]);
    }
    IOLog("K-disp2: shot %u vsync %u Hz events arm %llu tick %llu idle %llu late %llu start %llu attr %llu\n", shot, vsyncHz, vsyncEvents[0],
          vsyncEvents[1], vsyncEvents[2], vsyncEvents[3], vsyncEvents[4], vsyncEvents[5]);
    // v41: one consistent copy of the generation statistics (taken under hkGenLock, printed after it).
    uint32_t genNext;
    uint64_t cancelled, dropped, failed, revalidated, unknown, stale;
    HkWait waits[5];
    {
        const boolean_t ie = hkGenLock();
        genNext = hkGenNext;
        cancelled = hkSwapCancelled; dropped = hkSwapDropped; failed = hkSwapFailed;
        revalidated = hkSwapRevalidated; unknown = hkSwapUnknown; stale = hkSwapStale;
        for (unsigned i = 0; i < 5; i++) waits[i] = hkWait[i];
        hkGenUnlock(ie);
    }
    IOLog("K-disp2: shot %u generations %u: cancelled %llu dropped %llu failed-attempts %llu revalidated %llu offer-unknown %llu stale-ends %llu "
          "stale-gpu %u\n", shot, genNext, cancelled, dropped, failed, revalidated, unknown, stale,
          __atomic_load_n(&hakios_gpu_stale_completions, __ATOMIC_RELAXED));   // v42: relaxed atomic (reviewer v41 item 2)
    // v42: the fast copy (gopfb-fastcopy=1). Plain reads of counters written by the display work loop only; [3] (helpers) is atomic.
    {
        const uint64_t n = hakios_fastcopy[0];
        IOLog("K-fc: shot %u map %llu par/owner %016llx taken %llu (1 ok, 2 handover failure, 3 held; waited %llu ms) frames %llu bands %llu helpers %llu copy mean %llu max %llu "
              "last %llu us, helper wait mean %llu us, changed %llu/%llu samples, scalar-path %llu, late helpers %llu, retire released %llu\n",
              shot, hakios_fastcopy[1], hakios_fastcopy[2], hakios_fastcopy[14], hakios_fastcopy[15], n, hakios_fastcopy[8],
              __atomic_load_n(&hakios_fastcopy[3], __ATOMIC_RELAXED),
              n ? hkTicksToUs(hakios_fastcopy[5] / n) : 0, hkTicksToUs(hakios_fastcopy[6]), hkTicksToUs(hakios_fastcopy[11]),
              n ? hkTicksToUs(hakios_fastcopy[7] / n) : 0, hakios_fastcopy[4], hakios_fastcopy[10], hakios_fastcopy[9],
              hakios_fastcopy[12], hakios_fastcopy[13]);
    }
    // v47: the CPU copy's source clean+invalidate on its own (the copy loop is K-disp's "copies mean") and the source's attribute.
    {
        const uint64_t n = hakios_fcx[1], par = hakios_fcx[3];
        IOLog("K-fc2: shot %u source flush mean %llu max %llu us (frames %llu) source PAR %016llx (F %llu attr %02llx)\n", shot,
              n ? hkTicksToUs(hakios_fcx[0] / n) : 0, hkTicksToUs(hakios_fcx[2]), n, par, par & 1, par >> 56);
    }
    hakios_scan_report(shot);   // v49
    hakios_m4u_report(shot);   // v50
    hakios_flip_line(shot);   // v52
    // v44: virtual-timer interrupts per core (ArmCpu: total / < 100 us after the previous / ENABLE clear / IMASK set / ISTATUS clear /
    // deadline already due on exit) and the kernel's waits ended by their timer, of which clock_delay_until (IODelay/IOSleep). One core per line.
    for (unsigned c = 0; c < 8; c++) {
        IOLog("K-tmr: shot %u c%u irq %u fast %u disabled %u masked %u spurious %u past %u | timer-ended waits %u delay %u\n", shot, c,
              armcpu_core_timer[c], armcpu_tmr_fast[c], armcpu_tmr_disabled[c], armcpu_tmr_masked[c], armcpu_tmr_spurious[c],
              armcpu_tmr_past[c], hakios_texp_count[c], hakios_texp_delay[c]);
    }
    static const char *const pathName[5] = {"direct", "gpu", "cpu", "blank", "retry"};
    for (unsigned i = 0; i < 5; i++) {
        const HkWait &w = waits[i];
        if (!w.n) continue;
        IOLog("K-disp2: shot %u %s swaps %llu: submit->offer mean %llu max %llu us, offer->copy-end mean %llu max %llu us\n", shot, pathName[i],
              w.n, w.offer / w.n, w.offerMax, w.copy / w.n, w.copyMax);
    }
    // K-dtr: once, at the first shot after the window (10 s or 768 events) closed; published slots only, in time order.
    const uint64_t arm = hkDtrArm;
    if (!arm || hkDtrDumped) return;
    const uint32_t cap = sizeof hkDtr / sizeof hkDtr[0];
    uint32_t n = __atomic_load_n(&hkDtrN, __ATOMIC_RELAXED);
    if (n < cap && hkTicksToUs(hkTicks() - arm) < 10000000ULL) return;
    if (n > cap) n = cap;
    hkDtrDumped = 1;
    uint32_t m = 0, unpublished = 0;
    for (uint32_t i = 0; i < n; i++) {
        if (!__atomic_load_n(&hkDtr[i].ready, __ATOMIC_ACQUIRE)) { unpublished++; continue; }
        uint32_t j = m++;   // insertion sort by stamp (at most 768 entries, once)
        while (j && hkDtr[hkDtrOrder[j - 1]].t > hkDtr[i].t) { hkDtrOrder[j] = hkDtrOrder[j - 1]; j--; }
        hkDtrOrder[j] = (uint16_t)i;
    }
    // Header in short lines (the console keeps at most 255 bytes per line).
    IOLog("K-dtr: unlock window from swipe 0: %u events in time order, %u unpublished skipped; +us since the previous event\n", m, unpublished);
    IOLog("K-dtr: T vsync timer entry/us to after notify; A|R validateSwap entry#gen/us to verdict (before A: client or family time)\n");
    IOLog("K-dtr: Q transfer start#gen; D|G|P|B|Y offer direct/GPU/CPU/blank/CPU retry#gen; C end#gen; F failed#gen/1 attempt 2 lost; X cancel\n");
    const unsigned limit = 240;   // bytes of one line before its newline
    char line[256], ev[48];
    uint32_t prev = 0;
    unsigned at = 0;
    for (uint32_t k = 0; k < m; k++) {
        const HkDtr &e = hkDtr[hkDtrOrder[k]];
        const unsigned dt = e.t - prev;
        prev = e.t;
        int len;
        if (e.type == 'T') len = snprintf(ev, sizeof ev, " T%u/%u", dt, e.aux);
        else if (e.type == 'A' || e.type == 'R' || e.type == 'F') len = snprintf(ev, sizeof ev, " %c%u#%u/%u", e.type, dt, e.gen, e.aux);
        else if (e.type == 'X') len = snprintf(ev, sizeof ev, " X%u", dt);
        else len = snprintf(ev, sizeof ev, " %c%u#%u", e.type ? e.type : '?', dt, e.gen);
        if (len < 0) len = 0;
        if ((unsigned)len >= sizeof ev) len = sizeof ev - 1;
        if (at && at + (unsigned)len + 1 > limit) { IOLog("%s\n", line); at = 0; }
        if (!at) at = (unsigned)snprintf(line, sizeof line, "K-dtr: %u", k);
        memcpy(line + at, ev, (size_t)len + 1);   // fits: at + len + 1 <= limit < sizeof line
        at += (unsigned)len;
    }
    if (at) IOLog("%s\n", line);
}

__attribute__((noinline)) void native_legacy_transfer_observed(IOReturn status, const void *request, uint64_t bytes) {
    native_legacy_transfer_calls = native_legacy_transfer_calls + 1;
    {   // v40: ends the CPU copy / blank fill in progress (a failure after its offer closes the attempt; kickOnce retries)
        const boolean_t ie = hkGenLock();
        const uint32_t gen = hkCurGen;
        hkCurGen = 0;
        hkGenUnlock(ie);
        if (gen) native_legacy_swap_end(gen, status == kIOReturnSuccess ? 0 : 1);
    }
    native_legacy_transfer_status = status;
    native_legacy_transfer_request = (uintptr_t)request;
    native_legacy_transfer_bytes = bytes;
    if (status != kIOReturnSuccess && boot_progress_stage) {
        char message[120];
        snprintf(message, sizeof(message), "DISPLAY COPY FAILED status=%08x prepare=%u tries=%u",
                 (unsigned)status, native_legacy_prepare_reason, native_legacy_prepare_attempts);
        boot_progress_stage(message);
    }
}

// v40: forwards the caller's format and returns the presenter's sequence of the accepted offer (0 = refused or no presenter).
uint64_t native_legacy_gpu_offer(void *display, IOMemoryDescriptor *memory, uint64_t stride, uint32_t width, uint32_t height, uint32_t format) {
    return gpuHandoffPresenter ? native_gop_gpu_offer(gpuHandoffPresenter, display, memory, stride, width, height, format) : 0;
}

void native_legacy_gpu_fallback_observed(int status) {
    native_legacy_gpu_last_status = (uint32_t)status;
    native_legacy_gpu_fallbacks = native_legacy_gpu_fallbacks + 1;
}

__attribute__((noinline)) void native_legacy_retirement_observed(IOService *display) {
    const unsigned char *bytes = reinterpret_cast<const unsigned char *>(display);
    uint64_t current = 0, pending = 0;
    uint32_t completed = 0, presented = 0, frames = 0;
    memcpy(&current, bytes + 5472, 8);
    memcpy(&pending, bytes + 5480, 8);
    memcpy(&completed, bytes + 5820, 4);
    memcpy(&presented, bytes + 5824, 4);
    memcpy(&frames, bytes + 252, 4);
    native_legacy_retired_current = current;
    native_legacy_retired_pending = pending;
    native_legacy_retired_generation = completed;
    native_legacy_presented_generation = presented;
    native_legacy_retired_frames = frames;
    native_legacy_retirement_calls = native_legacy_retirement_calls + 1;
}

void native_legacy_registration_observed(IOService *display) {
    native_legacy_registration_calls = native_legacy_registration_calls + 1;
    OSSerialize *xml = OSSerialize::withCapacity(2048);
    if (xml && display->serializeProperties(xml)) {
        unsigned size = xml->getLength();
        if (size >= sizeof(native_legacy_properties)) size = sizeof(native_legacy_properties) - 1;
        memcpy(native_legacy_properties, xml->text(), size);
        native_legacy_properties[size] = 0;
        native_legacy_properties_length = size;
    }
    OSSafeReleaseNULL(xml);
}

void native_legacy_client_enter(task_t task, uint32_t type) {
    native_legacy_client_calls = native_legacy_client_calls + 1;
    native_legacy_client_task = (uintptr_t)task;
    native_legacy_client_type = type;
    native_legacy_client_pid = task ? proc_pid((proc_t)get_bsdtask_info(task)) : 0;
}

enum { kSeenClients = 8, kSelectors = 96, kRegEvents = 8, kVtableSlots = 256 };
struct ClientStat {
    uintptr_t object;
    int pid;
    uint32_t calls, fails;
    uint32_t selector_calls[kSelectors], selector_fails[kSelectors], selector_status[kSelectors];
    unsigned regs;
    struct { uint32_t type; uint64_t port; uint32_t ref, status; } reg[kRegEvents];
    uintptr_t original_external, original_register;
};
static ClientStat seenClients[kSeenClients];
static unsigned seenClientCount;

typedef IOReturn (*ExternalFn)(IOUserClient *, uint32_t, IOExternalMethodArguments *, IOExternalMethodDispatch *, OSObject *, void *);
typedef IOReturn (*RegisterFn)(IOUserClient *, mach_port_t, UInt32, UInt32);

static ClientStat *statFor(IOUserClient *client) {
    for (unsigned i = 0; i < seenClientCount; ++i) {
        if (seenClients[i].object == (uintptr_t)client) return &seenClients[i];
    }
    return nullptr;
}

static IOReturn wrappedExternal(IOUserClient *client, uint32_t selector, IOExternalMethodArguments *args, IOExternalMethodDispatch *dispatch, OSObject *target, void *ref) {
    ClientStat *stat = statFor(client);
    IOReturn status = stat ? reinterpret_cast<ExternalFn>(stat->original_external)(client, selector, args, dispatch, target, ref) : kIOReturnNotAttached;
    if (stat) {
        ++stat->calls;
        if (status) ++stat->fails;
        if (selector < kSelectors) {
            ++stat->selector_calls[selector];
            if (status) ++stat->selector_fails[selector];
            stat->selector_status[selector] = (uint32_t)status;
        }
    }
    return status;
}

static IOReturn wrappedRegister(IOUserClient *client, mach_port_t port, UInt32 type, UInt32 refCon) {
    ClientStat *stat = statFor(client);
    IOReturn status = stat ? reinterpret_cast<RegisterFn>(stat->original_register)(client, port, type, refCon) : kIOReturnNotAttached;
    if (stat && stat->regs < kRegEvents) {
        auto &e = stat->reg[stat->regs++];
        e.type = type;
        e.port = (uint64_t)(uintptr_t)port;
        e.ref = refCon;
        e.status = (uint32_t)status;
    }
    return status;
}

static void interpose(IOUserClient *client, int pid) {
    if (seenClientCount >= kSeenClients) return;
    ClientStat &stat = seenClients[seenClientCount];
    memset(&stat, 0, sizeof(stat));
    uintptr_t *vtable = *reinterpret_cast<uintptr_t **>(client);
    uintptr_t *copy = static_cast<uintptr_t *>(IOMalloc(kVtableSlots * sizeof(uintptr_t)));
    if (!copy) return;
    memcpy(copy, vtable, kVtableSlots * sizeof(uintptr_t));
    stat.object = (uintptr_t)client;
    stat.pid = pid;
    stat.original_external = copy[168];
    stat.original_register = copy[175];
    copy[168] = (uintptr_t)&wrappedExternal;
    copy[175] = (uintptr_t)&wrappedRegister;
    ++seenClientCount;
    *reinterpret_cast<uintptr_t **>(client) = copy;
}

void native_legacy_client_observed(IOReturn status, IOUserClient *client) {
    if (client && !status) interpose(client, native_legacy_client_pid);
    native_legacy_client_status = status;
    native_legacy_client_object = (uintptr_t)client;
    if (client) strlcpy(native_legacy_client_class, client->getMetaClass()->getClassName(), sizeof(native_legacy_client_class));
    native_legacy_client_checkpoint();
}

__attribute__((noinline)) bool native_legacy_gop_mapping_observed(IOService *object, IOMemoryMap *mapping, uint32_t width, uint32_t height) {
    if ((uintptr_t)object != native_legacy_object) panic("NativeLegacyDisplay: wrong mapping owner");
    native_legacy_gop_map = (uintptr_t)mapping;
    native_legacy_gop_virtual = mapping->getVirtualAddress();
    native_legacy_gop_physical = mapping->getPhysicalAddress();
    native_legacy_gop_bytes = mapping->getLength();
    native_legacy_gop_width = width;
    native_legacy_gop_height = height;
    if (boot_progress_pulse_anchor && !diagnosticAnchorMapping) {
        PE_Video anchorVideo = {};
        if (!PE_current_console(&anchorVideo) && anchorVideo.v_depth == 32 &&
            anchorVideo.v_rowBytes <= 65536 && anchorVideo.v_width == width &&
            anchorVideo.v_height == height && anchorVideo.v_baseAddr == mapping->getPhysicalAddress() &&
            !anchorVideo.v_rotate) {
            mapping->retain();
            if (boot_progress_pulse_anchor(mapping->getVirtualAddress(), mapping->getLength(), width, height,
                                           (unsigned)anchorVideo.v_rowBytes)) {
                diagnosticAnchorMapping = mapping;
            } else {
                mapping->release();
            }
        }
    }
    native_legacy_gop_mapping_checkpoint();
    unsigned enabled = 0;
    PE_parse_boot_argn("offline-legacy-unit-scale", &enabled, sizeof(enabled));
    if (!enabled) return true;
    native_legacy_unit_scale_calls = native_legacy_unit_scale_calls + 1;
    native_legacy_unit_scale_status = 1;
    unsigned phase = 0;
    PE_parse_boot_argn("offline-legacy-phase", &phase, sizeof(phase));
    PE_Video video = {};
    if (enabled < 1 || enabled > 3 || phase != 4 || unitScaleChosen || PE_current_console(&video) ||
        video.v_width != width || video.v_height != height || video.v_rotate ||
        mapping->getPhysicalAddress() != video.v_baseAddr) return false;

    unitScaleChosen = IORegistryEntry::fromPath("/chosen", gIODTPlane);
    if (!unitScaleChosen || !publishOrMatchWord(unitScaleChosen, "display-scale", enabled, unitScaleAdded) ||
        !publishOrMatchWord(unitScaleChosen, "display-rotation", video.v_rotate, unitRotationAdded)) {
        finishUnitScalePolicy(false);
        return false;
    }
    OSData *scale = OSDynamicCast(OSData, unitScaleChosen->getProperty("display-scale"));
    OSData *rotation = OSDynamicCast(OSData, unitScaleChosen->getProperty("display-rotation"));
    uint32_t actualScale = 0, actualRotation = 0;
    if (!scale || !rotation || scale->getLength() != 4 || rotation->getLength() != 4) {
        finishUnitScalePolicy(false);
        return false;
    }
    memcpy(&actualScale, scale->getBytesNoCopy(), 4);
    memcpy(&actualRotation, rotation->getBytesNoCopy(), 4);
    native_legacy_chosen_scale = actualScale;
    native_legacy_chosen_rotation = actualRotation;
    native_legacy_unit_scale_status = (actualScale == enabled && actualRotation == video.v_rotate) ? 0 : 2;
    if (native_legacy_unit_scale_status) {
        finishUnitScalePolicy(false);
        return false;
    }
    return true;
}

__attribute__((noreturn, noinline)) void native_legacy_backend_guard(unsigned slot, void *object, void *caller) {
    native_legacy_guard_slot = slot;
    native_legacy_guard_object = (uintptr_t)object;
    native_legacy_guard_caller = (uintptr_t)caller;
    panic("NativeLegacyDisplay: leaf=%u caller=%llx stage=%u PM=%u swap=%u/%u copy=%08x bytes=%llu retire=%u handoff=%u/%u",
          slot, (uint64_t)(uintptr_t)caller, native_legacy_stage, native_legacy_pm_stage,
          native_legacy_swap_validation_result, native_legacy_swap_validation_reason,
          (unsigned)native_legacy_transfer_status, native_legacy_transfer_bytes, native_legacy_retirement_calls,
          native_legacy_prepare_reason, native_legacy_prepare_attempts);
}

void native_legacy_display_probe(void) {
    if (native_legacy_stage) return;
    unsigned reg = 0;
    PE_parse_boot_argn("offline-legacy-register", &reg, sizeof(reg));
    if (reg != 1) return;

    native_legacy_stage = 1;
    void *handle = OSMetaClass::preModLoad(g_kernel_kmod_info.name);
    if (!handle) {
        native_legacy_display_checkpoint();
        return;
    }
    native_legacy_display_static_init();
    native_gop_presenter_static_init();
    native_legacy_meta_status = OSMetaClass::postModLoad(handle);
    if (native_legacy_meta_status) {
        native_legacy_display_checkpoint();
        return;
    }

    PE_Video video = {};
    native_legacy_stage = 2;
    if (PE_current_console(&video) || !video.v_baseAddr || !video.v_width || !video.v_height ||
        video.v_depth != 32 || video.v_rotate || video.v_width > 16384 || video.v_height > 16384 ||
        video.v_rowBytes < video.v_width * 4 || video.v_rowBytes > UINT64_MAX / video.v_height) {
        native_legacy_display_checkpoint();
        return;
    }

    IOService *display = native_legacy_display_allocate();
    native_legacy_object = (uintptr_t)display;
    if (!display) {
        native_legacy_display_checkpoint();
        return;
    }

    native_legacy_object_size = display->getMetaClass()->getClassSize();
    native_legacy_parent_match = (display->metaCast("IOMobileFramebufferLegacy") &&
                                  display->metaCast("IOMobileFramebuffer") &&
                                  display->metaCast("IOService"));
    native_legacy_stage = 3;
    native_legacy_init_result = display->init();
    unsigned phase = 1;
    PE_parse_boot_argn("offline-legacy-phase", &phase, sizeof(phase));
    if (native_legacy_init_result && (phase == 2 || phase == 3 || phase == 4)) {
        pendingLegacyDisplay = display;
        return;
    }
    native_legacy_stage = 7;
    display->release();
    native_legacy_released = 1;
    native_legacy_stage = 8;
    native_legacy_display_checkpoint();
}

// The AppleKeyStore stand-in (package/KeyStoreProbe.cpp, offline-key-events=1 with sheng-aks=1): with persistent Data
// SpringBoard does not finish booting without an AppleKeyStore to answer its state queries.
extern "C" void native_keystore_probe(void);
extern "C" void tb375fc_battery_probe(void);   // HakiOS v22: Tb375fcBattery.cpp (sheng's BatteryProbe call, LegacyDisplayProbe.cpp:636)
extern "C" void tb375fc_backlight_probe(void);   // backlight branch: Tb375fcBacklight.cpp (hakios-backlight=1|2)
extern "C" void tb375fc_touch_probe(void);
extern "C" void tb375fc_basics_probe(void);
extern "C" void mt6897_connsys_probe(void);   // HakiOS v107: Mt6897ConnsysProbe.cpp (hcs=<mask>)   // HakiOS v104: Tb375fcBasicsDiag.cpp (hbd=<mask>, read-only)
extern "C" void mt6897_gpu_power_probe(void);   // HakiOS v24: Mt6897GpuPower.cpp (hgpu=1)
extern "C" void mali_start(void);               // HakiOS v26: Ken-u/Mali 7167b67 + patch 1 (mali=N)
extern "C" void sirius_hid_touch_start(void);    // HakiOS v23u: SiriusHidProbe.cpp (sirius ac0c900; hakios-touch=3)     // HakiOS v23t: Tb375fcTouchDiag.cpp (hakios-touch=1; read-only touch stage 0+1)
void native_legacy_display_late_probe(void) {
    native_keystore_probe();
    tb375fc_battery_probe();
    tb375fc_backlight_probe();
    mt6897_gpu_power_probe();
    mali_start();
    tb375fc_touch_probe();
    sirius_hid_touch_start();
    tb375fc_basics_probe();
    mt6897_connsys_probe();
    IOService *display = pendingLegacyDisplay;
    if (!display) return;
    pendingLegacyDisplay = nullptr;

    native_legacy_surface_status = OSKextLoadKextWithIdentifier("com.apple.iokit.IOSurface");
    OSDictionary *matching = IOService::nameMatching("IOCoreSurfaceRoot");
    IOService *surface = matching ? IOService::waitForMatchingService(matching, 5000000000ULL) : nullptr;
    native_legacy_surface_found = surface != nullptr;
    OSSafeReleaseNULL(surface);
    OSSafeReleaseNULL(matching);

    PE_Video video = {};
    if (!native_legacy_surface_status && native_legacy_surface_found && !PE_current_console(&video) &&
        video.v_baseAddr && video.v_width && video.v_height && video.v_depth == 32 &&
        !video.v_rotate && video.v_width <= 16384 && video.v_height <= 16384 &&
        video.v_rowBytes >= video.v_width * 4 && video.v_rowBytes <= UINT64_MAX / video.v_height) {
        native_legacy_video_base = video.v_baseAddr;
        native_legacy_video_bytes = video.v_rowBytes * video.v_height;
        native_legacy_stage = 4;
        IOPlatformDevice *nub = new IOPlatformDevice;
        native_legacy_nub = (uintptr_t)nub;
        bool nubAttached = false, nubStarted = false, attached = false, started = false;
        IORegistryEntry *displayTreeParent = nullptr;
        bool dtAttached = false;
        IOService *parent = IOService::getResourceService();
        IODeviceMemory *memory = IODeviceMemory::withRange(video.v_baseAddr, video.v_rowBytes * video.v_height);
        OSArray *ranges = OSArray::withCapacity(1);
        if (nub && memory && ranges && parent && nub->init()) {
            ranges->setObject(memory);
            nub->setDeviceMemory(ranges);
            nub->setName("NativeGOPFramebuffer");
            nubAttached = nub->attach(parent);
            if (nubAttached) nubStarted = nub->start(parent);
            if (nubStarted) {
                unsigned phase = 0;
                PE_parse_boot_argn("offline-legacy-phase", &phase, sizeof(phase));
                if (phase == 4) {
                    displayTreeParent = IORegistryEntry::fromPath("/arm-io", gIODTPlane);
                    const char type[] = "display-subsystem";
                    OSData *data = OSData::withBytes(type, sizeof(type));
                    if (displayTreeParent && data && nub->setProperty("device_type", data)) {
                        nub->setName("gop-display", gIODTPlane);
                        dtAttached = nub->attachToParent(displayTreeParent, gIODTPlane);
                    }
                    OSSafeReleaseNULL(data);
                    native_legacy_dt_attached = dtAttached;
                }
                if (phase == 3) {
                    IOService *presenter = native_gop_presenter_create();
                    bool presenterAttached = false;
                    if (presenter && presenter->init() && (presenterAttached = presenter->attach(nub)) && presenter->start(nub)) {
                        activeGOPPresenter = presenter;
                        activeGOPNub = nub;
                        nub = nullptr;
                        nubAttached = false;
                        nubStarted = false;
                    } else {
                        if (presenterAttached) presenter->detach(nub);
                        OSSafeReleaseNULL(presenter);
                    }
                } else {
                    SInt32 score = 0;
                    native_legacy_probe_match = (phase != 4 || dtAttached) && display->probe(nub, &score) == display;
                    if (native_legacy_probe_match) attached = display->attach(nub);
                    if (attached) {
                        native_legacy_stage = 5;
                        started = display->start(nub);
                        native_legacy_start_result = started;
                    }
                    if (started && phase == 4) {
                        {unsigned hkGpu = 0; PE_parse_boot_argn("sheng-fb-gpu", &hkGpu, sizeof hkGpu); if (hkGpu == 1) hakiosAttachGpuPresenter(video, parent);}   // v51
                        hakios_perf_start();   // v53
                        activeLegacyDisplay = display;
                        activeGOPNub = nub;
                        native_legacy_stage = 10;
                        IOLog("TB375FC DISPLAY: GOP display registered (%ux%u at 0x%llx, rowBytes %u)\n",
                              (unsigned)video.v_width, (unsigned)video.v_height,
                              (unsigned long long)video.v_baseAddr, (unsigned)video.v_rowBytes);
                        finishUnitScalePolicy(true);
                        OSSafeReleaseNULL(displayTreeParent);
                        native_legacy_display_checkpoint();
                        return;
                    }
                }
            }
        }
        native_legacy_stage = 6;
        finishUnitScalePolicy(false);
        if (started) display->stop(nub);
        if (attached) display->detach(nub);
        if (dtAttached) nub->detachFromParent(displayTreeParent, gIODTPlane);
        if (nubStarted) nub->stop(parent);
        if (nubAttached) nub->detach(parent);
        OSSafeReleaseNULL(ranges);
        OSSafeReleaseNULL(memory);
        OSSafeReleaseNULL(nub);
        OSSafeReleaseNULL(displayTreeParent);
    }
    native_legacy_stage = 7;
    display->release();
    native_legacy_released = 1;
    native_legacy_stage = 8;
    native_legacy_display_checkpoint();
}
}
