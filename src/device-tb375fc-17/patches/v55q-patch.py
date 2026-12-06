#!/usr/bin/env python3
r'''HakiOS v55q on top of v55 (9efd453), after v55p run 1 (calibration "not usable", word0 394c3955):
The page at 0x11e80000 is not the Android devinfo array: DT efuse@11e80000 (mediatek,devinfo) has no reg, Android's mtk-devinfo0 is LK's atag,devinfo copy.
The value XNU read at +0x310 (0x394c3955, the GPU sensors' calibration counts) is at +0x2e4 of the Android devinfo: the window is shifted by 0x2c
(window[o + 0x2c] = devinfo[o]). v55q dumps the window 0x2c0..0x3bf (read only, same page, a marker before each 0x40 bytes), then tries the shifts 0x2c and 0 and
takes the first one for which the calibration passes (golden temperature in range and all 16 sensor counts within a quarter of the nominal count: garbage does not
pass that). Nothing else changes: same guard, same prime rule (hperf=7 default).
Usage: v55q-patch.py <device repo>'''
import sys
root = sys.argv[1]
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()

a = s.index('    uint8_t cal[116];')
b = s.index('    IOLog("K-temp: calibration ok:')
new = r'''    uint8_t cal[116];
    bool ht = false;
    int rc = -100;
    static const uint16_t shifts[2] = {0x2c, 0x0};
    unsigned shiftUsed = 0xffff;
    for (unsigned k = 0; k < 2 && rc; k++) {
        unsigned at = 0;
        for (unsigned c = 0; c < 4; c++) {
            IOLog("K-temp: marker: about to read efuse cell %u @%#x (%u bytes, window shift %#x)\n", c, cellOff[c] + shifts[k], cellLen[c], shifts[k]);
            for (unsigned w = 0; w < cellLen[c] / 4u; w++) {
                const uint32_t v = ef[(cellOff[c] + shifts[k] + 4 * w) / 4];
                cal[at++] = (uint8_t)v; cal[at++] = (uint8_t)(v >> 8); cal[at++] = (uint8_t)(v >> 16); cal[at++] = (uint8_t)(v >> 24);
            }
        }
        rc = hkLvtsCalib(cal, hkCoeff, &hkGoldenMc, &ht);
        IOLog("K-temp: window shift %#x: word0 %02x%02x%02x%02x -> rc %d\n", shifts[k], cal[3], cal[2], cal[1], cal[0], rc);
        if (!rc) shiftUsed = shifts[k];
    }
    if (rc) {
            // v55q: only after both shifts failed: dump the window 0x2c0..0x3bf for the record (read only, same page)
        for (unsigned o = 0x2c0; o < 0x3c0; o += 0x40) {
            IOLog("K-temp: marker: about to read the efuse window %#x..%#x\n", o, o + 0x3f);
            uint32_t v[16];
            for (unsigned w = 0; w < 16; w++) v[w] = ef[(o + 4 * w) / 4];
            IOLog("K-temp: efuse window +%#x: %08x %08x %08x %08x %08x %08x %08x %08x %08x %08x %08x %08x %08x %08x %08x %08x\n", o, v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7],
                  v[8], v[9], v[10], v[11], v[12], v[13], v[14], v[15]);
        }
        IOLog("K-temp: the calibration is not usable with either shift: no thermal guard\n");
        __atomic_store_n(&hkTempChecked, true, __ATOMIC_RELEASE);
        return;
    }
    IOLog("K-temp: calibration found with the window shift %#x\n", shiftUsed);
'''
s = s[:a] + new + s[b:]
# the cell loop that read at the old offsets is gone with the slice; the per-cell arrays stay above it
assert s.count('static const uint16_t cellOff[4]') == 1
old_at = '    unsigned at = 0;\n    for (unsigned c = 0; c < 4; c++) {\n        IOLog("K-temp: marker: about to read efuse cell'
assert s.count(old_at) == 0
open(p, 'w').write(s)

t = open(root + '/scripts/v55p-menu.sh').read()
t = t.replace("'HakiOS v55p ", "'HakiOS v55q ")
t = t.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v55q: the v55p menu (DEFAULT m8g hperf=7), only the title.\n', 1)
open(root + '/scripts/v55q-menu.sh', 'w').write(t)
print('v55q patch applied')
