#!/usr/bin/env python3
"""v23u host test: the NT36532 point-report decoder and the axis mapping of package/Tb375fcTouchDiag.cpp, compiled on the host.

Format facts (Novatek point data, super-resolution x10): 10 slots x 6 bytes, b0 = id<<3 | status (1 down, 2 move), X = b1<<8|b2,
Y = b3<<8|b4, ranges 0..18399 / 0..29439. Mapping: ShengHidInput normalises report X by 30480 and Y by 20320; with swap the long
touch axis (Y) is the landscape display's X.
Usage: nt36532_report_test.py <Tb375fcTouchDiag.cpp>
"""
import re, subprocess, sys, tempfile
from pathlib import Path

src = Path(sys.argv[1]).read_text()
fails = []
def check(cond, what):
    print(('PASS ' if cond else 'FAIL ') + what)
    if not cond: fails.append(what)

consts = re.search(r'constexpr int TOUCH_X_MAX.*?\nconstexpr int HID_X_UNITS[^\n]*\n', src, re.S)
dec = re.search(r'extern "C" unsigned tb375fc_touch_decode\(.*?\n\}\n', src, re.S)
mp = re.search(r'extern "C" void tb375fc_touch_map\(.*?\n\}\n', src, re.S)
check(bool(consts and dec and mp), 'decoder, mapper and constants found')
tu = '#include <stdint.h>\n#include <stdio.h>\n' + consts.group(0) + dec.group(0) + mp.group(0) + r'''
static void put(uint8_t *b, unsigned slot, unsigned id, unsigned st, unsigned x, unsigned y) {
  uint8_t *p = b + 6 * slot; p[0] = (uint8_t)(id << 3 | st); p[1] = x >> 8; p[2] = x & 255; p[3] = y >> 8; p[4] = y & 255; p[5] = 9;
}
int main(void) {
  uint8_t b[60] = {0}; int ids[10], xs[10], ys[10]; unsigned n;
  n = tb375fc_touch_decode(b, 60, ids, xs, ys, 10); printf("empty %u\n", n);
  put(b, 0, 1, 1, 9200, 14720); n = tb375fc_touch_decode(b, 60, ids, xs, ys, 10); printf("one %u %d %d %d\n", n, ids[0], xs[0], ys[0]);
  put(b, 3, 4, 2, 18399, 29439); put(b, 5, 6, 3, 100, 100); put(b, 6, 11, 1, 100, 100); put(b, 7, 2, 1, 18400, 5);
  n = tb375fc_touch_decode(b, 60, ids, xs, ys, 10); printf("mixed %u %d %d %d\n", n, ids[1], xs[1], ys[1]);
  n = tb375fc_touch_decode(b, 60, ids, xs, ys, 1); printf("max1 %u\n", n);
  /* the v23t idle event buffer (24 06 1a 09 4a 30 15 74): id 4 status 4 -> not a point */
  uint8_t idle[60] = {0x24, 0x06, 0x1a, 0x09, 0x4a, 0x30, 0x15, 0x74};
  n = tb375fc_touch_decode(idle, 60, ids, xs, ys, 10); printf("idle %u\n", n);
  int hx, hy;
  tb375fc_touch_map(0, 0, 1, 0, 0, &hx, &hy); printf("m00 %d %d\n", hx, hy);
  tb375fc_touch_map(18399, 29439, 1, 0, 0, &hx, &hy); printf("mmax %d %d\n", hx, hy);
  tb375fc_touch_map(9200, 14720, 1, 0, 0, &hx, &hy); printf("mmid %d %d\n", hx, hy);
  tb375fc_touch_map(0, 0, 1, 1, 1, &hx, &hy); printf("mflip %d %d\n", hx, hy);
  tb375fc_touch_map(18399, 0, 0, 0, 0, &hx, &hy); printf("mnoswap %d %d\n", hx, hy);
  return 0;
}
'''
with tempfile.TemporaryDirectory() as d:
    c = Path(d) / 't.cpp'; c.write_text(tu); exe = Path(d) / 't'
    subprocess.run(['g++', '-std=c++17', '-O1', '-o', str(exe), str(c)], check=True)
    out = dict((l.split()[0], l.split()[1:]) for l in subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout.splitlines())
check(out['empty'] == ['0'], 'empty buffer: no contacts')
check(out['one'] == ['1', '1', '9200', '14720'], f'one finger id 1 at 9200,14720: {out["one"]}')
check(out['mixed'][:1] == ['2'] and out['mixed'][1:] == ['4', '18399', '29439'], f'status 3, id 11, x=18400 rejected; id 4 move kept: {out["mixed"]}')
check(out['max1'] == ['1'], 'max contacts honoured')
check(out['idle'] == ['0'], 'the v23t idle event buffer decodes to no contact')
check(out['m00'] == ['0', '0'], 'map origin')
check(out['mmax'] == [str(29439 * 30480 // 29440), str(18399 * 20320 // 18400)], f'map maximum inside 30480 x 20320: {out["mmax"]}')
check(out['mmid'] == [str(14720 * 30480 // 29440), str(9200 * 20320 // 18400)], 'map centre')
check(out['mflip'] == [str(29439 * 30480 // 29440), str(18399 * 20320 // 18400)], 'flips mirror both axes')
check(out['mnoswap'] == [str(18399 * 30480 // 18400), '0'], 'swap=0 keeps the touch axes')
code = re.sub(r'//[^\n]*', '', src)
check('hakios-touch-swap' in code and 'hakios-touch-flipx' in code and 'hakios-touch-flipy' in code, 'axis boot-args read')
check(re.search(r'enabled < 1 \|\| enabled > 3', code) is not None, 'hakios-touch accepts 1..3')
check('native_touch_set_sink' in code and 'native_touch_seq = native_touch_seq + 1' in code, 'seqlock producer and sink present')
print('ALL PASSED' if not fails else f'{len(fails)} FAILED'); sys.exit(1 if fails else 0)
