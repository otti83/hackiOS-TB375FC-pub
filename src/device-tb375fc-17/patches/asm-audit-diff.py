#!/usr/bin/env python3
"""HakiOS inline-asm audit of a shipped kernel (notes/cpu/v40-build.md section 2, v41-build.md, v42-build.md).

Usage:
  asm-audit-diff.py KERNEL_A KERNEL_B      per-function counts of counter reads (MRS CNTVCT/CNTPCT) that differ between two kernels
  asm-audit-diff.py --seq KERNEL [--expect v40|v41|v42] [--listing FILE]
      1. SEQUENCE checks (reviewer v40 review 2, item 1): the order and kind of the system-register instructions each fixed asm string
         must produce, contiguous, in the function the code ends up in (register numbers normalized).
      2. VALUE-FLOW checks (v42, reviewer v41 review item 1), on the instructions with their addresses (function+0xOFFSET):
         - SGI target: the register each MSR ICC_SGI1R_EL1 / ICC_SGI0R_EL1 writes is built as a target (its definitions reach
           `mov #1` -> `lsl` (TargetList bit) and the Aff1 `bfi #16, #8`; for the probes also MRS MPIDR_EL1) and never from a counter
           read. This catches a %0/%1 swap (v40: the timing register went into ICC_SGI1R_EL1) without rejecting register reuse.
         - timings: the CNTVCT read after each probe SGI write (and around the PMR read) flows into a `sub` with the CNTVCT read
           before it.
         - DAIF: for each masked section (MRS R,DAIF + MSR DAIFSet) every path from the mask stays in the section until an
           MSR DAIF,R with the saved register (control-flow walk: a branch out or a RET while masked fails), R is not overwritten
           (calls clobber x0-x18), and each restore listed with its address (hk_pulse: the early return and the normal exit).
         - waitClear: each inlined copy re-reads the same GIC register (same base register, same offset) every iteration, tests the
           same bit, counts polls against 100000 and compares CNTVCT - start with CNTFRQ before giving up.
         - v41 D: each of the nine barrier strings, every site in the binary listed individually.
      v42 rev 2 (reviewer v42 review item 5): the SGI value must come from an ORR that joins the TargetList bit and the affinity fields
      (directly, or + INTID << 24); waitClear's tbnz/tbz must test the register its read wrote, and each compare must be followed by
      `b.ls` back to the poll count; an indirect branch (br) inside a DAIF-masked section fails.
      v43 (reviewer v42 review 2 item 5): an INTID added as `add R, Rorr, Rid, lsl #24` must be the probe's 0..15 loop variable (only
      `mov Rid, #0` and `add Rid, Rid, #1` define it, `cmp Rid, #0x10` bounds it); xzr in its place fails.
      Definitions are found by a backward walk in address order (good enough for the straight-line code checked here; every
      finding prints the addresses it used, so a reviewer can follow it in the listing).
  --listing FILE: use an llvm-objdump -d --no-show-raw-insn listing instead of disassembling KERNEL (also used for the negative tests,
  patches/asm-audit-selftest.py).
Background: for this Mach-O arm64 assembler ';' starts a comment; every instruction after the first ';' of an asm string was dropped.
"""
import collections
import re
import subprocess
import sys

LISTING = None


def disasm(k):
    if LISTING:
        return open(LISTING).read()
    return subprocess.run(['llvm-objdump', '-d', '--no-show-raw-insn', k], capture_output=True, text=True).stdout


class Ins:
    __slots__ = ('addr', 'off', 'mn', 'ops', 'func', 'target')

    def __init__(self, addr, off, mn, ops, func):
        self.addr, self.off, self.mn, self.func = addr, off, mn, func
        ops = re.sub(r'\s*//.*$', '', ops)
        ops = re.sub(r'\s+;.*$', '', ops)          # objdump's "; =1" value comments
        self.target = None
        m = re.search(r'\b0x([0-9a-f]+)\s*<', ops)
        if m and (mn == 'b' or mn.startswith('b.') or mn in ('bl', 'cbz', 'cbnz', 'tbz', 'tbnz')):
            self.target = int(m.group(1), 16)
        ops = re.sub(r'\s*<[^>]*>', '', ops)
        self.ops = ops.strip()

    def where(self):
        return '%s+0x%x' % (self.func, self.off)

    def __str__(self):
        return '%s %s' % (self.mn, self.ops)


def functions(k):
    funcs, cur, base = collections.OrderedDict(), None, 0
    for line in disasm(k).split('\n'):
        m = re.match(r'^([0-9a-f]+) <(.+)>:', line)
        if m:
            cur, base = m.group(2), int(m.group(1), 16)
            funcs[cur] = []
            continue
        m = re.match(r'^\s*([0-9a-f]+):\s+(\S+)\s*(.*)$', line)
        if cur and m:
            a = int(m.group(1), 16)
            funcs[cur].append(Ins(a, a - base, m.group(2).lower(), m.group(3).strip(), cur))
    return funcs


def norm(ins):
    ops = re.sub(r'\b[xw]([0-9]+|zr)\b', 'R', ins.ops.lower())
    return (ins.mn + ' ' + ops).strip()


def counts(k):
    c = collections.Counter()
    for f, ins in functions(k).items():
        if f.startswith('_hk') or f.startswith('_hakios') or 'ArmCpu' in f or 'armcpu' in f or 'LegacyDisplay' in f or 'native_legacy' in f:
            for i in ins:
                if i.mn == 'mrs' and re.search(r'cnt[vp]ct_el0', i.ops, re.I):
                    c[f] += 1
    return c


# ---------------------------------------------------------------- sequence checks (v41)
# (name, expected from, function regex, sequence)
CHECKS = [
    ('SGI probe: DAIF save + mask', 'v40', r'^_hk_pulse$', ['mrs R, daif', 'msr daifset, #0x3', 'isb']),
    ('SGI probe: timing before the SGI', 'v40', r'^_hk_pulse$', ['dsb ishst', 'isb', 'mrs R, cntvct_el0', 'isb']),
    ('SGI probe: SGI write then time', 'v40', r'^_hk_pulse$', ['msr icc_sgi1r_el1, R', 'isb', 'mrs R, cntvct_el0']),
    ('SGI probe: PMR read between ISBs and times', 'v40', r'^_hk_pulse$',
     ['isb', 'mrs R, cntvct_el0', 'isb', 'mrs R, icc_pmr_el1', 'isb', 'mrs R, cntvct_el0']),
    ('SGI probe: DAIF restore', 'v40', r'^_hk_pulse$', ['msr daif, R', 'isb']),
    ('K-smp first idle: vct + pct', 'v40', r'^_hakios_before_wfi$', ['isb', 'mrs R, cntvct_el0', 'mrs R, cntpct_el0']),
    ('ring wait: counter read', 'v40', r'^_hakios_prz_putc$', ['isb', 'mrs R, cntvct_el0']),
    ('ArmCpu counter(): ISB + MRS', 'v41', r'ArmCpu|armcpu', ['isb', 'mrs R, cntvct_el0']),
    ('ArmCpu v36 lock: DAIF save + mask', 'v41', r'ArmCpu|armcpu|spiIpi', ['mrs R, daif', 'msr daifset, #0x3']),
    ('ArmCpu signalCPU: SGI write', 'v41', r'^__ZN6ArmCpu9signalCPUEP5IOCPU$', ['dsb ishst', 'msr icc_sgi1r_el1, R', 'isb']),
    ('ArmCpu ipi_selftest: SGI write', 'v41', r'^_armcpu_ipi_selftest$', ['dsb ishst', 'msr icc_sgi1r_el1, R', 'isb']),
    ('ArmCpu selfprobe: DAIF mask', 'v41', r'^_armcpu_sgi_selfprobe$', ['mrs R, daif', 'msr daifset, #0x2', 'isb']),
    ('ArmCpu selfprobe: SGI1R write then time', 'v41', r'^_armcpu_sgi_selfprobe$', ['msr icc_sgi1r_el1, R', 'isb', 'mrs R, cntvct_el0']),
    ('ArmCpu selfprobe: SGI0R write', 'v41', r'^_armcpu_sgi_selfprobe$', ['dsb ishst', 'msr icc_sgi0r_el1, R', 'isb']),
    ('ArmCpu selfprobe: PMR timing', 'v41', r'^_armcpu_sgi_selfprobe$',
     ['isb', 'mrs R, cntvct_el0', 'isb', 'mrs R, icc_pmr_el1', 'isb', 'mrs R, cntvct_el0']),
    ('ArmCpu enableGic: ISB after SRE write', 'v41', r'ArmCpu', ['msr icc_sre_el1, R', 'isb']),
]


def find(ins, seq):
    n = [norm(i) for i in ins]
    for i in range(len(n) - len(seq) + 1):
        if n[i:i + len(seq)] == seq:
            return i
    return -1


def wanted(since, expect):
    order = {'v40': 0, 'v41': 1, 'v42': 2}
    return order[since] <= order[expect]


def report(name, since, expect, ok, detail):
    want = wanted(since, expect)
    tag = 'PASS' if ok else ('FAIL' if want else 'n/a')
    print('%-4s %-52s %-4s %s' % (tag, name, since, detail))
    return 1 if (want and not ok) else 0


def seqcheck(funcs, expect):
    bad = 0
    for name, since, fre, seq in CHECKS:
        hits = []
        for f, ins in funcs.items():
            if re.search(fre, f):
                i = find(ins, seq)
                if i >= 0:
                    hits.append(ins[i].where())
        bad += report(name, since, expect, bool(hits), ', '.join(hits[:3]) or '-')
    return bad


# ---------------------------------------------------------------- value flow (v42)
def reg(tok):
    tok = tok.strip().lower()
    m = re.fullmatch(r'[xw]([0-9]+)', tok)
    if m:
        return 'x' + m.group(1)
    return {'fp': 'x29', 'lr': 'x30', 'sp': 'sp', 'xzr': 'zr', 'wzr': 'zr'}.get(tok)


def regs_in(text):
    out = []
    for t in re.findall(r'\b(?:[xw][0-9]+|[xw]zr|sp|fp|lr)\b', text.lower()):
        r = reg(t)
        if r and r != 'zr':
            out.append(r)
    return out


NODEST = ('cmp', 'cmn', 'tst', 'msr', 'dsb', 'dmb', 'isb', 'ret', 'nop', 'dc', 'ic', 'at', 'tlbi', 'hint', 'yield', 'wfi', 'wfe',
          'b', 'cbz', 'cbnz', 'tbz', 'tbnz', 'ccmp', 'ccmn', 'brk', 'hvc', 'smc', 'prfm', 'br')
RMW = ('movk', 'bfi', 'bfxil', 'bfm')


def split_ops(ops):
    parts, depth, cur = [], 0, ''
    for ch in ops:
        if ch == '[':
            depth += 1
        elif ch == ']':
            depth -= 1
        if ch == ',' and depth == 0:
            parts.append(cur.strip())
            cur = ''
        else:
            cur += ch
    if cur.strip():
        parts.append(cur.strip())
    return parts


def defs_uses(i):
    """(registers written, registers read) of an instruction."""
    mn, parts = i.mn, split_ops(i.ops)
    if mn in ('bl', 'blr'):
        return {'x%d' % n for n in range(19)} | {'x30'}, set(regs_in(i.ops))
    if mn in NODEST or mn.startswith('b.'):
        return set(), set(regs_in(i.ops))
    wb = set()
    mem = [p for p in parts if p.startswith('[')]
    if mem and (mem[0].endswith('!') or len(parts) > parts.index(mem[0]) + 1 and mem[0].endswith(']')
                and re.match(r'#', parts[-1]) and mn.startswith(('ld', 'st'))):
        base = regs_in(mem[0])
        if base:
            wb.add(base[0])
    if mn.startswith('st'):          # stores: every register is a source (stxr's status register aside)
        return wb, set(regs_in(i.ops))
    if mn in ('ldp', 'ldnp', 'ldpsw', 'ldaxp', 'ldxp'):
        d = {r for r in (reg(parts[0]), reg(parts[1])) if r and r != 'zr'}
        return d | wb, set(regs_in(' '.join(parts[2:])))
    d = reg(parts[0]) if parts else None
    dset = {d} if d and d != 'zr' else set()
    src = set(regs_in(','.join(parts[1:])))
    if mn in RMW and d:
        src.add(d)
    return dset | wb, src


def def_of(ins, idx, r):
    """Index of the instruction that last wrote r before ins[idx] (backward in address order), or -1."""
    for k in range(idx - 1, -1, -1):
        if r in defs_uses(ins[k])[0]:
            return k
    return -1


def chain(ins, idx, r, depth=14, seen=None):
    """All instruction indices in the definition chain of r as read by ins[idx]."""
    seen = set() if seen is None else seen
    k = def_of(ins, idx, r)
    if k < 0 or k in seen or depth == 0:
        return seen
    seen.add(k)
    for s in defs_uses(ins[k])[1]:
        chain(ins, k, s, depth - 1, seen)
    return seen


def const_of(ins, idx, r):
    """Value of r at ins[idx] when it is built by mov/movk (else None)."""
    k = def_of(ins, idx, r)
    if k < 0:
        return None
    p = split_ops(ins[k].ops)
    if ins[k].mn == 'mov' and p[1].startswith('#'):
        return int(p[1][1:], 0) & 0xffffffffffffffff
    if ins[k].mn == 'movk':
        lo = const_of(ins, k, r)
        sh = int(re.search(r'lsl #(\d+)', ins[k].ops).group(1)) if 'lsl' in ins[k].ops else 0
        v = int(p[1].lstrip('#'), 0)
        return None if lo is None else (lo & ~(0xffff << sh)) | (v << sh)
    return None


def is_mrs(i, sysreg):
    return i.mn == 'mrs' and split_ops(i.ops)[1].lower() == sysreg


def is_msr(i, sysreg):
    return i.mn == 'msr' and split_ops(i.ops)[0].lower() == sysreg


def sgi_target(ins, idx, need_mpidr):
    src = reg(split_ops(ins[idx].ops)[1])
    c = chain(ins, idx, src)
    why = []
    if any(is_mrs(ins[k], 'cntvct_el0') or is_mrs(ins[k], 'cntpct_el0') for k in c):
        why.append('a counter read reaches it')
    one = [k for k in c if ins[k].mn == 'lsl' and len(split_ops(ins[k].ops)) == 3 and not split_ops(ins[k].ops)[2].startswith('#')
           and const_of(ins, k, reg(split_ops(ins[k].ops)[1])) == 1]
    if not one:
        why.append('no 1 << Aff0 (TargetList)')
    aff1 = [k for k in c if ins[k].mn == 'bfi' and re.search(r'#0x10, #0x8$|#16, #8$', ins[k].ops)]
    if not aff1:
        why.append('no Aff1 bfi #16,#8')
    mp = [k for k in c if is_mrs(ins[k], 'mpidr_el1')]
    if need_mpidr and not mp:
        why.append('not from MPIDR_EL1')
    # v42 rev 2 (reviewer v42 item 5): the composition itself. An ORR in the chain must join the TargetList bit (one operand's chain holds
    # the 1 << Aff0 lsl) with the affinity fields (the other operand's chain holds the Aff1 bfi); an `and` in its place (orr -> and)
    # leaves no such ORR. The register written must come from that ORR directly or through an INTID add (`add R, Rorr, Rid, lsl #24`).
    join = []
    for k in c:
        p = split_ops(ins[k].ops)
        if ins[k].mn != 'orr' or len(p) != 3 or p[2].startswith('#'):
            continue
        ca, cb = chain(ins, k, reg(p[1])) | {def_of(ins, k, reg(p[1]))}, chain(ins, k, reg(p[2])) | {def_of(ins, k, reg(p[2]))}
        if (set(one) & cb and set(aff1) & ca) or (set(one) & ca and set(aff1) & cb):
            join.append(k)
    if not join:
        why.append('no ORR joining TargetList and affinity')
    top = def_of(ins, idx, src)
    used_intid = []
    if top >= 0 and top not in join:
        tp = split_ops(ins[top].ops)
        if not (ins[top].mn == 'add' and len(tp) == 4 and re.fullmatch(r'lsl #(0x18|24)', tp[3]) and
                def_of(ins, top, reg(tp[1])) in join):
            why.append('written value is %s, not the ORR (or ORR + INTID << 24)' % ins[top])
        else:
            # v43 (reviewer v42 review 2 item 5): the shifted INTID must be the probe's loop variable: a register (not xzr) whose
            # definitions are the loop's `mov R, #0` and `add R, R, #0x1`, with a `cmp R, #0x10` bound in the function.
            ri = reg(tp[2])
            # the definition reaching the add is the loop step `add R, R, #1`, whose own input comes from `mov R, #0`, and the step is
            # followed by `cmp R, #0x10` (the loop bound)
            ok_r = bool(ri) and ri != 'zr'
            d1 = def_of(ins, top, ri) if ok_r else -1
            sp1 = split_ops(ins[d1].ops) if d1 >= 0 else []
            step = [d1] if d1 >= 0 and ins[d1].mn == 'add' and len(sp1) == 3 and reg(sp1[0]) == ri and reg(sp1[1]) == ri and sp1[2] == '#0x1' else []
            d0 = def_of(ins, d1, ri) if step else -1
            init = [d0] if d0 >= 0 and ins[d0].mn == 'mov' and split_ops(ins[d0].ops)[1] in ('#0x0', '#0') else []
            bound = [k for k in range(d1 + 1, min(len(ins), d1 + 4)) if step and ins[k].mn == 'cmp'
                     and reg(split_ops(ins[k].ops)[0]) == ri and split_ops(ins[k].ops)[1] == '#0x10']
            if not (ok_r and init and step and bound):
                why.append('INTID operand %s of %s is not the 0..15 loop variable' % (tp[2], ins[top]))
            else:
                used_intid.extend([init[0], step[0], bound[0]])
    used = sorted(set(one[:1] + aff1[:1] + mp[:1] + join[:1] + used_intid))
    return (not why), ('%s <- %s' % (src, ' '.join('+0x%x' % ins[k].off for k in used)) if not why else '; '.join(why))


def flows_into_sub(ins, idx_after, r_after, idx_before):
    """A later `sub _, r_after, rb` (before r_after is overwritten) whose rb is defined by ins[idx_before]."""
    for k in range(idx_after + 1, min(len(ins), idx_after + 64)):
        p = split_ops(ins[k].ops)
        if ins[k].mn in ('sub', 'subs') and len(p) == 3 and reg(p[1]) == r_after and reg(p[2]) and def_of(ins, k, reg(p[2])) == idx_before:
            return k
        if r_after in defs_uses(ins[k])[0]:
            return -1
    return -1


def succ(ins, k, index):
    i, out = ins[k], []
    uncond = i.mn in ('b', 'ret', 'br') or (i.mn == 'b' and i.target)
    if i.target is not None and i.mn != 'bl':
        out.append(index.get(i.target, ('out', i.target)))
    if not uncond and i.mn != 'ret' and k + 1 < len(ins):
        out.append(k + 1)
    return out


def daif_section(ins, s):
    """ins[s] = MRS Rsave, DAIF followed by MSR DAIFSet: walk every path while masked. Returns (ok, detail)."""
    rsave = reg(split_ops(ins[s].ops)[0])
    index = {ins[k].addr: k for k in range(len(ins))}
    work, masked, restores, bad = [s + 2], set(), [], []
    while work:
        k = work.pop()
        if not isinstance(k, int):
            bad.append('leaves masked to 0x%x' % k[1])
            continue
        if k in masked:
            continue
        masked.add(k)
        i = ins[k]
        if is_msr(i, 'daif'):
            if reg(split_ops(i.ops)[1]) != rsave:
                bad.append('+0x%x restores from %s, not the saved %s' % (i.off, split_ops(i.ops)[1], rsave))
            restores.append(k)
            continue                         # unmasked from here
        if i.mn == 'ret' or i.mn.startswith('reta') or i.mn == 'eret':
            bad.append('+0x%x returns masked' % i.off)
            continue
        if i.mn in ('br', 'braa', 'brab', 'braaz', 'brabz'):   # v42 rev 2: an indirect branch cannot be followed: a failure
            bad.append('+0x%x unresolved indirect branch while masked (%s)' % (i.off, i))
            continue
        if rsave in defs_uses(i)[0]:
            bad.append('+0x%x overwrites the saved %s (%s)' % (i.off, rsave, i))
        work.extend(succ(ins, k, index))
    return restores, bad


def flowcheck(funcs, expect):
    bad = 0
    sel = {f: ins for f, ins in funcs.items() if re.search(r'^_hk_pulse$|ArmCpu|armcpu|spiIpi|parkCore', f)}

    # SGI target value
    for f, ins in sel.items():
        for k, i in enumerate(ins):
            for sr in ('icc_sgi1r_el1', 'icc_sgi0r_el1'):
                if is_msr(i, sr):
                    probe = f in ('_hk_pulse', '_armcpu_sgi_selfprobe')
                    ok, d = sgi_target(ins, k, probe)
                    since = 'v40' if f == '_hk_pulse' else 'v41'
                    bad += report('flow: %s value is the target' % sr[4:9].upper(), since, expect, ok, '%s %s' % (i.where(), d))
    # timings around the probe SGI write and the PMR read
    for f in ('_hk_pulse', '_armcpu_sgi_selfprobe'):
        ins = sel.get(f, [])
        since = 'v40' if f == '_hk_pulse' else 'v41'
        n = 0
        for k, i in enumerate(ins):
            if is_msr(i, 'icc_sgi1r_el1') and k + 2 < len(ins) and is_mrs(ins[k + 2], 'cntvct_el0'):
                pre = [j for j in range(max(0, k - 4), k) if is_mrs(ins[j], 'cntvct_el0')]
                ra = reg(split_ops(ins[k + 2].ops)[0])
                s = flows_into_sub(ins, k + 2, ra, pre[-1]) if pre else -1
                n += 1
                bad += report('flow: SGI write time = after - before', since, expect, s >= 0,
                              '%s: +0x%x - +0x%x at +0x%x' % (i.where(), ins[k + 2].off, ins[pre[-1]].off if pre else 0, ins[s].off if s >= 0 else 0))
            if is_mrs(i, 'icc_pmr_el1') and 2 <= k < len(ins) - 2 and is_mrs(ins[k - 2], 'cntvct_el0') and is_mrs(ins[k + 2], 'cntvct_el0'):
                rb = reg(split_ops(ins[k + 2].ops)[0])
                s = flows_into_sub(ins, k + 2, rb, k - 2)
                n += 1
                bad += report('flow: PMR read time = after - before', since, expect, s >= 0,
                              '%s: +0x%x - +0x%x at +0x%x' % (i.where(), ins[k + 2].off, ins[k - 2].off, ins[s].off if s >= 0 else 0))
        if n < 2:
            bad += report('flow: probe timings found', since, expect, False, '%s: %d of 2' % (f, n))
    # DAIF masked sections
    for f, need, since in (('_hk_pulse', 2, 'v40'), ('__ZL15spiIpiConfiguremjy', 1, 'v41'), ('_armcpu_sgi_selfprobe', 1, 'v41')):
        ins = sel.get(f, [])
        found = 0
        for k in range(len(ins) - 1):
            if is_mrs(ins[k], 'daif') and ins[k + 1].mn == 'msr' and split_ops(ins[k + 1].ops)[0].lower() == 'daifset':
                if f == '_hk_pulse':   # the SGI probe's section: the one with the SGI write
                    end = next((j for j in range(k, min(len(ins), k + 400)) if is_msr(ins[j], 'icc_sgi1r_el1')), -1)
                    if end < 0:
                        continue
                found += 1
                restores, why = daif_section(ins, k)
                isb = all(r + 1 < len(ins) and ins[r + 1].mn == 'isb' for r in restores) if f != '__ZL15spiIpiConfiguremjy' else True
                ok = not why and len(restores) >= need and isb
                d = 'save %s at +0x%x, restores %s' % (split_ops(ins[k].ops)[0], ins[k].off, ' '.join('+0x%x' % ins[r].off for r in sorted(restores)))
                if why:
                    d += ' | ' + '; '.join(why[:3])
                if not isb:
                    d += ' | a restore without ISB'
                bad += report('flow: DAIF restored on every exit (%d+)' % need, since, expect, ok, '%s %s' % (f, d))
        if not found:
            bad += report('flow: DAIF masked section found', since, expect, False, f)
    # waitClear (4 call sites: initDistributor x2, wakeRedistributor x2)
    sites = 0
    for f, ins in sel.items():
        index = {ins[k].addr: k for k in range(len(ins))}
        for k in range(len(ins) - 4):
            if not (is_mrs(ins[k], 'cntfrq_el0') and ins[k + 1].mn == 'isb' and is_mrs(ins[k + 2], 'cntvct_el0')):
                continue
            # a waitClear start is followed by its first 32-bit GIC register read (v42: ArmCpu's timer diagnostics also read CNTFRQ +
            # ISB + CNTVCT, then load 64-bit counters: not a waitClear; a waitClear that lost its read is caught by the site count)
            if not (ins[k + 3].mn == 'ldr' and split_ops(ins[k + 3].ops)[0].lower().startswith('w')):
                continue
            sites += 1
            rf, rs = reg(split_ops(ins[k].ops)[0]), reg(split_ops(ins[k + 2].ops)[0])
            ld, tb = ins[k + 3], ins[k + 4]
            why = []
            if not (ld.mn == 'ldr' and tb.mn == 'tbnz'):
                why.append('no first read + tbnz')
                bad += report('flow: waitClear re-read/compare/branch', 'v41', expect, False, '%s %s' % (ins[k].where(), why))
                continue
            mem, bit = split_ops(ld.ops)[1], split_ops(tb.ops)[1]
            base = regs_in(mem)[0]
            # the loop: everything reachable from the tbnz target, not following the exit edge (tbz to the success path)
            seen, work, loop = set(), [index.get(tb.target)], []
            while work:
                j = work.pop()
                if j is None or j in seen or not isinstance(j, int):
                    continue
                seen.add(j)
                i = ins[j]
                loop.append(j)
                if i.mn == 'ret':
                    continue
                if i.mn == 'tbz':
                    work.append(j + 1)       # stay in the loop; the taken edge is the success exit
                    continue
                work.extend(succ(ins, j, index))
            loop.sort()
            if reg(split_ops(tb.ops)[0]) != reg(split_ops(ld.ops)[0]):
                why.append('first tbnz tests %s, not the value read (%s)' % (split_ops(tb.ops)[0], split_ops(ld.ops)[0]))
            rr = [j for j in loop if ins[j].mn == 'ldr' and split_ops(ins[j].ops)[1] == mem]
            # v42 rev 2 (reviewer v42 item 5): the tbz must test the register the re-read wrote (tbz w13 -> w11 fails)
            tz = [j for j in loop if ins[j].mn == 'tbz' and split_ops(ins[j].ops)[1] == bit and j - 1 in rr
                  and reg(split_ops(ins[j].ops)[0]) == reg(split_ops(ins[j - 1].ops)[0])]
            inc = [j for j in loop if ins[j].mn == 'add' and j + 1 in rr and re.fullmatch(r'(w\d+), \1, #0x1', ins[j].ops)]
            lim = [j for j in loop if ins[j].mn == 'cmp' and inc and split_ops(ins[j].ops)[0] == split_ops(ins[inc[0]].ops)[0]
                   and const_of(ins, j, reg(split_ops(ins[j].ops)[1]) or 'none') == 100000]
            tm = [j for j in loop if is_mrs(ins[j], 'cntvct_el0') and ins[j - 1].mn == 'isb' and ins[j + 1].mn == 'sub'
                  and reg(split_ops(ins[j + 1].ops)[2]) == rs and ins[j + 2].mn == 'cmp' and reg(split_ops(ins[j + 2].ops)[1]) == rf]
            back = [j for j in loop if ins[j].target is not None and inc and index.get(ins[j].target) == inc[0]]
            # v42 rev 2: after each compare, the branch that keeps polling is `b.ls` (unsigned <=) back to the poll count (b.ls -> b.hi fails)
            for name, at in (('count', lim[0] if lim else None), ('time', tm[0] + 2 if tm else None)):
                if at is None:
                    continue
                nx = ins[at + 1] if at + 1 < len(ins) else None
                if not (nx and nx.mn == 'b.ls' and inc and index.get(nx.target) == inc[0]):
                    why.append('after the %s compare +0x%x: %s, not b.ls to the poll count' % (name, ins[at].off, nx if nx else '-'))
            clob = [j for j in loop if defs_uses(ins[j])[0] & {base, rs, rf}]
            if len(rr) != 1:
                why.append('re-read of %s: %d' % (mem, len(rr)))
            if not tz:
                why.append('no tbz %s right after the re-read' % bit)
            if not inc:
                why.append('no poll count before the re-read')
            if not lim:
                why.append('no compare with 100000')
            if not tm:
                why.append('no ISB+CNTVCT - start vs CNTFRQ')
            if len(back) < 2:
                why.append('back edges to the poll count: %d' % len(back))
            if clob:
                why.append('loop overwrites %s' % ', '.join('+0x%x' % ins[j].off for j in clob))
            d = '%s: %s bit %s, re-read +0x%x, tbz +0x%x, count +0x%x vs 100000 +0x%x, time +0x%x vs %s' % (
                ins[k].where(), mem, bit, ins[rr[0]].off if rr else 0, ins[tz[0]].off if tz else 0, ins[inc[0]].off if inc else 0,
                ins[lim[0]].off if lim else 0, ins[tm[0]].off if tm else 0, rf) if not why else '%s: %s' % (ins[k].where(), '; '.join(why))
            bad += report('flow: waitClear re-read/compare/branch', 'v41', expect, not why, d)
    bad += report('flow: waitClear sites (4 calls in ArmCpu.cpp)', 'v41', expect, sites == 4, '%d found' % sites)
    # v41 D: the nine barrier strings, each site
    D = [('D1 SRE write + ISB', r'enableGic', 'icc_sre_el1', None, ['isb'], 1),
         ('D2 IGRPEN1 + DSB SY + ISB (enableGic)', r'enableGic', 'icc_igrpen1_el1', 'reg', ['dsb sy', 'isb'], 1),
         ('D3 IGRPEN1 + DSB SY + ISB (quiesceCPU)', r'quiesceCPU', 'icc_igrpen1_el1', 'reg', ['dsb sy', 'isb'], 1),
         ('D4 EOIR1 + ISB (interrupt)', r'9interruptEv', 'icc_eoir1_el1', None, ['isb'], 1),
         ('D5 EOIR1 + ISB (selfprobe)', r'^_armcpu_sgi_selfprobe$', 'icc_eoir1_el1', None, ['isb'], 1),
         ('D6 EOIR0 + ISB (selfprobe)', r'^_armcpu_sgi_selfprobe$', 'icc_eoir0_el1', None, ['isb'], 1),
         ('D7 DAIF restore + ISB (selfprobe)', r'^_armcpu_sgi_selfprobe$', 'daif', None, ['isb'], 1),
         ('D8 CNTV_CTL + ISB (enableCPUTimeBase)', r'enableCPUTimeBase', 'cntv_ctl_el0', None, ['isb'], 1)]
    for name, fre, sr, srcf, after, want in D:
        sites, ok = [], True
        for f, ins in sel.items():
            if not re.search(fre, f):
                continue
            for k, i in enumerate(ins):
                if is_msr(i, sr) and (srcf is None or split_ops(i.ops)[1].lower() not in ('xzr', 'wzr')):
                    got = [norm(x) for x in ins[k + 1:k + 1 + len(after)]]
                    good = got == after
                    ok = ok and good
                    sites.append('%s%s' % (i.where(), '' if good else ' (then %s)' % ', '.join(got)))
        bad += report('flow: ' + name, 'v41', expect, ok and len(sites) == want, ', '.join(sites) or '-')
    sites, ok = [], True
    for f, ins in sel.items():
        if 'startCPU' not in f:
            continue
        for k, i in enumerate(ins):
            if i.mn.startswith('b.') and i.target is not None and i.target < i.addr and any(
                    x.mn == 'dc' and x.ops.lower().startswith('civac') for x in ins[max(0, k - 4):k]):
                got = [norm(x) for x in ins[k + 1:k + 3]]
                ok = ok and got == ['dsb sy', 'isb']
                sites.append('%s%s' % (ins[k + 1].where(), '' if got == ['dsb sy', 'isb'] else ' (%s)' % ', '.join(got)))
    bad += report('flow: D9 DSB SY + ISB after DC CIVAC (cleanToMemory x3)', 'v41', expect, ok and len(sites) == 3, ', '.join(sites) or '-')
    return bad


if __name__ == '__main__':
    args = sys.argv[1:]
    if '--listing' in args:
        j = args.index('--listing')
        LISTING = args[j + 1]
        del args[j:j + 2]
    if args[0] == '--seq':
        k = args[1]
        expect = args[3] if len(args) > 3 and args[2] == '--expect' else 'v40'
        funcs = functions(k)
        print('== sequences')
        b = seqcheck(funcs, expect)
        print('== value flow')
        b += flowcheck(funcs, expect)
        print('== %s' % ('ALL PASS' if not b else '%d FAIL' % b))
        sys.exit(1 if b else 0)
    a = counts(args[0])
    b = counts(args[1])
    for f in sorted(set(a) | set(b)):
        if a[f] != b[f]:
            print('%-60s A %2d  B %2d' % (f, a[f], b[f]))
    print('functions with counter reads: A', len(a), 'B', len(b))
