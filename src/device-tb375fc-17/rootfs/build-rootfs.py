#!/usr/bin/env python3
"""HakiOS stage 2: build the mockfs RAM-disk root and its trust cache, on Linux, without Apple tools.

  build-rootfs.py OUT_DIR

1. Assembles hakios-init.S with the UniXNU Linux cross clang and links a static arm64 iOS 17
   Mach-O with cctools-port ld64 (-static -e _start).
2. Signs it ad hoc in Python: one CodeDirectory (version 0x20400, SHA-256, 4 KiB pages, identifier
   org.hakios.init, exec segment = __TEXT, main binary) plus an empty requirements blob, appended
   in __LINKEDIT behind a new LC_CODE_SIGNATURE. No Apple codesign is needed.
3. Writes root.img: the signed Mach-O, padded to 16 KiB. XNU's mockfs (CONFIG_XNU_SOURCE_MOCKFS)
   mounts md0 as "/" and serves this image as /sbin/launchd (legacy single-Mach-O layout).
4. Writes trustcache.bundle: a UniXNU bundle (count 1, offset 8) with one trust cache v2 module
   holding the init's CDHash (hash type 2), for "unixnu build payload --owner-trust-cache".
Everything here is HakiOS code; no Apple userspace bytes are used.
"""
import hashlib
import json
import os
import struct
import subprocess
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLCHAIN = Path(os.environ.get('UNIXNU_TOOLCHAIN', '/opt/unixnu-linux'))
CLANG = TOOLCHAIN / 'llvm/bin/clang'
LD = TOOLCHAIN / 'CommandLineTools/usr/bin/ld'
VTOOL = TOOLCHAIN / 'CommandLineTools/usr/bin/vtool'
IDENTIFIER = b'org.hakios.init'
PAGE = 4096

LC_SEGMENT_64, LC_CODE_SIGNATURE = 0x19, 0x1d
CSMAGIC_CODEDIRECTORY, CSMAGIC_REQUIREMENTS, CSMAGIC_EMBEDDED_SIGNATURE = 0xfade0c02, 0xfade0c01, 0xfade0cc0
CS_ADHOC, CS_HASHTYPE_SHA256, CS_EXECSEG_MAIN_BINARY = 0x2, 2, 0x1


def run(command):
    print('+ ' + ' '.join(str(c) for c in command), flush=True)
    subprocess.run([str(c) for c in command], check=True)


def segments(data):
    ncmds, sizeofcmds = struct.unpack_from('<II', data, 16)
    offset, result = 32, []
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<II', data, offset)
        result.append((cmd, offset, size))
        offset += size
    return result, 32 + sizeofcmds


def sign(path):
    data = bytearray(path.read_bytes())
    magic, cputype = struct.unpack_from('<II', data, 0)
    if magic != 0xfeedfacf or cputype != 0x0100000c:
        raise SystemExit(f'{path}: not an arm64 Mach-O')
    commands, end_of_commands = segments(data)
    if any(cmd == LC_CODE_SIGNATURE for cmd, _, _ in commands):
        raise SystemExit(f'{path}: already signed (link with -no_adhoc_codesign)')
    text = linkedit = None
    first_section = len(data)
    for cmd, offset, _ in commands:
        if cmd != LC_SEGMENT_64:
            continue
        name = data[offset + 8:offset + 24].rstrip(b'\0')
        if name == b'__TEXT':
            text = offset
        if name == b'__LINKEDIT':
            linkedit = offset
        nsects = struct.unpack_from('<I', data, offset + 64)[0]
        for index in range(nsects):
            section = offset + 72 + index * 80
            file_offset = struct.unpack_from('<I', data, section + 48)[0]
            if file_offset:
                first_section = min(first_section, file_offset)
    if text is None or linkedit is None:
        raise SystemExit(f'{path}: needs __TEXT and __LINKEDIT')
    if first_section - end_of_commands < 16:
        raise SystemExit(f'{path}: no header room for LC_CODE_SIGNATURE (link with -headerpad)')
    # The signature goes at the end of __LINKEDIT, 16-byte aligned.
    code_limit = (len(data) + 15) & ~15
    data.extend(bytes(code_limit - len(data)))
    n_code = (code_limit + PAGE - 1) // PAGE
    requirements = struct.pack('>III', CSMAGIC_REQUIREMENTS, 12, 0)
    ident_offset = 88
    hash_offset = ident_offset + len(IDENTIFIER) + 1 + 2 * 32
    cd_length = hash_offset + n_code * 32
    superblob_header = 12 + 2 * 8
    total = superblob_header + cd_length + len(requirements)
    # New load command and __LINKEDIT extent, then hash the pages (the header is inside page 0).
    ncmds, sizeofcmds = struct.unpack_from('<II', data, 16)
    struct.pack_into('<IIII', data, end_of_commands, LC_CODE_SIGNATURE, 16, code_limit, total)
    struct.pack_into('<II', data, 16, ncmds + 1, sizeofcmds + 16)
    le_vmaddr, le_vmsize, le_fileoff, le_filesize = struct.unpack_from('<QQQQ', data, linkedit + 24)
    le_filesize = code_limit + total - le_fileoff
    le_vmsize = (le_filesize + 0x3fff) & ~0x3fff
    struct.pack_into('<QQQQ', data, linkedit + 24, le_vmaddr, le_vmsize, le_fileoff, le_filesize)
    text_fileoff, text_filesize = struct.unpack_from('<QQ', data, text + 40)
    code_hashes = b''.join(hashlib.sha256(bytes(data[at:min(at + PAGE, code_limit)])).digest()
                           for at in range(0, code_limit, PAGE))
    special = hashlib.sha256(requirements).digest() + bytes(32)   # slot -2 requirements, slot -1 Info.plist (none)
    # magic length version flags hashOffset identOffset nSpecialSlots nCodeSlots codeLimit | hashSize hashType
    # platform pageSize | spare2 scatterOffset teamOffset spare3 | codeLimit64 execSegBase execSegLimit execSegFlags
    header = struct.pack('>9I4B4I4Q', CSMAGIC_CODEDIRECTORY, cd_length, 0x20400, CS_ADHOC, hash_offset,
                         ident_offset, 2, n_code, code_limit, 32, CS_HASHTYPE_SHA256, 0, 12,
                         0, 0, 0, 0, 0, text_fileoff, text_filesize, CS_EXECSEG_MAIN_BINARY)
    assert len(header) == 88, len(header)
    directory = header + IDENTIFIER + b'\0' + special + code_hashes
    assert len(directory) == cd_length
    cd_offset = superblob_header
    superblob = struct.pack('>III', CSMAGIC_EMBEDDED_SIGNATURE, total, 2)
    superblob += struct.pack('>II', 0, cd_offset) + struct.pack('>II', 2, cd_offset + cd_length)
    superblob += directory + requirements
    assert len(superblob) == total
    data.extend(superblob)
    path.write_bytes(data)
    cdhash = hashlib.sha256(directory).digest()[:20]
    return cdhash, code_limit, n_code


def verify(path, cdhash):
    """Re-read the signed file the way XNU does: LC_CODE_SIGNATURE -> SuperBlob -> CodeDirectory, every page hash."""
    data = path.read_bytes()
    commands, _ = segments(data)
    sig = [o for c, o, _ in commands if c == LC_CODE_SIGNATURE]
    assert len(sig) == 1
    dataoff, datasize = struct.unpack_from('<II', data, sig[0] + 8)
    assert dataoff + datasize == len(data)
    blob = data[dataoff:dataoff + datasize]
    magic, length, count = struct.unpack_from('>III', blob, 0)
    assert magic == CSMAGIC_EMBEDDED_SIGNATURE and length == datasize and count == 2
    slots = dict(struct.unpack_from('>II', blob, 12 + 8 * i) for i in range(count))
    cd_at, rq_at = slots[0], slots[2]
    cd_magic, cd_len, version, flags, hash_off, ident_off, n_special, n_code, limit = struct.unpack_from('>9I', blob, cd_at)
    cd = blob[cd_at:cd_at + cd_len]
    assert cd_magic == CSMAGIC_CODEDIRECTORY and version == 0x20400 and flags == CS_ADHOC and limit == dataoff
    assert cd[36:40] == bytes([32, CS_HASHTYPE_SHA256, 0, 12])
    for page in range(n_code):
        want = cd[hash_off + page * 32:hash_off + page * 32 + 32]
        assert hashlib.sha256(data[page * PAGE:min(page * PAGE + PAGE, limit)]).digest() == want, page
    rq_len = struct.unpack_from('>I', blob, rq_at + 4)[0]
    assert cd[hash_off - 64:hash_off - 32] == hashlib.sha256(blob[rq_at:rq_at + rq_len]).digest()
    assert hashlib.sha256(cd).digest()[:20] == cdhash
    print(f'verified: {n_code} page hashes, requirements slot, CDHash {cdhash.hex()}')


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else 'out').resolve()
    out.mkdir(parents=True, exist_ok=True)
    obj, static, macho = out / 'hakios-init.o', out / 'launchd-static', out / 'launchd'
    run([CLANG, '-target', 'arm64-apple-ios17.0', '-c', HERE / 'hakios-init.S', '-o', obj])
    run([LD, '-arch', 'arm64', '-static', '-e', '_start', '-platform_version', 'ios', '17.0', '17.0',
         '-headerpad', '0x400', '-no_adhoc_codesign', obj, '-o', static])
    # ld64 -static writes no LC_BUILD_VERSION; give the process its iOS platform, as the framework's
    # build-native-user-fixture.py does with vtool.
    run([VTOOL, '-set-build-version', 'ios', '17.0', '17.0', '-replace', '-output', macho, static])
    cdhash, code_limit, pages = sign(macho)
    verify(macho, cdhash)
    signed = macho.read_bytes()
    image = signed + bytes(-len(signed) % 0x4000)
    (out / 'root.img').write_bytes(image)
    module_uuid = uuid.uuid5(uuid.NAMESPACE_URL, 'org.hakios.init:' + cdhash.hex())
    module = struct.pack('<I16sI', 2, module_uuid.bytes, 1) + cdhash + bytes([CS_HASHTYPE_SHA256, 0, 0, 0])
    bundle = struct.pack('<2I', 1, 8) + module
    (out / 'trustcache.bundle').write_bytes(bundle)
    report = {
        'purpose': 'HakiOS stage-2 mockfs RAM-disk root: own static init as /sbin/launchd, own trust cache',
        'init_sha256': hashlib.sha256(signed).hexdigest(), 'init_bytes': len(signed),
        'code_limit': code_limit, 'code_pages_4k': pages, 'identifier': IDENTIFIER.decode(),
        'cdhash': cdhash.hex(), 'root_img_bytes': len(image), 'root_img_sha256': hashlib.sha256(image).hexdigest(),
        'trust_cache_bundle_bytes': len(bundle), 'trust_cache_bundle_sha256': hashlib.sha256(bundle).hexdigest(),
        'trust_cache_module_uuid': str(module_uuid).upper(), 'apple_bytes': 0,
    }
    (out / 'rootfs.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
