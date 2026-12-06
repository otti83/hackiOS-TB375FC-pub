//
// Copyright (c) 2012-2013, ARM Limited. All rights reserved.
// SPDX-License-Identifier: BSD-2-Clause-Patent
//
// HakiOS stage 1c: PlatformAssemblyInitialize is the very first call of the SEC entry
// (SiliciumPkg/Sec/AArch64/ModuleEntryPoint.S: "bl PlatformAssemblyInitialize" is its
// first instruction). There is no stack yet and the MMU is off. It appends one fixed
// marker line to the Linux ramoops PMSG ring, so the log shows whether SEC ran at all.
//
// Ring = struct persistent_ram_buffer (ecc 0) at 0x480F0000, the same numbers as
// tb375fcPkg/Library/RamoopsSerialPortLib/Tb375fcRamoops.h:
//   +0 sig 0x43474244 ("DBGC"), +4 start (next write offset), +8 size, +12 data[cap]
//   cap = 0x80000 - 12. An invalid header (sig, size > cap, start > size, start >= cap)
//   is re-initialised to an empty ring, as Linux would treat it.
//
// Register use: x4..x13 only. x0..x3 (LK's / the loader's x0 = DTB) and x30 are kept;
// the routine is a leaf.
//

#include <AsmMacroLib.h>

#define RAMOOPS_HDR  0x480F0000
#define RAMOOPS_SIG  0x43474244
#define RAMOOPS_CAP  0x7FFF4

ASM_FUNC (PlatformAssemblyInitialize)
  MOV32 (x4, RAMOOPS_HDR)
  ldr   w5, [x4]                  // sig
  ldr   w6, [x4, #4]              // start
  ldr   w7, [x4, #8]              // size
  MOV32 (x8, RAMOOPS_SIG)
  MOV32 (x9, RAMOOPS_CAP)
  cmp   x5, x8
  b.ne  1f
  cmp   x7, x9                    // size > cap ?
  b.hi  1f
  cmp   x6, x7                    // start > size ?
  b.hi  1f
  cmp   x6, x9                    // start >= cap ?
  b.hs  1f
  b     2f
1:
  mov   x6, #0                    // empty ring
  mov   x7, #0
  str   w8, [x4]
2:
  add   x10, x4, #12              // data[]
  adr   x11, HakiosSecEntryMarker
3:
  ldrb  w12, [x11], #1
  cbz   w12, 5f
  add   x13, x10, x6
  strb  w12, [x13]
  dc    civac, x13
  add   x6, x6, #1
  cmp   x6, x9
  b.lo  4f
  mov   x6, #0                    // wrap
4:
  cmp   x7, x9
  b.hs  3b
  add   x7, x7, #1
  b     3b
5:
  dsb   sy
  str   w6, [x4, #4]
  str   w7, [x4, #8]
  dc    civac, x4
  dsb   sy
  ret

HakiosSecEntryMarker:
  .asciz "\n[HAKIOS-UEFI] SEC: _ModuleEntryPoint reached (first instruction, MMU off)\n"
  .balign 4
