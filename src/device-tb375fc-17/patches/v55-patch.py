#!/usr/bin/env python3
r'''HakiOS v55 on top of v54b (e15b547): a read-only CPU temperature (LVTS MCU domain) with a guard.
- hkTempThread (started with the other K-perf threads): reads the four LVTS efuse cells (efuse 0x11e80000: 0x310/0x38, 0x2d4/0x28, 0x364/4, 0x2fc/0x10
  = the 116-byte calibration blob in the order buntOS and the vendor DT use) and the 16 CPU/DSU sensors of the firmware-managed MCU LVTS (0x10316000,
  controllers +0x000/+0x100/+0x200/+0x300, MSR0..3 at +0x90; buntOS-TB375FC patch 0078: T = (coeff << 14) / raw + golden*500 - coeff, coeff = slope -
  scale + scale*count/nominal, golden/slope/scale/nominal from the calibration word 0 and its high-temperature flag). Reads only.
- the same sanity checks as buntOS refuse a bad calibration or a controller that is not measuring (clock off, PROTCTL offset, sensor off in MONCTL0), and a
  runtime self-check (all 16 readings 20..55 C and within 12 K of each other, as the tablet comes straight from Android) must pass before the prime
  domain may be requested ("validated").
- K-temp line every 10 s until the STOP. Guard: validated and any sensor >= 85 C (or 3 unusable reads in a row after it was validated) -> hkPerfRestore():
  the gate closes and every requested domain goes back to its boot row.
- domains 0 and 1 are requested as before (v54b ran clean without a guard); domain 2 (hperf bit 2) only when the guard is validated.
- ring markers before the efuse mapping and before the LVTS mapping.
Usage: v55-patch.py <device repo>'''
import sys
root = sys.argv[1]
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()


def rep(a, b):
    global s
    assert s.count(a) == 1, a[:90]
    s = s.replace(a, b)


rep('static bool hkMarked[3];\n', 'static bool hkMarked[3];\nstatic bool hkTempValid, hkTempChecked;   // v55: the LVTS decode passed its checks / the check has been made\n')

rep('''        bool ok = false;
        if (hkLock) {''', '''        if (i == 2 && !__atomic_load_n(&hkTempValid, __ATOMIC_ACQUIRE)) {IOLog("K-perf: %s dom2: NOT requested: no validated thermal guard\\n", tag); continue;}
        bool ok = false;
        if (hkLock) {''')

temp_code = r'''// ---- HakiOS v55: LVTS (MCU domain) temperature, read only (buntOS-TB375FC patch 0078; see patches/v55-patch.py) ----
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
    IOLog("K-temp: marker: about to map the efuse page 0x11e80000 (LVTS calibration cells)\n");
    volatile uint32_t *ef = (volatile uint32_t *)ml_io_map((vm_offset_t)0x11e80000, 0x1000);
    if (!ef) {IOLog("K-temp: ml_io_map of the efuse failed: no thermal guard\n"); __atomic_store_n(&hkTempChecked, true, __ATOMIC_RELEASE); return;}
    static const uint16_t cellOff[4] = {0x310, 0x2d4, 0x364, 0x2fc}, cellLen[4] = {0x38, 0x28, 0x04, 0x10};
    uint8_t cal[116];
    unsigned at = 0;
    for (unsigned c = 0; c < 4; c++) {
        IOLog("K-temp: marker: about to read efuse cell %u @%#x (%u bytes)\n", c, cellOff[c], cellLen[c]);
        for (unsigned w = 0; w < cellLen[c] / 4u; w++) {
            const uint32_t v = ef[(cellOff[c] + 4 * w) / 4];
            cal[at++] = (uint8_t)v; cal[at++] = (uint8_t)(v >> 8); cal[at++] = (uint8_t)(v >> 16); cal[at++] = (uint8_t)(v >> 24);
        }
    }
    bool ht = false;
    const int rc = hkLvtsCalib(cal, hkCoeff, &hkGoldenMc, &ht);
    if (rc) {
        IOLog("K-temp: the calibration is not usable (rc %d, word0 %02x%02x%02x%02x): no thermal guard\n", rc, cal[3], cal[2], cal[1], cal[0]);
        __atomic_store_n(&hkTempChecked, true, __ATOMIC_RELEASE);
        return;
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
                valid = false;   // the gate is closed for good; keep logging
            }
        }
        if (stop && now + 10 >= stop) break;
        IOSleep(10000);
    }
}
'''
rep('static void hkPerfThread(void *, int) {', temp_code + 'static void hkPerfThread(void *, int) {')

# the old "not available" line goes; the request waits for the check
a = s.index('    IOLog("K-perf: thermal guard: not available in this build')
b = s.index('\\n");\n', a) + len('\\n");\n')
s = s[:a] + s[b:]
rep('        hkPerfDomains("request", perf, true);', '        for (unsigned w = 0; w < 150 && !__atomic_load_n(&hkTempChecked, __ATOMIC_ACQUIRE); w++) IOSleep(100);   // v55: the thermal check first\n        hkPerfDomains("request", perf, true);')
rep('''    th = nullptr;
    if (hk_kernel_thread_start(hkPerfThread, nullptr, &th) == 0)''', '''    th = nullptr;
    if (hk_kernel_thread_start(hkTempThread, nullptr, &th) == 0) hk_thread_deallocate(th);
    else {IOLog("K-temp: kernel_thread_start failed: no thermal guard\\n"); __atomic_store_n(&hkTempChecked, true, __ATOMIC_RELEASE);}
    th = nullptr;
    if (hk_kernel_thread_start(hkPerfThread, nullptr, &th) == 0)''')
open(p, 'w').write(s)

t = open(root + '/scripts/v54b-menu.sh').read()
a = "(hperf=3: A510 and A715 domains at ~75 % of their maximum; prime with hperf=7)"
assert t.count(a) == 1
t = t.replace(a, "(hperf=3: A510 and A715 at ~75 %; K-temp read-only LVTS temperature, guard 85 C; prime with hperf=7 only when the guard validates)")
t = t.replace("'HakiOS v54b ", "'HakiOS v55 ")
t = t.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v55: v54b menu, m8g title only (hperf=3: the decode is logged, not yet validated against the device).\n', 1)
open(root + '/scripts/v55-menu.sh', 'w').write(t)
# v55p: the same menu with the default hperf=7
assert t.count("' hperf=3'") == 1
t2 = t.replace("' hperf=3'", "' hperf=7'").replace('(hperf=3: A510 and A715 at ~75 %;', '(hperf=7: A510, A715 and the prime core at ~75 %;')
t2 = t2.replace("'HakiOS v55 ", "'HakiOS v55p ")
t2 = t2.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v55p: the v55 menu with the DEFAULT m8g hperf=7 (prime at ~75 % only if the in-run LVTS check validates).\n', 1)
open(root + '/scripts/v55p-menu.sh', 'w').write(t2)
print('v55 patch applied')
