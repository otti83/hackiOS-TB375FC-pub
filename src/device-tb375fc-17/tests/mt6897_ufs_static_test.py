#!/usr/bin/env python3
"""Static checks of Mt6897Ufs (v16: S2 read-only + the S3 write window). Usage:
   mt6897_ufs_static_test.py KIT_DIR SHENGUFS_REF_DIR BUILD_DIR [KERNEL_MACHO]
KIT_DIR = package/Mt6897Ufs, SHENGUFS_REF_DIR = a ShengUfs 02a67a7 checkout, BUILD_DIR = tree/build/mt6897-ufs."""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

kit, ref, build = (Path(a) for a in sys.argv[1:4])
kernel = Path(sys.argv[4]) if len(sys.argv) > 4 else None
fails = []


def check(ok, what):
    print(('PASS ' if ok else 'FAIL ') + what)
    if not ok:
        fails.append(what)


# Line endings normalized: the Windows clone of ShengUfs is checked out with CRLF (git autocrlf).
norm = lambda p: p.read_bytes().replace(b'\r\n', b'\n').decode()
sha = lambda s: hashlib.sha256(s.encode()).hexdigest()
for name in ['RootTransportLayout.h', 'RootQueue.h', 'TransferPoll.h', 'CompletionWait.h', 'RootDiagnostics.h']:
    check(sha(norm(kit / name)) == sha(norm(ref / name)), f'{name} is an unchanged copy of ShengUfs')

# RootCommands.h: ShengUfs plus exactly HakiOS local patch 1 (PORTING.md): the store/log window LUN is ROOT_STORE_LUN (default 0).
LOCAL_PATCH_1 = [
    ('// ---- Persistent store and log windows',
     '// HakiOS local patch 1 (PORTING.md): the LUN of the store/log windows is set by the port (ShengUfs: LUN 0).\n'
     '#ifndef ROOT_STORE_LUN\n#define ROOT_STORE_LUN 0\n#endif\n\n// ---- Persistent store and log windows'),
    ('lun != 0 || !hostInWindow', 'lun != ROOT_STORE_LUN || !hostInWindow'),
    ('hostScsiDir (slot, 0, cdb, 10, 1, blocks', 'hostScsiDir (slot, ROOT_STORE_LUN, cdb, 10, 1, blocks'),
    ('hostScsiDir (slot, 0, cdb, 10, 0, 0, 10000000', 'hostScsiDir (slot, ROOT_STORE_LUN, cdb, 10, 0, 0, 10000000'),
]
expected = norm(ref / 'RootCommands.h')
for old, new in LOCAL_PATCH_1:
    check(expected.count(old) == 1, f'local patch 1 anchor present once in ShengUfs: {old[:40]}')
    expected = expected.replace(old, new)
# HakiOS local patch 2 (v22b, PORTING.md): data command timeouts set by the port (defaults = ShengUfs's 1 s / 2 s / 10 s), and the
# completion waits measured (longest, over 0.5 s).
LOCAL_PATCH_2 = [
    ('struct UfsPrd { uint64_t addr; uint32_t bytes; };\n',
     '// HakiOS local patch 2 (PORTING.md): the data command timeouts are set by the port (ShengUfs: read 1 s, write 2 s, flush 10 s), and\n'
     '// every completion wait is measured (longest wait, waits over 0.5 s) for the port\'s status line.\n'
     '#ifndef ROOT_READ_TIMEOUT_US\n#define ROOT_READ_TIMEOUT_US 1000000\n#endif\n'
     '#ifndef ROOT_WRITE_TIMEOUT_US\n#define ROOT_WRITE_TIMEOUT_US 2000000\n#endif\n'
     '#ifndef ROOT_SYNC_TIMEOUT_US\n#define ROOT_SYNC_TIMEOUT_US 10000000\n#endif\n'
     'static volatile uint64_t gRootMaxWait = 0, gRootSlowWaits = 0;\n'
     'struct UfsPrd { uint64_t addr; uint32_t bytes; };\n'),
    ('  UfsTransferEnd end = pollUfsTransfer (port, state);\n  __atomic_store_n (&gSlotIssuedAt[slot.index], 0, __ATOMIC_RELAXED);\n',
     '  UfsTransferEnd end = pollUfsTransfer (port, state);\n  __atomic_store_n (&gSlotIssuedAt[slot.index], 0, __ATOMIC_RELAXED);\n'
     '  {\n    static uint64_t half = 0;\n    const uint64_t waited = mach_absolute_time () - port.started;\n'
     '    if (!half) nanoseconds_to_absolutetime (500000000ULL, &half);\n    if (waited > gRootMaxWait) __atomic_store_n (&gRootMaxWait, waited, __ATOMIC_RELAXED);\n'
     '    if (waited > half) __atomic_fetch_add (&gRootSlowWaits, 1, __ATOMIC_RELAXED);\n  }\n'),
    ('blocks * 4096U, 1000000, &scsi', 'blocks * 4096U, ROOT_READ_TIMEOUT_US, &scsi'),
    ('blocks * 4096U, 2000000, &scsi', 'blocks * 4096U, ROOT_WRITE_TIMEOUT_US, &scsi'),
    ('cdb, 10, 0, 0, 10000000, &scsi', 'cdb, 10, 0, 0, ROOT_SYNC_TIMEOUT_US, &scsi'),
]
for old, new in LOCAL_PATCH_2:
    check(expected.count(old) == 1, f'local patch 2 anchor present once: {old[:40]!r}')
    expected = expected.replace(old, new)
check(sha(norm(kit / 'RootCommands.h')) == sha(expected), 'RootCommands.h = ShengUfs 02a67a7 + local patches 1 (store LUN) and 2 (timeouts, wait stats), nothing else')
check('#define ROOT_READ_TIMEOUT_US 30000000' in (kit / 'Mt6897Ufs.cpp').read_text() and '#define ROOT_SYNC_TIMEOUT_US 60000000' in (kit / 'Mt6897Ufs.cpp').read_text(),
      'port timeouts = Linux sd: 30 s read/write, 60 s flush')

own = {p.name: p.read_text() for p in (kit / 'Mt6897Ufs.cpp', kit / 'Mt6897UfsBlock.cpp', kit / 'Mt6897UfsPlatform.h')}
code = {k: re.sub(r'//[^\n]*', '', v) for k, v in own.items()}
glue, blk, plat = code['Mt6897Ufs.cpp'], code['Mt6897UfsBlock.cpp'], code['Mt6897UfsPlatform.h']
# Write paths: never the log window, RPMB or the 32-slot upgrade; the store-window functions only in the three glue wrappers.
for fn in ['hostLogOpen', 'hostRpmbScsi', 'hostSlotsUpgrade']:
    check(all(fn not in c for c in code.values()), f'no call of {fn}')
# v17: two callers of the one transport allow-list (hostStoreOpen accepts ONE window, once): the mode-5 S3 diagnostic and the
# ShengUfs persistent Data store (native_ufs_store_open, data-persist=2, at the end of `hakios`). Writes: the S3 wrapper and the
# ShengUfs storeWrite; cache flush: the S3 wrapper and native_ufs_store_sync.
check(glue.count('hostStoreOpen') == 2 and 'mt6897_ufs_window_open (uint64_t first, uint64_t blocks) { return gHost.ready && hostStoreOpen (first, blocks); }' in glue
      and 'if (storeMode () == 2 && !hostStoreOpen (first, blocks)) reason = "window refused";' in glue,
      'hostStoreOpen called twice: mt6897_ufs_window_open (S3) and native_ufs_store_open (Data store, data-persist=2)')
check(glue.count('hostWrite4k') == 2 and '{ return checked (hostWrite4k (kLun, lba, blocks, src), ' in glue
      and 'hostWrite4k (kLun, gStoreRegionFirst + rel, chunk, src, fua)' in glue, 'hostWrite4k only in mt6897_ufs_write and storeWrite')
check(glue.count('hostSyncCache') == 2 and '{ return checked (hostSyncCache (), ' in glue
      and "storeMode () == 2 && gStoreRegionBlocks && checked (hostSyncCache (), " in glue, 'hostSyncCache only in mt6897_ufs_sync and native_ufs_store_sync')
check('uint64_t first = gStoreGeometry.last + 1 - reserve - blocks;' in glue and 'else if (partition - blocks - reserve < imageBlocks + 1024)' in glue,
      'Data store placed at the end of hakios below the reserve, clear of the SHNGROOT image + 4 MiB (ShengUfs rule)')
check(all(f not in c for f in ('hostWrite4k', 'hostStoreOpen', 'hostSyncCache') for c in (blk, plat)), 'block device and platform layer use only the wrappers')
# v22b: the port's local-patch-2 timeout defines sit between the LUN define and the include.
check(re.search(r'#define ROOT_STORE_LUN 2\n(?:[ \t]*\n|#define ROOT_(?:READ|WRITE|SYNC)_TIMEOUT_US \d+\n)*#include "RootCommands.h"', glue) is not None and 'static constexpr uint8_t kLun = 2;' in glue, 'store LUN = kLun = 2')
# Our own CDBs: only TEST UNIT READY (0x00) and READ CAPACITY(10) (0x25). WRITE(10)/SYNCHRONIZE CACHE come only from ShengUfs.
cdbs = re.findall(r'uint8_t\s+(\w+)\s*\[\s*(?:6|10|16)\s*\]\s*=\s*\{\s*(0x[0-9a-fA-F]+|\d+)', ''.join(code.values()))
check(cdbs and all(int(op, 0) in (0x00, 0x25) for _, op in cdbs), f'own CDBs are TUR/READ CAPACITY only: {cdbs}')
check(all(re.search(r'\b0x(2a|8a|aa|42|04|35|91)\b', c, re.I) is None for n, c in code.items() if n != 'Mt6897UfsPlatform.h'),
      'no WRITE/UNMAP/FORMAT/SYNC opcode literal in the glue or the block device')
rc = norm(kit / 'RootCommands.h')
check(re.search(r'\{\s*0x(42|04)\b', rc) is None and re.search(r'cdb\[\d+\]\s*=\s*\{\s*0x(42|04)\b', rc) is None, 'no UNMAP/FORMAT CDB anywhere in the transport')
# The window: a hard allow-list in the reused transport (checked before a slot is taken), the right constants, opened after the guards.
w4k = rc[rc.index('static IOReturn hostWrite4k'):rc.index('static IOReturn hostSyncCache')]
check(w4k.index('!hostInWindow (lba, blocks)') < w4k.index('hostSlotTake'), 'hostWrite4k checks the window before taking a slot')
check(w4k.count('hostScsiDir') == 1 and '0x2a' in w4k, 'the only WRITE(10) builder is hostWrite4k')
check('kSuperFirst = 444416, kSuperLast = 2803711, kWinBlocks = 65536' in blk and 'kWinFirst = kSuperLast + 1 - kWinBlocks' in blk,
      'window = the last 65536 blocks of super (LU2 2738176..2803711)')
d = blk[blk.index('static void diagnostics'):]
check(d.index('windowSafe ()') < d.index('mt6897_ufs_window_open (kWinFirst, kWinBlocks)') < d.index('publishWindow (provider)') < d.index('s3WriteTest'),
      'S3 order: guards, then window open, then the window device, then the test')
check(blk.count('mt6897_ufs_window_open (kWinFirst') == 1 and blk.count('mt6897_ufs_window_open (') == 2 and "mt6897_ufs_mode () == 5" in d, 'the window is opened only with hakios-ufs=5, in one place')
check('if (toMedia && !writable) return kIOReturnNotWritable;' in blk, 'the read-only instance refuses writes')
check('reportWriteProtection (bool *v) override { *v = !writable;' in blk, 'write protection reported per instance')
check(blk.count('configure (kWinFirst, kWinBlocks, true,') == 1 and blk.count('->configure (') == 2 and 'reportWriteProtection (bool *v) override { *v = true;' in blk, 'only the S3 window instance is configured writable; the SHNGROOT window class is always write-protected')
check(blk.index('block >= blocks || count > blocks - block') < blk.index('if (toMedia && !writable)'), 'per-instance bounds checked first')
check("mode < 4 || mode > 7) return nullptr;" in glue, "NativeUfs acts only with hakios-ufs=4..7 (v18: 7 = the owner root)")
# v18c: after the late registration, a resource is published so IOResources matching runs again and the NativeRamBlock personality
# (matched before the class existed) creates its instance; the call sits after postModLoad.
check("IOService::publishResource (\"HakiOSNativeRamBlock\")" in blk and blk.index("status = OSMetaClass::postModLoad (handle);") < blk.index("if (meta) startRamBlock ();"), "NativeRamBlock: rematch after the late registration (publishResource), then wait for its instance")
# v18 (R3): the owner-root hook authenticates only with hakios-ufs=7 AND hakios-root-unverified=1, UUID-only, zero digest.
check("mt6897_ufs_mode () == 7 && PE_parse_boot_argn (\"hakios-root-unverified\"" in blk and "if (digest) bzero (digest, 48);" in blk, "UUID-only root authentication needs hakios-ufs=7 and hakios-root-unverified=1 and returns a zero digest")
# Query writes: exactly one SET FLAG (function 0x81, opcode 0x06), and it is used only for fDeviceInit (IDN 1).
check(plat.count('0x81') == 1 and 'slot.ucd[12] = 0x06' in plat, 'one QUERY write builder (SET FLAG)')
uses = re.findall(r'mtkSetFlag\s*\(\s*(0x[0-9a-f]+|\d+)\s*\)', glue)
check(uses == ['0x01'], f'SET FLAG used only for fDeviceInit: {uses}')
allowed = {0xd0a8, 0x155e, 0xd0a6, 0xd0a1, 0x1571, 0x15a8, 0x15a7, 0x1552, 0x1554, 0x1556, 0x15d0, 0x15d6, 0x1569, 0x1568, 0x1584,
           0x1583, 0x1560, 0x1580, 0x156a, 0x15d4, 0x15b0, 0x15b1, 0x15b2, 0x15b3, 0x15b4, 0x15b5, 0xd041, 0xd042, 0xd043}
sets = {int(a, 0) for a in re.findall(r'(?:dmeSet|\bS)\s*\(\s*(0x[0-9a-fA-F]+)', plat)}
check(sets <= allowed, f'DME_SET attributes within the documented list: {sorted(hex(a) for a in sets - allowed)}')
check(glue.count('mtkDeviceSetup ()') == 1 and glue.find('gHost.ready = true;') < glue.find('mtkDeviceSetup ()') < glue.find('hostEnableInterrupt ();'),
      'v15b: mtkDeviceSetup runs once, after gHost.ready and before hostEnableInterrupt')

nm = lambda path, *opts: subprocess.run(['llvm-nm', *opts, str(path)], text=True, capture_output=True).stdout
lib = build / 'libMt6897Ufs.a'
if lib.exists():
    symbols = nm(lib)
    for fn in ['hostLogOpen', 'hostRpmbScsi']:
        check(fn not in symbols, f'archive contains no {fn}')
    for obj, init in [('IOBlockStorageDevice.o', '__GLOBAL__sub_I_IOBlockStorageDevice.cpp'), ('Mt6897UfsBlock.o', '__GLOBAL__sub_I_Mt6897UfsBlock.cpp')]:
        heads = subprocess.run(['llvm-objdump', '--section-headers', str(build / obj)], text=True, capture_output=True).stdout
        check('__mod_init_func' not in heads, f'{obj}: no __mod_init_func (late registration)')
        check(re.search(r' T ' + re.escape(init), nm(build / obj)) is not None, f'{obj}: {init} is global')
if kernel:
    ksyms = nm(kernel)
    for s in ['_mt6897_ufs_block_start', '_mt6897_ufs_read', '_mt6897_ufs_write', '_mt6897_ufs_window_open', '_mt6897_ufs_sync',
              '__ZN9NativeUfs10gMetaClassE', '_armcpu_spi_attach']:
        check(s in ksyms, f'kernel contains {s}')
print('ALL PASSED' if not fails else f'{len(fails)} FAILED')
sys.exit(1 if fails else 0)
