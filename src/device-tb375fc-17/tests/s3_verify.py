#!/usr/bin/env python3
"""Verify the S3 (v16) write test from Android's side, on the PC.

On the tablet (Android root), after the run:
  dd if=/dev/block/by-name/super bs=4096 skip=2293760 count=65536 of=/data/local/tmp/window.bin      # the 256 MiB window
  dd if=/dev/block/by-name/super bs=4096 count=2293760 | sha256sum   # super outside the window: must still be 40c48855...
Then: adb pull /data/local/tmp/window.bin ; python3 s3_verify.py window.bin <run-id>
The run ID is the 12-hex-digit ID req*.sh printed, which the kernel logs as "K-ufs5: run id <id>".

Checks: window blocks 0..1023 (4 MiB) and 65535 equal the kernel's pattern (Mt6897UfsBlock.cpp patternBlock); every other block
is zero (the window was zero before the first run; blocks of an earlier S3 run with a different ID are reported, not failed).
Prints sum32 (LE u32 sum mod 2^32, as the kernel logs) and sha256 of the 4 MiB and of the last block."""
import hashlib
import struct
import sys

BLOCK, NBLOCKS, TEST = 4096, 65536, 1024
M64 = (1 << 64) - 1


def pattern(run_id: bytes, index: int) -> bytes:
    f = 0xcbf29ce484222325
    for b in run_id:
        f = ((f ^ b) * 0x100000001b3) & M64
    x = (f ^ (index * 0x9E3779B97F4A7C15)) & M64
    if not x:
        x = 1
    out = bytearray(b'HKS3' + run_id + struct.pack('<Q', index))
    for _ in range(509):
        x ^= x >> 12
        x ^= (x << 25) & M64
        x ^= x >> 27
        out += struct.pack('<Q', (x * 0x2545F4914F6CDD1D) & M64)
    assert len(out) == BLOCK
    return bytes(out)


def sum32(b: bytes) -> int:
    return sum(struct.unpack(f'<{len(b) // 4}I', b)) & 0xffffffff


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    data = open(sys.argv[1], 'rb').read()
    run_id = sys.argv[2].strip().encode()
    if len(run_id) != 12 or any(c not in b'0123456789abcdef' for c in run_id):
        sys.exit('run id must be 12 lowercase hex digits')
    if len(data) != BLOCK * NBLOCKS:
        sys.exit(f'window.bin must be {BLOCK * NBLOCKS} bytes (got {len(data)})')
    blk = lambda i: data[i * BLOCK:(i + 1) * BLOCK]
    bad = [i for i in list(range(TEST)) + [NBLOCKS - 1] if blk(i) != pattern(run_id, i)]
    expect4 = b''.join(pattern(run_id, i) for i in range(TEST))
    zero = bytes(BLOCK)
    nonzero = [i for i in range(TEST, NBLOCKS - 1) if blk(i) != zero]
    other_runs = [i for i in nonzero if blk(i)[:4] == b'HKS3']
    print(f'4 MiB (blocks 0..1023): {"match" if not [i for i in bad if i < TEST] else "MISMATCH"}  '
          f'sum32={sum32(data[:TEST * BLOCK]):08x} (expected {sum32(expect4):08x})  sha256={hashlib.sha256(data[:TEST * BLOCK]).hexdigest()}')
    last = blk(NBLOCKS - 1)
    print(f'last block (65535): {"match" if NBLOCKS - 1 not in bad else "MISMATCH"}  sum32={sum32(last):08x} '
          f'(expected {sum32(pattern(run_id, NBLOCKS - 1)):08x})  sha256={hashlib.sha256(last).hexdigest()}')
    if bad:
        print(f'mismatching test blocks: {len(bad)} (first {bad[:8]})')
        hdr = blk(bad[0])[:24]
        print(f'  block {bad[0]} header: {hdr[:16]!r} index={struct.unpack("<Q", hdr[16:24])[0]}')
    print(f'other blocks non-zero: {len(nonzero)} ({len(other_runs)} carry an S3 header from another run)')
    ok = not bad and len(nonzero) == len(other_runs)
    print('S3 VERIFY PASS' if ok else 'S3 VERIFY FAIL')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
