#!/usr/bin/env python3
"""Stage 2b: Mu-Silicium SEC keeps the entry x0 (LK's / the loader's device tree) and builds the
entry-argument HOB DAEE82E6-8090-4E72-BFB9-78C13CD4E359 (a UINT64) that UniXNURamDiskDxe reads.
The same fix UniXNU's marble port records (docs/devices/marble-milacy.md): ModuleEntryPoint.S keeps
x0 in x19 and passes it as SecEntry's third argument; Sec.c builds the HOB after InitializeMemory.
  50-patch-hob.py <work dir>"""
import sys
from pathlib import Path

W = Path(sys.argv[1])
P = W / 'Mu-Silicium/Silicon/Silicium/SiliciumPkg'


def sub(path, old, new, count=1):
    # the file's own line endings are kept (Sec.inf and ModuleEntryPoint.S are CRLF)
    t = path.read_bytes().decode()
    if '\r\n' in t:
        old, new = old.replace('\n', '\r\n'), new.replace('\n', '\r\n')
    assert t.count(old) == count, f'{path}: {old!r} found {t.count(old)} times'
    path.write_bytes(t.replace(old, new).encode())


TOKEN = ('  gSiliciumPkgTokenSpaceGuid          = { 0x055720A6, 0xA739, 0x0047, '
         '{ 0xBE, 0xC1, 0x67, 0xFC, 0x38, 0x34, 0x54, 0x53 } }\n')
sub(P / 'SiliciumPkg.dec', TOKEN,
    TOKEN + '  # HakiOS stage 2b: SEC keeps its entry x0 (the device tree) here as a UINT64 (UniXNURamDiskDxe reads it)\n'
    '  gSiliciumEntryArgHobGuid            = { 0xDAEE82E6, 0x8090, 0x4E72, '
    '{ 0xBF, 0xB9, 0x78, 0xC1, 0x3C, 0xD4, 0xE3, 0x59 } }\n')
sub(P / 'Sec/Sec.inf', '[Guids]\n  gArmMpCoreInfoGuid\n', '[Guids]\n  gArmMpCoreInfoGuid\n  gSiliciumEntryArgHobGuid\n')

ENTRY = P / 'Sec/AArch64/ModuleEntryPoint.S'
sub(ENTRY,
    'ASM_FUNC (_ModuleEntryPoint)\n  // Do Platform Specific Initialization\n  bl    ASM_PFX (PlatformAssemblyInitialize)\n',
    'ASM_FUNC (_ModuleEntryPoint)\n'
    '  // HakiOS stage 2b: keep the entry x0 (the device tree LK or the loader passes) in x19.\n'
    '  // Nothing before SecEntry uses x19: PlatformAssemblyInitialize uses x4..x13, ArmEnableVFP x0..x2,\n'
    '  // SetupExceptionLevel1/2 x0, the stack setup x3..x6.\n'
    '  mov   x19, x0\n\n'
    '  // Do Platform Specific Initialization\n  bl    ASM_PFX (PlatformAssemblyInitialize)\n')
sub(ENTRY,
    '  // Pass Parameters\n  mov   x0, x3\n  mov   x1, x4\n\n  // Set Jump Location\n  ldr   x2, =ASM_PFX (SecEntry)\n',
    '  // Pass Parameters (x2: the entry x0, kept in x19)\n  mov   x0, x3\n  mov   x1, x4\n  mov   x2, x19\n\n'
    '  // Set Jump Location\n  ldr   x9, =ASM_PFX (SecEntry)\n')
sub(ENTRY, '  // Jump to C Code\n  blr   x2\n', '  // Jump to C Code\n  blr   x9\n')

SEC = P / 'Sec/Sec.c'
sub(SEC, 'STATIC\nVOID\nSecMain (\n  IN UINTN StackBase,\n  IN UINTN StackSize)\n{',
    'STATIC\nVOID\nSecMain (\n  IN UINTN  StackBase,\n  IN UINTN  StackSize,\n  IN UINT64 EntryArg)\n{')
sub(SEC, '  DEBUG ((EFI_D_ERROR, "[HAKIOS-UEFI] SEC: memory map and MMU ready\\n"));\n',
    '  DEBUG ((EFI_D_ERROR, "[HAKIOS-UEFI] SEC: memory map and MMU ready\\n"));\n\n'
    '  // HakiOS stage 2b: the entry x0 (the device tree) for UniXNURamDiskDxe\n'
    '  BuildGuidDataHob (&gSiliciumEntryArgHobGuid, &EntryArg, sizeof (EntryArg));\n'
    '  DEBUG ((EFI_D_ERROR, "[HAKIOS-UEFI] SEC: entry x0 0x%lx kept in the entry-argument HOB\\n", EntryArg));\n')
sub(SEC, 'VOID\nSecEntry (\n  IN UINTN StackBase,\n  IN UINTN StackSize)\n{',
    'VOID\nSecEntry (\n  IN UINTN  StackBase,\n  IN UINTN  StackSize,\n  IN UINT64 EntryArg)\n{')
sub(SEC, '  SecMain (StackBase, StackSize);\n', '  SecMain (StackBase, StackSize, EntryArg);\n')
print('stage 2b entry-argument HOB patch applied')
