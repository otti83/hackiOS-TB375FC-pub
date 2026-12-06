#!/usr/bin/env python3
"""v17 (R2) host checks for the SHNGROOT window code in package/Mt6897Ufs.

1. RootWindowRead.h and RootPublication.h are byte for byte ShengUfs 02a67a7; RootLayout.h differs only by the two documented
   local patches (partition name `hakios`, LUN kRootLayoutLun) and their comment.
2. ShengUfs's own host tests (tests/RootLayout.cpp, RootWindowRead.cpp, RootPublication.cpp) are compiled against OUR headers and
   run. RootLayout.cpp is adapted only where the patch requires it: the partition name in its GPT fixture, kRootLayoutLun, and (for
   the real-manifest case) our partition's LBA range.
3. Extra cases: a manifest whose image is larger than the partition (truncated partition) and a window outside the image are
   refused (status 4); our real manifest (argument) validates with the OS and SystemOS windows.

usage: mt6897_ufs_root_test.py SHENGUFS_DIR [MANIFEST_4096_BYTES]
"""
import re, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / 'package' / 'Mt6897Ufs'
S = Path(sys.argv[1])
MANIFEST = sys.argv[2] if len(sys.argv) > 2 else None
fails = 0


def check(cond, what):
    global fails
    print(('PASS ' if cond else 'FAIL ') + what)
    fails += 0 if cond else 1


for name in ('RootWindowRead.h', 'RootPublication.h'):
    check((HERE / name).read_bytes() == (S / name).read_bytes(), f'{name} identical to ShengUfs')
ours = (HERE / 'RootLayout.h').read_text().splitlines()
theirs = (S / 'RootLayout.h').read_text().splitlines()
norm = [l for l in ours if not l.startswith('// HakiOS local copy') and not l.startswith('// (2 on MT6897) instead of 0.')]
norm = [l.replace('hostRead4k (kRootLayoutLun, ', 'hostRead4k (0, ')
         .replace('static const char wanted[] = "hakios";   // HakiOS local patch (1)', 'static const char wanted[] = "userdata";')
        for l in norm]
check(norm == theirs, 'RootLayout.h = ShengUfs + only the two documented patches')

block = (HERE / 'Mt6897UfsBlock.cpp').read_text()
opens = [m.start() for m in re.finditer(r'mt6897_ufs_window_open \(', block)]
gate = block.find('if (mt6897_ufs_mode () == 5) {')
check(len(opens) == 2 and gate > 0 and opens[1] > gate and block.find('}', gate) > 0 and 'if (mt6897_ufs_mode () >= 5)' not in block,
      'the only write-window open is inside the mode-5 (S3) branch; mode 6 opens no write window')
check('class Mt6897UfsRootWindow' in block and 'reportWriteProtection (bool *v) override { *v = true;' in block and
      'if (buffer->getDirection () != kIODirectionIn) return kIOReturnNotWritable;' in block, 'SHNGROOT window devices are read-only')

work = Path(tempfile.mkdtemp(prefix='mt6897-root-'))
for header in ('RootLayout.h', 'RootWindowRead.h', 'RootPublication.h', 'RootDiagnostics.h'):
    (work / header).write_bytes((HERE / header).read_bytes())
(work / 'tests').mkdir()


def build_run(name, source, args=()):
    src = work / 'tests' / (name + '.cpp')
    src.write_text(source)
    exe = work / name
    r = subprocess.run(['g++', '-std=c++17', '-O1', '-w', '-o', str(exe), str(src), '-lcrypto'], capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-2000:])
        return False
    r = subprocess.run([str(exe), *args], capture_output=True, text=True)
    if r.returncode:
        print(r.stdout[-1000:], r.stderr[-1000:])
    return r.returncode == 0


layout = (S / 'tests' / 'RootLayout.cpp').read_text()
layout = layout.replace('#include "../RootLayout.h"', 'constexpr uint8_t kRootLayoutLun = 2;\n#include "../RootLayout.h"')
layout = layout.replace('for(unsigned i=0;i<8;++i)entries[56+2*i]="userdata"[i];',
                        'for(unsigned i=0;i<6;++i)entries[56+2*i]="hakios"[i];')
# The real-manifest branch of the ShengUfs test uses its device's userdata range; ours is LBA 18587392..31170551. Its GPT fixture
# then needs a last-usable LBA and backup that hold that range.
layout = layout.replace('userdata=0x2f3840;put64(entries+32,userdata);put64(entries+40,0x3d0abfa);',
                        'userdata=18587392;put64(entries+32,userdata);put64(entries+40,31170551);'
                        'put64(header+48,31240183);put64(header+32,31240191);')
extra = r'''
static void hakiosExtra() {
  // a manifest whose image is larger than the partition (the partition was truncated): bounds (4)
  expect([]{put64(manifest+16,(506-8+1)*4096ULL+4096);},true,4);
  // a window that ends outside the image: bounds (4)
  expect([]{put64(manifest+24+40,65536);},true,4);
  // no manifest at all (an empty partition): 1
  expect([]{memset(manifest,0,4096);},true,1,false);
}
int main(int argc,char **argv) {
'''
layout = layout.replace('int main(int argc,char **argv) {', extra, 1)
layout = re.sub(r'(int main\(int argc,char \*\*argv\) \{\n)', r'\1  hakiosExtra();\n', layout, count=1)
check(build_run('RootLayout', layout, [MANIFEST] if MANIFEST else []),
      'ShengUfs tests/RootLayout.cpp on our header (+ truncated/out-of-range/empty cases' + (', + real manifest)' if MANIFEST else ')'))
for name in ('RootWindowRead', 'RootPublication'):
    # Linux portability only: uint64_t is unsigned long here, so ShengUfs's {0ULL,UINT64_MAX} list mixes two types (on macOS it
    # does not); the values are unchanged.
    text = (S / 'tests' / f'{name}.cpp').read_text().replace('{0ULL,UINT64_MAX}', '{0ULL,(unsigned long long)UINT64_MAX}')
    check(build_run(name, text), f'ShengUfs tests/{name}.cpp on our header')
print('ALL PASSED' if not fails else f'{fails} FAILED')
sys.exit(1 if fails else 0)
