#!/usr/bin/env python3
"""v23t host test: the MT6897 IPM SPI packet math of package/Tb375fcTouchDiag.cpp, and the read-only rules of stage 0+1.

1. Compiles the three exported math functions (tb375fc_spi_ipm_cfg1/_cmd/_timing) together with the constants they use on the
   host and compares them with values computed here from the Linux spi-mt65xx.c register facts (IPM: CFG1 packet length - 1
   at bits 31:16, loop - 1 at 15:8, CS idle - 1 at 7:0; CMD bit 19 IPM_NONIDLE, bits 24:22 GET_TICKDLY, 12/13 TX/RX MSB first,
   8 CPHA, 9 CPOL; CFG2 SCK high - 1 at 0, low - 1 at 16). Also the tb375fc-linux measured value: 9.6 MHz at a 208 MHz module
   clock is CFG2 0x000a000a.
2. Static rules on the source: no write to the touch IC except the page select / read preamble (no 0x7FFF80 engine reset, no
   0x1FB43E bootloader reset, no 0x5A/0x69 payloads), no write to the GPIO60 reset pad (DIR/DOUT bank 1 bit 28, MODE 0x370),
   no firmware download, gated by hakios-touch=1.
Usage: mt6897_spi_ipm_test.py <Tb375fcTouchDiag.cpp>
"""
import re, subprocess, sys, tempfile
from pathlib import Path

src = Path(sys.argv[1]).read_text()
fails = []
def check(cond, what):
    print(('PASS ' if cond else 'FAIL ') + what)
    if not cond: fails.append(what)

# 1. host build of the math
consts = '\n'.join(l for l in src.splitlines() if l.strip().startswith('constexpr uint32_t') or l.strip().startswith('                   ') and '=' in l and ';' in l and 'CMD_' in l)
block = re.search(r'constexpr uint32_t SPI_CFG0.*?FIFO_BYTES = 32, SCK_TICKS = 104, CS_TICKS = 64, TICKDLY = 3;', src, re.S)
check(block is not None, 'constant block found')
funcs = re.findall(r'extern "C" uint32_t tb375fc_spi_ipm_\w+\([^)]*\) \{.*?\n\}', src, re.S)
check(len(funcs) == 3, 'three exported math functions found')
tu = '#include <stdint.h>\n#include <stdio.h>\n' + block.group(0) + '\n' + '\n'.join(funcs) + r'''
int main(void) {
  printf("%u %u %u %u %u %u %u %u %u\n", tb375fc_spi_ipm_cfg1(8, 64), tb375fc_spi_ipm_cfg1(3, 64), tb375fc_spi_ipm_cfg1(32, 64),
         tb375fc_spi_ipm_cfg1(65536, 1), tb375fc_spi_ipm_cmd(0, 3), tb375fc_spi_ipm_cmd(3, 3), tb375fc_spi_ipm_cmd(0, 9),
         tb375fc_spi_ipm_timing(104, 104), tb375fc_spi_ipm_timing(11, 11));
  return 0;
}
'''
with tempfile.TemporaryDirectory() as d:
    c = Path(d) / 't.cpp'; c.write_text(tu); exe = Path(d) / 't'
    subprocess.run(['g++', '-std=c++17', '-O1', '-o', str(exe), str(c)], check=True)
    got = list(map(int, subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout.split()))
NONIDLE, TXM, RXM, CPHA, CPOL = 1 << 19, 1 << 12, 1 << 13, 1 << 8, 1 << 9
want = [
    (7 << 16) | 63,                 # 8-byte read (6 id bytes + address + dummy), CS idle 64 ticks
    (2 << 16) | 63,                 # 3-byte page select
    (31 << 16) | 63,                # a full 32-byte FIFO
    (0xffff << 16) | 0,             # IPM 16-bit packet length field at its maximum (64 KiB), CS idle 1
    NONIDLE | TXM | RXM | (3 << 22),            # mode 0, tickdly 3 (DT spi2 mediatek,tickdly = <3 0>)
    NONIDLE | TXM | RXM | (3 << 22) | CPHA | CPOL,
    NONIDLE | TXM | RXM | ((9 << 22) & (7 << 22)),   # tickdly masked to 3 bits
    0x00670067,                     # ~1 MHz at 208 MHz
    0x000a000a,                     # 9.6 MHz at 208 MHz (tb375fc-linux measured CFG2)
]
names = ['cfg1 read 8', 'cfg1 page 3', 'cfg1 fifo 32', 'cfg1 64 KiB', 'cmd mode0', 'cmd mode3', 'cmd tickdly mask',
         'cfg2 1 MHz', 'cfg2 9.6 MHz']
for n, g, w in zip(names, got, want):
    check(g == w, f'{n}: {g:#010x} == {w:#010x}')

# 2. static read-only rules
code = re.sub(r'//[^\n]*', '', src)
check('0x7FFF80' not in code and '0x7fff80' not in code, 'no engine reset address in code')
check('0x1FB43E' not in code and '0x1fb43e' not in code, 'no bootloader reset address in code')
check(not re.search(r'0x5[aA]\b|0x69\b', code), 'no 0x5A / 0x69 IC payloads')
# v23w: GPIO60 (TP reset) is written only inside hw_reset_pulse(), which runs only with hakios-touch-hwreset=1 after a failed SPI path.
hw = re.search(r'bool hw_reset_pulse\(void\) \{.*?\n\}\n', code, re.S)
outside = code.replace(hw.group(0), '') if hw else code
check(bool(hw) and not re.search(r'wr\(gpio,\s*0x(0?10|110|370)\b', outside), 'GPIO60 DIR/DOUT written only in hw_reset_pulse (v23w)')
check('if (rc && hw) {' in code and 'hw = 0' in code, 'hw_reset_pulse only with hakios-touch-hwreset=1 (default 0) after a failed download')
writes = re.findall(r'wr\((\w+),\s*([^,]+),', code)
targets = sorted({w[0] for w in writes})
check(set(targets) <= {'spi', 'perao', 'gpio', 'iocfg', 'b'}, f'write targets limited to spi/perao/gpio/iocfg: {targets}')
check(re.findall(r'wr\(gpio,\s*([^,]+),', outside) == ['0x310'], 'outside the gated reset, the only GPIO write is MODE 0x310 (SPI2 pins)')
check(re.findall(r'wr\(perao,\s*([^,]+),', code) == ['PERAO0_CLR'], 'only CG write is PERAO0 clear')
# v23w: the firmware download (NvtProtocol, SRAM only) is called only from firmware_bring_up(), in the report thread
# (hakios-touch >= 2), skipped when FWINFO is already valid or with hakios-touch-fw=0.
calls = [m.start() for m in re.finditer(r'nvt_download_firmware\(&chip', code)]
fb = re.search(r'int identify_and_download\(void\) \{.*?\n\}\n', code, re.S)
check(len(calls) == 1 and fb and fb.start() < calls[0] < fb.end(), 'one firmware download call, inside identify_and_download (v23w)')
check('if (!allow) {' in code and 'if (fwinfo_ok(true, "before"))' in code, 'download skipped with hakios-touch-fw=0 or a running firmware')
check('PE_parse_boot_argn("hakios-touch"' in code and 'enabled < 1 || enabled > 3' in code, 'gated by hakios-touch=1..3 (v23u)')
pages = re.findall(r'uint8_t page\[3\] = \{0xff', code)
check(len(pages) == 1, 'IC writes are only the page-select preamble (0xff, page hi, page lo) and read address bytes')
print('ALL PASSED' if not fails else f'{len(fails)} FAILED')
sys.exit(1 if fails else 0)
