// SPDX-License-Identifier: BSD-2-Clause-Patent
// Mt6897Ufs: the UniXNU ShengUfs UFS transport ported to MT6897 (TB375FC). Read-only, except (v16, S3, hakios-ufs=5) one
// write window opened through ShengUfs hostStoreOpen and enforced by its hostWrite4k (RootCommands.h).
//
// Layout (see PORTING.md):
//   generic UFSHCI core  RootTransportLayout.h RootQueue.h TransferPoll.h CompletionWait.h RootCommands.h RootDiagnostics.h
//                        unchanged copies of UniXNU/ShengUfs 02a67a7 (BSD-2-Clause, LICENSE.ShengUfs)
//   port glue            this file: the primitives those headers ask the port for (MMIO, cache maintenance, completion waits, the
//                        interrupt, DMA reachability), taken from ShengUfs NativeUfs.cpp 02a67a7 with the SM8550 SMMU, GCC, DPU and
//                        Wi-Fi code removed and the interrupt moved to INTID 200 (GIC SPI 168, DT ufshci@112b0000)
//   MT6897 platform      Mt6897UfsPlatform.h (cold init, HS gear, VSx)
//   IOKit block device   Mt6897UfsBlock.cpp (late-registered IOBlockStorageDevice, billyham07 recipe)
//
// Runtime class NativeUfs is kept (UniXNU catalog identifier of ShengUfs; CONFIG_XNU_NATIVE_UFS installs its personalities).
// It starts only with the boot-arg hakios-ufs=4 or 5, attached to the platform root, and never publishes anything itself.

#include <IOKit/IOService.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOLib.h>
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IODeviceMemory.h>
#include <libkern/c++/OSData.h>
#include <libkern/c++/OSString.h>
#include <libkern/libkern.h>
#include <libkern/crypto/sha2.h>                                   // v17: SHNGROOT manifest hash (ShengUfs RootLayout.h)
#include <pexpert/pexpert.h>
#include <kern/thread.h>
#include <kern/thread_call.h>
#include <kern/sched_prim.h>
extern "C" {
#include <kern/ast.h>   // ast_pending: no C linkage block of its own (as ShengUfs NativeUfs.cpp:31-33)
}
#include <kern/clock.h>
#include <machine/machine_routines.h>
#include <sys/param.h>
#include "TransferPoll.h"
#include "CompletionWait.h"
#include "RootDiagnostics.h"

static UfsRootDiagnostics gRootDiagnostic;
static bool gRootDiagnosticEnabled = true;

static uint32_t read32 (uintptr_t base, unsigned offset) { return *reinterpret_cast<volatile uint32_t *> (base + offset); }
static void write32 (uintptr_t base, unsigned offset, uint32_t value) { *reinterpret_cast<volatile uint32_t *> (base + offset) = value; }

static uintptr_t mapPhys (uint64_t phys, uint64_t length, OSSharedPtr<IOMemoryMap> &keep)
{
  IODeviceMemory *memory = IODeviceMemory::withRange (phys, length);
  if (!memory) return 0;
  keep = OSSharedPtr<IOMemoryMap> (memory->map (kIOMapAnywhere | kIOMapInhibitCache), OSNoRetain);
  memory->release ();
  return keep ? static_cast<uintptr_t> (keep->getVirtualAddress ()) : 0;
}

extern "C" {
volatile uint64_t native_ufs_irqs = 0, native_ufs_irq_sleeps = 0;
volatile uint32_t native_ufs_irq_mode = 0, native_ufs_slots = 0;
}

namespace {
#include "RootTransportLayout.h"

// ---- port primitives (ShengUfs NativeUfs.cpp:924-1002, SMMU fields removed) ---------------------------------------
struct UfsHost {
  OSSharedPtr<IOMemoryMap> hcMap;
  uintptr_t hc;
  IOBufferMemoryDescriptor *dma;
  uint8_t *virt;
  uint64_t phys;
  uint32_t dmaBytes;
  IOLock *lock;
  bool ready;
  bool poisoned = false;
};
UfsHost gHost = { OSSharedPtr<IOMemoryMap> (), 0, nullptr, nullptr, 0, 0, nullptr, false };

static IOReturn recordTransport (IOReturn result, uint32_t ocs)
{
  gRootDiagnostic.result = static_cast<uint32_t> (result);
  gRootDiagnostic.ocs = ocs;
  if (result != kIOReturnSuccess && gRootDiagnosticEnabled && gHost.hc) {
    gRootDiagnostic.hcs = read32 (gHost.hc, 0x30);
    gRootDiagnostic.hce = read32 (gHost.hc, 0x34);
    gRootDiagnostic.doorbell = read32 (gHost.hc, 0x58);
    gRootDiagnostic.interrupt = read32 (gHost.hc, 0x20);
    gRootDiagnostic.list = uint64_t (read32 (gHost.hc, 0x50)) | (uint64_t (read32 (gHost.hc, 0x54)) << 32);
    gRootDiagnostic.runStop = read32 (gHost.hc, 0x60);
    gRootDiagnostic.ahit = read32 (gHost.hc, 0x18);
    for (unsigned i = 0; i < 5; ++i) gRootDiagnostic.uic[i] = read32 (gHost.hc, 0x38 + 4 * i);
  }
  return result;
}

static void cacheCivac (const void *start, size_t length)
{
  uintptr_t address = reinterpret_cast<uintptr_t> (start) & ~uintptr_t (63);
  uintptr_t end = reinterpret_cast<uintptr_t> (start) + length;
  for (; address < end; address += 64) __asm__ volatile ("dc civac, %0" :: "r" (address) : "memory");
  __asm__ volatile ("dsb sy" ::: "memory");
}

static void cacheInvalidate (const void *start, size_t length)
{
  __asm__ volatile ("dsb sy" ::: "memory");
  uintptr_t address = reinterpret_cast<uintptr_t> (start);
  for (uintptr_t end = address + length; address < end; address += 64) __asm__ volatile ("dc ivac, %0" :: "r" (address) : "memory");
  __asm__ volatile ("dsb sy" ::: "memory");
}

static void hostWrite (unsigned offset, uint32_t value)
{
  __asm__ volatile ("dsb sy" ::: "memory");
  write32 (gHost.hc, offset, value);
  __asm__ volatile ("dsb sy" ::: "memory");
}

#include "RootQueue.h"

static uint32_t hostCompletionCount (unsigned slot);
static bool hostInterruptMode (void);
static void hostWaitCompletion (unsigned slot, uint32_t seen, uint64_t started);
static void hostWaitDone (uint64_t started);
static uint64_t hostDmaAddress (const void *va);
// v16 (S3): the store window lives on LU2 (local patch 1 in RootCommands.h; PORTING.md).
#define ROOT_STORE_LUN 2
// v22b (local patch 2): Linux's SCSI disk timeouts (drivers/scsi/sd.h SD_TIMEOUT = 30 s for reads and writes, SD_FLUSH_TIMEOUT_MULTIPLIER
// 2 -> 60 s for SYNCHRONIZE CACHE). v22 run 1: a 4 KiB READ(10) on LU2 passed ShengUfs's 1 s deadline at t~115 s (OCS still 0xF, doorbell
// still set when the deadline passed, cleared by the time of the dump: the command completed late, not lost); the timeout quarantined
// the transport and every later page-in failed (SpringBoard SIGBUS). A command that has not completed after 30 s is still fatal.
#define ROOT_READ_TIMEOUT_US 30000000
#define ROOT_WRITE_TIMEOUT_US 30000000
#define ROOT_SYNC_TIMEOUT_US 60000000
#include "RootCommands.h"

// ---- completion interrupt and waits (ShengUfs NativeUfs.cpp:1015-1145; INTID 200 instead of 265+32) ----------------
extern "C" IOReturn armcpu_spi_attach (uint32_t, bool, void (*) (void *), void *, uint32_t *, uint64_t *) __attribute__((weak_import));
extern "C" IOReturn armcpu_spi_mask (uint32_t, bool) __attribute__((weak_import));
constexpr uint32_t kUfsIrq = 168 + 32;                             // DT ufshci@112b0000 interrupts <0 0xa8 4>
static bool gIrqMode = false;

static uint32_t hostCompletionCount (unsigned slot) { return __atomic_load_n (&gSlotGen[slot], __ATOMIC_ACQUIRE); }
static bool hostInterruptMode (void) { return gIrqMode && !gHostPanic; }
static uint64_t gSpinTicks = 0;
static uint32_t gSpinTicksUs = ~0U;
static uint32_t gWaitMode = kUfsWaitSpin;
static volatile uint64_t gIrqTimeouts = 0;

static void hostWaitCompletion (unsigned slot, uint32_t seen, uint64_t started)
{
  const uint32_t spinUs = *static_cast<volatile uint32_t *> (&gSpinUs);
  if (spinUs != gSpinTicksUs) { nanoseconds_to_absolutetime (uint64_t (spinUs) * 1000, &gSpinTicks); gSpinTicksUs = spinUs; }
  const uint64_t now = mach_absolute_time ();
  const bool canBlock = preemption_enabled ();
  const bool preemptPending = canBlock && (*ast_pending () & AST_PREEMPTION) != 0;
  const UfsWaitStep step = ufsWaitStep (gWaitMode, hostInterruptMode (), canBlock, preemptPending, now - started, gSpinTicks);
  if (step == UfsWaitStep::Spin) { __builtin_arm_wfe (); return; }
  if (step == UfsWaitStep::Pause) { IODelay (2); return; }
  assert_wait_timeout ((event_t) (uintptr_t) &gSlotGen[slot], THREAD_UNINT, 1000, NSEC_PER_USEC);
  if (hostCompletionCount (slot) != seen) { clear_wait (current_thread (), THREAD_AWAKENED); return; }
  __atomic_fetch_add (&native_ufs_irq_sleeps, 1, __ATOMIC_RELAXED);
  thread_block (THREAD_CONTINUE_NULL);
  if (hostCompletionCount (slot) == seen) __atomic_fetch_add (&gIrqTimeouts, 1, __ATOMIC_RELAXED);
}

static void hostWaitDone (uint64_t started) { (void) started; }

static void hostInterrupt (void *)
{
  if (read32 (gHost.hc, 0x20) & 1) {
    write32 (gHost.hc, 0x20, 1);
    __asm__ volatile ("dsb sy" ::: "memory");
  }
  __atomic_fetch_add (&native_ufs_irqs, 1, __ATOMIC_RELAXED);
  uint32_t done = __atomic_load_n (&gOutstanding, __ATOMIC_ACQUIRE) & ~read32 (gHost.hc, 0x58);
  while (done) {
    const unsigned entry = static_cast<unsigned> (__builtin_ctz (done));
    done &= done - 1;
    const int slot = gEntrySlot[entry];
    if (slot < 0) continue;
    __atomic_add_fetch (&gSlotGen[slot], 1, __ATOMIC_RELEASE);
    thread_wakeup ((event_t) (uintptr_t) &gSlotGen[slot]);
  }
}

// No IOMMU in front of this controller (DT ufshci@112b0000 has no iommus): reachability is the controller's addressing width only.
static uint64_t gDmaLimit = 0;
static uint64_t hostDmaAddress (const void *va)
{
  const uint64_t address = ml_vtophys (reinterpret_cast<vm_offset_t> (va));
  return address && address < gDmaLimit && gDmaLimit - address >= 4096 ? address : 0;
}

static void hostEnableInterrupt (void)
{
  if (gIrqMode || !&armcpu_spi_attach || !&armcpu_spi_mask) return;
  uint32_t mode = kUfsWaitSpin;
  if (PE_parse_boot_argn ("native-ufs-wait", &mode, sizeof (mode)) && mode <= kUfsWaitSleep) gWaitMode = mode;
  // DT interrupt type 4 = level high.
  if (armcpu_spi_attach (kUfsIrq, false, hostInterrupt, nullptr, nullptr, nullptr) != kIOReturnSuccess) return;
  hostWrite (0x24, 1);                                              // UTRCE only
  if (armcpu_spi_mask (kUfsIrq, false) != kIOReturnSuccess) { hostWrite (0x24, 0); return; }
  gIrqMode = true;
  native_ufs_irq_mode = 1;
}

#include "Mt6897UfsPlatform.h"

static constexpr uint8_t kLun = 2;                                 // the boot LU holding the GPT (S1: LU2, 4096 B blocks)
static uint64_t gBlocks = 0;

// ShengUfs hostBringUp (NativeUfs.cpp:1212-1466) for this board: map, DMA region A, then our cold init where ShengUfs adopts the
// firmware's list, then RootQueue's stop/start, NOP, fDeviceInit (ShengUfs: power-mode query and START STOP UNIT), LUN 2 ready.
static bool hostBringUp (const char **why)
{
  if (gHost.poisoned) { *why = "transport quarantined"; return false; }
  if (gHost.ready) return true;
  gRootDiagnostic.stage = "controller map";
  gHost.hc = mapPhys (kMtkUfsHc, kMtkUfsHcSize, gHost.hcMap);
  gPdn = mapPhys (kMtkUfsPdn, 0x1000, gPdnMap);
  if (!gHost.hc || !gPdn) { *why = "controller map"; return false; }
  gRootDiagnostic.cap = read32 (gHost.hc, 0x00);
  gRootDiagnostic.version = read32 (gHost.hc, 0x08);
  gRootDiagnostic.stage = "DMA allocation";
  const bool wide = read32 (gHost.hc, 0) & 0x01000000;              // CAP.64AS
  const unsigned entries = (read32 (gHost.hc, 0) & 0x1f) + 1;
  const unsigned slots = (entries + 1) / 2 < kRegionSlots ? (entries + 1) / 2 : kRegionSlots;
  gHost.lock = IOLockAlloc ();
  IOBufferMemoryDescriptor *dma = IOBufferMemoryDescriptor::inTaskWithOptions (kernel_task,
    static_cast<IOOptionBits> (kIODirectionInOut) | static_cast<IOOptionBits> (kIOMemoryPhysicallyContiguous) |
    static_cast<IOOptionBits> (kIOMemoryMapperNone), kDmaBytes, 4096);
  if (dma) {
    IOByteCount contiguous = 0;
    gHost.virt = static_cast<uint8_t *> (dma->getBytesNoCopy ());
    gHost.phys = dma->getPhysicalSegment (0, &contiguous, kIOMemoryMapperNone);
    gRootDiagnostic.dma = gHost.phys;
    if (!gHost.virt || !gHost.phys || (gHost.phys & 4095) || contiguous < kDmaBytes ||
        (!wide && gHost.phys + kDmaBytes > 0x100000000ULL)) {
      dma->release (); dma = nullptr; gHost.virt = nullptr;
    }
  }
  if (!dma || !gHost.lock) { *why = !gHost.lock ? "lock" : "DMA region"; return false; }
  gHost.dma = dma; gHost.dmaBytes = kDmaBytes;
  gDmaLimit = wide ? ~0ULL : 0x100000000ULL;
  hostSlotGeometryRegionA (slots);
  hostSlotsInit (slots, gHost.lock);
  native_ufs_slots = gSlotCount;
  bzero (gHost.virt, gHost.dmaBytes);
  cacheCivac (gHost.virt, gHost.dmaBytes);
  gRootDiagnostic.stage = "MT6897 cold init";
  if (!mtkColdInit (why)) return false;
  gRootDiagnostic.stage = "request list";
  if (!hostStopQueue (why)) return false;
  if (!mtkStartTaskList (why)) return false;
  hostWrite (0x4c, 0);                                              // UTRIACR: no interrupt aggregation
  if (!hostStartQueue (why)) return false;
  MTKLOG ("request list running: %u slots, hcs=0x%x", gSlotCount, read32 (gHost.hc, 0x30));
  gRootDiagnostic.stage = "NOP OUT";
  IOReturn status = kIOReturnError;
  for (unsigned i = 0; i < 5 && status != kIOReturnSuccess && !gHost.poisoned; ++i) status = hostNop ();
  if (status != kIOReturnSuccess) { *why = "NOP OUT"; return false; }
  gRootDiagnostic.stage = "fDeviceInit";
  if (mtkSetFlag (0x01) != kIOReturnSuccess) { *why = "fDeviceInit set"; return false; }
  uint32_t flag = 1;
  for (unsigned i = 0; i < 1500 && flag; ++i) {
    if (hostQueryRead (0x05, 0x01, &flag) != kIOReturnSuccess) { *why = "fDeviceInit read"; return false; }
    if (flag) IOSleep (1);
  }
  if (flag) { *why = "fDeviceInit did not clear"; return false; }
  MTKLOG ("NOP and fDeviceInit done");
  gRootDiagnostic.stage = "LUN ready";
  uint32_t scsi = 0;
  for (unsigned attempt = 0; attempt < 20; attempt++) {
    const uint8_t tur[6] = { 0, 0, 0, 0, 0, 0 };
    if (hostScsi (kLun, tur, 6, false, 0, 200000, &scsi) == kIOReturnSuccess) break;
    if (gHost.poisoned) { *why = "TEST UNIT READY"; return false; }
    IOSleep (10);
  }
  const uint8_t cap10[10] = { 0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0 };
  if (hostScsi (kLun, cap10, 10, true, 8, 200000, &scsi) != kIOReturnSuccess) { *why = "READ CAPACITY"; return false; }
  gBlocks = uint64_t (loadBe32 (ufsSlot (0).data)) + 1;
  const uint32_t blockBytes = loadBe32 (ufsSlot (0).data + 4);
  if (blockBytes != 4096) { *why = "block size"; return false; }
  gHost.ready = true;
  // v15b: the device descriptor read (ShengUfs RootCommands.h hostQueryReadDesc) refuses to run before gHost.ready, so in v15
  // it returned BadArgument (len=0, manufacturer 0: the Samsung quirk was skipped). The device setup (descriptor, Samsung quirk,
  // HS switch) now runs here, after LUN 2 is ready and before interrupts are enabled; still polled, still before any block I/O.
  mtkDeviceSetup ();
  hostEnableInterrupt ();
  MTKLOG ("LUN %u: %llu blocks of 4096 B; interrupt mode %u (INTID %u)", kLun, gBlocks, native_ufs_irq_mode, kUfsIrq);
  return true;
}
} // namespace

// ---- interface for Mt6897UfsBlock.cpp ------------------------------------------------------------------------------
extern "C" uint64_t mt6897_ufs_blocks (void) { return gHost.ready ? gBlocks : 0; }
// ---- v18d: the first I/O failure is loud, and (hakios-ufs-fail-stop=1) ends the boot 5 s later so the log ends at the cause ------
// Every transport entry point below reports its failures here. The first one dumps ShengUfs's own diagnostic record
// (formatUfsRootDiagnostics: command, LBA, OCS, UPIU response, SCSI status, sense, slot/doorbell, IS/HCS, UIC errors) plus what
// was being done (a read of a window, a store write, ...). Later failures only count. The status line (Mt6897UfsBlock.cpp, every
// 10 s) shows the totals.
extern "C" {
volatile uint64_t mt6897_io_errors = 0;
volatile uint32_t mt6897_io_last_error = 0;
const char *volatile mt6897_io_last_what = "none";
volatile uint32_t mt6897_fail_stopping = 0;
}
static void failStopThread (thread_call_param_t why, thread_call_param_t)
{
  IOSleep (5000);
  panic ("HAKIOS fail-stop (hakios-ufs-fail-stop=1): %s", static_cast<const char *> (why));
}
extern "C" void mt6897_fail_stop (const char *why)
{
  uint32_t on = 0;
  if (!PE_parse_boot_argn ("hakios-ufs-fail-stop", &on, sizeof (on)) || on != 1) return;
  if (__atomic_exchange_n (&mt6897_fail_stopping, 1u, __ATOMIC_ACQ_REL)) return;
  IOLog ("K-ufs9: FAIL-STOP in 5 s: %s\n", why);
  thread_call_t call = thread_call_allocate_with_options (failStopThread, const_cast<char *> (why), THREAD_CALL_PRIORITY_KERNEL,
                                                          THREAD_CALL_OPTIONS_ONCE);
  if (call) thread_call_enter (call);
}
static void ioFailed (const char *what, uint64_t lba, uint32_t blocks, IOReturn r)
{
  mt6897_io_last_error = static_cast<uint32_t> (r);
  mt6897_io_last_what = what;
  if (__atomic_fetch_add (&mt6897_io_errors, 1, __ATOMIC_ACQ_REL)) return;   // only the first one is dumped
  gRootDiagnostic.lba = lba;
  if (gHost.hc) {                                                    // the controller as it is now (recordTransport may not have run)
    gRootDiagnostic.hcs = read32 (gHost.hc, 0x30);
    gRootDiagnostic.hce = read32 (gHost.hc, 0x34);
    gRootDiagnostic.doorbell = read32 (gHost.hc, 0x58);
    gRootDiagnostic.interrupt = read32 (gHost.hc, 0x20);
    gRootDiagnostic.runStop = read32 (gHost.hc, 0x60);
  }
  IOLog ("K-ufs9: FIRST I/O FAILURE: %s LBA %llu blocks %u -> 0x%x (transport %s)\n", what, lba, blocks, r,
         gHost.poisoned ? "QUARANTINED (all later commands refused)" : gHost.ready ? "ready" : "not ready");
  static char text[1536];
  formatUfsRootDiagnostics (text, sizeof (text), gRootDiagnostic, what, "K-ufs9 DIAG");
  for (char *line = text; line && *line;) {                           // one IOLog per line, so the ring keeps them apart
    char *end = strchr (line, '\n');
    if (end) *end = 0;
    IOLog ("K-ufs9:   %s\n", line);
    line = end ? end + 1 : nullptr;
  }
  mt6897_fail_stop (what);
}
extern "C" const char *mt6897_ufs_transport_state (void)
{
  return gHost.poisoned ? "DEAD(quarantined)" : gHost.ready ? "ok" : "not-ready";
}
static IOReturn checked (IOReturn r, const char *what, uint64_t lba, uint32_t blocks)
{
  if (r != kIOReturnSuccess) ioFailed (what, lba, blocks, r);
  return r;
}

extern "C" IOReturn mt6897_ufs_read (uint64_t lba, uint32_t blocks, void *dst) { return checked (hostRead4k (kLun, lba, blocks, dst), "READ(10) (disk/window)", lba, blocks); }
// v16 (S3). The only write entry points, thin wrappers over the reused ShengUfs store-window code: hostStoreOpen accepts
// one window once; hostWrite4k refuses any WRITE(10) whose [lba, lba+blocks) is not inside it before a slot is taken
// (nothing reaches the doorbell); hostSyncCache is SYNCHRONIZE CACHE(10) on the window LUN.
extern "C" bool mt6897_ufs_window_open (uint64_t first, uint64_t blocks) { return gHost.ready && hostStoreOpen (first, blocks); }
extern "C" IOReturn mt6897_ufs_write (uint64_t lba, uint32_t blocks, const void *src) { return checked (hostWrite4k (kLun, lba, blocks, src), "WRITE(10) (S3 window)", lba, blocks); }
extern "C" IOReturn mt6897_ufs_sync (void) { return checked (hostSyncCache (), "SYNCHRONIZE CACHE (S3 window)", 0, 0); }
extern "C" uint64_t mt6897_ufs_commands (void) { return gDirectCommands + gStagedCommands; }
// v22b: the longest completion wait (ms) and the waits over 0.5 s (local patch 2), for the status line.
extern "C" uint64_t mt6897_ufs_max_wait_ms (void) { uint64_t ns = 0; absolutetime_to_nanoseconds (gRootMaxWait, &ns); return ns / 1000000; }
extern "C" uint64_t mt6897_ufs_slow_waits (void) { return gRootSlowWaits; }

// ---- v17 (R2): the SHNGROOT manifest at the start of GPT partition `hakios` ------------------------------------------
// ShengUfs RootLayout.h (02a67a7, BSD-2-Clause-Patent) reads LU2's GPT, finds the partition and validates the manifest
// (magic, version/count, SHA-256 of bytes 0..4063, bounds inside the partition, names, overlap, attributes). Local patch: the
// name `hakios` and the LUN (PORTING.md). Read-only; nothing here writes.
static constexpr uint8_t kRootLayoutLun = kLun;
#include "RootLayout.h"
struct Mt6897RootInfo {                                             // POD mirror for Mt6897UfsBlock.cpp
  uint64_t first, last, imageBytes;
  uint32_t status, windows, objects, magic0, magic1, gptEntries;
  struct { char name[32]; uint64_t offset, size; uint8_t sha256[32]; } window[4];
};
// ---- v17: the persistent Data store window (ShengUfs 02a67a7 NativeUfs.cpp:1481-1636, 1875-1887, BSD-2-Clause-Patent) ---------
// The ONLY range that can ever be opened for writes from mode 6 on: the window NativeRamBlock's overlay asks for (its seed's disk
// size), at the END of `hakios` below the 1024 MiB log reserve, clear of the SHNGROOT image plus a 4 MiB guard. data-persist=1 proves
// it read-only, =2 opens it (hostStoreOpen = the transport allow-list). With the 16 GiB seed of 2026-11-30 (83906bbb...) and the
// default reserve this is LU2 LBA 26714104..30908407. Local changes: LUN kLun instead of 0 (hostRead4k/hostWrite4k), and the
// geometry comes from mt6897_ufs_shngroot (partition `hakios`); the log window, export region and the GPT-change check's
// caller stay as in ShengUfs but the log itself is not ported (no native_ufs_log_*).
namespace {
struct StoreGeometry { bool valid; uint64_t first, last, imageBytes, entriesLba; uint32_t headerCrc, entriesCrc, entryCount; };
StoreGeometry gStoreGeometry;
uint64_t gStoreRegionFirst, gStoreRegionBlocks;
constexpr uint32_t kDefaultReserveMiB = 1024;
static uint64_t reserveBlocks (void)
{
  static int64_t cached = -1;
  if (cached < 0) {
    uint32_t mib = kDefaultReserveMiB;
    if (!PE_parse_boot_argn ("log-reserve", &mib, sizeof (mib)) || mib > 16384) mib = kDefaultReserveMiB;
    cached = static_cast<int64_t> (mib) * 256;
  }
  return static_cast<uint64_t> (cached);
}
static unsigned storeMode (void)
{
  static int cached = -1;
  if (cached < 0) {
    uint32_t value = 0;
    if (!PE_parse_boot_argn ("data-persist", &value, sizeof (value)) || value > 2) value = 0;
    cached = static_cast<int> (value);
  }
  return static_cast<unsigned> (cached);
}
}
extern "C" unsigned native_ufs_store_mode (void) { return storeMode (); }
extern "C" int native_ufs_store_open (uint64_t blocks, uint64_t *firstLba, const char **why)
{
  const char *reason = "";
  int ok = 0;
  if (!storeMode ()) reason = "off";
  else if (!gStoreGeometry.valid || !gHost.ready) reason = "no root layout";
  else if (gStoreRegionBlocks) reason = "already open";
  else {
    uint64_t partition = gStoreGeometry.last - gStoreGeometry.first + 1;
    uint64_t imageBlocks = (gStoreGeometry.imageBytes + 4095) / 4096;
    const uint64_t reserve = reserveBlocks ();
    if (!blocks || reserve >= partition || blocks > partition - reserve) reason = "size";
    else if (partition - blocks - reserve < imageBlocks + 1024) reason = "overlaps the root image";
    else {
      uint64_t first = gStoreGeometry.last + 1 - reserve - blocks;
      if (storeMode () == 2 && !hostStoreOpen (first, blocks)) reason = "window refused";
      else {
        gStoreRegionFirst = first;
        gStoreRegionBlocks = blocks;
        if (firstLba) *firstLba = first;
        ok = 1;
      }
    }
  }
  if (why) *why = reason;
  MTKLOG ("store open %llu blocks: %s (mode %u) LBA %llu", blocks, ok ? "OK" : reason, storeMode (), ok ? gStoreRegionFirst : 0ULL);
  return ok;
}
extern "C" int native_ufs_store_read (uint64_t rel, uint32_t blocks, void *dst)
{
  if (!gStoreRegionBlocks || !dst || !blocks || rel >= gStoreRegionBlocks || blocks > gStoreRegionBlocks - rel) return 0;
  while (blocks) {
    uint32_t chunk = blocks > kXferMax / 4096 ? static_cast<uint32_t> (kXferMax / 4096) : blocks;
    if (checked (hostRead4k (kLun, gStoreRegionFirst + rel, chunk, dst), "READ(10) (Data store)", gStoreRegionFirst + rel, chunk) != kIOReturnSuccess) return 0;
    dst = static_cast<uint8_t *> (dst) + chunk * 4096ULL; rel += chunk; blocks -= chunk;
  }
  return 1;
}
static int storeWrite (uint64_t rel, uint32_t blocks, const void *src, bool fua)
{
  if (storeMode () != 2 || !gStoreRegionBlocks || !src || !blocks || rel >= gStoreRegionBlocks || blocks > gStoreRegionBlocks - rel) return 0;
  while (blocks) {
    uint32_t chunk = blocks > kXferMax / 4096 ? static_cast<uint32_t> (kXferMax / 4096) : blocks;
    if (checked (hostWrite4k (kLun, gStoreRegionFirst + rel, chunk, src, fua), "WRITE(10) (Data store)", gStoreRegionFirst + rel, chunk) != kIOReturnSuccess) return 0;
    src = static_cast<const uint8_t *> (src) + chunk * 4096ULL; rel += chunk; blocks -= chunk;
  }
  return 1;
}
extern "C" int native_ufs_store_write (uint64_t rel, uint32_t blocks, const void *src) { return storeWrite (rel, blocks, src, true); }
extern "C" int native_ufs_store_write_cached (uint64_t rel, uint32_t blocks, const void *src) { return storeWrite (rel, blocks, src, false); }
extern "C" int native_ufs_store_sync (void) { return storeMode () == 2 && gStoreRegionBlocks && checked (hostSyncCache (), "SYNCHRONIZE CACHE (Data store)", gStoreRegionFirst, 0) == kIOReturnSuccess; }
extern "C" unsigned native_ufs_store_gpt_check (void)
{
  if (!gStoreGeometry.valid || !gHost.ready) return 1;
  static uint8_t block[4096];
  if (hostRead4k (kLun, 1, 1, block) != kIOReturnSuccess) return 2;
  uint32_t headerBytes = le32 (block + 12);
  if (headerBytes < 92 || headerBytes > 4096 || rootCrc32 (block, headerBytes, true) != le32 (block + 16) ||
      le32 (block + 16) != gStoreGeometry.headerCrc) return 3;
  uint32_t blocks = (gStoreGeometry.entryCount * 128 + 4095) / 4096;
  static uint8_t entries[4096 * 4];
  if (blocks > 4 || hostRead4k (kLun, gStoreGeometry.entriesLba, blocks, entries) != kIOReturnSuccess) return 4;
  return rootCrc32 (entries, gStoreGeometry.entryCount * 128) == gStoreGeometry.entriesCrc ? 0 : 5;
}

extern "C" bool mt6897_ufs_shngroot (Mt6897RootInfo *info, const char **why)
{
  static RootLayout layout;                                          // ~1 KiB: static, not on the thread-call stack
  bzero (info, sizeof (*info));
  if (!gHost.ready) { *why = "controller not ready"; return false; }
  if (!findRootLayout (&layout, why)) return false;
  if (layout.manifestStatus == 0)                                    // as ShengUfs NativeUfs.cpp:2976: the store's geometry
    gStoreGeometry = { true, layout.userdataFirst, layout.userdataLast, layout.imageBytes, layout.gptEntriesLba,
                       layout.gptHeaderCrc, layout.gptEntriesCrc, layout.gptEntryCount };
  info->first = layout.userdataFirst; info->last = layout.userdataLast; info->imageBytes = layout.imageBytes;
  info->status = layout.manifestStatus; info->windows = layout.windows; info->objects = layout.objects;
  info->magic0 = layout.magic0; info->magic1 = layout.magic1; info->gptEntries = layout.gptEntryCount;
  for (uint32_t i = 0; i < layout.windows && i < 4; ++i) {
    memcpy (info->window[i].name, layout.window[i].name, 32);
    info->window[i].offset = layout.window[i].offset;
    info->window[i].size = layout.window[i].size;
    memcpy (info->window[i].sha256, layout.window[i].sha256, 32);
  }
  return true;
}
extern "C" void mt6897_ufs_block_start (void);                     // Mt6897UfsBlock.cpp

// ---- NativeUfs: started by the UniXNU root personality (KernelConfigTables, XNU_NATIVE_UFS) -------------------------
class NativeUfs : public IOService {
  OSDeclareDefaultStructors (NativeUfs)
public:
  IOService *probe (IOService *provider, SInt32 *score) override;
  bool start (IOService *provider) override;
};
OSDefineMetaClassAndStructors (NativeUfs, IOService)

extern "C" uint32_t mt6897_ufs_mode (void);
static uint32_t hakiosUfsMode (void)
{
  uint32_t mode = 0;
  PE_parse_boot_argn ("hakios-ufs", &mode, sizeof (mode));
  return mode;
}
extern "C" uint32_t mt6897_ufs_mode (void) { return hakiosUfsMode (); }

IOService *NativeUfs::probe (IOService *provider, SInt32 *score)
{
  // Only the root personality, and only with hakios-ufs=4 (read-only) or 5 (plus the S3 window); every IOPlatformDevice
  // candidate is declined.
  const uint32_t mode = hakiosUfsMode ();
  // v17: 6 = 4 + SHNGROOT windows (no write window). v18: 7 = the windows first, as the owner root (R3/R4); the only write window
  // is then the Data store that NativeRamBlock opens with data-persist=2.
  if (!OSDynamicCast (IOPlatformExpertDevice, provider) || mode < 4 || mode > 7) return nullptr;
  if (score) *score = 500;
  return this;
}

static void bringUpThread (thread_call_param_t, thread_call_param_t)
{
  const char *why = "unknown";
  if (!hostBringUp (&why)) {
    IOLog ("K-ufs4: FAILED %s (stage %s, result 0x%x, ocs 0x%x, hcs 0x%x, is 0x%x)\n", why, gRootDiagnostic.stage,
           gRootDiagnostic.result, gRootDiagnostic.ocs, gHost.hc ? read32 (gHost.hc, 0x30) : 0, gHost.hc ? read32 (gHost.hc, 0x20) : 0);
    return;
  }
  mt6897_ufs_block_start ();
}

bool NativeUfs::start (IOService *provider)
{
  if (!IOService::start (provider)) return false;
  // As the v14 probe: 3 s after start, on a kernel thread call, so the boot and the HakiOS pulse are never held up.
  thread_call_t call = thread_call_allocate_with_options (bringUpThread, nullptr, THREAD_CALL_PRIORITY_KERNEL, THREAD_CALL_OPTIONS_ONCE);
  if (!call) return false;
  uint64_t deadline;
  clock_interval_to_deadline (hakiosUfsMode () == 7 ? 1 : 3, NSEC_PER_SEC, &deadline);   // v18: the root waits for the windows
  thread_call_enter_delayed (call, deadline);
  IOLog ("K-ufs4: Mt6897Ufs (ShengUfs port) scheduled, %s\n", hakiosUfsMode () == 7 ? "owner root: SHNGROOT windows + Data store (v18)" :
         hakiosUfsMode () == 6 ? "read-only + SHNGROOT windows (no write window)" :
         hakiosUfsMode () == 5 ? "read-only + S3 window" : "read-only");
  return true;
}
