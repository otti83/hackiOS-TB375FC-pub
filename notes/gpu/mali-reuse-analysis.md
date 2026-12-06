# Analysis of reusing UniXNU's Mali CSF / MaliMetal on the Mali-G615 (MT6897)

- Created: 2026-12-01. A read-only survey. The device was not touched and adb was not used. The build scripts of the fetched repositories were not run either.
- Policy: follow [docs/DRIVER_POLICY.md](../../docs/DRIVER_POLICY.md) and the user's rule "no self-written GPU driver, shader compiler or Metal translation layer. What we write ourselves is only the MT6897-specific glue (power, clocks, IOMMU, firmware loading)".
- Notation: [confirmed] marks statements whose basis (file:line, commit, URL) was checked. [inferred] marks reasoning that has not yet been checked.
- Proprietary binaries (Arm's CSF firmware, Apple files) are not included in this note. Only sizes, SHA-256s and header structures are listed.

## 0. Conclusion (first)

1. Ken-u's reuse sources are two: the kernel driver **Mali** (XNU IOKit, CSF, Panthor uAPI compatible) and the user-space **MaliMetal** (Metal plugin → metal2vulkan → Mesa PanVK → darwin-drm → Mali). On RK3588 / Mali-G610, SpringBoard's GPU compositing runs at about 50 fps [confirmed]. The shader compilers are **Mesa's Valhall compiler** (built into PanVK) and **metal2vulkan** (AIR → SPIR-V), both existing OSS. There is nothing for us to write [confirmed].
2. MT6897's GPU is a **Mali-G615 MC6, architecture v11**. The G610 is v10, so it is **one generation different**. The CSF procedure on the kernel side (Mali.cpp) is built like Panthor's, and little of it depends on the architecture [inferred]. However, **on the user-space side a Mesa update is mandatory**. The Mesa 26.1-devel that MaliMetal pins has no model definition for the G615. The G615 was added in Mesa `73210bf6` (2026-08-27, from 26.3.0) [confirmed].
3. What we must write ourselves for MT6897 is almost limited to three things: **GPU power-on via IPI to the GPUEB (mtk-mbox)**, handling of reserved memory, and swapping the firmware. It is only a replacement of the part corresponding to RK3588's PMU/CRU. The GPU uses **only the Mali's own MMU, not MTK's M4U/SMMU** (the DT's mali node has no `iommus`) [confirmed].
4. A prior example for the same device is **tb375fc-linux** (mainline 7.2 + panthor + GPUEB power glue. `third_party/ufs-compare/tb375fc-linux`). However its status is WIP and operation is unverified [confirmed]. It is GPL, so we only **read** it and use only facts about registers and IPIs.

---

## 1. Fetched repositories and commits

Stored in `third_party/gpu-compare/` (cloned on 2026-12-01, hooks disabled).

| Repository | Commit | Date | Commits | License |
|---|---|---|---|---|
| Ken-u/Mali | `7167b67ccb20d6c8a29260c0bb1ee30d487617f5` | 2026-11-07 | 15 | BSD-2-Clause-Patent [confirmed: Mali/LICENSE] |
| Ken-u/MaliMetal | `ed4d549635fe993e3a24c85a63727399521c3ef6` | 2026-11-06 | 25 | The original code is BSD-2-Clause-Patent. The Mesa patches are MIT. `metal-plugin/frontend` and `bridge` come from NativeMetal and are MIT [confirmed: MaliMetal/README.md "License", metal-plugin/frontend/LICENSE]. metal2vulkan (steelbrain/metal2vulkan @ `720ef1ce`) is judged "Other / NOASSERTION" by GitHub, and is **unconfirmed** [confirmed: GitHub API] |
| Ken-u/UniXNU-rk3588-common | `10df4ce8b58a32c80ff08017ea5cca56c83abf90` | 2026-11-08 | 81 | BSD-2-Clause-Patent |
| Ken-u/UniXNU-evb10 | `8ae5c74f52aff52adab778561c7e6dac9d31dc78` | 2026-11-08 | 63 | BSD-2-Clause-Patent |

Notes:
- evb10 pins the submodule `package/Mali` at **`9dd949a` (2026-10-31)**. This version does **not include** the CSG SUSPEND/RESUME fix (`7b8aa39`, 2026-11-05) [confirmed: `git ls-tree HEAD package/Mali`]. For porting, use Mali's HEAD.
- The rk3588-common that evb10's `feeds.toml` pins is `d0f4b8b`. The cloned HEAD is `10df4ce` [confirmed: evb10 log `8ae5c74`].

**UniXNU issue #127**: there is no `gh`, so it was read through the GitHub API. The title is "Proposal: Register reusable Mali CSF and MaliMetal GPU acceleration components". Created by Ken-u on 2026-10-30, open, **0 comments**. The maintainers have not accepted it yet, and it is not registered in components.toml [confirmed].

---

## 2. Contents of each repository

### 2.1 Mali (XNU kernel driver, `Mali.cpp` 3155 lines + `mali_uapi.h` 114 lines)

It consists of one translation unit, and is force-loaded into the kernel as `libMali.a` through `CONFIG_XNU_EXTRA_LD_ARCHIVES`, not as a kext. It starts from `mali_start()` (on evb10 the display probe calls it) [confirmed: Mali/README.md "Build", evb10 `package/LegacyDisplayProbe.cpp:941-949`].

| Part | Content | Basis |
|---|---|---|
| SoC-dependent (RK3588) | Power domain 12 of the PMU `0xfd8d8000` (`powerDomainOn`), PLL, dividers and gates of the CRU `0xfd7c0000` (`setClocks`, `mali-pll/div/npll`), a NoC QoS dump, and the GPU physical address `0xfb000000` (`kGpuMapSize 0x200000`) | [confirmed: Mali.cpp:57-69, 102-121, 125-201, 229-245] |
| Generic GPU part | Soft reset, `identify()`, an L2 power-up test, and frequency measurement with the cycle counter | [confirmed: Mali.cpp:203-224, 282-288, 3107-3122] |
| CSF firmware | `mali_csffw.bin` is **embedded in the kernel** as `mali_csffw.inc` (a C array). It parses header 0.x, allocates physically contiguous memory for each interface entry (type 0) and maps it into the MCU's AS0. Protected sections are skipped. The shared region is at VA `0x04000000` | [confirmed: Mali.cpp:291-297, 425-491; tools/gen-fw-inc.py] |
| MMU / page tables | Its own AArch64 4 KiB, 4-level, 48-bit tables (the same shape as io-pgtable). 2 MiB blocks, a physically contiguous pool of up to 512 MiB (`boPoolInit`). MEMATTR is `0x4c4c4c4c9c4c9f4c`, the same as Panthor. TRANSCFG is AARCH64_4K, and PTW is WB | [confirmed: Mali.cpp:332-423, 509-524, 924-957] |
| MCU start | Enable AS0, `MCU_CONTROL=AUTO`, and poll GLOBAL_IF in JOB_IRQ | [confirmed: Mali.cpp:540-549] |
| Global IF | `coreEnMask = SHADER_PRESENT`, timers, ping/config toggles and doorbell 0 | [confirmed: Mali.cpp:567-597] |
| Jobs / queues | `Ctx` (VM and AS), `Group` (a CSG slot and up to 4 queues), a 16-instruction wrapper the same as Panthor's `prepare_job_instrs()`, syncobj seqno, tiler heap, and eviction of idle groups with SUSPEND/RESUME. Slots are fixed at 8 and ASes at 8 | [confirmed: Mali.cpp:843-847, 1407-1790, Mali/docs/notes.zh-CN.md:311-337] |
| Interrupts | **Not used** (all completions are polled) | [confirmed: Mali/README.md "State"] |
| Door to the user | `MaliService` and `MaliClient` (IOUserClient). 15 selectors, which break Panthor's ioctls into pieces. BO mapping is WC with `IOConnectMapMemory64` | [confirmed: mali_uapi.h:1-60] |
| Metal discovery | At run time it creates and registers a metaclass `AGXAccelerator` whose parent is `IOAcceleratorES`. `MetalPluginName=NativeMaliMetal`, `NativeSandboxGrantProcess=backboardd,SpringBoard,…` | [confirmed: Mali.cpp:2828-2899] |
| Cooperation with display | `mali_fence_take/done` (wait for a swap until the GPU completes), `mali_clean_caches`, and the GOP hand-off (weak symbols) | [confirmed: Mali.cpp:46-53, 2955-3039] |
| Boot-arg to select the stage | `mali=1` power and GPU_ID, `2` FW and MCU, `3` command stream, `6/7` groups, `8` expose the service | [confirmed: Mali/README.md "Boot arguments", Mali.cpp:2007-2028] |

### 2.2 MaliMetal (user space)

The path is "backboardd → AGXAccelerator (IOAcceleratorES) → `/System/Library/Extensions/NativeMaliMetal.bundle` → metal2vulkan (Rust) → PanVK → darwin-drm → MaliClient" [confirmed: MaliMetal/README.md, Mali notes:201-215].

- **How it is built into iPadOS**: it does not replace the AGX kext, and does not patch Apple binaries. The stock `MTLCreateSystemDefaultDevice` matches with `IOServiceMatching("IOAcceleratorES")` and loads the bundle from `MetalPluginName`. Its principal class is `NativeMaliMetalDevice` [confirmed: Mali notes:210-212]. The bundle consists of `NativeMaliMetal` (ObjC++ and a Rust static library), the bundled `libvulkan_panfrost.dylib`, and Info.plist [confirmed: metal-plugin/build-plugin.sh].
- **Placement**: the bundle is **not put** in the sealed system volume. It is passed in the payload's "GPU addon" (`NGPUADD2` format, the same as UniXNU's `make-gpu-addon.py`), and the kernel writes it out to `/private/var/ngpu/addons/` on the Data volume. That is union-mounted read-only onto `/System/Library/Extensions` with bindfs [confirmed: metal-plugin/make-addon.py, evb10 `patches/tools/evb10-userland-mounts.c.inc:1749-1969`]. UniXNU itself has the same mechanism (`patches/xnu/zzy-native-gpu-addon-mount.patch`, boot-arg `sheng-gpu-addon=1`) [confirmed: UniXNU checkout in WSL].
- **Shader compiler**: there is nothing self-made. metal2vulkan converts Metal's AIR (metallib) to SPIR-V, and Mesa's NIR → Valhall compiler (the `bi` compiler built into PanVK) compiles it **on the device**. Pipelines are cached, and the location is `~mobile/Library/Caches/com.apple.<proc>/m2v`. The precompile path is only the cache [confirmed: Mali notes:178-179, MaliMetal notes:100-127].
- **Mesa**: AOSP's `external/mesa3d` 26.1-devel (`875160ed`) with 12 patches applied. The content is the Darwin build, os_mman, build-id, host pointer import, external buffers and images, rasterization-order, FPK and so on [confirmed: mesa-patches/, MaliMetal notes:8, 43-62]. PanVK issues Panthor's ioctls directly, so `darwin-drm/drm_darwin.c` (1321 lines) takes the place of libdrm and converts them into MaliClient selectors. It behaves as `selected_coherency=NONE` and `panthor 1.4` [confirmed: darwin-drm/drm_darwin.c:832-846, 1155-1157].
- **Signing and trust**: the cdhash of the ad hoc signed Mach-O goes into the owner trust cache (`make-owner-trust-bundle.py`), and that bundle's SHA-256 is pinned in `trust_cache_sha256` of `board.toml`. **One cdhash trusts one binary**, so it has to be redone at every rebuild [confirmed: Mali notes:155-157, 213-214].
- **Sandbox and mmap**: UniXNU's `zzw-native-adreno-sandbox-grant.patch` permits access by looking at the service property `NativeSandboxGrantProcess` [confirmed]. `mmap(PROT_EXEC)` of a file on the Data volume gives EPERM, so evb10 permits it with `evb10-mmap-grant.patch` [confirmed: Mali notes:189]. `SCTLR_UCT`, which makes CTR_EL0 readable from EL0, is also needed [confirmed: rk3588-common `patches/xnu/rk3588-sctlr-uct.patch`].
- To avoid QuartzCore's 10-bit `b3a8` format, settings files such as `CAEnableDeepFramebuffer=false` are written at every boot [confirmed: Mali notes:219-225].

### 2.3 What rk3588-common and evb10 add

- **rk3588-common**: the basic SoC parts (GIC, UART, PSCI, SMP, eMMC), `Rk3588Dvfs` (SCMI GPU clock, the `Rk3588Gpu` governor), XNU patches (`rk3588-sctlr-uct`, `rk3588-wc-batch-flush`: flushes pages that changed to WC with DC CIVAC. Needed for buffers shared with the GPU to look correct), and the DT's `gpu@fb000000` (left disabled. Mali touches it directly at a fixed address) [confirmed: README.md, patches/xnu, dts/rk3588.dtsi:86-93].
- **evb10**: `package/Mali` (submodule), `build-mali-firmware.py` (FW → .inc), `proprietary-files.txt` (the G610 FW is 274432 B, sha256 `8e7c821a…`), userland hooks (GPU addon, starting the owner's test program as PID 1, mounts), the display driver (`NativeLegacyDisplay`) cooperating with the GPU fence, and boot-arg defaults (`mali=8 mali-metal=1 evb10-gpu-addon=1 mali-pll=1 mali-div=1 …`) [confirmed: porting.toml:220-256, board.toml].

### 2.4 What has been confirmed to work (from the records in issue #127 and porting.toml. Both are about RK3588)

- SpringBoard and the lock screen can be composited on the GPU, and home screen scrolling averages 52.6 fps and peaks at 57.5 fps. No panic for 235 seconds, `vkpipe failed=0`. Confirmed at 750 MHz and 1 GHz [confirmed: issue #127, evb10 porting.toml:227, 240-249].
- Not implemented: DVFS, interrupt-driven completion notification, 9 or more groups, and a mechanism for reporting errors to the user [confirmed: Mali/README.md, porting.toml:229].
- **Unverified on anything other than the G610**, as the author himself writes [confirmed: issue #127 "only been verified on RK3588/Mali-G610"].

---

## 3. Comparison of Mali-G610 (RK3588) and Mali-G615 (MT6897)

| Item | G610 (RK3588) | G615 (MT6897) |
|---|---|---|
| GPU_ID | `0xa8670005` = arch 10.8.6, product 7 [confirmed: Mali notes:39] | arch **11**, product major **3**. Mesa's `PAN_PROD_ID(11, 8, 3)`, Panthor's `GPU_PROD_ID_MAKE(11,3)` [confirmed: Mesa main `src/panfrost/model/pan_model.c:116`, tb375fc-linux `panthor_hw.c:146`]. The real value has not been obtained (read in stage 1) |
| kbase name | LODX (10,7) | MTK name "mali_avalon". kbase is r44p1 [confirmed: path strings contained in `mali_kbase_mt6897_r44.ko`]. `mali_kbase_gpu_id.h` of r32p1 has no arch 11 [confirmed] |
| Cores | 4 cores, SHADER_PRESENT `0x00050005`, STACK `0x55`, L2 1 [confirmed: Mali notes:40] | **6 cores**. The mask is T0C0\|T0C1\|T1C0\|T4C0\|T4C1\|T5C0 = **`0x00130013`** (computed). There is also a table for cutting some of them for efficiency [confirmed: gpufreq_mt6897.h:88-112, gpufreq_common.h:53-77] |
| MMU | VA 48 / PA 40 (`0x2830`), AS 8 | The number of ASes and the VA/PA bits have not been obtained [inferred: the same with AS 8] |
| Coherency | Non-coherent (COHERENCY_FEATURES=0) [confirmed: Mali.cpp:300] | The DT has `system-coherency = <0>`, which means kbase's **COHERENCY_ACE_LITE** (0) [confirmed: the mali node around TB375FC_dtb.dts:8018, kbase `mali_kbase_gpu_coherency.h:25-27`]. MTK's gpufreq enables ACP with `MFG_AXCOHERENCE_CON` at power-on [confirmed: gpufreq_mt6897.c:3439-3464, ACP_ENABLE=1] |
| Register window | `0x200000` | `0x480000` [confirmed: DT]. The content of the added part is unknown [inferred: an MTK extension or added doorbells] |
| Interrupts | JOB/MMU/GPU | JOB 586, MMU 585, GPU 584, EVENT 587, PWR 588 (SPI numbers 0x24a/0x249/0x248/0x24b/0x24c) [confirmed: DT] |
| CSF FW | Rockchip's `mali_csffw.bin`. 274432 B, `8e7c821a…`, interface v1.1.0 [confirmed: Mali notes:61, evb10 proprietary-files.txt] | The device's `/vendor/firmware/mali_csffw.bin`. **290816 B**, sha256 `4e410306…d46c`, header **0.3** (the same format as the RK version). 8 sections (1 of them protected, shared region `0x04000000-0x0400c000`). It also has CONFIG/TIMELINE/BUILD_INFO entries, and contains `git_sha 82671e4…` [confirmed: only the header of `third_party/lenovo/TB375FC_OrangeFox_device_tree/recovery/root/vendor/firmware/mali_csffw.bin` was parsed]. The version of the CSF interface is only known at run time |

About FW compatibility:
- The RK FW cannot be used on the G615. FW is built per GPU generation [inferred (high confidence)]. We will use the device's FW, and Mali.cpp's parser accepts this format. It parses header major 0 and entries of type 0, and skips the others [confirmed: Mali.cpp:443-491 and the header analysis above].
- Where to take it from: `/vendor/firmware/mali_csffw.bin` in Android's vendor partition. It is also in the OrangeFox tree at the same path. **The FW is not distributed**; as with evb10, it is pinned by SHA-256 in `proprietary-files.txt` and turned into a `.inc` locally at build time.

Premises under which MaliMetal and Mali may break on the G615 (all [inferred]. Check at each stage):
1. **Mesa's model table**: Mesa 26.1-devel has no G615, so PanVK rejects it as an "unsupported GPU". We have to move to Mesa ≥ 26.3 (tag `mesa-26.3.1`) and re-apply the 12 patches [confirmed: Mesa `73210bf6` "panfrost: enable v11 gpu models" is from 26.3.0. The commit body says "hopefully they work", so verification on real hardware is thin upstream too]. PanVK's CSF target architectures are `[10, 11, 12, 13, 14]` [confirmed: Mesa main `src/panfrost/vulkan/meson.build:102`].
2. **CSF interface version**: the G610 FW is v1.1.0. The FW of the G615's r44 generation is a newer version [inferred]. Mali.cpp's `GlbInput`, `CsgInput` and `CsInput` have Panthor's v1 shape, and newer FW has more fields. Panthor handles every version with the same structures, so we regard the basic part as compatible [inferred].
3. **Fixed values**: `kAsCount=8`, `kMaxGroups=8`, `kGpuMapSize=0x200000`, `kSharedVa`, and the premise that CsgControl is placed at `+0x1000` [confirmed: Mali.cpp:60, 430, 843, 1494-1499]. If the G615 has more than 8 CSGs it still runs with the cap of 8, but check whether the doorbell position can shift.
4. **Coherency**: Mali.cpp does not write `GPU_COHERENCY_PROTOCOL`. Panthor does [confirmed: tb375fc-linux `panthor_gpu.c:60-63`]. Even if the post-reset value remains ACE-Lite, it works correctly if the CPU side is WC [inferred].
5. **Core mask**: `coreEnMask = SHADER_PRESENT` [confirmed: Mali.cpp:584]. MTK narrows the mask by efuse and segment (`__gpufreq_init_shader_present`). If SHADER_PRESENT includes cores cut by fuses, it would enable cores that do not exist [inferred]. Compare with MTK's table (`0x130013`).
6. **The Panthor version PanVK expects**: darwin-drm answers `panthor 1.4`. Whether a newer PanVK requires a new uAPI on v11 (for example `SET_USER_MMIO_OFFSET`, features of 1.5 and later) is unconfirmed.
7. **Page size**: Mali and MaliMetal assume a 4 KiB kernel (lld's 4 KiB CodeDirectory) [confirmed: Mali notes:153]. This is the same premise as the current kernel, which runs with UniXNU's native-4k patches [inferred].

---

## 4. MT6897-specific circumstances (from the vendor kernel and the DT)

### 4.1 Power configuration

- The DT's `gpufreq-wrapper` has `gpueb-support = <1>` and `gpufreq-version = <2>` [confirmed: TB375FC_dtb.dts:1427-1434]. In this case the AP-side gpufreq does not operate power itself, and **only sends `CMD_POWER_CONTROL` to the GPUEB by IPI** [confirmed: gpufreq_v2.c:711-758 (the `if (g_gpueb_support)` branch), gpufreq_ipi.h:49-69 (CMD 0-18)]. kbase calls `gpufreq_power_control` in its power callback [confirmed: kbase .ko symbols].
- The steps the GPUEB performs inside can be read from the same processing when run on the AP [confirmed: gpufreq_mt6897.c:596-700].
  Buck (VSRAM → VGPU regulators) → release AOC ISO/LATCH → **MTCMOS** (MFG1 of `MFG_RPC 0x13F91070`: PWR_ON → ACK → PWR_ON_2ND → ACK_2ND → CLK_DIS=0 → ISO=0 → RST_B=1 → SRAM_PDN=0 → ACK) → clocks (the MFGPLL and MFGSCPLL MUXes) → restore the MFG registers → **PDCA** (set `MFG_ACTIVE_POWER_CON_*`; the power of the MFG2-14 shader stacks is controlled by the GPU itself) → HWDCM → ACP → timestamp → AXI → GPM.
  [confirmed: gpufreq_mt6897.c:3680-3830, 4006-4110, 1430-1470, 3439-3464, gpufreq_mt6897.h:13-37 (`GPUFREQ_PDCA_ENABLE 1`)]
- For the power domains, MFG0 is in the SPM (`0x1C001F00`), and MFG1-14 are in `mediatek,mt6897-gpusys` (`0x13f91000`). MFG2→3→4→6→7→9→…→14 form a parent-child chain [confirmed: gpufreq_reg_mt6897.h:143-163, mtk-scpsys-mt6897.c:153-268, DT:2059-2068]. The state can be read at `MFG_RPC_PWR_CON_STATUS 0x13F91200` and `SPM_XPU_PWR_STATUS 0x1C001FC0` [confirmed: gpufreq_reg_mt6897.h:156,163, gpufreq_mt6897.h:78-83].
- The DT's operating points range from 265 MHz/0.5 V to 1400 MHz/0.931 V (opp00) [confirmed: DT opp-table0]. Voltage adjustment, AVS and aging are all done inside the GPUEB.

### 4.2 The GPUEB IPI (the center of the glue we write ourselves)

- GPUEB: `0x13c00000` (0x30000), GPR `0x13c2fd1c`, mbox0's SRAM `0x13c60000` (0x2000, `mbox-size 0xa0` slots × 4 B), set `0x13c62004`, clr `0x13c62074`, send `0x13c62000`, recv `0x13c62078`, IRQ SPI 588 [confirmed: DT:8317-8336].
- The destination is pin `IPI_ID_GPUFREQ` (the 2nd entry of the send-table). The procedure has two steps: first `CMD_INIT_SHARED_MEM` tells the GPUEB the `MEM_ID_GPUFREQ` region to be shared, and then `CMD_POWER_CONTROL(on)` is sent [confirmed: gpufreq_v2.c:1831-1855, tb375fc-linux `drivers/gpu/mediatek/gpueb/gpueb_power.c:70-196`].
- **Note**: the shape of the contents of `CMD_INIT_SHARED_MEM` differs by version. The mt6897-devs 6.1 tree uses `{base, size}`, and tb375fc-linux (assuming the r44 generation) uses `{status_base, status_size, debug_base, debug_size}` [confirmed: gpufreq_ipi.h and gpueb_power.c:97-101 of both trees]. **The shape that matches the device's GPUEB FW** must be confirmed by disassembling the bundled `gpueb.ko` (`android_device_lenovo_TB375FC/prebuilts/modules/vendor_dlkm/gpueb.ko`) and the gpufreq .ko [inferred].
- mbox format: write `mtk_ipi_msg_hd` and the payload at the slot offset, and write the pin bit to the set register. Wait for a response by polling recv or clr [confirmed: tb375fc-linux `drivers/soc/mediatek/mtk-mbox.c:50-105, 259-345`]. Re-read the detailed bit layout when implementing.
- Shared memory: tb375fc-linux writes the vendor's `me_GPUEB_SHARED` as `0x7fe70000 + 0x180000` (no-map) [confirmed: tb375fc-linux `arch/arm64/boot/dts/mediatek/mt6897.dtsi:546-552`]. This is a reserved region that LK injects at run time, so it is **not in the static DT** [confirmed: docs/MT6897_HARDWARE.md:17].
- The GPUEB's FW is not something the Linux driver loads (the probe of `gpueb_init.c` only initializes the IPI and reserved memory) [confirmed]. There is a `gpueb` partition, and it is already running by the LK stage [confirmed: docs/DEVICE_BACKUP.md:34, docs/MT6897_HARDWARE.md:92]. The one that loads it is preloader or LK [inferred].

### 4.3 IOMMU

- The DT's mali node has **no** `iommus`, so the GPU uses **only the Mali's built-in MMU (AS)**. The M4U (disp 0x1e802000 and so on) is for display and multimedia [confirmed: the DT's mali node, MT6897_HARDWARE.md:80]. The vendor tree's `gpu_iommu` and `gpu_smmu` are mt6989-only and not in mt6897 [confirmed: `drivers/gpu/mediatek/gpu_iommu/gpu_iommu_mt6989.c`, `gpufreq/v2/gpu_smmu_mt6989.c`]. → **No IOMMU glue is needed.**
- However the GPUEB has `IPI_ID_GPUMPU` (GPU MPU) [confirmed: the DT's send-name-table, gpueb_gpumpu.c]. MT6897's DT `gpueb-mem-table` has no `MEM_ID_MPU` (only GPUFREQ and LOG). There is also a PMA `gmpu-table-size 0x400000`, so we regard the GMPU as being for protected memory [inferred]. It does not prevent the GPU from DMAing to ordinary DRAM [inferred]. Check by whether an MMU fault occurs in stages 2 and 3.

### 4.4 Protected memory allocator

- `protected-memory-allocator@13c2f000` (`arm,protected-memory-allocator`, GPR offset 0xd1c, id 6, gmpu-table 4 MiB, reserve 2 MiB) [confirmed: DT:8001-8010]. This is only for protected mode (DRM video and so on). Mali.cpp skips the protected sections, and so does Panthor [confirmed: Mali.cpp:461-462]. → **Not needed at first.**

### 4.5 The GPU state left by LK and our boot chain

- We have never observed it. Android's kbase powers on only when needed, so LK most likely hands over without turning MFG1 on [inferred]. **Reading `0x13000000` while MFG power is off may stall the bus** [inferred. On RK3588 the same thing happens, as written in Mali/AGENTS.md].
- Things that look safe to read: `MFG_RPC_PWR_CON_STATUS`, `SPM_XPU_PWR_STATUS`, and the GPUEB's mbox registers. All of them are believed to be in always-powered regions [inferred. The vendor code reads these even while the GPU power is off: gpufreq_mt6897.c:3785-3794].
- The premise is that our XNU and loader do **not overwrite** the GPUEB's reserved memory (around 0x7fe70000) or the protected regions. Whether these are excluded in the memory map we currently pass to DarwinBoot is unconfirmed.

### 4.6 The minimum glue needed until GPU_ID is read (the first diagnostic)

1. Map `0x13F91000` (MFG_RPC), `0x1C001000` (SPM), and `0x13C60000-0x13C63000` (GPUEB mbox) with `ml_io_map`.
2. Read and print the power state of MFG0 and MFG1.
3. If the state is off, send `CMD_INIT_SHARED_MEM` (the reserved region) to `IPI_ID_GPUFREQ` over mbox, followed by `CMD_POWER_CONTROL(1)`. Put a time limit on each step, and on failure return without doing anything.
4. Re-read the state, and only when MFG1 is on, read GPU_ID, SHADER_PRESENT, MMU_FEATURES, AS_PRESENT, CSF_ID, COHERENCY_FEATURES and L2/STACK_PRESENT at `0x13000000`.
   The scale is about 150-250 lines [inferred]. The content only replaces Mali.cpp's `powerDomainOn` and `setClocks`.

---

## 5. Reuse plan

### 5.1 What to use as is or port

| Source | How to use |
|---|---|
| `Mali/Mali.cpp` (HEAD `7167b67`) | **Use as is, separating only the SoC-dependent parts.** Replace `powerDomainOn`, `setClocks`, `dumpNoc`, and `kPmuPhys/kCruPhys/kGpuPhys` with `#if` or hook functions (`mali_soc_power_on()`, `mali_soc_gpu_phys()`). The message "not a G610" in `identify()` is harmless and may stay. The GPU core part (FW, MMU, CSG, user client, accelerator) is **not changed** |
| `Mali/mali_uapi.h` | As is (the contract with darwin-drm) |
| `Mali/tools/gen-fw-inc.py` | Replace the SHA in `EXPECTED` with the G615's FW, or make it only a warning |
| `MaliMetal/darwin-drm`, `metal-plugin`, `usertest`, `mesa-build` | Use as is |
| `MaliMetal/mesa-patches` 0001-0012 | **Re-apply to Mesa 26.3.1** (a port, not self-written). Whether adjustments for v11 are needed is decided after re-applying |
| metal2vulkan `720ef1ce` and the 37 patches of upstream AdrenoMetal | As is (MaliMetal's `m2v-patches/apply.sh`) |
| evb10's `evb10-mmap-grant.patch`, the GPU addon part of `evb10-userland-mounts`, rk3588-common's `sctlr-uct` and `wc-batch-flush` | **Where UniXNU itself has the same mechanism (`zzy-native-gpu-addon-mount`, `zzw-native-adreno-sandbox-grant`), use UniXNU's.** Only the missing parts (the mmap permission, UCT, CIVAC for WC) are ported as MT6897 patches |
| The process-name list of `publishAccelerator` in Mali.cpp | As is (the same iPadOS 17.7.11 21H461) |

### 5.2 MT6897 glue to write ourselves (small, with reasons)

1. **`Mt6897GpuPower`** (150-250 lines): a client of the GPUEB's mbox and IPI that sends `INIT_SHARED_MEM` and `POWER_CONTROL`. Reason: the G610's PMU operations cannot be used, and on MTK the GPUEB owns power. The Linux implementation is GPL, so we only **read** it and write from the facts about registers and procedure (the same policy Ken-u took in Mali.cpp).
2. **Reserved memory**: receive the physical address of `MEM_ID_GPUFREQ` from the DT that LK injected or from our loader's ADT. Exclude that region so XNU does not use it. Reason: it is a region shared with the GPUEB, and overwriting it would break the GPUEB.
3. **Swapping the FW**: pinning equivalent to `proprietary-files.txt` (290816 B, `4e410306…`), and generating the `.inc` at build time. No code to write.
4. **SoC constants**: the GPU physical address `0x13000000`, the window size (`0x200000` at first, `0x480000` if needed), and the upper bound of the core mask `0x130013`.
5. (Later) DVFS just sends the OPP with `CMD_COMMIT`. Interrupts are SPI 584-588.

We will **not build** a DVFS governor, M4U or protected memory.

### 5.3 Integration into the UniXNU build

- **Kernel**: make `libMali.a` and `libMt6897GpuPower.a` with the equivalent of `scripts/build-*-drivers.py Mali` and put them in `CONFIG_XNU_EXTRA_LD_ARCHIVES` (the same procedure as `archives` in evb10's `board.toml`). `mali_start()` is called from the existing display probe or a post-boot probe, conditional on boot-arg `mali=N`.
- **XNU patches**: check whether UniXNU's `zzw-native-adreno-sandbox-grant`, `zzwb-…-set-properties` and `zzy-native-gpu-addon-mount` are in our series (they exist in WSL's `patches/xnu` [confirmed]. Whether they are in the series is unconfirmed). Missing: UCT (Mesa's `mrs ctr_el0`), permission of `PROT_EXEC` for the addon on the Data volume, and CIVAC for pages made WC.
- **User space**: make `NativeMaliMetal.bundle` (with the PanVK dylib bundled) into a GPU addon and pass it in the payload, and union-mount it with bindfs from the Data volume's `/private/var/ngpu/addons` onto `/System/Library/Extensions`. **The SystemOS cryptex and the root volume are not changed.**
- **Trust cache**: make, with `make-owner-trust-bundle.py`, a bundle that puts the cdhashes of the plugin and `libvulkan_panfrost.dylib` (and the stage-3 test program) into the owner module. Pin that bundle's SHA-256 as the 2nd entry of `trust_cache_sha256`. The current 1st entry (`7416ca4f…`, the 2 modules of 21H461) is **not changed by even one byte**. The cdhash changes at every build, so the procedure is redone at every rebuild.
- **boot-arg**: `mali=N`, `mali-metal=1`, `sheng-gpu-addon=1` (or something with the same role), `mali-pool=` (start small at 64-128 MiB).

### 5.4 Device tests per stage (each stage ends by itself and returns to Android)

Premise: as in the memory rule "follow the record", every run **ends by itself** with the WDT `0x2200007D` method or the existing automatic return. GPU stages are payload changes, not boot-chain changes, so they can be iterated quickly. However, **the glue code review is done before stage 1** (because the bus may stall).

| # | boot-arg | Pass condition | Main risks and how to stop |
|---|---|---|---|
| 1 | `mali=1` (with G615 glue) | MFG state → IPI ack → MFG1 on → GPU_ID shows arch 11/product 3, SHADER_PRESENT and AS_PRESENT are displayed, and soft reset and L2 power-up succeed | Do not read the GPU while MFG is off. Abort if the IPI times out. Run the whole thing under a 30-second time limit, then reboot |
| 2 | `mali=2` | Map FW sections → MCU starts → the CSF interface version, group count and stream count are displayed, and the ping ACK returns | Print AS0 faults. If the handling of the FW shared region differs, it shows at this stage |
| 3 | `mali=3`, `4`, `6` | Writing the command stream (m2), a hand-built shader (m2b), and groups and queues (m3) all succeed | If Valhall v11's instruction encoding differs from v10, only m2b fails [inferred]. In that case skip it and go on to the Mesa tests |
| 4 | `mali=8` and the owner's test program (`vk_test`, PanVK 26.3) | `vkCreateDevice` succeeds and all compute results match. After that, the Metal plugin can create a device (`mali-metal=1`, `MTLCreateSystemDefaultDevice` succeeds) | PanVK's model detection and the uAPI version. launchd is not started here |
| 5 | Full configuration | backboardd connects to `NativeMaliMetal`, and SpringBoard's compositing is done on the GPU (switching from GopFramebuffer's CPU path) | Display hand-off (whether Mali's GOP hand-off and `mali_fence_*` fit GopFramebuffer) |

---

## 6. Risks and unknowns

1. **No track record on the G615 (v11)**: Mali.cpp has only run on the G610. Mesa's v11 is in a "hopefully they work" state upstream [confirmed]. tb375fc-linux's panthor + G615 is also WIP [confirmed: README-tb375fc.md:92]. No public example of drawing through CSF on the G615 was found.
2. Whether **the shape of the GPUEB IPI** matches the device's FW (the difference in the version of the `INIT_SHARED_MEM` structure). If it does not match, power does not come on. It must be confirmed by disassembling gpueb.ko and gpufreq.ko.
3. **Reserved memory**: if XNU overwrites the GPUEB's shared region and FW region, the GPU and DVFS may misbehave even after returning to Android.
4. **Reading the GPU while MFG is off stalls the bus.** The premise is that it can be recovered by a WDT reset.
5. **Re-applying to Mesa 26.3**: of the 12 patches, those touching PanVK internals (0004, 0008, 0011, 0012) may conflict. The combination of versions of metal2vulkan and NativeMetal may also change when Mesa is raised.
6. **A newer version of the CSF interface**: the Global IF and CSG have more fields, and Mali.cpp's structures may be insufficient (check by comparing with Panthor).
7. **Coherency**: running with NONE on an ACE-Lite SoC should be correct although slower [inferred]. Conversely, enabling ACE-Lite would be out of step with MaliMetal's assumptions (WC, `dsb sy`).
8. **Memory consumption**: Mali's BO pool is 512 MiB by default. In the memory window we give XNU, userland may run short.
9. **License**: metal2vulkan's license is "Other" on GitHub and unconfirmed. The vendor and Linux GPUEB/gpufreq/mbox are GPL, so their code cannot be brought in (only facts are used).
10. **Handling of upstream**: issue #127 is not yet approved, so the placement and API of Mali and MaliMetal may change. Pin Ken-u's repositories by commit, and record the origin in `DRIVER_PROVENANCE.md`.
11. **Heat and voltage**: the GPUEB holds DVFS, so after power-on the frequency is the GPUEB's boot-time OPP [confirmed: the comment at tb375fc-linux gpueb_power.c:185-189]. It is fixed as long as DVFS is not sent from the AP.

## 7. What was referenced (local)

- `third_party/gpu-compare/{Mali,MaliMetal,UniXNU-rk3588-common,UniXNU-evb10}` (commits in §1)
- `third_party/mt6897/decoded/TB375FC_dtb.dts` (lines 1427-1434, 2059-2068, 8001-8027, 8292-8350)
- `third_party/ufs-compare/mtk-vendor` (`12b6f0bb`, a sparse clone without blobs. Taken out with `git show` because we only read): `drivers/gpu/mediatek/gpufreq/v2/{gpufreq_v2.c,gpufreq_mt6897.c,include/gpufreq_mt6897.h,include/gpufreq_reg_mt6897.h,include/gpufreq_ipi.h,include/gpufreq_common.h}`, `drivers/gpu/mediatek/gpueb/{gpueb_init.c,gpueb_ipi.c,gpueb_gpumpu.c,gpueb_reserved_mem.c}`, `drivers/soc/mediatek/mtk-scpsys-mt6897.c`, kbase r32p1's `mali_kbase_gpu_coherency.h` and `mali_kbase_gpu_id.h`
- `third_party/ufs-compare/tb375fc-linux` (`a887fcc34`): `drivers/gpu/mediatek/gpueb/gpueb_power.c`, `drivers/gpu/drm/panthor/{panthor_device.c:256-271,panthor_fw.c:1131-1145,panthor_hw.c:146,panthor_gpu.c:60-63}`, `drivers/soc/mediatek/mtk-mbox.c`, `arch/arm64/boot/dts/mediatek/mt6897.dtsi:467-555`
- `third_party/lenovo/android_device_lenovo_TB375FC/prebuilts/modules/vendor_dlkm/{mali_kbase_mt6897_r44.ko,gpueb.ko}` (only strings were viewed), and `vendor/firmware/mali_csffw.bin` of the OrangeFox tree (only the header was viewed)
- UniXNU (WSL `/root/stage2/UniXNU`): `patches/xnu/zz{w,wb,y}-*`, `scripts/make-gpu-addon.py`, `make-owner-trust-bundle.py`
- Mesa: via the gitlab API `src/panfrost/model/pan_model.c` (main), `src/panfrost/vulkan/meson.build`, commit `73210bf69dfa` (tag mesa-26.3.0 and later)
