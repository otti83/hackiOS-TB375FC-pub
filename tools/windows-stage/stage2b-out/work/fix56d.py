p='/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/fd/sources/56-sec-x19.py'
t=open(p).read()
o='''    adrp = [(pc, ops) for pc, mn, ops in body if mn == 'adrp' and ops.startswith(xr + ',')]
    addl = [(pc, ops) for pc, mn, ops in body if mn == 'add' and re.match(rf'{xr},\s*{xr},\s*#0x', ops)]
    gaddr = None
    if adrp and addl:
        gaddr = target(adrp[0][1].split(',')[1].strip()) + int(addl[0][1].split('#')[1], 16)'''
n='''    # the nearest adrp/add pair for that register before the call, and no other write to it in between
    adrp = [(pc, ops) for pc, mn, ops in body if mn == 'adrp' and ops.startswith(xr + ',') and pc < hob_call]
    gaddr = None
    if adrp:
        apc = adrp[-1][0]
        addl = [(pc, ops) for pc, mn, ops in body if mn == 'add' and pc == apc + 4 and re.match(rf'{xr},\s*{xr},\s*#0x', ops)]
        other = [(hex(pc), mn, ops) for pc, mn, ops in body if apc + 4 < pc < hob_call
                 and re.match(rf'{xr}\b', ops) and not mn.startswith(('st', 'cmp', 'tst', 'cb', 'tb'))]
        say(f'   {xr} set at {apc:#x}/{apc + 4:#x}; other writes to it before the call: {other}')
        if addl and not other:
            gaddr = target(adrp[-1][1].split(',')[1].strip()) + int(addl[0][1].split('#')[1], 16)'''
assert t.count(o)==1
t=t.replace(o,n); open(p,'w').write(t); print('ok')
