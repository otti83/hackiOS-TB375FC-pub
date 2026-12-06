p='/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/fd/sources/56-sec-x19.py'
t=open(p).read()
a=t.index("    # the C path: SecEntry -> (SecMain) -> BuildGuidDataHob")
b=t.index("    check(not unclean, f'every function in SEC")
new='''    # the C path: SecEntry (SecMain is inlined into it by LTO) -> BuildGuidDataHob (the entry-argument HOB)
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
    adrp = [(pc, ops) for pc, mn, ops in body if mn == 'adrp' and ops.startswith(xr + ',')]
    addl = [(pc, ops) for pc, mn, ops in body if mn == 'add' and re.match(rf'{xr},\s*{xr},\s*#0x', ops)]
    gaddr = None
    if adrp and addl:
        gaddr = target(adrp[0][1].split(',')[1].strip()) + int(addl[0][1].split('#')[1], 16)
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
'''
t=t[:a]+new+t[b:]
open(p,'w').write(t); print('ok')
