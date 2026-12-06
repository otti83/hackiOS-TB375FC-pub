#!/usr/bin/env python3
"""v14: static checks of the UFS controller bring-up block (HAKIOS-UFS-INIT) in the generated XNU patch.

Usage: ufs_init_static_test.py hakios-ramoops-console.patch [kernel.unstripped]
On the added lines of the HAKIOS-UFS-INIT BEGIN..END block (comments and strings removed):
  NOWRITE  no SCSI write/verify/unmap/format/sync-cache opcode literal (0x2a 0xaa 0x8a 0x2e 0x8e 0x42 0x04 0x35 0x91
           0x41 0x93) and no write/unmap identifier
  CDB      the only SCSI CDB opcodes are 0x00 (TEST UNIT READY), 0x25 (READ CAPACITY(10)), 0x28 (READ(10))
  NOFLAGW  COMMAND UPIU flags only 0x40 / 0x00
  DDREAD   UTRD data direction only 0 or 2 (no 1 = host to device)
  NOCE     UTRD dword 0 never sets CE (bit 23) or I (bit 24)
  DMESET   DME_SET only on VS_UNIPROPOWERDOWNCONTROL, PA_LOCAL_TX_LCC_ENABLE, VS_SAVEPOWERCONTROL, VS_DEBUGCLOCKENABLE;
           no DME_PEER_SET (UIC opcode 0x04 / 0x03 peer get not needed), no PA_PWRMODE (0x1571)
  QUERY    the only write-class query (function 0x81) is opcode 0x06 SET_FLAG on IDN 0x01 (fDeviceInit)
  NOPHY    no access to the M-PHY block 0x112a0000
  GATE     hki_start is reached only for hakios-ufs == 2
  LUN      SCSI commands use HKU_LUN (2) only
With a kernel: SYM  hki_probe / hki_uic exist, and HK_VER is v14.
"""
import os
import re
import subprocess
import sys

patch = open(sys.argv[1]).read()
added = '\n'.join(l[1:] for l in patch.splitlines() if l.startswith('+') and not l.startswith('+++'))
m = re.search(r'HAKIOS-UFS-INIT BEGIN(.*?)HAKIOS-UFS-INIT END', added, re.S)
ok = True


def check(name, cond, detail=''):
    global ok
    print(f'{"PASS" if cond else "FAIL"} {name}' + (f': {detail}' if detail else ''))
    ok &= bool(cond)


check('BLOCK', m is not None, 'init block found' if m else 'no HAKIOS-UFS-INIT block')
if m:
    body = m.group(1)
    body = body.split('*/', 1)[1] if '*/' in body else body
    code = re.sub(r'/\*.*?\*/', '', body, flags=re.S)
    code = re.sub(r'"(?:\\.|[^"\\])*"', '""', code)
    bad_ops = ['0x2a', '0xaa', '0x8a', '0x2e', '0x8e', '0x42', '0x04', '0x35', '0x91', '0x41', '0x93']
    found = [op for op in bad_ops if re.search(r'\b' + op + r'\b', code, re.I)]
    words = [w for w in re.findall(r'\b\w*(?:write|unmap|WRITE|UNMAP)\w*\b', code)]
    check('NOWRITE', not found and not words, f'opcodes {found} identifiers {words}' if (found or words) else 'none')
    cdbs = re.findall(r'uint8_t\s+\w+\[(?:6|10)\]\s*=\s*\{\s*(0x[0-9a-f]+)', code, re.I)
    check('CDB', cdbs and set(c.lower() for c in cdbs) <= {'0x00', '0x25', '0x28'}, str(cdbs))
    flags = re.findall(r'hku_ucd\[1\]\s*=\s*([^;]+);', code)
    check('NOFLAGW', flags and all('0x20' not in f for f in flags) and all(('0x40' in f or '0x00' in f) for f in flags), str(flags))
    dw0 = re.findall(r'hku_list\[0\]\s*=\s*([^;]+);', code)
    xfer_dd = [d for d in re.findall(r'hki_xfer\(\s*([^,]+),', code) if not d.strip().startswith('uint32_t')]
    dd_ok = all(d.strip() in ('0', 'dd', 'dlen ? 2u : 0u') for d in xfer_dd) and 'dd << 25' in ''.join(dw0)
    check('DDREAD', dw0 and dd_ok and not re.search(r'hki_xfer\(\s*1', code), f'dw0 {dw0} xfer dd {xfer_dd}')
    check('NOCE', dw0 and all('<< 23' not in d and '<< 24' not in d for d in dw0), str(dw0))
    sets = [s for s in re.findall(r'hki_dme_set\(\s*(\w+)', code) if s != 'uint32_t']   # skip the definition
    allowed = {'HKI_A_UNIPROPDC', 'HKI_A_TXLCC', 'HKI_A_SAVEPC', 'HKI_A_DBGCLK', 'attr'}
    uic_ops = [u for u in re.findall(r'hki_uic\(\s*(\w+)', code) if u != 'uint32_t']
    check('DMESET', set(sets) <= allowed and set(uic_ops) <= {'HKI_DME_GET', 'HKI_DME_SET', 'HKI_LINKUP', 'cmd'}
          and '0x1571' not in code.lower() and 'PEER' not in code,
          f'dme_set {sorted(set(sets))} uic {sorted(set(uic_ops))}')
    q81 = re.findall(r'hku_ucd\[5\]\s*=\s*([^;]+);', code)
    q12 = re.findall(r'hku_ucd\[12\]\s*=\s*set\s*\?\s*(0x[0-9a-f]+)', code, re.I)
    q13 = re.findall(r'hku_ucd\[13\]\s*=\s*(0x[0-9a-f]+)\s*;', code, re.I)
    check('QUERY', q81 == ['set ? 0x81 : 0x01'] and q12 == ['0x06'] and q13 == ['0x01'], f'fn {q81} op {q12} idn {q13}')
    check('NOPHY', '0x112a' not in code.lower(), 'no M-PHY address')
    lun = re.findall(r'hku_ucd\[2\]\s*=\s*([^;]+);', code)
    check('LUN', lun == ['HKU_LUN'], str(lun))
gate = re.search(r'if\s*\(\s*hku_arg\s*==\s*2\s*\)\s*\{\s*hki_start\(\);', added) is not None
calls = len(re.findall(r'\bhki_start\(\)\s*;', added))
check('GATE', gate and calls == 1, f'hku_arg == 2 -> hki_start(); calls {calls}')
check('VER', '#define HK_VER "' + os.environ.get('HK_VER', 'v14') + '"' in added)
# v14s: the S1 diagnostics block (HAKIOS-UFS-S1 BEGIN..END): read-only queries only.
#   S1NOWRITE no SCSI write opcode, no write-class query opcode/function literal (0x81 0x02 0x06 0x08; opcodes are pinned by S1QUERY), no write ident
#   S1UIC     no DME_SET; the only UIC opcode is HKS_PEER_GET = 0x03 (DME_PEER_GET); DME_GET goes through hki_dme_get
#   S1QUERY   QUERY function HKS_DESC_FN = 0x01 (standard read), opcode HKS_DESC_OP = 0x01 (READ DESCRIPTOR) only
#   S1NOSCSI  no SCSI command, no UTRD dword-0 write, no COMMAND flags/LUN field, hki_xfer data direction 0 only
#   S1CALL    hki_s1() is called exactly once in the INIT block, right before hki_gpt()
s1 = re.search(r'HAKIOS-UFS-S1 BEGIN(.*?)HAKIOS-UFS-S1 END', added, re.S)
if s1 or os.environ.get('HK_VER', 'v14') == 'v14s':
    check('S1BLOCK', s1 is not None, 'S1 block found' if s1 else 'missing')
    if s1:
        b = s1.group(1)
        b = b.split('*/', 1)[1] if '*/' in b else b
        c = re.sub(r'/\*.*?\*/', '', b, flags=re.S)
        c = re.sub(r'"(?:\\.|[^"\\])*"', '""', c)
        bad = [op for op in ['0x2a', '0xaa', '0x8a', '0x2e', '0x8e', '0x42', '0x04', '0x35', '0x91', '0x41', '0x93',
                             '0x81', '0x02', '0x06', '0x08'] if re.search(r'\b' + op + r'\b', c, re.I)]
        words = re.findall(r'\b\w*(?:write|unmap|WRITE|UNMAP)\w*\b', c)
        check('S1NOWRITE', not bad and not words, f'bad literals {bad} identifiers {words}')
        defs = dict(re.findall(r'#define\s+(HKS_\w+)\s+(0x[0-9a-f]+u?)', c, re.I))
        uics = set(u for u in re.findall(r'hki_uic\(\s*(\w+)', c))
        check('S1UIC', 'hki_dme_set' not in c and 'HKI_DME_SET' not in c and uics <= {'HKS_PEER_GET'}
              and defs.get('HKS_PEER_GET', '').lower() == '0x03u', f'uic {sorted(uics)} peer={defs.get("HKS_PEER_GET")}')
        fn = re.findall(r'hku_ucd\[5\]\s*=\s*([^;]+);', c)
        op = re.findall(r'hku_ucd\[12\]\s*=\s*([^;]+);', c)
        check('S1QUERY', fn == ['HKS_DESC_FN'] and op == ['HKS_DESC_OP'] and defs.get('HKS_DESC_FN', '').lower() == '0x01u'
              and defs.get('HKS_DESC_OP', '').lower() == '0x01u', f'fn {fn} op {op} defs {defs}')
        dds = re.findall(r'hki_xfer\(\s*([^,]+),', c)
        check('S1NOSCSI', not re.search(r'hki_scsi|hki_read_block|hku_list\[|hku_ucd\[1\]\s*=|hku_ucd\[2\]\s*=', c)
              and dds and all(d.strip() == '0' for d in dds), f'xfer dd {dds}')
    init = m.group(1) if m else ''
    calls = re.findall(r'\bhki_s1\(\)\s*;', init)
    check('S1CALL', len(calls) == 1 and re.search(r'hki_s1\(\);\s*\n\s*hki_gpt\(\);', init) is not None, f'calls {len(calls)}')
if len(sys.argv) > 2:
    nm = ''
    for tool in ('llvm-nm', 'nm'):
        try:
            nm = subprocess.run([tool, sys.argv[2]], capture_output=True, text=True).stdout
        except FileNotFoundError:
            continue
        if nm:
            break
    check('SYM', '_hki_probe' in nm and '_hki_uic' in nm, 'hki_probe, hki_uic in the kernel')
print('ALL PASSED' if ok else 'FAILED')
sys.exit(0 if ok else 1)
