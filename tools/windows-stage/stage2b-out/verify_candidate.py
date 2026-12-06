#!/usr/bin/env python3
"""
Check the exact flash candidate (the whole boot_a partition image) against its inputs, byte for byte.

  verify_candidate.py FULL BOOTIMG STOCK_PARTITION FD LOADER_BIN PLATFORM_H PAYLOAD

  FULL              loader-payload-boot_a-full.bin (64 MiB, what would be written)
  BOOTIMG           loader-payload-boot_a.img (what chainboot.py wrote)
  STOCK_PARTITION   the stock boot_a readback (tools-local/boot_a-stock.bin)
  FD                SILICIUM_UEFI-2b-alpha.fd (stage 2b) or SILICIUM_UEFI-v9.fd (v9: DarwinBoot hand-off fix)

  env EXPECT_FD_SHA256=<hex>: also check that the FD input is exactly that build (v9: the pinned FD hash)
  LOADER_BIN        the loader built for tb375fc (mtkloader-payload.bin)
  PLATFORM_H        build/boards/tb375fc/hakios_platform.h of that build
  PAYLOAD           stage2-out/payload/payload.img (the UniXNU payload FAT)

v3: the FD may be trimmed ("UEFT") and the payload an LZMA stream (UEPL flag 2): both are checked
against their inputs (the FD with its fill, the stream decoded), and the inflated size against the 43.8 MB
that LK inflated on this device.

Stage 2b (copy of stage1d-out/verify_candidate.py, extended): the UEPL container after the FD, its
header against the payload, the inflated size against LK's mb_kernel (0x7c80000: the output room LK's
decompress_kernel gives inflate()), the payload's source and its 0x66f00000 window against everything
else, and the FD's SEC entry-argument HOB.

Checks:
  - the boot v4 header of the candidate, against the stock header
  - the AVBf footer: it points to the stock 1,664-byte AVB0 at its new offset, and those bytes equal the stock's
  - the padding is zeros
  - the inflated kernel field: the loader, the stock Android Image (unpacked from the stock LZ4) and the raw
    FD, each compared with its input
  - the memory ranges against the TB375FC build: where the blob lands, where the FD is copied, the stub,
    the DTB, pstore, the marker and nonce record, the scratch and XNU's log
  - stage 1c (logging FD): the SEC ramoops markers are in the FD; its memory map reserves the whole pstore
    and the marker/nonce page and keeps the 0xfc16f000 framebuffer; the loader's pmsg zone is the log ring
Exit 0 when everything passed. (Stage 1c copy of stage1b-out/verify_candidate.py; FD = SILICIUM_UEFI-log.fd.)
"""
import gzip
import hashlib
import os
import re
import struct
import subprocess
import sys
import zlib

fails = []


def check(ok, what):
    print(('PASS ' if ok else 'FAIL ') + what)
    if not ok:
        fails.append(what)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def pad(n, a):
    return (n + a - 1) // a * a


def v4_header(d):
    magic = d[:8]
    ksize, rsize, osv, hsize = struct.unpack_from('<4I', d, 8)
    reserved = d[24:40]
    hver = struct.unpack_from('<I', d, 40)[0]
    cmdline = d[44:44 + 1536]
    sig = struct.unpack_from('<I', d, 1580)[0]
    return dict(magic=magic, ksize=ksize, rsize=rsize, os_version=osv, header_size=hsize, reserved=reserved,
                version=hver, cmdline=cmdline, sig=sig)


def footer(d):
    f = d[-64:]
    major, minor = struct.unpack_from('>II', f, 4)
    osz, vo, vs = struct.unpack_from('>QQQ', f, 12)
    return dict(magic=f[:4], major=major, minor=minor, orig_size=osz, vb_off=vo, vb_size=vs, reserved=f[36:])


def ranges_meet(a, an, b, bn):
    return a < b + bn and b < a + an


def main():
    full_p, img_p, stock_p, fd_p, loader_p, plat_p, payload_p = sys.argv[1:8]
    full, img, stock = open(full_p, 'rb').read(), open(img_p, 'rb').read(), open(stock_p, 'rb').read()
    fd, loader = open(fd_p, 'rb').read(), open(loader_p, 'rb').read()
    payload = open(payload_p, 'rb').read()
    plat = {m.group(1): int(m.group(2), 0) for m in
            re.finditer(r'#define (HAKIOS_\w+)\s+(0x[0-9a-fA-F]+|\d+)(?:ULL|u)?\b', open(plat_p).read())}
    print(f'== inputs: full {sha(full)}, boot img {sha(img)}, stock {sha(stock)}, FD {sha(fd)}, loader {sha(loader)}')
    if os.environ.get('EXPECT_FD_SHA256'):
        check(sha(fd) == os.environ['EXPECT_FD_SHA256'].lower(), f'v9: the FD input is the pinned build {os.environ["EXPECT_FD_SHA256"][:16]} ({os.path.basename(fd_p)})')

    # the partition
    check(len(full) == len(stock) == 64 << 20, f'the candidate is the whole partition: {len(full)} bytes, as the stock readback')

    # boot v4 header
    h, s = v4_header(full), v4_header(stock)
    check(h['magic'] == b'ANDROID!' and h['version'] == 4 and h['header_size'] == 1584,
          f"boot header: ANDROID!, v{h['version']}, header_size {h['header_size']}")
    check(h['os_version'] == s['os_version'] and h['reserved'] == s['reserved'] and h['cmdline'] == s['cmdline'],
          f"os_version {h['os_version']:#x}, reserved words and cmdline as stock ({s['cmdline'].rstrip(bytes(1))[:60]!r})")
    check(h['rsize'] == s['rsize'], f"ramdisk_size {h['rsize']} as stock")
    check(h['sig'] == 0, f"boot signature size {h['sig']} (stock {s['sig']}): dropped, it signed the stock kernel")
    k_off = 4096
    r_off = k_off + pad(h['ksize'], 4096)
    s_r_off = 4096 + pad(s['ksize'], 4096)
    end = r_off + pad(h['rsize'], 4096) + pad(h['sig'], 4096)
    check(full[r_off:r_off + h['rsize']] == stock[s_r_off:s_r_off + s['rsize']], 'the ramdisk is the stock ramdisk, byte for byte')
    check(full[4096 - 4096:4096] == img[:4096], 'the header page is the boot image\'s')

    # AVB footer
    f, sf = footer(full), footer(stock)
    check(f['magic'] == b'AVBf' and (f['major'], f['minor']) == (sf['major'], sf['minor']),
          f"footer AVBf v{f['major']}.{f['minor']} (stock v{sf['major']}.{sf['minor']})")
    check(f['orig_size'] == len(img) == end, f"footer original size {f['orig_size']} == the boot image {len(img)} == its layout {end}")
    check(full[:len(img)] == img, 'the partition starts with the boot image, byte for byte')
    check(f['vb_off'] % 4096 == 0 and f['vb_off'] >= f['orig_size'] and f['vb_off'] + f['vb_size'] <= len(full) - 64,
          f"vbmeta at {f['vb_off']:#x}: 4 KiB aligned, after the image, before the footer")
    check(f['vb_size'] == sf['vb_size'] == 1664, f"vbmeta size {f['vb_size']} (stock {sf['vb_size']}): 1,664 bytes")
    vb, svb = full[f['vb_off']:f['vb_off'] + f['vb_size']], stock[sf['vb_off']:sf['vb_off'] + sf['vb_size']]
    check(vb[:4] == b'AVB0' and vb == svb, f"the AVB0 blob at {f['vb_off']:#x} is the stock's at {sf['vb_off']:#x}, byte for byte ({sha(vb)[:16]})")
    check(f['reserved'] == sf['reserved'], 'the footer\'s reserved bytes as stock')
    check(full[len(img):f['vb_off']].count(0) == f['vb_off'] - len(img), 'zeros between the image and vbmeta')
    gap = full[f['vb_off'] + f['vb_size']:len(full) - 64]
    check(gap.count(0) == len(gap), 'zeros between vbmeta and the footer')

    # the kernel field
    kf = full[k_off:k_off + h['ksize']]
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    blob = d.decompress(kf) + d.flush()
    check(d.eof and not d.unused_data, f'kernel field: one complete gzip stream of {len(kf)} bytes -> {len(blob)} bytes')
    check(blob[0x38:0x3c] == b'ARM\x64', 'the blob is an arm64 Image (its header: the loader\'s)')
    image_size, res2, res3 = struct.unpack_from('<Q', blob, 0x10)[0], *struct.unpack_from('<QQ', blob, 0x28)
    masked = bytearray(blob[:len(loader)])
    masked[0x10:0x18] = loader[0x10:0x18]
    masked[0x20:0x38] = loader[0x20:0x38]
    mark = [i for i in range(0, len(loader) - 23, 16) if loader[i:i + 16] == b'HAKIOS:UEPL-END\0']
    if len(mark) == 1:
        masked[mark[0] + 16:mark[0] + 24] = loader[mark[0] + 16:mark[0] + 24]
    check(len(mark) == 1 and loader[mark[0] + 16:mark[0] + 24] == bytes(8),
          f'the loader has one empty "HAKIOS:UEPL-END" length slot (at {mark[0] if mark else 0:#x})')
    check(bytes(masked) == loader, f'the loader ({len(loader)} bytes) is mtkloader-payload.bin, but for image_size, the UEPL word, '
          'res2/res3 and the length slot')
    check(blob[len(loader):0x40000].count(0) == 0x40000 - len(loader), 'zeros up to CHAIN_OFFSET 0x40000')
    sk = stock[4096:4096 + s['ksize']]
    simage = subprocess.run(['lz4', '-dc'], input=sk, capture_output=True, check=True).stdout if sk[:4] == b'\x02\x21\x4c\x18' \
        else gzip.decompress(sk) if sk[:2] == b'\x1f\x8b' else sk
    check(res2 == len(simage) and blob[0x40000:0x40000 + len(simage)] == simage,
          f'the Android Image at 0x40000 is the stock kernel ({len(simage)} bytes, {sha(simage)[:16]}), byte for byte')
    # v3: the FD trimmed ("UEFT": the bytes up to its 0xff fill), or whole ("UEFD")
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
    check(raw == fd, f'the FD in the blob, with its fill, is {os.path.basename(fd_p)}, byte for byte ({sha(raw)[:16]})')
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
    # v28: the limit is the largest inflate LK has done on this device, 54,231,360 B (XNU image b5d3a86b, 2026-11-28: kernel_sz=0x0126a70c,
    # decompress_kernel 968 ms; notes/reviewer-review-2b-v3/stage2b-report.md table "inflated sizes LK has accepted"), no longer stage 1d's
    # 43,805,200 B. The PanVK ICD in the v28 kernel makes the field 47.4 MB. (Before v28: verify_candidate.py.pre-v28.)
    check(len(blob) <= 54231360, f'v3: the inflated kernel field {len(blob)} B is at most the 54,231,360 B LK inflated on this '
          f'device (XNU image b5d3a86b; stage 1d: 43,805,200 B), {54231360 - len(blob)} B below')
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
    nonce_pa = plat['HAKIOS_LOADER_MARKER'] + 0x800
    check(nonce_pa + 3 * 64 <= plat['HAKIOS_LOADER_MARKER'] + 0x1000 and not ranges_meet(nonce_pa, 192, *areas['pstore region']),
          f'the nonce record {nonce_pa:#x}..{nonce_pa + 192:#x}: in the marker\'s 4 KiB, outside pstore')

    # stage 1c: the FD is the ramoops-logging variant (its SEC image is uncompressed in FVMAIN_COMPACT)
    check(b'[HAKIOS-UEFI] SEC: _ModuleEntryPoint reached' in raw and b'[HAKIOS-UEFI] boot #' in raw,
          'stage 1c: the FD carries the SEC ramoops markers (first-instruction marker, boot banner)')
    desc = lambda a, n: struct.pack('<QQ', a, n)
    check(raw.count(desc(0x48090000, 0xE0000)) == 1,
          'stage 1c: the FD memory map has the whole pstore 0x48090000..0x48170000 as one descriptor')
    check(raw.count(desc(0x4B000000, 0x1000)) == 1 and nonce_pa == 0x4B000800 and plat['HAKIOS_LOADER_MARKER'] == 0x4B000000,
          'stage 1c: the FD memory map reserves the loader marker + nonce page 0x4b000000..0x4b001000 (the build\'s marker)')
    check(raw.count(desc(0xFC16F000, 0x3E90000)) == 1, 'stage 1c: the FD keeps the 0xfc16f000 "Display Reserved" framebuffer')
    pmsg_pa, pmsg_n = plat['HAKIOS_RAMOOPS_PMSG'], plat['HAKIOS_RAMOOPS_PMSG_SIZE']
    check((pmsg_pa, pmsg_n) == (0x480F0000, 0x80000),
          f'stage 1c: the loader\'s pmsg zone {pmsg_pa:#x}+{pmsg_n:#x} is the FD log ring 0x480f0000+0x80000')

    # stage 1d: every reset is PSCI SYSTEM_RESET; menu/display logging. SEC is plain in the FD; the DXE
    # modules are in the LZMA GUIDed section (EE4E5898-3914-4259-9D6E-DC7BD79403CF) and are unpacked here.
    import lzma
    check(b'[HAKIOS-UEFI] reset: CpuDeadLoop' in raw,
          'stage 1d: SEC\'s CpuDeadLoop logs a reset line and resets (BaseLib patch present in SEC)')
    check(b'[HAKIOS-UEFI] display: ' in raw, 'stage 1d: SEC logs the OVL0/OVL1 layer registers')
    alpha = b'switching per-pixel alpha off' in raw
    print(f'INFO  display variant: {"-alpha (per-pixel alpha switched off in SEC)" if alpha else "log only (overlay left unchanged)"}')
    guid = bytes.fromhex('98584eee14395942' '9d6edc7bd79403cf')
    at = raw.find(guid + b'\x18\x00\x01\x00')   # the section header (DataOffset 0x18, PROCESSING_REQUIRED), not
                                                 # SEC's copy of the GUID inside LzmaCustomDecompressLib
    fvmain = b''
    if at > 0:
        try:
            fvmain = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(raw[at + 20:])
        except lzma.LZMAError:
            fvmain = b''
    fvh = fvmain.find(b'_FVH')   # after the FV_IMAGE section header that wraps FVMAIN
    check(len(fvmain) > 0x100000 and 0 <= fvh - 0x28 < 0x20, f'stage 1d: FVMAIN unpacked from the FD ({len(fvmain)} bytes, _FVH at {fvh:#x})')
    check(fvmain.count(b'[HAKIOS-UEFI] reset: ') >= 1 and b'mapped to reset, never SYSTEM_OFF' in fvmain,
          'stage 1d: the DXE reset library (Tb375fcPsciResetSystemLib) is in FVMAIN')
    check(b'Warm reboot not supported by platform' not in fvmain,
          'stage 1d: ArmPsciResetSystemLib (Shutdown = SYSTEM_OFF, Warm = SYSTEM_RESET2) is not linked anywhere')
    check(fvmain.count(b'[HAKIOS-UEFI] reset: CpuDeadLoop') >= 10,
          f'stage 1d: CpuDeadLoop -> reset in the DXE modules too ({fvmain.count(b"[HAKIOS-UEFI] reset: CpuDeadLoop")} copies)')
    check(b'ui: GOP mode %u of %u' in fvmain and b'menu: entry %u id' in fvmain and b'BDS: no bootable option' in fvmain,
          'stage 1d: UniXNU logs the GOP mode/framebuffer and the menu entries; BDS logs its fallback')

    # stage 2b: the FD hands its entry x0 to UniXNURamDiskDxe; its map keeps the payload window Reserved
    hob = bytes.fromhex('e682eeda9080724ebfb978c13cd4e359')   # DAEE82E6-8090-4E72-BFB9-78C13CD4E359, as stored
    check(b'kept in the entry-argument HOB' in raw and raw.count(hob) >= 1,
          'stage 2b: SEC builds the entry-argument HOB (its log line and GUID in SEC)')
    check(fvmain.count(hob) >= 1 and b'UNIXNURAMDISK: initrd block device' in fvmain,
          'stage 2b: UniXNURamDiskDxe (which reads that HOB) is in FVMAIN')
    check(raw.count(desc(0x66F00000, 0x4000000)) == 1, 'stage 2b: the FD memory map has "Boot Ramdisk" 0x66f00000 + 64 MiB')
    check(b'UEFI: payload ' in loader and b"LK's /chosen linux,initrd-start/end " in loader and (not lz or b'UEFI: LZMA ' in loader),
          'stage 2b: the loader carries the payload path (its log lines)')
    check(b'UEFI: exception, vector ' in loader and b'a reset instead (PSCI SYSTEM_RESET); the nonce is recorded' in loader,
          'v4: the loader carries the UEFI path\'s exception report (uefi_fault: every exception there resets)')

    print(f'== {"ALL PASSED" if not fails else str(len(fails)) + " FAILED"}')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
