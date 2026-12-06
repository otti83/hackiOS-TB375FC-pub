p = '/home/<user>/hakios/xnu-kernel-mtk-helio/tests/chainboot_test.py'
t = open(p).read()


def sub(o, n):
    global t
    assert t.count(o) == 1, o[:120]
    t = t.replace(o, n)


sub('''        self.assertEqual(blob[off + 64:off + 0x1000], b'\\0' * (0x1000 - 64))''',
    '''        csize, ccrc, reserved = struct.unpack_from('<QII', blob, off + 64)
        self.assertEqual((csize, ccrc, reserved), (len(fat), zlib.crc32(fat), 0), 'stored as is: csize, ccrc32 = the FAT\\'s')
        self.assertEqual(blob[off + 80:off + 0x1000], b'\\0' * (0x1000 - 80))''')
sub('''    def test_unknown_versions_and_bad_lz4_are_refused(self):''', '''    def test_uefi_payload_lzma_and_trimmed_fd(self):
        """v3: --uefi-trim ("UEFT": the FD without its fill) and --uefi-payload-codec lzma (flag 2, an lzma_alone stream)."""
        import lzma
        image = arm64_image(0x9000, 0x20000, 0x39)
        fd = bytearray(self.fake_fd(0x8000))
        fd[0x1235:] = b'\\xff' * (len(fd) - 0x1235)        # an FV's free space
        fat = self.fake_fat(0x40000)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'fat.img').write_bytes(fat)
            r, out, prog = self.run_chain(boot_v4(gzip.compress(image), b''), uefi=bytes(fd),
                                          extra=['--uefi-trim', '--uefi-payload', str(Path(tmp) / 'fat.img'),
                                                 '--uefi-payload-codec', 'lzma'])
        self.assertEqual(r.returncode, 0, r.stderr)
        blob = gzip.decompress(out[4096:4096 + struct.unpack_from('<I', out, 8)[0]])
        res3 = struct.unpack_from('<Q', blob, 0x30)[0]
        magic, stored, base, full, fill, rsv = struct.unpack_from('<IIQIIQ', blob, res3)
        self.assertEqual((magic, stored, base, full, fill, rsv), (0x54464555, 0x1240, 0x40000000, len(fd), 0xff, 0))
        self.assertEqual(blob[res3 + 32:res3 + 32 + stored], bytes(fd[:stored]))
        off = struct.unpack_from('<Q', blob, 0x20)[0]
        self.assertEqual(off, (res3 + 32 + stored + 0xfff) & ~0xfff)
        magic, flags, size, dest, sha, crc, data_off, csize, ccrc, rsv = struct.unpack_from('<IIQQ32sIIQII', blob, off)
        self.assertEqual((magic, flags, size, dest, crc, data_off, rsv), (0x4c504555, 3, len(fat), 0x66f00000, zlib.crc32(fat), 0x1000, 0))
        stream = blob[off + 0x1000:off + 0x1000 + csize]
        self.assertEqual(lzma.decompress(stream, format=lzma.FORMAT_ALONE), fat)
        self.assertEqual(stream[0], 0x5d, 'lc 3, lp 0, pb 2')
        padded = blob[off + 0x1000:]
        self.assertEqual(len(padded), (csize + 15) & ~15, 'the stream ends the blob, in 16s')
        self.assertEqual(padded[csize:], bytes(len(padded) - csize))
        self.assertEqual(ccrc, zlib.crc32(padded))
        self.assertEqual(struct.unpack_from('<Q', blob, 0x210)[0], len(blob), 'the exact length')
        self.assertLess(len(blob), len(fat), 'LK inflates less than the FAT alone')

    def test_uefi_payload_unknown_codec_is_refused(self):
        image = arm64_image(0x9000, 0x20000, 0x3a)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'fat.img').write_bytes(self.fake_fat())
            r, _, _ = self.run_chain(boot_v4(gzip.compress(image), b''), uefi=self.fake_fd(),
                                     extra=['--uefi-payload', str(Path(tmp) / 'fat.img'), '--uefi-payload-codec', 'zstd'])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('none or lzma', r.stderr)

    def test_unknown_versions_and_bad_lz4_are_refused(self):''')
open(p, 'w').write(t)
print('ok')
