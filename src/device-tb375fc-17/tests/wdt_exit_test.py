#!/usr/bin/env python3
"""HakiOS v10 host test: every exit returns to Android (notes/review-autoreturn/DESIGN-v10.md).

  wdt_exit_test.py KERNEL_UNSTRIPPED PAYLOAD_KERNEL PAYLOAD_PATCH_LOG DARWINBOOT_EFI

Static checks on the BUILT binaries (llvm-objdump, a tiny mov/movz/movk/orr/str interpreter), with the constants
written out here explicitly (reviewer: a test must not derive the expected value from the decoded one):

kernel (the unstripped XNU, our functions = every symbol _hk_* / _hakios_* plus _start_first_cpu):
  K1     start_first_cpu stores LENGTH 0xf808 (31 s), RESTART 0x1971, MODE KMODE to 0x1c00a000 +4/+8/+0, 32-bit,
         in that order.
  BACK   a backstop sequence exists: 32-bit stores [B,#4] (computed length), [B,#8] = 0x1971, [B] = KMODE, then
         `dsb sy`, all through one base register; hk_exit, hk_reset and hakios_panic_finish reach it (inline or bl).
  OFF    no store of 0x22000000 (MODE = key only, the watchdog off) in any of our functions; no wfi/wfe in hk_exit or
         hk_reset.
  SMC    hk_reset has exactly one `smc #0`; 0x84000009 is materialised; x1, x2, x3 are zeroed before it; after it there
         is no RESTART (0x1971) store and the function ends in a branch-to-self spin.
  PULSE  in hk_pulse every call that leads to the exit (bl hk_exit / panic) comes before the RESTART store (the kick).
  MARK   hakios_mark's kick is conditional (a cbnz/cbz/b.cond before the RESTART store).
payload kernel (the panic screen placed by patch-xnu-entry-probe.py; its range from the patch log):
  PARK   the range has `smc #0`, reads CNTPCT_EL0, and has no `wfe`/`wfi`.
DarwinBoot.efi:
  DB     a store sequence to 0x1c00a000: +4 = 0xf808, +8 = 0x1971, +0 = 0x22000081, then dsb; no 0x22000000 store.
v11: KMODE (the kernel's MODE: K1 and the backstop) = 0x2200007D, the preloader's own value; no 0x22000081 store may
remain in our kernel functions (check K81). DarwinBoot (the FD, unchanged) still stores 0x22000081 (DB).
"""
import re
import subprocess
import sys

OBJDUMP = '/usr/lib/llvm-18/bin/llvm-objdump'
NM = '/usr/lib/llvm-18/bin/llvm-nm'
kernel, pkernel, plog, dbefi = sys.argv[1:5]
results = []
KMODE = 0x2200007D      # v11, written out explicitly (not derived from the decoded value)
DBMODE = int(__import__("os").environ.get("DBMODE", "0x22000081"), 16)   # DarwinBoot: v10 FD 0x22000081; v21 FD 0x2200007D (DBMODE=0x2200007d)


def check(name, ok, detail=''):
    results.append((name, ok))
    print(f'{"PASS" if ok else "FAIL"} {name}: {detail}')


def parse(dis):
    """{function: [(op, args, raw_line)]}"""
    funcs, cur = {}, None
    for line in dis.splitlines():
        m = re.match(r'^[0-9a-f]+ <(.+)>:$', line.strip())
        if m:
            cur = m.group(1)
            funcs[cur] = []
            continue
        m = re.match(r'\s*([0-9a-f]+):\s+(\S+)\s*(.*)', line)
        if m and cur is not None:
            args = [a.strip() for a in re.sub(r'\s*(;|//).*', '', m.group(3)).split(',')] if m.group(3) else []
            funcs[cur].append((int(m.group(1), 16), m.group(2), args, line))
    return funcs


def target(ar):
    """the address of a direct branch operand like '0x284c <.text+0x184c>'"""
    m = re.match(r'(0x[0-9a-f]+)\b', ar[0]) if ar else None
    return int(m.group(1), 16) if m else None


def run(insns):
    """Interpret constants; return events: ('str', idx, width, base, off, value|None), ('dsb', idx), ..."""
    regs, ev = {}, []
    def key(r): return 'x' + r[1:] if r[0] in 'wx' and r[1:].isdigit() else r
    for i, (addr, op, a, raw) in enumerate(insns):
        try:
            if op in ('mov', 'movz') and len(a) >= 2 and a[1].startswith('#'):
                v = int(a[1][1:], 0)
                if len(a) > 2 and 'lsl' in a[2]:
                    v <<= int(a[2].split('#')[1], 0)
                regs[key(a[0])] = v & (0xffffffff if a[0][0] == 'w' else (1 << 64) - 1)
            elif op == 'mov' and len(a) == 2 and a[1] in ('xzr', 'wzr'):
                regs[key(a[0])] = 0
            elif op == 'mov' and len(a) == 2:
                regs[key(a[0])] = regs.get(key(a[1]))
            elif op == 'movk':
                shift = int(a[2].split('#')[1], 0) if len(a) > 2 else 0
                v = regs.get(key(a[0])) or 0
                regs[key(a[0])] = (v & ~(0xffff << shift)) | (int(a[1][1:], 0) << shift)
            elif op == 'orr' and len(a) == 3 and a[1] in ('wzr', 'xzr') and a[2].startswith('#'):
                regs[key(a[0])] = int(a[2][1:], 0)
            elif op in ('str', 'stur') and a and a[0][0] in 'wx':
                m = re.match(r'\[(\w+)(?:,\s*#(-?0x[0-9a-f]+|-?\d+))?\]', ','.join(a[1:]))
                if m:
                    val = 0 if a[0] in ('wzr', 'xzr') else regs.get(key(a[0]))
                    ev.append(('str', i, 32 if a[0][0] == 'w' else 64, key(m.group(1)), int(m.group(2), 0) if m.group(2) else 0, val,
                               regs.get(key(m.group(1)))))
            elif op == 'dsb':
                ev.append(('dsb', i, a[0] if a else ''))
            elif op in ('bl', 'blr', 'b') or op.startswith('b.') or op in ('cbz', 'cbnz', 'tbz', 'tbnz', 'ret'):
                ev.append(('br', i, op, raw))
                if op in ('bl', 'blr'):
                    for r in range(0, 19):
                        regs.pop(f'x{r}', None)
            elif op == 'smc':
                ev.append(('smc', i, a[0] if a else ''))
            elif a and re.match(r'[wx]\d+$', a[0]):
                regs.pop(key(a[0]), None)
        except (ValueError, IndexError):
            if a and re.match(r'[wx]\d+$', a[0]):
                regs.pop(key(a[0]), None)
    return ev


def backstop_at(ev):
    """indices of backstop sequences: str32 [B,#4], str32 [B,#8]=0x1971, str32 [B]=0x22000081, dsb sy (no other str between)"""
    hits = []
    strs = [e for e in ev if e[0] in ('str', 'dsb')]
    for j in range(len(strs) - 3):
        a, b, c, d = strs[j:j + 4]
        if (a[0] == b[0] == c[0] == 'str' and d[0] == 'dsb' and a[2] == b[2] == c[2] == 32 and a[3] == b[3] == c[3]
                and (a[4], b[4], c[4]) == (4, 8, 0) and b[5] == 0x1971 and c[5] == KMODE and d[2] == 'sy'):
            hits.append((a[1], a[5], a[6]))
    return hits


# ---------------- kernel ----------------
syms = subprocess.run([NM, kernel], capture_output=True, text=True, check=True).stdout
# Mach-O: llvm-nm marks __TEXT_EXEC symbols S/s (section), not T/t. Data (b/d) is left out.
ours = sorted({l.split()[-1] for l in syms.splitlines() if re.search(r' [tTsS] _(hk_|hakios_)\w*$', l)} | {'_start_first_cpu'})
dis = subprocess.run([OBJDUMP, '-d', '--no-show-raw-insn', '--disassemble-symbols=' + ','.join(ours), kernel],
                     capture_output=True, text=True, check=True).stdout
F = parse(dis)
print(f'kernel: {len(F)} of our functions disassembled: ' + ' '.join(sorted(F)))
E = {f: run(ins) for f, ins in F.items()}

# K1
k1 = [e for e in E.get('_start_first_cpu', []) if e[0] == 'str' and e[6] is not None and 0x1c00a000 <= e[6] + e[4] < 0x1c00a010][:3]
k1v = [(e[6] + e[4], e[5], e[2]) for e in k1]
check('K1', k1v == [(0x1c00a004, 0xf808, 32), (0x1c00a008, 0x1971, 32), (0x1c00a000, KMODE, 32)],
      ', '.join(f'[{a:#x}]={v:#x}/{w}' for a, v, w in k1v))

# K81 (v11): the old MODE value is gone from every one of our kernel functions
old = [(f, hex(e[5])) for f, ev in E.items() for e in ev if e[0] == 'str' and e[5] == 0x22000081]
check('K81', not old, f'0x22000081 stores in our kernel functions: {old}')

# BACK
bs = {f: backstop_at(ev) for f, ev in E.items()}
holders = {f for f, h in bs.items() if h}
def reaches(f, seen=()):
    if f in holders:
        return True
    for e in E.get(f, []):
        if e[0] == 'br' and e[2] == 'bl':
            m = re.search(r'<(_[\w.]+)>', e[3])
            if m and m.group(1) in E and m.group(1) not in seen and reaches(m.group(1), seen + (f,)):
                return True
    return False
need = ['_hk_exit', '_hk_reset', '_hakios_panic_finish']
present = [f for f in need if f in E]
check('BACK', bool(holders) and all(reaches(f) for f in present) and '_hakios_panic_finish' in present,
      f'sequence in {sorted(holders)}; reached from ' + ', '.join(f'{f}={reaches(f)}' for f in present)
      + ('' if '_hk_exit' in E else ' (hk_exit inlined into its callers)'))

# OFF
offs = [(f, F[f][e[1]][0]) for f, ev in E.items() for e in ev if e[0] == 'str' and e[5] == 0x22000000]
waits = [(f, a) for f in ('_hk_exit', '_hk_reset') for (a, op, _, _) in F.get(f, []) if op in ('wfi', 'wfe')]
built = [(f, a) for f, ins in F.items() for (a, op, ar, _) in ins if op in ('mov', 'movz') and len(ar) > 2 and ar[1] == '#0x2200'
         and 'lsl #16' in ar[2] and not any(o == 'movk' for (_, o, _, _) in ins[ins.index((a, op, ar, _)) + 1: ins.index((a, op, ar, _)) + 4])]
check('OFF', not offs and not waits, f'0x22000000 stores {offs}, wfi/wfe in exit/reset {waits}, bare 0x2200<<16 builds {built}')

# SMC
r = F.get('_hk_reset', [])
ev = E.get('_hk_reset', [])
smcs = [i for i, (a, op, ar, _) in enumerate(r) if op == 'smc']
const = any(op in ('mov', 'movz', 'movk') and '0x8400' in ' '.join(ar) for (_, op, ar, _) in r) and \
    any(op in ('mov', 'movz') and ar and ar[0] in ('x0', 'w0', 'x8', 'w8', 'x9', 'w9', 'x10', 'w10', 'x11', 'w11') and ar[1] in ('#0x9', '#9') for (_, op, ar, _) in r) or \
    any('0x84000009' in raw for (_, _, _, raw) in r)
zero = {}
if smcs:
    for (_, op, ar, _) in r[:smcs[0]]:
        if op == 'mov' and len(ar) == 2 and ar[0] in ('x1', 'x2', 'x3', 'w1', 'w2', 'w3'):
            zero[ar[0][1:]] = ar[1] in ('xzr', 'wzr', '#0x0', '#0')
        elif ar and ar[0] in ('x1', 'x2', 'x3', 'w1', 'w2', 'w3'):
            zero[ar[0][1:]] = False
after_kick = [e for e in ev if e[0] == 'str' and smcs and e[1] > smcs[0] and e[5] == 0x1971]
spin = any(op == 'b' and target(ar) == a for (a, op, ar, _) in r[smcs[0]:]) if smcs else False
check('SMC', len(smcs) == 1 and const and all(zero.get(k) for k in '123') and not after_kick and spin,
      f'smc count {len(smcs)}, 0x84000009 built {const}, x1..x3 zeroed {zero}, kicks after smc {len(after_kick)}, self-branch spin {spin}')

# PULSE
p = E.get('_hk_pulse', [])
kick = [e[1] for e in p if e[0] == 'str' and e[4] == 8 and e[5] == 0x1971]
exits = [e[1] for e in p if e[0] == 'br' and e[2] == 'bl' and re.search(r'<_(hk_exit|hk_reset|panic)\b', e[3])]
# The compiler puts the noreturn exit calls in cold blocks AFTER the kick in the linear layout, so check the control
# flow: each exit call after the kick must sit in a block entered only by a forward conditional branch that is taken
# BEFORE the kick (the deadline checks), with no ret / unconditional branch between that block start and the call.
# Every forward conditional branch taken before the kick to a block after it is a deadline: follow that block (and its
# unconditional branches) to its end; it must reach bl hk_exit / hk_reset / panic, never a ret or the kick. Four are
# expected: test C, test 1, the stall and the observation limit.
P = F.get('_hk_pulse', [])
idx = {x[0]: i for i, x in enumerate(P)}
ok_p, why, reached = bool(kick) and bool(exits), [], 0
if ok_p:
    k = min(kick)
    fwd = sorted({target(ar) for (a, op, ar, _) in P[:k]
                  if (op.startswith('b.') or op in ('cbz', 'cbnz', 'tbz', 'tbnz')) and target(ar) is not None and target(ar) > P[k][0]})
    for t in fwd:
        i, steps, end = idx.get(t), 0, 'not in the function'
        while i is not None and steps < 200:
            a, op, ar, raw = P[i]
            if op == 'bl' and re.search(r'<_(hk_exit|hk_reset|panic)\b', raw):
                end = re.search(r'<_(\w+)', raw).group(1)
                break
            if op in ('ret', 'br') or i == k:
                end = 'ret/kick'
                break
            i = idx.get(target(ar)) if op == 'b' else i + 1
            steps += 1
        why.append(f'{t:#x} -> {end}')
        if end in ('hk_exit', 'hk_reset', 'panic'):
            reached += 1
    ok_p = reached >= 4 and reached == len(fwd)
check('PULSE', ok_p, f'kick (RESTART store) at insn {kick}; deadline branches before it: ' + ', '.join(why) + f' ({reached} reach the exit, 4 expected)')

# MARK
m_ = F.get('_hakios_mark', [])
mk = [e[1] for e in E.get('_hakios_mark', []) if e[0] == 'str' and e[4] == 8 and e[5] == 0x1971]
bl_kick = [i for i, (_, op, _, raw) in enumerate(m_) if op == 'bl' and '<_hk_kick' in raw]
cond = any(op in ('cbz', 'cbnz', 'tbz', 'tbnz') or op.startswith('b.') for (_, op, _, _) in m_[:(mk or bl_kick or [0])[0]])
check('MARK', bool(mk or bl_kick) and cond, f'kick at {mk or bl_kick}, a conditional branch before it {cond}')

# ---------------- payload panic screen ----------------
log = open(plog).read()
m = re.search(r'panic screen \((0x[0-9a-f]+) bytes at (0x[0-9a-f]+)', log)
if m:
    size, start = int(m.group(1), 16), int(m.group(2), 16)
    d = subprocess.run([OBJDUMP, '-d', '--no-show-raw-insn', f'--start-address={start:#x}', f'--stop-address={start + size:#x}', pkernel],
                       capture_output=True, text=True).stdout
    ops = [l.split()[1] for l in d.splitlines() if re.match(r'\s*[0-9a-f]+:\s', l) and len(l.split()) > 1]
    cnt = 'cntpct_el0' in d.lower()
    check('PARK', 'smc' in ops and cnt and 'wfe' not in ops and 'wfi' not in ops,
          f'range {start:#x}+{size:#x}: {len(ops)} insns, smc {ops.count("smc")}, CNTPCT read {cnt}, wfe {ops.count("wfe")}, wfi {ops.count("wfi")}')
else:
    check('PARK', False, 'panic screen range not found in the patch log')

# ---------------- DarwinBoot ----------------
d = subprocess.run([OBJDUMP, '-d', '--no-show-raw-insn', dbefi], capture_output=True, text=True, check=True).stdout
ins = [(int(mm.group(1), 16), mm.group(2), [x.strip() for x in re.sub(r'\s*(;|//).*', '', mm.group(3)).split(',')] if mm.group(3) else [], l)
       for l in d.splitlines() for mm in [re.match(r'\s*([0-9a-f]+):\s+(\S+)\s*(.*)', l)] if mm]
ev = run(ins)
seq, offs = [], []
strs = [e for e in ev if e[0] in ('str', 'dsb')]
for j in range(len(strs) - 3):
    a, b, c, dd = strs[j:j + 4]
    if a[0] == b[0] == c[0] == 'str' and dd[0] == 'dsb' and a[6] is not None and b[6] is not None and c[6] is not None:
        if [(a[6] + a[4], a[5], a[2]), (b[6] + b[4], b[5], b[2]), (c[6] + c[4], c[5], c[2])] == \
                [(0x1c00a004, 0xf808, 32), (0x1c00a008, 0x1971, 32), (0x1c00a000, DBMODE, 32)]:
            seq.append(hex(ins[a[1]][0]))
offs = [hex(ins[e[1]][0]) for e in ev if e[0] == 'str' and e[5] == 0x22000000]
# The arm is either inlined (one sequence per use) or a function (sequences x calls): two uses are expected, at the
# boot request and right before ExitBootServices. A call counts when its target is at most 0x40 bytes before the sequence.
calls = 0
for s_ in seq:
    s_ = int(s_, 16)
    calls += sum(1 for (_, op, ar, _) in ins if op == 'bl' and target(ar) is not None and s_ - 0x40 <= target(ar) <= s_)
uses = max(len(seq), calls)
check('DB', bool(seq) and not offs and uses >= 2, f'TOPRGU arm sequences at {seq}, called {calls} times (uses {uses}, 2 expected); 0x22000000 stores {offs}')

# ---------------- K-entry crumb (v11 fix 1, reviewer review) ----------------
# kentry-crumb.py must have run on the payload kernel: __start = b +4; adr x16,+0x10 (string at +0x14);
# adr x17,+8 (return at +0x10); b _hakios_early_mark; b __start+0x78 (the entry probe); then the K-entry string.
import struct as _st
pk = open(pkernel, 'rb').read()
syms = {}
for line in subprocess.run([NM, pkernel], capture_output=True, text=True, check=True).stdout.splitlines():
    p = line.split()
    if len(p) == 3:
        syms[p[2]] = int(p[0], 16)
st, mk_ = syms.get('__start'), syms.get('_hakios_early_mark')
magic, _, _, _, ncmds = _st.unpack_from('<IiiII', pk, 0)
segs, off = [], 32
for _ in range(ncmds):
    cmd, size = _st.unpack_from('<II', pk, off)
    if cmd == 0x19:
        segs.append(_st.unpack_from('<QQQQ', pk, off + 24))
    off += size
fo = next((fileoff + st - va for va, vs, fileoff, fs in segs if st is not None and va <= st < va + fs), None)


def _b(pc, t):
    return 0x14000000 | (((t - pc) >> 2) & 0x3FFFFFF)


def _adr(rd, pc, t):
    d_ = t - pc
    return 0x10000000 | ((d_ & 3) << 29) | (((d_ >> 2) & 0x7FFFF) << 5) | rd


if fo is not None and mk_ is not None:
    want = [_b(st, st + 4), _adr(16, st + 4, st + 0x14), _adr(17, st + 8, st + 0x10), _b(st + 0xc, mk_), _b(st + 0x10, st + 0x78)]
    got = list(_st.unpack_from('<5I', pk, fo))
    txt = b'\n[HAKIOS-XNU] K-entry: first kernel instruction (MMU off)\n\0'
    check('KENTRY', got == want and pk[fo + 0x14:fo + 0x14 + len(txt)] == txt,
          f'__start {st:#x} (file {fo:#x}): words {[hex(w) for w in got]}, string present {pk[fo + 0x14:fo + 0x14 + len(txt)] == txt}')
else:
    check('KENTRY', False, '__start or _hakios_early_mark not found in the payload kernel')

ok = all(o for _, o in results)
print('== ALL PASSED' if ok else '== FAILED: ' + ', '.join(n for n, o in results if not o))
sys.exit(0 if ok else 1)
