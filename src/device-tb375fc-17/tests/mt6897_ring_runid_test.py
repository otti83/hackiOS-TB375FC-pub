#!/usr/bin/env python3
"""v16b: the run-ID ring reader (package/Mt6897Ufs/RingRunId.h), host-built with g++ and driven with ring samples,
plus static checks that the ring path uses only aligned 32-bit loads and no libc memory/string routine.

The read32 callback used here faults (exit 3) on any unaligned offset or any offset outside the mapping, standing in for the
Device-memory alignment fault that panicked v16 on the tablet (ESR 0x96000021)."""
import os, re, struct, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "package/Mt6897Ufs"
fails = []
def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond: fails.append(name)

hdr = (PKG / "RingRunId.h").read_text()
blk = (PKG / "Mt6897UfsBlock.cpp").read_text()
code = re.sub(r"//[^\n]*", "", hdr)
check("RingRunId.h uses no memcpy/memcmp/memmove/memset/strstr/strncmp/bcopy/bzero",
      not re.search(r"\b(memcpy|memcmp|memmove|memset|strstr|strncmp|strcmp|bcopy|bzero)\b", code))
fr = blk[blk.index("static void findRunId"):blk.index("// The test pattern of window block")]
check("findRunId uses no memcpy/memcmp/strstr", not re.search(r"\b(memcpy|memcmp|memmove|strstr|strncmp|bcopy)\b", fr))
check("findRunId reads the ring only through ringCopyTimeOrder", "ringCopyTimeOrder (ringRead32" in fr and "getVirtualAddress" in fr)
rr = blk[blk.index("static uint32_t ringRead32"):]; rr = rr[:rr.index("\n")]
check("ringRead32 is one volatile 32-bit load", "volatile const uint32_t" in rr)

drv = r"""
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#include "RingRunId.h"
static std::vector<uint8_t> M;
static uint32_t rd (void *, uint32_t off) {
  if ((off & 3) || off + 4 > M.size ()) { std::printf ("FAULT %u\n", off); std::exit (3); }
  uint32_t v; std::memcpy (&v, &M[off], 4); return v; }
int main (int argc, char **argv) {
  FILE *f = std::fopen (argv[1], "rb"); std::fseek (f, 0, SEEK_END); long n = std::ftell (f); std::fseek (f, 0, SEEK_SET);
  M.resize (n); std::fread (M.data (), 1, n, f); std::fclose (f);
  std::vector<uint8_t> raw (n - 12), out (n - 12); uint32_t s, st, sz; char id[13] = "000000000000";
  uint32_t got = ringCopyTimeOrder (rd, nullptr, uint32_t (n), raw.data (), out.data (), &s, &st, &sz);
  if (!got) { std::printf ("INVALID\n"); return 0; }
  std::printf ("%s %u\n", ringFindRunId (out.data (), got, id) ? id : "NONE", got); return 0; }
"""
BYTES = 0x80000; CAP = BYTES - 12
def ring_linear(text):
    d = bytearray(BYTES); d[0:12] = struct.pack("<III", 0x43474244, len(text), len(text)); d[12:12+len(text)] = text; return bytes(d)
def ring_wrapped(chrono, start):
    assert len(chrono) == CAP
    d = bytearray(BYTES); d[0:12] = struct.pack("<III", 0x43474244, start, CAP)
    for i, c in enumerate(chrono): d[12 + (start + i) % CAP] = c
    return bytes(d)
with tempfile.TemporaryDirectory() as td:
    td = Path(td); exe = td / "t"
    (td / "d.cpp").write_text(drv)
    r = subprocess.run(["g++", "-std=c++17", "-O1", "-I", str(PKG), str(td / "d.cpp"), "-o", str(exe)], capture_output=True, text=True)
    check("host build of RingRunId.h", r.returncode == 0)
    if r.returncode: print(r.stderr); sys.exit(1)
    def run(img):
        p = td / "r.bin"; p.write_bytes(img)
        return subprocess.run([str(exe), str(p)], capture_output=True, text=True)
    r = run(ring_linear(b"boot\nHAKIOS-RUN 0123456789ab 2026-11-30 x\nmore\n"))
    check("linear ring: id found, no fault", r.returncode == 0 and r.stdout.startswith("0123456789ab "))
    old = b"\nHAKIOS-RUN 111111111111 old\n"; new = b"\nHAKIOS-RUN abcdefabcdef new\n[HAKIOS-XNU] K1\n"
    # the newest line straddles the wrap point; an unaligned start cursor
    fill = b"x" * (CAP - len(old) - len(new))
    chrono = old + fill + new
    for start in (5, 7, 13, CAP - 9, CAP - 30):
        r = run(ring_wrapped(chrono, start))
        check(f"wrapped ring start={start}: newest id, no fault", r.returncode == 0 and r.stdout.startswith("abcdefabcdef "))
    r = run(ring_linear(b"HAKIOS-RUN 0123456789abf x\n"))
    check("13-hex token is not accepted", r.returncode == 0 and r.stdout.startswith("NONE"))
    r = run(ring_linear(b"HAKIOS-RUN 0123456789AB x\n"))
    check("uppercase hex is not accepted", r.returncode == 0 and r.stdout.startswith("NONE"))
    bad = bytearray(ring_linear(b"HAKIOS-RUN 0123456789ab x\n")); bad[4:8] = struct.pack("<I", 3)
    check("partial ring with start != size is rejected", run(bytes(bad)).stdout.startswith("INVALID"))
    bad = bytearray(ring_linear(b"x")); bad[0:4] = b"XXXX"
    check("bad signature is rejected", run(bytes(bad)).stdout.startswith("INVALID"))
    # the exact v16 crash state: start = 0x7fff5? use registers seen (x9 0x7fff5, x19 0x7fff4) -> start near cap, unaligned
    r = run(ring_wrapped(chrono, CAP - 11))
    check("v16 crash-like cursor near cap (unaligned): no fault", r.returncode == 0 and r.stdout.startswith("abcdefabcdef "))
print("ALL PASSED" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
