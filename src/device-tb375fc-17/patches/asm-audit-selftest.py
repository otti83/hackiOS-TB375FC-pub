#!/usr/bin/env python3
"""HakiOS v42: negative tests of asm-audit-diff.py --seq (value flow), on a listing of a kernel that passes (v41 9f9a03b6..., v42).
Each case edits one or two instructions of the llvm-objdump listing (function + offset) and states which check must fail; the
'reuse' case renames a register after its value was consumed and must still pass (the v41 `src != dst` rule rejected that).
Usage: asm-audit-selftest.py LISTING   (llvm-objdump -d --no-show-raw-insn of the kernel)
"""
import os
import re
import subprocess
import sys
import tempfile

AUDIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'asm-audit-diff.py')
listing = open(sys.argv[1]).read().split('\n')
bases = {}
for n, line in enumerate(listing):
    m = re.match(r'^([0-9a-f]+) <(.+)>:', line)
    if m:
        bases[m.group(2)] = int(m.group(1), 16)


def edit(lines, func, off, old, new):
    if isinstance(off, tuple):   # ('after', text): the instruction after the first line of func containing text
        start = '%x:' % bases[func]
        n0 = next(n for n, l in enumerate(lines) if l.lstrip().startswith(start))
        n1 = next(n for n in range(n0, len(lines)) if off[1] in lines[n])
        assert old in lines[n1 + 1], (func, off, lines[n1 + 1])
        lines[n1 + 1] = lines[n1 + 1].replace(old, new)
        return
    a = '%x:' % (bases[func] + off)
    for n, line in enumerate(lines):
        if line.lstrip().startswith(a):
            assert old in line, (func, hex(off), line)
            lines[n] = line.replace(old, new)
            return
    raise AssertionError((func, hex(off)))


SP, HP, WR, IR = '_armcpu_sgi_selfprobe', '_hk_pulse', '__ZN6ArmCpu17wakeRedistributorEb', '__ZN6ArmCpu9interruptEv'
SC = '__ZN6ArmCpu9signalCPUEP5IOCPU'
CASES = [
    ('%0/%1 swap: SGI1R gets the CNTVCT register', [(SP, 0xc4, 'ICC_SGI1R_EL1, x12', 'ICC_SGI1R_EL1, x13')],
     'flow: SGI1R value is the target', True),
    ('time: the delta uses the wrong register', [(SP, 0xd4, 'sub\tx13, x14, x13', 'sub\tx13, x12, x13')],
     'flow: SGI write time = after - before', True),
    ('DAIF: normal exit restore dropped', [(HP, 0xb1e8, 'msr\tDAIF, x9', 'nop\t')], 'flow: DAIF restored on every exit (2+)', True),
    ('DAIF: early return restore dropped', [(HP, 0xb050, 'msr\tDAIF, x9', 'nop\t')], 'flow: DAIF restored on every exit (2+)', True),
    ('DAIF: restore from another register', [(HP, 0xb1e8, 'msr\tDAIF, x9', 'msr\tDAIF, x10')], 'flow: DAIF restored on every exit (2+)', True),
    ('waitClear: re-read of another register', [(WR, 0x14c, '[x8, #0x14]', '[x8, #0x10]')], 'flow: waitClear re-read/compare/branch', True),
    ('waitClear: counter read without ISB', [(WR, 0x15c, 'isb', 'nop')], 'flow: waitClear re-read/compare/branch', True),
    ('D4: EOIR1 without ISB', [(IR, ('after', 'msr	ICC_EOIR1_EL1'), 'isb', 'nop')], 'flow: D4 EOIR1 + ISB (interrupt)', True),
    # v42 rev 2 (reviewer v42 review item 5): the three mutations that passed the rev 1 audit
    ('SGI compose: orr -> and', [(SC, 0xcc, 'orr	x8, x10, x8', 'and	x8, x10, x8')], 'flow: SGI1R value is the target', True),
    ('waitClear: tbz tests another register', [(WR, 0x150, 'tbz	w13', 'tbz	w11')], 'flow: waitClear re-read/compare/branch', True),
    ('waitClear: b.ls -> b.hi after the count compare', [(WR, 0x158, 'b.ls', 'b.hi')], 'flow: waitClear re-read/compare/branch', True),
    # v43 (reviewer v42 review 2 item 5): the INTID of the selfprobe's SGI replaced by xzr (both writes use that value)
    ('SGI INTID: x9 -> xzr in selfprobe+0xb0', [(SP, 0xb0, 'add	x12, x11, x9, lsl #24', 'add	x12, x11, xzr, lsl #24')],
     'flow: SGI1R value is the target', True),
    ('SGI INTID: x9 -> xzr (SGI0R)', [(SP, 0xb0, 'add	x12, x11, x9, lsl #24', 'add	x12, x11, xzr, lsl #24')],
     'flow: SGI0R value is the target', True),
    # x26 holds the SGI value only up to the MSR (next written at +0xb9a0), so timing into x26 is legal register reuse; the v41 rule
    # (SGI source != CNTVCT destination) rejected exactly this.
    ('reuse: post-SGI time in x26 after x26 went to SGI1R', [(HP, 0xb120, 'mrs\tx11, CNTVCT_EL0', 'mrs\tx26, CNTVCT_EL0'),
                                                            (HP, 0xb12c, 'sub\tx20, x11, x10', 'sub\tx20, x26, x10')],
     'flow: SGI write time = after - before', False),
]
bad = 0
for name, edits, check, must_fail in CASES:
    lines = list(listing)
    for e in edits:
        edit(lines, *e)
    with tempfile.NamedTemporaryFile('w', suffix='.dis', delete=False) as t:
        t.write('\n'.join(lines))
    out = subprocess.run([sys.executable, AUDIT, '--listing', t.name, '--seq', '-', '--expect', 'v41'], capture_output=True, text=True).stdout
    os.unlink(t.name)
    rows = [l for l in out.split('\n') if check in l]
    failed = any(l.startswith('FAIL') for l in rows)
    also = [l[:4] + l[4:60].rstrip() for l in out.split('\n') if l.startswith('FAIL') and check not in l]
    ok = failed == must_fail and (must_fail or not also) and rows
    bad += not ok
    print('%-3s %-62s expect %-4s got %-4s%s' % ('ok' if ok else 'BAD', name, 'FAIL' if must_fail else 'PASS', 'FAIL' if failed else 'PASS',
                                                ('  (other FAIL: %s)' % '; '.join(also[:2])) if also and not must_fail else ''))
    if must_fail:
        print('      ' + next((l for l in rows if l.startswith('FAIL')), '-')[:200])
print('selftest:', 'all cases as expected' if not bad else '%d unexpected' % bad)
sys.exit(1 if bad else 0)
