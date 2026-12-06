#!/usr/bin/env python3
# v16 (S3): assemble Mt6897UfsBlock.cpp from the v15b file plus v16-block-class.cpp and v16-block-s3.cpp.
import re
import sys
p, cls, s3 = sys.argv[1:4]
t = open(p).read()
cls_text = open(cls).read()
s3_text = open(s3).read()


def rep(old, new):
    global t
    assert t.count(old) == 1, (old[:80], t.count(old))
    t = t.replace(old, new)


# 1. header comment
rep('// Mt6897UfsBlock: the whole of UFS LU2 as a read-only IOBlockStorageDevice; Apple\'s prelinked IOStorageFamily then publishes the\n'
    '// whole-disk IOMedia, the GPT partitions (IOGUIDPartitionScheme) and their BSD nodes.\n',
    '// Mt6897UfsBlock: the whole of UFS LU2 as a read-only IOBlockStorageDevice; Apple\'s prelinked IOStorageFamily then publishes the\n'
    '// whole-disk IOMedia, the GPT partitions (IOGUIDPartitionScheme) and their BSD nodes. v16 (S3, hakios-ufs=5): a second instance\n'
    '// publishes the write window (the last 256 MiB of super) as its own writable device; see the S3 section below.\n')
# 2. includes and the transport interface
rep('#include <IOKit/IOBufferMemoryDescriptor.h>\n', '#include <IOKit/IOBufferMemoryDescriptor.h>\n#include <IOKit/IODeviceMemory.h>\n')
rep('extern "C" IOReturn mt6897_ufs_read (uint64_t lba, uint32_t blocks, void *dst);\n',
    'extern "C" IOReturn mt6897_ufs_read (uint64_t lba, uint32_t blocks, void *dst);\n'
    'extern "C" IOReturn mt6897_ufs_write (uint64_t lba, uint32_t blocks, const void *src);   // v16: ShengUfs hostWrite4k\n'
    'extern "C" IOReturn mt6897_ufs_sync (void);                                               // v16: ShengUfs hostSyncCache\n'
    'extern "C" bool mt6897_ufs_window_open (uint64_t first, uint64_t blocks);                 // v16: ShengUfs hostStoreOpen\n'
    'extern "C" uint64_t mt6897_ufs_commands (void);\n'
    'extern "C" uint32_t mt6897_ufs_mode (void);\n')
# 3. the class through free()
start = t.index('class Mt6897UfsBlock : public IOBlockStorageDevice {')
stop = t.index('void Mt6897UfsBlock::stop (IOService *provider)')
t = t[:start] + cls_text + '\n' + t[stop:]
# 4. the S3 section after verifyThrough, and the diagnostics flow
anchor = 'extern "C" volatile uint64_t native_ufs_irqs;\n'
rep(anchor, s3_text + '\n' + anchor)
rep('static void diagnostics (IOService *client)\n{',
    'static Mt6897UfsBlock *publishWindow (IOService *provider);\n\nstatic void diagnostics (IOService *client, IOService *provider)\n{')
rep('  IOLog ("K-ufs4: interrupts %llu; done\\n", native_ufs_irqs);\n}',
    '  if (mt6897_ufs_mode () == 5) {\n'
    '    unsigned s3 = 1;\n'
    '    if (!windowSafe ()) IOLog ("K-ufs5: S3 not started: a guard failed, nothing was opened or written\\n");\n'
    '    else if (!mt6897_ufs_window_open (kWinFirst, kWinBlocks)) IOLog ("K-ufs5: S3 not started: window open refused\\n");\n'
    '    else if (Mt6897UfsBlock *w = publishWindow (provider)) {\n'
    '      IOLog ("K-ufs5: window open: LU2 %llu..%llu (%llu blocks), the only writable range\\n", kWinFirst, kWinFirst + kWinBlocks - 1, kWinBlocks);\n'
    '      IOSleep (2000);                                                // let IOBlockStorageDriver publish the window IOMedia\n'
    '      s3 = s3WriteTest (client, w);\n'
    '    }\n'
    '    IOLog ("K-ufs5: WRITE VERIFY %s (%u failures)\\n", s3 ? "FAIL" : "PASS", s3);\n'
    '  }\n'
    '  IOLog ("K-ufs4: interrupts %llu; done\\n", native_ufs_irqs);\n}\n\n'
    'static Mt6897UfsBlock *publishWindow (IOService *provider)\n'
    '{\n'
    '  Mt6897UfsBlock *w = OSTypeAlloc (Mt6897UfsBlock);\n'
    '  if (w) w->configure (kWinFirst, kWinBlocks, true, "HakiOS scratch window");\n'
    '  const char *step = !w ? "alloc" : !w->init (nullptr) ? "init" : !w->attach (provider) ? "attach" : !w->start (provider) ? "start" : nullptr;\n'
    '  if (step) { IOLog ("K-ufs5: FAILED window device %s\\n", step); OSSafeReleaseNULL (w); return nullptr; }\n'
    '  return w;\n'
    '}')
rep('  diagnostics (disk);\n}', '  diagnostics (disk, provider);\n}')
open(p, 'w').write(t)
print('ok', len(t.splitlines()), 'lines')
