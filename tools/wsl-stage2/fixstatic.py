p = '/root/stage2/device-tb375fc-17/tests/mt6897_ufs_static_test.py'
t = open(p).read()
old1 = """check(glue.count('hostStoreOpen') == 1 and 'mt6897_ufs_window_open (uint64_t first, uint64_t blocks) { return gHost.ready && hostStoreOpen (first, blocks); }' in glue,
      'hostStoreOpen called once, only in mt6897_ufs_window_open')
check(glue.count('hostWrite4k') == 1 and '{ return hostWrite4k (kLun, lba, blocks, src); }' in glue, 'hostWrite4k called once, only in mt6897_ufs_write')
check(glue.count('hostSyncCache') == 1 and '{ return hostSyncCache (); }' in glue, 'hostSyncCache called once, only in mt6897_ufs_sync')"""
new1 = """# v17: two callers of the one transport allow-list (hostStoreOpen accepts ONE window, once): the mode-5 S3 diagnostic and the
# ShengUfs persistent Data store (native_ufs_store_open, data-persist=2, at the end of `hakios`). Writes: the S3 wrapper and the
# ShengUfs storeWrite; cache flush: the S3 wrapper and native_ufs_store_sync.
check(glue.count('hostStoreOpen') == 2 and 'mt6897_ufs_window_open (uint64_t first, uint64_t blocks) { return gHost.ready && hostStoreOpen (first, blocks); }' in glue
      and 'if (storeMode () == 2 && !hostStoreOpen (first, blocks)) reason = "window refused";' in glue,
      'hostStoreOpen called twice: mt6897_ufs_window_open (S3) and native_ufs_store_open (Data store, data-persist=2)')
check(glue.count('hostWrite4k') == 2 and '{ return hostWrite4k (kLun, lba, blocks, src); }' in glue
      and 'hostWrite4k (kLun, gStoreRegionFirst + rel, chunk, src, fua)' in glue, 'hostWrite4k only in mt6897_ufs_write and storeWrite')
check(glue.count('hostSyncCache') == 2 and '{ return hostSyncCache (); }' in glue
      and "storeMode () == 2 && gStoreRegionBlocks && hostSyncCache ()" in glue, 'hostSyncCache only in mt6897_ufs_sync and native_ufs_store_sync')
check('uint64_t first = gStoreGeometry.last + 1 - reserve - blocks;' in glue and 'else if (partition - blocks - reserve < imageBlocks + 1024)' in glue,
      'Data store placed at the end of hakios below the reserve, clear of the SHNGROOT image + 4 MiB (ShengUfs rule)')"""
assert old1 in t; t = t.replace(old1, new1)
old2 = "check(blk.count('configure (kWinFirst, kWinBlocks, true,') == 1 and blk.count('configure (') == 2, 'only the window instance is configured writable')"
new2 = ("check(blk.count('configure (kWinFirst, kWinBlocks, true,') == 1 and blk.count('->configure (') == 2 and "
        "'reportWriteProtection (bool *v) override { *v = true;' in blk, "
        "'only the S3 window instance is configured writable; the SHNGROOT window class is always write-protected')")
assert old2 in t; t = t.replace(old2, new2)
old3 = """check("(mode != 4 && mode != 5)" in glue, 'NativeUfs acts only with hakios-ufs=4 or 5')"""
new3 = """check("mode < 4 || mode > 6) return nullptr;" in glue, 'NativeUfs acts only with hakios-ufs=4, 5 or 6')"""
assert old3 in t; t = t.replace(old3, new3)
open(p, 'w').write(t)
print('ok')
