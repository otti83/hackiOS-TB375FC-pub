/** @file
  HakiOS stage 2 v7 (TB375FC): HakiosEbs.efi, a UEFI boot-service driver loaded from the payload by UniXNU.efi
  (unixnu.toml driver, before the menu). It does nothing until ExitBootServices: DarwinBoot calls it for the
  XNU entry only, right before DarwinEnter paints the green band, cleans the kernel window, turns the MMU off and
  branches to the kernel (K1). Its EVT_SIGNAL_EXIT_BOOT_SERVICES callback:

  1. arms the MT6897 TOPRGU watchdog (0x1c00a000) with exactly the store sequence of the kernel's K1 and of the
     loader's fbdiag that reset this tablet on 2026-11-27 (LENGTH 31 s, RESTART, MODE key|0x80|EN; checked byte for
     byte by tests/wdt_sequence_test.py). A hang anywhere from here (DarwinEnter, the kernel entry, XNU) ends in a
     watchdog reset unless the kernel takes over (K1 re-arms it, the kernel kicks it, a deliberate stop turns it off).
  2. writes "[HAKIOS-EBS] ..." into the Linux ramoops PMSG ring at 0x480f0000 (the same append rule and cache
     maintenance as the FD's RamoopsSerialPortLib), and
  3. draws one text line (XNU's 8x16 iso_font at 2x, green) in the first row of the left column of the kernel's
     screen log (x 16, y 380), which the kernel never overwrites.

  Nothing here talks to anything but TOPRGU, the ring and the framebuffer. No boot service is used in the callback.
  Apple-derived (the iso_font bitmap is compiled in): stays in UniXNU-Build and stage2-out, never published.
**/
#include <Uefi.h>
#include <Protocol/GraphicsOutput.h>

#include "iso_font.c"           /* xnu osfmk/console/iso_font.c: unsigned char iso_font[256 * 16] */

#define RING_PA      0x480f0000UL
#define RING_BYTES   0x80000u
#define RING_SIG     0x43474244u    /* "DBGC" */
#define TEXT_TOP     380u
#define GREEN        0xFF00FF00u
#define BLACK        0xFF000000u

static volatile UINT8  *mFb;
static UINT32          mWidth, mHeight, mPitch;    /* pitch in pixels */
static EFI_EVENT       mEvent;

/* The arm sequence, instruction for instruction the kernel's K1 (start.s): x9 = TOPRGU, LENGTH, RESTART, MODE, dsb. */
static void
ArmWatchdog (void)
{
  __asm__ volatile (
    "movz x9, #0xa000\n\t"
    "movk x9, #0x1c00, lsl #16\n\t"
    "movz w10, #0xf808\n\t"
    "str w10, [x9, #4]\n\t"
    "movz w10, #0x1971\n\t"
    "str w10, [x9, #8]\n\t"
    "movz w10, #0x0081\n\t"
    "movk w10, #0x2200, lsl #16\n\t"
    "str w10, [x9]\n\t"
    "dsb sy\n\t"
    ::: "x9", "x10", "memory");
}

static void
CleanLine (UINTN Address)
{
  __asm__ volatile ("dc civac, %0" :: "r" (Address & ~(UINTN)63) : "memory");
}

static void
RingPuts (const char *s)
{
  volatile UINT32 *Hdr  = (volatile UINT32 *)RING_PA;
  volatile UINT8  *Data = (volatile UINT8 *)(RING_PA + 12);
  UINT32          Cap   = RING_BYTES - 12;
  UINT32          At    = Hdr[1];
  UINT32          Size  = Hdr[2];

  if ((Hdr[0] != RING_SIG) || (Size > Cap) || (At > Size) || (At >= Cap)) {
    Hdr[0] = RING_SIG;
    At     = 0;
    Size   = 0;
  }
  for ( ; *s; s++) {
    Data[At] = (UINT8)*s;
    CleanLine ((UINTN)&Data[At]);
    At = (At + 1 == Cap) ? 0 : At + 1;
    if (Size < Cap) {
      Size++;
    }
  }
  __asm__ volatile ("dsb sy" ::: "memory");
  Hdr[1] = At;
  Hdr[2] = Size;
  __asm__ volatile ("dsb sy" ::: "memory");
  CleanLine ((UINTN)Hdr);
  __asm__ volatile ("dsb sy" ::: "memory");
}

static void
DrawLine (const char *s)
{
  UINT32  Max, Width, x, y, r, k, c;

  if ((mFb == NULL) || (mHeight < TEXT_TOP + 64) || (mWidth < 640)) {
    return;
  }
  Width = mWidth / 2 - 32;
  Max   = Width / 16;
  for (y = TEXT_TOP; y < TEXT_TOP + 32; y++) {
    volatile UINT32 *Row = (volatile UINT32 *)(mFb + (UINT64)y * mPitch * 4) + 16;
    for (x = 0; x < Width; x++) {
      Row[x] = BLACK;
    }
  }
  for (x = 16; *s && Max; s++, Max--, x += 16) {
    const unsigned char *g = &iso_font[(unsigned char)*s * 16];
    for (r = 0; r < 16; r++) {
      for (k = 0; k < 2; k++) {
        volatile UINT32 *p = (volatile UINT32 *)(mFb + (UINT64)(TEXT_TOP + r * 2 + k) * mPitch * 4) + x;
        for (c = 0; c < 8; c++) {
          UINT32 v = ((g[r] >> c) & 1) ? GREEN : BLACK;
          p[2 * c]     = v;
          p[2 * c + 1] = v;
        }
      }
    }
  }
  for (y = TEXT_TOP; y < TEXT_TOP + 32; y++) {
    UINTN Start = (UINTN)(mFb + (UINT64)y * mPitch * 4 + 16 * 4);
    for (UINTN a = Start; a < Start + (UINTN)Width * 4; a += 64) {
      CleanLine (a);
    }
  }
  __asm__ volatile ("dsb sy" ::: "memory");
}

static VOID EFIAPI
OnExitBootServices (IN EFI_EVENT Event, IN VOID *Context)
{
  ArmWatchdog ();
  RingPuts ("[HAKIOS-EBS] ExitBootServices: TOPRGU watchdog armed (31 s, fbdiag 2026-11-27 sequence); next: DarwinEnter green band, kernel K1\n");
  DrawLine ("EBS: watchdog armed 31 s; next DarwinBoot green band -> kernel K1 (blue)");
}

EFI_STATUS EFIAPI
EfiMain (IN EFI_HANDLE ImageHandle, IN EFI_SYSTEM_TABLE *SystemTable)
{
  EFI_GUID                      GopGuid = EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID;
  EFI_GRAPHICS_OUTPUT_PROTOCOL  *Gop    = NULL;
  EFI_BOOT_SERVICES             *Bs     = SystemTable->BootServices;
  EFI_STATUS                    Status;

  if (!EFI_ERROR (Bs->LocateProtocol (&GopGuid, NULL, (VOID **)&Gop)) && (Gop != NULL) && (Gop->Mode != NULL) &&
      (Gop->Mode->Info != NULL) && (Gop->Mode->FrameBufferBase != 0))
  {
    mFb     = (volatile UINT8 *)(UINTN)Gop->Mode->FrameBufferBase;
    mWidth  = Gop->Mode->Info->HorizontalResolution;
    mHeight = Gop->Mode->Info->VerticalResolution;
    mPitch  = Gop->Mode->Info->PixelsPerScanLine;
  }
  Status = Bs->CreateEvent (EVT_SIGNAL_EXIT_BOOT_SERVICES, TPL_NOTIFY, OnExitBootServices, NULL, &mEvent);
  return Status;     /* EFI_SUCCESS keeps a boot-service driver resident */
}
