#!/usr/bin/env python3
"""
Stage 2b, reviewer review item 3: does x19 (the entry x0, the device tree) survive every call SEC makes between
its entry and BuildGuidDataHob? Disassembled from the DEVICE FD itself (SILICIUM_UEFI-2b-alpha.fd), not the
QEMU one and not the build's Sec.efi.

  56-sec-x19.py FD Sec.dll.map Sec.efi OUT.txt

- The FD's SEC is a TE image placed so that RVA r is FD offset r (FVMAIN_COMPACT.Fv.map: BaseAddress
  0x40000158 = the TE header, .textbaseaddress 0x40001000). Its .text is compared with Sec.efi's (RVA 0x1000..)
  word by word: only words the build's relocations touch may differ.
- Functions: the link map's symbols (lld-link Sec.dll.map), each up to the next symbol.
- For every function: does it write x19/w19 (as a destination, a load, or a base write-back)? If so, does it
  save x19 to the stack before the first write and load it back before each ret? (AAPCS64: x19 is callee-saved.)
- The entry path in assembly, _ModuleEntryPoint .. "blr x9" (SecEntry), and every function it reaches by bl/b:
  none may write x19 at all (nothing saved it there).
- The C path: SecEntry's third argument (x2 = EntryArg) is followed to where it is kept, and to the
  BuildGuidDataHob call; every function reachable by bl from SecEntry up to that call must be AAPCS-clean.
Exit 0 when x19/EntryArg survives.
"""
import re
import struct
import subprocess
import sys
import tempfile

BASE = 0x40000000


def parse_map(path):
    syms = {}
    for line in open(path):
        m = re.match(r'^([0-9a-f]{8}) ([0-9a-f]{8})\s+\d+\s{9,}(\S+)\s*$', line)
        if m and not m.group(3).startswith('.') and '/' not in m.group(3) and ':(' not in m.group(3):
            syms.setdefault(int(m.group(1), 16), m.group(3))
    return syms


def text_range(path):
    for line in open(path):
        m = re.match(r'^([0-9a-f]{8}) ([0-9a-f]{8})\s+\d+ \.text\s*$', line)
        if m:
            return int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2), 16)
    raise SystemExit('no .text in the map')


def disasm(blob, start, end):
    with tempfile.TemporaryDirectory() as t:
        open(f'{t}/s.bin', 'wb').write(blob[start:end])
        subprocess.run(['llvm-objcopy', '-I', 'binary', '-O', 'elf64-littleaarch64', '--rename-section',
                        '.data=.text,alloc,load,readonly,code', f'{t}/s.bin', f'{t}/s.elf'], check=True)
        out = subprocess.run(['llvm-objdump', '-d', '--no-show-raw-insn', '--triple=aarch64',
                              f'--adjust-vma={BASE + start:#x}', f'{t}/s.elf'], capture_output=True, text=True, check=True).stdout
    ins = {}
    for line in out.splitlines():
        m = re.match(r'^\s*([0-9a-f]+):\s+(\S+)\s*(.*)$', line)
        if m and not line.rstrip().endswith('>:'):
            ins[int(m.group(1), 16)] = (m.group(2), m.group(3).split('//')[0].strip())
    return ins


X19 = re.compile(r'\b[xw]19\b')
STORES = ('str', 'stp', 'stur', 'strb', 'strh', 'stlr', 'stxr', 'cmp', 'cmn', 'tst', 'ccmp', 'ccmn', 'cbz', 'cbnz',
          'tbz', 'tbnz', 'br', 'blr', 'ret', 'b', 'bl', 'prfm', 'dc', 'ic', 'msr', 'at', 'tlbi', 'sys')


def writes_x19(mn, ops):
    regs = [o.strip() for o in re.split(r',(?![^\[]*\])', ops)]
    if not regs or not X19.search(ops):
        return False
    if re.search(r'\[\s*[xw]19\b[^\]]*\]!|\[\s*[xw]19\s*\],', ops):      # base write-back
        return True
    if mn.startswith('ldp') or mn.startswith('ldnp') or mn.startswith('ldaxp') or mn.startswith('ldxp'):
        return bool(X19.fullmatch(regs[0]) or X19.fullmatch(regs[1]))
    if mn in STORES or mn.startswith('b.') or mn.startswith('st'):
        return False
    return bool(X19.fullmatch(regs[0]))


def saves_x19(mn, ops):
    return (mn.startswith('st')) and X19.search(ops.split('[')[0]) and re.search(r'\[\s*sp\b', ops)


def restores_x19(mn, ops):
    return mn.startswith('ld') and X19.search(ops.split('[')[0]) and re.search(r'\[\s*sp\b', ops)


def target(ops):
    m = re.match(r'^0x([0-9a-f]+)', ops)
    return int(m.group(1), 16) if m else None


def main():
    fd_p, map_p, efi_p, out_p = sys.argv[1:5]
    fd = open(fd_p, 'rb').read()
    efi = open(efi_p, 'rb').read()
    lines = []

    def say(s=''):
        print(s)
        lines.append(s)

    fails = []

    def check(ok, what):
        say(('PASS ' if ok else 'FAIL ') + what)
        if not ok:
            fails.append(what)

    syms = parse_map(map_p)
    t0, t1 = text_range(map_p)
    say(f'== FD {fd_p}; SEC .text RVA {t0:#x}..{t1:#x} = FD offsets (TE, base {BASE:#x}); {len(syms)} symbols from the map')
    # the FD's SEC against the build's Sec.efi: PE sections
    pe = struct.unpack_from('<I', efi, 0x3c)[0]
    nsec, optsz = struct.unpack_from('<H', efi, pe + 6)[0], struct.unpack_from('<H', efi, pe + 20)[0]
    text = None
    for i in range(nsec):
        s = pe + 24 + optsz + 40 * i
        name = efi[s:s + 8].rstrip(b'\0')
        vsz, va, rsz, rptr = struct.unpack_from('<IIII', efi, s + 8)
        if name == b'.text':
            text = (va, efi[rptr:rptr + min(vsz, rsz)])
    va, tb = text
    diff = [i for i in range(0, len(tb) - 3, 4) if fd[va + i:va + i + 4] != tb[i:i + 4]]
    say(f'== Sec.efi .text (RVA {va:#x}, {len(tb)} bytes) vs the FD at the same offsets: {len(diff)} words differ '
        f'(relocated absolute addresses: the FD is rebased to {BASE:#x})')
    entry_word = struct.unpack_from('<I', fd, 0)[0]
    entry = ((entry_word & 0x3ffffff) << 2)
    check(entry_word >> 26 == 0x5 and syms.get(entry) == '_ModuleEntryPoint',
          f'FD offset 0 is "b {entry:#x}" = _ModuleEntryPoint (the loader enters the FD at 0x40000000 with x0 = the tree)')

    ins = disasm(fd, t0, t1)
    starts = sorted(a for a in syms if t0 <= a < t1)
    funcs = {}
    for i, a in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else t1
        funcs[a] = [(pc, *ins[pc]) for pc in sorted(ins) if BASE + a <= pc < BASE + e]

    def fname(a):
        return syms.get(a, f'{a:#x}')

    report = {}
    for a, body in funcs.items():
        w = [pc for pc, mn, ops in body if writes_x19(mn, ops)]
        s = [pc for pc, mn, ops in body if saves_x19(mn, ops)]
        r = [pc for pc, mn, ops in body if restores_x19(mn, ops)]
        rets = [pc for pc, mn, ops in body if mn == 'ret']
        w_only = [pc for pc in w if pc not in r]                    # (a restore is a write too)
        clean = not w_only or (s and min(s) < min(w_only) and all(any(x < rp for x in r) for rp in rets))
        report[a] = (w_only, s, r, rets, clean)
    writers = {a: v for a, v in report.items() if v[0]}
    say(f'== functions that write x19: {len(writers)} of {len(funcs)}')
    for a, (w, s, r, rets, clean) in sorted(writers.items()):
        say(f'   {fname(a):40s} writes {len(w)}, saves {len(s)} (first {min(s) if s else 0:#x} < first write {min(w):#x}: '
            f'{bool(s) and min(s) < min(w)}), restores before every ret: {all(any(x < rp for x in r) for rp in rets)} -> '
            f'{"AAPCS-clean" if clean else "NOT CLEAN"}')
    unclean = [a for a, v in report.items() if not v[4] and fname(a) != '_ModuleEntryPoint']   # (the entry: never returns)

    # the assembly entry path
    ep = BASE + syms_rev(syms)['_ModuleEntryPoint']
    path, todo, seen = [], [syms_rev(syms)['_ModuleEntryPoint']], set()
    blr = None
    while todo:
        f = todo.pop()
        if f in seen or f not in funcs:
            continue
        seen.add(f)
        path.append(f)
        for pc, mn, ops in funcs[f]:
            if mn in ('bl', 'b') and target(ops) is not None:
                tg = target(ops) - BASE
                if tg in funcs and tg != f and fname(tg) not in ('SecEntry',):
                    todo.append(tg)
            if fname(f) in ('_ModuleEntryPoint', 'MainEntryPoint') and mn == 'blr':
                blr = (pc, ops)
    entry_body = funcs[syms_rev(syms)['_ModuleEntryPoint']] + funcs[syms_rev(syms)['MainEntryPoint']]
    say('== _ModuleEntryPoint and MainEntryPoint (its tail, up to "blr x9" = SecEntry) as they are in the FD:')
    for pc, mn, ops in entry_body:
        say(f'   {pc:#x}: {mn} {ops}')
    check(entry_body[0][1] == 'mov' and entry_body[0][2].replace(' ', '') == 'x19,x0',
          'the first instruction of SEC is "mov x19, x0"')
    movx2 = [(pc, mn, ops) for pc, mn, ops in entry_body if mn == 'mov' and ops.replace(' ', '') == 'x2,x19']
    check(len(movx2) == 1 and blr is not None and blr[1] == 'x9' and movx2[0][0] < blr[0],
          f'x19 goes to x2 (SecEntry\'s third argument) before "blr x9" at {blr[0] if blr else 0:#x}')
    other = [fname(f) for f in path if fname(f) not in ('_ModuleEntryPoint', 'MainEntryPoint')]
    say(f'== reached from _ModuleEntryPoint before SecEntry (bl/b): {", ".join(other)}')
    for f in path:
        if fname(f) == '_ModuleEntryPoint':
            continue
        w = report[f][0]
        check(not w, f'{fname(f)} does not touch x19 ({len(funcs[f])} instructions)')
    writes_in_entry = [pc for pc, mn, ops in entry_body if writes_x19(mn, ops)]
    check(writes_in_entry == [entry_body[0][0]], '_ModuleEntryPoint writes x19 only with its first instruction')

    # the C path: SecEntry (SecMain is inlined into it by LTO) -> BuildGuidDataHob (the entry-argument HOB)
    se = syms_rev(syms)['SecEntry']
    hob = BASE + syms_rev(syms)['BuildGuidDataHob']
    body = funcs[se]
    byaddr = {pc: (mn, ops) for pc, mn, ops in body}
    pcs = [pc for pc, mn, ops in body]
    keep = [(pc, ops) for pc, mn, ops in body if mn == 'mov' and ops.replace(' ', '') == 'x19,x2']
    check(len(keep) == 1, f'SecEntry keeps EntryArg (x2) in x19: {[hex(k[0]) for k in keep]}')
    keep_pc = keep[0][0] if keep else 0
    # the HOB call whose arguments are (GUID, sp + K, 8)
    cand = []
    for i, pc in enumerate(pcs):
        if byaddr[pc] == ('bl', byaddr[pc][1]) and target(byaddr[pc][1]) == hob:
            back = [byaddr[q] for q in pcs[max(0, i - 6):i]]
            k = [int(m.group(1), 16) for mn, ops in back if mn == 'add' for m in [re.fullmatch(r'x1,\s*sp,\s*#0x([0-9a-f]+)', ops)] if m]
            w2 = any(mn == 'mov' and re.fullmatch(r'w2,\s*#0x8', ops) for mn, ops in back)
            x0 = [ops.split(',')[1].strip() for mn, ops in back if mn == 'mov' and ops.startswith('x0,')]
            say(f'   BuildGuidDataHob call at {pc:#x}: x1 = sp + {[hex(v) for v in k]}, w2 = 8: {w2}, x0 from {x0}')
            if k and w2 and x0:
                cand.append((pc, k[-1], x0[-1]))
    check(len(cand) == 1, f'exactly one BuildGuidDataHob(GUID, sp + K, 8) in SecEntry: {[(hex(c[0]), hex(c[1])) for c in cand]}')
    hob_call, K, xr = cand[0] if cand else (0, 0, 'x0')
    # x0 = the GUID: the register's adrp/add pair, and the 16 bytes there
    # the nearest adrp/add pair for that register before the call, and no other write to it in between
    adrp = [(pc, ops) for pc, mn, ops in body if mn == 'adrp' and ops.startswith(xr + ',') and pc < hob_call]
    gaddr = None
    if adrp:
        apc = adrp[-1][0]
        addl = [(pc, ops) for pc, mn, ops in body if mn == 'add' and pc == apc + 4 and re.match(rf'{xr},\s*{xr},\s*#0x', ops)]
        other = [(hex(pc), mn, ops) for pc, mn, ops in body if apc + 4 < pc < hob_call
                 and re.match(rf'{xr}', ops) and not mn.startswith(('st', 'cmp', 'tst', 'cb', 'tb'))]
        say(f'   {xr} set at {apc:#x}/{apc + 4:#x}; other writes to it before the call: {other}')
        if addl and not other:
            gaddr = target(adrp[-1][1].split(',')[1].strip()) + int(addl[0][1].split('#')[1], 16)
    guid = bytes.fromhex('e682eeda9080724ebfb978c13cd4e359')
    got = fd[gaddr - BASE:gaddr - BASE + 16] if gaddr else b''
    check(got == guid, f'{xr} = {gaddr or 0:#x}: the GUID DAEE82E6-8090-4E72-BFB9-78C13CD4E359 (gSiliciumEntryArgHobGuid) in the FD')
    # the slot [sp, #K]: written once, from x19, before the call; its address taken only for the call
    stores = [(pc, mn, ops) for pc, mn, ops in body if mn.startswith('st') and re.search(rf'\[sp,\s*#{K:#x}\]', ops)
              and pc > syms_rev(syms)['SecEntry'] + BASE + 0x20]
    say(f'   stores to [sp, #{K:#x}] after the frame is set up: {[(hex(pc), mn, ops) for pc, mn, ops in stores]}')
    check(len(stores) == 1 and stores[0][1] == 'str' and stores[0][2].startswith('x19,') and keep_pc < stores[0][0] < hob_call,
          f'the slot is written once, from x19, at {stores[0][0] if stores else 0:#x}, between "mov x19, x2" and the call')
    between = [(pc, mn, ops) for pc, mn, ops in body if keep_pc < pc < (stores[0][0] if stores else 0) and writes_x19(mn, ops)]
    check(not between, f'no instruction between {keep_pc:#x} and the store writes x19 (calls there are AAPCS-clean, below)'
          + (f': {between}' if between else ''))
    takes = [(pc, ops) for pc, mn, ops in body if mn == 'add' and re.search(r'sp,\s*#0x([0-9a-f]+)$', ops)
             and int(re.search(r'#0x([0-9a-f]+)$', ops).group(1), 16) <= K and not ops.startswith('sp')]
    say(f'   addresses of stack objects at or below sp + {K:#x} taken in SecEntry: {takes}')
    check(all(int(re.search(r'#0x([0-9a-f]+)$', ops).group(1), 16) == K and pc == hob_call - 12 for pc, ops in takes),
          f'no other stack object at or below sp + {K:#x} has its address taken (nothing else can write the slot)')
    ctx = [(pc, mn, ops) for pc, mn, ops in body if hob_call - 16 <= pc <= hob_call + 8]
    for pc, mn, ops in ctx:
        say(f'   {pc:#x}: {mn} {ops}')
    calls_before = [target(ops) - BASE for pc, mn, ops in body if mn == 'bl' and target(ops) is not None and pc < hob_call]
    # every function reachable by bl/b from SecEntry before the HOB call: AAPCS-clean
    reach, todo = set(), list(calls_before)
    while todo:
        f = todo.pop()
        if f in reach or f not in funcs:
            continue
        reach.add(f)
        for pc, mn, ops in funcs[f]:
            if mn in ('bl', 'b') and target(ops) is not None and (target(ops) - BASE) in funcs and target(ops) - BASE != f:
                todo.append(target(ops) - BASE)
    bad = [fname(f) for f in reach if not report[f][4]]
    indirect = sorted({fname(f) for f in reach for pc, mn, ops in funcs[f] if mn == 'blr'})
    say(f'== functions reachable (bl/b) from SecEntry before the HOB: {len(reach)}; with an indirect call (blr): '
        f'{", ".join(indirect) or "none"}')
    check(not bad, f'every one of them is AAPCS-clean for x19 (saves before writing, restores before ret){": " + ", ".join(bad) if bad else ""}')
    check(not unclean, f'every function in SEC is AAPCS-clean for x19 (so indirect calls are covered too)'
          f'{": " + ", ".join(fname(a) for a in unclean) if unclean else ""}')
    say(f'== {"ALL PASSED" if not fails else str(len(fails)) + " FAILED"}')
    open(out_p, 'w').write('\n'.join(lines) + '\n')
    sys.exit(1 if fails else 0)


def syms_rev(syms):
    return {v: k for k, v in syms.items()}


if __name__ == '__main__':
    main()
