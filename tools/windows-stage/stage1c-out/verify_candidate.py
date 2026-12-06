#!/usr/bin/env python3
"""
Check the exact flash candidate (the whole boot_a partition image) against its inputs, byte for byte.

  verify_candidate.py FULL BOOTIMG STOCK_PARTITION FD LOADER_BIN PLATFORM_H

  FULL              loader-uefi-boot_a-full.bin (64 MiB, what would be written)
  BOOTIMG           loader-uefi-boot_a.img (what chainboot.py wrote)
  STOCK_PARTITION   the stock boot_a readback (tools-local/boot_a-stock.bin)
  FD                SILICIUM_UEFI.fd
  LOADER_BIN        the loader built for tb375fc (mtkloader-uefi.bin)
  PLATFORM_H        build/boards/tb375fc/hakios_platform.h of that build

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
    full_p, img_p, stock_p, fd_p, loader_p, plat_p = sys.argv[1:7]
    full, img, stock = open(full_p, 'rb').read(), open(img_p, 'rb').read(), open(stock_p, 'rb').read()
    fd, loader = open(fd_p, 'rb').read(), open(loader_p, 'rb').read()
    plat = {m.group(1): int(m.group(2), 0) for m in
            re.finditer(r'#define (HAKIOS_\w+)\s+(0x[0-9a-fA-F]+|\d+)(?:ULL|u)?\b', open(plat_p).read())}
    print(f'== inputs: full {sha(full)}, boot img {sha(img)}, stock {sha(stock)}, FD {sha(fd)}, loader {sha(loader)}')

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
    masked[0x28:0x38] = loader[0x28:0x38]
    check(bytes(masked) == loader, f'the loader ({len(loader)} bytes) is mtkloader-uefi.bin, but for image_size/res2/res3')
    check(blob[len(loader):0x40000].count(0) == 0x40000 - len(loader), 'zeros up to CHAIN_OFFSET 0x40000')
    sk = stock[4096:4096 + s['ksize']]
    simage = subprocess.run(['lz4', '-dc'], input=sk, capture_output=True, check=True).stdout if sk[:4] == b'\x02\x21\x4c\x18' \
        else gzip.decompress(sk) if sk[:2] == b'\x1f\x8b' else sk
    check(res2 == len(simage) and blob[0x40000:0x40000 + len(simage)] == simage,
          f'the Android Image at 0x40000 is the stock kernel ({len(simage)} bytes, {sha(simage)[:16]}), byte for byte')
    magic, size, base = struct.unpack_from('<IIQ', blob, res3)
    raw = blob[res3 + 16:res3 + 16 + size]
    check(res3 == pad(0x40000 + len(simage), 16) and magic == 0x44464555 and size == len(fd) and base == 0x40000000,
          f'"UEFD" at res3 {res3:#x}: size {size:#x}, base {base:#x}')
    check(raw == fd, f'the raw FD in the blob is SILICIUM_UEFI.fd, byte for byte ({sha(raw)[:16]})')
    check(len(blob) == res3 + 16 + size and image_size >= len(blob) and image_size % 0x100000 == 0,
          f'the blob ends with the FD; image_size {image_size:#x} covers it')

    # memory, against the TB375FC build
    load = plat['HAKIOS_LOADER_KERNEL_LOAD']
    dtb, dtb_win = 0x47c80000, 0x400000          # LK's tags_addr; the FD map's "LK DTB" reservation
    stub, stub_len = plat['HAKIOS_LOADER_CHAIN_STUB'], 0x460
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
    pieces = {'the inflated blob (LK)': (load, image_size), 'the FD copy target': (base, size),
              'the FD source in the blob': (load + res3 + 16, size), 'the stub + parameters': (stub, stub_len)}
    for name, (a, n) in pieces.items():
        hits = [k for k, (b, bn) in areas.items() if ranges_meet(a, n, b, bn)]
        check(not hits, f'{name} {a:#x}..{a + n:#x} meets none of the reserved areas{" (meets " + ", ".join(hits) + ")" if hits else ""}')
    check(not ranges_meet(stub, stub_len, load, image_size), 'the stub is clear of the whole image LK loaded')
    check(base >= load and base + size <= load + image_size and base <= load + res3 + 16,
          'the FD copy stays inside the image LK loaded and runs forward (dst <= src)')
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

    print(f'== {"ALL PASSED" if not fails else str(len(fails)) + " FAILED"}')
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
