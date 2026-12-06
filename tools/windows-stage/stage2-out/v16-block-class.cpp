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
