// SPDX-License-Identifier: BSD-2-Clause-Patent
// MT6897 (TB375FC) platform layer of the Mt6897Ufs port: the controller cold init that the generic ShengUfs core (RootQueue.h,
// RootCommands.h) does not do, because ShengUfs adopts a request list the firmware left running and our LK hands over HCE=0.
// Included inside the port's namespace after RootCommands.h; uses its primitives (read32, hostWrite, gHost, hostSubmit, ...).
//
// Sources (sequence only, no code copied from GPL files):
//   - HakiOS v14 bring-up, device-verified 2026-11-30 (xnu-hakios hakios/v14-ufs-init 84e0b00, pe_init.c HAKIOS-UFS-INIT).
//   - MT6897 vendor ufs-mediatek.c (mt6897-devs/android_kernel_device_modules_6.1 12b6f0b, GPL-2.0, reference only):
//     MTCMOS 0->1 at init, host reset via ufscfg_pdn, REF_CLK PRE/REQ/ACK/POST every time, VSx LPM off (SiP 0x80).
//     See notes/storage/compare-linux-mtk.md for file:line.
//   - power_mode_hs / change_pwr_mode: ported from billyham07/UniXNU-tb375fc cc4da0e package/Tb375fcDiag.c:280-338
//     (BSD-2-Clause-Patent, LICENSE.UniXNU-tb375fc), adapted to this port's UIC helper.

static constexpr uint64_t kMtkUfsHc = 0x112b0000ULL, kMtkUfsHcSize = 0x3000;
static constexpr uint64_t kMtkUfsPdn = 0x112bb000ULL;             // mediatek,mt6897-ufscfg_pdn (DT), host reset set/clear
static constexpr uint64_t kMtkSip = 0xc2000276ULL;                 // MTK_SIP_UFS_CONTROL
static constexpr uint64_t kSipDevReset = 2, kSipRefClk = 8, kSipVsxLpm = 0x80, kSipMtcmos = 0x200;
static constexpr unsigned kXoufs = 0x140, kRefclk = 0x144, kUecpa = 0x38;
static constexpr uint32_t kIsUccs = 1U << 10, kIsUe = 1U << 2, kIsUpms = 1U << 4;
static uintptr_t gPdn;
static OSSharedPtr<IOMemoryMap> gPdnMap;
static uint64_t gT0;

static uint64_t mtkMs (void) { uint64_t ns; absolutetime_to_nanoseconds (mach_absolute_time () - gT0, &ns); return ns / 1000000; }
#define MTKLOG(fmt, ...) IOLog ("K-ufs4: t=%llums " fmt "\n", mtkMs (), ##__VA_ARGS__)

static uint64_t mtkSip (uint64_t cmd, uint64_t a1, uint64_t a2)
{
  register uint64_t x0 __asm__ ("x0") = kMtkSip;
  register uint64_t x1 __asm__ ("x1") = cmd;
  register uint64_t x2 __asm__ ("x2") = a1;
  register uint64_t x3 __asm__ ("x3") = a2;
  __asm__ volatile ("smc #0" : "+r" (x0), "+r" (x1), "+r" (x2), "+r" (x3) : :
                    "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x16", "x17", "memory");
  return x0;
}

static bool mtkWait (unsigned offset, uint32_t mask, uint32_t value, unsigned ms)
{
  uint64_t deadline;
  clock_interval_to_deadline (ms, kMillisecondScale, &deadline);
  do {
    if ((read32 (gHost.hc, offset) & mask) == value) return true;
    IODelay (10);
  } while (mach_absolute_time () < deadline);
  return (read32 (gHost.hc, offset) & mask) == value;
}

// One UIC command (UFSHCI 5.6): 0 ok, 1 not ready, 2 no completion, 3 result code != 0 (in *val).
static uint32_t mtkUic (uint32_t cmd, uint32_t a1, uint32_t a2, uint32_t a3, uint32_t *val, unsigned ms)
{
  if (!mtkWait (0x30, 1U << 3, 1U << 3, 100)) return 1;            // HCS.UCRDY
  hostWrite (0x20, kIsUccs | kIsUe);
  hostWrite (0x94, a1); hostWrite (0x98, a2); hostWrite (0x9c, a3);
  hostWrite (0x90, cmd);
  if (!mtkWait (0x20, kIsUccs, kIsUccs, ms)) return 2;
  const uint32_t res = read32 (gHost.hc, 0x98) & 0xff;
  if (val) *val = res ? res : read32 (gHost.hc, 0x9c);
  hostWrite (0x20, kIsUccs);
  return res ? 3 : 0;
}
static uint32_t dmeGet (uint32_t attr, uint32_t *v) { return mtkUic (0x01, attr << 16, 0, 0, v, 100); }
static uint32_t dmeSet (uint32_t attr, uint32_t v) { uint32_t r; return mtkUic (0x02, attr << 16, 0, v, &r, 100); }
static uint32_t dmePeerGet (uint32_t attr, uint32_t *v) { return mtkUic (0x03, attr << 16, 0, 0, v, 100); }

// Vendor init, step 1 (mediatek,ufs-rtff-mtcmos): MTCMOS_CTRL(0) then (1), unconditionally.
static void mtkMtcmos (void)
{
  const uint64_t a = mtkSip (kSipMtcmos, 0, 0), b = mtkSip (kSipMtcmos, 1, 0);
  MTKLOG ("MTCMOS 0->1 sip=0x%llx/0x%llx", a, b);
}

// Vendor host reset: assert hci/crypto/unipro (ufscfg_pdn +0x48 bits 2..0), 100 us, deassert (+0x4c).
static void mtkHostReset (void)
{
  write32 (gPdn, 0x48, 7);
  __asm__ volatile ("dsb sy" ::: "memory");
  IODelay (100);
  write32 (gPdn, 0x4c, 7);
  __asm__ volatile ("dsb sy" ::: "memory");
  MTKLOG ("host reset (pdn 0x48/0x4c bits 2..0)");
}

// Vendor setup_ref_clk(on): SiP PRE, REFCLK_REQUEST, wait ACK==REQ (3 ms), 32 us, SiP POST. Always, even if LK left it on.
static void mtkRefclk (void)
{
  const uint64_t s1 = mtkSip (kSipRefClk, 1, 0);
  hostWrite (kRefclk, 1);
  uint32_t v = 0;
  for (unsigned i = 0; i < 300; ++i) { v = read32 (gHost.hc, kRefclk); if (((v >> 1) & 1) == (v & 1)) break; IODelay (10); }
  IODelay (32);
  const uint64_t s2 = mtkSip (kSipRefClk, 1, 1);
  MTKLOG ("refclk %s v=0x%x sip=0x%llx/0x%llx", (v & 3) == 3 ? "on (ack)" : "NO ACK", v, s1, s2);
}

static void mtkDeviceReset (void)
{
  const uint64_t a = mtkSip (kSipDevReset, 0, 0);
  IODelay (15);
  const uint64_t b = mtkSip (kSipDevReset, 1, 0);
  IOSleep (15);
  MTKLOG ("device reset sip=0x%llx/0x%llx", a, b);
}

static bool mtkHce (void)
{
  if (read32 (gHost.hc, 0x34) & 1) {
    hostWrite (0x34, 0);
    if (!mtkWait (0x34, 1, 0, 10)) { MTKLOG ("HCE did not clear"); return false; }
  }
  hostWrite (kXoufs, read32 (gHost.hc, kXoufs) | 0x80);            // XOUFS_CTRL bit 7 (CLK_CG early)
  hostWrite (0x34, 1);
  IODelay (1000);
  if (!mtkWait (0x34, 1, 1, 50)) { MTKLOG ("HCE did not set hcs=0x%x", read32 (gHost.hc, 0x30)); return false; }
  return true;
}

// Pre-link DMEs (vendor link_startup_notify PRE_CHANGE), DME_LINKSTARTUP, then the post-link UniPro clock gating.
static bool mtkLink (void)
{
  uint32_t v = 0, r = dmeSet (0xd0a8, 0);                          // VS_UNIPROPOWERDOWNCONTROL
  r = r << 4 | dmeSet (0x155e, 0);                                  // PA_LOCAL_TX_LCC_ENABLE
  r = r << 4 | dmeGet (0xd0a6, &v);                                 // VS_SAVEPOWERCONTROL
  r = r << 4 | dmeSet (0xd0a6, v & ~(1U << 6));
  if (r) { MTKLOG ("pre-link DME rc=0x%x", r); return false; }
  r = mtkUic (0x16, 0, 0, 0, &v, 500);
  if (r || !(read32 (gHost.hc, 0x30) & 1)) { MTKLOG ("DME_LINKSTARTUP rc=%u res=0x%x hcs=0x%x", r, v, read32 (gHost.hc, 0x30)); return false; }
  uint32_t d = 0;
  r = dmeGet (0xd0a6, &v);
  r = r << 4 | dmeSet (0xd0a6, v | 1U | (1U << 2) | (1U << 3));
  r = r << 4 | dmeGet (0xd0a1, &d);                                 // VS_DEBUGCLOCKENABLE
  r = r << 4 | dmeSet (0xd0a1, d & ~(1U << 5));
  MTKLOG ("link up hcs=0x%x post-link CG rc=0x%x", read32 (gHost.hc, 0x30), r);
  return true;
}

// ---- billyham07 Tb375fcDiag.c:290-338 (power_mode_hs, change_pwr_mode), adapted -------------------------------------
static int mtkChangePwrMode (uint32_t mode)
{
  hostWrite (0x20, kIsUpms);
  const uint32_t e = dmeSet (0x1571, mode);                         // PA_PWRMODE
  if (e) return 100 + int (e);
  if (!mtkWait (0x20, kIsUpms, kIsUpms, 500)) return -3;
  hostWrite (0x20, kIsUpms);
  const uint32_t upmcrs = (read32 (gHost.hc, 0x30) >> 8) & 7;
  return upmcrs == 1 ? 0 : 200 + int (upmcrs);
}
static int mtkPowerModeHs (uint32_t lanesTx, uint32_t lanesRx, uint32_t gear)
{
  static const unsigned sync[] = { 0x1552, 0x1554, 0x1556, 0x15d0, 0x15d6 };
  static const unsigned user[] = { 0x15b0, 0x15b1, 0x15b2, 0x15b3, 0x15b4, 0x15b5, 0xd041, 0xd042, 0xd043 };
  static const uint32_t userv[] = { 8191, 65535, 32767, 8191, 65535, 32767, 8191, 65535, 32767 };
  uint32_t e;
#define S(a, v) do { if ((e = dmeSet ((a), (v)))) return int (((a) << 8) | (e & 255)); } while (0)
  for (unsigned i = 0; i < 5; i++) {
    uint32_t v = 0;
    if (!dmeGet (sync[i], &v) && v < 0x48) S (sync[i], 0x48);
  }
  S (0x1569, 1); S (0x1568, 1); S (0x1584, 1); S (0x1583, 1);
  S (0x1560, lanesTx); S (0x1580, lanesRx); S (0x156a, 2); S (0x15d4, 3);
  for (unsigned i = 0; i < 9; i++) S (user[i], userv[i]);
  int r = mtkChangePwrMode (0x44);                                  // HS-G1B FASTAUTO (mediatek,ufs-pmc-via-fastauto)
  if (r) return 0x10000 | (r & 0xffff);
  S (0x15d4, gear >= 4 ? 1 : 3);                                    // PA_TXHSADAPTTYPE: INITIAL for G4+
  S (0x1583, gear); S (0x1580, lanesRx); S (0x1584, 1);
  S (0x1568, gear); S (0x1560, lanesTx); S (0x1569, 1); S (0x156a, 2);
  for (unsigned i = 0; i < 9; i++) S (user[i], userv[i]);
  r = mtkChangePwrMode (0x11);                                      // FAST
  if (r) return 0x20000 | (r & 0xffff);
#undef S
  return 0;
}
// ---- end of the billyham07 port ------------------------------------------------------------------------------------

// QUERY SET FLAG (UFS 3.1 10.7.8, opcode 0x06, function 0x81) on slot 0; the read side is RootCommands.h hostQueryRead (0x05).
static IOReturn mtkSetFlag (uint8_t idn)
{
  const UfsSlot slot = ufsSlot (0);
  if (!hostClearUcd (slot)) return kIOReturnNotReady;
  slot.ucd[0] = 0x16; slot.ucd[3] = 1; slot.ucd[5] = 0x81; slot.ucd[12] = 0x06; slot.ucd[13] = idn;
  uint32_t ocs = 0xf;
  IOReturn status = hostSubmit (slot, 0, 0, 200000, &ocs);
  if (status != kIOReturnSuccess) return status;
  status = hostResponseHeader (slot, 0x36, 0, 1);
  if (status != kIOReturnSuccess) return status;
  return slot.ucd[kRspOffset + 6] ? kIOReturnError : kIOReturnSuccess;
}

// Controller and link up to an operational request list. The queue start itself is RootQueue.h's hostStartQueue.
static bool mtkColdInit (const char **why)
{
  gT0 = mach_absolute_time ();
  MTKLOG ("cold init: cap=0x%x ver=0x%x hce=0x%x hcs=0x%x xoufs=0x%x refclk=0x%x", read32 (gHost.hc, 0), read32 (gHost.hc, 8),
          read32 (gHost.hc, 0x34), read32 (gHost.hc, 0x30), read32 (gHost.hc, kXoufs), read32 (gHost.hc, kRefclk));
  if (read32 (gHost.hc, 0x300) & 1) { *why = "MCQ enabled"; return false; }   // CONFIG bit 0: legacy doorbell only
  hostWrite (0x24, 0);
  hostWrite (0x20, read32 (gHost.hc, 0x20));
  mtkMtcmos ();
  mtkHostReset ();
  mtkRefclk ();
  mtkDeviceReset ();
  for (unsigned t = 0; t < 3; ++t) {
    if (!mtkHce ()) { *why = "HCE"; return false; }
    if (mtkLink ()) return true;
    MTKLOG ("link startup try %u failed is=0x%x", t, read32 (gHost.hc, 0x20));
  }
  *why = "link startup";
  return false;
}

// The task management list must exist and run for HCS/RSR readiness (UFSHCI 5.3); it stays empty (no TM is issued).
static IOBufferMemoryDescriptor *gTmList;
static bool mtkStartTaskList (const char **why)
{
  IOBufferMemoryDescriptor *tm = IOBufferMemoryDescriptor::inTaskWithOptions (kernel_task,
    static_cast<IOOptionBits> (kIODirectionInOut) | static_cast<IOOptionBits> (kIOMemoryPhysicallyContiguous) |
    static_cast<IOOptionBits> (kIOMemoryMapperNone), 4096, 4096);
  if (!tm) { *why = "task list allocation"; return false; }
  bzero (tm->getBytesNoCopy (), 4096);
  cacheCivac (tm->getBytesNoCopy (), 4096);
  const uint64_t pa = tm->getPhysicalSegment (0, nullptr, kIOMemoryMapperNone);
  gTmList = tm;
  hostWrite (0x70, uint32_t (pa)); hostWrite (0x74, uint32_t (pa >> 32));
  hostWrite (0x80, 1);                                              // UTMRLRSR
  return true;
}

// After NOP and fDeviceInit: device descriptor, Samsung quirk, HS gear (billyham07 sequence), VSx LPM off.
static void mtkDeviceSetup (void)
{
  uint8_t desc[0x60] = {};
  uint32_t got = 0;
  uint16_t manufacturer = 0, spec = 0;
  if (hostQueryReadDesc (0, 0, desc, sizeof (desc), &got) == kIOReturnSuccess && got >= 0x1a) {
    manufacturer = uint16_t (desc[0x18] << 8 | desc[0x19]);
    spec = uint16_t (desc[0x10] << 8 | desc[0x11]);
  }
  MTKLOG ("device descriptor len=%u manufacturer=0x%x spec=0x%x", got, manufacturer, spec);
  if (manufacturer == 0x1ce) {                                       // Samsung: vendor apply_dev_quirks
    const uint32_t r = dmeSet (0x15a8, 6) << 4 | dmeSet (0x15a7, 10);   // PA_TACTIVATE, PA_HIBERN8TIME
    MTKLOG ("Samsung quirk PA_TACTIVATE=6 PA_HIBERN8TIME=10 rc=0x%x", r);
  }
  uint32_t keepPwm = 0;
  PE_parse_boot_argn ("hakios-ufs-pwm", &keepPwm, sizeof (keepPwm));
  uint32_t mode = 0, ctx = 0, crx = 0, maxg = 0, peer = 0;
  uint32_t r = dmeGet (0x1571, &mode);
  r = r << 4 | dmeGet (0x1561, &ctx);                               // PA_CONNECTEDTXDATALANES
  r = r << 4 | dmeGet (0x1581, &crx);                               // PA_CONNECTEDRXDATALANES
  r = r << 4 | dmeGet (0x1587, &maxg);                              // PA_MAXRXHSGEAR
  r = r << 4 | dmePeerGet (0x1587, &peer);
  if (!keepPwm && !r && mode == 0x55 && ctx && crx && ctx <= 2 && crx <= 2 && maxg && peer) {
    uint32_t gear = maxg < peer ? maxg : peer;
    if (gear > 4) gear = 4;
    const int hs = mtkPowerModeHs (ctx, crx, gear);
    if (hs) MTKLOG ("HS switch FAILED 0x%x: staying in PWM", hs);
  } else {
    MTKLOG ("HS switch skipped (pwm=%u rc=0x%x mode=0x%x lanes=%u/%u gear=%u/%u)", keepPwm, r, mode, ctx, crx, maxg, peer);
  }
  uint32_t tx = 0, rx = 0, ltx = 0, lrx = 0, pm = 0;
  dmeGet (0x1568, &tx); dmeGet (0x1583, &rx); dmeGet (0x1560, &ltx); dmeGet (0x1580, &lrx); dmeGet (0x1571, &pm);
  MTKLOG ("link now: pwrmode=0x%x gear tx/rx=%u/%u lanes tx/rx=%u/%u hcs=0x%x", pm, tx, rx, ltx, lrx, read32 (gHost.hc, 0x30));
  hostWrite (0x20, read32 (gHost.hc, 0x20) & (kIsUccs | kIsUpms | kIsUe));
  if (spec) {
    const uint64_t s = mtkSip (kSipVsxLpm, 1, spec);                // DEVICE_PWR_CTRL: keep VCCQ out of HW LPM
    MTKLOG ("VSx LPM off sip=0x%llx", s);
  }
}
