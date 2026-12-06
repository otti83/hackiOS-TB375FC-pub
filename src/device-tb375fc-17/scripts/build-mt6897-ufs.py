#!/usr/bin/env python3
"""Build Mt6897Ufs (the ShengUfs port for MT6897; read-only, plus the v16 S3 write window) into the kernel's UFS archive slot.

Recipe reused from billyham07/UniXNU-tb375fc cc4da0e scripts/build-tb375fc-storage.py:31-77 (BSD-2-Clause-Patent), itself after
UniXNU scripts/build-sheng-source-storage.py: compile the pinned IOStorageFamily IOBlockStorageDevice.cpp with its metaclass
re-registered under the original class, compile the driver with the kernel's IOPlatformExpert compile record
(UniXNU scripts/build-sheng-source-drivers.py compile_command), make the block objects' static initializers late
(llvm-objcopy: drop __mod_init_func, globalize __GLOBAL__sub_I_<file>), archive.

Output: build/sheng-ufs/libShengUfs.a, the archive build-xnu-4k-baseline.sh links when CONFIG_XNU_NATIVE_UFS=y (the framework's
UFS driver slot; ShengUfs itself is not selected on this board). Run by `unixnu build kernel` from board.toml [kernel] archives.
"""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / 'kits/tb375fc/Mt6897Ufs'
OUT = ROOT / 'build/mt6897-ufs'
SLOT = ROOT / 'build/sheng-ufs/libShengUfs.a'
OUT.mkdir(parents=True, exist_ok=True)
SLOT.parent.mkdir(parents=True, exist_ok=True)


def helper(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = helper('mt6897_compile', ROOT / 'scripts/build-sheng-source-drivers.py')
source = ROOT / 'refer/IOStorageFamily'
original = (source / 'IOBlockStorageDevice.cpp').read_text()
macro = 'OSDefineMetaClassAndAbstractStructors(IOBlockStorageDevice,IOService)'
assert original.count(macro) == 1, 'pinned IOBlockStorageDevice constructor changed'
base = OUT / 'IOBlockStorageDevice.cpp'
base.write_text(original.replace(macro, '''
extern "C" const OSMetaClass *mt6897_storage_parent(void);
OSDefineMetaClassWithInit(IOBlockStorageDevice, IOService, )
IOBlockStorageDevice::MetaClass::MetaClass()
    : OSMetaClass("Mt6897BlockStorageDevice", mt6897_storage_parent(), sizeof(IOBlockStorageDevice)) {}
OSDefineAbstractStructors(IOBlockStorageDevice, IOService)
OSDefineOperatorMethods(IOBlockStorageDevice)
'''))
record_path = ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json'
record = json.loads(record_path.read_text().strip().rstrip(','))
includes = ['-I', str(ROOT / 'build/storage-abi/include'), '-I', str(KIT), '-I', str(ROOT / '.cache/xnu-work/osfmk')]
objcopy = shutil.which('llvm-objcopy')
ar = ['xcrun', 'ar'] if shutil.which('xcrun') else [shutil.which('llvm-ar') or 'ar']
objects = []
# ShengUfs's headers are shared by several ports; this port does not call every helper (e.g. the write window, RPMB), so
# unused static functions and variables are expected (they are dropped by the compiler; tests/mt6897_ufs_static_test.py checks
# that none of the write paths is referenced).
quiet = ['-Wno-unused-function', '-Wno-unused-variable', '-Wno-unused-const-variable']
def run(command, label):
    result = subprocess.run(command, cwd=record['directory'], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (OUT / (label + '.log')).write_text(result.stdout)
    if result.returncode:
        raise SystemExit(f'{label}:\n' + result.stdout[-10000:])


def make_late(asm, name):
    """The billyham07 recipe's objcopy step (drop __mod_init_func, globalize __GLOBAL__sub_I_<file>) done on the assembly:
    Ubuntu's llvm-objcopy 18 refuses --globalize-symbol for Mach-O. The initializer pointer moves to a plain data section
    (never run by the kernel) and the initializer becomes global, so mt6897_ufs_block_start can call it after IOStorageFamily."""
    text = asm.read_text()
    init = f'__GLOBAL__sub_I_{name}'
    lines, moved = [], 0
    for line in text.splitlines():
        if line.strip().startswith('.section') and '__mod_init_func' in line:
            line = '\t.section\t__DATA,__mt6897_late'
            moved += 1
        lines.append(line)
    if moved != 1 or f'{init}:' not in text:
        raise SystemExit(f'{asm.name}: expected exactly one __mod_init_func entry and {init}')
    asm.write_text(f'\t.globl\t{init}\n' + '\n'.join(lines) + '\n')


# v18 (R3): SourceRootBinding.cpp (billyham07/UniXNU-tb375fc cc4da0e package/SourceRootBinding.cpp, BSD-2-Clause-Patent, copied
# unchanged) provides native_verified_block_root_authorized / _manifest_sha384 / _volume_device for the owner-root kernel patches.
for path, flags, late in [(base, ['-Wno-error'], True), (KIT / 'Mt6897Ufs.cpp', quiet, False), (KIT / 'Mt6897UfsBlock.cpp', quiet, True),
                          (KIT / 'SourceRootBinding.cpp', quiet, False)]:
    obj = OUT / (path.stem + '.o')
    if not late:
        command = build.compile_command(record, path, obj, includes, flags)
        (OUT / (path.stem + '.command.json')).write_text(json.dumps(command, indent=2))
        run(command, path.stem)
    else:
        asm = OUT / (path.stem + '.s')
        command = build.compile_command(record, path, asm, includes, flags + ['-Wno-unused-command-line-argument']) + ['-S']
        (OUT / (path.stem + '.command.json')).write_text(json.dumps(command, indent=2))
        run(command, path.stem)
        make_late(asm, path.name)
        assemble = build.compile_command(record, path, obj, includes, flags + ['-Wno-unused-command-line-argument'])
        # The compile record says "-x c++"; the edited file is assembly.
        assemble = [a for i, a in enumerate(assemble) if a != '-x' and not (i and assemble[i - 1] == '-x')]
        assemble = [x for a in assemble for x in (['-x', 'assembler', str(asm)] if a == str(path) else [a])]
        run(assemble, path.stem + '.as')
    objects.append(str(obj))
# v18b: NativeRamBlock (UniXNU/RamBlock 4be2d7e, drivers/RamBlock/NativeRamBlock.cpp, unchanged) built here with the SAME late
# class registration as the block objects above, as billyham07 cc4da0e scripts/build-tb375fc-storage.py:55-75 does (its RamBlock
# object is made late and tb375fc_storage_ram_init runs inside the preModLoad/postModLoad of Tb375fcUfs.cpp:313-317). The framework's
# component build (build-arm-driver.py RamBlock) keeps the object's __mod_init_func: its metaclass is then constructed at kernel
# start, before IOStorageFamily is loaded, so IOBlockStorageDevice is unknown and the class is never registered (v18 device run:
# 'Couldn't alloc class "NativeRamBlock"' twice, then "offline scratch Data mount failed: 2"). The result goes to the archive
# slot build-xnu-4k-baseline.sh force-loads for CONFIG_XNU_NATIVE_RAM_BLOCK (build/ram-block/libRamBlock.a); board.toml no longer
# lists "component:RamBlock" in [kernel] archives, so nothing overwrites it. mt6897_ufs_block_start calls the initializer.
RAM = ROOT / 'drivers/RamBlock/NativeRamBlock.cpp'
RAM_SLOT = ROOT / 'build/ram-block/libRamBlock.a'
ram_includes = includes + ['-I', str(RAM.parent)]
ram_asm = OUT / 'NativeRamBlock.s'
ram_obj = OUT / 'NativeRamBlock.o'
command = build.compile_command(record, RAM, ram_asm, ram_includes, quiet + ['-Wno-unused-command-line-argument']) + ['-S']
(OUT / 'NativeRamBlock.command.json').write_text(json.dumps(command, indent=2))
run(command, 'NativeRamBlock')
make_late(ram_asm, RAM.name)
assemble = build.compile_command(record, RAM, ram_obj, ram_includes, quiet + ['-Wno-unused-command-line-argument'])
assemble = [a for i, a in enumerate(assemble) if a != '-x' and not (i and assemble[i - 1] == '-x')]
assemble = [x for a in assemble for x in (['-x', 'assembler', str(ram_asm)] if a == str(RAM) else [a])]
run(assemble, 'NativeRamBlock.as')
RAM_SLOT.parent.mkdir(parents=True, exist_ok=True)
RAM_SLOT.unlink(missing_ok=True)
subprocess.run([*ar, 'rcs', str(RAM_SLOT), str(ram_obj)], check=True)
archive = OUT / 'libMt6897Ufs.a'
archive.unlink(missing_ok=True)
subprocess.run([*ar, 'rcs', str(archive), *objects], check=True)
shutil.copyfile(archive, SLOT)
(OUT / 'report.json').write_text(json.dumps({'archive': str(archive), 'slot': str(SLOT), 'readonly': False,
    'write_window': 'LU2 2738176..2803711 (v16 S3, hakios-ufs=5); v18: the Data store only (data-persist=2, hakios-ufs=7)',
    'reused': {'ShengUfs': '02a67a7', 'UniXNU-tb375fc': 'cc4da0e', 'IOStorageFamily': 'refer/IOStorageFamily', 'RamBlock': '4be2d7e (late, ' + str(RAM_SLOT) + ')'},
    'objects': objects}, indent=2))
print('PASS:', archive, '->', SLOT)
