/** @file
  TB375FC (HakiOS stage 1c) SerialPortLib: every DEBUG / serial byte is appended to the
  Linux ramoops PMSG zone in DRAM, so that a reset at any point keeps what was written and
  Android can read it back from /sys/fs/pstore/pmsg-ramoops-0.

  Ring layout = Linux fs/pstore/ram_core.c struct persistent_ram_buffer with ecc 0:
    0x480F0000  u32 sig   = 0x43474244 ("DBGC", PERSISTENT_RAM_SIG)
    0x480F0004  u32 start = next write offset into data[]
    0x480F0008  u32 size  = bytes in use, saturates at the capacity
    0x480F000C  data[0x80000 - 12]
  This is the same layout as our loader's struct ramoops_hdr (loader/mtkdbg.h) and
  pmsgreq.h's ring reader. A header that Linux would reject (wrong sig, size > cap,
  start > size) or start >= cap is re-initialised to an empty ring; a valid one is
  appended to (persistent_ram_write semantics: data at start, start = (start+1) % cap,
  size = min(size+1, cap)).

  Durability: every written byte's cache line and the header line are cleaned and
  invalidated to the point of coherency (dc civac) followed by dsb sy. The region is
  also mapped uncached by MemoryMapLib ("PStore", UNCACHED_UNBUFFERED) once the MMU is
  on, and with the MMU off (SEC before MemoryPeim) data accesses are non-cacheable
  anyway. All accesses are volatile byte or aligned 32-bit, so they are legal on
  Device memory (MMU off) as well.

  No PrintLib/BaseLib/DebugLib/CacheMaintenanceLib dependency on purpose: DebugLib sits
  on top of this library, so pulling any of them in would create a library cycle and,
  worse, a recursive ASSERT path inside the log writer.

  RamoopsSerialPortLibSec.c builds the same code with TB375FC_RAMOOPS_SEC = 1: the SEC
  instance writes the boot banner with a boot counter exactly once per FD start.

  SPDX-License-Identifier: BSD-2-Clause-Patent
**/

#include <Base.h>
#include <Library/SerialPortLib.h>

#include "Tb375fcRamoops.h"

#ifndef TB375FC_RAMOOPS_SEC
#define TB375FC_RAMOOPS_SEC  0
#endif

typedef struct {
  UINT32    Sig;
  UINT32    Start;
  UINT32    Size;
} TB375FC_RAMOOPS_HEADER;

#define RING_HDR   ((volatile TB375FC_RAMOOPS_HEADER *)(UINTN)TB375FC_RAMOOPS_PMSG_BASE)
#define RING_DATA  ((volatile UINT8 *)(UINTN)(TB375FC_RAMOOPS_PMSG_BASE + sizeof (TB375FC_RAMOOPS_HEADER)))
#define RING_CAP   ((UINT32)(TB375FC_RAMOOPS_PMSG_SIZE - sizeof (TB375FC_RAMOOPS_HEADER)))

STATIC
UINTN
RamoopsLineSize (
  VOID
  )
{
  UINT64  Ctr;

  __asm__ volatile ("mrs %0, ctr_el0" : "=r" (Ctr));
  return (UINTN)4 << ((Ctr >> 16) & 0xF);      // CTR_EL0.DminLine, in bytes
}

STATIC
VOID
RamoopsCleanLine (
  IN UINTN  Address
  )
{
  __asm__ volatile ("dc civac, %0" : : "r" (Address) : "memory");
}

STATIC
VOID
RamoopsBarrier (
  VOID
  )
{
  __asm__ volatile ("dsb sy" : : : "memory");
}

STATIC
BOOLEAN
RamoopsHeaderValid (
  IN UINT32  Sig,
  IN UINT32  Start,
  IN UINT32  Size
  )
{
  return (BOOLEAN)(Sig == TB375FC_RAMOOPS_SIG && Size <= RING_CAP && Start <= Size && Start < RING_CAP);
}

/**
  Make sure the header is one Linux accepts; re-initialise it to an empty ring otherwise.
**/
STATIC
VOID
RamoopsEnsureHeader (
  VOID
  )
{
  if (RamoopsHeaderValid (RING_HDR->Sig, RING_HDR->Start, RING_HDR->Size)) {
    return;
  }

  RING_HDR->Start = 0;
  RING_HDR->Size  = 0;
  RING_HDR->Sig   = TB375FC_RAMOOPS_SIG;
  RamoopsBarrier ();
  RamoopsCleanLine ((UINTN)RING_HDR);
  RamoopsBarrier ();
}

STATIC
UINTN
RamoopsAppend (
  IN CONST UINT8  *Buffer,
  IN UINTN        Count
  )
{
  UINT32  Start;
  UINT32  Size;
  UINTN   Line;
  UINTN   Index;
  UINTN   Address;

  if ((Buffer == NULL) || (Count == 0)) {
    return 0;
  }

  RamoopsEnsureHeader ();
  Line  = RamoopsLineSize ();
  Start = RING_HDR->Start;
  Size  = RING_HDR->Size;

  for (Index = 0; Index < Count; Index++) {
    Address            = (UINTN)&RING_DATA[Start];
    RING_DATA[Start]   = Buffer[Index];
    //
    // Clean the line when the write leaves it: at a line end, at the ring end, and
    // after the last byte of this call.
    //
    if ((((Address + 1) & (Line - 1)) == 0) || (Start + 1 == RING_CAP) || (Index + 1 == Count)) {
      RamoopsCleanLine (Address);
    }

    Start = (Start + 1 == RING_CAP) ? 0 : Start + 1;
    if (Size < RING_CAP) {
      Size++;
    }
  }

  RamoopsBarrier ();                 // data reaches PoC before the header says it exists
  RING_HDR->Start = Start;
  RING_HDR->Size  = Size;
  RamoopsBarrier ();
  RamoopsCleanLine ((UINTN)RING_HDR);
  RamoopsBarrier ();
  return Count;
}

#if TB375FC_RAMOOPS_SEC

//
// Non-zero initialiser: keeps the flag in .data, which is part of the SEC image the FD
// carries (XIP in RAM at 0x40000000), so it is reliably 1 at every FD start.
//
STATIC volatile UINT32  mBannerPending = 1;

STATIC CONST CHAR8  mBannerTag[] = TB375FC_RAMOOPS_BANNER_TAG;    // "[HAKIOS-UEFI] boot #"

/**
  Boot counter = 1 + the largest "[HAKIOS-UEFI] boot #<n>" found in the live ring bytes,
  read in logical order (data[start..size) then data[0..start) when the ring is full),
  so a banner split across the ring end is still found.
**/
STATIC
UINT32
RamoopsNextBootNumber (
  VOID
  )
{
  UINT32  Start;
  UINT32  Size;
  UINT32  First;
  UINT32  Logical;
  UINT32  Matched;
  UINT32  Max;
  UINT32  Value;
  UINT32  Digits;
  UINT8   Byte;
  UINT32  TagLength;

  Start = RING_HDR->Start;
  Size  = RING_HDR->Size;
  First = (Size == RING_CAP) ? Start : 0;

  TagLength = sizeof (mBannerTag) - 1;
  Matched   = 0;
  Max       = 0;
  Value     = 0;
  Digits    = 0;

  for (Logical = 0; Logical < Size; Logical++) {
    Byte = RING_DATA[(First + Logical) % RING_CAP];
    if (Matched == TagLength) {
      if ((Byte >= '0') && (Byte <= '9') && (Digits < 9)) {
        Value = Value * 10 + (Byte - '0');
        Digits++;
        continue;
      }

      if ((Digits != 0) && (Value > Max)) {
        Max = Value;
      }

      Matched = 0;
      Value   = 0;
      Digits  = 0;
    }

    if (Byte == (UINT8)mBannerTag[Matched]) {
      Matched++;
    } else {
      Matched = (Byte == (UINT8)mBannerTag[0]) ? 1 : 0;
    }
  }

  if ((Matched == TagLength) && (Digits != 0) && (Value > Max)) {
    Max = Value;
  }

  return Max + 1;
}

STATIC
VOID
RamoopsPutString (
  IN CONST CHAR8  *String
  )
{
  UINTN  Length;

  for (Length = 0; String[Length] != '\0'; Length++) {
  }

  RamoopsAppend ((CONST UINT8 *)String, Length);
}

STATIC
VOID
RamoopsWriteBanner (
  VOID
  )
{
  CHAR8   Number[12];
  UINTN   Index;
  UINT32  Value;
  CHAR8   Reversed[12];
  UINTN   Count;

  Value = RamoopsNextBootNumber ();
  Count = 0;
  do {
    Reversed[Count++] = (CHAR8)('0' + Value % 10);
    Value            /= 10;
  } while (Value != 0 && Count < sizeof (Reversed));

  for (Index = 0; Index < Count; Index++) {
    Number[Index] = Reversed[Count - 1 - Index];
  }

  Number[Count] = '\0';

  RamoopsPutString ("\n" TB375FC_RAMOOPS_BANNER_TAG);
  RamoopsPutString (Number);
  RamoopsPutString (" -- TB375FC UEFI logging FD (stage 1c), DEBUG build " __DATE__ " " __TIME__ "\n");
}

#endif

RETURN_STATUS
EFIAPI
SerialPortInitialize (
  VOID
  )
{
  RamoopsEnsureHeader ();
 #if TB375FC_RAMOOPS_SEC
  if (mBannerPending != 0) {
    mBannerPending = 0;
    RamoopsWriteBanner ();
  }

 #endif
  return RETURN_SUCCESS;
}

UINTN
EFIAPI
SerialPortWrite (
  IN UINT8  *Buffer,
  IN UINTN  NumberOfBytes
  )
{
  return RamoopsAppend (Buffer, NumberOfBytes);
}

UINTN
EFIAPI
SerialPortRead (
  OUT UINT8  *Buffer,
  IN  UINTN  NumberOfBytes
  )
{
  return 0;
}

BOOLEAN
EFIAPI
SerialPortPoll (
  VOID
  )
{
  return FALSE;
}

RETURN_STATUS
EFIAPI
SerialPortSetControl (
  IN UINT32  Control
  )
{
  return RETURN_UNSUPPORTED;
}

RETURN_STATUS
EFIAPI
SerialPortGetControl (
  OUT UINT32  *Control
  )
{
  return RETURN_UNSUPPORTED;
}

RETURN_STATUS
EFIAPI
SerialPortSetAttributes (
  IN OUT UINT64              *BaudRate,
  IN OUT UINT32              *ReceiveFifoDepth,
  IN OUT UINT32              *Timeout,
  IN OUT EFI_PARITY_TYPE     *Parity,
  IN OUT UINT8               *DataBits,
  IN OUT EFI_STOP_BITS_TYPE  *StopBits
  )
{
  return RETURN_UNSUPPORTED;
}
