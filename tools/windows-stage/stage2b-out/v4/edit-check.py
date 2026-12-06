p = '/mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/qemu-uefi-check.py'
t = open(p).read()
o = '''        if expect in ('uefi', 'reset'):
            check(rec == [nonce] * 3, f'{tag}: the nonce record holds {nonce:#018x}, 3 copies that check')
        else:
            check(rec == rec_before, f'{tag}: the nonce record is unchanged')'''
n = '''        if expect in ('uefi', 'reset'):
            check(rec == [nonce] * 3, f'{tag}: the nonce record holds {nonce:#018x}, 3 copies that check')
        elif nonce is not None:
            # v4: a valid new request's nonce is taken before anything else of the UEFI path, even when the path
            # then falls back to Android (a bad payload, no initrd cells): that request can never come back
            check(rec == [nonce] * 3, f'{tag}: the request\\'s nonce {nonce:#018x} is taken (recorded) although Android starts')
        else:
            check(rec == rec_before, f'{tag}: the nonce record is unchanged')'''
assert t.count(o) == 1
t = t.replace(o, n)
open(p, 'w').write(t)

p = '/mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/qemu-chain-test.sh'
t = open(p).read()
for name in ('noinitrd', 'badmagic', 'badcrc', 'badlzma'):
    o = f'\t\t{name}) '
    i = t.index(o)
    j = t.index('CHECK=(--expect android', i)
    t = t[:j] + 'CHECK=(--expect android --nonce 0123456789abcdef' + t[j + len('CHECK=(--expect android'):]
open(p, 'w').write(t)
print('ok')
