p = '/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/verify_candidate.py'
t = open(p).read()
a = t.index("    magic, size, base = struct.unpack_from('<IIQ', blob, res3)")
b = t.index("    nonce_pa = plat['HAKIOS_LOADER_MARKER'] + 0x800")
new = r'''    # v3: the FD trimmed ("UEFT": the bytes up to its 0xff fill), or whole ("UEFD")
    magic = struct.unpack_from('<I', blob, res3)[0]
    if magic == 0x54464555:
        _, stored, base, size, fillb, rsv = struct.unpack_from('<IIQIIQ', blob, res3)
        hlen = 32
    else:
        _, stored, base = struct.unpack_from('<IIQ', blob, res3)
        size, fillb, rsv, hlen = stored, 0, 0, 16
    raw = blob[res3 + hlen:res3 + hlen + stored] + bytes([fillb]) * (size - stored)
    check(res3 == pad(0x40000 + len(simage), 16) and magic in (0x44464555, 0x54464555) and size == len(fd) and base == 0x40000000
          and rsv == 0 and stored % 16 == 0 and stored <= size,
          f'"{"UEFT" if magic == 0x54464555 else "UEFD"}" at res3 {res3:#x}: {stored:#x} of {size:#x} bytes stored'
          + (f', the rest {fillb:#04x}' if magic == 0x54464555 else '') + f', base {base:#x}')
    check(raw == fd, f'the FD in the blob, with its fill, is SILICIUM_UEFI-2b-alpha.fd, byte for byte ({sha(raw)[:16]})')
    # stage 2b: the UEPL container (v3: an LZMA stream)
    uepl = struct.unpack_from('<Q', blob, 0x20)[0]
    fd_end = res3 + hlen + stored
    check(uepl == pad(fd_end, 4096) and blob[fd_end:uepl].count(0) == uepl - fd_end,
          f'"UEPL" offset (header word 0x20) {uepl:#x}: the 4 KiB boundary after the FD (ends {fd_end:#x}), zeros between')
    um, uf, us, ud, ush, uc, uo, ucs, ucc, urs = struct.unpack_from('<IIQQ32sIIQII', blob, uepl)
    lz = bool(uf & 2)
    check(um == 0x4c504555 and uf in (1, 3) and uo == 0x1000 and us == len(payload) and ud == 0x66f00000 and urs == 0,
          f'UEPL header: magic, flags {uf} ({"crc32, LZMA" if lz else "crc32"}), data_off {uo:#x}, size {us:#x} = the payload, dest {ud:#x}')
    check(ush == hashlib.sha256(payload).digest() and uc == zlib.crc32(payload),
          f'UEPL header: sha256 {ush.hex()[:16]}... and CRC-32 {uc:#010x} are the payload\'s')
    check(blob[uepl + 80:uepl + 0x1000].count(0) == 0x1000 - 80, 'UEPL header block: zeros after the 80-byte header')
    stored_d = pad(ucs, 16)
    data = blob[uepl + 0x1000:uepl + 0x1000 + stored_d]
    check(len(data) == stored_d and data[ucs:].count(0) == stored_d - ucs and ucc == zlib.crc32(data),
          f'the data: {ucs} bytes, padded with zeros to {stored_d}; its CRC-32 {ucc:#010x} (what the loader checks first)')
    if lz:
        import lzma
        props = data[0]
        check(props < 225 and props % 9 + (props // 9) % 5 <= 4 and data[5:13] in (bytes([0xff]) * 8, struct.pack('<Q', us)),
              f'the LZMA header: properties {props:#x} (lc {props % 9}, lp {(props // 9) % 5}, pb {props // 45}), size field taken')
        fat = lzma.decompress(data[:ucs], format=lzma.FORMAT_ALONE)
    else:
        fat = data[:ucs]
    check(fat == payload, f'the FAT {"the stream decodes to" if lz else "in the blob"} is payload.img, byte for byte ({sha(fat)[:16]})')
    check(fat[510:512] == b'\x55\xaa' and fat[82:87] == b'FAT32' and struct.unpack_from('<H', fat, 11)[0] == 512,
          'the FAT starts with a FAT32 boot sector (55 AA, "FAT32", 512-byte sectors)')
    check(len(blob) == uepl + 0x1000 + stored_d and image_size >= len(blob) and image_size % 0x100000 == 0,
          f'the blob ends with the payload data ({len(blob)} bytes); image_size {image_size:#x} covers it')
    exact = struct.unpack_from('<Q', blob, mark[0] + 16)[0] if mark else 0
    check(exact == len(blob), f'reviewer fix: the length slot holds the exact blob length {exact} (the payload\'s bound, not image_size)')
    check(len(blob) <= 0x7c80000 and 0x40000000 + image_size <= 0x47c80000,
          f'LK: the inflated kernel field {len(blob)} B ({len(blob):#x}) fits mb_kernel 0x7c80000 (inflate()\'s output room), '
          f'{0x7c80000 - len(blob)} B to spare; image_size ends at {0x40000000 + image_size:#x} <= the DTB 0x47c80000')
    check(len(blob) <= 43805200, f'v3: the inflated kernel field {len(blob)} B is at most the 43,805,200 B LK inflated on this '
          f'device (stage 1d), {43805200 - len(blob)} B below')
    check(len(img) + 4096 + 1664 + 64 <= 64 << 20, f'the boot image {len(img)} B + vbmeta + footer fit the 64 MiB partition')

    # memory, against the TB375FC build
    load = plat['HAKIOS_LOADER_KERNEL_LOAD']
    dtb, dtb_win = 0x47c80000, 0x400000          # LK's tags_addr; the FD map's "LK DTB" reservation
    stub, stub_len = plat['HAKIOS_LOADER_CHAIN_STUB'], 0x460
    scratch, scratch_max = plat['HAKIOS_LOADER_XNU_BASE'], plat['HAKIOS_LOADER_XNU_SIZE']
    areas = {
        'LK DTB window 0x47c80000 + 4 MiB': (dtb, dtb_win),
        'pstore region': (plat['HAKIOS_RAMOOPS_REGION'], plat['HAKIOS_RAMOOPS_REGION_SIZE']),
        'ramoops console': (plat['HAKIOS_RAMOOPS_CONSOLE'], plat['HAKIOS_RAMOOPS_CONSOLE_SIZE']),
        'ramoops pmsg': (plat['HAKIOS_RAMOOPS_PMSG'], plat['HAKIOS_RAMOOPS_PMSG_SIZE']),
        'marker + nonce record (4 KiB)': (plat['HAKIOS_LOADER_MARKER'], 0x1000),
        'scratch (2 MiB)': (plat['HAKIOS_LOADER_SCRATCH'], 0x200000),
        'XNU log': (plat['HAKIOS_LOADER_PANIC_LOG'], plat['HAKIOS_LOADER_PANIC_LOG_SIZE']),
    }
    check(load == 0x40000000, f'the tb375fc build is linked at {load:#x} (LK enters 0x40000000)')
    check(plat['HAKIOS_RAMOOPS_REGION'] == 0x48090000 and plat['HAKIOS_RAMOOPS_REGION_SIZE'] == 0xe0000,
          'the build knows the whole pstore region 0x48090000..0x48170000')
    pieces = {'the inflated blob (LK)': (load, image_size), 'the FD copy target, fill included': (base, size),
              'the FD source in the blob': (load + res3 + hlen, stored), 'the stub + parameters': (stub, stub_len),
              'the payload data in the blob': (load + uepl + 0x1000, stored_d), 'the payload copy at 0x66f00000': (ud, us)}
    if lz:
        pieces['the LZMA scratch (the board\'s XNU area)'] = (scratch, us)
    for name, (a, n) in pieces.items():
        hits = [k for k, (b, bn) in areas.items() if ranges_meet(a, n, b, bn)]
        check(not hits, f'{name} {a:#x}..{a + n:#x} meets none of the reserved areas{" (meets " + ", ".join(hits) + ")" if hits else ""}')
    check(not ranges_meet(stub, stub_len, load, image_size), 'the stub is clear of the whole image LK loaded')
    check(base >= load and base + size <= load + image_size and base <= load + res3 + hlen,
          'the FD copy stays inside the image LK loaded and runs forward (dst <= src)')
    check(not ranges_meet(base, size, load + res3 + hlen, stored) and not ranges_meet(base + stored, size - stored, load, 0x40000),
          'the FD\'s fill (its target beyond the stored bytes) meets neither its stored bytes nor the loader and its stacks')
    check(not ranges_meet(ud, us, load, image_size) and not ranges_meet(ud, us, stub, stub_len),
          'the payload copy is clear of the whole image LK loaded (FD source and target, payload source) and of the stub')
    check(ud >= 0x66f00000 and ud + us <= 0x66f00000 + 0x4000000,
          f'the payload copy {ud:#x}..{ud + us:#x} lies in LK\'s mb_ramdisk 0x66f00000 + 64 MiB (the FD map\'s "Boot Ramdisk")')
    check(load + uepl + 0x1000 >= base + size, 'the payload data lies above the FD copy target (the FD copy cannot reach it; '
          'it is used first anyway)')
    if lz:
        check(us <= scratch_max and scratch + us <= 0x200000000 and not ranges_meet(scratch, us, load, image_size)
              and not ranges_meet(scratch, us, ud, us) and not ranges_meet(scratch, us, stub, stub_len),
              f'the LZMA scratch {scratch:#x}..{scratch + us:#x}: inside the XNU area ({scratch_max:#x}) and the loader\'s 8 GiB map, '
              'clear of the image, the window and the stub')
'''
t = t[:a] + new + t[b:]
t = t.replace("  PAYLOAD           stage2-out/payload/payload.img (the UniXNU payload FAT)",
              "  PAYLOAD           stage2-out/payload/payload.img (the UniXNU payload FAT)\n\nv3: the FD may be trimmed (\"UEFT\") and the payload an LZMA stream (UEPL flag 2): both are checked\nagainst their inputs (the FD with its fill, the stream decoded), and the inflated size against the 43.8 MB\nthat LK inflated on this device.")
t = t.replace("check(b'UEFI: payload ' in loader and b\"LK's /chosen linux,initrd-start/end \" in loader,",
              "check(b'UEFI: payload ' in loader and b\"LK's /chosen linux,initrd-start/end \" in loader and (not lz or b'UEFI: LZMA ' in loader),")
open(p, 'w').write(t)
print('ok')
