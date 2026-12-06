#!/usr/bin/env python3
"""Stage 1c helper: build or decode a Linux ramoops (ecc 0) PMSG zone image.

  ring.py make-empty  OUT                 all-zero zone (invalid header)
  ring.py make-seeded OUT                 valid ring: loader-style text + an old banner "boot #4"
  ring.py make-wrapped OUT                full ring (size = cap) with start 40 bytes before the end
  ring.py decode ZONE [TEXT_OUT]          check the header like Linux and print the live text
"""
import struct
import sys

SIG, ZONE = 0x43474244, 0x80000
CAP = ZONE - 12


def zone(start, size, data):
    data = data.ljust(CAP, b'\0')
    return struct.pack('<III', SIG, start, size) + data


def live(blob):
    sig, start, size = struct.unpack_from('<III', blob, 0)
    data = blob[12:12 + CAP]
    ok = sig == SIG and size <= CAP and start <= size
    if not ok:
        return sig, start, size, False, b''
    text = data[start:size] + data[:start] if size == CAP else data[:size]
    return sig, start, size, True, text


cmd, out = sys.argv[1], sys.argv[2]
if cmd == 'make-empty':
    open(out, 'wb').write(b'\0' * ZONE)
elif cmd == 'make-seeded':
    text = (b'pmsg: android line before the request\n----------------------------------\n'
            b'\n[HAKIOS-UEFI] boot #4 -- an older run of the logging FD\n[HAKIOS-UEFI] SEC: ...old...\n')
    open(out, 'wb').write(zone(len(text), len(text), text))
elif cmd == 'make-wrapped':
    # full ring (size = cap); argv[3] = start. An old banner "boot #41" is written so that it
    # straddles the physical end of data[] (20 bytes before it, the rest from data[0]).
    start = int(sys.argv[3], 0)
    filler = bytearray(b'.' * CAP)
    old = b'\n[HAKIOS-UEFI] boot #41 -- old run, banner split across the ring end\n'
    for i, b in enumerate(old):
        filler[(CAP - 20 + i) % CAP] = b
    open(out, 'wb').write(struct.pack('<III', SIG, start, CAP) + bytes(filler))
elif cmd == 'decode':
    blob = open(out, 'rb').read()
    sig, start, size, ok, text = live(blob)
    print(f'header: sig={sig:#010x} start={start:#x} size={size:#x} cap={CAP:#x} linux_valid={ok}')
    if len(sys.argv) > 3:
        open(sys.argv[3], 'wb').write(text)
    printable = text.replace(b'\r', b'').decode('latin1')
    print(f'live bytes: {len(text)}')
    print(printable[-6000:] if len(printable) > 6000 else printable)
