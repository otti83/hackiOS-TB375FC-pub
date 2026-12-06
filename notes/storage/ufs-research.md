# UFS for XNU on TB375FC (MT6897) — research note (2026-11-30)

Read-only desk research. No device, no adb. Tags: **[V]** verified (source given), **[I]** inferred, **[C]** a third party's claim we have not reproduced.

Local paths: `~/hakios/ext/...` is the WSL Ubuntu-24.04 home; `UniXNU-Build:` is the WSL build distro.

---

## 1. Prior art

| Project | What it has | Usable for us? |
| --- | --- | --- |
| **billyham07/UniXNU-tb375fc** (https://github.com/billyham07/UniXNU-tb375fc), local `~/hakios/ext/UniXNU-tb375fc/package/` | **Same tablet, same controller.** `Tb375fcDiag.c` is a polled single-slot legacy UFSHCI transport at 0x112b0000 for LUN 2 (4 KiB READ(10)/WRITE(10)), plus `tb375fc_ufs_link_hs()` (PWM-G1 → HS-G4 via DME_SET/PA_PWRMODE, no PHY init). `Tb375fcUfs.cpp` is a read-only `IOBlockStorageDevice` [V source]. They claim it ran on hardware and mounted an APFS RestoreRamDisk [C]. Target is xnu-12377/arm64e; ours is xnu-10063/arm64. | **Yes, the best starting point.** The register sequences port directly; the LBA constants do not (their GPT has an extra `tb_ipados` partition). See `notes/unixnu-analysis/device-port-report.md`. |
| **UniXNU ShengUfs** (https://github.com/UniXNU/ShengUfs), docs at `~/hakios/ext/UniXNU/docs/porting/ufs.md` | The official `NativeUfs` driver for SM8550 (Qualcomm). It adopts the firmware's request list, uses a polled slot, takes over the SMMU and has a persistent Data store [V docs]. | Architecture and IOKit publication only. The controller glue is Qualcomm-specific (GCC, SMMU). |
| Community forks: RigoLigoRLC/unixnu-nativeufs (SM7325), zg7681/NativeUfs-myron, FFT-infra/NativeUfs-alioth | All Qualcomm [V `docs/drivers/community-*.md`]. | No. |
| **u-boot `drivers/ufs/ufs-mediatek.c`** (https://github.com/u-boot/u-boot/blob/master/drivers/ufs/ufs-mediatek.c; patch: https://lists.denx.de/pipermail/u-boot/2025-October/601741.html) | Igor Belwon, 2025. Compatibles mt6878, **mt8183** and mt8195. Does a full init through u-boot's ufshcd core: PHY power-on, clocks, link startup, and SIP calls for ref-clk and device reset. No MCQ, no crypto [V fetched]. Reported working on MT6878 when run in place of LK, or as the kernel. | **Best reference for a cold init (option c)** and for a UEFI port. GPL-2.0. |
| **EDK2 `UfsPassThruDxe`** (Mu_Basecore, local `UniXNU-Build:/root/stage1d/work-alpha/Mu-Silicium/Mu_Basecore/MdeModulePkg/Bus/Ufs/UfsPassThruDxe`; upstream https://github.com/tianocore/edk2/tree/master/MdeModulePkg/Bus/Ufs/UfsPassThruDxe) | A generic UFSHCI driver. `EDKII_UFS_HC_PLATFORM_PROTOCOL` v3 has **`SkipHceReenable` and `SkipLinkStartup`**, which let it adopt a controller already initialized by firmware [V `UfsPassThruHci.c:1857-1965`]. It needs a small `UfsHcPlatformDxe` that provides the MMIO base. | **Yes, for option (b).** BSD-2-Clause-Patent. |
| **Mu-Silicium** (https://github.com/Project-Silicium/Mu-Silicium) | Has `Silicon/MediaTek/MT6897Pkg`, but its only UFS content is clock tables (`ClockImplLib.c`: TOP_UFS_SEL, IFRAO_UFS, IFRAO_UFS_AES). There is no MediaTek UFS host driver and no `UfsPassThruDxe` in MediaTek platforms [V grep at commit 964a886]. | Clock IDs only. |
| billyham07 `Tb375fcDiagDxe` (a UEFI UFS writer) | Named in code comments; not published [V comments]. | No. |
| HakiOS `third_party/hakios/hakios-xnu-kernel/drivers/board/ufshc.c` and `Hackios-mt6833-port/.../hakios.mt6833_ufs.c` | A list-swap reader written for Qualcomm UFSDxe, and an MT6833 driver with no hardware evidence [V header; `docs/ARCHITECTURE.md:162`]. | Pattern reference only. |
| Apple | The 21H461 (J120) kernelcache contains **no UFS kext**. Storage-related bundles are IONVMeFamily, IOSCSIArchitectureModelFamily, IOSCSIBlockCommandsDevice, IOStorageFamily, AppleNANDConfigAccess and AppleEffaceableStorage [V `strings` on `UniXNU-Build:/root/stage2/UniXNU/out/ipsw/21H461/kernelcache.decompressed`]. A public search for "AppleEmbeddedUFS" found nothing [V]. Apple devices use NVMe-style ANS storage [I]. | No. |
| m1n1 / PongoOS | Apple ANS/NVMe only, no UFSHCI [I, well known]. | No. |

---

## 2. Minimal path to XNU block I/O

### Comparison

| | (a) XNU driver on LK's controller | (b) UEFI reads, stage to RAM | (c) Full init in XNU |
| --- | --- | --- | --- |
| New code | ~600 lines of C/C++ (billyham07 is ~540 + 344) | UfsPassThruDxe + platform DXE + a loader that copies images into the DarwinBoot window | PHY/MPHY, UniPro, clocks, resets, regulators (PMIC over SPMI), SIP calls; thousands of lines |
| Persistence (writes) | Yes | **No.** UEFI drivers are gone after ExitBootServices. | Yes |
| Size limit | None | DarwinBoot window (256 MiB default) and 8 GB RAM. A full iPadOS system volume (several GB [I]) competes with XNU for RAM. | None |
| Survives a controller reset or error | No (no re-init) | n/a | Yes |
| Risk | Low; read-only first | Lowest | High: the vcc/PMIC sequence can brick the link until reboot |

**Recommended order [I]:** (a) read-only → (a) with the HS switch → (a) with writes limited to an allow-listed LBA range. Use (b) only if a large RAM root is wanted before (a) works. (c) only matters for suspend/resume or error recovery.

### Preconditions for (a), reusing the controller as LK leaves it

1. **Nothing between LK and XNU touches UFS.** True for our loader and the FD (task context). Linux never runs, so **Linux's clock gating, VCC low-power mode, auto-hibern8 and MCQ setup are irrelevant**. Only LK's final state matters [I].
2. **Controller enabled and link up:** `HCE==1`, `HCS & 3 == 3` (UTRLRDY and UTMRLRDY), `UTRLRSR==1`, `DBR==0`, `TMDBR==0`, no fatal IS bits. billyham07's code refuses to run otherwise (`Tb375fcDiag.c:210`) [V code]. It is [I] that LK does not stop the HBA before the jump: LK contains `ufs_hba_stop` and `ufs_poweroff_notify` symbols [V strings in `notes/pstore-analysis/lk_a.bin`], and billyham07 reports a working transport after the same LK [C]. **First on-device step: dump CAP, HCS, HCE, IS, IE, AHIT, UTRLBA/BAU, RSR, DBR and the MCQ registers, read-only.**
3. **Legacy doorbell, not MCQ.** LK has no MCQ strings [V strings]. Linux enables MCQ unless `mediatek,ufs-disable-mcq` is set or the SIP query says no [V vendor `ufs-mediatek.c`], but Linux never runs here. So the controller should be in legacy mode [I]. Confirm with the register dump.
4. **UTRL/UTMRL bases:** they point into LK's memory, which XNU may reuse. **Never ring the doorbell on LK's list.** Stop the list (RSR=0), write your own UTRLBA/BAU, then restart (RSR=1). Leave UTMRL alone. billyham07 swaps per command and restores; a dedicated driver can keep its own list [V code].
5. **Interrupts:** poll (OCS in the UTRD plus DBR clear). Keep IE as found; billyham07 requires IE==0. No interrupt aggregation is needed. The IRQ is SPI 0xa8 (INTID 200) if interrupts are wanted later [V DT].
6. **Inline crypto:** leave the UTRD `CE` bit (DW0 bit 23) clear. The host then does no encryption, and **data is returned exactly as stored** [I from the UFSHCI spec]. billyham07 builds UTRDs with CE=0 [V code]. On disk: `super` and the other raw partitions are plaintext; **`userdata` is ciphertext** (see §4). The ufshci_aes clock and crypto reset matter only if CE is used; Linux enables crypto through SIP `UFS_MTK_SIP_CRYPTO_CTRL` [V].
7. **DMA:** the DT node has no `iommus` and no `dma-coherent` [V `decoded/TB375FC_dtb.dts:7978-8000`]. So the device uses physical addresses and is **non-coherent**: clean before and invalidate after each transfer, to the point of coherency. Check CAP bit 24 (64-bit addressing) because RAM extends above 4 GiB; billyham07 checks it [V].
8. **Clocks/VCC:** LK set them, and nobody gates them afterwards [I]. The Mu-Silicium clock library is not known to disable unused clocks [I, not checked]. If AHIT≠0, the controller handles the hibern8 exit on doorbell [I]; billyham07 requires AHIT==0.
9. **Link speed:** LK leaves PWM-G1, 1 lane, ~9 ms per 4 KiB (~0.45 MB/s) [C, comment in `Tb375fcDiag.c`]. LK does contain an "HSG1 FASTAUTO" string [V], so measure it. HS-G4 needs only DME_SET plus PA_PWRMODE (FASTAUTO 0x44, then FAST 0x11), per `ufs-pmc-via-fastauto`; there is no PHY init [V code, C result].
10. **LUN:** the main LU is **LUN 2** with 4096-byte logical blocks [V `device-port-report.md` §3.2; GPT 31,240,192 blocks]. LUN 0 and 1 are the 4 MB boot LUs.
11. **Write protection:** LK has `ufs_set_write_protect` and `rpmb_ufs_set_wp` [V strings]. Some ranges may reject WRITE [I]. Test writes only on an allow-listed range.

---

## 3. IOKit stack and adding a driver in our setup

- **Prelinked set:** 30 Apple kexts copied from the 21H461 kernelcache by `kits/XnuPrelink/emit_prelink.py`, including **`com.apple.iokit.IOStorageFamily` and `com.apple.filesystems.apfs`** [V `~/hakios/ext/UniXNU/profiles/os/ipados-17.7.11-21H461/profile.toml:36`, `stage2-report.md`]. The prelinker copies only kexts that exist in the kernelcache, so **a third-party kext cannot be added to the roots** [V `docs/concepts/prelink.md`].
- **Staged kexts:** "handing off 0 staged kext(s)" is UniXNU's `Boot.c:92` log line. **The shipped DarwinBoot refuses requests with staged kexts** (protocol revision 2 is not implemented) [V `docs/drivers/kexts.md:127`]. Runtime kext loading on iOS kernels is not a viable path [I].
- **The supported way: a built-in driver.** Compile a C++ IOKit class against the kernel's compile records into a static archive, link it into the kernel (`[kernel] archives`, `CONFIG_XNU_BUILD_ARCHIVES=y`), and match it via `KernelConfigTables.cpp` [V `docs/drivers/xnu-drivers.md`]. **Our xnu-10063 series already has a `NativeUfs` personality** (IOPlatformDevice and IOPlatformExpertDevice) behind `XNU_NATIVE_UFS` [V `patches/xnu/native-aes-personality.patch:39-51`]. A class named `NativeUfs` would be matched without new patches [I].
- **Subclassing `IOBlockStorageDevice`:** it lives in the prelinked IOStorageFamily. billyham07 does it this way [V `Tb375fcUfs.cpp:305-330`]:
  1. `OSKextLoadKextWithIdentifier("com.apple.iokit.IOStorageFamily")`;
  2. check the metaclass size;
  3. register its own classes with `OSMetaClass::preModLoad`/`postModLoad` under the kernel kmod;
  4. attach to IOPlatformExpertDevice.

  It also compiles `IOBlockStorageDevice.cpp` from the IOStorageFamily source; our lock file pins IOStorageFamily `e45fbe30` [V]. IOMedia, GPT and APFS then come from Apple's prelinked kexts.

---

## 4. Where an iPadOS system image could live

GPT on LUN 2: 4096-byte LBAs, 82 entries. super 444416–2803711 (9 GiB); userdata 2803712–31170551 (108 GiB); mrdump 31170552–31236087 (256 MiB); flashinfo to the end [V `device-port-report.md` §3.2].

| Option | Readable by XNU? | Cost / risk |
| --- | --- | --- |
| **File in userdata** | **No.** fstab has `fileencryption=aes-256-xts:aes-256-cts:v2+inlinecrypt_optimized` **and** `keydirectory=/metadata/vold/metadata_encryption`, mounted via `dm-userdata` [V `third_party/lenovo/*/fstab`]. Every userdata block is encrypted (metadata encryption, plus FBE for file contents), with keys held by vold/KeyMint [I]. | Not viable. |
| **Free tail of `super`** | Yes (plaintext). billyham07 used 1492992–2803711 (5 GiB) as "super unallocated tail" on their unit [V code]. | The free size on our ROM is **unknown**: parse the LP metadata of `super.bin` (on the NAS backup; not in the WSL copy). Virtual A/B OTA snapshots, `fastboot update` or re-flashing super can overwrite it silently [I]. No GPT change. |
| **Shrink userdata, add a partition** | Yes | In practice it **wipes Android data**: offline f2fs shrink of a metadata-encrypted volume is not possible; `formattable` reformats [I]. Primary and backup GPT must be rewritten; the bootloader is **locked** (seccfg `lock_state 1`, `docs/DEVICE_BACKUP.md`), so this goes through mtkclient DA, whose write path is untested [V doc]. billyham07 did this (sdc83) [C]. Android survives with a smaller /data. |
| **mrdump** (256 MiB) | Yes; all zeros in our backup [V] | Too small for a system image; good for logs or a small root. AEE may write a full ramdump there [I]. |
| **Other LUs** (LUN 0/1, 4 MB each = preloader boot LUs; RPMB) | — | Too small; writing them risks a brick. Re-provisioning LUs wipes the device. |
| **microSD** | Needs an MSDC driver, not UFS | `mmc@11240000` (mediatek,mt6897-mmc, 4-bit) is `status = "okay"` [V DT], and fstab has `voldmanaged=sdcard1` [V]. Whether a physical slot exists is [I]. **No risk to Android.** Old HakiOS has MSDC code (`mtk_emmc.c`) [V `PORTING_MATRIX.md`]. |
| **RAM staging (b)** | Yes | Read-only, no persistence, limited by 8 GB RAM. |

General risks of any UFS write:
- A transport bug can corrupt LUN 2, including the GPT and boot_a.
- Only slot A is bootable (lk_b/dtbo_b are zero), so recovery is LK fastboot or BROM/mtkclient [V `DEVICE_BACKUP.md`].
- A full backup except userdata exists [V].
