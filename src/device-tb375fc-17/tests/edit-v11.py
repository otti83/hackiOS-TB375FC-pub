"""v11: one-off edit of the two WDT tests (kernel MODE 0x2200007D, DarwinBoot still 0x22000081). Run in tests/."""
t = ''


def rep(a, b):
    global t
    assert t.count(a) == 1, a
    t = t.replace(a, b)


p = 'wdt_sequence_test.py'
t = open(p).read()
rep('''10 in fbdiag; the only intended difference) with the key 0x8 in bits 0..4.
"""''', '''10 in fbdiag; the only intended difference) with the key 0x8 in bits 0..4.

v11: an optional 4th argument MODE (e.g. 0x2200007d) is the explicitly expected MODE store instead of fbdiag's
(v11 deliberately changed the kernel's MODE to the preloader's own 0x2200007D; see notes/review-wdt/SYNTHESIS.md).
LENGTH and RESTART are still compared against fbdiag.
"""''')
rep('''kernel, fbdiag_c, platform_h = sys.argv[1:4]''', '''kernel, fbdiag_c, platform_h = sys.argv[1:4]
mode_expected = int(sys.argv[4], 16) if len(sys.argv) > 4 else None''')
rep('''    else:
        want = cval(expr, seconds_c)
        good = value == want
        print(f'  [{addr:#x}] {value:#010x} vs fbdiag {want:#010x} -> {"OK" if good else "FAIL"}')''', '''    elif eaddr == toprgu + 0x0 and mode_expected is not None:
        good = value == mode_expected
        print(f'  MODE [{addr:#x}] {value:#010x} vs the explicit expectation {mode_expected:#010x} (fbdiag {cval(expr, seconds_c):#010x}) -> {"OK" if good else "FAIL"}')
    else:
        want = cval(expr, seconds_c)
        good = value == want
        print(f'  [{addr:#x}] {value:#010x} vs fbdiag {want:#010x} -> {"OK" if good else "FAIL"}')''')
open(p, 'w', newline='\n').write(t)

p = 'wdt_exit_test.py'
t = open(p).read()
rep('''  K1     start_first_cpu stores LENGTH 0xf808 (31 s), RESTART 0x1971, MODE 0x22000081 to 0x1c00a000 +4/+8/+0, 32-bit,''',
    '''  K1     start_first_cpu stores LENGTH 0xf808 (31 s), RESTART 0x1971, MODE KMODE to 0x1c00a000 +4/+8/+0, 32-bit,''')
rep('''  BACK   a backstop sequence exists: 32-bit stores [B,#4] (computed length), [B,#8] = 0x1971, [B] = 0x22000081, then''',
    '''  BACK   a backstop sequence exists: 32-bit stores [B,#4] (computed length), [B,#8] = 0x1971, [B] = KMODE, then''')
rep('''  DB     a store sequence to 0x1c00a000: +4 = 0xf808, +8 = 0x1971, +0 = 0x22000081, then dsb; no 0x22000000 store.
"""''', '''  DB     a store sequence to 0x1c00a000: +4 = 0xf808, +8 = 0x1971, +0 = 0x22000081, then dsb; no 0x22000000 store.
v11: KMODE (the kernel's MODE: K1 and the backstop) = 0x2200007D, the preloader's own value; no 0x22000081 store may
remain in our kernel functions (check K81). DarwinBoot (the FD, unchanged) still stores 0x22000081 (DB).
"""''')
rep('''results = []
''', '''results = []
KMODE = 0x2200007D      # v11, written out explicitly (not derived from the decoded value)
DBMODE = 0x22000081     # DarwinBoot (FD unchanged since v10)
''')
rep('''and b[5] == 0x1971 and c[5] == 0x22000081 and d[2] == 'sy'):''', '''and b[5] == 0x1971 and c[5] == KMODE and d[2] == 'sy'):''')
rep('''check('K1', k1v == [(0x1c00a004, 0xf808, 32), (0x1c00a008, 0x1971, 32), (0x1c00a000, 0x22000081, 32)],''',
    '''check('K1', k1v == [(0x1c00a004, 0xf808, 32), (0x1c00a008, 0x1971, 32), (0x1c00a000, KMODE, 32)],''')
rep('''                [(0x1c00a004, 0xf808, 32), (0x1c00a008, 0x1971, 32), (0x1c00a000, 0x22000081, 32)]:''',
    '''                [(0x1c00a004, 0xf808, 32), (0x1c00a008, 0x1971, 32), (0x1c00a000, DBMODE, 32)]:''')
rep('''# BACK
''', '''# K81 (v11): the old MODE value is gone from every one of our kernel functions
old = [(f, hex(e[5])) for f, ev in E.items() for e in ev if e[0] == 'str' and e[5] == 0x22000081]
check('K81', not old, f'0x22000081 stores in our kernel functions: {old}')

# BACK
''')
open(p, 'w', newline='\n').write(t)
print('edited')
