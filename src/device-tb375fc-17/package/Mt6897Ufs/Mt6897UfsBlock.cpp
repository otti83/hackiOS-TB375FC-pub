// SPDX-License-Identifier: BSD-2-Clause-Patent
// Mt6897UfsBlock: the whole of UFS LU2 as a read-only IOBlockStorageDevice; Apple's prelinked IOStorageFamily then publishes the
// whole-disk IOMedia, the GPT partitions (IOGUIDPartitionScheme) and their BSD nodes. v16 (S3, hakios-ufs=5): a second instance
// publishes the write window (the last 256 MiB of super) as its own writable device; see the S3 section below.
//
// Reused from billyham07/UniXNU-tb375fc cc4da0e (BSD-2-Clause-Patent, LICENSE.UniXNU-tb375fc):
//   - late class registration of a source-compiled IOBlockStorageDevice under the original IOStorageFamily class
//     (package/Tb375fcUfs.cpp:298-316 native_source_storage_start, scripts/build-tb375fc-storage.py:31-77), itself from
//     UniXNU scripts/build-sheng-source-storage.py and UniXNU-sheng package/SourceStorage.cpp;
//   - the IOBlockStorageDevice method set and doAsyncReadWrite shape (package/Tb375fcUfs.cpp:78-262).
// Changed: the whole LU instead of fixed windows; no VerifiedRoot policy (nothing is mounted from it yet); transport = the ShengUfs
// core of Mt6897Ufs.cpp (mt6897_ufs_read) instead of Tb375fcDiag.c; SCSI errors mapped to IOReturn; diagnostics for the HakiOS ring.
// This object's static initializers run late (build-mt6897-ufs.py removes __mod_init_func), after IOStorageFamily is loaded.

#include "RingRunId.h"
#include <IOKit/IOLib.h>
#include <IOKit/IOService.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOBufferMemoryDescriptor.h>
#include <IOKit/IODeviceMemory.h>
#include <IOKit/storage/IOBlockStorageDevice.h>
#include <IOKit/storage/IOMedia.h>
#include <libkern/OSKextLib.h>
#include <libkern/c++/OSIterator.h>
#include <libkern/c++/OSNumber.h>
#include <libkern/c++/OSBoolean.h>
#include <libkern/c++/OSData.h>
#include <libkern/c++/OSString.h>
#include <mach/kmod.h>
#include <pexpert/pexpert.h>

extern kmod_info_t g_kernel_kmod_info;
extern "C" void mt6897_storage_base_init (void) __asm__ ("__GLOBAL__sub_I_IOBlockStorageDevice.cpp");
extern "C" void mt6897_storage_disk_init (void) __asm__ ("__GLOBAL__sub_I_Mt6897UfsBlock.cpp");
// v18b: NativeRamBlock's static initializer, made late by build-mt6897-ufs.py (billyham07 tb375fc_storage_ram_init).
extern "C" void mt6897_storage_ram_init (void) __asm__ ("__GLOBAL__sub_I_NativeRamBlock.cpp");
extern "C" uint64_t mt6897_ufs_blocks (void);
extern "C" IOReturn mt6897_ufs_read (uint64_t lba, uint32_t blocks, void *dst);
extern "C" IOReturn mt6897_ufs_write (uint64_t lba, uint32_t blocks, const void *src);   // v16: ShengUfs hostWrite4k
extern "C" IOReturn mt6897_ufs_sync (void);                                               // v16: ShengUfs hostSyncCache
extern "C" bool mt6897_ufs_window_open (uint64_t first, uint64_t blocks);                 // v16: ShengUfs hostStoreOpen
extern "C" uint64_t mt6897_ufs_commands (void);
extern "C" uint64_t mt6897_ufs_max_wait_ms (void), mt6897_ufs_slow_waits (void);
extern "C" uint32_t mt6897_ufs_mode (void);

static const OSMetaClass *storageParent;
extern "C" const OSMetaClass *mt6897_storage_parent (void)
{
  if (!storageParent) panic ("Mt6897Ufs: original IOStorageFamily not ready");
  return storageParent;
}

// One class, two instances (v16):
//   - the whole of LU2, read-only (as v15b; every non-read request is refused before the transport);
//   - with hakios-ufs=5 only, the S3 window (the last 256 MiB of `super`), writable. Its writes go to mt6897_ufs_write, i.e. the
//     reused ShengUfs hostWrite4k, which checks the store window again before any slot is taken.
class Mt6897UfsBlock : public IOBlockStorageDevice {
  OSDeclareDefaultStructors (Mt6897UfsBlock)
  IOLock *gate = nullptr;
  uint8_t *bounce = nullptr;                                         // TODO: IODMACommand into the caller's pages (PORTING.md)
  uint64_t base = 0, blocks = 0, reads = 0, blocksRead = 0, writes = 0, blocksWritten = 0, failures = 0;
  bool online = false, writable = false;
  const char *product = "MT6897 UFS LU2 (read-only)";
  static constexpr uint32_t kBounceBlocks = 256;                    // 1 MiB, ShengUfs kXferMax
public:
  // Before start: the LU2 range [first, first+count) this instance serves, and whether it accepts writes.
  void configure (uint64_t first, uint64_t count, bool rw, const char *name) { base = first; blocks = count; writable = rw; product = name; }
  bool start (IOService *) override;
  void stop (IOService *) override;
  void free () override;
  IOReturn doEjectMedia () override { return kIOReturnUnsupported; }
  IOReturn doFormatMedia (UInt64) override { return kIOReturnUnsupported; }
  UInt32 doGetFormatCapacities (UInt64 *, UInt32) const override { return 0; }
  char *getVendorString () override { return const_cast<char *> ("TB375FC"); }
  char *getProductString () override { return const_cast<char *> (product); }
  char *getRevisionString () override { return const_cast<char *> (writable ? "S3" : "S2"); }
  char *getAdditionalDeviceInfoString () override { return const_cast<char *> ("Mt6897Ufs: ShengUfs core, LUN 2"); }
  IOReturn reportBlockSize (UInt64 *v) override { *v = 4096; return kIOReturnSuccess; }
  IOReturn reportMaxValidBlock (UInt64 *v) override { *v = blocks - 1; return kIOReturnSuccess; }
  IOReturn reportEjectability (bool *v) override { *v = false; return kIOReturnSuccess; }
  IOReturn reportRemovability (bool *v) override { *v = false; return kIOReturnSuccess; }
  IOReturn reportWriteProtection (bool *v) override { *v = !writable; return kIOReturnSuccess; }
  IOReturn reportMediaState (bool *present, bool *changed) override { *present = online; if (changed) *changed = false; return kIOReturnSuccess; }
  IOReturn doSynchronizeCache () override;
  IOReturn doSynchronize (UInt64, UInt64, IOOptionBits) override { return doSynchronizeCache (); }
  IOReturn getWriteCacheState (bool *v) override { *v = false; return kIOReturnSuccess; }
  IOReturn setWriteCacheState (bool) override { return kIOReturnUnsupported; }
  IOReturn doAsyncReadWrite (IOMemoryDescriptor *, UInt64, UInt64, IOStorageAttributes *, IOStorageCompletion *) override;
};
OSDefineMetaClassAndStructors (Mt6897UfsBlock, IOBlockStorageDevice)

bool Mt6897UfsBlock::start (IOService *provider)
{
  if (!blocks) blocks = mt6897_ufs_blocks ();                       // default: the whole LU (base 0)
  if (!blocks || !IOBlockStorageDevice::start (provider)) return false;
  gate = IOLockAlloc ();
  bounce = static_cast<uint8_t *> (IOMallocAligned (kBounceBlocks * 4096, 4096));
  if (!gate || !bounce) return false;
  online = true;
  setProperty (writable ? "Mt6897Ufs S3 window" : "Mt6897Ufs read-only", true);
  registerService ();
  IOLog ("K-ufs4: block device published: %s, LU2 %llu..%llu (%llu blocks of 4096 B), %s\n", product, base, base + blocks - 1, blocks,
         writable ? "WRITABLE (S3 window)" : "write-protected");
  return true;
}

// Bounds first (this instance's range), then the direction: a write is refused here unless this is the S3 window instance, and
// the transport (ShengUfs hostWrite4k) checks the store window again. Synchronous, as v15b.
IOReturn Mt6897UfsBlock::doAsyncReadWrite (IOMemoryDescriptor *buffer, UInt64 block, UInt64 count, IOStorageAttributes *,
                                          IOStorageCompletion *completion)
{
  if (!buffer || !completion || !completion->action || !count || block >= blocks || count > blocks - block ||
      buffer->getLength () < count * 4096) return kIOReturnBadArgument;
  const IODirection direction = buffer->getDirection ();
  const bool toMedia = direction == kIODirectionOut;
  if (direction != kIODirectionIn && !toMedia) return kIOReturnBadArgument;
  if (toMedia && !writable) return kIOReturnNotWritable;
  if (!gate) return kIOReturnNotReady;
  IOLockLock (gate);
  if (!online) { IOLockUnlock (gate); return kIOReturnNotReady; }
  uint64_t done = 0;
  IOReturn status = kIOReturnSuccess;
  while (done < count) {
    const uint32_t chunk = count - done > kBounceBlocks ? kBounceBlocks : uint32_t (count - done);
    if (toMedia) {
      if (buffer->readBytes (done * 4096, bounce, chunk * 4096U) != chunk * 4096U) { status = kIOReturnDMAError; break; }
      status = mt6897_ufs_write (base + block + done, chunk, bounce);
    } else {
      status = mt6897_ufs_read (base + block + done, chunk, bounce);
      if (status == kIOReturnSuccess && buffer->writeBytes (done * 4096, bounce, chunk * 4096U) != chunk * 4096U) status = kIOReturnDMAError;
    }
    if (status != kIOReturnSuccess) break;
    done += chunk;
  }
  if (toMedia) { ++writes; blocksWritten += done; } else { ++reads; blocksRead += done; }
  if (status != kIOReturnSuccess && ++failures <= 16)
    IOLog ("K-ufs4: %s FAILED %s block=%llu count=%llu done=%llu status=0x%x\n", toMedia ? "write" : "read", product, block, count, done, status);
  IOLockUnlock (gate);
  // SCSI/transport results to IOReturn: success, kIOReturnNotReady (SCSI status), kIOReturnTimeout, kIOReturnIOError pass through.
  // The completion is called directly, as billyham07 does: IOStorage::complete lives in the kext and cannot be linked from here.
  completion->action (completion->target, completion->parameter, status, done * 4096);
  return kIOReturnSuccess;
}

// SYNCHRONIZE CACHE(10) (ShengUfs hostSyncCache) for the window instance; the read-only instance has nothing to flush.
IOReturn Mt6897UfsBlock::doSynchronizeCache ()
{
  if (!online) return kIOReturnNotReady;
  if (!writable) return kIOReturnSuccess;
  IOLockLock (gate);
  const IOReturn status = mt6897_ufs_sync ();
  IOLockUnlock (gate);
  return status;
}

void Mt6897UfsBlock::stop (IOService *provider)
{
  if (gate) { IOLockLock (gate); online = false; IOLockUnlock (gate); }
  IOBlockStorageDevice::stop (provider);
}

void Mt6897UfsBlock::free ()
{
  if (bounce) { IOFreeAligned (bounce, kBounceBlocks * 4096); bounce = nullptr; }
  if (gate) { IOLockFree (gate); gate = nullptr; }
  IOBlockStorageDevice::free ();
}

// ---- diagnostics for the HakiOS ring (no OSDynamicCast to kext classes: the class name is compared instead) ------------
static bool isMedia (OSObject *o) { return o && !strcmp (o->getMetaClass ()->getClassName (), "IOMedia"); }

static void logMedia (IOMedia *m, unsigned index)
{
  OSString *bsd = OSDynamicCast (OSString, m->getProperty ("BSD Name"));
  IOLog ("K-ufs4: media %u %s bsd=%s content=%s size=%llu writable=%u\n", index, m->getName (), bsd ? bsd->getCStringNoCopy () : "-",
         m->getContent (), m->getSize (), m->isWritable ());
}

static IOMedia *findMedia (const char *name)
{
  IOMedia *found = nullptr;
  OSIterator *it = IOService::getMatchingServices (IOService::serviceMatching ("IOMedia"));
  while (it && !found) {
    OSObject *o = it->getNextObject ();
    if (!o) break;
    if (isMedia (o) && !strcmp (static_cast<IOMedia *> (o)->getName (), name)) { found = static_cast<IOMedia *> (o); found->retain (); }
  }
  OSSafeReleaseNULL (it);
  return found;
}

// v15 root cause of the "super first16 = MiB 7" report: this diagnostic read 8 MiB as eight 1 MiB reads into ONE 1 MiB buffer and
// printed that buffer afterwards, i.e. the last MiB. The driver path (doAsyncReadWrite: LBA block+done, writeBytes at done*4096)
// was correct; the Android reference shows the printed bytes are exactly super's MiB 7. v15b reads into buffers that hold the whole
// request and checks every MiB against the Android reference (logs/stage2b-v15-run1/android-super-8mib-ref.txt).

// One IOMedia read of `bytes` at `offset` into a fresh buffer of exactly that size. Returns the buffer (caller releases) or null.
static IOBufferMemoryDescriptor *mediaRead (IOService *client, IOMedia *m, uint64_t offset, uint64_t bytes, IOReturn *r, uint64_t *ns)
{
  IOBufferMemoryDescriptor *b = IOBufferMemoryDescriptor::inTaskWithOptions (kernel_task, kIODirectionIn, bytes, 4096);
  if (!b) { *r = kIOReturnNoMemory; return nullptr; }
  bzero (b->getBytesNoCopy (), bytes);                              // so a short or stale transfer cannot pass the check
  uint64_t actual = 0, t0 = mach_absolute_time ();
  *r = m->read (client, offset, b, nullptr, &actual);
  absolutetime_to_nanoseconds (mach_absolute_time () - t0, ns);
  if (*r == kIOReturnSuccess && actual != bytes) *r = kIOReturnUnderrun;
  return b;
}

// sum32 = sum of the little-endian u32 words of one MiB, mod 2^32 (as the Android reference computes it with od -tu4 | awk).
static uint32_t sum32 (const uint8_t *p)
{
  uint32_t s = 0;
  for (uint32_t i = 0; i < (1U << 20); i += 4) s += uint32_t (p[i]) | uint32_t (p[i + 1]) << 8 | uint32_t (p[i + 2]) << 16 | uint32_t (p[i + 3]) << 24;
  return s;
}

// Android's view of super (sdc79) MiB 0..7, taken 2026-11-30 (logs/stage2b-v15-run1/android-super-8mib-ref.txt).
// first16 as hex text (data, not opcodes: kept as strings so the static opcode scan of this file stays meaningful).
static const struct { const char *first; uint32_t sum; } kSuperRef[8] = {
  { "00000000000000000000000000000000", 0xdccc67bc },
  { "00000000000000000000000000000000", 0xf192a942 },
  { "00000000000000000000000000000000", 0x50959284 },
  { "d5de7926d52c1b6ef566b7424b994c16", 0xbd534008 },
  { "49b75680ef2e76efc52eb1962a943144", 0xc8a9ba83 },
  { "dd79d258336b4316748ad87eb4088657", 0xa14aa892 },
  { "7b2326790f559de7d7f71bf6318cf80d", 0xdd7d3ce7 },
  { "a3bc6237469cf1e4da7f87d43f5b31b0", 0x7f4942f7 },
};

// Check `mib` consecutive MiB of p (super MiB first..first+mib-1) against the reference; logs each MiB; returns the mismatches.
static unsigned checkMib (const char *test, const uint8_t *p, unsigned first, unsigned mib)
{
  unsigned bad = 0;
  for (unsigned i = 0; i < mib; i++) {
    const uint8_t *q = p + (uint64_t (i) << 20);
    const unsigned k = first + i;
    const uint32_t s = sum32 (q);
    char hex[33];
    snprintf (hex, sizeof (hex), "%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x%02x",
              q[0], q[1], q[2], q[3], q[4], q[5], q[6], q[7], q[8], q[9], q[10], q[11], q[12], q[13], q[14], q[15]);
    const bool ok = !strcmp (hex, kSuperRef[k].first) && s == kSuperRef[k].sum;
    if (!ok) ++bad;
    IOLog ("K-ufs4: %s MiB %u first16=%s sum32=%08x %s\n", test, k, hex, s, ok ? "ok" : "MISMATCH");
  }
  return bad;
}

static void logRead (const char *name, uint64_t offset, uint64_t bytes, IOReturn r, uint64_t ns)
{
  IOLog ("K-ufs4: IOMedia read %s @%llu %llu B status=0x%x in %llu us (%llu KiB/s)\n", name, offset, bytes, r, ns / 1000,
         ns ? bytes * 1000000000ULL / ns / 1024 : 0);
}

// misc: read and logged only. v18: no longer compared. The v15b reference ("bootonce-bootloa") went stale when the plan-B
// recovery wipe cleared misc (2026-11-30, all zero since), and Android may rewrite misc at any time, so it is not a fixed reference.
// Only a failed read counts.
static unsigned verifyMisc (IOService *client, IOMedia *m)
{
  IOReturn r; uint64_t ns = 0;
  IOBufferMemoryDescriptor *b = mediaRead (client, m, 0, 4096, &r, &ns);
  if (!b) { IOLog ("K-ufs4: misc buffer allocation failed\n"); return 1; }
  logRead ("misc", 0, 4096, r, ns);
  const uint8_t *p = static_cast<const uint8_t *> (b->getBytesNoCopy ());
  IOLog ("K-ufs4: misc first bytes %02x%02x%02x%02x%02x%02x%02x%02x (informational, not compared)\n", p[0], p[1], p[2], p[3], p[4], p[5], p[6], p[7]);
  b->release ();
  return r == kIOReturnSuccess ? 0 : 1;
}

// super: (A) one 8 MiB read, (B) eight separate 1 MiB reads, (C) one 3 MiB read at offset 5 MiB; every MiB against kSuperRef.
static unsigned verifySuper (IOService *client, IOMedia *m)
{
  unsigned bad = 0;
  IOReturn r; uint64_t ns = 0;
  IOBufferMemoryDescriptor *b = mediaRead (client, m, 0, 8ULL << 20, &r, &ns);
  logRead ("super A (one 8 MiB read)", 0, 8ULL << 20, r, ns);
  if (b && r == kIOReturnSuccess) bad += checkMib ("A", static_cast<const uint8_t *> (b->getBytesNoCopy ()), 0, 8); else bad += 8;
  OSSafeReleaseNULL (b);
  for (unsigned i = 0; i < 8; i++) {
    b = mediaRead (client, m, uint64_t (i) << 20, 1ULL << 20, &r, &ns);
    if (b && r == kIOReturnSuccess) bad += checkMib ("B", static_cast<const uint8_t *> (b->getBytesNoCopy ()), i, 1);
    else { logRead ("super B (1 MiB)", uint64_t (i) << 20, 1ULL << 20, r, ns); ++bad; }
    OSSafeReleaseNULL (b);
  }
  b = mediaRead (client, m, 5ULL << 20, 3ULL << 20, &r, &ns);
  logRead ("super C (3 MiB at 5 MiB)", 5ULL << 20, 3ULL << 20, r, ns);
  if (b && r == kIOReturnSuccess) bad += checkMib ("C", static_cast<const uint8_t *> (b->getBytesNoCopy ()), 5, 3); else bad += 3;
  OSSafeReleaseNULL (b);
  return bad;
}

static unsigned verifyThrough (IOService *client, const char *name, unsigned (*check) (IOService *, IOMedia *))
{
  IOMedia *m = findMedia (name);
  if (!m) { IOLog ("K-ufs4: media %s not found\n", name); return 1; }
  unsigned bad = 1;
  if (static_cast<IOService *> (m)->open (client, 0, reinterpret_cast<void *> (uintptr_t (kIOStorageAccessReader)))) {
    bad = check (client, m);
    static_cast<IOService *> (m)->close (client, 0);
  } else {
    IOLog ("K-ufs4: media %s open failed\n", name);
  }
  m->release ();
  return bad;
}

// ---- S3 (v16, hakios-ufs=5): the write window, its guards and its diagnostics -------------------------------------------
// The window: the last 256 MiB of `super` (GPT entry "super" = LU2 444416..2803711, 4096 B blocks), i.e. LU2 2738176..2803711.
// Android's LP metadata ends its last extent near super sector 13.5M of 18.87M, and the window read zero from Android before the
// first run (notes/storage/s3-window-before.txt). Before anything is opened, the GPT read here must still say exactly this, and
// the window's test blocks must be zero or carry this test's own header (a previous run); otherwise nothing is written.
static constexpr uint64_t kSuperFirst = 444416, kSuperLast = 2803711, kWinBlocks = 65536;
static constexpr uint64_t kWinFirst = kSuperLast + 1 - kWinBlocks;  // 2738176
static constexpr uint32_t kTestBlocks = 1024;                      // 4 MiB at window block 0, plus window block 65535

// The run ID: the last "HAKIOS-RUN <12 hex> " written to the pmsg ring (by req*.sh on Android before the reboot), found in the
// ring's time order (header: sig, start = write cursor, size; data from +12; the same layout the kernel's ring writer uses).
static uint32_t ringRead32 (void *ctx, uint32_t off) { return *reinterpret_cast<volatile const uint32_t *> (static_cast<uint8_t *> (ctx) + off); }

static void findRunId (char id[13])
{
  for (unsigned k = 0; k < 12; k++) id[k] = 0;
  id[12] = 0;
  IODeviceMemory *mem = IODeviceMemory::withRange (0x480f0000, 0x80000);
  IOMemoryMap *map = mem ? mem->map (kIOMapAnywhere | kIOMapInhibitCache) : nullptr;
  OSSafeReleaseNULL (mem);
  if (!map) { IOLog ("K-ufs5: run id: ring map failed\n"); return; }
  const uint32_t cap = 0x80000 - 12;
  uint8_t *raw = static_cast<uint8_t *> (IOMalloc (cap)), *flat = static_cast<uint8_t *> (IOMalloc (cap));
  uint32_t sig = 0, start = 0, size = 0, n = 0;
  if (raw && flat) n = ringCopyTimeOrder (ringRead32, reinterpret_cast<void *> (map->getVirtualAddress ()), 0x80000, raw, flat, &sig, &start, &size);
  if (!n) IOLog ("K-ufs5: run id: ring header not valid (sig %08x start %u size %u)\n", sig, start, size);
  else if (!ringFindRunId (flat, n, id)) IOLog ("K-ufs5: run id: no HAKIOS-RUN line in %u ring bytes\n", n);
  else IOLog ("K-ufs5: run id %s (ring copied with aligned 32-bit loads, %u bytes)\n", id, n);
  if (raw) IOFree (raw, cap);
  if (flat) IOFree (flat, cap);
  map->release ();
}

// The test pattern of window block `index` (tests/s3_verify.py computes the same): "HKS3", the 12-character run ID, the block index
// (u64 LE), then 509 xorshift64* outputs (u64 LE) seeded by FNV-1a64(run ID) ^ index * 0x9E3779B97F4A7C15 (0 -> 1).
static void patternBlock (uint8_t *p, const char id[13], uint64_t index)
{
  uint64_t f = 0xcbf29ce484222325ULL;
  for (unsigned k = 0; k < 12; k++) { f ^= uint8_t (id[k]); f *= 0x100000001b3ULL; }
  uint64_t x = f ^ (index * 0x9E3779B97F4A7C15ULL);
  if (!x) x = 1;
  memcpy (p, "HKS3", 4);
  memcpy (p + 4, id, 12);
  for (unsigned k = 0; k < 8; k++) p[16 + k] = uint8_t (index >> (8 * k));
  for (unsigned w = 0; w < 509; w++) {
    x ^= x >> 12; x ^= x << 25; x ^= x >> 27;
    const uint64_t o = x * 0x2545F4914F6CDD1DULL;
    for (unsigned k = 0; k < 8; k++) p[24 + 8 * w + k] = uint8_t (o >> (8 * k));
  }
}

static uint32_t sum32n (const uint8_t *p, uint64_t bytes)
{
  uint32_t s = 0;
  for (uint64_t i = 0; i < bytes; i += 4) s += uint32_t (p[i]) | uint32_t (p[i + 1]) << 8 | uint32_t (p[i + 2]) << 16 | uint32_t (p[i + 3]) << 24;
  return s;
}

static int le16name (const uint8_t *e, const char *name)                 // GPT entry name (UTF-16LE at +56) equals `name`
{
  for (unsigned k = 0; k < 36; k++) {
    const uint8_t c = k < strlen (name) ? uint8_t (name[k]) : 0;
    if (e[56 + 2 * k] != c || e[57 + 2 * k]) return 0;
    if (!c) return 1;
  }
  return 1;
}

// Guard 1: the GPT (read through the transport, LBA 1..) still has "super" at exactly kSuperFirst..kSuperLast.
// Guard 2: window blocks 0..1023 and 65535 are each all-zero or start with "HKS3" (a previous S3 run); anything else (e.g. an OTA
// snapshot that took the free space) stops S3 before the window is opened.
static bool windowSafe (void)
{
  uint8_t *b = static_cast<uint8_t *> (IOMallocAligned (kTestBlocks * 4096, 4096));
  if (!b) return false;
  bool ok = false;
  do {
    if (mt6897_ufs_read (1, 1, b) != kIOReturnSuccess || memcmp (b, "EFI PART", 8)) { IOLog ("K-ufs5: guard: GPT header unreadable\n"); break; }
    uint64_t entries = 0; uint32_t count = 0, esize = 0;
    for (unsigned k = 0; k < 8; k++) entries |= uint64_t (b[72 + k]) << (8 * k);
    for (unsigned k = 0; k < 4; k++) { count |= uint32_t (b[80 + k]) << (8 * k); esize |= uint32_t (b[84 + k]) << (8 * k); }
    if (esize != 128 || !count || count > 128 || entries < 2) { IOLog ("K-ufs5: guard: GPT layout %llu/%u/%u\n", entries, count, esize); break; }
    const uint32_t eblocks = (count * 128 + 4095) / 4096;
    if (mt6897_ufs_read (entries, eblocks, b) != kIOReturnSuccess) { IOLog ("K-ufs5: guard: GPT entries unreadable\n"); break; }
    unsigned found = 0; uint64_t first = 0, last = 0;
    for (uint32_t i = 0; i < count; i++) {
      const uint8_t *e = b + i * 128;
      if (!le16name (e, "super")) continue;
      ++found;
      for (unsigned k = 0; k < 8; k++) { first |= uint64_t (e[32 + k]) << (8 * k); last |= uint64_t (e[40 + k]) << (8 * k); }
    }
    IOLog ("K-ufs5: guard: GPT super entries=%u first=%llu last=%llu (expected %llu..%llu)\n", found, first, last, kSuperFirst, kSuperLast);
    if (found != 1 || first != kSuperFirst || last != kSuperLast) break;
    unsigned zero = 0, ours = 0, other = 0;
    if (mt6897_ufs_read (kWinFirst, kTestBlocks, b) != kIOReturnSuccess) { IOLog ("K-ufs5: guard: window unreadable\n"); break; }
    for (uint32_t i = 0; i <= kTestBlocks; i++) {
      const uint8_t *p = b + uint64_t (i % kTestBlocks) * 4096;
      if (i == kTestBlocks) {                                         // the window's last block, read into slot 0 after the loop
        if (mt6897_ufs_read (kWinFirst + kWinBlocks - 1, 1, b) != kIOReturnSuccess) { other++; break; }
        p = b;
      }
      bool z = true;
      for (unsigned k = 0; k < 4096 && z; k++) z = !p[k];
      if (z) zero++; else if (!memcmp (p, "HKS3", 4)) ours++; else other++;
    }
    IOLog ("K-ufs5: guard: window test blocks zero=%u previous-S3=%u other=%u\n", zero, ours, other);
    ok = other == 0;
  } while (false);
  IOFreeAligned (b, kTestBlocks * 4096);
  return ok;
}

static IOMedia *findMediaNamed (const char *name) { return findMedia (name); }

// The write test through the window's IOMedia (all through IOStorageFamily -> Mt6897UfsBlock -> ShengUfs hostWrite4k).
static unsigned s3WriteTest (IOService *client, Mt6897UfsBlock *window)
{
  char id[13];
  findRunId (id);
  IOLog ("K-ufs5: run id %s\n", id);
  IOMedia *m = findMediaNamed ("TB375FC HakiOS scratch window Media");
  if (!m) { IOLog ("K-ufs5: window media not found\n"); return 1; }
  IOLog ("K-ufs5: window media %s size=%llu writable=%u content=%s\n", m->getName (), m->getSize (), m->isWritable (), m->getContent ());
  unsigned bad = 0;
  if (!static_cast<IOService *> (m)->open (client, 0, reinterpret_cast<void *> (uintptr_t (kIOStorageAccessReaderWriter)))) {
    IOLog ("K-ufs5: window media open (reader-writer) failed\n");
    m->release ();
    return 1;
  }
  const uint64_t bytes = uint64_t (kTestBlocks) * 4096;
  IOBufferMemoryDescriptor *out = IOBufferMemoryDescriptor::inTaskWithOptions (kernel_task, kIODirectionOut, bytes, 4096);
  IOBufferMemoryDescriptor *last = IOBufferMemoryDescriptor::inTaskWithOptions (kernel_task, kIODirectionOut, 4096, 4096);
  uint8_t *expect = static_cast<uint8_t *> (IOMallocAligned (bytes + 4096, 4096));
  if (!out || !last || !expect) { IOLog ("K-ufs5: buffer allocation failed\n"); bad = 1; goto done; }
  for (uint32_t i = 0; i < kTestBlocks; i++) patternBlock (expect + uint64_t (i) * 4096, id, i);
  patternBlock (expect + bytes, id, kWinBlocks - 1);
  memcpy (out->getBytesNoCopy (), expect, bytes);
  memcpy (last->getBytesNoCopy (), expect + bytes, 4096);
  {
    uint64_t actual = 0, ns = 0, t0 = mach_absolute_time ();
    IOReturn r = m->write (client, 0, out, nullptr, &actual);
    absolutetime_to_nanoseconds (mach_absolute_time () - t0, &ns);
    IOLog ("K-ufs5: write 4 MiB @0 status=0x%x actual=%llu in %llu us (%llu KiB/s)\n", r, actual, ns / 1000, ns ? bytes * 1000000000ULL / ns / 1024 : 0);
    if (r != kIOReturnSuccess || actual != bytes) bad++;
    actual = 0;
    r = m->write (client, (kWinBlocks - 1) * 4096, last, nullptr, &actual);
    IOLog ("K-ufs5: write last block @%llu status=0x%x actual=%llu\n", (kWinBlocks - 1) * 4096, r, actual);
    if (r != kIOReturnSuccess || actual != 4096) bad++;
    t0 = mach_absolute_time ();
    r = m->synchronize (client, 0, 0, kIOStorageSynchronizeOptionNone);
    absolutetime_to_nanoseconds (mach_absolute_time () - t0, &ns);
    IOLog ("K-ufs5: SYNCHRONIZE CACHE status=0x%x in %llu us\n", r, ns / 1000);
    if (r != kIOReturnSuccess) bad++;
  }
  {
    // Read back through the same IOMedia into fresh, zeroed buffers and compare with the pattern.
    IOReturn r; uint64_t ns = 0;
    IOBufferMemoryDescriptor *a = mediaRead (client, m, 0, bytes, &r, &ns);
    logRead ("window 4 MiB", 0, bytes, r, ns);
    const bool okA = a && r == kIOReturnSuccess && !memcmp (a->getBytesNoCopy (), expect, bytes);
    IOBufferMemoryDescriptor *z = mediaRead (client, m, (kWinBlocks - 1) * 4096, 4096, &r, &ns);
    const bool okZ = z && r == kIOReturnSuccess && !memcmp (z->getBytesNoCopy (), expect + bytes, 4096);
    IOLog ("K-ufs5: readback 4 MiB %s sum32=%08x; last block %s sum32=%08x; header '%.16s'\n", okA ? "match" : "MISMATCH",
           sum32n (expect, bytes), okZ ? "match" : "MISMATCH", sum32n (expect + bytes, 4096), reinterpret_cast<const char *> (expect));
    if (!okA) bad++;
    if (!okZ) bad++;
    OSSafeReleaseNULL (a);
    OSSafeReleaseNULL (z);
  }
  {
    // Negative tests: each must be refused, and none may reach the device (the transport's command counter must not move).
    uint8_t *one = expect;                                            // any 4 KiB source
    uint64_t before = mt6897_ufs_commands (), actual = 0;
    IOReturn r = m->write (client, kWinBlocks * 4096, last, nullptr, &actual);      // one past the window's end, through IOMedia
    IOLog ("K-ufs5: NEG window offset 65536 via IOMedia: status=0x%x actual=%llu %s\n", r, actual, r != kIOReturnSuccess && !actual ? "refused" : "NOT REFUSED");
    if (r == kIOReturnSuccess || actual) bad++;
    IOStorageCompletion c = { nullptr, [] (void *, void *, IOReturn, UInt64) {}, nullptr };
    r = window->doAsyncReadWrite (last, kWinBlocks, 1, nullptr, &c);                // the same, straight at the window device
    IOLog ("K-ufs5: NEG window block 65536 via the device: status=0x%x %s\n", r, r == kIOReturnBadArgument ? "refused" : "NOT REFUSED");
    if (r != kIOReturnBadArgument) bad++;
    r = mt6897_ufs_write (kWinFirst - 1, 1, one);                                   // LU2 2738175, straight at the transport
    IOLog ("K-ufs5: NEG transport LBA %llu: status=0x%x %s\n", kWinFirst - 1, r, r == kIOReturnBadArgument ? "refused" : "NOT REFUSED");
    if (r != kIOReturnBadArgument) bad++;
    r = mt6897_ufs_write (kWinFirst + kWinBlocks - 1, 2, one);                      // crosses the window's end
    IOLog ("K-ufs5: NEG transport LBA %llu x2 (crosses the end): status=0x%x %s\n", kWinFirst + kWinBlocks - 1, r, r == kIOReturnBadArgument ? "refused" : "NOT REFUSED");
    if (r != kIOReturnBadArgument) bad++;
    IOMedia *super = findMedia ("super");                                            // the whole-disk tree stays read-only
    if (super) {
      if (static_cast<IOService *> (super)->open (client, 0, reinterpret_cast<void *> (uintptr_t (kIOStorageAccessReaderWriter)))) {
        actual = 0;
        r = super->write (client, (kWinFirst - kSuperFirst) * 4096, last, nullptr, &actual);
        static_cast<IOService *> (super)->close (client, 0);
      } else {
        r = kIOReturnNotWritable;                                    // refused at open: the media is not writable
      }
      IOLog ("K-ufs5: NEG super IOMedia write at the window: status=0x%x actual=%llu %s\n", r, actual, r != kIOReturnSuccess && !actual ? "refused" : "NOT REFUSED");
      if (r == kIOReturnSuccess || actual) bad++;
      super->release ();
    }
    const uint64_t after = mt6897_ufs_commands ();
    IOLog ("K-ufs5: NEG transport commands before=%llu after=%llu %s\n", before, after, after == before ? "(none reached the device)" : "(MOVED: other I/O or a leak)");
    if (after != before) bad++;
  }
done:
  if (expect) IOFreeAligned (expect, bytes + 4096);
  OSSafeReleaseNULL (out);
  OSSafeReleaseNULL (last);
  static_cast<IOService *> (m)->close (client, 0);
  m->release ();
  return bad;
}

extern "C" volatile uint64_t native_ufs_irqs;

static Mt6897UfsBlock *publishWindow (IOService *provider);

// ---- v17 (R2, hakios-ufs=6): the SHNGROOT windows of GPT partition `hakios` as read-only 512-byte-block disks ------------
// Reused from ShengUfs 02a67a7 (BSD-2-Clause-Patent): RootWindowRead.h ufsReadWindow (byte for byte) and the NativeUfsBlock window
// device shape (NativeUfs.cpp:1897-1963 block size 512, 2416-2446 internal/virtual protocol + solid-state characteristics,
// 2448-2529 doAsyncReadWrite through ufsReadWindow); RootPublication.h ufsBuildRootPlan (SystemOS first, OS last).
// Not reused yet: the VerifiedRoot block verification (verify() is a pass-through here; R5) and the root-matching hand-off (R3).
#include <IOKit/storage/IOStorageDeviceCharacteristics.h>
#include <IOKit/storage/IOStorageProtocolCharacteristics.h>
#include "RootTransportLayout.h"
#include "RootWindowRead.h"
#include "RootPublication.h"

struct Mt6897RootInfo {                                             // POD mirror of Mt6897Ufs.cpp
  uint64_t first, last, imageBytes;
  uint32_t status, windows, objects, magic0, magic1, gptEntries;
  struct { char name[32]; uint64_t offset, size; uint8_t sha256[32]; } window[4];
};
extern "C" bool mt6897_ufs_shngroot (Mt6897RootInfo *info, const char **why);
extern "C" unsigned native_ufs_store_mode (void);
static void logRamBlockLater (const char *when);                     // v18c, defined below

class Mt6897UfsRootWindow : public IOBlockStorageDevice {
  OSDeclareDefaultStructors (Mt6897UfsRootWindow)
  uint8_t *bounce = nullptr;                                         // kDataMax, as NativeUfsBlock's bounce
  IOLock *gate = nullptr;
  uint64_t absolute = 0, bytes = 0;                                  // window start on LU2 (bytes) and its size
  char label[48] = {};
  char window[32] = {};
  bool online = false;
public:
  void configure (uint64_t abs, uint64_t size, const char *name) { absolute = abs; bytes = size; snprintf (label, sizeof (label), "SHNGROOT %s", name); strlcpy (window, name, sizeof (window)); }
  uint64_t getBytes () const { return bytes; }
  bool authenticatesVolume (const char *uuid, uint8_t *digest);
  bool start (IOService *) override;
  void stop (IOService *) override;
  void free () override;
  IOReturn doEjectMedia () override { return kIOReturnUnsupported; }
  IOReturn doFormatMedia (UInt64) override { return kIOReturnUnsupported; }
  UInt32 doGetFormatCapacities (UInt64 *, UInt32) const override { return 0; }
  char *getVendorString () override { return const_cast<char *> ("TB375FC"); }
  char *getProductString () override { return label; }
  char *getRevisionString () override { return const_cast<char *> ("R2"); }
  char *getAdditionalDeviceInfoString () override { return const_cast<char *> ("Mt6897Ufs: SHNGROOT window, read-only"); }
  IOReturn reportBlockSize (UInt64 *v) override { *v = 512; return kIOReturnSuccess; }
  IOReturn reportMaxValidBlock (UInt64 *v) override { *v = bytes / 512 - 1; return kIOReturnSuccess; }
  IOReturn reportEjectability (bool *v) override { *v = false; return kIOReturnSuccess; }
  IOReturn reportRemovability (bool *v) override { *v = false; return kIOReturnSuccess; }
  IOReturn reportWriteProtection (bool *v) override { *v = true; return kIOReturnSuccess; }
  IOReturn reportMediaState (bool *present, bool *changed) override { *present = online; if (changed) *changed = false; return kIOReturnSuccess; }
  IOReturn doSynchronizeCache () override { return kIOReturnSuccess; }
  IOReturn doSynchronize (UInt64, UInt64, IOOptionBits) override { return kIOReturnSuccess; }
  IOReturn getWriteCacheState (bool *v) override { *v = false; return kIOReturnSuccess; }
  IOReturn setWriteCacheState (bool) override { return kIOReturnUnsupported; }
  IOReturn doAsyncReadWrite (IOMemoryDescriptor *, UInt64, UInt64, IOStorageAttributes *, IOStorageCompletion *) override;
};
OSDefineMetaClassAndStructors (Mt6897UfsRootWindow, IOBlockStorageDevice)

bool Mt6897UfsRootWindow::start (IOService *provider)
{
  if (!ufsWindowGeometry (absolute, bytes) || !IOBlockStorageDevice::start (provider)) return false;
  gate = IOLockAlloc ();
  bounce = static_cast<uint8_t *> (IOMallocAligned (kDataMax, 4096));
  if (!gate || !bounce) return false;
  // As NativeUfsBlock::start: internal, virtual interconnect (so Disk Arbitration does not defer it), solid-state medium.
  OSDictionary *protocol = OSDictionary::withCapacity (2);
  OSString *location = OSString::withCString (kIOPropertyInternalKey);
  OSString *interconnect = OSString::withCString (kIOPropertyPhysicalInterconnectTypeVirtual);
  const bool identified = protocol && location && interconnect &&
      protocol->setObject (kIOPropertyPhysicalInterconnectLocationKey, location) &&
      protocol->setObject (kIOPropertyPhysicalInterconnectTypeKey, interconnect) &&
      setProperty (kIOPropertyProtocolCharacteristicsKey, protocol);
  OSSafeReleaseNULL (interconnect); OSSafeReleaseNULL (location); OSSafeReleaseNULL (protocol);
  if (!identified) return false;
  OSDictionary *characteristics = OSDictionary::withCapacity (1);
  OSString *medium = OSString::withCString (kIOPropertyMediumTypeSolidStateKey);
  if (characteristics && medium && characteristics->setObject (kIOPropertyMediumTypeKey, medium))
    setProperty (kIOPropertyDeviceCharacteristicsKey, characteristics);
  OSSafeReleaseNULL (medium); OSSafeReleaseNULL (characteristics);
  setProperty ("Mt6897Ufs SHNGROOT window", true);
  online = true;
  registerService ();
  IOLog ("K-ufs6: window device published: %s at LU2 byte %llu (LBA %llu), %llu bytes, read-only, 512-byte blocks\n", label, absolute,
         absolute / 4096, bytes);
  return true;
}

IOReturn Mt6897UfsRootWindow::doAsyncReadWrite (IOMemoryDescriptor *buffer, UInt64 block, UInt64 count, IOStorageAttributes *,
                                               IOStorageCompletion *completion)
{
  if (!buffer || !completion || !completion->action || !count || block >= bytes / 512 || count > bytes / 512 - block ||
      buffer->getLength () < count * 512) return kIOReturnBadArgument;
  if (buffer->getDirection () != kIODirectionIn) return kIOReturnNotWritable;
  if (!online) return kIOReturnNotReady;
  struct Operations {
    IOMemoryDescriptor *buffer;
    IOLock *gate;
    void lock () { IOLockLock (gate); }                             // one bounce per window: serialize its requests
    void unlock () { IOLockUnlock (gate); }
    IOReturn read (uint64_t lba, uint32_t blocks, void *out) { return mt6897_ufs_read (lba, blocks, out); }
    IOReturn verify (uint64_t, const void *, size_t) { return kIOReturnSuccess; }   // R5: VerifiedRoot block hashes
    uint64_t copy (uint64_t offset, const void *data, uint64_t length) { return buffer->writeBytes (offset, data, length); }
  } operations = { buffer, gate };
  UfsWindowResult outcome = ufsReadWindow (operations, absolute, bytes, block, count, bounce);
  if (outcome.status != kIOReturnSuccess)
    IOLog ("K-ufs6: window read FAILED %s block=%llu count=%llu done=%llu status=0x%x\n", label, block, count, outcome.done, outcome.status);
  completion->action (completion->target, completion->parameter, outcome.status, outcome.done);
  return kIOReturnSuccess;
}

// ---- v18 (R3): owner-root authentication of a window, UUID only (DEVELOPMENT STAGE, weaker than the design) -----------------------
// The owner-root kernel patches (offline-owner-root-binding-audit) ask SourceRootBinding.cpp (billyham07/UniXNU-tb375fc cc4da0e,
// BSD-2-Clause-Patent, unchanged) whether a mounted BSD device is backed by an authenticated UFS window; it walks the IOMedia's
// providers and calls native_ufs_block_authenticates on each, as ShengUfs NativeUfsBlock::authenticatesVolume and billyham07
// Tb375fcUfs::authenticatesVolume do. Ours is billyham07's tb_unverified=1 mode: a window accepts exactly ONE volume UUID, the one the
// OS profile pins for that window (21H461: OS 04769D26-..., SystemOS 8846FE78-...), and nothing is verified per block. The full
// VerifiedRoot hash-table policy (ShengUfs, ~82 MB for OS + SystemOS) does not fit the 64 MiB boot image; R5 restores it. It acts
// only with hakios-ufs=7 AND hakios-root-unverified=1, both explicit, and the digest it returns is all zero.
extern "C" volatile uint32_t native_ufs_integrity_failures;
volatile uint32_t native_ufs_integrity_failures = 0;
static const struct { const char *window, *uuid; } kWindowVolume[] = {
  { "OS", "04769D26-2CA0-4825-B443-E2E5F88300F2" },                   // profiles/os/ipados-17.7.11-21H461 [root] os_volume_uuid
  { "SystemOS", "8846FE78-2910-4297-AF97-D59BB6F8FC16" },             // build-xnu-4k-baseline.sh XNU_OWNER_CACHE_VOLUME_UUID (21H461)
};
static bool unverifiedRootAllowed (void)
{
  uint32_t v = 0;
  return mt6897_ufs_mode () == 7 && PE_parse_boot_argn ("hakios-root-unverified", &v, sizeof (v)) && v == 1;
}
bool Mt6897UfsRootWindow::authenticatesVolume (const char *uuid, uint8_t *digest)
{
  if (digest) bzero (digest, 48);
  if (!uuid || !gate || !unverifiedRootAllowed ()) return false;
  IOLockLock (gate);
  bool valid = false;
  if (online && !__atomic_load_n (&native_ufs_integrity_failures, __ATOMIC_ACQUIRE))
    for (const auto &w : kWindowVolume)
      if (!strcmp (window, w.window) && !strcmp (uuid, w.uuid)) valid = true;
  IOLockUnlock (gate);
  IOLog ("K-ufs7: owner-root query: window %s volume %s -> %s (UUID only, unverified)\n", window, uuid, valid ? "AUTHENTICATED" : "refused");
  return valid;
}
// -1: not one of our windows (SourceRootBinding keeps walking up), 1 authenticated, 0 refused.
extern "C" int native_ufs_block_authenticates (IOService *provider, const char *uuid, uint8_t *digest)
{
  if (!provider || strcmp (provider->getMetaClass ()->getClassName (), "Mt6897UfsRootWindow")) return -1;
  return static_cast<Mt6897UfsRootWindow *> (provider)->authenticatesVolume (uuid, digest) ? 1 : 0;
}

void Mt6897UfsRootWindow::stop (IOService *provider)
{
  if (gate) { IOLockLock (gate); online = false; IOLockUnlock (gate); }
  IOBlockStorageDevice::stop (provider);
}

void Mt6897UfsRootWindow::free ()
{
  if (bounce) { IOFreeAligned (bounce, kDataMax); bounce = nullptr; }
  if (gate) { IOLockFree (gate); gate = nullptr; }
  IOBlockStorageDevice::free ();
}

static void logProp (IORegistryEntry *e, const char *key, const char *tag)
{
  OSObject *o = e->getProperty (key);
  if (OSString *s = OSDynamicCast (OSString, o)) IOLog (" %s=%s", tag, s->getCStringNoCopy ());
  else if (OSData *d = OSDynamicCast (OSData, o)) IOLog (" %s=<%u bytes>", tag, d->getLength ());
  else if (OSNumber *n = OSDynamicCast (OSNumber, o)) IOLog (" %s=%llu", tag, n->unsigned64BitValue ());
  else if (OSBoolean *b = OSDynamicCast (OSBoolean, o)) IOLog (" %s=%u", tag, b->getValue ());
}

// Everything IOKit built above the window devices: the window IOMedia, and (if APFS matched) its container and volume objects.
static void logWindowTree (IOService *window, unsigned depth)
{
  OSIterator *it = window->getChildIterator (gIOServicePlane);
  while (it) {
    IORegistryEntry *e = OSDynamicCast (IORegistryEntry, it->getNextObject ());
    if (!e) break;
    IOLog ("K-ufs6: %*s%s (%s)", int (depth * 2), "", e->getName (), e->getMetaClass ()->getClassName ());
    logProp (e, "Content", "content"); logProp (e, "Content Hint", "hint"); logProp (e, "BSD Name", "bsd");
    logProp (e, "UUID", "uuid"); logProp (e, "Size", "size"); logProp (e, "Writable", "writable"); logProp (e, "Whole", "whole");
    logProp (e, "Role", "role"); logProp (e, "FullName", "fullname");
    IOLog ("\n");
    if (depth < 8) if (IOService *s = OSDynamicCast (IOService, e)) logWindowTree (s, depth + 1);
  }
  OSSafeReleaseNULL (it);
}

static void shngrootWindows (IOService *provider)
{
  static Mt6897RootInfo info;
  const char *why = "unknown";
  if (!mt6897_ufs_shngroot (&info, &why)) { IOLog ("K-ufs6: SHNGROOT: GPT/partition FAILED: %s\n", why); return; }
  IOLog ("K-ufs6: SHNGROOT: partition hakios LBA %llu..%llu (GPT entries %u), first block magic %08x %08x, manifest status %u "
         "(0 ok, 1 none, 2 version/count, 3 hash, 4 bounds, 5 names, 6 overlap, 7 attributes), image %llu bytes, %u windows %u objects\n",
         info.first, info.last, info.gptEntries, info.magic0, info.magic1, info.status, info.imageBytes, info.windows, info.objects);
  if (info.status != 0) { IOLog ("K-ufs6: SHNGROOT: nothing published (no valid manifest)\n"); return; }
  {
    // Where the persistent Data store (ShengUfs placement: end of the partition, below the 1024 MiB log reserve) lands for the
    // 16 GiB seed of 2026-11-30. Logged only; it is opened (and becomes the only writable range) by NativeRamBlock with data-persist.
    const uint64_t reserve = 262144, data = 4194304, first = info.last + 1 - reserve - data;
    IOLog ("K-ufs6: Data store (16 GiB seed): LU2 LBA %llu..%llu, image ends at LBA %llu, data-persist=%u\n", first, first + data - 1,
           info.first + (info.imageBytes + 4095) / 4096 - 1, native_ufs_store_mode ());
  }
  const char *names[4] = {};
  for (uint32_t i = 0; i < info.windows; ++i) {
    names[i] = info.window[i].name;
    IOLog ("K-ufs6: window %u %s offset %llu size %llu sha256 %02x%02x%02x%02x%02x%02x%02x%02x...\n", i, info.window[i].name,
           info.window[i].offset, info.window[i].size, info.window[i].sha256[0], info.window[i].sha256[1], info.window[i].sha256[2],
           info.window[i].sha256[3], info.window[i].sha256[4], info.window[i].sha256[5], info.window[i].sha256[6], info.window[i].sha256[7]);
  }
  UfsRootPlan plan;
  if (!ufsBuildRootPlan (names, info.windows, plan)) { IOLog ("K-ufs6: SHNGROOT: window set refused (needs OS and SystemOS)\n"); return; }
  Mt6897UfsRootWindow *published[4] = {};
  for (unsigned p = 0; p < plan.count; ++p) {                       // ShengUfs order: SystemOS first, OS last
    const unsigned i = plan.order[p];
    Mt6897UfsRootWindow *w = OSTypeAlloc (Mt6897UfsRootWindow);
    if (w) w->configure (info.first * 4096 + info.window[i].offset, info.window[i].size, info.window[i].name);
    const char *step = !w ? "alloc" : !w->init (nullptr) ? "init" : !w->attach (provider) ? "attach" : !w->start (provider) ? "start" : nullptr;
    if (step) { IOLog ("K-ufs6: FAILED window %s: %s\n", info.window[i].name, step); OSSafeReleaseNULL (w); continue; }
    published[i] = w;
  }
  if (mt6897_ufs_mode () == 7) {                                     // v18: the root mount (root-matching) runs from here on
    IOLog ("K-ufs7: windows published for the owner root (root-matching OS 04769D26-..., unverified=%u, data-persist=%u)\n",
           unverifiedRootAllowed () ? 1 : 0, native_ufs_store_mode ());
    IOSleep (2000);
    logRamBlockLater ("2 s after the root windows");                // v18c: store state and the Data IOMedia, before the Data mount
  }
  IOSleep (mt6897_ufs_mode () == 7 ? 6000 : 8000);                  // let IOBlockStorageDriver, the partition schemes and APFS match
  for (unsigned i = 0; i < info.windows; ++i) {
    if (!published[i]) continue;
    IOLog ("K-ufs6: tree of window %s:\n", info.window[i].name);
    logWindowTree (published[i], 1);
  }
  if (mt6897_ufs_mode () == 7) logRamBlockLater ("8 s after the root windows");
  IOLog ("K-ufs6: SHNGROOT done (%u windows published; root: %s)\n", info.windows,
         mt6897_ufs_mode () == 7 ? "owner root by UUID (v18)" : "unchanged, md0");
}

static void diagnostics (IOService *client, IOService *provider)
{
  // v18 (mode 7): the root windows first and at once; bsd_init is waiting for the root-matching IOMedia. The S2 read checks follow.
  if (mt6897_ufs_mode () == 7) shngrootWindows (provider);
  IOSleep (3000);                                                   // let IOBlockStorageDriver and IOGUIDPartitionScheme publish
  unsigned count = 0;
  OSIterator *it = IOService::getMatchingServices (IOService::serviceMatching ("IOMedia"));
  while (it) {
    OSObject *o = it->getNextObject ();
    if (!o) break;
    if (!isMedia (o)) continue;
    IOMedia *m = static_cast<IOMedia *> (o);
    if (count < 11 || !strcmp (m->getName (), "super") || !strcmp (m->getName (), "userdata")) logMedia (m, count);
    ++count;
  }
  OSSafeReleaseNULL (it);
  IOLog ("K-ufs4: IOMedia count %u (whole disk + partitions)\n", count);
  const unsigned bad = verifyThrough (client, "misc", verifyMisc) + verifyThrough (client, "super", verifySuper);
  IOLog ("K-ufs4: VERIFY %s (%u mismatches: misc read, super A 8 MiB, B 8x1 MiB, C 3 MiB at 5 MiB)\n", bad ? "FAIL" : "PASS", bad);
  // 5 only. v17's mode 6 opens NO write window: the only window ever writable from now on is the persistent Data store at the end
  // of `hakios` (R4/R6, the ShengUfs data-persist store); the super-tail S3 test window stays a mode-5 diagnostic.
  if (mt6897_ufs_mode () == 5) {
    unsigned s3 = 1;
    if (!windowSafe ()) IOLog ("K-ufs5: S3 not started: a guard failed, nothing was opened or written\n");
    else if (!mt6897_ufs_window_open (kWinFirst, kWinBlocks)) IOLog ("K-ufs5: S3 not started: window open refused\n");
    else if (Mt6897UfsBlock *w = publishWindow (provider)) {
      IOLog ("K-ufs5: window open: LU2 %llu..%llu (%llu blocks), the only writable range\n", kWinFirst, kWinFirst + kWinBlocks - 1, kWinBlocks);
      IOSleep (2000);                                                // let IOBlockStorageDriver publish the window IOMedia
      s3 = s3WriteTest (client, w);
    }
    IOLog ("K-ufs5: WRITE VERIFY %s (%u failures)\n", s3 ? "FAIL" : "PASS", s3);
  }
  if (mt6897_ufs_mode () == 6) shngrootWindows (provider);           // v17 (R2)
  IOLog ("K-ufs4: interrupts %llu; done\n", native_ufs_irqs);
}

static Mt6897UfsBlock *publishWindow (IOService *provider)
{
  Mt6897UfsBlock *w = OSTypeAlloc (Mt6897UfsBlock);
  if (w) w->configure (kWinFirst, kWinBlocks, true, "HakiOS scratch window");
  const char *step = !w ? "alloc" : !w->init (nullptr) ? "init" : !w->attach (provider) ? "attach" : !w->start (provider) ? "start" : nullptr;
  if (step) { IOLog ("K-ufs5: FAILED window device %s\n", step); OSSafeReleaseNULL (w); return nullptr; }
  return w;
}

// ---- v18c: the NativeRamBlock instance (the Data disk) --------------------------------------------------------------------------
// The kernel's personality for it (KernelConfigTables, XNU_NATIVE_RAM_BLOCK: IOClass NativeRamBlock, IOProviderClass IOResources,
// IOResourceMatch IOBSD) is matched as soon as IOBSD is published, which on this board is BEFORE mt6897_ufs_block_start registers the
// class late (v18b device run: 'Couldn't alloc class "NativeRamBlock"' x2, then "K-ufs4: NativeRamBlock class registered", then
// Data mount ENOENT: no instance). Choice (a): after the late registration, publish a resource. IOService::publishResource sets it
// on IOResources and calls gIOResources->registerService() (iokit/Kernel/IOService.cpp:4980-4994), which re-runs matching of every
// IOResources personality. The already-matched ones keep their IOMatchCategory, and NativeRamBlock's personality now finds its class.
// Then wait (bounded) for the instance, and log what the Data mount will look for.
extern "C" {
extern volatile uint32_t native_ram_block_ready, native_data_persist_state, native_data_persist_header;
extern volatile uint64_t native_ram_block_bytes, native_data_persist_first_lba, native_data_persist_writes, native_data_persist_loaded,
    native_data_persist_pages;
}
static const char kDataVolumeUUID[] = "04FE87A1-4392-4238-8CB3-B37A004EC5D7";   // OWNER_DATA_VOLUME_UUID (the 16 GiB seed 83906bbb)

// Every IOMedia below `root` (depth-first): BSD name, size, UUID, content; returns the BSD name of the one with the Data UUID
// and (v20) the BSD name of the first media (the RamBlock's whole-disk media).
static void listMediaBelow (IORegistryEntry *root, unsigned depth, char *dataBsd, size_t dataBsdSize, char *firstBsd = nullptr,
                            size_t firstBsdSize = 0)
{
  OSIterator *it = root->getChildIterator (gIOServicePlane);
  while (it) {
    IORegistryEntry *e = OSDynamicCast (IORegistryEntry, it->getNextObject ());
    if (!e) break;
    if (isMedia (e)) {
      OSString *bsd = OSDynamicCast (OSString, e->getProperty ("BSD Name"));
      OSString *uuid = OSDynamicCast (OSString, e->getProperty ("UUID"));
      IOLog ("K-ufs8:   media %s bsd=%s size=%llu uuid=%s content=%s\n", e->getName (), bsd ? bsd->getCStringNoCopy () : "-",
             static_cast<IOMedia *> (e)->getSize (), uuid ? uuid->getCStringNoCopy () : "-", static_cast<IOMedia *> (e)->getContent ());
      if (uuid && bsd && !strcmp (uuid->getCStringNoCopy (), kDataVolumeUUID)) strlcpy (dataBsd, bsd->getCStringNoCopy (), dataBsdSize);
      if (firstBsd && bsd && !firstBsd[0]) strlcpy (firstBsd, bsd->getCStringNoCopy (), firstBsdSize);
    }
    if (depth < 10) listMediaBelow (e, depth + 1, dataBsd, dataBsdSize, firstBsd, firstBsdSize);
  }
  OSSafeReleaseNULL (it);
}

static void logRamBlock (IOService *ram, const char *when)
{
  char dataBsd[32] = "", wholeBsd[32] = "";
  IOLog ("K-ufs8: RamBlock %s: instance %s, ready=%u bytes=%llu; store state=%u (0 off 1 blank 2 resumed 3 fresh 4 refused 5 degraded"
         " 6 ro 7 kept) header=%u first_lba=%llu pages=%llu loaded=%llu writes=%llu\n", when, ram ? "started" : "NONE",
         native_ram_block_ready, native_ram_block_bytes, native_data_persist_state, native_data_persist_header,
         native_data_persist_first_lba, native_data_persist_pages, native_data_persist_loaded, native_data_persist_writes);
  if (ram) listMediaBelow (ram, 0, dataBsd, sizeof (dataBsd), wholeBsd, sizeof (wholeBsd));
  // v20: the Data seed is a raw APFS container on the RamBlock's whole-disk media (content hint empty, no partition scheme), so no
  // IOMedia carries the volume UUID: the Data mount opens that disk and APFS checks the volume UUID at mount (v19: "disk1s1
  // vol-uuid: 04FE87A1-..." and mount-complete, while this line said MISSING). Only report MISSING when there is no media at all.
  if (dataBsd[0]) IOLog ("K-ufs8: the Data mount looks for volume UUID %s: IOMedia %s\n", kDataVolumeUUID, dataBsd);
  else if (wholeBsd[0]) IOLog ("K-ufs8: the Data mount looks for volume UUID %s: raw APFS container on %s (no per-volume IOMedia; APFS checks"
                               " the volume UUID at mount)\n", kDataVolumeUUID, wholeBsd);
  else IOLog ("K-ufs8: the Data mount looks for volume UUID %s: MISSING (no RamBlock media)\n", kDataVolumeUUID);
}

static void startRamBlock (void)
{
  IOService::publishResource ("HakiOSNativeRamBlock");             // re-runs IOResources matching (see above)
  OSDictionary *matching = IOService::serviceMatching ("NativeRamBlock");
  IOService *ram = matching ? IOService::waitForMatchingService (matching, 10ULL * NSEC_PER_SEC) : nullptr;
  OSSafeReleaseNULL (matching);
  if (!ram) { IOLog ("K-ufs8: RamBlock instance NOT started within 10 s (no Data disk)\n"); return; }
  IOSleep (1500);                                                    // let IOBlockStorageDriver publish the Data IOMedia and APFS match
  OSNumber *size = OSDynamicCast (OSNumber, ram->getProperty ("Size"));
  IOLog ("K-ufs8: RamBlock instance started (bsd=see below, size=%llu, store=data-persist %u)\n", size ? size->unsigned64BitValue () :
         native_ram_block_bytes, native_ufs_store_mode ());
  logRamBlock (ram, "at start");
  ram->release ();
}

// Called from the mode-7 diagnostics after the root windows: the store is attached when the kernel selects the Data seed.
static void logRamBlockLater (const char *when)
{
  IOService *ram = nullptr;
  OSIterator *it = IOService::getMatchingServices (IOService::serviceMatching ("NativeRamBlock"));
  if (it) { ram = OSDynamicCast (IOService, it->getNextObject ()); if (ram) ram->retain (); it->release (); }
  logRamBlock (ram, when);
  OSSafeReleaseNULL (ram);
}

// ---- v18d: a compact status line every 10 s, and the first Data-disk failure made loud (+ fail-stop) ----------------------------
// The v18c run filled the ring with IOBlockStorageDriver's "disk1: device is not ready" (disk1 = the NativeRamBlock Data disk, which
// is published before the windows). That is NativeRamBlock::doAsyncReadWrite returning kIOReturnNotReady for a WRITE of a >2 GiB disk
// that has no direct store (RamBlock NativeRamBlock.cpp:269-293): the store was attached but not read-write. RamBlock makes a store
// read-write only when it is resumed or made Fresh, and Fresh needs sheng-data-reset=1|2 ("Install and boot",
// NativeRamBlock.cpp:76-82, 110-121). A blank store (our first boot) stays state 1, so APFS's writes to Data are refused forever.
// v18d: the menu's default entry "i" passes sheng-data-reset=1 once, and this monitor names it if it happens again.
extern "C" {
extern volatile uint64_t mt6897_io_errors, native_ram_block_failures, native_data_persist_errors;
extern volatile uint32_t mt6897_io_last_error;
extern const char *volatile mt6897_io_last_what;
extern volatile uint64_t native_ufs_irqs;
void mt6897_fail_stop (const char *why);
const char *mt6897_ufs_transport_state (void);
}
static thread_call_t gStatusCall;
static uint32_t gStatusSeconds;
static const char *storeStateName (uint32_t s)
{
  static const char *names[] = { "off", "BLANK (never initialised: needs sheng-data-reset=1, Install and boot)", "resumed", "fresh",
                                 "REFUSED/failed", "DEGRADED after an I/O error", "resumed read-only", "KEPT (another seed's store)" };
  return s < 8 ? names[s] : "?";
}
static void statusTick (thread_call_param_t, thread_call_param_t)
{
  gStatusSeconds += 10;
  IOLog ("K-ufs9: status t=%us transport=%s cmds=%llu io_errors=%llu last=%s/0x%x irqs=%llu | ram ready=%u failures=%llu | "
         "store mode=%u state=%u header=%u first=%llu writes=%llu errors=%llu | wait max=%llums slow=%llu\n", gStatusSeconds,
         mt6897_ufs_transport_state (),
         mt6897_ufs_commands (), mt6897_io_errors, mt6897_io_last_what, mt6897_io_last_error, native_ufs_irqs, native_ram_block_ready,
         native_ram_block_failures, native_ufs_store_mode (), native_data_persist_state, native_data_persist_header,
         native_data_persist_first_lba, native_data_persist_writes, native_data_persist_errors, mt6897_ufs_max_wait_ms (),
         mt6897_ufs_slow_waits ());
  static bool dataFlagged, ramFlagged;
  const uint32_t s = native_data_persist_state;
  // native_data_persist_pages is set when NativeRamBlock attaches the store (the kernel asked for the Data volume).
  if (!dataFlagged && native_ufs_store_mode () == 2 && native_data_persist_pages && (s == 1 || s == 4 || s == 5 || s == 7)) {
    dataFlagged = true;
    IOLog ("K-ufs9: FIRST DATA FAILURE: the Data store is not read-write: state %u = %s (header %u, LBA %llu). A Data disk over 2 GiB "
           "then refuses every write (kIOReturnNotReady -> 'device is not ready').\n", s, storeStateName (s), native_data_persist_header,
           native_data_persist_first_lba);
    mt6897_fail_stop ("Data store not read-write (see K-ufs9 FIRST DATA FAILURE)");
  }
  if (!ramFlagged && native_ram_block_failures) {
    ramFlagged = true;
    IOLog ("K-ufs9: FIRST RAMBLOCK FAILURE: %llu failed requests (store errors %llu, last transport error %s/0x%x)\n",
           native_ram_block_failures, native_data_persist_errors, mt6897_io_last_what, mt6897_io_last_error);
    mt6897_fail_stop ("NativeRamBlock request failed (see K-ufs9 FIRST RAMBLOCK FAILURE)");
  }
  uint64_t deadline;
  clock_interval_to_deadline (10, NSEC_PER_SEC, &deadline);
  thread_call_enter_delayed (gStatusCall, deadline);
}
static void startStatus (void)
{
  if (gStatusCall) return;
  gStatusCall = thread_call_allocate_with_options (statusTick, nullptr, THREAD_CALL_PRIORITY_KERNEL, 0);
  if (!gStatusCall) return;
  uint64_t deadline;
  clock_interval_to_deadline (10, NSEC_PER_SEC, &deadline);
  thread_call_enter_delayed (gStatusCall, deadline);
}

extern "C" void mt6897_ufs_block_start (void)
{
  startStatus ();
  OSReturn status = OSKextLoadKextWithIdentifier ("com.apple.iokit.IOStorageFamily");
  if (status != kOSReturnSuccess) { IOLog ("K-ufs4: FAILED IOStorageFamily load 0x%x\n", status); return; }
  const OSSymbol *name = OSSymbol::withCString ("IOBlockStorageDevice");
  storageParent = name ? OSMetaClass::getMetaClassWithName (name) : nullptr;
  if (name) name->release ();
  if (!storageParent || storageParent->getClassSize () != sizeof (IOBlockStorageDevice)) {
    IOLog ("K-ufs4: FAILED IOBlockStorageDevice size original=%u source=%lu\n", storageParent ? storageParent->getClassSize () : 0,
           sizeof (IOBlockStorageDevice));
    return;
  }
  void *handle = OSMetaClass::preModLoad (g_kernel_kmod_info.name);
  if (!handle) { IOLog ("K-ufs4: FAILED class registration start\n"); return; }
  mt6897_storage_base_init ();
  mt6897_storage_disk_init ();
  mt6897_storage_ram_init ();                                       // v18b: NativeRamBlock, before IOBSD makes its personality match
  status = OSMetaClass::postModLoad (handle);
  if (status != kOSReturnSuccess) { IOLog ("K-ufs4: FAILED class registration 0x%x\n", status); return; }
  {
    const OSSymbol *ram = OSSymbol::withCString ("NativeRamBlock");
    const OSMetaClass *meta = ram ? OSMetaClass::getMetaClassWithName (ram) : nullptr;
    IOLog ("K-ufs4: NativeRamBlock class %s (late registration under IOBlockStorageDevice)\n", meta ? "registered" : "MISSING");
    if (ram) ram->release ();
    if (meta) startRamBlock ();                                      // v18c: the personality matched before the class existed
  }
  IOService *provider = IOService::getPlatform () ? IOService::getPlatform ()->getProvider () : nullptr;
  if (!provider) { IOLog ("K-ufs4: FAILED platform root\n"); return; }
  Mt6897UfsBlock *disk = OSTypeAlloc (Mt6897UfsBlock);
  const char *step = !disk ? "alloc" : !disk->init (nullptr) ? "init" : !disk->attach (provider) ? "attach" : !disk->start (provider) ? "start" : nullptr;
  if (step) { IOLog ("K-ufs4: FAILED block device %s\n", step); OSSafeReleaseNULL (disk); return; }
  diagnostics (disk, provider);
}
