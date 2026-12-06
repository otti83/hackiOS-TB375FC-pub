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
static void findRunId (char id[13])
{
  memcpy (id, "000000000000", 13);
  IODeviceMemory *mem = IODeviceMemory::withRange (0x480f0000, 0x80000);
  IOMemoryMap *map = mem ? mem->map (kIOMapAnywhere | kIOMapInhibitCache) : nullptr;
  OSSafeReleaseNULL (mem);
  if (!map) { IOLog ("K-ufs5: run id: ring map failed\n"); return; }
  const uint8_t *ring = reinterpret_cast<const uint8_t *> (map->getVirtualAddress ());
  const uint32_t *h = reinterpret_cast<const uint32_t *> (ring);
  const uint32_t cap = 0x80000 - 12, start = h[1], size = h[2];
  uint8_t *flat = static_cast<uint8_t *> (IOMalloc (cap));
  if (h[0] == 0x43474244 && start < cap && size <= cap && flat) {
    uint32_t n = 0;
    if (size < cap) { memcpy (flat, ring + 12, size); n = size; }
    else { memcpy (flat, ring + 12 + start, cap - start); memcpy (flat + (cap - start), ring + 12, start); n = cap; }
    static const char tag[] = "HAKIOS-RUN ";
    for (uint32_t i = 0; i + 11 + 13 <= n; i++) {
      if (memcmp (flat + i, tag, 11)) continue;
      bool ok = flat[i + 23] == ' ';
      for (unsigned k = 0; k < 12 && ok; k++) { const uint8_t c = flat[i + 11 + k]; ok = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'); }
      if (ok) memcpy (id, flat + i + 11, 12);                        // keep the last one in time order
    }
  } else {
    IOLog ("K-ufs5: run id: ring header not valid (sig %08x start %u size %u)\n", h[0], start, size);
  }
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
