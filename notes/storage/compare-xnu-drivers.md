# UFS drivers for XNU: a comparison with our v14 code, and a plan for reuse (2026-11-30)

Read-only desk study. No device and no adb were used, and nothing was built or run from the cloned repositories.

Tags: **[V]** verified (file:line or URL given), **[I]** inferred, **[C]** a claim by the authors that we have not reproduced.

## Summary

- **Three repositories were examined.**
  - **ShengUfs** (Qualcomm SM8550) has the best generic UFSHCI part: multiple slots, completion by interrupt, zero-copy PRDT, and BUSY retry. However, Qualcomm handling (GCC, SMMU, the Wi-Fi and display SMMUs) is mixed into `hostBringUp`. So only the headers (`RootCommands.h` and others) are adapted and used.
  - **billyham07/UniXNU-tb375fc** is the same device as ours. Two things in it are usable.
    - The PWM to HS gear switch (with the MT6897 values).
    - A way to put its own `IOBlockStorageDevice` subclass, statically linked into the kernel, on top of Apple's unmodified IOStorageFamily.
    - The transfer part is single-slot polling and assumes the firmware hands over with HCE still 1. Our boot chain has HCE=0, so it does not work as is.
  - The **Hackios-mt6833-port** MT6833 driver is a stub with no content. It never issues a command. Nothing in it is usable.
- **What no repository has:**
  - Cold initialization. Only our v14 has this.
  - Direct DMA into an IOMemoryDescriptor (IODMACommand).
  - Error recovery (abort, reset, re-initialization).
  - Exposing the whole LUN as IOMedia and leaving GPT parsing to Apple.
  - MCQ and hibern8.
- **Recommended structure:**
  1. MT6897 layer: the v14 code (SiP, HCE, link) and billyham's HS switch.
  2. Generic UFSHCI layer: adapt and use ShengUfs's headers.
  3. IOKit layer: embed an `IOBlockStorageDevice` that exposes the whole of LUN 2, using billyham's method. Above it, Apple's IOBlockStorageDriver, IOMedia, IOGUIDPartitionScheme and IOMediaBSDClient work as they are.
- **The idea of using Apple's SCSI stack as is** (IOSCSIProtocolServices, and the IOSCSIBlockCommandsDevice included in 21H461): the public source is old (139.0.2), and there is no way for the kernel to link to the symbols of kexts in the cache. So it is postponed for now.

---

## 0. What was examined

| Repository | Commit (clone of 2026-11-30) | Local path |
| --- | --- | --- |
| https://github.com/UniXNU/ShengUfs | `02a67a7` (2026-11-28) | `third_party/ufs-compare/ShengUfs` |
| https://github.com/billyham07/UniXNU-tb375fc | `cc4da0e` (2026-11-10). This equals the WSL copy `~/hakios/ext/UniXNU-tb375fc` [V `git log`]. | `third_party/ufs-compare/UniXNU-tb375fc` |
| https://github.com/AnkitChoudhary-1/Hackios-mt6833-port | `c24467f` (2026-11-01) | `third_party/ufs-compare/Hackios-mt6833-port` |

The following were checked in our own build (distro `UniXNU-Build`, `/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc`):
- the symbols of `kernel/kernel.macho`;
- `tree/refer/xnu`, which is xnu `d8b8029`, 10063.141.1;
- `tree/refer/IOStorageFamily` (`e45fbe30`, 2024-03-26);
- `tree/drivers/ArmCpu`;
- the 21H461 kernelcache.

Our code: `stage2-out/device-tb375fc-17/patches/gen14.py` and the notes `v13-ufs-probe.md`, `v14-ufs-init.md` and `ufs-research.md`.

---

## 1. ShengUfs (UniXNU, SM8550 / "sheng")

### Basics
- **License**: BSD-2-Clause [V `LICENSE:1`]. The sources carry `SPDX: BSD-2-Clause-Patent` [V `NativeUfs.cpp:1`]. Both are compatible with us.
- **Target**:
  - The README says it is compiled "against XNU 12377 for arm64e iOS 26" by UniXNU's `build-sheng-source-drivers.py`. It also says "the historical native UFS root qualification applies to the iOS 17 path" [V `README.md`].
  - The device is the SM8550 board "sheng", and the README claims the iPadOS 27.0.1 root and Data are served [C].
- **How it is built and linked**:
  - `Info.plist` is shaped like a kext, with an `IOPlatformDevice` personality [V `Info.plist`].
  - In UniXNU it is actually a **built-in archive** linked into the kernel. Its personalities come from `KernelConfigTables`. Our xnu-10063 series already contains them: `NativeUfs` on `IOPlatformDevice` (score 1000), and `NativeUfs` with `IOMatchCategory NativeUfsRoot` on `IOPlatformExpertDevice` [V `~/hakios/ext/UniXNU/patches/xnu/native-aes-personality.patch:39-51`; `xnu-patches.list:17` of our build].
  - A second "source runtime" mode creates the class late, via `native_ufs_source_create` [V `NativeUfs.cpp:1982-1986`].
- **Glue it needs**:
  - `armcpu_spi_attach`/`armcpu_spi_mask`, weak imports from the ArmCpu component [V `NativeUfs.cpp:1017-1018`];
  - VerifiedRoot (`verified_root.h`), only with `NATIVE_VERIFIED_BLOCK` [V `:18-24`];
  - IOStorageFamily headers;
  - boot-args `native-ufs-probe`/`native-ufs-root` [V `:2833-2836`].

### Class hierarchy
- **`NativeUfs : IOService`** [V `:81`].
  - `probe` accepts an `IOPlatformExpertDevice` (score 500), or a nub whose `compatible` contains `qcom,sm8550-ufshc` (score 1000) [V `:128-160`].
  - Hardware work runs **only** from the platform-expert personality. The ufshc nub match is for observation only [V `:2840-2843`].
- **`NativeUfsBlock : IOBlockStorageDevice`** [V `:1897-1976`].
  - It is a read-only **window**: an image inside `userdata` on LUN 0, not the raw LU [V `:1899-1900`, `:1967`].
  - It reports 512-byte blocks and write protection [V `:1958-1965`].
- It does **not** use IOSCSIProtocolServices, IOSCSIPeripheralDeviceType00 or IOSCSIBlockCommandsDevice [V grep].

### SCSI command layer and IOStorageFamily integration
- **Its own small SCSI layer** (`RootCommands.h`):
  - `hostScsiIssue`/`hostScsiAwait` build the command UPIU and check the response UPIU [V `RootCommands.h:268-330`]:
    - `hostResponseHeader` validates the transaction type, task tag, LUN, length and EHS [V `:236-246`];
    - fixed and descriptor sense formats are parsed into key/ASC/ASCQ [V `:290-319`].
  - Commands:
    - READ(10) [V `:484-552`];
    - WRITE(10) with FUA, confined to two opened windows [V `:554-585`, `hostInWindow` `:537-542`];
    - SYNCHRONIZE CACHE(10) [V `:587-602`];
    - TEST UNIT READY and START STOP UNIT to the UFS Device W-LU 0xD0 during bring-up [V `NativeUfs.cpp:1430-1458`];
    - QUERY READ ATTRIBUTE/FLAG [V `RootCommands.h:339-366`] and READ DESCRIPTOR [V `:604-637`];
    - RPMB SECURITY PROTOCOL IN/OUT [V `:639-658`].
  - BUSY and TASK SET FULL are re-sent up to 50 times [V `:454-463`].
  - There is no READ(16), UNMAP, INQUIRY, MODE SENSE or READ CAPACITY(16) path [V grep].
- **IOStorageFamily**:
  - `NativeUfsBlock::start` sets these properties [V `NativeUfs.cpp:2416-2447`]:
    - Protocol Characteristics: Internal location and **Virtual** interconnect;
    - Device Characteristics: Medium Type Solid State.
  - It then calls `registerService`. Apple's IOBlockStorageDriver, IOMedia, partition scheme, IOMediaBSDClient and APFS do the rest [I from the IOStorageFamily design; the README says "macOS Disk Arbitration" and APFS mounts].
  - `publishThread` polls for an IOMedia with the expected UUID for up to 30 s [V `:2700-2755`].
  - `doAsyncReadWrite` is **synchronous**:
    - it takes one of 4 bounce buffers;
    - reads through the transport;
    - verifies each 4 KiB block's SHA-256;
    - `writeBytes` into the IOMemoryDescriptor;
    - calls the completion inline [V `:2448-2524`].

### Transport and DMA
- **UTRD/UCD/PRDT** (`hostIssue`, [V `RootCommands.h:95-165`]):
  - DW0 has CT=1, DD and, in IRQ mode, the I bit (bit 24); OCS=0xF.
  - The UCD address is split into low and high words.
  - The response UPIU is at offset 512, length 512; the PRDT is at offset 1024.
  - The PRDT has up to `kMaxPrds = (2048-1024)/16 = 64` entries, each ≤ 256 KiB, for at most 1 MiB per command [V `:85-88`].
  - Each PRDT entry is checked for dword alignment.
- **Zero copy**: `hostBuildPrds` merges adjacent pages of a **kernel-virtual** buffer through `ml_vtophys` [V `RootCommands.h:465-482`, `NativeUfs.cpp:1122-1127`]. It cannot take an IOMemoryDescriptor. The block device itself always bounces [V `:2510-2512`].
- **Memory**:
  - `IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task, kIODirectionInOut | kIOMemoryPhysicallyContiguous | kIOMemoryMapperNone, …, 4096)` [V `NativeUfs.cpp:1246-1260`, `1161-1176`].
  - It tries 16, 8 or 1 slots' worth of memory.
  - It uses **no IODMACommand**.
- **Cache**:
  - Before the doorbell: `dc civac` over the UTRD, UCD and data.
  - After completion: `dc ivac` of the UCD, and of the data only for device-to-host transfers [V `RootCommands.h:150-152`, `:184-186`; helpers `NativeUfs.cpp:967-988`].
  - Optionally the request list sits on its own **write-combined page**, so that two 32-byte UTRDs never share a cache line. Otherwise it uses only the even entries [V `RootTransportLayout.h:1-9`, `NativeUfs.cpp:1178-1211`].
- **64-bit**:
  - CAP bit 24 decides whether buffers may be above 4 GiB [V `NativeUfs.cpp:1236`, `:1256`].
  - It also checks the SMMU's address width [V `:1150-1160`, `:1411-1420`].

### Completion and queueing
- **Interrupt**:
  - GIC SPI 265 is **hard-coded** (`kUfsIrq = 265 + 32`) and attached with `armcpu_spi_attach`, not with IOInterruptEventSource [V `NativeUfs.cpp:1019`, `:1131-1145`]. It is not read from the ADT.
  - IE enables UTRCE only.
  - The primary handler [V `:1098-1120`]:
    - acknowledges IS bit 0;
    - computes `outstanding & ~UTRLDBR`;
    - bumps each slot's generation counter;
    - calls `thread_wakeup`.
  - The waiters spin for 200 µs (WFE). They then sleep with `assert_wait_timeout(1 ms)` [V `:1047-1090`].
- **Queue**:
  - Legacy doorbell only, up to 32 slots. Slot `kSlots-1` is kept for the panic path.
  - The pool has FIFO hand-off to waiters [V `RootCommands.h:388-452`].
  - No MCQ.
  - No IOWorkLoop or IOCommandGate; it uses an IOLock plus `assert_wait`/`thread_block` [V grep].
- **Errors**:
  - Deadlines are 1 s for reads, 2 s for writes and 10 s for flush [V README].
  - A timeout or fatal IS bits (`0x71880`) **poisons** the host. Every later command is refused.
  - There is no abort, reset, re-init or retry: "the controller may still own the buffer" [V `RootCommands.h:176-182`, `TransferPoll.h:8-26`].

### Controller bring-up
- **None of its own.**
  - It adopts the request list the boot firmware left.
  - It refuses unless HCE=1, `HCS&0xf==0xf`, DBR=0, TMDBR=0 and no fatal IS bits [V `RootQueue.h:15-44`].
  - It writes IE=0 and RSR=0, puts in its own UTRLBA, then RSR=1 [V `:49-66`].
- Then:
  - NOP OUT;
  - query bCurrentPowerMode;
  - START STOP UNIT if the device is not active;
  - TEST UNIT READY on LUN 0 [V `NativeUfs.cpp:1422-1462`].
- **No** HCE toggle, link startup, hibern8 or gear switch. The link runs "HS-G5 Rate A on two lanes … as the boot firmware leaves it" [V README]. Only DME_GET is exported [V `:1833`].

### Platform specifics and matching
- **Qualcomm-specific**:
  - GCC registers [V `GccUfs.h`];
  - the hard-coded HC base `0x1d84000` [V `GccUfs.h:8-9`];
  - the apps-SMMU at `0x15000000` with stream-0x60 bypass [V `NativeUfs.cpp:400`, `:1275`, `SmmuTakeover.h`].
- **Poor separation**: `hostBringUp` also configures the **Wi-Fi SMMU window** and **display SMMU** under boot-args `wifi`/`dpu` [V `NativeUfs.cpp:1277-1402`].
- Board policy is woven in:
  - root windows, verified-root tables, the Data store and the log windows [V `RootLayout.h`, `VerifiedTableCache.h`, `:1487-1890`].
- **Matching**:
  - a `compatible` substring on an `IOPlatformDevice` [V `:136-149`];
  - the registers come from C++ constants, not from the nub's `reg` [V `GccUfs.h`; `docs/porting/ufs.md` in UniXNU says the same].

### Maturity
- **Hardware**: sheng (SM8550). Statistics and device observations are in the README [C].
- **Tests** [V `tests/`]:
  - a host model of the production command path;
  - QEMU's UFS controller at EL1, with eight outstanding commands and a 512 KiB zero-copy read.
- **Writes**: only to the Data store and log windows.
- **Known gaps**: no recovery after a timeout. "This is a register probe, not a storage driver" survives in the header comment [V `NativeUfs.cpp:2-3`].

### Would it build against xnu-10063?
- It uses `OSSharedPtr`, `IOBufferMemoryDescriptor`, `ml_vtophys`, `assert_wait_timeout`, `clock_interval_to_deadline`, `ast_pending` and `preemption_enabled`. All exist in xnu-10063 (`ml_vtophys` is in our kernel [V nm]).
- `vm_kern_xnu.h` is guarded by `__has_include` [V `:12-15`].
- So the headers should compile with our compile records [I].
- **`NativeUfs.cpp` as a whole is not usable**, because of the SM8550/SMMU code paths. The header-only transport (`RootTransportLayout.h`, `RootQueue.h`, `RootCommands.h`, `TransferPoll.h`, `CompletionWait.h`) is written to be included with port hooks (`read32`, `hostWrite`, `cacheCivac`, `gHost`, `hostDmaAddress` …) and has a host test harness. That part is reusable [V `RootCommands.h:1-3`, `TransferPoll.h:2-3`].

---

## 2. billyham07/UniXNU-tb375fc (same tablet, MT6897)

### Basics
- **License**: BSD-2-Clause-Patent [V `LICENSE`, `NOTICE.md`].
- **Target**:
  - iPadOS 27.0.1 / 24A446, **xnu-12377 arm64e**;
  - Apple clang (Xcode 26.6) is required for ptrauth [V `README.md`].
- **Build glue** (`scripts/build-tb375fc-storage.py`):
  - It compiles **`IOBlockStorageDevice.cpp` from the public IOStorageFamily source** (pin `7edb88f`).
  - The metaclass is renamed `Tb375fcBlockStorageDevice`, and its **parent is resolved at runtime** to Apple's prelinked `IOBlockStorageDevice` metaclass [V `:31-41`].
  - It strips `__mod_init_func` and globalizes the static constructors, so the classes register late [V `:72-77`].
  - The output is `libTb375fcStorage.a`, force-loaded through `CONFIG_XNU_EXTRA_LD_ARCHIVES` [V `configs/bootstrap_defconfig`].
- **Entry point**: `native_source_storage_start()`, called from `bsd_init` after `vfsinit` [V `patches/xnu-12377/source-storage-runtime.patch`]. It [V `package/Tb375fcUfs.cpp:284-316`]:
  1. loads `com.apple.iokit.IOStorageFamily` and APFS with `OSKextLoadKextWithIdentifier`;
  2. checks that `getClassSize()` equals `sizeof(IOBlockStorageDevice)`;
  3. runs the constructors inside `OSMetaClass::preModLoad(g_kernel_kmod_info.name)`/`postModLoad`.

### Class hierarchy
- **`Tb375fcUfs : IOBlockStorageDevice`** [V `Tb375fcUfs.cpp:78`].
  - It is created with `new` and attached straight to the `IOPlatformExpertDevice` [V `:317-340`].
  - There is no controller IOService. The transport is plain C, `Tb375fcDiag.c`, shared with an mrdump log recorder [V `Tb375fcDiag.h:9-19`].

### SCSI and IOStorageFamily integration
- **SCSI**:
  - Only READ(10) and WRITE(10) of exactly one 4096-byte block on **LUN 2** [V `Tb375fcDiag.c:216-218`].
  - WRITE goes only to the two mrdump log slots [V `:178-183`].
  - No TEST UNIT READY, REQUEST SENSE or sense parsing. The response is accepted only if `OCS==0`, type 0x21, LUN match, and status bytes 0 [V `:236-238`].
- **IOStorage**:
  - It exposes one or two **read-only windows** of LUN 2, with LBA ranges from boot-args. Their bounds are checked against an allow-list hard-coded for **their** GPT (`tb_ipados`/sdc83) [V `Tb375fcUfs.cpp:197-204`, `:323-342`].
  - Blocks are 4096 bytes [V `:177`].
  - Every block is checked by RSA and SHA-256 [V `:110-129`].
  - Apple's IOBlockStorageDriver, IOMedia and APFS run on top. A RestoreRamDisk APFS was mounted on hardware [C README].
- **`doAsyncReadWrite`** is synchronous [V `:234-263`]:
  - one 4 KiB block per transport call, under an IOLock;
  - copied with `writeBytes`;
  - retried up to 1000 × 1 ms while the recorder holds the lock [V `:114-118`].

### Transport and DMA
- **Buffers**: one UTRD in a 1 KiB BSS list, a 2 KiB UCD and a 4 KiB bounce buffer, 16 KiB aligned [V `Tb375fcDiag.c:55-57`].
- `kvtophys` is used, with contiguity and 4 KiB alignment checks, and the CAP bit 24 check for above 4 GiB [V `:185-191`].
- **Cache**: `dc civac` by the CTR_EL0 line size, before and after the transfer [V `:137-146`].
- No IOBufferMemoryDescriptor and no IODMACommand.
- **Per-command list swap** [V `:203-264`]:
  1. save the firmware's UTRLBA;
  2. RSR=0, put in ours, RSR=1;
  3. ring slot 0 and poll the doorbell (1 s);
  4. UTRLCLR on failure;
  5. restore the firmware's base;
  6. on any inconsistency, turn the transport off.
- **Preconditions**: HCE=1, `HCS&3==3`, RSR=1, DBR=0, TMDBR=0, **AHIT=0, IE=0**, no fatal IS bits [V `:209-214`].

### Completion and queueing
- No interrupts; it polls `cntpct`.
- One slot, behind a try-lock shared with the recorder [V `:358-371`].
- No MCQ, no work loop.
- **Errors**: the transport turns itself off [V `:256-260`].

### Controller bring-up
- **No HCE toggle and no link startup**: it relies on the firmware's controller [V `:12-13`, `:210`].
- **`tb375fc_ufs_link_hs()` switches PWM to HS** [V `:304-356`]:
  - It reads PA_PWRMODE, connected lanes, PA_MaxRxHSGear and the peer's PA_MaxRxHSGear.
  - It acts only when the mode is 0x55 (SLOWAUTO).
  - It uses the MT6897 `ufs-pmc-via-fastauto` order:
    1. raise the PA_TxHsG*SyncLength values to at least 0x48;
    2. set HS-G1 Rate B and FASTAUTO (0x44) with the user-data timeouts 8191/65535/32767 in PA (0x15b0..) and DME (0xd041..);
    3. then set the target gear, FAST (0x11), and PA_TxHsAdaptType (0x15d4) = 1 for G4 and above.
  - It waits for IS.UPMS and checks HCS.UPMCRS == PWR_LOCAL [V `:292-302`].
  - The board result was "pwrmode 0x11 gear 4 lanes 2/2" [C comment `:272-274`].
- No hibern8 handling.

### Platform specifics and matching
- MT6897 constants: `UFS_PA 0x112b0000`, LUN 2, the mrdump LBA [V `:24-26`, `:48`].
- **No DT/ADT matching**: their DTS has no UFS node [V grep `soc/mt6897/dts`, `dts/tb375fc.dts`].
- Partition bounds are board-specific constants [V `Tb375fcUfs.cpp:199-201`]. The README warns that they are not a generic map [V].

### Maturity
- **Claimed**: UEFI hands off; the root window is published; a RestoreRamDisk APFS is mounted; five owner-root records on 2026-11-09 [C README].
- `Tb375fcDiag.md`: "The new shared READ(10) path and IOKit publication require separate validation" [V].
- **Writes**: diagnostic log slots only.
- **Key difference for us**: their adoption assumes HCE=1 at handoff. **In our chain v13 found HCE=0, HCS=0 and a zero list base at XNU time** [V `v14-ufs-init.md:4`]. Their chain may have a UEFI UFS DXE, `Tb375fcDiagDxe`, which is named but not published [I; V comment `Tb375fcDiag.c:5`]. So their transport cannot start in our chain without our v14 init.

### Would it build against xnu-10063?
- Everything the late-registration recipe needs exists in **our** `kernel.macho` [V nm]:
  - `_OSKextLoadKextWithIdentifier`;
  - `OSMetaClass::preModLoad`/`postModLoad`/`getMetaClassWithName`;
  - `_g_kernel_kmod_info`.
- IOStorageFamily and APFS are in our prelink roots [V `profiles/os/ipados-17.7.11-21H461/profile.toml`, `roots`].
- Our tree carries IOStorageFamily source `e45fbe30` [V], and the runtime class-size check protects against a layout mismatch [V `Tb375fcUfs.cpp:303-305`].
- On arm64 without PAC, their ptrauth class-name precautions are unnecessary [I].
- The `bsd_init` hook is a three-line patch.
- `Tb375fcDiag.c` is freestanding: it declares `ml_io_map` and `kvtophys` itself, and both exist in our kernel [V nm].

---

## 3. AnkitChoudhary-1/Hackios-mt6833-port

### Basics
- **License**: by directory [V `LICENSE:1-12`]:
  - the kernel patch, `xnu/files/` and `drivers/` are **APSL 2.0**;
  - the rest is MIT.
- **Target**: **xnu-8796.121.2** (iOS 16.5, Darwin 22.5) [V `VERSION`].
- **Build**: drivers are listed in `drivers/*/conf`/`mtk/*/drivers/*/conf`, copied into `bsd/dev/`, and selected with `CONFIG_HAKIOS_*`. They are static in the kernel [V `drivers/storage/conf`, `mtk/mt6833/configs/mt6833.config:6`].

### MT6833 driver (`mtk/mt6833/drivers/storage/hakios.mt6833_ufs.c`)
- **A stub.**
  - `ufs_read_sectors()` only polls HCS.DP and returns `true`. **No UTRD is ever built and no doorbell is rung** [V `:105-116`].
  - `find_partition()` then checks an **uninitialised** `kalloc_data` buffer for "EFI PART".
  - Either way it hard-codes `xnusys` at LBA 0x20000 with 0x800000 blocks [V `:118-153`].
  - The strategy routine "reads" by calling the stub [V `:192-205`].
  - The result is a BSD `bdevsw`/`cdevsw` (`/dev/ufs0`); there is no IOKit [V `:251-321`].
- **The claim does not match the code**: the README says "WORKING" [C `README.md:13`]. The only boot log comes from **QEMU** (an Ubuntu UEFI and `PciRoot`), and it shows only that `mt6833_ufs` was built in [V `devices/light/boot.log:1-3`, `:89`].

### Generic driver (`drivers/storage/hakios.ufshc.c` + `hakios.ufs.c`): Qualcomm SC7280, not MTK
- Its main path is a **loader mailbox**: UEFI never exits, and core 0 serves the kernel's block requests with Qualcomm UFSDxe [V `hakios.ufs.c:5-13`].
- With `ufs_native=1` the kernel instead puts its own 32-slot list in place of UEFI's list. Commands are restricted by a **read-only whitelist** [V `hakios.ufshc.c:1-50`, `:123`, `:253-330`].
- **Completion**: interrupts stay off, a kernel-thread **poller** runs, and waiters use `msleep` [V `:586-700`].
- **Memory**: the list and UCD are mapped write-combined (`ml_io_map_unmappable(..., VM_WIMG_WCOMB)`) [V `:1237`, `:1257`], and `FlushPoC_DcacheRegion` is applied to the data [V `:794`, `:828`].
- One BSD block node is created per GPT partition [V `hakios.ufs.c:1-4`].
- The project's own review found a multi-slot timeout cascade (F2) and interrupts masked for about 2 s (F9) [V `docs/driver-review/storage.md:81-88`].
- Hard-coded `UFSHC_PHYS 0x1d84000` [V `hakios.ufshc.c:76`].

### Maturity
- SC7280: reviewed with traces on a Qualcomm phone [V review doc].
- MT6833: non-functional [V code].
- No IOKit integration, no interrupts, no bring-up and no gear switch in either driver.

---

## 4. Our v14 (for reference) [V `v14-ufs-init.md`, `gen14.py`]

- **Cold init in XNU**:
  - SiP `0xC2000276` REF_CLK and DEVICE_RESET;
  - XOUFS bit 7;
  - HCE;
  - MT6897 pre-link DME (0xD0A8, 0x155E, 0xD0A6);
  - DME_LINKSTARTUP ×3, with an MTCMOS fallback;
  - post-link UniPro clock gating;
  - UTRL and UTMRL in BSS;
  - NOP OUT/IN;
  - fDeviceInit.
- **Commands**: polled single slot; TEST UNIT READY, READ CAPACITY(10) and READ(10) on LUN 2.
- **State**: IE=0, link at PWM-G1, HCE=0 at the end.
- It runs as a one-shot thread call inside a `pe_init.c` patch. There is **no IOKit object** yet.

---

## 5. Reuse matrix

| Component | Source | Verdict | Reason |
| --- | --- | --- | --- |
| UTRD/UCD/PRDT builder, OCS/response/sense checks (`hostIssue`, `hostResponseHeader`, `hostScsiAwait`) | ShengUfs `RootCommands.h:95-330` | **Modify** | This is generic UFSHCI 2.x/3.x code, already factored with port hooks and a host test harness. Remove the `gRootDiagnostic` coupling and the store/log/RPMB policy. Make the LUN a parameter (it is already). |
| Slot pool, FIFO waiters, outstanding mask | `RootCommands.h:388-452`, `RootTransportLayout.h` | **Modify** | Generic. Drop the panic slot at first. The layout constants assume region A and region B. |
| Completion poll (`TransferPoll.h`) and hybrid spin/sleep (`CompletionWait.h`) | ShengUfs | **As-is** | No platform content. |
| IRQ handler and enabling | `NativeUfs.cpp:1098-1145` | **Modify** | Same `armcpu_spi_attach` API as our ArmCpu [V nm: `_armcpu_spi_attach`, `_armcpu_spi_mask` in our kernel]. Change the INTID to **200** (DT `GIC_SPI 0xa8` level [V `third_party/mt6897/decoded/TB375FC_dtb.dts:7982`]) and read it from the ADT if present. |
| Queue takeover (`RootQueue.h`) | ShengUfs | **Modify** | Its preconditions match the state our v14 leaves after S6. It can follow our init instead of the firmware's. |
| DMA allocation (`hostContiguous`) | `NativeUfs.cpp:1161-1176` | **Modify** | `kIOMemoryPhysicallyContiguous \| kIOMemoryMapperNone` is right for us: the DT node has no `iommus` [V research note §2.7]. Drop the SMMU reachability check and keep CAP.64AS. |
| Zero copy via `ml_vtophys` | `RootCommands.h:465-482` | **Replace** | It works only for kernel-VA buffers. IOBlockStorageDevice hands us an `IOMemoryDescriptor`, so use IODMACommand (see §7). |
| SMMU takeover, GCC, Wi-Fi/DPU SMMU, verified-root windows, Data/log stores | ShengUfs | **No** | Qualcomm hardware or sheng board policy. MT6897 UFS has no SMMU in the path. |
| `NativeUfsBlock` (window device) | ShengUfs | **No** (pattern only) | It publishes image windows, not an LU. The property dictionaries (Internal, Solid State) are worth copying [V `:2420-2444`]. |
| **Late-registration build recipe** (compile `IOBlockStorageDevice.cpp`, renamed metaclass with runtime parent, ctor extraction, `preModLoad`/`postModLoad`) | billyham `scripts/build-tb375fc-storage.py:31-77`, `Tb375fcUfs.cpp:298-316` | **Modify** (port to our build) | It is the only known way to subclass a prelinked-kext class from static kernel code. Every symbol it needs is in our kernel [V nm]. Change the IOStorageFamily pin to our `e45fbe30` and drop the ptrauth/Apple-clang specifics [I]. |
| `Tb375fcUfs` block class | billyham | **No** (pattern only) | Window allow-list for their GPT, one 4 KiB block per call, verified-root policy. |
| `transfer_block` single-slot swap transport | billyham `Tb375fcDiag.c:203-264` | **No** | It assumes the firmware owns the list and that HCE=1, which is false in our chain [V v13]. Sheng's multi-slot code supersedes it. |
| **`tb375fc_ufs_link_hs()` PWM→HS switch** | billyham `Tb375fcDiag.c:276-356` | **Modify** | It is MT6897-specific and the only gear-switch code for our SoC [C hardware]. It must run after our link startup and before the IRQ is enabled. Check it against the vendor `ufs_mtk_pre_pwr_change` in `third_party/mt6897/…` [I]. |
| DME_GET/SET helper | billyham `:276-289` and ours (`gen14.py` `hki_uic`) | **Ours** | Ours already verified on the device; equivalent. |
| MT6833 driver | Hackios | **No** | A stub that issues no commands [V]. |
| SC7280 ufshc / loader mailbox | Hackios | **No** | Qualcomm with UEFI resident and BSD bdevsw. The read-only whitelist idea is a pattern only (it duplicates our static tests). |
| Apple IOBlockStorageDriver, IOMedia, IOGUIDPartitionScheme, IOMediaBSDClient, APFS | Apple, prelinked | **As-is** | In our roots [V profile.toml]. IOGUIDPartitionScheme uses the media's preferred block size, so 4096-byte LBAs work [V `IOGUIDPartitionScheme.cpp:353-368`, `:417`, `:503`]. |
| Apple IOSCSIArchitectureModelFamily 495 and IOSCSIBlockCommandsDevice (SCSI command layer, retries, sense, IOBlockStorageDevice provider) | 21H461 kernelcache [V strings: version 495, `IOSCSIPeripheralDeviceNub` personality on `IOSCSIProtocolServices`] | **Not now** | Not in our prelink roots [V]. The public source stops at **139.0.2** [V `git ls-remote apple-oss-distributions/IOSCSIArchitectureModelFamily`], so its ABI would have to come from a current macOS SDK `Kernel.framework` [I]. Static kernel code cannot link against the kext's vtables and metaclass symbols; it needs either our own kext prelinked by an extended XnuPrelink or a large compiled-in base like billyham's trick, and IOSCSIProtocolServices/SCSITask are much bigger than IOBlockStorageDevice [I]. Revisit later (§6, option B). |
| `IOMemoryDescriptor::performOperation(kIOMemoryIncoherentIOFlush/Store)` | XNU | **As-is** | Our kernel is the BCM2837 configuration, which does **not** define `__ARM_COHERENT_IO__`, so `dcache_incoherent_io_flush64`/`store64` perform real cache maintenance [V `osfmk/arm/caches.c:56`, `:145-230`, `:383`; `pexpert/arm64/BCM2837.h` has only `__ARM_COHERENT_CACHE__`]. Use it for caller buffers instead of hand-written `dc` loops. |
| IODMACommand (64-bit segments, max segment 256 KiB, alignment 4, no mapper) | XNU | **As-is** | Present [V nm `IODMACommand::withSpecification`]. No IOMapper/DART on this platform, so use mapper `nullptr` with `kIODMAMapOptionBypassed` or the default [I]. |
| IOInterruptEventSource on an ADT nub | XNU | **No** (directly) | ArmCpu is an `IOCPU` that dispatches SPIs itself [V `tree/drivers/ArmCpu/ArmCpu.cpp:221-227`, `:479`, `:856-933`]. There is no device-nub interrupt controller [I]. Use `armcpu_spi_attach`, then a wakeup or a provider-less event source. |

---

## 6. Recommended architecture

```
 IOMediaBSDClient (/dev/diskN, /dev/diskNsM)        Apple, prelinked (as-is)
 IOGUIDPartitionScheme -> child IOMedia             Apple, prelinked (as-is)
 IOBlockStorageDriver  -> IOMedia (whole LU)        Apple, prelinked (as-is)
 ------------------------------------------------------------------------
 HakiUfsLU : IOBlockStorageDevice  (one per LU; LUN 2 first)     OURS
   - late registration as billyham (compiled IOBlockStorageDevice.cpp, runtime parent)
   - SCSI translation: READ/WRITE(10/16), SYNC CACHE, TUR, READ CAPACITY(16), sense -> IOReturn
   - IODMACommand -> PRDT; performOperation for cache maintenance
 ------------------------------------------------------------------------
 Generic UFSHCI core (C++ headers)                 ShengUfs RootCommands/TransferPoll/
   - slot pool, UTRD/UCD/PRDT, response/sense      CompletionWait/RootTransportLayout,
   - completion IRQ + hybrid wait, NOP/QUERY        trimmed + parameterised
 ------------------------------------------------------------------------
 MT6897 platform layer (C)                          OURS (v14) + billyham link_hs
   - SiP refclk/reset/MTCMOS, XOUFS, HCE, pre/post-link DME, LINKSTARTUP
   - fDeviceInit, PWM->HS gear switch, legacy-mode (CONFIG.MCQ=0) check
   - resources: MMIO 0x112b0000/0x3000, INTID 200 (ADT if present)
 ------------------------------------------------------------------------
 HakiUfsController : IOService  ("NativeUfs" to reuse the existing personality [I])
```

1. **Controller service.**
   - Name the class `NativeUfs` and match it on `IOPlatformExpertDevice` (`IOMatchCategory NativeUfsRoot`), as ShengUfs does. The xnu-10063 personality already exists, so no new patch is needed [V patch; I that this is enough].
   - Later, add a `ufshci@112b0000` node to our DTS with `reg`/`interrupts`, and match on `IOPlatformDevice` by compatible `mediatek,mt8183-ufshci`. Read the base and IRQ from the nub then [I; ShengUfs uses constants].
2. **Platform layer.**
   - Move the v14 `HAKIOS-UFS-INIT` sequence out of `pe_init.c` into a C file with the API `mt6897_ufs_power_on()`, `mt6897_ufs_link_start()`, `mt6897_ufs_set_gear()` and `mt6897_ufs_reset_all()`.
   - Add billyham's HS switch. Keep IE=0 until the core takes over.
   - Keep the v14 rule of leaving HCE=0 only for the probe build. A driver keeps the controller.
3. **Generic core.**
   - Port Sheng's headers with `gHost` replaced by a context struct, and the SMMU and diagnostics removed.
   - Use 31 or 32 legacy slots, with the request list on a write-combined page (`hostSlotsUpgrade` logic).
   - Use IRQ completion via `armcpu_spi_attach(200, level, …)` with IE=UTRCE.
   - Use Sheng's busy retry and per-op deadlines.
4. **IOKit and SCSI.**
   - Publish **LUN 2 as one IOBlockStorageDevice**, with 4096-byte blocks, max transfer 1 MiB and the Internal and Solid State properties.
   - Apple's stack then builds IOMedia, parses the GPT and creates the BSD nodes. No window code is needed.
   - **Writes off** by default. Add writes later behind an LBA allow-list (§7).
5. **Option B (later).** Investigate making the core an `IOSCSIProtocolServices` provider, so that Apple's `IOSCSIPeripheralDeviceType00`/`IOSCSIBlockCommandsDevice` 495 replaces our SCSI translation. This needs:
   - SCSI families added to the XnuPrelink `roots`;
   - SDK headers;
   - a way to link a subclass of a kext class (extend XnuPrelink to prelink our own kext, or compile the base classes in).

   This is the maximal-reuse target, but its ABI risk is high, and no reference project has done it [I].

---

## 7. What we must write ourselves, and why

| Item | Why nobody provides it |
| --- | --- |
| MT6897 cold bring-up as a reusable layer (refclk, reset, MTCMOS fallback, HCE, DME pre/post-link, LINKSTARTUP, fDeviceInit) | Both MTK references assume the firmware leaves the link up. In our chain it is down [V v13]. Only v14 has this sequence. |
| Integrating the gear switch after our own link startup | billyham's function assumes LK's PWM-G1 state and a recorder lock. The sequencing and the peer gear query must fit our init [I]. |
| IODMACommand-based PRDT from the caller's `IOMemoryDescriptor` (prepare, gen64 segments, `performOperation` clean/invalidate, complete) | Both IOKit block classes copy through bounce buffers [V Sheng `:2510`, billyham `:248`]. Sheng's zero copy only accepts kernel VAs. |
| Whole-LU `IOBlockStorageDevice` and SCSI→IOReturn mapping (READ/WRITE 16 for LBAs above 2^32 blocks is optional at 31 M blocks; READ CAPACITY(16); UNIT ATTENTION handling) | Both publish windows with fixed geometry. |
| Asynchronous completion (complete `IOStorageCompletion` from a thread or work loop, not inline) | Both complete inline in the caller's thread [V]. This is acceptable at first. It is needed for throughput under IOBlockStorageDriver [I]. |
| Error recovery: UTRLCLR plus task-management ABORT TASK/LU RESET; on fatal IS, host reset and full re-init through the platform layer | Sheng poisons the host forever [V]. billyham turns its transport off [V]. Hackios turns it off as well [V]. |
| Write policy for LUN 2 (allow-list of partitions or LBA ranges, read-only default, our static tests extended) | Sheng's store/log windows and billyham's mrdump slots are board policy for other layouts. |
| Build glue in our framework: an archive recipe and a `bsd_init` hook (or a matching personality) | billyham's script targets xnu-12377/arm64e/Apple clang. We need the xnu-10063 arm64 compile records and our IOStorageFamily pin `e45fbe30`. |
| Deliberately **not** written now: MCQ, hibern8/AHIT, runtime PM, inline crypto, RPMB | MT6897 supports MCQ (the DT lists the per-queue SPIs 0xb1..0xb8 [V DT `:7982`]), but legacy doorbell mode suffices. We have no suspend. CE=0 returns plaintext of plaintext partitions [I research note §2.6]. |

## 8. Open checks (on the device, later)

- After v14 S6, does `hostStopQueue`'s check `HCS & 0xf == 0xf` hold? It needs UCRDY, UTMRLRDY, UTRLRDY and DP [I].
- Do UTRCS interrupts arrive on INTID 200 once IE=UTRCE is set? Look at the `armcpu_spi_count(200)` counter [I].
- Does the HS switch succeed after **our** link startup? Expected: pwrmode 0x11, gear 4, 2 lanes [C billyham].
- Does Apple IOStorageFamily accept the late-registered subclass on xnu-10063? Compare the class size check with the `e45fbe30` header [I].
