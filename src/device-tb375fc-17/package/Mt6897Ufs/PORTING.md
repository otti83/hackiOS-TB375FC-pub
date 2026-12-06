# Mt6897Ufs: the ShengUfs port for MT6897 (TB375FC), read-only (S2)

The plan is in `notes/storage/UFS-REUSE-PLAN.md`, which the user approved on 2026-11-30. The policy is `docs/DRIVER_POLICY.md`.

## Where each part comes from

| File | Origin | License | State |
| --- | --- | --- | --- |
| `RootTransportLayout.h` `RootQueue.h` `TransferPoll.h` `CompletionWait.h` `RootCommands.h` `RootDiagnostics.h` | UniXNU/ShengUfs `02a67a7` | BSD-2-Clause (`LICENSE.ShengUfs`; the files are tagged BSD-2-Clause-Patent) | **Unchanged copies.** `tests/mt6897_ufs_static_test.py` checks their hashes against `third_party/ufs-compare/ShengUfs` |
| `Mt6897Ufs.cpp`, the port glue | ShengUfs `NativeUfs.cpp` `02a67a7`: `UfsHost`, `recordTransport`, `cacheCivac` / `cacheInvalidate`, `hostWrite`, `hostWaitCompletion`, `hostInterrupt`, `hostEnableInterrupt`, `hostDmaAddress`, the `hostBringUp` frame, the `NativeUfs` class and its probe | BSD-2-Clause | Ported. See "Changed" below |
| `Mt6897UfsPlatform.h`, `mtkPowerModeHs` / `mtkChangePwrMode` | billyham07/UniXNU-tb375fc `cc4da0e`, `package/Tb375fcDiag.c:290-338` | BSD-2-Clause-Patent (`LICENSE.UniXNU-tb375fc`) | Ported. The UIC helper is ours; the attribute list and order are theirs |
| `Mt6897UfsPlatform.h`, everything else | HakiOS v14 (`xnu-hakios` `84e0b00`, device-verified) and the vendor sequence of the MT6897 `ufs-mediatek.c` (`12b6f0b`, GPL-2.0) | ours (BSD-2-Clause-Patent) | Our own code. The GPL source was used as a reference for the sequence only, with no code copied (`notes/storage/compare-linux-mtk.md`) |
| `Mt6897UfsBlock.cpp` | billyham07/UniXNU-tb375fc `cc4da0e`, `package/Tb375fcUfs.cpp:78-262` and `:298-316` (late registration under the original `IOBlockStorageDevice`) | BSD-2-Clause-Patent | Ported. See "Changed" below |
| `scripts/build-mt6897-ufs.py` | billyham07 `scripts/build-tb375fc-storage.py:31-77` (after UniXNU `build-sheng-source-storage.py`) | BSD-2-Clause-Patent | Ported. See "Changed" below |
| `IOBlockStorageDevice.cpp`, compiled with a renamed metaclass | `tree/refer/IOStorageFamily` (IOStorageFamily-315, `e45fbe3`) | APSL | Generated at build time and not stored here |

## Changed from ShengUfs (`NativeUfs.cpp`)
- **SM8550 code removed:** GCC/`GccUfs.h`, `SmmuTakeover.h`, the apps-SMMU bypass, and the DPU and Wi-Fi windows. MT6897 has no IOMMU in front of `ufshci@112b0000` (the DT has no `iommus`). DMA reachability therefore depends only on CAP.64AS.
- **Bring-up:** ShengUfs adopts a request list the firmware left running. Our LK hands over HCE=0 (v13 run), so `mtkColdInit` runs first. RootQueue's `hostStopQueue` and `hostStartQueue` then run unchanged. The task-management list is started empty (`mtkStartTaskList`).
- **Device wake:** ShengUfs uses a power-mode query and START STOP UNIT. Here it is NOP plus fDeviceInit (QUERY SET FLAG `mtkSetFlag`; the read side is RootCommands' `hostQueryRead`), then `mtkDeviceSetup`.
- **LUN and interrupt:** LUN 2 instead of 0. Interrupt INTID 200 (GIC SPI 168, level) instead of 265+32.
- **Region A only:** `hostSlotsUpgrade` (32 slots on a write-combined list page) is not used. That gives 16 slots, entries 0, 2, … 30.
- **Not used:** the store/log write windows, RPMB, VerifiedRoot policies and root-window publication. They are present in RootCommands.h but never called; the static test checks this.
- **Start:** the class `NativeUfs` keeps the catalog's runtime identifier. Its probe accepts only the root personality, and only with `hakios-ufs=4`. The bring-up runs in a thread call 3 s later.

## Changed from billyham07 (`Tb375fcUfs.cpp`, `build-tb375fc-storage.py`)
- **Publication:** the whole of LU2 is published, with no fixed windows and no VerifiedRoot or RamBlock. The transport is the ShengUfs core (`mt6897_ufs_read` → `hostRead4k`) instead of `Tb375fcDiag.c`.
- **Late init:** done on the assembly instead of with `llvm-objcopy --globalize-symbol`, which Ubuntu's LLVM 18 refuses for Mach-O. The one `__mod_init_func` entry moves to `__DATA,__mt6897_late` and the initializer becomes `.globl`.
- **Archive slot:** the output is the `CONFIG_XNU_NATIVE_UFS` slot `build/sheng-ufs/libShengUfs.a`.

## Own code, and why it exists (no reusable source)
- **The MT6897 cold-init layer:** both MTK references assume the firmware leaves the controller running.
- **The HS switch after our own link startup:** billyham's starts from LK's PWM state.
- **The whole-LUN block device and its SCSI-to-IOReturn mapping:** the reused sources publish fixed windows only.

## TODO (deliberately not in S2)
- Zero-copy DMA from the caller's descriptor via IODMACommand. S2 uses a 1 MiB bounce buffer. RootCommands' own PRDT path is used for that buffer when its pages qualify.
- Asynchronous completion: S2 completes in the caller's thread, as billyham does.
- Error recovery: a full re-init loop (device reset, host reset, HCE, link, NOP, fDeviceInit, gear). S2 quarantines the transport, as ShengUfs does.
- Writes, limited to an allowed LBA list once the user has chosen the region (S3).

## v15b fixes (2026-11-30). Both are in our own code; the reused ShengUfs and billyham07 code is unchanged, so there are no local patches.
- **The "super first16 = MiB 7" report was a diagnostic bug, not a data bug.**
  - In v15, `readThrough` read 8 MiB as eight 1 MiB IOMedia reads into one 1 MiB buffer, then printed that buffer, which held the last MiB. Android's reference shows the printed bytes are exactly super's MiB 7.
  - The driver's chunk loop (LBA `block+done`, `writeBytes` at `done*4096`) was correct, and `tests/mt6897_ufs_chunk_test.py` emulates it.
  - v15b replaces the diagnostic with three per-MiB checks against Android's values: A, one 8 MiB read; B, eight 1 MiB reads; C, 3 MiB at 5 MiB. It logs `K-ufs4: VERIFY PASS/FAIL`.
- **The device descriptor came back with len=0, so the Samsung quirk was skipped.**
  - ShengUfs `hostQueryReadDesc` (RootCommands.h) refuses to run before `gHost.ready`, and our glue called `mtkDeviceSetup` before it.
  - The setup (descriptor, Samsung quirk, HS switch) now runs after `gHost.ready` and before interrupts are enabled. `tests/mt6897_ufs_static_test.py` checks this order.

## v16 (S3): one write window (2026-11-30)
The user approved PLACEMENT.md option A: the last 256 MiB of `super`, LU2 4096-byte LBAs **2738176..2803711** (65,536 blocks). Android read the window as all zero before the first run (`notes/storage/s3-window-before.txt`). LP metadata ends at about super sector 13.5M of 18.87M, and no OTA snapshot exists.

**Reused unchanged, from ShengUfs RootCommands.h:**
- `hostStoreOpen`: one window, opened once, no overlap with the log window.
- `hostInWindow`: 64-bit safe range check.
- `hostWrite4k`: WRITE(10) with the window checked before a slot is taken, PRDT or staged, BUSY retry.
- `hostSyncCache`: SYNCHRONIZE CACHE(10).

That is ShengUfs's own persistent-store window. None of it was rewritten.

**Local patch 1, the only change to a reused file:** in RootCommands.h the store/log window LUN was hard-coded to 0. ShengUfs's data LU is 0; ours is 2.
- `lun != 0` becomes `lun != ROOT_STORE_LUN`.
- The LUN argument of the WRITE(10) and SYNCHRONIZE CACHE(10) `hostScsiDir` calls becomes `ROOT_STORE_LUN`.
- `#define ROOT_STORE_LUN 0` is the default, which keeps ShengUfs's behaviour.
- `Mt6897Ufs.cpp` defines it as 2.

`tests/mt6897_ufs_static_test.py` checks that RootCommands.h equals ShengUfs `02a67a7` plus exactly this patch.

**Not reused:**
- ShengUfs's log window (`hostLogOpen`): not needed.
- RPMB: not needed.
- Its window publication and the VerifiedRoot policy: their windows are root images on LUN 0.
- billyham07's RamBlock persistent store: a RAM-backed design.

**Own code:**
- `Mt6897Ufs.cpp`: four extern "C" wrappers (`mt6897_ufs_window_open`, `mt6897_ufs_write`, `mt6897_ufs_sync`, `mt6897_ufs_commands`) and `hakios-ufs=5`.
- `Mt6897UfsBlock.cpp`:
  - **One class, two instances.** The whole LU stays read-only. The window instance is writable; it does writes through the bounce buffer and maps `doSynchronize` to SYNCHRONIZE CACHE.
  - **Guards before the window is opened.** The GPT must still have `super` at exactly 444416..2803711. The test blocks must each be zero or carry this test's "HKS3" header.
  - **The S3 test.**
    1. The run ID is taken from the pmsg ring (the last `HAKIOS-RUN <id>`, in time order).
    2. Write 4 MiB plus the last block, as a deterministic pattern.
    3. SYNCHRONIZE CACHE.
    4. Read back and compare through IOMedia.
    5. Negative tests: one past the end via IOMedia and via the device, LBA 2738175 and a range crossing the end at the transport, and a write to `super`'s IOMedia, which is read-only. All of these must be refused, and the transport command counter must not move.
- Why this is our own code: no reused source publishes a whole LU plus a separate window. ShengUfs's windows are root-image specific, and billyham07's store is RAM-backed.

**Flush:** ShengUfs's own `hostSyncCache` (SYNCHRONIZE CACHE(10), 0x35), as ShengUfs and Linux sd do for a volatile write cache. FUA is not used.

**Tests:**
- `tests/mt6897_ufs_window_test.py` compiles the real `hostStoreOpen`/`hostInWindow` and the device bounds check on the host, and covers the edges, off-by-one, crossing and 64-bit wrap cases. It also checks that the kernel's pattern equals `tests/s3_verify.py`.
- `tests/s3_verify.py` checks the window from Android's side.

## v16b fix (own code): the S3 run-ID ring reader

- **Bug.** v16's `findRunId` used `memcpy` to read the pmsg ring at `0x480f0000`. The ring is mapped as Device memory (`kIOMapInhibitCache`), and the copy started at the unaligned offset `+12+start`. On the device this caused an "Unaligned kernel data abort" (ESR 0x96000021, FAR `…200c`, logs/stage2b-v16-run1). It happened before any write: the window was still zero and super unchanged, as checked from Android.
- **Fix.** The new `RingRunId.h` (own code, no libc routines) copies the ring into normal memory with naturally aligned 32-bit volatile loads only. It then reorders the copy by start/size and parses the last `HAKIOS-RUN <12 lowercase hex> ` line. `findRunId` reads the ring only through it.
- **Test.** `tests/mt6897_ring_runid_test.py` builds the header on the host. Its read32 callback faults on any unaligned offset or any offset out of range. The test covers:
  - linear and wrapped rings, including unaligned cursors and the v16 crash-like cursor;
  - 13-hex and uppercase IDs;
  - bad headers.

  It also checks statically that `RingRunId.h` and `findRunId` use no memcpy, memcmp or strstr.
- **Audit of other Device-memory accesses.** All of them are naturally aligned single loads or stores:
  - UFS HC and PDN registers: `read32`/`write32`;
  - the kernel ring writer: byte stores and u32 header words;
  - the kernel ring scan: volatile byte loads into a stack copy;
  - framebuffer pixels: u32 at a 4-byte pitch;
  - v13/v14 probe registers: u32.

  The UTRD, UCD and data buffers are normal cacheable memory with explicit cache maintenance, so `memcpy` is fine there.

## v17 (R2, 2026-11-30): SHNGROOT windows of `hakios` and the persistent Data store API

| From ShengUfs 02a67a7 (BSD-2-Clause-Patent) | How |
| --- | --- |
| `RootWindowRead.h`, `RootPublication.h` | byte for byte (tests/mt6897_ufs_root_test.py checks) |
| `RootLayout.h` | two local patches only: the partition name `hakios` (not `userdata`), LUN `kRootLayoutLun` = 2 (not 0) |
| `NativeUfsBlock` (NativeUfs.cpp:1897-1963, 2416-2529) | `Mt6897UfsRootWindow`: 512-byte blocks, internal/virtual protocol + solid-state characteristics, reads through `ufsReadWindow`; `verify()` is a pass-through until R5 (VerifiedRoot) |
| Persistent store (NativeUfs.cpp:1481-1636, 1875-1887) | `native_ufs_store_mode/open/read/write/write_cached/sync/gpt_check` with the same placement rule (end of the partition, below `log-reserve` = 1024 MiB, clear of the image + 4 MiB); local changes: LUN kLun, geometry from `mt6897_ufs_shngroot`, no stats counters, no log window |

Own code: `mt6897_ufs_shngroot` (POD export of the layout), the mode-6 diagnostics (window list, Data-store placement, the IOKit
tree above each window), the menu entry `r`.

Write policy from v17: mode 6 opens NO write window. The transport allow-list (`hostStoreOpen`, one window, once) is opened only by
the mode-5 S3 diagnostic or, with `data-persist=2`, by `native_ufs_store_open` for the Data store. For the 16 GiB seed of 2026-11-30
that is LU2 LBA 26714104..30908407 (`hakios`-relative block 8126712, 16 GiB), and nothing else.

## v18 (R3/R4, 2026-11-30): the owner root by UUID, SystemOS union, persistent Data

| From | What | How |
| --- | --- | --- |
| billyham07/UniXNU-tb375fc cc4da0e `package/SourceRootBinding.cpp` (BSD-2-Clause-Patent) | `native_verified_block_root_authorized`, `_manifest_sha384`, `_volume_device`: the queries of the owner-root kernel patches (offline-owner-root-binding-audit, -systemos-mount, -boot-manifest) | **copied unchanged** (byte-identical; `stage2-out/v18-tests.sh` checks) |
| billyham07 `Tb375fcUfs.cpp:140-168, 208-216` (tb_unverified=1) and ShengUfs `NativeUfsBlock::authenticatesVolume` (NativeUfs.cpp:2354-2412) | the shape of `native_ufs_block_authenticates` (−1 not ours / 1 / 0, walk up the providers) and the UUID-only mode | re-written for `Mt6897UfsRootWindow`: a window accepts exactly one volume UUID, the profile's (OS 04769D26-…, SystemOS 8846FE78-…) |
| UniXNU/RamBlock 4be2d7e (component) | the Data disk (NativeRamBlock) and its persistent overlay through our `native_ufs_store_*` | the framework component, unchanged |

Own code (and why):
- `Mt6897UfsRootWindow::authenticatesVolume` and the `kWindowVolume` table. The board has no VerifiedRoot policy yet; the hash tables (~82 MB) do not fit the 64 MiB boot image. **Development stage R3, UUID only.** It acts only with `hakios-ufs=7` and `hakios-root-unverified=1`, both explicit, and returns a zero digest. R5 replaces it with ShengUfs's VerifiedRoot block verification.
- Mode 7: the windows are published first and at once, because bsd_init waits for the root-matching IOMedia. The S2 checks follow. The bring-up starts 1 s after NativeUfs start instead of 3 s.
- The v15b misc comparison is dropped. misc is all zero since the plan-B wipe, and Android may rewrite it. It is still read and logged.

Write policy in v18: mode 7 opens no window of its own. The only writable range is the Data store, which NativeRamBlock opens with `data-persist=2` through `native_ufs_store_open`: LU2 LBA 26714104..30908407 for the 16 GiB seed (83906bbb…).

## v18b (2026-11-30): NativeRamBlock registered late

v18 device run: `Couldn't alloc class "NativeRamBlock"` (twice), then `offline scratch Data mount failed: 2`.

Cause: the framework's component build (`build-arm-driver.py RamBlock`) keeps the object's `__mod_init_func`, so NativeRamBlock's metaclass is constructed at kernel start. IOStorageFamily is not loaded yet at that point, so its `IOBlockStorageDevice` parent is unknown and the class is never registered.

Fix (reused from billyham07 cc4da0e `scripts/build-tb375fc-storage.py:55-75` and `Tb375fcUfs.cpp:313-317`):
- `build-mt6897-ufs.py` rebuilds NativeRamBlock.cpp (UniXNU/RamBlock 4be2d7e, unchanged) with the same late-initializer treatment as the block objects. It then replaces the `CONFIG_XNU_NATIVE_RAM_BLOCK` slot `build/ram-block/libRamBlock.a`.
- `component:RamBlock` stays in `[kernel] archives`, because the framework requires it, but it now comes before `build-mt6897-ufs.py`.
- `mt6897_ufs_block_start` calls `__GLOBAL__sub_I_NativeRamBlock.cpp` inside the same `preModLoad`/`postModLoad` and logs `K-ufs4: NativeRamBlock class registered`. This happens before the root mount, so before IOBSD makes its personality (IOResources/IOBSD) match.

New check: `tests/mt6897_late_classes_test.py`. For every name-allocated IOBlockStorageDevice subclass it verifies a global late initializer, no `__mod_init_func`, the call from Mt6897UfsBlock.o, and the linked metaclass and name. It also checks that the slot holds exactly the late object.

Other candidates:
- The v18 device log has no other `Couldn't alloc class`.
- KernelConfigTables enables only NativeAES, NativeUfs and NativeRamBlock for our flags. NativeAES and NativeUfs derive from kernel classes and both started on the device.

## v18c (2026-11-30): NativeRamBlock instance via rematch (choice a)

The v18b device run showed that the class existed only after IOKit had already tried, and failed, to allocate it for its personality. The personality is IOResources plus IOResourceMatch IOBSD, from KernelConfigTables with XNU_NATIVE_RAM_BLOCK. Nothing re-ran matching, so no instance was created and the Data mount got ENOENT.

How the reference ports instantiate it:
- In billyham07, the class is registered inside `native_source_storage_start` before IOBSD exists, so the same personality matches normally.
- In UniXNU/SOURCE_STORAGE it is part of the source storage archive, started the same way.

Our class can only be registered after the UFS bring-up, so v18c takes choice (a):
- After the late registration, `startRamBlock` calls `IOService::publishResource("HakiOSNativeRamBlock")`. That calls `gIOResources->registerService()` (iokit/Kernel/IOService.cpp:4980-4994) and re-runs IOResources matching. The kernel's own personality then creates the instance.
- It waits up to 10 s with `waitForMatchingService`.
- No instance is created by hand. The Data store window is bound by NativeRamBlock itself through `native_ufs_store_open` (data-persist=2, LU2 26714104..30908407).

Diagnostics:
- `K-ufs8: RamBlock instance started (…)`;
- `K-ufs8: RamBlock <when>: … store state/header/first_lba/pages/loaded/writes`, the IOMedia below the instance, and `the Data mount looks for volume UUID 04FE87A1-… : <bsd> | MISSING`. These are logged at start, 2 s after the root windows and 8 s after them.

## v18d (2026-11-30): the v18c flood, the cause, and the diagnostics

**What flooded the ring.** `disk1: device is not ready` / `executeRequest: request failed to start!`. disk1 is the NativeRamBlock Data disk, published before the windows.

**The cause, from the RamBlock source.** `NativeRamBlock::doAsyncReadWrite` returns kIOReturnNotReady for every WRITE of a disk larger than 2 GiB while it has no direct, read-write store (NativeRamBlock.cpp:269-293). The steps that led there:
1. The store becomes read-write only when it is Resumed, or Fresh with `sheng-data-reset=1|2` ("Install and boot", :76-82, :110-121).
2. Our first boot found a blank store, so it went to state 1 and stayed not-direct.
3. APFS mounted Data read-write, and every write was then refused.

The transport was not dead. Userland got as far as SpringBoard, and the busy loop was APFS/IOKit retrying.

**Fix.** The v18d menu (`scripts/v18d-menu.sh`) makes entry `i` the default. It is `o` plus `sheng-data-reset=1`, booted once to initialise the store. Later boots use `o`, which resumes the store.

**Diagnostics.**
- **Ring (kernel patch, `patches/gen18d.py`):**
  - Identical consecutive lines are collapsed into `(last line repeated N times)`. The count is written when a different line arrives, at least every 10 s from the pulse, and before the PSCI reset.
  - A 224 KiB keep region (96 KiB before the cursor at ring init and 128 KiB after it) is skipped when the ring wraps.
- **Transport (`Mt6897Ufs.cpp`):**
  - All 6 I/O entry points go through `checked()`. The first failure dumps ShengUfs's `formatUfsRootDiagnostics`: command, LBA, OCS, response, SCSI status, sense, doorbell, IS/HCS and UIC. It also says what was being done (a window read, a Data store write, a sync).
  - With `hakios-ufs-fail-stop=1` (set on entries i and o) the kernel panics 5 s later, which leads to PSCI.
- **Status (`Mt6897UfsBlock.cpp`):**
  - `K-ufs9: status t=…` every 10 s: transport state, commands, I/O errors with the last one, IRQs, RamBlock failures, and store mode, state, header, first LBA, writes and errors.
  - A store that is not read-write once the Data volume has been selected (state 1, 4, 5 or 7) is reported as `FIRST DATA FAILURE` and triggers the fail-stop. So does the first RamBlock request failure.

## v22b (2026-12-01): local patch 2, the data command timeouts

**What happened (v22 run 1, `logs/stage2b-v22-run1/run-records.txt:1928-1946`):**
- At about t=115 s, a 4 KiB READ(10) on LU2 (LBA 20350270, in the SHNGROOT window) ended in kIOReturnTimeout after ShengUfs's 1 s deadline.
- The diagnostic was `ocs=0f polls=4 dbSeen=1 isSeen=0`, with `db=00000000 is=00000000` by the time of the dump.
- So the doorbell was still set when the deadline passed, and cleared shortly after. The command completed late; it was not lost.
- The UIC, IS and fatal bits were clean.
- The timeout quarantined the transport (by design). Every later window read was refused (0xe00002c2), and page-ins failed:
  - SpringBoard took an EL0 abort (SIGBUS, line 1964);
  - code signing rejected pages;
  - the fail-stop ended the boot.
- v21 ran 600 s with the same driver and no error. The slow command is a device-side latency spike under load. The suspected causes are a SYNCHRONIZE CACHE or a write-buffer flush in front of the read.

**Local patch 2** (RootCommands.h, the second change to a reused file):
- The READ(10), WRITE(10) and SYNCHRONIZE CACHE(10) timeouts become `ROOT_READ_TIMEOUT_US`, `ROOT_WRITE_TIMEOUT_US` and `ROOT_SYNC_TIMEOUT_US`.
  - The defaults are ShengUfs's values (1 s, 2 s, 10 s).
  - The port (`Mt6897Ufs.cpp`) sets Linux's SCSI disk values: `drivers/scsi/sd.h` SD_TIMEOUT 30 s for reads and writes, and SD_FLUSH_TIMEOUT_MULTIPLIER 2, which gives 60 s for the flush.
- `hostAwait` records the longest completion wait and counts waits over 0.5 s. `K-ufs9: status` prints them as `wait max=…ms slow=…`.
- A command that has not completed after 30 s is still fatal. There is no abort or reset path: the controller may still own the buffer, as ShengUfs says.
- `tests/mt6897_ufs_static_test.py` checks that RootCommands.h equals ShengUfs 02a67a7 plus exactly patches 1 and 2.
