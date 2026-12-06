p='/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/fd/sources/56-sec-x19.py'
t=open(p).read()
def sub(o,n):
    global t
    assert t.count(o)==1, o
    t=t.replace(o,n)
sub("""            if f == syms_rev(syms)['_ModuleEntryPoint'] and mn == 'blr':
                blr = (pc, ops)
    entry_body = funcs[syms_rev(syms)['_ModuleEntryPoint']]""","""            if fname(f) in ('_ModuleEntryPoint', 'MainEntryPoint') and mn == 'blr':
                blr = (pc, ops)
    entry_body = funcs[syms_rev(syms)['_ModuleEntryPoint']] + funcs[syms_rev(syms)['MainEntryPoint']]""")
sub("""    say('== _ModuleEntryPoint as it is in the FD:')""","""    say('== _ModuleEntryPoint and MainEntryPoint (its tail, up to "blr x9" = SecEntry) as they are in the FD:')""")
sub("""    other = [fname(f) for f in path if f != syms_rev(syms)['_ModuleEntryPoint']]""","""    other = [fname(f) for f in path if fname(f) not in ('_ModuleEntryPoint', 'MainEntryPoint')]""")
sub("""        if f == syms_rev(syms)['_ModuleEntryPoint']:
            continue
        w = report[f][0]""","""        if fname(f) == '_ModuleEntryPoint':
            continue
        w = report[f][0]""")
sub("""    unclean = [a for a, v in report.items() if not v[4]]""","""    unclean = [a for a, v in report.items() if not v[4] and fname(a) != '_ModuleEntryPoint']   # (the entry: never returns)""")
sub("""    for pc, mn, ops in ctx:
        say(f'   {pc:#x}: {mn} {ops}')""","""    for pc, mn, ops in ctx:
        say(f'   {pc:#x}: {mn} {ops}')
    say('   every instruction of SecEntry that names x19 up to that call (EntryArg in x19, then on the stack for the HOB):')
    for pc, mn, ops in body:
        if hob_call and pc <= hob_call and X19.search(ops):
            say(f'   {pc:#x}: {mn} {ops}')""")
open(p,'w').write(t); print('ok')
