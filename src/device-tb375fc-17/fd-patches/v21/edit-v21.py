#!/usr/bin/env python3
"""HakiOS v21 FD edits (boot chain; review: notes/review-v21/REVIEW-BRIEF.md).

  edit-v21.py WORKDIR        (a copy of work-v10db or work-qemu-v10db)

1. MemoryMapLib.c (tb375fcPkg): the DRAM above 0xA0000000 and above 4 GiB, which the v10 map did not describe at all, is
   declared from the live device tree (E2 /memory: 0x40000000 + 8 GiB; E2 /reserved-memory mblock-*). Every reserved-memory
   node in the new part is a Reserved descriptor; the top of DRAM from the first secure-world reservation (0x23BC00000) to the
   end is one Reserved block. Two ranges of the old map that E2 lists as reserved and the old map called free become
   Reserved (aee_lk 0x7E000000+0x800000; tee-secmem + MCUPM 0x7F700000..0x7FDFFFFF). Same mechanism as the other
   Mu-Silicium boards with a high bank (Samsung dm2qPkg MemoryMapLib.c: static entries above 4 GiB).
2. DarwinBoot.c: the TOPRGU MODE store becomes 0x2200007D (the preloader's value, verified on this board by v11b: a clean
   reset after XNU), replacing 0x22000081, which hangs the board instead of resetting it. LENGTH and RESTART unchanged.
3. DarwinBoot.c: after the window is allocated, the window and the UEFI memory map (runs of 1 MiB and more) go to the log
   (the ramoops ring).
"""
import sys
from pathlib import Path

W = Path(sys.argv[1])
mm = W / 'Mu-Silicium/Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c'
db = W / 'tree/drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c'


def rep(t, a, b):
    assert t.count(a) == 1, (t.count(a), a[:100])
    return t.replace(a, b)


t = mm.read_text()
t = rep(t, '''  {"DDR High 1",         0x7D230000, 0x019D0000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
''', '''  // HakiOS v21: E2 /reserved-memory/mblock-5-aee_lk 0x7e000000+0x800000 (LK's AEE record, not no-map) lies inside
  // this run; it is kept Reserved so nothing of ours overwrites what LK reads back after a reset.
  {"DDR High 1",         0x7D230000, 0x00DD0000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, // 0x7d230000-0x7dffffff
  {"AEE LK",             0x7E000000, 0x00800000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 mblock-5-aee_lk
  {"DDR High 1b",        0x7E800000, 0x00400000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, // 0x7e800000-0x7ebfffff
''')
t = rep(t, '''  {"DDR High 2",         0x7F700000, 0x00700000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
''', '''  // HakiOS v21: E2 lists 0x7f400000-0x7fcfffff (mblock-23-tee-secmem) and 0x7fd00000-0x7fdfffff (mblock-22-MCUPM-reserved)
  // as no-map; E1 reported 0x7f700000-0x7fdfffff as System RAM. The device tree is the stricter source: Reserved.
  {"TEE Secmem MCUPM",   0x7F700000, 0x00700000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 mblock-23, mblock-22
''')
t = rep(t, '''  {"SSPM Reserved",      0x9FD7F000, 0x00280000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 mblock-21-SSPM-reserved
''', '''  {"SSPM Reserved",      0x9FD7F000, 0x00280000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 mblock-21-SSPM-reserved

  //
  // --- HakiOS v21: the rest of DRAM (E2 /memory reg <0 0x40000000 2 0>: 8 GiB, to 0x23fffffff) ------------------------
  // The v10 map stopped at 0x9fffefff. Free runs are what E2 /reserved-memory leaves free; every mblock-* node in this part is
  // its own Reserved descriptor (no-map or not). Linux's dynamic CMA pools (ssmr, ccci) have no fixed address and are Linux's.
  //
  {"DDR High 9",         0x9FFFF000, 0x1EB01000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, // 0x9ffff000-0xbeafffff
  {"VCP Reserved",       0xBEB00000, 0x00800000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 mblock-28-me_vcp_reserved
  {"SCP Reserved",       0xBF300000, 0x00B00000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 mblock-29-SCP-reserved
  {"ATF Log",            0xBFE00000, 0x00200000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 mblock-11-atf-log-reserved
  {"DDR High 10",        0xC0000000, 0x38000000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, // 0xc0000000-0xf7ffffff
  {"ADSP Shared",        0xF8000000, 0x00530000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 mblock-41-adsp_shared_reserved
  {"DDR High 11",        0xF8530000, 0x00ED0000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, // 0xf8530000-0xf93fffff
  {"DFD SoC Dump",       0xF9400000, 0x00300000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 mblock-27-platform-debug_dfdsoc_dump
  {"DDR High 12",        0xF9700000, 0x00100000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, // 0xf9700000-0xf97fffff
  {"DFD MCU Dump",       0xF9800000, 0x00280000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 mblock-7-platform-debug_dfdmcu_dump
  {"DDR High 13",        0xF9A80000, 0x00380000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, // 0xf9a80000-0xf9dfffff
  {"MTK SMMU PGD",       0xF9E00000, 0x02200000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 mblock-20-platform_mtksmmu_protpgd
  {"DDR High 14",        0xFC000000, 0x0012F000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, // 0xfc000000-0xfc12efff
  {"SLBC Shared",        0xFC12F000, 0x00040000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // E2 mblock-44-platform-debug_slbc_shared
''')
t = rep(t, '''  {"Display Reserved",   0xFC16F000, 0x03E90000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_THROUGH_XN}, // TB375FC_FB_BASE (stage 0b)
''', '''  {"Display Reserved",   0xFC16F000, 0x03E90000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_THROUGH_XN}, // TB375FC_FB_BASE (stage 0b)

  //
  // --- HakiOS v21: the high bank (E2 /memory) -------------------------------------------------------------------------
  // 0xfffff000-0xffffffff: the last page below 4 GiB (E2 mblock-14-framebuffer ends at 0xffffefff).
  // 0x100000000-0x23bbfffff: one free run of 4.93 GiB, no reservation inside it (E2). DarwinBoot places the XNU window here.
  // 0x23bc00000-0x23fffffff: secure world and logs, kept as one Reserved block (E2 mblock-26-security_tee_ree,
  //   -25-security_tee_log, -19-gz-log, -18-unmap2, -17-mkp, -16-gz, -15-me_cmdq_reserved, -10-log_store, -8-dramc-rk0,
  //   and the gaps between them).
  //
  {"DDR Top Page",       0xFFFFF000, 0x00001000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
  {"DDR Bank 1",        0x100000000,0x13BC00000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, // 0x100000000-0x23bbfffff
  {"Secure Top",        0x23BC00000,0x04400000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_BACK},    // 0x23bc00000-0x23fffffff
''')
mm.write_text(t)

d = db.read_text()
d = rep(d, '''// key | 0x80 | EN (0x22000081, IRQ off: a direct reset), then dsb.''',
        '''// key | 0x7D (HakiOS v21: was 0x22000081, which hung this board instead of resetting it; 0x2200007D is the preloader's own
// value, the one our kernel's K1 has used since v11 and that reset the board cleanly on the device, v11b), then dsb.''')
d = rep(d, '  Wdt[0] = 0x22000081;\n', '  Wdt[0] = 0x2200007D;\n')
d = rep(d, '''STATIC CONST UINT64 mDiagFont[] = GLYPH_FONT;
''', '''STATIC CONST UINT64 mDiagFont[] = GLYPH_FONT;

//
// HakiOS v21: the XNU window and the firmware memory map at the moment the window is taken, into the log (ramoops ring).
//
STATIC
VOID
HakiosLogMap (EFI_PHYSICAL_ADDRESS Address, UINT64 WindowSize)
{
  EFI_MEMORY_DESCRIPTOR *Map = NULL;
  EFI_MEMORY_DESCRIPTOR *Descriptor;
  UINTN                 Capacity = 0, Size, Key, Stride, Offset;
  UINT64                Free = 0;

  DEBUG ((DEBUG_ERROR, "[HAKIOS-UEFI] DarwinBoot: XNU window 0x%lx..0x%lx (0x%lx bytes)\\n", Address, Address + WindowSize, WindowSize));
  if (EFI_ERROR (GetMap (&Map, &Capacity, &Size, &Key, &Stride))) {
    DEBUG ((DEBUG_ERROR, "[HAKIOS-UEFI] DarwinBoot: memory map unavailable\\n"));
    if (Map != NULL) { FreePool (Map); }
    return;
  }
  for (Offset = 0; Offset + Stride <= Size; Offset += Stride) {
    Descriptor = (EFI_MEMORY_DESCRIPTOR *)((UINT8 *)Map + Offset);
    if (Descriptor->Type == EfiConventionalMemory) { Free += EFI_PAGES_TO_SIZE (Descriptor->NumberOfPages); }
    if (Descriptor->NumberOfPages < 256) { continue; }   // runs of 1 MiB and more
    DEBUG ((DEBUG_ERROR, "[HAKIOS-UEFI] map %2u 0x%09lx..0x%09lx\\n", Descriptor->Type, Descriptor->PhysicalStart,
            Descriptor->PhysicalStart + EFI_PAGES_TO_SIZE (Descriptor->NumberOfPages)));
  }
  DEBUG ((DEBUG_ERROR, "[HAKIOS-UEFI] map: free (type 7) after the window 0x%lx bytes\\n", Free));
  FreePool (Map);
}
''')
d = rep(d, '''  Status = AllocateWindow (&Kernel, WindowSize, &Address);
  if (EFI_ERROR (Status)) { goto Fail; }
''', '''  Status = AllocateWindow (&Kernel, WindowSize, &Address);
  if (EFI_ERROR (Status)) { goto Fail; }
  HakiosLogMap (Address, WindowSize);
''')
db.write_text(d)
print('edit-v21 applied to', W)
