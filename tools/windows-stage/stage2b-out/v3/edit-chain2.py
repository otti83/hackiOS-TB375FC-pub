p = '/home/<user>/hakios/xnu-kernel-mtk-helio/loader/chainboot.py'
t = open(p).read()
o = '''               [--uefi-payload FAT [--uefi-payload-dest ADDR]]]'''
n = '''               [--uefi-trim] [--uefi-payload FAT [--uefi-payload-dest ADDR] [--uefi-payload-codec none|lzma]]]

--uefi-trim: the FD without its trailing fill (an FV's free space, 0xff): "UEFT" {u32 magic, u32 stored, u64 base,
u32 full, u32 fill, u64 0} + the first `stored` bytes; the loader writes the fill in at the base before the FD
starts. The TB375FC FD uses 629,234 of its 8 MiB.
--uefi-payload-codec lzma: the FAT stored as an LZMA stream in the UEPL container (flag 2); the loader decodes it
into a scratch area (the board's XNU area), checks it, and only then puts it at dest. A 64 MiB FAT of 9.7 MB
gzip -9 is 6.5 MB of LZMA, and LK no longer inflates the 64 MiB.'''
assert t.count(o) == 1
t = t.replace(o, n)
open(p, 'w').write(t)
print('ok')
