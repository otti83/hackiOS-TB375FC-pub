#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""HakiOS v27: the owner trust bundle for gpu-test (plan userland-test-port-plan.md S2).

  1. UniXNU scripts/trust-append-module.py IN OUT CDHASH... (unchanged, run from the UniXNU checkout): the IPSW bundle's modules byte for
     byte, then one version-2 owner module with the cdhashes (hash type 2), loaded as an engineering module.
  2. The structural check of DarwinBoot's ValidTrustCaches, copied from UniXNU scripts/make-owner-trust-bundle.py valid_like_the_loader.
  3. Own: the original bundle must be the pinned 7416ca4f... one, and every original module of the output must equal it byte for byte.

    gpu-test-trust-bundle.py UNIXNU IN OUT CDHASH [CDHASH ...]     (prints "sha256 <hex>" last)
"""
import hashlib
import struct
import subprocess
import sys
from pathlib import Path

ORIGINAL_SHA256 = '7416ca4f8377146626bb284e2133c76bee6cb4e3ee0af5d648b186235a7323a7'


def valid_like_the_loader(data):
    # The same structural checks as drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c ValidTrustCaches (UniXNU make-owner-trust-bundle.py).
    count = struct.unpack_from('<I', data)[0]
    if not 0 < count <= 128:
        return False
    for index in range(count):
        start = struct.unpack_from('<I', data, 4 + 4 * index)[0]
        end = struct.unpack_from('<I', data, 8 + 4 * index)[0] if index + 1 < count else len(data)
        if start < 4 + 4 * count or start & 3 or end > len(data) or end - start < 24 or struct.unpack_from('<I', data, start)[0] != 2:
            return False
        entries = struct.unpack_from('<I', data, start + 20)[0]
        if end - start != 24 + entries * 24:
            return False
        for entry in range(entries):
            at = start + 24 + entry * 24
            if not 1 <= data[at + 20] <= 4 or (entry and data[at - 24:at - 4] >= data[at:at + 20]):
                return False
    return True


def modules(data):
    count = struct.unpack_from('<I', data)[0]
    starts = list(struct.unpack_from('<%dI' % count, data, 4)) + [len(data)]
    return [data[starts[i]:starts[i + 1]] for i in range(count)]


def main():
    unixnu, src, out, hashes = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4:]
    original = src.read_bytes()
    if hashlib.sha256(original).hexdigest() != ORIGINAL_SHA256:
        sys.exit('%s is not the pinned IPSW trust bundle %s' % (src, ORIGINAL_SHA256))
    subprocess.run(['python3', str(unixnu / 'scripts/trust-append-module.py'), str(src), str(out), *hashes], check=True)
    bundle = out.read_bytes()
    if not valid_like_the_loader(bundle):
        sys.exit('the trust bundle would be refused by the boot loader (ValidTrustCaches)')
    old, new = modules(original), modules(bundle)
    if len(new) != len(old) + 1 or new[:len(old)] != old:
        sys.exit('the original modules are not unchanged')
    own = new[-1]
    count = struct.unpack_from('<I', own, 20)[0]
    listed = sorted(own[24 + 24 * i:44 + 24 * i].hex() for i in range(count))
    if listed != sorted(set(h.lower() for h in hashes)):
        sys.exit('the owner module does not hold exactly the given cdhashes')
    print('PASS: %d original modules unchanged + owner module with %d cdhash(es): %s' % (len(old), count, ' '.join(listed)))
    print('sha256 ' + hashlib.sha256(bundle).hexdigest())


if __name__ == '__main__':
    main()
