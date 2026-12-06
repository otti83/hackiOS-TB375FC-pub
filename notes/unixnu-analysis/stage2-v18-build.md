# v18 (R3/R4) build record (2026-11-30)

## Key points
- **Purpose**: make the iPadOS (OS volume) on the hakios partition the root. Then overlay SystemOS on `/`, put Data at `/private/var`, and start the IPSW's own launchd.
- **Root verification is by UUID only** (development stage R3; equivalent to billyham07's tb_unverified). Per-block verification returns in R5.
- **Image**: `stage2b-out\loader-payload-boot_a-full-v18.bin` (sha256 `a8efe987a5449ea275f44087b348a1d65ea48a7e403fc18aa8b9fa65344dd1d4`). The standard entry is `o`.
- **Host tests** all passed. QEMU has no UFS, so no root appears. Even so, it was confirmed to proceed up to rebooting via PSCI.
- **Not yet tried on the real device.**

## Build
## Build (English)
- Kernel `2a6a2a62…` (built by `stage2-out/v18-kbuild.sh`, log /root/stage2/logs/122-kernel-v18.log).
- Payload `3348bcce…`; kernel inside the payload, with the K-entry crumb: `30ad5b85…`.
- Loader `a9f7e4cd…` and FD `5a4e077a…`: both unchanged.
- Inflated kernel field 43,166,832 B: fits the proven 54,231,360 B.
- **Payload contents:** 52.4 MB of 64 MiB.
  - kernel.macho 51.3 MB;
  - the ADT;
  - trust cache 61,356 B (the bundle of both 21H461 modules, unchanged; sha256 `7416ca4f…`, which equals the profile pin, so it is passed as `--trust-cache` and DarwinBoot checks it);
  - the Data seed `scratch-data.img` 1,048,704 B (`83906bbb…`, PackedRAMDisk, 16 GiB logical).
- **ADT:** root-matching `04769D26-…`, PackedRAMDisk, TrustCache, and the product and buttons nodes.

### Kernel configuration (defconfig, applied)
OWNER_ROOT_AUDIT, OWNER_ROOT_TRUST, OWNER_CACHE_MOUNT, OWNER_CACHE_STARTUP, OWNER_UNION_SYSTEMOS, OWNER_BOOT_MANIFEST, OWNER_DATA_MOUNT, NATIVE_RAM_BLOCK, OWNER_DATA_VOLUME_UUID=04FE87A1-4392-4238-8CB3-B37A004EC5D7, and HAKIOS_OWNER_UFS_UNVERIFIED.

These are the same set as billyham07's `configs/tb375fc_defconfig`. It runs on the 17.7.11 profile with prelinked crypto and NATIVE_AES, not on SOURCE_STORAGE.

UniXNU's `build-xnu-4k-baseline.sh` allows TRUST only with VIRTIO_BLOCK or SOURCE_STORAGE, and AUDIT only with the VerifiedRoot probe. Our local branch `hakios/userdata-partition` (commit `d336e74`) adds one explicit opt-in, `XNU_HAKIOS_OWNER_UFS_UNVERIFIED=1` with `NATIVE_UFS=1`, which prints a notice.

### Boot arguments of entry o (244 B, limit 1000)
`-v serial=3 debug=0x14e use_contiguous_hint=0 cpus=1 hakios-prz=0x480f0000 hakios-prz-size=0x80000 wfi=1 hakios-stall=45 hakios-stop-after=300 hakios-hold=15 hakios-idle=1 hakios-ufs=7 hakios-root-unverified=1 data-persist=2 sheng-no-lc=1`

- `rd=md0` has been removed.
- `sheng-no-lc=1` switches launch constraints off (the UniXNU zzyc patch), as the reference boards do.
- The other menu entries are:
  - `r`: the v17 diagnostics on v18. The root is refused, which leads to a panic and then PSCI.
  - `w`: the idle run without storage.

  A real v17 fallback is the v17 image itself.

### What each stage should log on the device (ring / screen)
1. K-entry … K11 as before. Then `K-ufs4: Mt6897Ufs (ShengUfs port) scheduled, owner root: SHNGROOT windows + Data store (v18)`.
2. The cold init (as in v15b), then `K-ufs6: SHNGROOT … manifest status 0`, the two `window device published` lines, and `K-ufs7: windows published for the owner root (… unverified=1, data-persist=2)`.
3. The root mount:
   - `K-ufs7: owner-root query: window OS volume 04769D26-… -> AUTHENTICATED`;
   - the kernel's `root authentication decision recorded`, with Apple's autherr recorded and owner_authorized=1.
4. SystemOS: `K-ufs7: owner-root query: window SystemOS volume 8846FE78-… -> AUTHENTICATED`, then the union mount (owner-systemos-mount checkpoints).
5. Data:
   - NativeRamBlock opens the store (`store open 4194304 blocks: OK (mode 2) LBA 26714104`);
   - the state is fresh or resumed;
   - Data (04FE87A1-…) is mounted on `/private/var`. On failure: `offline scratch Data mount failed: N`.
6. `load_init_program` with the IPSW's `/sbin/launchd`, then userland logs. STOP comes 300 s after K11, then PSCI back to Android.

### Host tests (`stage2-out/v18-tests.sh`, log `stage2-out/payload-v18/tests-v18.log`)
- **Static:** 50/50 pass. Two checks are new:
  - the gate now allows modes 4..7;
  - root authentication needs `hakios-ufs=7` plus `hakios-root-unverified=1` and returns a zero digest.
- **Other host tests:**
  - window test 28/28;
  - chunk test;
  - the ShengUfs host tests on our headers, with the real manifest;
  - `SourceRootBinding.cpp` is byte-identical to billyham07's;
  - `wdt_exit_test`.
- **verify_candidate:** ALL PASSED.
- **QEMU** (`stage2-out/qemu/run-v18.sh`; `v18-s0.log`, `v18-o.log`):
  - s0 (hakios-ufs=0): PSCI reset at +60 s.
  - o (hakios-ufs=7): PSCI reset at +61 s.
  - virt has no UFSHCI, so no root appears in QEMU. The idle, STOP and PSCI paths work, and waiting for the root does not block the pulse.
  - The owner root, the union and the Data mount **were not exercised in QEMU**. UniXNU's QEMU root checks need VirtioMmioBlock and VerifiedRoot policies, which this board does not build.

### Commits
- `device-tb375fc-17` main `8aaa3de`.
- UniXNU `hakios/userdata-partition` `d336e74`.
- xnu-hakios is unchanged: only configuration flags changed, and the patches were already applied.

### Risks on the device
- **IOFindBSDRoot timing.** The windows appear about 1 s plus the bring-up after NativeUfs starts. alioth's record says that without VERIFIED_ROOT_PROBE, ShengUfs's IOFindBSDRoot timed out. If ours times out, it is a panic, which leads to PSCI.
- **Owner checkpoint symbols without the probe.** The boot-manifest code may require a non-zero manifest digest. Ours is zero in UUID-only mode, so the manifest publish could refuse.
- **The Data store.**
  - It is opened read-write (data-persist=2), and the first boot initialises the overlay header in LU2 26714104…, the only writable range.
  - A failure leaves Data volatile, or fails the Data mount.
  - With a seed above 2 GiB, a read-only store cannot serve Data at all.
- **Userland may stop earlier than on alioth.** Possible causes: AMFI/PMGR, launch constraints (sheng-no-lc is set), cryptexd ENOSPC, and the missing keybag/SEP.
- **Every failure returns to Android** by panic → PSCI, or by stall/STOP → PSCI. A hang is covered by the 0x7D watchdog.

## v18b (2026-11-30): NativeRamBlock registered lazily
- **v18's result on the real device** (`logs/stage2b-v18-run1`)
  - The root switch succeeded (disk4s1, AUTHENTICATED by UUID). SystemOS could also be mounted.
  - After that, `Couldn't alloc class "NativeRamBlock"` appeared twice, and it panicked with `offline scratch Data mount failed: 2`.
- **Cause**: in the framework's component build, classes are registered at kernel start-up. At that point IOStorageFamily does not exist yet, so NativeRamBlock was not registered.
- **Fix** (the same way as billyham07 cc4da0e): NativeRamBlock.cpp (unchanged) was rebuilt as lazy initialization. The slot `libRamBlock.a` is replaced, and registration happens inside `mt6897_ufs_block_start`.
- **Image**: `stage2b-out\loader-payload-boot_a-full-v18b.bin` (sha256 `e4bd3641614a194e03c76883c657b7f3bf22031b3abdf893528da8641fd916d6`)
  - Kernel: `bddd677c…`
  - The FD and the loader are unchanged.
- **Tests**
  - 50 static items, 28 window items, chunk, ShengUfs host tests, wdt_exit: all pass.
  - Lazy-class test (new): all 16 items pass.
  - SourceRootBinding.cpp: matches the upstream git blob.
  - verify_candidate: ALL PASSED.
  - QEMU s0: restarted with PSCI at +63 seconds.
- **Commit**: device-tb375fc-17 `ea94426`
- **What else is missing**: the only alloc failure in v18's real-device log was NativeRamBlock. KernelConfigTables has only 3 personalities: NativeAES, NativeUfs and NativeRamBlock.

## v18c (2026-11-30): create the NativeRamBlock instance (option a)
- **v18b's result on the real device**
  - The class could be registered. But IOKit had tried to create that class before the registration, and failed there.
  - Matching was not redone afterwards, so no instance was created. As a result the Data mount got ENOENT.
- **Fix (option a)**
  - After the lazy registration, call `publishResource("HakiOSNativeRamBlock")`. This redoes IOResources matching, and the kernel's own personality creates the instance.
  - Wait up to 10 seconds until it is created.
- **Diagnostics**: as K-ufs8, the following is printed at start, 2 seconds after the window, and 8 seconds after the window.
  - The instance's state
  - The store's state (header, first_lba, number of writes)
  - The list of IOMedia
  - Whether the UUID that the Data mount is looking for was found
- **Image**: `loader-payload-boot_a-full-v18c.bin` (sha256 `f5dfb78d1e24ed0620b7f2a203ee210212c11dc2b462f79b84cf5af2925ba948`, kernel `65d10f89…`)
- **Tests**
  - Static: all 51 items pass (a check of rematch was added).
  - Window: all 28 items pass.
  - Lazy-class test, ShengUfs test, wdt_exit: pass.
  - verify_candidate: ALL PASSED.
  - QEMU s0: restarted with PSCI at +62 seconds.

## v18d (2026-11-30): countermeasures for log overflow, and initializing the Data store
- **What happened in v18c on the real device**: it ran for 300 seconds without panicking, and booted up to SpringBoard. But the ring was filled with repeats of "disk1: device is not ready", and all the logs right after boot were overwritten.
- **Cause (confirmed in RamBlock's source)**
  - disk1 is NativeRamBlock's Data disk.
  - A Data disk over 2 GiB refuses all writes with NotReady unless the store is in a readable and writable state.
  - An empty store becomes readable and writable only with `sheng-data-reset=1` (Install and boot). The first boot was empty (state 1), so APFS writes were refused forever.
- **Fix**
  - The default entry was made `i` (`o` plus `sheng-data-reset=1`). Boot with `i` only the first time, and from the second time use `o` (resume).
- **Diagnostics**
  - **Ring**: identical lines are folded into "(last line repeated N times)". The folded count is written out every 10 seconds and before the reboot via PSCI. The 224 KiB before and after the position where the ring was initialized is kept without being overwritten.
  - **First I/O failure**: print all of ShengUfs's diagnostic records, and with `hakios-ufs-fail-stop=1`, panic after 5 seconds and return via PSCI.
  - **Status line**: print K-ufs9's status line every 10 seconds.
  - **Data store failure**: a non-writable state or a RamBlock failure is printed as `FIRST DATA FAILURE`.
- **Image**: `loader-payload-boot_a-full-v18d.bin` (sha256 `c0a6854d1a35c6f679742ec1fcc92c7af2e3249610fdcec78f99ece5ce0ddfa9`)
- **Tests**
  - 51 static items, 28 window items, lazy class, ShengUfs, wdt_exit, and 8 items for v18d: all pass.
  - verify_candidate: ALL PASSED.
  - QEMU s0: restarted with PSCI at +61 seconds.
- **Commits**: device `8d8c542`, xnu-hakios `hakios/v18d-ring` `a0c073d`
