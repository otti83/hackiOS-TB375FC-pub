#!/usr/bin/env python3
"""
The pmsg zones (ramoops persistent_ram rings: {u32 sig "DBGC", u32 start, u32 size} + data) that
qemu-chain-test.sh uefi puts at 0x480f0000 before the LK-style entry, one per case:

  qemu-uefi-pmsg.py CASE OUT        CASE: a b d e f g (c replays b's snapshot)
    a  no token, ordinary lines                              -> Android
    b  a valid token (nonce 0123456789abcdef) and an XNU one  -> UEFI (c: the same zone again -> Android)
    d  an empty ring (size 0), a valid token in dead bytes   -> Android
    e  a full ring, the token split by the end of the buffer -> UEFI (nonce fedcba9876543210)
    f  duplicates: two valid tokens, an XNU one, one bare    -> UEFI with the last nonce (2222222222222222)
    g  tokens without a valid nonce                          -> Android
"""
import struct
import sys

SIG = 0x43474244
ZONE = 0x80000
CAP = ZONE - 12


def ring(text, start=None, size=None, data=None):
    if data is None:
        data = text
    start = len(text) if start is None else start
    size = len(text) if size is None else size
    return struct.pack('<III', SIG, start, size) + data


def main():
    case, out = sys.argv[1:3]
    if case == 'a':
        z = ring(b'pmsg: ordinary lines\nlogd: nothing for the loader\n')
    elif case == 'b':
        z = ring(b'pmsg: other lines\nHAKIOS:BOOT-UEFI:0123456789abcdef\nHAKIOS:BOOT-XNU\n')
    elif case == 'd':
        dead = b'\0' * 64 + b'HAKIOS:BOOT-UEFI:0123456789abcdef\nHAKIOS:BOOT-XNU\n'
        z = ring(b'', start=0, size=0, data=dead)
    elif case == 'e':
        t = b'HAKIOS:BOOT-UEFI:fedcba9876543210'
        k = 10                                      # the token's first k bytes end the buffer
        data = bytearray(b'.' * CAP)
        data[CAP - k:] = t[:k]
        data[:len(t) - k] = t[k:]
        z = ring(b'', start=len(t) - k, size=CAP, data=bytes(data))
    elif case == 'f':
        z = ring(b'HAKIOS:BOOT-UEFI:1111111111111111\nHAKIOS:BOOT-XNU\nx HAKIOS:BOOT-UEFI:2222222222222222\n'
                 b'HAKIOS:BOOT-UEFI\n')
    elif case == 'g':
        z = ring(b'HAKIOS:BOOT-UEFI\nHAKIOS:BOOT-UEFI:0123\nHAKIOS:BOOT-UEFI:0123456789abcdefff\n')
    else:
        raise SystemExit(f'unknown case {case}')
    open(out, 'wb').write(z)


if __name__ == '__main__':
    main()
