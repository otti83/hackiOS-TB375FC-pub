#!/usr/bin/env python3
"""Stage 0 independent offline check of boot.img (does not reuse UniXNU code).

usage: verify_stage0.py boot.img SILICIUM_UEFI.fd tb375fc.dtb shim.bin
Prints a JSON report; exit status 1 if any check fails.
"""
import gzip
import hashlib
import json
import struct
import sys
import zlib

LIMIT = 0xFAC000          # stock boot_a vbmeta/AVB footer offset (BOOTLOOP_ANALYSIS.md)
FD_BASE = 0x40000000
FD_SIZE = 0x00800000
LK_KERNEL = 0x40000000
LK_DTB = 0x47C80000

img_path, fd_path, dtb_path, shim_path = sys.argv[1:5]
img = open(img_path, 'rb').read()
fd = open(fd_path, 'rb').read()
dtb = open(dtb_path, 'rb').read()
shim_ref = open(shim_path, 'rb').read()
sha = lambda b: hashlib.sha256(b).hexdigest()
checks = []
def check(name, ok, detail=''):
    checks.append({'check': name, 'ok': bool(ok), 'detail': detail})

# ---- Android boot image header v3/v4 (bootimg.h) ----
check('magic ANDROID!', img[:8] == b'ANDROID!')
kernel_size, ramdisk_size, os_version, header_size = struct.unpack_from('<4I', img, 8)
header_version, = struct.unpack_from('<I', img, 40)
cmdline = img[44:44 + 1536].rstrip(b'\0')
signature_size, = struct.unpack_from('<I', img, 44 + 1536) if header_version >= 4 else (None,)
PAGE = 4096  # fixed for v3/v4
check('header_version == 4', header_version == 4, header_version)
check('header_size == 1584', header_size == 1584, header_size)
check('ramdisk_size == 0', ramdisk_size == 0, ramdisk_size)
check('cmdline empty', cmdline == b'', cmdline.decode(errors='replace'))
# Mu-Silicium/AOSP mkbootimg v4 always reserves a 4096-byte boot_signature area (zero-filled).
# The stock boot_a and our earlier fbdiag image have 0 here; liimagination's device-tested
# 618,496-byte image = 4096 + 610,304 + 4096 had it too. Checked, and reported, not hidden.
check('boot signature_size is 0 or a zero-filled 4096 block', signature_size in (0, 4096), signature_size)
check('header padding zero', img[header_size:PAGE] == b'\0' * (PAGE - header_size))
kstart = PAGE
kernel = img[kstart:kstart + kernel_size]
kend_padded = kstart + -(-kernel_size // PAGE) * PAGE
sig_padded = -(-signature_size // PAGE) * PAGE
check('image length == header page + padded kernel + padded signature (page 4096)', len(img) == kend_padded + sig_padded,
      f'{len(img)} vs {kend_padded}+{sig_padded}')
check('kernel padding zero', img[kstart + kernel_size:kend_padded] == b'\0' * (kend_padded - kstart - kernel_size))
check('boot signature area all zero', img[kend_padded:] == b'\0' * (len(img) - kend_padded), f'{len(img) - kend_padded} bytes')
check('total image size < 0xfac000', len(img) < LIMIT, f'{len(img)} bytes = {len(img):#x}, limit {LIMIT:#x}, margin {LIMIT - len(img)}')

# ---- kernel field = gzip(shim + FD) + DTB ----
d = zlib.decompressobj(16 + zlib.MAX_WBITS)
inner = d.decompress(kernel)
tail = d.unused_data
check('kernel field starts with gzip magic', kernel[:2] == b'\x1f\x8b')
check('gzip stream complete', d.eof)
check('bytes after gzip stream == tb375fc.dtb', tail == dtb, f'tail {len(tail)} bytes, dtb {len(dtb)} bytes')
check('appended DTB magic/size', dtb[:4] == b'\xd0\x0d\xfe\xed' and struct.unpack_from('>I', dtb, 4)[0] == len(dtb))
gz_len = len(kernel) - len(tail)
check('gzip ISIZE == len(shim+FD)', struct.unpack_from('<I', kernel, gz_len - 4)[0] == len(inner) & 0xffffffff)

shim_len = len(shim_ref)
shim = inner[:shim_len]
payload = inner[shim_len:]
check('shim bytes == freshly compiled BootShim', shim == shim_ref, f'{shim_len} bytes')
check('FD size == 0x800000', len(fd) == FD_SIZE, len(fd))
check('payload after shim == SILICIUM_UEFI.fd', payload == fd, f'payload {len(payload)} bytes')
text_offset, image_size, flags = struct.unpack_from('<QQQ', shim, 8)
check('shim[8:16] load address == 0x40000000', text_offset == FD_BASE, hex(text_offset))
check('shim[16:24] image size == FD_SIZE + len(shim)', image_size == FD_SIZE + shim_len, f'{image_size:#x} == {FD_SIZE:#x}+{shim_len:#x}')
check('shim[56:60] == "ARM\\x64"', shim[56:60] == b'ARM\x64', shim[56:60].hex())
check('shim[24:32] flags == 0', flags == 0, flags)
code0, code1 = struct.unpack_from('<II', shim, 0)
check('shim code0 is ADR x1 (op 0x10, Rd=1)', (code0 & 0x9f00001f) == 0x10000001, hex(code0))
check('shim code1 is B (op 0b000101)', (code1 >> 26) == 0b000101, hex(code1))
# ADR x1, _Payload -> immediate must equal len(shim)
immlo = (code0 >> 29) & 3; immhi = (code0 >> 5) & 0x7ffff
check('ADR x1 target == _Payload == len(shim)', ((immhi << 2) | immlo) == shim_len, (immhi << 2) | immlo)

# ---- memory-window sanity against LK's fixed addresses ----
stage_addr = FD_BASE + FD_SIZE + 0x70000
decomp_end = LK_KERNEL + len(inner)
check('decompressed shim+FD ends below LK DTB 0x47c80000', decomp_end < LK_DTB, hex(decomp_end))
check('shim staging area above decompressed image', stage_addr >= decomp_end, f'{stage_addr:#x} >= {decomp_end:#x}')

# ---- FD internals: FV header at offset 0? (Mu-Silicium FD = FVMAIN_COMPACT at 0) ----
fv_sig = fd[0x28:0x2c]
check('FD offset 0 is a firmware volume (_FVH)', fv_sig == b'_FVH', fv_sig)
fv_len, = struct.unpack_from('<Q', fd, 0x20)
check('FV length == FD size', fv_len == FD_SIZE, hex(fv_len))
used = len(fd.rstrip(b'\xff'))

report = {
    'boot_img': {'bytes': len(img), 'hex': hex(len(img)), 'sha256': sha(img), 'header_version': header_version,
                 'header_size': header_size, 'page_size': PAGE, 'kernel_size': kernel_size, 'ramdisk_size': ramdisk_size,
                 'os_version': hex(os_version), 'signature_size': signature_size,
                 'limit_0xfac000_margin': LIMIT - len(img)},
    'kernel_field': {'gzip_bytes': gz_len, 'inflated_bytes': len(inner), 'inflated_sha256': sha(inner),
                     'dtb_bytes': len(tail)},
    'shim': {'bytes': shim_len, 'sha256': sha(shim), 'text_offset': hex(text_offset), 'image_size': hex(image_size),
             'magic': shim[56:60].decode('latin1')},
    'fd': {'bytes': len(fd), 'sha256': sha(fd), 'bytes_before_trailing_0xff': used},
    'dtb': {'bytes': len(dtb), 'sha256': sha(dtb)},
    'checks': checks,
    'all_ok': all(c['ok'] for c in checks),
}
print(json.dumps(report, indent=2, default=str))
sys.exit(0 if report['all_ok'] else 1)
