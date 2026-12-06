#!/usr/bin/env python3
r'''HakiOS v55r on top of v55q (ed61686), after v55q run 1: the MMIO page at 0x11e80000 only holds a compact copy of devinfo cells 2, 3 and 4 at +0x300..+0x338
(devinfo 0x2d4..0x2fb, 0x364, 0x2fc..0x30b); the golden word and the MCU/AP counts (cell 1, devinfo 0x310..0x347) are not there.
Route (a): read the whole devinfo the way Android gets it: LK's device tree is still at 0x47c80000 (our UEFI keeps it as a Reserved 4 MiB run, "LK DTB"; its
x0 is kept in the entry-argument HOB). hkTempThread maps it (read only), walks the flattened tree to /chosen and takes ONLY the property atag,devinfo
(1284 bytes: a 320 header word + the 1280-byte devinfo = Android's mtk-devinfo0), nothing else is read for content, logged or kept. The four LVTS cells are
taken from it at devinfo offsets 0x310, 0x2d4, 0x364, 0x2fc (+4 for the header). The old efuse-page route is gone except a cross-check: the 15 words at
+0x300 of the MMIO page (already read without trouble in v55q) must equal the devinfo words they copy (logged as n/15, not a gate).
Validation: a host test of hkFdtFindDevinfo + hkLvtsCalib on Android's /sys/firmware/fdt and mtk-devinfo0 (same property, same decode as the buntOS patch).
Usage: v55r-patch.py <device repo>'''
import sys
root = sys.argv[1]
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()

fdt_code = r'''// --- hk-fdt begin ---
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
'''
# the FDT helpers go next to the LVTS decode
anchor = '// --- hk-lvts-decode end ---\n'
assert s.count(anchor) == 1
s = s.replace(anchor, anchor + fdt_code)

a = s.index('    IOLog("K-temp: marker: about to map the efuse page')
b = s.index('    IOLog("K-temp: calibration ok:')
new = r'''    // v55r: LK's device tree at 0x47c80000 (kept by our UEFI as a Reserved run): only /chosen/atag,devinfo is taken from it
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
'''
s = s[:a] + new + s[b:]
open(p, 'w').write(s)

t = open(root + '/scripts/v55q-menu.sh').read()
t = t.replace("'HakiOS v55q ", "'HakiOS v55r ")
t = t.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v55r: the v55q menu (DEFAULT m8g hperf=7), only the title.\n', 1)
open(root + '/scripts/v55r-menu.sh', 'w').write(t)
print('v55r patch applied')
