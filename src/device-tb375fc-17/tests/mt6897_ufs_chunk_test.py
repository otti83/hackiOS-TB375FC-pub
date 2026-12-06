#!/usr/bin/env python3
"""v15b: host emulation of Mt6897UfsBlock's multi-chunk read path and of the v15 diagnostic, from the source.
   mt6897_ufs_chunk_test.py KIT_DIR
Checks (1) the source's chunk loop shape, (2) an emulated disk read through that loop is byte-exact for all request shapes the
diagnostics use, (3) the v15 diagnostic (eight 1 MiB reads into one 1 MiB buffer, printed afterwards) reproduces the device report
(super MiB 7's first16), (4) v15b's checker accepts the right data and rejects a buffer holding only the last chunk."""
import random
import re
import sys
from pathlib import Path

kit = Path(sys.argv[1])
src = (kit / 'Mt6897UfsBlock.cpp').read_text()
fails = []


def check(ok, what):
    print(('PASS ' if ok else 'FAIL ') + what)
    if not ok:
        fails.append(what)


bounce = int(re.search(r'kBounceBlocks\s*=\s*(\d+)', src).group(1))
check(bounce == 256, f'bounce = {bounce} blocks (1 MiB)')
# v16: the instance's first LU2 block (base) is added: 0 for the whole-LU instance, the window start for the S3 instance.
check('mt6897_ufs_read (base + block + done, chunk, bounce)' in src and 'mt6897_ufs_write (base + block + done, chunk, bounce)' in src,
      'loop reads/writes LBA base+block+done')
check('buffer->writeBytes (done * 4096, bounce, chunk * 4096U)' in src, 'loop copies to the caller at done*4096')
check('done += chunk;' in src, 'loop advances done by chunk')
check('readThrough' not in src, 'v15 readThrough diagnostic removed')

BS = 4096
rng = random.Random(6897)
disk = bytes(rng.getrandbits(8) for _ in range(12 * (1 << 20)))     # 12 MiB of a fake super


def transport(lba, blocks):                                          # mt6897_ufs_read
    return disk[lba * BS:(lba + blocks) * BS]


def do_async_read(block, count):                                     # Mt6897UfsBlock::doAsyncReadWrite, as in the source
    dst = bytearray(count * BS)
    done = 0
    while done < count:
        chunk = bounce if count - done > bounce else count - done
        b = transport(block + done, chunk)
        dst[done * BS:done * BS + chunk * BS] = b
        done += chunk
    return bytes(dst)


for off, size in [(0, 8 << 20), (5 << 20, 3 << 20), (4096, 4096), (12288, (1 << 20) + 8192)] + [(i << 20, 1 << 20) for i in range(8)]:
    got = do_async_read(off // BS, size // BS)
    check(got == disk[off:off + size], f'emulated read @{off} {size} B is exact')

# v15 diagnostic: eight 1 MiB reads into ONE 1 MiB buffer, first16 printed after the loop -> MiB 7.
buf = b''
for at in range(0, 8 << 20, 1 << 20):
    buf = do_async_read(at // BS, (1 << 20) // BS)
check(buf[:16] == disk[7 << 20:(7 << 20) + 16], 'v15 diagnostic prints MiB 7 (reproduces the device report)')


def sum32(p):
    return sum(int.from_bytes(p[i:i + 4], 'little') for i in range(0, len(p), 4)) & 0xffffffff


ref = [(disk[i << 20:(i << 20) + 16], sum32(disk[i << 20:(i + 1) << 20])) for i in range(8)]


def checkmib(p, first, mib):                                         # v15b checkMib
    return sum(1 for i in range(mib) if (p[i << 20:(i << 20) + 16], sum32(p[i << 20:(i + 1) << 20])) != ref[first + i])


check(checkmib(do_async_read(0, (8 << 20) // BS), 0, 8) == 0, 'v15b check A (one 8 MiB read) passes on correct data')
check(checkmib(do_async_read((5 << 20) // BS, (3 << 20) // BS), 5, 3) == 0, 'v15b check C (3 MiB at 5 MiB) passes')
check(checkmib(buf * 8, 0, 8) == 7, 'v15b check rejects a buffer that holds only the last chunk (7 mismatches)')
# the reference table embedded in the source equals the Android reference file
table = re.findall(r'\{\s*"([0-9a-f]{32})",\s*0x([0-9a-f]{8})\s*\}', src)
android = Path(__file__).resolve().parents[3] / 'logs' / 'stage2b-v15-run1' / 'android-super-8mib-ref.txt'
if android.exists():
    want = re.findall(r'first16:\s*([0-9a-f]{32})\s+sum32:\s*([0-9a-f]{8})', android.read_text())
    check(table == want and len(table) == 8, 'kSuperRef equals logs/stage2b-v15-run1/android-super-8mib-ref.txt')
else:
    check(len(table) == 8, 'kSuperRef has 8 entries (Android reference file not found here)')
print('ALL PASSED' if not fails else f'{len(fails)} FAILED')
sys.exit(1 if fails else 0)
