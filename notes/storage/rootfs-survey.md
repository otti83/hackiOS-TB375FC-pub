# iPadOS root from on-device storage: reuse survey (2026-11-30, read-only)

Policy follows `docs/DRIVER_POLICY.md`. The search order was: same device, same SoC, other XNU ports, Linux, other OSS.
The device and adb were not touched. No Apple binaries and no device serial numbers are included in this note.

Each claim carries one of these tags:

- **[V]**: verified. The evidence is a file and line, a commit, or a URL.
- **[I]**: inferred. Not yet confirmed.

The main sources are these four:

- **B**: billyham07/UniXNU-tb375fc, commit `cc4da0e`. Local copy: `third_party/ufs-compare/UniXNU-tb375fc`.
- **F**: the UniXNU framework, commit `5dc00d2`. It is `/root/stage2/UniXNU` in the WSL UniXNU-Build distro.
- **S**: ShengUfs, commit `02a67a7`.
- **D**: our own device configuration, `/root/stage2/device-tb375fc-17`.

---

## 0. Correction of a premise (important)

- Our kernel is not Apple's kernelcache itself. **[V]**
  - It is a DEVELOPMENT kernel (BCM2837 configuration) built from xnu-10063.141.1 sources.
  - 31 Apple kexts extracted from the 21H461 kernelcache are linked in afterwards with XnuPrelink.
  - Evidence: in F `profiles/os/ipados-17.7.11-21H461/profile.toml`, `[kernel.prelink]` has `kernel = build/xnu/.../mach.development.bcm2837...` and `roots = [... 31 entries ...]`.
  - Therefore patches to XNU (root authentication, hooks into the mount path) are usable.
- The framework's arm64 patch series already contains the patches the root needs, and they are already applied to our tree `xnu-hakios` (`0a63e5c`). **[V]**
  - Evidence 1: `xnu-hakios/bsd/kern/bsd_init.c:1061-1101`. It has `require_rootauth` and the XNU_OWNER_ROOT_AUDIT/TRUST branches.
  - Evidence 2: `bsd/kern/kern_exec.c:7019-7055`. It has XNU_OWNER_CACHE_MOUNT.
  - They are only switched off by CONFIG for now. D's `.config` has no OWNER_*. **[V]**
- The 17.7.11 profile is built on the assumption that the root boots from the device's disk. **[V]**
  - `[userdata] windows = OS, SystemOS` and `[root] os_volume_uuid = 04769D26-2CA0-4825-B443-E2E5F88300F2` are already set (end of profile.toml).
  - The matching IPSW components are as follows. **[V]** (profile `[ipsw.sha256]` and `out/ipsw/21H461/*.trustcache.json`)

| IPSW component | File |
| --- | --- |
| OS | `044-76040-038.dmg` (matched by StaticTrustCache) |
| Cryptex1,SystemOS | `044-76034-038.dmg` (matched by Cryptex1,SystemTrustCache) |

## 1. How prior work moves from a RAM root to the real root

### 1.1 Prior work on the same device (B: iPadOS 27, arm64e, xnu-12377)

**Where the images go**

- LBA ranges of UFS LU2 are exposed as read-only "windows", each as its own whole-disk IOMedia.
  - The OS volume window is `tbroot_lba/blocks/uuid`, and the SystemOS cryptex window is `tbsys_*`. **[V]** `package/Tb375fcUfs.cpp:321-341`
  - The content of a window is the raw APFS image from the IPSW.
- The allowed ranges are as follows. **[V]** `Tb375fcUfs.cpp:195-203`
  - the unused tail of super
  - mrdump
  - "tb_ipados (sdc83)": LBA 14393088..31170552
- Note: our hakios (18587392..31170551) lies inside this range.

**Data volume**

- It uses a seed in RAM. **[V]** `Tb375fcUfs.cpp:55-71`, `configs/bootstrap_defconfig:30-34`
  - DarwinBoot places it at `/chosen/memory-map/PackedRAMDisk`.
  - NativeRamBlock turns it into an IOMedia, and `offline-owner-systemos-mount` mounts it as APFS on `/private/var`.
- The seed is built with macOS hdiutil. **[V]** `ci/make-data-seed-tb375fc.py`, `.github/workflows/data-seed.yml`
  - Its content is a copy of `private/var` from the IPSW's OS volume (without staged_system_apps).
  - `--skip-setup` writes a plist that marks Setup as already done.

**How the root is chosen**

- The boot arguments are `tbroot=1 tbroot_lba= tbroot_blocks= tbroot_uuid= tbsys_*`, plus `tb_unverified=1` and `tb_skip_ignition=1` when needed.
- rd= is not used. **[V]** `Tb375fcUfs.cpp:288-341`
- The seal (SSV) is not bypassed; it is replaced by the owner root. **[V]** README section "Owner-verified read-only root" and `patches/xnu-12377/tb375fc-root-binding.patch`
  - Apple's `FSIOC_KERNEL_ROOTAUTH` still ends in error 80.
  - After that, the owner accepts the root only when all of the following hold:
    - there is an RSA-signed policy, and the hash matches on every 4 KiB read
    - the mounted device matches rootdev
    - it is read-only
    - exactly one matching IOMedia exists
- The hash table for the whole OS is about 82 MB and does not fit in the 64 MiB boot image. Therefore `tb_unverified=1`, which matches by UUID only, is provided. **[V]** `Tb375fcUfs.cpp:88-90, 205-215`

**launchd**

- What runs is the IPSW's `/sbin/launchd`.
- Before that, the kernel's `load_init_program` does these two things. **[V]** F `patches/xnu/offline-owner-systemos-mount.patch`
  - It union-mounts SystemOS on `/` and sets bit 3 of dyld_flags (skip Ignition).
  - It mounts Data on `/private/var`.

**What the logs show was reached** **[V]** (README table, 2026-11-09)

- A signed root was accepted and APFS could be mounted. However, the image used was the 232 MiB RestoreRamDisk test image, not the production OS.
- All three tampered test cases were rejected.
- Output reaches "launchd[1] exec process signature accepted". Execution at EL0 has not been observed yet.

### 1.2 The UniXNU framework (F: the same profile as 17.7.11)

**Image layout (SHNGROOT)** **[V]** `docs/concepts/userdata.md`, `docs/guide/userdata.md`, `scripts/unixnu/userdata.py:1-21`

| Position | Content |
| --- | --- |
| 0 | Manifest `SHNGROOT` (4 KiB, zero-padded up to 1 MiB) |
| 0x100000 | Window `OS`: the IPSW's OS disk image, placed as is, without changing a byte |
| After that | Window `SystemOS`: Cryptex1,SystemOS, placed as is, aligned to a 1 MiB boundary |

- Version 2 can add data objects (block size 4096, flags 3). The content is the hash table of a header-only policy.
- ShengUfs reads this manifest from the GPT `userdata` entry and exposes the windows as IOMedia. **[V]** S `RootLayout.h:59-208`

**How the root is chosen** **[V]**

- `/chosen/root-matching` gets this dictionary: `{IOProviderClass=IOMedia, IOPropertyMatch={UUID=<UUID of the OS volume>}}`.
  - Evidence: F `scripts/unixnu/devicetree.py:324-326`, section 3 of `docs/guide/userdata.md`
  - It is generated from `root_match_volume_uuid` in the board's `[payload.adt]`.
  - On the XNU side, `IOKitBSDInit.cpp:790` reads `root-matching`.
- Mounting also worked with `rd=<BSD name>` (for example `rd=disk1s1`). This was confirmed in QEMU. **[V]** F `scripts/check-original-apfs-root-checkpoints.py:57`
- root-dmg and imageboot are paths for macOS arm64, and no prior work uses them. **[V]** (`bsd_init.c:1063-1067, 1142-1190`)
  - Their usefulness on iOS is **[I]**. We judge them unnecessary.

**Results with the real 17.7.11 image in QEMU** **[V]** F `scripts/check-original-apfs-root-checkpoints.py`

- OS disk image: UDIF format, 5,157,406,069 B compressed, 6,077,580,800 B expanded.
- Volume state: `Sealed=No`, and the FullName was `DawnUpdate21H461.J120J121J207J208OS`.
- After 167 reads, APFS vfs_mount returned 0. UUID matching gave the same result.
- If you try to make the sealed SystemOS cryptex the root, APFS refuses.
  - Message: "Rooting from the live fs of a sealed volume is not allowed on a RELEASE build"
- If an unsealed OS is made the root, it panics with `rootvp not authenticated after mounting`. **[V]**
- Conclusion: the OS volume must be the root, authenticated by the owner root (OWNER_ROOT_TRUST).

**The later stages** (output of the QEMU check scripts. **[V]**)

- `check-owner-root-checkpoints.py:106-108`
  - The root was accepted only when the owner signature, verified reads, and the check of the mounted media were all present.
  - A signed root with a different UUID was rejected.
- `check-owner-systemos-mount-checkpoints.py:88`
  - The signed SystemOS could be mounted read-only.
  - Without SystemOS, boot stops there.
- `check-owner-dyld-startup-checkpoints.py:110-112`
  - Bit 3 of dyld_flags was set.
  - The cache pre-check confirmed 53,998 blocks and 68 pages in 4 KiB units.
  - The AMFI PMGR panic remains.
- `check-native-ram-data-checkpoints.py:67-69`
  - Data in RAM could be read and written.
  - The next stop was that libobjc-trampolines could not be found.
- `check-owner-union-checkpoints.py:75-77`
  - The union root and writable Data worked.
  - An IPC zone panic remains.

**What was reached on a real device (Redmi K40 / alioth, SM8250, the same 17.7.11 profile, ShengUfs)**

- It read the OS and SystemOS windows from UFS, authenticated them with the signed policy, used Data in RAM (RamBlock), and reached the lock screen (about 104 s). **[V]** F `docs/devices/alioth.md`, sections Storage and Image assembly
- The following is also recorded. **[V]**
  - Mounting Data through /dev/md0 gave ENOENT. It must go through the RamBlock IOMedia.
  - cryptexd terminates abnormally with ENOSPC. The cause is not yet identified.
  - If `CONFIG_XNU_VERIFIED_ROOT_PROBE` is disabled, IOFindBSDRoot times out 10 times and panics. This behavior is specific to ShengUfs.

**Handling SSV and the seal, and the absence of PAC and SEP** **[V]** (F `docs/concepts/security.md`, `patches/xnu/*`)

- **Root authentication:** it uses OWNER_ROOT_AUDIT and OWNER_ROOT_TRUST and decides with VerifiedRoot's RSA3072 policy. Apple's autherr stays recorded, and Apple's own authentication is not faked.
- **Cryptex:** in iOS 17 the OS cryptex holds the dyld shared cache. Instead of Ignition (launchd and libignition), the kernel union-mounts SystemOS on `/` and sets bit 3 of dyld_flags.
  - Patches: `offline-owner-systemos-mount` and `zzyb-native-cryptex-os-view`
  - On real iOS, the OS cryptex is mounted from a disk image in preboot, verified by its root hash, and placed at `/System/Cryptexes/OS`. **[V]** (external sources: below)
- **Trust cache:** the two IPSW modules are bundled unchanged.
  - The tool is `scripts/bundle-ipsw-trust.py` (it accepts only v2 modules).
  - DarwinBoot places it at `/chosen/memory-map/TrustCache`.
  - The accepted bundle is pinned to the profile's `trust_cache_sha256`.
- **4 KiB pages:** it uses `native-4k-signature-hash-cache`. In D's `.config`, `CONFIG_XNU_NATIVE_CS_HASH_CACHE=y` is already set. **[V]**
- **PAC:** 21H461 is an arm64 build for iPad7,1 (A10X) and does not use PAC. That matches MT6897. **[V]** (profile product, arch arm64)
- **Launch constraints:** they can be disabled with `sheng-no-lc=1`. **[V]** `zzyc-owner-skip-launch-constraints.patch`
- **AMFI:** set these values in the ADT. **[V]**
  - `amfi-only-platform-code=1`, `vmm-present=1` (because there is no PMGR; B has them in board.toml, and D has them set too)

## 2. How to build the image for the 48 GiB hakios (disk0s83)

| Step | OS to use | Evidence |
| --- | --- | --- |
| Extract the OS and Cryptex1,SystemOS from the IPSW | **Linux works.** 17.x is not AEA-encrypted | [V] `docs/guide/userdata.md`: AEA is only for 27 |
| Build the SHNGROOT image: `./unixnu build userdata --ipsw <URL or ipsw> [--dry-run]` | **Linux works.** `udif.py` expands LZFSE | [V] `userdata.py:20-21, 64-67` |
| Build the hash-table objects (v2, `--object NAME.vroot=FILE`) and the signed policy: `kits/VerifiedRoot/tools/manifest.py` | It is Python, so it should run on Linux. `build-owner-os-policy.py` uses hdiutil, so it is for macOS | [I] / [V] (`build-owner-os-policy.py:1-30`) |
| Build the Data seed: `scripts/make-data-seed.py --skip-setup` (hdiutil. B has `ci/make-data-seed-tb375fc.py`) | **macOS is required.** Linux has no tool for creating APFS | [V] / [I] |
| Build the trust cache bundle: `bundle-ipsw-trust.py` | Linux works. The two inputs are already in `out/ipsw/21H461/` | [V] |

**Size**

- OS window: 6,077,580,800 B (5.66 GiB). **[V]**
- SystemOS window: estimated at a few GB. **[I]** (not fetched yet; to be confirmed with a dry run)
- The total, including the 1 MiB header and the 1 MiB alignment of each window, is expected to stay well under 10 GiB. **[I]**
- The capacity of hakios is 12,583,160 blocks x 4096 = 51,540,623,360 B. **[V]** (computed from the LBAs)
- The remaining roughly 38 GiB is for the persistent Data store and the hash-table objects later.

**How to write it**

- The simplest way is to write it raw from Android first. **[I]**
  - Proposed steps: split the file and push it to `/data/local/tmp`, check sha256, then write it with `dd of=/dev/block/by-name/hakios bs=4M conv=fsync`. Then read it back and compare hashes.
  - userdata has 60 GiB, so there is enough room for the staging area.
  - Do not use Windows PowerShell pipes, because they can corrupt binaries. F's docs also warn about this.
  - The write is done with the user's approval and while the user is present (following the RECOVERY policy).
- Writing from XNU waits until the allow-list extension and the store feature are ready.

**About ShengUfs's name assumption**

- ShengUfs and userdata.py assume the GPT name `userdata` and LUN 0. **[V]** `RootLayout.h:108`, `userdata.py:180`
- To fit our environment, two places change.
  - ShengUfs side: a local patch that sets the name in RootLayout.h to `hakios` and the LUN to 2
  - userdata.py side: set first_lba=18587392, last_lba=31170551, lba_bytes=4096 in `[userdata]` of board.toml
- The `fastboot flash userdata` shown in the report must never be run.

## 3. What is needed on the XNU side

1. **Exposing the windows (Mt6897Ufs)**
   - Read the SHNGROOT at the start of hakios and expose OS and SystemOS, each as its own read-only whole IOMedia.
   - What to reuse:
     - S `RootLayout.h`: manifest validation
     - B `Tb375fcUfs.cpp:298-341`: one instance per window. Our `Mt6897UfsBlock` already has a way to create an instance for a given range **[V]**
   - Properties to set (reused from S `NativeUfs.cpp:2418-2443`):
     - Protocol Characteristics: Internal and Virtual. This keeps Disk Arbitration from delaying the mount or ejecting the cryptex
     - Medium Type: SSD
     - ejectable and removable false, write protect true
   - Whole and Content are set by the family. **[I]**
2. **Handling disk0s83 itself**
   - Since it starts with SHNGROOT, the APFS container scheme should fail when it probes it. **[I]**
   - To avoid duplicate media with the same UUID, we also consider changing the GPT type to something other than APFS. However, changing the GPT is manual work.
3. **Root matching**
   - Set `root_match_volume_uuid = 04769D26-...` in the ADT.
   - Remove `rd=md0` and the mockfs RAMDisk.
4. **Owner root**
   - Enable these CONFIG options: `XNU_OWNER_ROOT_AUDIT`, `OWNER_ROOT_TRUST`, `OWNER_CACHE_MOUNT`, `OWNER_CACHE_STARTUP`, `OWNER_UNION_SYSTEMOS`, `OWNER_BOOT_MANIFEST`, `NATIVE_RAM_BLOCK`, `OWNER_DATA_MOUNT`, `OWNER_DATA_VOLUME_UUID`
   - These functions must be provided: `native_verified_block_root_authorized`, `native_verified_block_volume_device`, `native_ufs_block_authenticates`
   - Sources to reuse: B `SourceRootBinding.cpp` (originally commit `6894001` of UniXNU-sheng) and S `authenticatesVolume`
   - Stage A: match by UUID only (the same method as B's `tb_unverified`). This lowers safety, so **it needs the user's decision**.
   - Stage B: use VerifiedRoot's header-only policy and the on-disk hash table. The cache is S `VerifiedTableCache.h`.
5. **Data**
   - At first it uses a RAM seed (NativeRamBlock of UniXNU/RamBlock).
   - **At this stage no UFS write is needed at boot.**
   - Persistence uses S `native_ufs_store_open` (`data-persist=1`, then `2`) and the RamBlock overlay.
     - Window position: the end of hakios, excluding the log reserve (log-reserve).
     - Window size: at most 1/4 of the partition. **[V]** S `NativeUfs.cpp:1481-1555`
   - Only then is the write allow-list widened, **to the tail range of hakios only**.
   - The last LBA is 31170551. mrdump (31170552 onward) comes right after it, so the boundary must be observed strictly.
6. **Trust cache**
   - Replace it with a bundle of the two IPSW modules.
   - Our current init (org.hakios.init) is replaced by Apple's launchd and becomes unnecessary. If needed, it can be added with `trust-append-module.py`.

## 4. Plan by stage

| Stage | Content | Reuse | What we write ourselves, and why |
| --- | --- | --- | --- |
| R0 | Check the window sizes with `unixnu build userdata --dry-run` and build the image (WSL) | F `userdata.py`, `udif.py` | Only fill in values under `[userdata]` of board.toml |
| R1 | Write to hakios from Android, then read it back and verify (**the user must be present**) | none | Only a procedure document |
| R2 | Expose the windows with Mt6897Ufs and confirm the UUID is visible, read-only. The root is still the RAM one | S `RootLayout.h`, B's per-window instance | A local patch for the name and the LUN. Reason: LU2 and hakios differ |
| R3 | Make the OS the root through root-matching and pass the owner check (stage A) | B `SourceRootBinding.cpp`, F's patches | A small glue code for the check |
| R4 | Union SystemOS, use Data in RAM (a seed built on the Mac), and start the IPSW's launchd | F's patches, `make-data-seed.py`, RamBlock | Add the seed-building step to the NAS build.sh |
| R5 | Switch to VerifiedRoot (stage B) | VerifiedRoot `974f043`, S `VerifiedTableCache.h` | none |
| R6 | Persistent Data (a write window at the tail of hakios) | S's store, RamBlock | Only the allow-list range |

## 5. Risks and cautions

- **Watchdog:** a long read, or the time after launchd starts, may stop the TOPRGU kick. `hakios-stop-after=150` needs to be reviewed. **[I]**
- **Slow I/O:** synchronous I/O through a 1 MiB bounce buffer may make root I/O slow. **[I]**
- **Boot image limits:** the seed and the trust cache must fit in the 64 MiB payload. The kernel command line must be within 1000 B. **[V]** (D's board.toml, alioth.md)
- **Known issues (alioth / QEMU):** cryptexd ENOSPC, the AMFI PMGR panic, and the absence of keybag and SEP (alioth selects AppleKeyStoreState). **[V]**
- **Write failure:** even if writing to hakios fails, Android can still boot. The GPT can be restored with the same procedure as before. **[I]**
- **Policy decision:** stage A (matching by UUID only) weakens the integrity check of the root. This is **a matter for the user to decide**.
- **microSD:** it is not needed at any stage for now. There is no driver, and hakios is enough. It stays only as an alternative if we later want to move Data off the device.

## External sources

- [Cryptex: how a custom iPhone is changing macOS updates (Eclectic Light)](https://eclecticlight.co/2022/11/16/cryptex-how-a-custom-iphone-is-changing-macos-updates/)
- [How Cryptexes are changing macOS Ventura](https://eclecticlight.co/2023/04/05/how-cryptexes-are-changing-macos-ventura/): the OS cryptex holds the dyld shared cache, and on iOS it is placed at `/private/preboot/Cryptexes/OS`
- [OBTS v7 RSR Hell (khronokernel)](https://khronokernel.com/assets/Conferences/OBTS-v7-2024/OBTS-v7.0-RSR-Hell.pdf): the graft onto `/System/Cryptexes/OS`, the root hash, and trust caches
- [apfs-fuse issue 168](https://www.github.com/sgan81/apfs-fuse/issues/168): the iOS 16 SystemOS cryptex uses LZBITMAP compression. Reading it file by file on Linux is hard. We write it into the window as is, so this is not a problem **[I]**

## Decisions (2026-11-30, agent; the user has delegated this through to the end)
- In R3, decide the root by UUID only at first (the equivalent of billyham07's `tb_unverified`). The reason is that the hash table does not fit in the 64 MiB boot image, so integrity verification becomes weaker. This applies only to the intermediate stage of development, and R5 returns to full verification. This is stated explicitly in DRIVER_PROVENANCE and in the record of each version.
- The image write (R1) is done from Android root with dd, and the whole image is read back and compared. It does not affect Android, so it is done unattended.
