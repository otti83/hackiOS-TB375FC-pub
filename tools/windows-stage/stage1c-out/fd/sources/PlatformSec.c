/**
  Copyright (c) 2011-2012, ARM Limited. All rights reserved.
  SPDX-License-Identifier: BSD-2-Clause-Patent

  HakiOS stage 1c: PlatformInitialize (called from SecEntry before SecMain) starts the
  ramoops log (SerialPortInitialize of the SEC SerialPortLib writes the boot banner) and
  writes progress markers around the watchdog disable.
**/

#include <Library/IoLib.h>
#include <Library/MemoryMapHelperLib.h>
#include <Library/PlatformSecLib.h>
#include <Library/SerialPortLib.h>

#include "PlatformRegisters.h"

STATIC
VOID
SecMarker (
  IN CONST CHAR8  *Text
  )
{
  UINTN  Length;

  for (Length = 0; Text[Length] != '\0'; Length++) {
  }

  SerialPortWrite ((UINT8 *)Text, Length);
}

VOID
DisableWatchDogTimer ()
{
  EFI_STATUS                   Status;
  EFI_MEMORY_REGION_DESCRIPTOR WDogRegion;

  // Locate "WatchDog Timer" Memory Region
  Status = LocateMemoryRegionByName ("WatchDog Timer", &WDogRegion);
  if (EFI_ERROR (Status)) {
    SecMarker ("[HAKIOS-UEFI] SEC: no \"WatchDog Timer\" region, watchdog left alone\n");
    return;
  }

  // Disable WatchDog Timer
  MmioWrite32 (WDogRegion.Address, WDT_MODE_KEY);
}

VOID
PlatformInitialize ()
{
  // Start the ramoops log: header check + boot banner (once per FD start)
  SerialPortInitialize ();
  SecMarker ("[HAKIOS-UEFI] SEC: PlatformInitialize (vectors set), disabling watchdog at 0x1c00a000\n");

  // Disable WatchDog Timer
  DisableWatchDogTimer ();
  SecMarker ("[HAKIOS-UEFI] SEC: watchdog disabled, entering SecMain\n");
}
