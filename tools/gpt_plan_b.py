#!/usr/bin/env python3
"""Plan B: shrink userdata (the last partition on LU2) and add a 'hakios' APFS partition after it.

Reads the saved primary/backup GPT (4 KiB blocks) of TB375FC LU2. With --make, writes the new primary/backup GPT
images and prints exactly what changed. Pure offline tool: it never touches a device.

  python3 gpt_plan_b.py BACKUP_DIR            # show the current layout
  python3 gpt_plan_b.py BACKUP_DIR --make OUT_DIR --hakios-gib 48
"""
import argparse, struct, sys, uuid, zlib
from pathlib import Path

BS = 4096
APFS_TYPE = uuid.UUID('7C3457EF-0000-11AA-AA11-00306543ECAC')   # Apple APFS container
ALIGN = 256                                                       # 1 MiB in 4 KiB blocks


def parse(hdr_blk, entries_bytes):
    h = hdr_blk[:92]
    sig, rev, hsz, hcrc, _, my, alt, first, last, guid, elba, n, esz, ecrc = struct.unpack('<8sIIIIQQQQ16sQIII', h)
    assert sig == b'EFI PART', sig
    ents = []
    for i in range(n):
        e = entries_bytes[i * esz:(i + 1) * esz]
        t, u, a, b, attr = struct.unpack('<16s16sQQQ', e[:56])
        name = e[56:128].decode('utf-16-le').rstrip('\0')
        ents.append(dict(i=i + 1, type=t, uniq=u, first=a, last=b, attr=attr, name=name, raw=bytearray(e)))
    return dict(my=my, alt=alt, first=first, last=last, guid=guid, elba=elba, n=n, esz=esz, ecrc=ecrc, hcrc=hcrc,
                hsz=hsz, rev=rev), ents


def check_crc(hdr_blk, ents_bytes, H):
    h = bytearray(hdr_blk[:H['hsz']]); h[16:20] = b'\0\0\0\0'
    return (zlib.crc32(bytes(h)) & 0xffffffff) == H['hcrc'], (zlib.crc32(ents_bytes) & 0xffffffff) == H['ecrc']


def build_header(H, my, alt, elba, ecrc):
    h = bytearray(struct.pack('<8sIIIIQQQQ16sQIII', b'EFI PART', H['rev'], H['hsz'], 0, 0, my, alt, H['first'],
                              H['last'], H['guid'], elba, H['n'], H['esz'], ecrc))
    h[16:20] = struct.pack('<I', zlib.crc32(bytes(h[:H['hsz']])) & 0xffffffff)
    return bytes(h) + bytes(BS - len(h))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('backup_dir', type=Path)
    ap.add_argument('--make', type=Path)
    ap.add_argument('--hakios-gib', type=int, default=48)
    a = ap.parse_args()
    prim = (a.backup_dir / 'gpt-primary.bin').read_bytes()
    back = (a.backup_dir / 'gpt-backup.bin').read_bytes()
    H, E = parse(prim[BS:2 * BS], prim[2 * BS:2 * BS + 82 * 128])
    ents_len = H['n'] * H['esz']
    pe = prim[H['elba'] * BS:H['elba'] * BS + ents_len]
    print(f"primary: my={H['my']} alt={H['alt']} usable={H['first']}..{H['last']} entries@{H['elba']} n={H['n']} "
          f"esz={H['esz']} crc ok={check_crc(prim[BS:2*BS], pe, H)}")
    # backup: last 8 blocks of the disk; header is the last block (alt), entries just before it
    disk_blocks = H['alt'] + 1
    base = disk_blocks - 8
    Hb, Eb = parse(back[(H['alt'] - base) * BS:(H['alt'] - base + 1) * BS], b'')  if False else (None, None)
    bh = back[(H['alt'] - base) * BS:(H['alt'] - base + 1) * BS]
    Hb, _ = parse(bh, b'\0' * ents_len)
    be = back[(Hb['elba'] - base) * BS:(Hb['elba'] - base) * BS + ents_len]
    print(f"backup:  my={Hb['my']} alt={Hb['alt']} entries@{Hb['elba']} crc ok={check_crc(bh, be, Hb)} "
          f"entries identical to primary={be == pe}")
    used = [e for e in E if e['first'] or e['last']]
    for e in used[-4:]:
        print(f"  #{e['i']:2d} {e['name']:<14} {e['first']:>9}..{e['last']:>9}  ({(e['last']-e['first']+1)*BS/2**30:.2f} GiB)")
    print(f"  used entries: {len(used)} of {H['n']}")
    ud = [e for e in E if e['name'] == 'userdata']
    assert len(ud) == 1
    ud = ud[0]
    nxt = min((e for e in used if e['first'] > ud['last']), key=lambda e: e['first'])
    assert nxt['first'] == ud['last'] + 1, 'something sits between userdata and the next partition'
    if not a.make:
        return
    # hakios takes the END of userdata's range: [h_first .. ud.last]; userdata keeps the front. Nothing else moves.
    hb = a.hakios_gib * 2**30 // BS
    h_last = ud['last']
    h_first = (h_last + 1 - hb) // ALIGN * ALIGN               # start aligned down to 1 MiB
    u_last = h_first - 1
    assert u_last > ud['first'] + 8 * 2**30 // BS
    print(f"plan: userdata {ud['first']}..{ud['last']} -> {ud['first']}..{u_last} "
          f"({(u_last-ud['first']+1)*BS/2**30:.2f} GiB);  hakios {h_first}..{h_last} "
          f"({(h_last-h_first+1)*BS/2**30:.2f} GiB, APFS type);  next partition {nxt['name']} unchanged")
    # every entry is used: grow the entry count by one. 83*128 B still fits in the same 3 blocks (LBA 2..4 / backup
    # 31240184..31240186), and first usable LBA (8) / last usable (31240183) do not change.
    free = [e for e in E if not (e['first'] or e['last'])]
    if free:
        slot_i = free[0]['i']
    else:
        assert (H['n'] + 1) * H['esz'] <= (H['first'] - H['elba']) * BS, 'entry array would overflow'
        slot_i = H['n'] + 1
        H['n'] += 1; Hb['n'] += 1
        ents_len = H['n'] * H['esz']
        pe = prim[H['elba'] * BS:H['elba'] * BS + ents_len]
        be = back[(Hb['elba'] - base) * BS:(Hb['elba'] - base) * BS + ents_len]
        assert pe[-128:] == bytes(128) and be[-128:] == bytes(128), 'slot after the last entry is not empty'
    slot = dict(i=slot_i)
    print(f"new entry slot #{slot['i']} (entry count now {H['n']})")
    new = bytearray(pe)
    o = (ud['i'] - 1) * H['esz']
    new[o + 40:o + 48] = struct.pack('<Q', u_last)
    o = (slot['i'] - 1) * H['esz']
    ent = struct.pack('<16s16sQQQ', APFS_TYPE.bytes_le, uuid.uuid4().bytes_le, h_first, h_last, 0)
    ent += 'hakios'.encode('utf-16-le').ljust(72, b'\0')
    new[o:o + H['esz']] = ent.ljust(H['esz'], b'\0')
    ecrc = zlib.crc32(bytes(new)) & 0xffffffff
    # primary image: blocks 0..7 with the same MBR, new header, new entries, rest unchanged
    P = bytearray(prim)
    P[BS:2 * BS] = build_header(H, H['my'], H['alt'], H['elba'], ecrc)
    P[H['elba'] * BS:H['elba'] * BS + ents_len] = new
    B = bytearray(back)
    B[(Hb['elba'] - base) * BS:(Hb['elba'] - base) * BS + ents_len] = new
    B[(H['alt'] - base) * BS:(H['alt'] - base + 1) * BS] = build_header(Hb, Hb['my'], Hb['alt'], Hb['elba'], ecrc)
    a.make.mkdir(parents=True, exist_ok=True)
    (a.make / 'gpt-primary-B.bin').write_bytes(P)
    (a.make / 'gpt-backup-B.bin').write_bytes(B)
    # self-check by re-parsing
    H2, E2 = parse(P[BS:2 * BS], P[2 * BS:2 * BS + ents_len])
    print('re-parse primary crc ok', check_crc(P[BS:2 * BS], P[H2['elba'] * BS:H2['elba'] * BS + ents_len], H2))
    Hb2, _ = parse(B[(H['alt'] - base) * BS:(H['alt'] - base + 1) * BS], b'\0' * ents_len)
    print('re-parse backup crc ok', check_crc(B[(H['alt'] - base) * BS:(H['alt'] - base + 1) * BS],
                                                B[(Hb2['elba'] - base) * BS:(Hb2['elba'] - base) * BS + ents_len], Hb2))
    diff_e = [i + 1 for i in range(H['n']) if pe[i * 128:(i + 1) * 128] != new[i * 128:(i + 1) * 128]]
    print('changed entries:', diff_e, ' blocks changed primary:',
          [i for i in range(8) if prim[i*BS:(i+1)*BS] != P[i*BS:(i+1)*BS]],
          ' backup (relative to disk end-8):', [i for i in range(8) if back[i*BS:(i+1)*BS] != B[i*BS:(i+1)*BS]])
    print(f"write: primary blocks 0..7 at LBA 0; backup blocks at LBA {base}..{base+7}")


if __name__ == '__main__':
    main()
