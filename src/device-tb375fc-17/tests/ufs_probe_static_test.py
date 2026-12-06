#!/usr/bin/env python3
"""v13: static checks of the read-only UFS probe in the generated XNU patch (and optionally the built kernel).

Usage: ufs_probe_static_test.py hakios-ramoops-console.patch [kernel.unstripped]
Checks, on the HAKIOS-UFS-PROBE BEGIN..END block of the patch (added lines only):
  NOWRITE  no SCSI write/verify/unmap/format opcode literal: 0x2a 0xaa 0x8a 0x2e 0x8e 0x42 0x04 0x35 0x91 0x41 0x93,
           and no 'WRITE'/'UNMAP' identifiers outside comments
  NOFLAGW  the COMMAND UPIU flags byte is only ever 0x40 (read) or 0x00 (none): no 0x20 (write)
  DDREAD   the UTRD data direction is only 2 (device to memory) or 0
  NOCE     the UTRD dword 0 never sets bit 23 (CE, inline crypto) and never bit 24 (I, interrupt)
  NORESET  no write to HCE (0x34), no UIC command register (0x90..0x9c), no AHIT/IE write
  GATE     the probe is scheduled only when the boot-arg hakios-ufs == 1
  LUN      the only LUN is 2
With a kernel: SYM  hku_probe / hku_cmd exist (nm), and the patch's HK_VER is v13.
"""
import os
import re
import subprocess
import sys

patch = open(sys.argv[1]).read()
added = '\n'.join(l[1:] for l in patch.splitlines() if l.startswith('+') and not l.startswith('+++'))
m = re.search(r'HAKIOS-UFS-PROBE BEGIN(.*?)HAKIOS-UFS-PROBE END', added, re.S)
ok = True


def check(name, cond, detail=''):
    global ok
    print(f'{"PASS" if cond else "FAIL"} {name}' + (f': {detail}' if detail else ''))
    ok &= bool(cond)


check('BLOCK', m is not None, 'probe block found' if m else 'no HAKIOS-UFS-PROBE block')
if m:
    body = m.group(1)
    body = body.split('*/', 1)[1] if '*/' in body else body        # the rest of the BEGIN marker comment
    code = re.sub(r'/\*.*?\*/', '', body, flags=re.S)
    code = re.sub(r'"(?:\\.|[^"\\])*"', '""', code)          # strings out
    bad_ops = ['0x2a', '0xaa', '0x8a', '0x2e', '0x8e', '0x42', '0x04', '0x35', '0x91', '0x41', '0x93']
    found = [op for op in bad_ops if re.search(r'\b' + op + r'\b', code, re.I)]
    words = re.findall(r'\b\w*(?:write|unmap|WRITE|UNMAP)\w*\b', code)
    words = [w for w in words if w not in ('hku_wr',)]
    check('NOWRITE', not found and not words, f'opcodes {found} identifiers {words}' if (found or words) else 'none')
    flags = re.findall(r'hku_ucd\[1\]\s*=\s*([^;]+);', code)
    check('NOFLAGW', flags and all('0x20' not in f for f in flags) and all(('0x40' in f or '0x00' in f) for f in flags), str(flags))
    dw0 = re.findall(r'hku_list\[0\]\s*=\s*([^;]+);', code)
    check('DDREAD', dw0 and all('2u' in d and '1u << 25' not in d for d in dw0), str(dw0))
    check('NOCE', dw0 and all('<< 23' not in d and '<< 24' not in d for d in dw0), str(dw0))
    wr_regs = re.findall(r'hku_wr\(\s*(\w+)\s*,', code)
    forbidden = {'HKU_HCE', 'HKU_AHIT', 'HKU_IE', 'HKU_CONFIG'}
    raw = re.findall(r'hku_wr\(\s*0x([0-9a-f]+)', code, re.I)
    bad = [r for r in wr_regs if r in forbidden] + [r for r in raw if 0x90 <= int(r, 16) <= 0x9c or int(r, 16) == 0x34]
    check('NORESET', not bad and '0x90' not in code and '0x94' not in code, f'register writes: {sorted(set(wr_regs))}')
    check('GATE', re.search(r'if\s*\(\s*hku_arg\s*!=\s*1\s*\)\s*\{\s*return;', code) is not None, 'hku_arg != 1 -> return')
    luns = re.findall(r'#define\s+HKU_LUN\s+(\w+)', code)
    check('LUN', luns == ['2u'] and 'hku_ucd[2] = HKU_LUN' in code, str(luns))
check('VER', '#define HK_VER "' + os.environ.get('HK_VER', 'v13') + '"' in added)
if len(sys.argv) > 2:
    nm = ''
    for tool in ('llvm-nm', 'nm'):           # GNU nm does not read Mach-O
        try:
            nm = subprocess.run([tool, sys.argv[2]], capture_output=True, text=True).stdout
        except FileNotFoundError:
            continue
        if nm:
            break
    check('SYM', '_hku_probe' in nm and '_hku_cmd' in nm, 'hku_probe, hku_cmd in the kernel')
print('ALL PASSED' if ok else 'FAILED')
sys.exit(0 if ok else 1)
