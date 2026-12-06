#!/usr/bin/env python3
"""
Give a boot image the AVB footer of the partition it replaces, as Magisk does when it patches one.

  avbfooter.py <stock-partition.img> <new-boot.img> <out-partition.img>

<stock-partition.img> is a readback of the whole partition (boot_a: 64 MiB) whose last 64 bytes are an AVB
footer ("AVBf"): it says where the vbmeta blob is (right after the stock image) and how long the image was.
The output is a whole-partition image: the new boot image, the stock vbmeta blob moved to just after it
(4 KiB aligned), zeros, and a footer that says so. The vbmeta blob is unchanged, so its signature is still
good; the hash it holds no longer matches the image, which an unlocked bootloader (orange state) accepts.

Why: the TB375FC's LK did not boot a boot_a without its footer (written whole by mtkclient), and a new image
longer than the stock one (16 MB there) overwrites the vbmeta blob even when fastboot writes only its length.
"""
import struct
import sys

FOOTER = 64
ALIGN = 4096


def main():
    stock_path, new_path, out_path = sys.argv[1:4]
    stock = open(stock_path, 'rb').read()
    new = open(new_path, 'rb').read()
    size = len(stock)
    foot = stock[-FOOTER:]
    if foot[:4] != b'AVBf':
        raise SystemExit(f'{stock_path}: no AVB footer at its end (give the whole partition)')
    major, minor = struct.unpack_from('>II', foot, 4)
    orig_size, vb_off, vb_size = struct.unpack_from('>QQQ', foot, 12)
    vbmeta = stock[vb_off:vb_off + vb_size]
    if vbmeta[:4] != b'AVB0':
        raise SystemExit(f'{stock_path}: no vbmeta blob at {vb_off:#x}')
    new_vb_off = (len(new) + ALIGN - 1) // ALIGN * ALIGN
    if new_vb_off + vb_size > size - FOOTER:
        raise SystemExit(f'{new_path}: {len(new)} bytes leave no room for vbmeta and footer in {size}')
    out = bytearray(size)
    out[:len(new)] = new
    out[new_vb_off:new_vb_off + vb_size] = vbmeta
    footer = bytearray(foot)
    struct.pack_into('>QQQ', footer, 12, len(new), new_vb_off, vb_size)
    out[-FOOTER:] = footer
    open(out_path, 'wb').write(out)
    print(f'{out_path}: {size} bytes: image {len(new)}, vbmeta {vb_size} at {new_vb_off:#x} '
          f'(stock: image {orig_size}, vbmeta at {vb_off:#x}), footer v{major}.{minor}')


if __name__ == '__main__':
    main()
