p = '/home/<user>/hakios/xnu-kernel-mtk-helio/loader/chainboot.py'
t = open(p).read()
def sub(o, n):
    global t
    assert t.count(o) == 1, o
    t = t.replace(o, n)
sub('''def uefi_container(fd, base):
    # mtkloader.c uefi_find/boot_uefi: "UEFD", u32 size, u64 base (where the FD runs and is entered), the FD
    if len(fd) == 0 or len(fd) % 16:
        raise SystemExit(f'UEFI FD of {len(fd)} bytes: its size must be a non-zero multiple of 16')
    if fd[0x28:0x2c] != b'_FVH':
        raise SystemExit('UEFI FD: no firmware volume ("_FVH" at 0x28) at its start')
    return struct.pack('<IIQ', 0x44464555, len(fd), base) + fd
''', '''def uefi_container(fd, base, trim=False):
    # mtkloader.c uefi_find/boot_uefi (uefipl.h uefd_find): "UEFD", u32 size, u64 base (where the FD runs and is
    # entered), the FD; or trimmed, "UEFT", u32 stored, u64 base, u32 full, u32 fill, u64 0, the first `stored`
    # bytes: the rest of the FD is all `fill` (an FV's free space), which the loader writes in at the base itself
    if len(fd) == 0 or len(fd) % 16:
        raise SystemExit(f'UEFI FD of {len(fd)} bytes: its size must be a non-zero multiple of 16')
    if fd[0x28:0x2c] != b'_FVH':
        raise SystemExit('UEFI FD: no firmware volume ("_FVH" at 0x28) at its start')
    if not trim:
        return struct.pack('<IIQ', 0x44464555, len(fd), base) + fd
    fill = fd[-1]
    stored = len(fd.rstrip(bytes([fill])))
    stored = (stored + 15) & ~15
    assert fd[stored:] == bytes([fill]) * (len(fd) - stored)
    return struct.pack('<IIQIIQ', 0x54464555, stored, base, len(fd), fill, 0) + fd[:stored]
''')
sub('''def uefi_payload_container(fat, dest):''', '''def uefi_payload_container(fat, dest, codec='none'):''')
sub('''    head = struct.pack('<IIQQ32sII', UEPL_MAGIC, 1, len(fat), dest, hashlib.sha256(fat).digest(),
                       zlib.crc32(fat) & 0xffffffff, UEPL_DATA_OFF)
    return pad(head, UEPL_DATA_OFF) + fat''', '''    crc = zlib.crc32(fat) & 0xffffffff
    if codec == 'lzma':
        # lzma_alone (5 bytes of properties lc=3 lp=0 pb=2, the size field, an end mark), the strongest preset;
        # the loader decodes it into a scratch area and checks it before anything goes to dest (uefipl.h)
        import lzma
        data = lzma.compress(fat, format=lzma.FORMAT_ALONE, preset=9 | lzma.PRESET_EXTREME)
        props = data[0]
        if props >= 225 or props % 9 + (props // 9) % 5 > 4:
            raise SystemExit(f'UEFI payload: LZMA properties {props:#x}: lc + lp above 4')
        assert lzma.decompress(data, format=lzma.FORMAT_ALONE) == fat
        flags, stored = 3, pad(data, 16)
    elif codec == 'none':
        data, flags, stored = fat, 1, fat
    else:
        raise SystemExit(f'--uefi-payload-codec {codec}: none or lzma')
    head = struct.pack('<IIQQ32sIIQII', UEPL_MAGIC, flags, len(fat), dest, hashlib.sha256(fat).digest(), crc,
                       UEPL_DATA_OFF, len(data), zlib.crc32(stored) & 0xffffffff, 0)
    return pad(head, UEPL_DATA_OFF) + stored''')
sub('''    uepl_dest = UEPL_DEST
''', '''    uepl_dest = UEPL_DEST
    uepl_codec = 'none'
    uefi_trim = '--uefi-trim' in argv
    if uefi_trim:
        argv.remove('--uefi-trim')
    while '--uefi-payload-codec' in argv:
        i = argv.index('--uefi-payload-codec')
        uepl_codec = argv[i + 1]
        del argv[i:i + 2]
''')
sub('''uefi_container(uefi, uefi_base)''', '''uefi_container(uefi, uefi_base, uefi_trim)''')
sub('''        uepl = uefi_payload_container(uepl, uepl_dest)''', '''        uepl = uefi_payload_container(uepl, uepl_dest, uepl_codec)''')
open(p, 'w').write(t)
print('ok')
