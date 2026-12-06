#!/usr/bin/env python3
# v16 (S3): edit Mt6897Ufs.cpp (Windows mirror): the store-window LUN define, the write-window wrappers, hakios-ufs=5.
import sys
p = sys.argv[1]
t = open(p).read()


def rep(old, new):
    global t
    assert t.count(old) == 1, (old, t.count(old))
    t = t.replace(old, new)


rep('static uint64_t hostDmaAddress (const void *va);\n#include "RootCommands.h"',
    'static uint64_t hostDmaAddress (const void *va);\n'
    '// v16 (S3): the store window lives on LU2 (local patch 1 in RootCommands.h; PORTING.md).\n'
    '#define ROOT_STORE_LUN 2\n#include "RootCommands.h"')
rep('// Mt6897Ufs: the UniXNU ShengUfs UFS transport ported to MT6897 (TB375FC), read-only.',
    '// Mt6897Ufs: the UniXNU ShengUfs UFS transport ported to MT6897 (TB375FC). Read-only, except (v16, S3, hakios-ufs=5) one\n'
    '// write window opened through ShengUfs hostStoreOpen and enforced by its hostWrite4k (RootCommands.h).')
rep('// It starts only with the boot-arg hakios-ufs=4, attached to the platform root, and never publishes anything itself.',
    '// It starts only with the boot-arg hakios-ufs=4 or 5, attached to the platform root, and never publishes anything itself.')
rep('extern "C" IOReturn mt6897_ufs_read (uint64_t lba, uint32_t blocks, void *dst) { return hostRead4k (kLun, lba, blocks, dst); }',
    'extern "C" IOReturn mt6897_ufs_read (uint64_t lba, uint32_t blocks, void *dst) { return hostRead4k (kLun, lba, blocks, dst); }\n'
    '// v16 (S3). The only write entry points, thin wrappers over the reused ShengUfs store-window code: hostStoreOpen accepts\n'
    '// one window once; hostWrite4k refuses any WRITE(10) whose [lba, lba+blocks) is not inside it before a slot is taken\n'
    '// (nothing reaches the doorbell); hostSyncCache is SYNCHRONIZE CACHE(10) on the window LUN.\n'
    'extern "C" bool mt6897_ufs_window_open (uint64_t first, uint64_t blocks) { return gHost.ready && hostStoreOpen (first, blocks); }\n'
    'extern "C" IOReturn mt6897_ufs_write (uint64_t lba, uint32_t blocks, const void *src) { return hostWrite4k (kLun, lba, blocks, src); }\n'
    'extern "C" IOReturn mt6897_ufs_sync (void) { return hostSyncCache (); }\n'
    'extern "C" uint64_t mt6897_ufs_commands (void) { return gDirectCommands + gStagedCommands; }')
rep('static uint32_t hakiosUfsMode (void)\n{',
    'extern "C" uint32_t mt6897_ufs_mode (void);\nstatic uint32_t hakiosUfsMode (void)\n{')
rep('  return mode;\n}\n',
    '  return mode;\n}\nextern "C" uint32_t mt6897_ufs_mode (void) { return hakiosUfsMode (); }\n')
rep('  // Only the root personality, and only with hakios-ufs=4; every IOPlatformDevice candidate is declined.\n'
    '  if (!OSDynamicCast (IOPlatformExpertDevice, provider) || hakiosUfsMode () != 4) return nullptr;',
    '  // Only the root personality, and only with hakios-ufs=4 (read-only) or 5 (plus the S3 window); every IOPlatformDevice\n'
    '  // candidate is declined.\n'
    '  const uint32_t mode = hakiosUfsMode ();\n'
    '  if (!OSDynamicCast (IOPlatformExpertDevice, provider) || (mode != 4 && mode != 5)) return nullptr;')
rep('  IOLog ("K-ufs4: Mt6897Ufs (ShengUfs port) scheduled, read-only\\n");',
    '  IOLog ("K-ufs4: Mt6897Ufs (ShengUfs port) scheduled, %s\\n", hakiosUfsMode () == 5 ? "read-only + S3 window" : "read-only");')
open(p, 'w').write(t)
print('ok')
