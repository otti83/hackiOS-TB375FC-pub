#!/usr/bin/env python3
"""Compare two FDs after unpacking FVMAIN (LZMA) and mapping one build path onto another of the same length.
  54-compare-fd.py A.fd PATH_A B.fd PATH_B
CLANGPDB DEBUG builds embed the build directory (PDB paths in every PE's debug directory), so a rebuild in
another directory differs in those bytes and in everything LZMA compresses after them."""
import lzma
import sys

GUID = bytes.fromhex('98584eee143959429d6edc7bd79403cf') + b'\x18\x00\x01\x00'


def unpack(fd):
    at = fd.find(GUID)
    main = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(fd[at + 20:])
    return fd[:at], main


def main():
    a_fd, pa, b_fd, pb = sys.argv[1], sys.argv[2].encode(), sys.argv[3], sys.argv[4].encode()
    assert len(pa) == len(pb), 'the two paths must have the same length'
    a_sec, a_main = unpack(open(a_fd, 'rb').read())
    b_sec, b_main = unpack(open(b_fd, 'rb').read())
    print(f'paths in A: SEC {a_sec.count(pa)}, FVMAIN {a_main.count(pa)}; in B: SEC {b_sec.count(pb)}, FVMAIN {b_main.count(pb)}')
    b_sec, b_main = b_sec.replace(pb, pa), b_main.replace(pb, pa)
    for name, x, y in (('SEC/PEI part (before the LZMA section)', a_sec, b_sec), ('FVMAIN (unpacked)', a_main, b_main)):
        if len(x) != len(y):
            print(f'{name}: lengths differ ({len(x)} vs {len(y)})')
            continue
        diff = [i for i in range(len(x)) if x[i] != y[i]]
        print(f'{name}: {len(x)} bytes, {len(diff)} differ after the path mapping'
              + (f' (first at {diff[0]:#x})' if diff else ' -> identical'))


if __name__ == '__main__':
    main()


def classify(a_fd, pa, b_fd, pb):
    """where the differing bytes are: inside a CodeView RSDS record (debug id), or elsewhere"""
    out = {}
    for name, x, y in zip(('SEC', 'FVMAIN'), unpack(open(a_fd, 'rb').read()), unpack(open(b_fd, 'rb').read())):
        y = y.replace(pb, pa)
        rsds, other = 0, []
        for i in range(min(len(x), len(y))):
            if x[i] != y[i]:
                j = x.rfind(b'RSDS', max(0, i - 24), i + 1)
                if j >= 0 and i < j + 24:
                    rsds += 1
                else:
                    other.append(i)
        out[name] = (rsds, other)
        print(f'{name}: {rsds} differing bytes inside RSDS debug records (GUID/age), {len(other)} elsewhere'
              + (f': first {[hex(v) for v in other[:8]]}' if other else ''))
    return out
