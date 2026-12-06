#!/usr/bin/env python3
"""v23w host test: the 32-byte FIFO bus adapter of package/Tb375fcTouchDiag.cpp (bus_xfer) under the unmodified UniXNU
ShengNovatekTouch NvtProtocol.c, against a simulated NT36532 (page select FF hi lo, write offset|0x80 + data, read offset + dummy,
auto-incrementing addresses). Checks:
  - every transfer the adapter puts on the wire fits the 32-byte FIFO;
  - long writes and reads (any length, unaligned, across pages) land exactly where NvtProtocol meant them;
  - with the real firmware (optional 3rd argument; kept outside Git): nvt_fw_parse, then nvt_identify + nvt_download_firmware on
    the simulated chip end with the reset state reached, the ILM/DLM bytes in "SRAM" equal the image, and every write goes to a
    known SRAM partition or a known register (no other address: nothing flash-like).
Usage: nt36532_download_sim_test.py <Tb375fcTouchDiag.cpp> <dir with NvtProtocol.c/.h> [novatek_ts_fw_boe.bin]
"""
import re, subprocess, sys, tempfile
from pathlib import Path

src = Path(sys.argv[1]).read_text()
nvt = Path(sys.argv[2])
fwpath = sys.argv[3] if len(sys.argv) > 3 else ''
fails = []
def check(cond, what):
    print(('PASS ' if cond else 'FAIL ') + what)
    if not cond: fails.append(what)

m = re.search(r'uint32_t bus_page = .*?\nvoid bus_delay\(void \*, unsigned ms\) \{IOSleep\(ms\);\}\n', src, re.S)
check(bool(m), 'bus adapter found')
adapter = m.group(0).replace('void bus_delay(void *, unsigned ms) {IOSleep(ms);}', 'void bus_delay(void *, unsigned) {}')

harness = r'''
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
extern "C" {
#include "NvtProtocol.h"
}
static const uint32_t FIFO_BYTES = 32;
static uint8_t *mem;                 // 8 MiB chip address space
static uint32_t page, max_len, transfers, boot_rdy_seen;
static uint8_t written[0x800000 / 8];
static void mark(uint32_t a) {written[a >> 3] |= 1u << (a & 7);}
static bool spi_fifo(const uint8_t *tx, uint8_t *rx, uint32_t len, uint32_t *) {
    transfers++;
    if (len > max_len) max_len = len;
    if (len > FIFO_BYTES) return false;
    if (len == 3 && tx[0] == 0xff) {page = ((uint32_t)tx[1] << 15) | ((uint32_t)tx[2] << 7); return true;}
    uint32_t a = page | (tx[0] & 0x7f);
    if (tx[0] & 0x80) {
        for (uint32_t i = 1; i < len; i++, a++) {
            a &= 0x7fffff;
            if (a >= 0x1FB104 && a < 0x1FB10A) continue;          // trim id: read-only
            mem[a] = tx[i]; mark(a);
            if (a == 0x1FB50D && tx[i] == 1) {boot_rdy_seen = 1; mem[0x125800 + 0x60] = 0xA0;}   // firmware boots
            if (a == 0x1FC925 && tx[i] == 0x56) mem[a] = 0;        // auto copy finishes at once
        }
    } else if (rx) {
        rx[0] = rx[1] = 0;
        for (uint32_t i = 2; i < len; i++) rx[i] = mem[(a + i - 2) & 0x7fffff];
    }
    return true;
}
''' + adapter + r'''
int main(int argc, char **argv) {
    mem = (uint8_t *)calloc(0x800000, 1);
    static uint8_t scratch[NVT_TRANSFER_LEN + 8], rxbuf[NVT_READ_MAX + 2];
    struct nvt_bus bus = {nullptr, bus_xfer, bus_delay};
    struct nvt_chip c; memset(&c, 0, sizeof c); c.bus = &bus; c.scratch = scratch; c.rxbuf = rxbuf;
    // 1. long unaligned write and read across pages
    static uint8_t pat[5000], back[5000];
    for (int i = 0; i < 5000; i++) pat[i] = (uint8_t)(i * 7 + 3);
    int w = nvt_write(&c, 0x100033, pat, sizeof pat);
    int okw = !w && !memcmp(mem + 0x100033, pat, sizeof pat) && mem[0x100032] == 0 && mem[0x100033 + 5000] == 0;
    int r = nvt_read(&c, 0x100033, back, sizeof back);
    int okr = !r && !memcmp(back, pat, sizeof pat);
    int r2 = nvt_read(&c, 0x10007f, back, 1);
    printf("long %d %d %u %u %d\n", okw, okr, max_len, page == (0x10007f & ~0x7fu) ? 1u : 0u, r2 || back[0] != mem[0x10007f] ? 0 : 1);
    if (argc < 2) return 0;
    // 2. the real firmware on the simulated chip
    FILE *f = fopen(argv[1], "rb"); if (!f) return 1;
    static uint8_t img[1 << 20]; size_t n = fread(img, 1, sizeof img, f); fclose(f);
    memset(mem, 0, 0x800000); memset(written, 0, sizeof written); max_len = 0;
    const uint8_t trim[6] = {0x20, 0x00, 0x04, 0x32, 0x65, 0x03}; memcpy(mem + 0x1FB104, trim, 6); mem[0x1FB12C] = 0x02;
    struct nvt_fw fw; int pr = nvt_fw_parse(&fw, img, n);
    printf("parse %d %u %d %x %x %x %x %x %x\n", pr, fw.count, fw.cascade_2nd_header, fw.part[0].sram_addr, fw.part[0].size,
           fw.part[1].sram_addr, fw.part[1].size, fw.part[0].crc, fw.part[1].crc);
    memset(&c, 0, sizeof c); c.bus = &bus; c.scratch = scratch; c.rxbuf = rxbuf; c.reset_retries = 60;
    int id = nvt_identify(&c);
    int dl = nvt_download_firmware(&c, &fw);
    int same = 1;
    for (unsigned p = 0; p < fw.count; p++) if (fw.part[p].size && memcmp(mem + fw.part[p].sram_addr, img + fw.part[p].bin_addr, fw.part[p].size)) same = 0;
    // every written byte: inside a partition (+1 byte, as the vendor writes size + 1) or a known register
    unsigned stray = 0; uint32_t first = 0;
    for (uint32_t a = 0; a < 0x800000; a++) {
        if (!(written[a >> 3] & (1u << (a & 7)))) continue;
        int ok = 0;
        for (unsigned p = 0; p < fw.count && !ok; p++) ok = fw.part[p].size && a >= fw.part[p].sram_addr && a <= fw.part[p].sram_addr + fw.part[p].size;
        ok = ok || a == 0x7FFF80 || a == 0x1FB43E || (a >= 0x1FB500 && a <= 0x1FB533) || a == 0x1FC925 || a == 0x1FB50D ||
             (a >= 0x125850 && a <= 0x125850) || (a >= 0x125860 && a <= 0x125866);
        if (!ok) {if (!stray) first = a; stray++;}
    }
    printf("download %d %d %d %u %u %u %x %u %s\n", id, dl, same, boot_rdy_seen, c.cascade, stray, first, max_len, c.map ? c.map->name : "-");
    return 0;
}
'''
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / 't.cpp').write_text(harness)
    subprocess.run(['gcc', '-std=c11', '-O1', '-c', '-I', str(nvt), '-o', str(d / 'nvt.o'), str(nvt / 'NvtProtocol.c')], check=True)
    subprocess.run(['g++', '-std=c++17', '-O1', '-I', str(nvt), '-o', str(d / 't'), str(d / 't.cpp'), str(d / 'nvt.o')], check=True)
    args = [str(d / 't')] + ([fwpath] if fwpath else [])
    out = dict((l.split()[0], l.split()[1:]) for l in subprocess.run(args, capture_output=True, text=True, check=True).stdout.splitlines())
L = out['long']
check(L[0] == '1', '5000-byte unaligned write across 40 pages lands exactly (no byte before or after)')
check(L[1] == '1', '5000-byte read across pages returns the same bytes')
check(int(L[2]) <= 32, f'every wire transfer fits the 32-byte FIFO (max {L[2]})')
check(L[4] == '1', 'short read at offset 0x7F after a split transfer (page restored)')
if fwpath:
    P = out['parse']
    check(P[0] == '0' and int(P[1]) >= 2, f'nvt_fw_parse: rc {P[0]}, {P[1]} partitions, cascade_2nd_header {P[2]}, ILM sram 0x{P[3]} size 0x{P[4]}, DLM sram 0x{P[5]} size 0x{P[6]}')
    D = out['download']
    check(D[0] == '0', 'nvt_identify on the simulated chip (engine reset, bootloader reset, trim id, cascade)')
    check(D[1] == '0' and D[3] == '1', 'nvt_download_firmware reaches BOOT_RDY and the reset state')
    check(D[2] == '1', 'every partition in simulated SRAM equals the image')
    check(D[5] == '0', f'no write outside the partitions and the known registers ({D[5]} stray bytes, first 0x{D[6]})')
    check(int(D[7]) <= 32, f'download transfers fit the FIFO (max {D[7]})')
    check(D[8] == 'NT36532-cascade', f'cascade map selected ({D[8]})')
print('ALL PASSED' if not fails else f'{len(fails)} FAILED')
sys.exit(1 if fails else 0)
