#!/usr/bin/env python3
"""
Drive QEMU's gdbstub (the GDB remote protocol, no gdb needed) through mtkloader's UEFI path and check it:

  qemu-uefi-check.py PORT FD --expect uefi|android [--nonce HEX] [--reason TEXT] [--full] [--replay SNAPSHOT]
                     [--stale TEXT] [--stub/--pmsg/--console/--marker/--tramp ADDR] [--outdir DIR]

  A boot: stop at 0x40000000 (the loader's entry, as LK enters it), then at the stub address, where
  both chain_stub (x0 = the DTB: Android) and uefi_stub (x0 = its parameter block: UEFI) run. Checks:
  the path taken; no request left in the live bytes of the pmsg ring; only '-' written there; dead
  bytes untouched (--stale); the nonce record (marker + 0x800) holding --nonce for UEFI or unchanged
  for Android; the console's line ("boot: UEFI (requested)", "starting Android", --reason).
  --full: on to the branch to 0x40000000: the FD byte for byte there (OUTDIR/after-copy.bin); x0..x3,
  SP, EL/DAIF, SCTLR_EL1 and VBAR_EL1 as LK left them; the record and the wipe still in place.
  --replay: then the flagged snapshot is written back into pmsg (as LK's kedump restore would), DRAM
  is kept, the trampoline runs again ("LK" once more): the second boot must start Android.
Exit 0 when every check passed.
"""
import argparse
import re
import struct
import socket
import sys
import time

ENTRY = 0x40000000


class Rsp:
    def __init__(self, port):
        for _ in range(50):
            try:
                self.s = socket.create_connection(('127.0.0.1', port))
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise SystemExit(f'no gdbstub on port {port}')
        self.s.settimeout(300)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)   # thousands of small packets: no Nagle
        self.buf = b''
        self.noack = False

    def _byte(self):
        while not self.buf:
            d = self.s.recv(1 << 16)
            if not d:
                raise SystemExit('gdbstub closed the connection')
            self.buf += d
        c, self.buf = self.buf[:1], self.buf[1:]
        return c

    def send(self, data):
        if isinstance(data, str):
            data = data.encode()
        pkt = b'$' + data + b'#%02x' % (sum(data) & 0xff)
        if self.noack:
            self.s.sendall(pkt)
            return
        for _ in range(10):
            self.s.sendall(pkt)
            c = self._byte()
            while c not in (b'+', b'-'):
                c = self._byte()
            if c == b'+':
                return
        raise SystemExit('gdbstub keeps refusing a packet')

    def recv(self):
        while True:
            i = self.buf.find(b'$')
            if i >= 0:
                j = self.buf.find(b'#', i)
                if j >= 0 and len(self.buf) >= j + 3:
                    break
            d = self.s.recv(1 << 20)
            if not d:
                raise SystemExit('gdbstub closed the connection')
            self.buf += d
        raw, self.buf = self.buf[i + 1:j], self.buf[j + 3:]
        if not self.noack:
            self.s.sendall(b'+')
        if b'}' not in raw and b'*' not in raw:
            return raw.decode('latin-1')
        data = bytearray()
        k = 0
        while k < len(raw):
            c = raw[k]
            if c == 0x7d:                     # '}': escaped
                data.append(raw[k + 1] ^ 0x20)
                k += 2
            elif c == 0x2a and data:          # '*': run length
                data += bytes([data[-1]]) * (raw[k + 1] - 29)
                k += 2
            else:
                data.append(c)
                k += 1
        return bytes(data).decode('latin-1')

    def cmd(self, data):
        self.send(data)
        return self.recv()

    def reg(self, n):
        r = self.cmd(f'p{n:x}')
        if not r or r.startswith('E'):
            return None
        return int.from_bytes(bytes.fromhex(r), 'little')

    chunk = 0x800

    def mem(self, addr, n, chunk=None):
        chunk = chunk or self.chunk
        out = bytearray()
        while len(out) < n:
            k = min(chunk, n - len(out))
            r = self.cmd(f'm{addr + len(out):x},{k:x}')
            if r.startswith('E'):
                raise SystemExit(f'cannot read memory at {addr + len(out):#x}: {r}')
            out += bytes.fromhex(r)
        return bytes(out)

    def stop_at(self, addr):
        assert self.cmd(f'Z1,{addr:x},4') == 'OK'
        r = self.cmd('c')
        assert self.cmd(f'z1,{addr:x},4') == 'OK'
        return r

    def xfer(self, name):
        out, off = '', 0
        while True:
            r = self.cmd(f'qXfer:features:read:{name}:{off:x},fff')
            if not r or r[0] not in 'ml':
                return None
            out += r[1:]
            off += len(r) - 1
            if r[0] == 'l':
                return out


def sysreg_numbers(rsp):
    """regnum of each register QEMU describes, from target.xml and the files it includes."""
    target = rsp.xfer('target.xml')
    if target is None:
        return {}
    nums, nxt = {}, 0
    files = ['target.xml'] + re.findall(r'<xi:include href="([^"]+)"', target)
    for f in files:
        xml = target if f == 'target.xml' else rsp.xfer(f)
        for m in re.finditer(r'<reg\b([^>]*)>', xml or ''):
            attrs = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
            n = int(attrs['regnum']) if 'regnum' in attrs else nxt
            nums[attrs.get('name', '')] = n
            nxt = n + 1
    return nums


def live_bytes(zone):
    """the live bytes of a persistent_ram ring, oldest first (as loader/pmsgreq.h reads them); None if invalid"""
    sig, start, size = struct.unpack_from('<III', zone, 0)
    data, cap = zone[12:], len(zone) - 12
    if sig != 0x43474244 or size > cap or start > size or start >= cap:
        return None
    return data[start:size] + data[:start]


def nonce_record(blob):
    """the nonces of the record copies that check (pmsgreq.h struct uefi_nonce_rec)"""
    out = []
    for i in range(3):
        magic, inv, nonce, chk = struct.unpack_from('<IIQQ', blob, 64 * i)
        want = (~nonce & (1 << 64) - 1) ^ 0x484b55454649 ^ (0x45434e4f << 32)
        if magic == 0x45434e4f and inv == (~magic & 0xffffffff) and chk == want:
            out.append(nonce)
    return out


def chosen_initrd(blob):
    """(start, start_len, end, end_len) of /chosen linux,initrd-start/end in a flattened tree; None where absent"""
    be = lambda o: struct.unpack_from('>I', blob, o)[0]
    if be(0) != 0xd00dfeed:
        return None
    off_st, off_str = be(8), be(12)
    pos, depth, in_chosen, found = off_st, 0, 0, {}
    while True:
        tok = be(pos)
        pos += 4
        if tok == 1:
            end = blob.index(b'\0', pos)
            name = blob[pos:end]
            pos = (end + 1 + 3) & ~3
            depth += 1
            if depth == 2 and name == b'chosen':
                in_chosen = depth
        elif tok == 2:
            if in_chosen == depth:
                in_chosen = 0
            depth -= 1
        elif tok == 3:
            ln, nameoff = be(pos), be(pos + 4)
            pos += 8
            name = blob[off_str + nameoff:blob.index(b'\0', off_str + nameoff)]
            if in_chosen == depth and name in (b'linux,initrd-start', b'linux,initrd-end'):
                found[name] = (int.from_bytes(blob[pos:pos + ln], 'big'), ln)
            pos = (pos + ln + 3) & ~3
        elif tok == 4:
            continue
        elif tok == 9:
            break
        else:
            return None
    s, e = found.get(b'linux,initrd-start', (None, None)), found.get(b'linux,initrd-end', (None, None))
    return s[0], s[1], e[0], e[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('port', type=int)
    ap.add_argument('fd')
    ap.add_argument('--stub', type=lambda v: int(v, 0), default=0x4a000000)
    ap.add_argument('--pmsg', type=lambda v: int(v, 0), default=0x480f0000)
    ap.add_argument('--pmsg-size', type=lambda v: int(v, 0), default=0x80000)
    ap.add_argument('--console', type=lambda v: int(v, 0), default=0x480af000)
    ap.add_argument('--marker', type=lambda v: int(v, 0), default=0x4b000000)
    ap.add_argument('--tramp', type=lambda v: int(v, 0), default=0x58000000)
    ap.add_argument('--outdir', default='.')
    ap.add_argument('--expect', choices=('uefi', 'android', 'reset'), required=True,
                    help='reset: the loader must reach psci_system_reset (--reset-at) after a failed payload copy, '
                         'with the nonce already recorded')
    ap.add_argument('--reset-at', type=lambda v: int(v, 0), help='the address of psci_system_reset (the loader ELF)')
    ap.add_argument('--count-nonce-writes', action='store_true',
                    help='a write watchpoint on the nonce field of the first copy of the record, from the loader entry to '
                         'the stub: it must fire exactly once on the UEFI path')
    ap.add_argument('--nonce', type=lambda v: int(v, 16), help='the nonce the record must then hold')
    ap.add_argument('--reason', default='', help='a line the console must hold (android)')
    ap.add_argument('--full', action='store_true', help='follow the UEFI path to the FD entry and check it all')
    ap.add_argument('--replay', help='then: restore this pmsg snapshot (as LK would from kedump), keep DRAM, '
                    'reboot through the trampoline: Android must start, the nonce being taken')
    ap.add_argument('--stale', help='text that sits in dead bytes and must still be there, untouched')
    ap.add_argument('--dtb', type=lambda v: int(v, 0), default=0x47c80000, help="LK's device tree (x0)")
    ap.add_argument('--payload', help='--full: the UEFI payload (FAT) that must be at --payload-dest byte for byte')
    ap.add_argument('--payload-dest', type=lambda v: int(v, 0), default=0x66f00000)
    ap.add_argument('--initrd', help='--full: START,END that /chosen linux,initrd-start/end must hold (4-byte cells)')
    ap.add_argument('--intact', help="the stand-in for LK's ramdisk at --payload-dest: still there at the stub, "
                    "and /chosen's initrd cells unchanged (a path that must leave Android's ramdisk alone)")
    ap.add_argument('--save-dtb', help='--full: write the device tree as it is at the FD entry here')
    a = ap.parse_args()
    fd = open(a.fd, 'rb').read()
    rsp = Rsp(a.port)
    sup = rsp.cmd('qSupported:hwbreak+')
    m = re.search(r'PacketSize=([0-9a-fA-F]+)', sup)
    rsp.chunk = max(0x100, (int(m.group(1), 16) - 32) // 2) if m else 0x800
    if 'QStartNoAckMode+' in sup and rsp.cmd('QStartNoAckMode') == 'OK':
        rsp.noack = True
    nums = sysreg_numbers(rsp)
    sctlr_n = next((nums[k] for k in ('SCTLR_EL1', 'SCTLR') if k in nums), None)
    vbar_n = next((nums[k] for k in ('VBAR_EL1', 'VBAR') if k in nums), None)
    fails = []

    def check(ok, what):
        print(('PASS ' if ok else 'FAIL ') + what)
        if not ok:
            fails.append(what)

    def regs():
        r = {f'x{i}': rsp.reg(i) for i in range(5)}
        r['sp'], r['pc'], r['cpsr'] = rsp.reg(31), rsp.reg(32), rsp.reg(33)
        r['sctlr'] = rsp.reg(sctlr_n) if sctlr_n is not None else None
        r['vbar'] = rsp.reg(vbar_n) if vbar_n is not None else None
        return r

    def show(tag, r):
        print(tag + ' ' + ' '.join(f'{k}={v:#x}' if v is not None else f'{k}=?' for k, v in r.items()))

    def console():
        ch = rsp.mem(a.console, 12)
        csize = int.from_bytes(ch[8:12], 'little')
        log = rsp.mem(a.console + 12, min(csize, 0x4000)).decode('latin-1')
        print('== ramoops console:\n' + '\n'.join('   | ' + l for l in log.splitlines()))
        return log

    def tree():
        total = struct.unpack('>I', rsp.mem(a.dtb + 4, 4))[0]
        return rsp.mem(a.dtb, min(total, 0x400000))

    def one_boot(tag, expect, nonce, reason):
        print(f'==== {tag}: expect {expect}')
        print('== continue to the loader entry', rsp.stop_at(ENTRY))
        lk = regs()
        show('== loader entry (LK state):', lk)
        check(lk['pc'] == ENTRY, f'{tag}: the loader was entered at 0x40000000')
        lk['initrd'] = chosen_initrd(tree())
        print(f"== LK's /chosen initrd at the loader entry (start, len, end, len): "
              f"{tuple(hex(v) if v is not None else None for v in lk['initrd'])}")
        rec_before = nonce_record(rsp.mem(a.marker + 0x800, 192))
        print(f'== nonce record before: {[hex(v) for v in rec_before]}')
        zone_before = rsp.mem(a.pmsg, a.pmsg_size)
        t0 = time.time()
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
                    if hits > 16:
                        break
                    # QEMU stops before the store retires: step over it with the watchpoint off, then re-arm
                    assert rsp.cmd(f'z2,{waddr:x},8') == 'OK'
                    rsp.cmd('s')
                    assert rsp.cmd(f'Z2,{waddr:x},8') == 'OK'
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
        check(took == expect, f'{tag}: the loader took the {took} path (pc {st["pc"]:#x}, x0 {st["x0"]:#x})')
        zone = rsp.mem(a.pmsg, a.pmsg_size)
        live = live_bytes(zone)
        live_before = live_bytes(zone_before)
        print(f'== pmsg live bytes before: {live_before[:200] if live_before is not None else None!r}')
        print(f'== pmsg live bytes now:    {live[:200] if live is not None else None!r}')
        if live is not None:
            check(b'HAKIOS:BOOT-UEFI' not in live and b'HAKIOS:BOOT-XNU' not in live,
                  f'{tag}: no request is left in the live bytes')
        changed = [i for i in range(len(zone)) if zone[i] != zone_before[i]]
        check(all(zone[i] == 0x2d for i in changed), f'{tag}: the loader wrote only "-" into pmsg ({len(changed)} bytes)')
        if a.stale:
            check(a.stale.encode() in zone, f'{tag}: the stale text in the dead bytes is untouched (and did not select a path)')
        rec = nonce_record(rsp.mem(a.marker + 0x800, 192))
        print(f'== nonce record now: {[hex(v) for v in rec]}')
        if expect in ('uefi', 'reset'):
            check(rec == [nonce] * 3, f'{tag}: the nonce record holds {nonce:#018x}, 3 copies that check')
        elif nonce is not None:
            # v4: a valid new request's nonce is taken before anything else of the UEFI path, even when the path
            # then falls back to Android (a bad payload, no initrd cells): that request can never come back
            check(rec == [nonce] * 3, f'{tag}: the request\'s nonce {nonce:#018x} is taken (recorded) although Android starts')
        else:
            check(rec == rec_before, f'{tag}: the nonce record is unchanged')
        log = console()
        if expect == 'reset':
            check('reset instead' in log and 'starting Android' not in log,
                  f'{tag}: the console says the copy failed and the loader resets instead of starting Android')
            if reason:
                check(reason in log, f'{tag}: the console gives the reason "{reason}"')
        elif expect == 'uefi':
            check('boot: UEFI (requested)' in log and 'starting Android' not in log, f'{tag}: the console says "boot: UEFI (requested)"')
        else:
            check('starting Android' in log, f'{tag}: the console says "starting Android"')
            if reason:
                check(reason in log, f'{tag}: the console gives the reason "{reason}"')
        if a.intact:
            want = open(a.intact, 'rb').read()
            check(rsp.mem(a.payload_dest, len(want)) == want,
                  f"{tag}: LK's ramdisk (stand-in, {len(want)} bytes at {a.payload_dest:#x}) is untouched")
            now = chosen_initrd(tree())
            check(now == lk['initrd'], f"{tag}: /chosen's initrd cells are unchanged ({tuple(hex(v) if v is not None else None for v in now)})")
        return lk, st

    lk, st = one_boot('boot 1', a.expect, a.nonce, a.reason)

    if a.expect == 'uefi' and a.full:
        blk = rsp.mem(st['x0'], 88)
        p = [int.from_bytes(blk[i:i + 8], 'little') for i in range(0, 88, 8)]
        names = ['dst', 'src', 'len', 'x0', 'x1', 'x2', 'x3', 'daif', 'sp', 'sctlr', 'vbar']
        print('== parameter block at %#x: ' % st['x0'] + ' '.join(f'{n}={v:#x}' for n, v in zip(names, p)))
        check(p[0] == ENTRY and 0 < p[2] <= len(fd), f'the block copies {p[2]:#x} bytes of the FD to 0x40000000'
              + (f' (trimmed: the loader filled the other {len(fd) - p[2]:#x})' if p[2] < len(fd) else ''))
        check(rsp.mem(p[1], p[2]) == fd[:p[2]], f'the FD in the image (at {p[1]:#x}) is SILICIUM_UEFI.fd byte for byte')
        if p[2] < len(fd):
            check(rsp.mem(ENTRY + p[2], len(fd) - p[2]) == fd[p[2]:],
                  f'the trimmed FD\'s tail is filled in at 0x40000000 + {p[2]:#x} before the stub runs')
        print('== continue to the branch', rsp.stop_at(ENTRY))
        fe = regs()
        show('== FD entry:', fe)
        after = rsp.mem(ENTRY, len(fd))
        open(f'{a.outdir}/after-copy.bin', 'wb').write(after)
        check(fe['pc'] == ENTRY, 'the stub branched to 0x40000000')
        check(after == fd, f'{len(fd):#x} bytes at 0x40000000 == SILICIUM_UEFI.fd, byte for byte')
        check(fe['x0'] == 0x47c80000 and fe['x0'] == lk['x0'], f"x0 = the DTB address {fe['x0']:#x}")
        check([fe['x1'], fe['x2'], fe['x3']] == [lk['x1'], lk['x2'], lk['x3']], 'x1..x3 as LK left them')
        check(fe['sp'] == lk['sp'], f"SP as LK left it ({fe['sp']:#x})")
        # (the condition flags NZCV differ: any compare changes them, BootShim's too; mode, SP select and DAIF must not)
        check(fe['cpsr'] & 0x3ff == lk['cpsr'] & 0x3ff,
              f"PSTATE as LK left it: EL{(fe['cpsr'] >> 2) & 3}{'h' if fe['cpsr'] & 1 else 't'}, DAIF {(fe['cpsr'] >> 6) & 15:#x} "
              f"(CPSR {fe['cpsr']:#x}, at entry {lk['cpsr']:#x}; NZCV not compared)")
        if fe['sctlr'] is not None:
            check(fe['sctlr'] == lk['sctlr'], f"SCTLR_EL1 as LK left it ({fe['sctlr']:#x}; M={fe['sctlr'] & 1} C={(fe['sctlr'] >> 2) & 1} I={(fe['sctlr'] >> 12) & 1})")
        if fe['vbar'] is not None:
            check(fe['vbar'] == lk['vbar'], f"VBAR_EL1 as LK left it ({fe['vbar']:#x})")
        if a.payload:
            import hashlib
            want = open(a.payload, 'rb').read()
            t0 = time.time()
            got = rsp.mem(a.payload_dest, len(want))
            print(f'== payload read back over the gdbstub in {time.time() - t0:.1f}s: sha256 {hashlib.sha256(got).hexdigest()}')
            open(f'{a.outdir}/payload-at-dest.sha256', 'w').write(hashlib.sha256(got).hexdigest() + '\n')
            check(got == want, f'{len(want):#x} bytes at {a.payload_dest:#x} == the payload FAT, byte for byte '
                  f'(sha256 {hashlib.sha256(want).hexdigest()[:16]}...)')
        if a.initrd:
            s, e = (int(v, 0) for v in a.initrd.split(','))
            dt = tree()
            if a.save_dtb:
                open(a.save_dtb, 'wb').write(dt)
            now = chosen_initrd(dt)
            print(f"== /chosen initrd at the FD entry: {tuple(hex(v) if v is not None else None for v in now)} "
                  f"(at the loader entry {tuple(hex(v) if v is not None else None for v in lk['initrd'])})")
            check(now == (s, 4, e, 4), f'/chosen linux,initrd-start/end patched in place to {s:#x}..{e:#x} (4-byte cells)')
            check(struct.unpack_from('>I', dt, 4)[0] == len(dt), 'the device tree kept its size (totalsize)')
        rec = nonce_record(rsp.mem(a.marker + 0x800, 192))
        check(rec == [a.nonce] * 3, f'at the FD entry the nonce record holds {a.nonce:#018x}')
        live = live_bytes(rsp.mem(a.pmsg, a.pmsg_size))
        check(live is not None and b'HAKIOS:BOOT' not in live, 'at the FD entry the requests are still wiped')

    if a.replay:
        # LK's kedump restore, as it would be: the pmsg zone exactly as the flagged snapshot had it; DRAM else as left
        snap = open(a.replay, 'rb').read()
        for off in range(0, len(snap), rsp.chunk):
            part = snap[off:off + rsp.chunk]
            r = rsp.cmd(f'M{a.pmsg + off:x},{len(part):x}:' + part.hex())
            assert r == 'OK', r
        check(rsp.mem(a.pmsg, len(snap)) == snap, 'replay: the flagged pmsg snapshot is back in place')
        assert rsp.cmd(f'P20={a.tramp.to_bytes(8, "little").hex()}') == 'OK'   # pc: the "LK" trampoline again
        one_boot('boot 2 (replayed snapshot)', 'android', None, 'nonce already taken')

    try:
        rsp.send('k')
    except Exception:
        pass
    print(f'== {"ALL PASSED" if not fails else str(len(fails)) + " FAILED"}')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
