#!/usr/bin/env python3
"""v18b: every IOKit class that IOKit allocates by name and that derives from IOStorageFamily's IOBlockStorageDevice must be
registered LATE (after IOStorageFamily is loaded), or IOKit logs 'Couldn't alloc class "<name>"' (v18 device run: NativeRamBlock).

  mt6897_late_classes_test.py KERNEL_UNSTRIPPED BUILD_DIR      (BUILD_DIR = the framework tree's build/)

Checks, per class (Mt6897UfsBlock, Mt6897UfsRootWindow, NativeRamBlock) and for the re-registered base:
  - the metaclass object (__ZN<len><name>10gMetaClassE) and the class name string are in the linked kernel;
  - its translation unit's static initializer __GLOBAL__sub_I_<file>.cpp is a GLOBAL symbol in the kernel (made late);
  - that object file has no __mod_init_func section (nothing runs it at kernel start);
  - Mt6897UfsBlock.o calls every late initializer (undefined reference = the call in mt6897_ufs_block_start);
  - build/ram-block/libRamBlock.a (the CONFIG_XNU_NATIVE_RAM_BLOCK slot) holds exactly the late NativeRamBlock object.
"""
import hashlib
import subprocess
import sys
from pathlib import Path

kernel, build = Path(sys.argv[1]), Path(sys.argv[2])
fails = 0


def check(ok, what):
    global fails
    print(('PASS ' if ok else 'FAIL ') + what)
    fails += 0 if ok else 1


def nm(path, *args):
    return subprocess.run(['llvm-nm', *args, str(path)], capture_output=True, text=True).stdout


def sections(path):
    return subprocess.run(['llvm-objdump', '--section-headers', str(path)], capture_output=True, text=True).stdout


ksyms = nm(kernel)
kdata = kernel.read_bytes()
ufs = build / 'mt6897-ufs'
units = {'IOBlockStorageDevice.cpp': [], 'Mt6897UfsBlock.cpp': ['Mt6897UfsBlock', 'Mt6897UfsRootWindow'],
         'NativeRamBlock.cpp': ['NativeRamBlock']}
caller = nm(ufs / 'Mt6897UfsBlock.o', '-u')
for unit, classes in units.items():
    init = f'__GLOBAL__sub_I_{unit}'
    glob = [l for l in ksyms.splitlines() if l.endswith(' ' + init)]
    check(len(glob) == 1 and glob[0].split()[1].isupper(), f'{init} is one global symbol in the kernel (late initializer)')
    obj = ufs / (Path(unit).stem + '.o')
    check(obj.exists() and '__mod_init_func' not in sections(obj), f'{obj.name} has no __mod_init_func (not run at kernel start)')
    if unit != 'Mt6897UfsBlock.cpp':
        check(init in caller, f'Mt6897UfsBlock.o calls {init} (mt6897_ufs_block_start, inside preModLoad/postModLoad)')
    for name in classes:
        meta = f'__ZN{len(name)}{name}10gMetaClassE'
        check(meta in ksyms, f'{name}: metaclass {meta} linked')
        check(name.encode() + b'\0' in kdata, f'{name}: class name string present (IOKit allocates it by this name)')
slot = build / 'ram-block/libRamBlock.a'
members = subprocess.run(['llvm-ar', 't', str(slot)], capture_output=True, text=True).stdout.split()
check(members == ['NativeRamBlock.o'], f'libRamBlock.a holds exactly NativeRamBlock.o ({members})')
if members == ['NativeRamBlock.o']:
    tmp = Path('/tmp/mt6897-ram-slot'); tmp.mkdir(exist_ok=True)
    subprocess.run(['llvm-ar', 'x', str(slot.resolve())], cwd=tmp, check=True)
    check(hashlib.sha256((tmp / 'NativeRamBlock.o').read_bytes()).digest() == hashlib.sha256((ufs / 'NativeRamBlock.o').read_bytes()).digest(),
          'the slot object is the late-built NativeRamBlock.o')
print('ALL PASSED' if not fails else f'{fails} FAILED')
sys.exit(1 if fails else 0)
