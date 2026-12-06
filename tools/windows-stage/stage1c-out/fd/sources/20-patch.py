#!/usr/bin/env python3
"""Stage 1c: turn the stage-0b (0xFC16F000) tree into the ramoops-logging DEBUG variant.

usage: 20-patch.py <work dir>     (work dir = copy of /root/stage0/work)
Every edit is an exact-text replacement that must match exactly once.
"""
import sys
from pathlib import Path

W = Path(sys.argv[1])
M = W / 'Mu-Silicium'
P = M / 'Platforms/Lenovo/tb375fcPkg'
T = W / 'tree/package/UniXNUPkg/Library/UniXNULib'


def edit(path, old, new, count=1):
    text = path.read_text()
    n = text.count(old)
    if n != count:
        raise SystemExit(f'{path}: expected {count} match(es) of {old!r}, found {n}')
    path.write_text(text.replace(old, new))
    print(f'patched {path.relative_to(W)}')


# ---- 1. DSC: verbosity + SerialPortLib mapping ------------------------------------------
dsc = P / 'tb375fc.dsc'
edit(dsc, '  gEfiMdePkgTokenSpaceGuid.PcdDebugPrintErrorLevel|0x00000000\n',
     '  #\n'
     '  # HakiOS stage 1c (logging variant): DEBUG output no longer goes to the panel\n'
     '  # (FrameBufferSerialPortLib) but to the ramoops PMSG ring at 0x480F0000\n'
     '  # (tb375fcPkg/Library/RamoopsSerialPortLib), so it cannot erase the menu.\n'
     '  # 0x800000CF = ERROR | WARN | LOAD | INFO | INIT | FS | DISPATCH.\n'
     '  # DEBUG_VERBOSE (0x00400000) is left out on purpose: CpuDxe/GCD/page-table\n'
     '  # chatter would wrap the 512 KiB ring and push the early boot story out.\n'
     '  #\n'
     '  gEfiMdePkgTokenSpaceGuid.PcdDebugPrintErrorLevel|0x800000CF\n')
dsc.write_text(dsc.read_text() + (
    '\n'
    '################################################################################\n'
    '#\n'
    '# HakiOS stage 1c (logging variant): every DEBUG / serial byte is appended to the\n'
    '# Linux ramoops PMSG ring at 0x480F0000 (sig "DBGC", start, size, data[0x80000-12]),\n'
    '# readable from Android as /sys/fs/pstore/pmsg-ramoops-0. SEC gets the instance that\n'
    '# writes the boot banner with a boot counter. Replaces SiliciumPkg\'s\n'
    '# FrameBufferSerialPortLib (DEBUG build) for every module type.\n'
    '#\n'
    '################################################################################\n'
    '[LibraryClasses]\n'
    '  SerialPortLib|tb375fcPkg/Library/RamoopsSerialPortLib/RamoopsSerialPortLib.inf\n'
    '\n'
    '[LibraryClasses.common.SEC]\n'
    '  SerialPortLib|tb375fcPkg/Library/RamoopsSerialPortLib/RamoopsSerialPortLibSec.inf\n'))
print('appended SerialPortLib mapping to tb375fc.dsc')

# ---- 2. MemoryMapLib: pstore uncached, loader marker page reserved -------------------------
mm = P / 'Library/MemoryMapLib/MemoryMapLib.c'
edit(mm,
     '  {"PStore",             0x48090000, 0x000E0000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 /reserved-memory/mblock-2\n',
     '  // HakiOS stage 1c: the whole pstore 0x48090000..0x48170000 (console + PMSG zone at\n'
     '  // 0x480F0000 = our UEFI log ring) stays Reserved and is mapped UNCACHED, so every log\n'
     '  // byte is in DRAM when the board resets (the writer also does dc civac + dsb).\n'
     '  {"PStore",             0x48090000, 0x000E0000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, UNCACHED_UNBUFFERED}, // E2 /reserved-memory/mblock-2\n')
edit(mm,
     '  {"DDR Mid 2",          0x48A00000, 0x1E500000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, // 0x48a00000-0x66efffff\n',
     '  // HakiOS stage 1c: 0x4b000000..0x4b001000 is our loader\'s run marker (+0) and UEFI nonce\n'
     '  // record (+0x800); the UEFI must never allocate it, so "DDR Mid 2" is split around it.\n'
     '  {"DDR Mid 2",          0x48A00000, 0x02600000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, // 0x48a00000-0x4affffff\n'
     '  {"HakiOS Loader",      0x4B000000, 0x00001000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // 0x4b000000-0x4b000fff\n'
     '  {"DDR Mid 2b",         0x4B001000, 0x1BEFF000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, // 0x4b001000-0x66efffff\n')

# ---- 3. PlatformSecLib needs SerialPortLib ------------------------------------------------
psl = M / 'Silicon/MediaTek/MT6897Pkg/Library/PlatformSecLib/PlatformSecLib.inf'
edit(psl, '  IoLib\n  MemoryMapHelperLib\n', '  IoLib\n  MemoryMapHelperLib\n  SerialPortLib\n')

# ---- 4. SEC progress markers (SiliciumPkg/Sec/Sec.c) --------------------------------------
sec = M / 'Silicon/Silicium/SiliciumPkg/Sec/Sec.c'
edit(sec,
     '  // Initialize Memory\n  Status = InitializeMemory (StackBase, StackSize);\n  if (EFI_ERROR (Status)) {\n    return;\n  }\n',
     '  // Initialize Memory\n'
     '  DEBUG ((EFI_D_ERROR, "[HAKIOS-UEFI] SEC: InitializeMemory (HOB list, MemoryPeim = MMU on)\\n"));\n'
     '  Status = InitializeMemory (StackBase, StackSize);\n'
     '  if (EFI_ERROR (Status)) {\n'
     '    DEBUG ((EFI_D_ERROR, "[HAKIOS-UEFI] SEC: InitializeMemory failed: %r\\n", Status));\n'
     '    return;\n'
     '  }\n'
     '  DEBUG ((EFI_D_ERROR, "[HAKIOS-UEFI] SEC: memory map and MMU ready\\n"));\n')
edit(sec,
     '  // Initialize Platform HOBs\n  Status = PlatformPeim ();\n  if (EFI_ERROR (Status)) {\n    return;\n  }\n',
     '  // Initialize Platform HOBs\n'
     '  Status = PlatformPeim ();\n'
     '  if (EFI_ERROR (Status)) {\n'
     '    DEBUG ((EFI_D_ERROR, "[HAKIOS-UEFI] SEC: PlatformPeim failed: %r\\n", Status));\n'
     '    return;\n'
     '  }\n')
edit(sec,
     '  // Decompress all FVs\n  Status = DecompressFirstFv ();\n',
     '  // Decompress all FVs\n'
     '  DEBUG ((EFI_D_ERROR, "[HAKIOS-UEFI] SEC: constructors done, decompressing FVMAIN\\n"));\n'
     '  Status = DecompressFirstFv ();\n')
edit(sec,
     '  // Load DXE Core\n  Status = LoadDxeCoreFromFv (NULL, 0);\n',
     '  // Load DXE Core\n'
     '  DEBUG ((EFI_D_ERROR, "[HAKIOS-UEFI] SEC: FVMAIN decompressed, loading DXE core\\n"));\n'
     '  Status = LoadDxeCoreFromFv (NULL, 0);\n')

# ---- 5. UniXNU menu: 10 s timeout, log after UI init too ----------------------------------
edit(T / 'Config.c', '  "timeout = -1\\n"\n', '  "timeout = 10\\n"\n')
edit(T / 'Main.c', '  mPanelOwnedByUi = TRUE;\n',
     '  //\n'
     '  // HakiOS stage 1c: DEBUG now goes to the ramoops ring, not to the panel, so there is\n'
     '  // nothing to yield; keep logging after the UI takes the panel.\n'
     '  //\n'
     '  // mPanelOwnedByUi = TRUE;\n')
