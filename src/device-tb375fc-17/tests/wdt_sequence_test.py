#!/usr/bin/env python3
"""HakiOS v7 host test: the TOPRGU watchdog arm in the built XNU (start_first_cpu, MMU off) against the sequence
that reset the TB375FC on 2026-11-27 (fbdiag, loader/fbdiag.c 369-371; the same three writes as mtkloader.c's XNU
route): LENGTH, then RESTART, then MODE, all 32-bit stores to TOPRGU 0x1c00a000 + 4 / + 8 / + 0.

  wdt_sequence_test.py KERNEL|HakiosEbs.efi FBDIAG_C PLATFORM_H

v7: the same check for the payload's ExitBootServices driver (a PE/COFF image, recognised by "MZ"): there the
interpreter starts at the first "movz x9, #0xa000" of .text and stops at the dsb that ends the sequence.

It decodes the kernel's instructions from start_first_cpu up to the branch to hakios_early_mark with a tiny
mov/movz/movk/str interpreter, and the C source's wr32() calls with their constants. Pass = same registers in the
same order, MODE and RESTART byte for byte equal, LENGTH equal to the C formula for its own seconds (31 here,
10 in fbdiag; the only intended difference) with the key 0x8 in bits 0..4.

v11: an optional 4th argument MODE (e.g. 0x2200007d) is the explicitly expected MODE store instead of fbdiag's
(v11 deliberately changed the kernel's MODE to the preloader's own 0x2200007D; see notes/review-wdt/SYNTHESIS.md).
LENGTH and RESTART are still compared against fbdiag.
"""
import re
import subprocess
import sys

kernel, fbdiag_c, platform_h = sys.argv[1:4]
mode_expected = int(sys.argv[4], 16) if len(sys.argv) > 4 else None
OBJDUMP = '/usr/lib/llvm-18/bin/llvm-objdump'

toprgu = int(re.search(r'HAKIOS_SOC_TOPRGU\s+(0x[0-9a-fA-F]+)', open(platform_h).read()).group(1), 16)
src = open(fbdiag_c).read()
seconds_c = int(re.search(r'#define WDT_SECONDS\s+(\d+)', src).group(1))
calls = re.findall(r'wr32\((TOPRGU_\w+),\s*([^;]+)\);', src[src.index('WDT before'):])[:3]
OFF = {'TOPRGU_MODE': 0x0, 'TOPRGU_LENGTH': 0x4, 'TOPRGU_RESTART': 0x8}
def cval(expr, seconds):
    expr = expr.replace('TOPRGU_MODE_KEY', '0x22000000').replace('TOPRGU_RESTART_KEY', '0x1971').replace('WDT_SECONDS', str(seconds))
    return eval(re.sub(r'(0x[0-9a-fA-F]+|\d+)u', r'\1', expr).replace('/', '//')) & 0xffffffff
expected = [(toprgu + OFF[reg], expr) for reg, expr in calls]

is_pe = open(kernel, 'rb').read(2) == b'MZ'
if is_pe:
    dis = subprocess.run([OBJDUMP, '-d', '--no-show-raw-insn', kernel], capture_output=True, text=True, check=True).stdout
else:
    dis = subprocess.run([OBJDUMP, '-d', '--no-show-raw-insn', '--disassemble-symbols=_start_first_cpu', kernel],
                         capture_output=True, text=True, check=True).stdout
regs, stores = {}, []
started = not is_pe
for line in dis.splitlines():
    m = re.match(r'\s*[0-9a-f]+:\s+(\w+)\s+(.*)', line)
    if not m:
        continue
    if not started:
        if m.group(1) in ('mov', 'movz') and re.match(r'[wx]\d+,\s*#0xa000\b', m.group(2)):   # v21: any register (DarwinBoot.efi uses w8)
            started = True
        else:
            continue
    if is_pe and m.group(1) == 'dsb':
        break
    op, args = m.group(1), [a.strip() for a in re.sub(r'\s*(;|//).*', '', m.group(2)).split(',')]
    def r(a): return 'x' + a[1:]
    if op in ('mov', 'movz') and args[1].startswith('#'):
        regs[r(args[0])] = int(args[1][1:], 0)
    elif op == 'movk':
        shift = int(args[2].split('#')[1]) if len(args) > 2 else 0
        v = regs.get(r(args[0]), 0)
        regs[r(args[0])] = (v & ~(0xffff << shift)) | (int(args[1][1:], 0) << shift)
    elif op == 'str':
        base = re.match(r'\[(\w+)(?:,\s*#(0x[0-9a-f]+|\d+))?', ','.join(args[1:]))
        stores.append((regs[r(base.group(1))] + (int(base.group(2), 0) if base.group(2) else 0), regs[r(args[0])]))
    elif op == 'b' and 'hakios_early_mark' in line:
        break
print(f'TOPRGU {toprgu:#x}; fbdiag (WDT_SECONDS {seconds_c}): ' + ', '.join(f'[{a:#x}] = {e}' for a, e in expected))
print(('efi: ' if is_pe else 'kernel: ') + ', '.join(f'[{a:#x}] = {v:#010x}' for a, v in stores))
ok = len(stores) == 3 and [a for a, _ in stores] == [a for a, _ in expected]
for (addr, value), (eaddr, expr) in zip(stores, expected):
    if eaddr == toprgu + 0x4:
        units = (value >> 5) & 0x7ff
        seconds = units * 512 / 32768
        want = cval(expr, int(seconds))
        good = value == want and (value & 0x1f) == 0x8
        print(f'  LENGTH {value:#x}: {seconds:.0f} s, formula gives {want:#x} for that time, fbdiag {cval(expr, seconds_c):#x} for {seconds_c} s -> {"OK" if good else "FAIL"}')
    elif eaddr == toprgu + 0x0 and mode_expected is not None:
        good = value == mode_expected
        print(f'  MODE [{addr:#x}] {value:#010x} vs the explicit expectation {mode_expected:#010x} (fbdiag {cval(expr, seconds_c):#010x}) -> {"OK" if good else "FAIL"}')
    else:
        want = cval(expr, seconds_c)
        good = value == want
        print(f'  [{addr:#x}] {value:#010x} vs fbdiag {want:#010x} -> {"OK" if good else "FAIL"}')
    ok = ok and good
print('== WDT sequence matches the 2026-11-27 fbdiag arm' if ok else '== FAIL')
sys.exit(0 if ok else 1)
