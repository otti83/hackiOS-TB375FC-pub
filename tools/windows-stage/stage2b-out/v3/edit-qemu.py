import sys
p = '/mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/qemu-chain-test.sh'
t = open(p).read()


def sub(o, n, path=None):
    global t
    assert t.count(o) == 1, o[:120]
    t = t.replace(o, n)


sub('''uefi-payload|uefi-payload-android|uefi-payload-postfail) UEFI=(--uefi "$FD" --uefi-payload "$PAYLOAD_IMG") ;;''',
    '''uefi-payload|uefi-payload-android|uefi-payload-postfail) UEFI=(--uefi "$FD" --uefi-payload "$PAYLOAD_IMG")
	# v3: UEFI_CODEC=lzma (the payload as an LZMA stream, decoded by the loader), UEFI_TRIM=1 (the FD without its fill)
	[ -n "${UEFI_CODEC:-}" ] && UEFI+=(--uefi-payload-codec "$UEFI_CODEC")
	[ "${UEFI_TRIM:-0}" = 1 ] && UEFI+=(--uefi-trim) ;;''')
sub('''	CASES=${UEFI_CASES:-good noflag noinitrd badmagic badcrc}''',
    '''	CASES=${UEFI_CASES:-good noflag noinitrd badmagic badcrc$([ "${UEFI_CODEC:-}" = lzma ] && echo ' badlzma')}''')
sub('''c = bytearray(b); c[off + 0x1000 + 0x123457] ^= 0x01; open(sys.argv[1] + '-badcrc', 'wb').write(c)''',
    '''c = bytearray(b); c[off + 0x1000 + 0x123457] ^= 0x01; open(sys.argv[1] + '-badcrc', 'wb').write(c)
# an LZMA stream damaged but with its CRC made to match (ccrc32 recomputed): only the decode can tell
flags, csize = struct.unpack_from('<I', b, off + 4)[0], struct.unpack_from('<Q', b, off + 64)[0]
if flags & 2:
    import zlib
    z = bytearray(b); z[off + 0x1000 + 0x100003] ^= 0x5a
    stored = (csize + 15) & ~15
    struct.pack_into('<I', z, off + 72, zlib.crc32(z[off + 0x1000:off + 0x1000 + stored]) & 0xffffffff)
    open(sys.argv[1] + '-badlzma', 'wb').write(z)
    print(f'== LZMA stream of {csize} bytes; -badlzma: one byte of it changed, its CRC-32 recomputed')''')
sub('''		badcrc) BLOB=$W/blob-badcrc; CHECK=(--expect android --reason "(a damaged image): Android" --intact "$W/lkrd.bin") ;;''',
    '''		badcrc) BLOB=$W/blob-badcrc; CHECK=(--expect android --reason "(a damaged image): Android" --intact "$W/lkrd.bin") ;;
		badlzma) BLOB=$W/blob-badlzma; CHECK=(--expect android --reason "the RAM-disk window untouched): Android" --intact "$W/lkrd.bin") ;;''')
open(p, 'w').write(t)

p = '/mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/qemu-uefi-check.py'
t = open(p).read()
sub('''        check(p[0] == ENTRY and p[2] == len(fd), 'the block copies the whole FD to 0x40000000')
        check(rsp.mem(p[1], len(fd)) == fd, f'the FD in the image (at {p[1]:#x}) is SILICIUM_UEFI.fd byte for byte')''',
    '''        check(p[0] == ENTRY and 0 < p[2] <= len(fd), f'the block copies {p[2]:#x} bytes of the FD to 0x40000000'
              + (f' (trimmed: the loader filled the other {len(fd) - p[2]:#x})' if p[2] < len(fd) else ''))
        check(rsp.mem(p[1], p[2]) == fd[:p[2]], f'the FD in the image (at {p[1]:#x}) is SILICIUM_UEFI.fd byte for byte')
        if p[2] < len(fd):
            check(rsp.mem(ENTRY + p[2], len(fd) - p[2]) == fd[p[2]:],
                  f'the trimmed FD\\'s tail is filled in at 0x40000000 + {p[2]:#x} before the stub runs')''')
open(p, 'w').write(t)
print('ok')
