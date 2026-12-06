import sys
p = sys.argv[1]
t = open(p, encoding='utf-8').read()
def sub(old, new):
    global t
    assert t.count(old) == 1, old
    t = t.replace(old, new)
sub("""    ap.add_argument('--expect', choices=('uefi', 'android'), required=True)""",
"""    ap.add_argument('--expect', choices=('uefi', 'android', 'reset'), required=True,
                    help='reset: the loader must reach psci_system_reset (--reset-at) after a failed payload copy, '
                         'with the nonce already recorded')
    ap.add_argument('--reset-at', type=lambda v: int(v, 0), help='the address of psci_system_reset (the loader ELF)')
    ap.add_argument('--count-nonce-writes', action='store_true',
                    help='a write watchpoint on the nonce field of the record\'s first copy, from the loader entry to '
                         'the stub: it must fire exactly once on the UEFI path')""")
sub("""        t0 = time.time()
        print('== continue to the stub', rsp.stop_at(a.stub))
        st = regs()
        show(f'== stub after {time.time() - t0:.1f}s:', st)
        took = 'uefi' if st['x0'] == a.stub + 0x400 else 'android' if st['x0'] == lk['x0'] and st['x4'] == ENTRY else '?'
        check(took == expect, f'{tag}: the loader took the {took} path (stub x0 {st["x0"]:#x})')""",
"""        t0 = time.time()
        target = a.reset_at if expect == 'reset' else a.stub
        if a.count_nonce_writes and expect == 'uefi':
            waddr = a.marker + 0x800 + 8
            assert rsp.cmd(f'Z2,{waddr:x},8') == 'OK' and rsp.cmd(f'Z1,{target:x},4') == 'OK'
            hits = 0
            while True:
                r = rsp.cmd('c')
                if 'watch' in r:
                    hits += 1
                    print(f'== nonce write #{hits} at pc {rsp.reg(32):#x}: {r}')
                    continue
                break
            assert rsp.cmd(f'z2,{waddr:x},8') == 'OK' and rsp.cmd(f'z1,{target:x},4') == 'OK'
            print('== continue to the stub', r)
            check(hits == 1, f'{tag}: the nonce field of the record was written exactly once on the way to the stub ({hits})')
        else:
            print('== continue to the ' + ('reset' if expect == 'reset' else 'stub'), rsp.stop_at(target))
        st = regs()
        show(f'== stop after {time.time() - t0:.1f}s:', st)
        if expect == 'reset':
            took = 'reset' if st['pc'] == a.reset_at else '?'
        else:
            took = 'uefi' if st['x0'] == a.stub + 0x400 else 'android' if st['x0'] == lk['x0'] and st['x4'] == ENTRY else '?'
        check(took == expect, f'{tag}: the loader took the {took} path (pc {st["pc"]:#x}, x0 {st["x0"]:#x})')""")
sub("""        if expect == 'uefi':
            check(rec == [nonce] * 3, f'{tag}: the nonce record holds {nonce:#018x}, 3 copies that check')""",
"""        if expect in ('uefi', 'reset'):
            check(rec == [nonce] * 3, f'{tag}: the nonce record holds {nonce:#018x}, 3 copies that check')""")
sub("""        if expect == 'uefi':
            check('boot: UEFI (requested)' in log and 'starting Android' not in log, f'{tag}: the console says "boot: UEFI (requested)"')""",
"""        if expect == 'reset':
            check('reset instead' in log and 'starting Android' not in log,
                  f'{tag}: the console says the copy failed and the loader resets instead of starting Android')
            if reason:
                check(reason in log, f'{tag}: the console gives the reason "{reason}"')
        elif expect == 'uefi':
            check('boot: UEFI (requested)' in log and 'starting Android' not in log, f'{tag}: the console says "boot: UEFI (requested)"')""")
open(p, 'w', encoding='utf-8').write(t)
print('edited')
