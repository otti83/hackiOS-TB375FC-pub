#!/usr/bin/env python3
"""v23u host test: the recorded original IOHIDDevice ABI (scripts/data/hid-device-abi.json, UniXNU-sirius ac0c900) equals the
IOHIDDevice prelinked into OUR kernel (payload kernel.macho): 207-slot vtable at the recorded vptr, constructor bytes and the
three sirius/UniXNU checks (base overrides, one pure virtual at 180, zero terminator).
Usage: hid_abi_check.py <UniXNU root> <payload kernel.macho> <hid-device-abi.json>"""
import hashlib, json, struct, sys
from pathlib import Path
root, kernel, abi_path = map(Path, sys.argv[1:4])
sys.path.insert(0, str(root / 'kits/XnuPrelink'))
from native_prelink import macho, backed_offset, exports
b = kernel.read_bytes(); m = macho(b)
def read(a, n):
    at = backed_offset(m['segments'], a, n, len(b)); return b[at:at + n]
abi = json.loads(abi_path.read_text())
vptr = int(abi['vptr'], 16)
methods = struct.unpack('<207Q', read(vptr, 207 * 8))
want = [int(v, 16) for v in abi['methods']]
fails = []
def check(c, w):
    print(('PASS ' if c else 'FAIL ') + w)
    if not c: fails.append(w)
own = [0,1,7,12,14,21,23,76,81,82,86,87,91,92,93,101,132,140] + [i for i in range(168, 207) if i != 180]   # 180 = __cxa_pure_virtual of this kernel
diff = [i for i in own if methods[i] != want[i]]
check(not diff, f'IOHIDDevice-owned slots (overrides + 168..206) at {vptr:#x} equal the recorded table (inherited IOService slots follow this kernel) {diff}')
check(read(vptr + 207 * 8, 24) == bytes(24), 'vtable terminator (24 zero bytes)')
names = {n: a for a, ns in exports(b, m).items() for n in ns}
base = struct.unpack('<168Q', read(names['__ZTV9IOService'] + 16, 168 * 8))
check([i for i in range(168) if methods[i] != base[i]] == [0,1,7,12,14,21,23,76,81,82,86,87,91,92,93,101,132,140], 'IOService overrides exactly the UniXNU-qualified set')
check([i for i, a in enumerate(methods) if a == names['___cxa_pure_virtual']] == [180], 'one pure virtual at slot 180')
check(read(int(abi['constructor'], 16), 0x20) == bytes.fromhex('fd7bbfa9fd0300912bd90094489100f008011791080000f9fd7bc1a8c0035fd6'), 'original constructor bytes')
print('ALL PASSED' if not fails else f'{len(fails)} FAILED'); sys.exit(1 if fails else 0)
