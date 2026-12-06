#!/usr/bin/env python3
"""Per-module FD comparison (v9): unpack FVMAIN like 54-compare-fd.py, walk every firmware volume ("_FVH") in the
SEC part and in FVMAIN, and compare the FFS files by name GUID after mapping one build path onto the other.
Differences that lie only inside CodeView RSDS records (the PDB GUID/age a rebuild changes) are reported apart.
  58-compare-fd-modules.py A.fd PATH_A B.fd PATH_B"""
import importlib.util
import re
import struct
import sys
import uuid
from pathlib import Path

spec = importlib.util.spec_from_file_location('c', Path(__file__).with_name('54-compare-fd.py'))
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


def files(blob):
    out = {}
    for m in re.finditer(b'_FVH', blob):
        fv = m.start() - 0x28
        if fv < 0:
            continue
        length = struct.unpack_from('<Q', blob, fv + 0x20)[0]
        hlen = struct.unpack_from('<H', blob, fv + 0x30)[0]
        if not (0x48 <= hlen < 0x1000):
            continue
        end = min(fv + length, len(blob))       # the SEC part is cut where the LZMA section starts
        ext = struct.unpack_from('<H', blob, fv + 0x34)[0]
        at = fv + hlen
        if ext:
            at = (fv + ext + struct.unpack_from('<I', blob, fv + ext + 16)[0] + 7) & ~7
        while at + 24 <= end:
            name = blob[at:at + 16]
            if name == b'\xff' * 16:
                break
            size = int.from_bytes(blob[at + 20:at + 23], 'little')
            ftype = blob[at + 18]
            if size < 24 or at + size > end:
                break
            key = (str(uuid.UUID(bytes_le=name)), ftype, fv)
            out[key] = blob[at + 24:at + size]
            at = (at + size + 7) & ~7
    return out


def rsds_spans(b):
    spans = []
    for m in re.finditer(b'RSDS', b):
        spans.append((m.start() + 4, m.start() + 24))     # GUID (16) + age (4)
    return spans


def name_of(body):
    m = re.search(rb'([A-Za-z0-9_]+)\.(?:dll|efi|pdb)', body)
    return m.group(1).decode() if m else '?'


def main():
    a_fd, pa, b_fd, pb = sys.argv[1], sys.argv[2].encode(), sys.argv[3], sys.argv[4].encode()
    a_sec, a_main = c.unpack(open(a_fd, 'rb').read())
    b_sec, b_main = c.unpack(open(b_fd, 'rb').read())
    b_sec, b_main = b_sec.replace(pb, pa), b_main.replace(pb, pa)
    for part, x, y in (('SEC/PEI', a_sec, b_sec), ('FVMAIN', a_main, b_main)):
        fa, fb = files(x), files(y)
        ga = {(k[0], k[1]): v for k, v in fa.items()}
        gb = {(k[0], k[1]): v for k, v in fb.items()}
        same = rsds_only = 0
        changed = []
        for k in sorted(set(ga) | set(gb)):
            va, vb = ga.get(k), gb.get(k)
            if va == vb:
                same += 1
                continue
            if va is None or vb is None or len(va) != len(vb):
                changed.append((k, name_of(va or vb), 'size', len(va or b''), len(vb or b'')))
                continue
            diff = [i for i in range(len(va)) if va[i] != vb[i]]
            spans = rsds_spans(va)
            if all(any(s <= i < e for s, e in spans) for i in diff):
                rsds_only += 1
            else:
                changed.append((k, name_of(va), 'bytes', len(diff), len(va)))
        print(f'{part}: {len(ga)} files; {same} identical, {rsds_only} differ only in RSDS debug IDs, {len(changed)} changed')
        for k, nm, kind, p, q in changed:
            print(f'  CHANGED {k[0]} type {k[1]:#x} {nm}: ' + (f'size {p} -> {q}' if kind == 'size' else f'{p} of {q} bytes differ'))


main()
