#!/usr/bin/env python3
"""v16 (S3): unit test of the write allow-list. Compiles the real code on the host:
   - ShengUfs hostStoreOpen / hostLogOpen / hostInWindow (RootCommands.h, with local patch 1), and
   - the per-instance bounds check of Mt6897UfsBlock::doAsyncReadWrite (Mt6897UfsBlock.cpp),
then checks inside, both edges, one before, one after, ranges crossing either edge, zero length and 64-bit overflow wrap.
Usage: mt6897_ufs_window_test.py KIT_DIR    (needs a host C++ compiler: c++/g++/clang++)"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

kit = Path(sys.argv[1])
rc = kit.joinpath('RootCommands.h').read_text().replace('\r\n', '\n')
blk = kit.joinpath('Mt6897UfsBlock.cpp').read_text()


def function(src, signature):
    i = src.index(signature)
    j = src.index('\n}\n', i) + 3
    return src[i:j]


window = ('static bool gStoreOpen = false, gLogOpen = false;\n'
          'static uint64_t gStoreFirst = 0, gStoreBlocks = 0, gLogFirst = 0, gLogBlocks = 0;\n'
          + function(rc, 'static bool hostLogOpen (') + function(rc, 'static bool hostInWindow (') + function(rc, 'static bool hostStoreOpen ('))
cond = re.search(r'if \((!buffer \|\| !completion \|\| !completion->action \|\| !count \|\| block >= blocks \|\| count > blocks - block \|\|\s*'
                 r'buffer->getLength \(\) < count \* 4096)\) return kIOReturnBadArgument;', blk)
assert cond, 'Mt6897UfsBlock bounds check not found'
bounds = cond.group(1).replace('!buffer || !completion || !completion->action || ', '').replace('buffer->getLength ()', 'length')
consts = re.search(r'static constexpr uint64_t kSuperFirst = (\d+), kSuperLast = (\d+), kWinBlocks = (\d+);', blk)
first = int(consts.group(2)) + 1 - int(consts.group(3))
blocks = int(consts.group(3))
src = f'''#include <cstdint>
#include <cstdio>
{window}
static bool deviceRefuses (uint64_t block, uint64_t count, uint64_t blocks, uint64_t length) {{ return {bounds}; }}
static int fails = 0;
static void expect (bool got, bool want, const char *what) {{ if (got != want) {{ ++fails; printf ("FAIL %s\\n", what); }} else printf ("PASS %s\\n", what); }}
int main () {{
  const uint64_t F = {first}ULL, N = {blocks}ULL;
  expect (hostInWindow (F, 1), false, "nothing writable before the window is opened");
  expect (hostStoreOpen (F, N), true, "window opens once");
  expect (hostStoreOpen (F, N), false, "window does not open twice");
  expect (hostStoreOpen (0, 1), false, "no second store window");
  expect (hostInWindow (F, 1), true, "first block");
  expect (hostInWindow (F, 1024), true, "4 MiB at the start");
  expect (hostInWindow (F + N - 1, 1), true, "last block");
  expect (hostInWindow (F, (uint32_t) N), true, "the whole window");
  expect (hostInWindow (F - 1, 1), false, "one before (LU2 2738175)");
  expect (hostInWindow (F + N, 1), false, "one after");
  expect (hostInWindow (F - 1, 2), false, "crosses the start");
  expect (hostInWindow (F + N - 1, 2), false, "crosses the end");
  expect (hostInWindow (F, (uint32_t) N + 1), false, "one block too long");
  expect (hostInWindow (0, 1), false, "LBA 0 (protective MBR)");
  expect (hostInWindow (1, 1), false, "LBA 1 (GPT)");
  expect (hostInWindow (UINT64_MAX, 2), false, "64-bit wrap at the top");
  expect (hostInWindow (F + 5, 0xffffffffu), false, "huge count");
  expect (hostInWindow (F - 0x100000000ULL, 1), false, "window minus 2^32");
  expect (hostInWindow (F + 0x100000000ULL, 1), false, "window plus 2^32 (no 32-bit truncation)");
  // Mt6897UfsBlock (window instance, blocks = N): refuses before touching the transport.
  expect (deviceRefuses (0, 1, N, 4096), false, "device: block 0");
  expect (deviceRefuses (N - 1, 1, N, 4096), false, "device: last block");
  expect (deviceRefuses (N, 1, N, 4096), true, "device: block 65536 (one past)");
  expect (deviceRefuses (N - 1, 2, N, 8192), true, "device: crosses the end");
  expect (deviceRefuses (0, 0, N, 4096), true, "device: zero length");
  expect (deviceRefuses (1, UINT64_MAX, N, UINT64_MAX), true, "device: count wraps");
  expect (deviceRefuses (UINT64_MAX, 1, N, 4096), true, "device: block wraps");
  expect (deviceRefuses (0, 2, N, 4096), true, "device: buffer shorter than the request");
  printf (fails ? "%d FAILED\\n" : "ALL PASSED\\n", fails);
  return fails != 0;
}}
'''
# The kernel's test pattern (patternBlock) must equal tests/s3_verify.py's, byte for byte: dump two blocks from the C code.
pat = function(blk, 'static void patternBlock (')
src = src.replace('int main () {', '#include <cstring>\n#include <initializer_list>\n' + pat + '''
static void dumpPattern () {
  static uint8_t p[4096];
  const char id[13] = "0123456789ab";
  for (uint64_t index : {0ULL, 1ULL, 1023ULL, 65535ULL}) { patternBlock (p, id, index); for (unsigned k = 0; k < 4096; k++) printf ("%02x", p[k]); printf ("\\n"); }
}
int main () {
  dumpPattern ();''')
cxx = shutil.which('c++') or shutil.which('g++') or shutil.which('clang++')
if not cxx:
    sys.exit('no host C++ compiler')
with tempfile.TemporaryDirectory() as d:
    c = Path(d) / 'w.cpp'
    c.write_text(src)
    subprocess.run([cxx, '-std=c++17', '-O1', '-Wall', '-Wno-unused-function', '-o', str(Path(d) / 'w'), str(c)], check=True)
    r = subprocess.run([str(Path(d) / 'w')], text=True, capture_output=True)
    lines = r.stdout.splitlines()
    dumps, rest = lines[:4], lines[4:]
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import s3_verify
    same = all(bytes.fromhex(h) == s3_verify.pattern(b'0123456789ab', i) for h, i in zip(dumps, (0, 1, 1023, 65535)))
    print(('PASS' if same else 'FAIL') + ' kernel patternBlock == tests/s3_verify.py pattern (blocks 0, 1, 1023, 65535)')
    print('\n'.join(rest))
    sys.exit(r.returncode or (0 if same else 1))
