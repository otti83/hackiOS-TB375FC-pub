# Agent D: GPU, display and the Metal layer. HakiOS (MT6768 / Mali-G52 JM) to Lenovo Xiaoxin Pad Pro 12.7 2025 (MT6897 / Mali-G615 MC6 CSF)

Research only. Nothing was built, flashed or run on a device. Repository scripts were not run.
I wrote two small scratch parsers of my own (an FDT dumper and a string grep) and used them on the Lenovo prebuilt DTB, DTBO and `.ko` files.
Tags used below:
- **CONFIRMED**: read directly in source, a binary or an upstream file. The citation is given.
- **INFERRED**: my reasoning or an estimate. Not verified on hardware.

Abbreviations:
- `MTKH` = `third_party/hakios/xnu-kernel-mtk-helio`
- `M33` = `third_party/hakios/Hackios-mt6833-port`
- `HXK` = `third_party/hakios/hakios-xnu-kernel`
- `LEN` = `third_party/lenovo/android_device_lenovo_TB375FC`

---

## 0. Executive summary

1. **First boot needs no GPU.**
   - HakiOS already draws everything with CoreAnimation's own software renderer whenever the image has no GL or the kernel started no GPU. `MTKH/userland/src/inject.c:199` says "no accelerated renderer; the software one will draw", and the same file at :1809-1853 covers the case without `mali=1`/`gpu=1`.
   - The kernel then copies or scales the IOSurfaces into LK's framebuffer (`MiniIOMobileFramebuffer.cpp:1-11`).
   - So the tablet's first boot needs only these:
     - a linear framebuffer left scanning by LK;
     - the correct width, height and pitch;
     - a few loader fixes (section 6).
2. **The MT6768 GPU stack is a JM ("Job Manager") stack from top to bottom of the kernel/uAPI layer.**
   - The kernel driver (`mtk_mali.c` + `HakiosMali.cpp`) pokes JS slot registers and emulates the Linux **panfrost** DRM uAPI over an IOKit user client.
   - Userland is Mesa **25.0.7** Gallium panfrost inside **OSMesa**, behind a hand-written `EAGLContext` (`eagl.c`).
   - Metal is HakiOS's own `MTLDevice` (`hakiosmetal.m` + `src/metal/*`). It compiles AIR to NIR through its own front end (`tools/mesa/air`, about 27.5k lines of C) and drives the GPU through Gallium.
   - Only the layers below Gallium are JM-specific.
3. **The Mali-G615 MC6 is Valhall arch v11, a CSF GPU. CONFIRMED.**
   - Panthor `get_gpu_model_name()` maps arch 11, product 2 to "Mali-G715" if it has 7 or more cores, otherwise "Mali-G615"; 11.3 is also "Mali-G615".
   - The vendor kbase blob for this tablet is the CSF build `mali-r44p1` (`mali_avalon`) and requests `mali_csffw.bin`.
   - It contains both `TTIx_*` (v11) and `TODx_*` (v10) counter tables.
4. **Upstream support exists, but at a Mesa version HakiOS cannot simply bump to.**
   - Mainline **panthor** supports v11, and **linux-firmware ships `arm/mali/arch11.8/mali_csffw.bin`** ("Redistributable").
   - Mesa lists **G615/G715 (v11)** as supported (GL ES 3.1, Vulkan 1.4).
   - v11 bring-up landed across **Mesa 25.1 and 25.2**, and **Mesa 25.1 removed OSMesa**. HakiOS is pinned to 25.0.7 *because* it uses OSMesa.
5. **Panthor is dual-licensed "GPL-2.0 or MIT". CONFIRMED in the SPDX headers.**
   - `panthor_fw.c`, `panthor_sched.c` and `panthor_mmu.c` carry it; `panthor_drm.h` is MIT.
   - HakiOS's non-Apple-derived files are MIT (`MTKH/NOTICE.md`).
   - So porting panthor's design and *code* into the HakiOS kernel overlay is legally feasible under the MIT option, with attribution. I am not a lawyer; this is my reading of the headers.
6. **MT6897 GPU power is not the MT6768 SPM sequence.**
   - It goes through **GPUEB**: a GPU microcontroller with its own firmware, a mailbox at `0x13c62000`, and `MFG_RPC` at `0x13f90000`.
   - The vendor `gpueb.ko` never requests firmware, so GPUEB firmware is loaded before the kernel (INFERRED: by the bootloader chain).
   - A bare-metal XNU driver must speak GPUEB's IPI protocol, or replicate the vendor "bring-up" path through MFG_RPC.
7. **The display is dual-DSI, *video mode*, with DSC enabled on the second wrapper.**
   - Panel: Novatek NT36532 TDDI ("boe/tianma wqxga2944"), native landscape 2944x1840, up to 144 Hz.
   - Video mode is good news: the panel scans continuously and needs no frame-update trigger.
   - But the current loader rejects any pitch above 4096 bytes (`mtkloader.c:419`), knows only one OVL, and has no rotation. These need fixing.
8. **The MT6833 "Mali-G57 works" claim is not substantiated.**
   - Its Mali driver uses register offsets that do not match the Mali register map.
   - Its only boot log is QEMU (`platform qemu-virt`) and shows `MiniIOMobileFramebuffer: no usable boot framebuffer`.
   - It is not a usable reference.

---

## 1. How HakiOS drives the Mali-G52 today (MT6768)

### 1.1 Kernel side

| Piece | Where | What it does | Status |
|---|---|---|---|
| Loader GPU probe | `MTKH/loader/mtkmali.h` (whole file, 262 lines) | Wakes the GPU from the loader and reads `GPU_ID`. Order: topckgen `mfg_sel` mux to SYSPLL_D3 364 MHz (:68-73); 4 SPM power domains MFG_ASYNC/MFG/MFG_CORE0/1 with SRAM ack (:52-57, `mali_domain_on` :182-206); release of infracfg bus protection (:232-237); BG3D clock gate (:75-79). Sources named in the header: MTK 4.14 `clk-mt6768-pg.c`, `mtk_gpufreq_core.c`, and `panfrost_regs.h` (:20-23). | CONFIRMED |
| `mtk_mali.c` (1150 lines) | `MTKH/kernel/overlay/bsd/dev/mtk_mali.c` | `mali_up()` (:513-581) repeats the power sequence and soft-resets the GPU. It powers L2, tiler and shaders through `*_PWRON`, then runs a WRITE_VALUE job, first in identity mode and then through its own page tables (`first_jobs` :488). | CONFIRMED |
| MMU / AS | same file, :387-424 and :638-660 | One address space (**AS0**) shared by everyone. Ordinary AArch64 stage-1 tables with 4K pages and 35-bit VA (`MMU_FEATURES 0x2823`). TRANSCFG mode 6, MEMATTR `0x88888888`. `mali_fastmap` makes the table walks uncached so new mappings need no AS UPDATE (:417-424). | CONFIRMED |
| Job submission | `mtk_mali_submit` :904-955; queue worker :964-1090 | JM: writes `JS_HEAD_NEXT`, `JS_AFFINITY_NEXT`, `JS_CONFIG_NEXT`, `JS_COMMAND_NEXT=1`. Fragment jobs go to slot 0 (`JS0 0x1800`) and the rest to slot 1 (`JS1 0x1880`, :324). Completion is found by **polling** `JOB_INT_RAWSTAT` (`wait_job` :610-635); no interrupts are used. On a fault the GPU is soft-reset and re-powered. | CONFIRMED |
| Clocks / boot-args | `docs/drivers.md` (MediaTek table) | `mali=1` enables the driver. `mali_mhz=N` sets the GPU clock, through `mtk_keys.c`. Board feature `gpu-mali-g52`. | CONFIRMED |
| `HakiosMali.cpp` (654 lines) | `MTKH/kernel/overlay/iokit/Kernel/HakiosMali.cpp` | IOKit service whose user client speaks the **Linux panfrost DRM uAPI**: the selector is the ioctl number (:54-72): `SUBMIT 0x40`, `WAIT_BO 0x41`, `CREATE_BO 0x42`, `MMAP_BO 0x43`, `GET_PARAM 0x44`, `GET_BO_OFFSET 0x45`, `MADVISE 0x48`, `GEM_CLOSE 0x09`. It adds private calls `0x7c-0x7f`: surface seq, wait, IOSurface-as-BO, show. Header :11-17 lists what is missing: no overlapping jobs, no per-process AS, no IRQs, no cross-process BOs. | CONFIRMED |
| Metal discovery hook | `MiniIOMobileFramebuffer.cpp:1939-2060` | `IOAcceleratorES` service. Its `MetalPluginName`/`MetalPluginClassName` properties are settable only with `metal=1`. | CONFIRMED |

### 1.2 Userland side

| Layer | Where | Notes |
|---|---|---|
| libdrm stand-in | `MTKH/tools/mesa/hakios-drm/hakios_drm.c` (767 lines) | DRM ioctls become `IOConnectCallStructMethod`. It speaks to `HakiosGPU` (Adreno) or `HakiosMali` (`MTK_MALI_SERVICE`, :26). Syncobjs are faked as job sequence numbers (:33-40). |
| Mesa | `MTKH/tools/mk-mesa.sh` | Mesa **25.0.7**, built with `-Dosmesa=true -Dllvm=disabled -Dgallium-drivers=softpipe,panfrost` for the MT6768 (:6, :73-92). Built for size (`-Doptimization=s`, :78). Patches: `panfrost-darwin.patch` (kmod, pan_bo, pan_job, pan_screen, osmesa target), `panfrost-hakios-perf.patch` (pan_cmdstream, pan_job, pan_resource, bifrost_compile), `air-panfrost.patch`, `panfrost-osmesa-air.patch`, `osmesa-es-profile.patch`. |
| GL ES for CoreAnimation | `MTKH/userland/src/eagl.c` + `gl_osmesa.c` | Replaces `EAGLContext` methods. CoreAnimation's GLES renderer draws through OSMesa contexts into memory that aliases the IOSurfaces. |
| Metal | `MTKH/userland/src/hakiosmetal.m` (5938 lines) + `userland/src/metal/*.cpp` (about 5.8k lines) + `tools/mesa/air/*` (about 27.5k lines) | **Their own Metal implementation.** It does not use MoltenVK and does not come from Mesa upstream. `_MTLDevice` subclass with `MTLDeviceSPI` added at runtime (header :1-30). AIR bitcode goes through `air2nir`/`air_to_nir` in Mesa's process and then through Gallium (`air_metal.c` makes 152 `pipe_` references). The contract is `air_metal.h` ("AIR in, a pipeline out"; it deliberately does not mention NIR/Gallium). `docs/metal.md` is the long design study; it is written for the Adreno port and its conclusions carried over. |
| Real-world status on G52 | `HXK` branch `origin/mtk:docs/metal-x6826b-plan.md` | "The Mali draws CoreAnimation fast enough (92–96% of frames within 18 ms opening apps) but not right". Rendering is correct only with a synchronous driver (`rwm_async=0 rwm_finish=1`). The OpenGL ES path (`camtl=0`) is clean. **So GPU + Metal works, partly, on the MT6768.** |

### 1.3 What is JM-specific (must be replaced for CSF)

| Item | JM-specific? | Why |
|---|---|---|
| `loader/mtkmali.h` power sequence | Yes, and MT6768-specific | It uses SPM domains at `0x10006000`. On MT6897 the SPM ("sleep") is at `0x1c001000` and the GPU is powered through MFG_RPC/GPUEB. |
| `mtk_mali.c` job slots, `JS_*`, `JOB_INT_*` | **Yes** | CSF has no job slots. |
| `mtk_mali.c` page tables / AS programming | Mostly reusable | Same LPAE-style format and `AS_*` block. CSF needs one AS for the MCU firmware plus one per CSG VM. |
| `HakiosMali.cpp` panfrost uAPI | **Yes** | It must become the panthor uAPI: `DEV_QUERY`, `VM_CREATE`, `VM_BIND`, `BO_CREATE`, `BO_MMAP_OFFSET`, `GROUP_CREATE/SUBMIT/DESTROY`, `TILER_HEAP_CREATE`, and real DRM syncobjs/timelines. |
| `hakios_drm.c` | Partly | The transport is reusable. The request and syncobj emulation has to be redone. |
| `panfrost-darwin.patch` (kmod, bo, job) | Yes | Gallium on v10+ uses `pan_csf.c` and the panthor kmod backend. |
| `panfrost-hakios-perf.patch` (`pan_cmdstream.c`, `pan_job.c`) | Probably (INFERRED) | It touches the JM job builder. |
| `tools/mesa/air/*`, `hakiosmetal.m`, `src/metal/*`, `eagl.c` | **No** (they sit above Gallium) | They should carry over, apart from OSMesa (section 2.4). |
| `MiniIOMobileFramebuffer`, IOSurface | No | Display-side only. |

`MTKH/tools/dsc/` is **dyld shared cache** tooling (`dsc.py:1`), not Display Stream Compression. CONFIRMED.

---

## 2. JM vs CSF; G615 specifics; upstream state

### 2.1 Identity

| Fact | Evidence | Tag |
|---|---|---|
| Mali-G615 = arch **11** (4th-gen Valhall). Panthor names 11.2 "G715" with 7 or more cores, otherwise "G615"; 11.3 is "G615". | Panthor `get_gpu_model_name()`, https://github.com/torvalds/linux/blob/master/drivers/gpu/drm/panthor/panthor_hw.c . Gx15 series: https://lkml.indiana.edu/hypermail/linux/kernel/2507.3/00783.html | CONFIRMED |
| MC6 has 6 shader cores, so this part is either 11.2 (named G615 because it has fewer than 7 cores) or 11.3. | Same | INFERRED. Read `GPU_ID` on the device to know which. |
| The vendor driver is CSF kbase **r44p1** (`mali_avalon/mali-r44p1/.../csf/*`), requests `mali_csffw.bin`, and has `TTIx_*` counter names | Strings in `LEN/prebuilts/modules/vendor_dlkm/mali_kbase_mt6897_r44.ko` | CONFIRMED |
| Firmware blob shipped on the tablet: `vendor/firmware/mali_csffw.bin` | `LEN/proprietary-files.txt:1139` | CONFIRMED |
| DT `mali@13000000`: compatible `mediatek,mali`, `arm,mali-valhall`; reg `0x13000000` size **`0x480000`** (CSF doorbell pages, versus 0x4000 on G52); IRQs JOB=SPI 0x24a, MMU=0x249, GPU=0x248, EVENT=0x24b, PWR=0x24c; `system-coherency=0`; `protected-memory-allocator`; `firmware-idle-hysteresis-time-ms=5` | `LEN/prebuilts/dtb/dtb.img` (parsed) | CONFIRMED |
| GPU OPP table: 265 MHz to 1400 MHz (65 entries) | Same DTB, `/soc/opp-table0` | CONFIRMED |

### 2.2 What CSF needs that JM did not (panthor as the reference design)

From `panthor_fw.c`, fetched from https://raw.githubusercontent.com/torvalds/linux/master/drivers/gpu/drm/panthor/panthor_fw.c . CONFIRMED.

- **Firmware load.** Path format `arm/mali/arch%d.%d/mali_csffw.bin`, with `MODULE_FIRMWARE` entries for 10.8, 10.10, 10.12, **11.8**, 12.8, 13.8, 14.8.
  - The binary header is parsed for magic and version.
  - Its entries become sections mapped at their MCU VAs inside an MCU VM.
  - The shared section sits at `0x04000000` (64 MiB).
- **MCU boot.** Power L2, enable the JOB IRQ, write `MCU_CONTROL`=auto, then wait up to 1 s for the global-interface IRQ.
- **Interfaces.**
  - Global interface: core mask; poweroff, idle and progress timers; request/ack bits toggled; global doorbell rung.
  - Per CSG (command stream group) and per CS: ring buffers, input/output pages, and doorbells (`CSF_DOORBELL(id)`).
- **Ping watchdog** (`GLB_PING`) and **tiler heap** management, including heap growth on OOM events from the firmware.
- **MMU.** The MCU's own AS plus per-group VMs. Faults are reported per AS, and the scheduler must also handle CS fatal and fault events from the firmware.

Rough sizes: upstream panthor is about 15k lines (fw, sched, mmu, gpu, heap, device, drv) (INFERRED from file sizes). A minimal single-queue XNU driver needs a subset (section 4).

### 2.3 Firmware licensing

| Fact | Source | Tag |
|---|---|---|
| linux-firmware WHENCE lists `arm/mali/arch10.8`, `10.10`, `10.12`, **`11.8`**, `12.8`, `13.8`, `14.8` `/mali_csffw.bin`, "License: Redistributable. See LICENCE.mali_csffw" | https://gitlab.com/kernel-firmware/linux-firmware/-/raw/main/WHENCE (fetched; lines around 11671-11688) | CONFIRMED |
| Exact licence wording (whether use is limited to Mali hardware, etc.) | Not fetched: kernel.org returned 403 and gitlab 404 for `LICENCE.mali_csffw` | UNVERIFIED |
| Is the tablet's vendor `mali_csffw.bin` (r44p1) interchangeable with the linux-firmware arch11.8 blob? | Both are Arm CSF firmware with the same container format. The interface versions differ and vendor protected-mode entries exist; panthor ignores those. | INFERRED, low risk to *try* the upstream blob first. HakiOS policy (`NOTICE.md`) keeps vendor blobs on the user's device in any case. |

### 2.4 Mesa state: important version trap

| Fact | Source | Tag |
|---|---|---|
| Mesa docs table: "G615, G715 \| Valhall (v11) \| GLES 3.1 \| GL 3.1 \| Vulkan 1.4 \| CL 3.0" | https://docs.mesa3d.org/drivers/panfrost.html | CONFIRMED |
| Mesa 25.1.0 release notes contain "**Remove osmesa**" and many "pan/bi … on v11+" compiler commits. It also gained "Mali G720 and G725 on Panfrost and panvk". | https://docs.mesa3d.org/relnotes/25.1.0.html | CONFIRMED |
| Mesa 25.2.0: "panfrost: Add cs_* helpers for v11 CSF instructions", "panvk: Implement v11+ path for compute dispatch/flush_tiling", "Sync panthor_drm.h" | https://docs.mesa3d.org/relnotes/25.2.0.html | CONFIRMED |
| HakiOS pins Mesa **25.0.7** and depends on **OSMesa** (`mk-mesa.sh:23,88`; `gl_osmesa.c`) | `MTKH/tools/mk-mesa.sh` | CONFIRMED |

**Consequence (INFERRED).** Running G615 needs Mesa 25.2 or later (preferably current). That also means replacing OSMesa, with one of:
- a forward-port of the removed OSMesa state tracker as a HakiOS patch (the smallest change for `eagl.c`/`gl_osmesa.c`);
- EGL with a custom surfaceless/pbuffer platform;
- calling Gallium's `st_api` directly.

All nine Mesa patches have to be rebased. panvk (Vulkan) is an option but is not needed by HakiOS's current architecture.

---

## 3. MediaTek GPU glue on MT6897: GPUEB / gpufreq

| Fact | Source | Tag |
|---|---|---|
| `/gpufreq-wrapper`: `gpufreq-version=2`, **`gpueb-support=1`**, `dual-buck=0`, `gpufreq-bringup=0` | `LEN` DTB | CONFIRMED |
| `/soc/gpueb@13c00000`: reg `gpueb_base 0x13c00000/0x30000`, `gpueb_gpr_base 0x13c2fd1c`, `gpueb_reg_base 0x13c60000`, `mbox0_base 0x13c2fd80/0x280`, `mbox0_set 0x13c62004`, `mbox0_clr 0x13c62074`, `mbox0_send 0x13c62000`, `mbox0_recv 0x13c62078`; IRQ SPI 0x24c "mbox0"; IPI channels `IPI_ID_FAST_DVFS_EVENT`, `IPI_ID_GPUFREQ`, `IPI_ID_SLEEP`, `IPI_ID_TIMER`, `IPI_ID_FHCTL`, `IPI_ID_CCF`, **`IPI_ID_GPUMPU`**, `IPI_ID_FAST_DVFS`, MET, `IPI_ID_BRISKET`; mem table `MEM_ID_GPUFREQ 0x4000`, `MEM_ID_LOG 0x180000` | `LEN` DTB | CONFIRMED |
| `/soc/gpufreq@13fbf000` register names: `mfg_top_config 0x13fbf000`, `mfg_pll 0x13fa0000`, `mfgsc_pll 0x13fa0c00`, **`mfg_rpc 0x13f90000`/0x10000**, `gpueb_mbox 0x13c62000`, `sleep 0x1c001000`, `topckgen 0x10000000`, efuse, EMI and SMI blocks, `mfg_secure 0x13fbc000`, `mfg_ips 0x13fe0000`, `sysram_mfg_history 0x118800`; supplies `vgpu`, `vsram` | `LEN` DTB | CONFIRMED |
| Vendor modules: `gpueb.ko`, `mtk_gpufreq_mt6897.ko`, `mtk_gpufreq_wrapper.ko`, `mtk_gpu_hal.ko`, `ged.ko`, `mali_kbase_mt6897_r44.ko` | `LEN/tb375fc-kernel-modules.mk:483-585,696-705` | CONFIRMED |
| `gpueb.ko` has **no firmware-request strings**. It only maps reserved memory ("Reserved phy_base…", `LOW_POWER_FOOTPRINT_GPR`) and has `gpueb_resume` | Strings | CONFIRMED (absence of a loader). INFERRED: GPUEB firmware is loaded before Linux, by the preloader/LK/tinysys chain, and is still running when HakiOS's loader takes over. |
| `mtk_gpufreq_mt6897.ko` strings: "preloader init [GPU] Freq: %d, Volt…", `__gpufreq_mfg1_rpc_control`, "[RPC] MFG_0_14_PWR_STATUS … MFG_RPC_MFG1_PWR_CON", `GPUEB_MBOX_PDCA_STA`, "skip gpufreq platform driver probe when bringup", `__gpufreq_bringup` | Strings | CONFIRMED. INFERRED: the vendor has an AP-side "bring-up" path that drives MFG power through MFG_RPC without DVFS. That is a useful fallback if the GPUEB IPI is hard. |
| Upstream analogue: MT8196 `mtk-mfg-pmdomain.c` does **not** load GPUEB firmware. Power-on enables regulators and clocks, toggles `GHPM_ON_SEQ_M` in `RPC_GHPM_CFG0_CON`, polls `RPC_PWR_CON` for `PWR_ACK_M`, waits for `GPR_LP_STATE == EB_ON_RESUME`, reads `GPR_IPI_MAGIC`, then sends IPIs `CMD_INIT_SHARED_MEM`, `CMD_POWER_CONTROL`, `CMD_FIX_TARGET_OPPIDX`, … with a magic in every message. The source says "If MFG is already on from e.g. the bootloader, skip doing the power-on sequence". | https://github.com/torvalds/linux/blob/master/drivers/pmdomain/mediatek/mtk-mfg-pmdomain.c ; series cover https://lwn.net/Articles/1040831 | CONFIRMED for MT8196 |

**Implications (INFERRED):**
1. A bare-metal XNU driver must:
   - (a) find GPUEB already alive (read its GPR state);
   - (b) power MFG either through GHPM/RPC plus a GPUEB `POWER_CONTROL`-style IPI (MT8196-like), or through the vendor bring-up MFG_RPC path;
   - (c) pin one OPP. DVFS can be ignored at first.

   The MT6897 IPI command numbering and payloads (gpufreq v2) may differ from MT8196's. The reference is MediaTek's GPL vendor source for MT6897: search `kernel_device_modules-6.1/drivers/gpu/mediatek/gpufreq/v2` and `drivers/misc/mediatek/gpueb`. I did not locate a public mt6897 copy in this session; my search only found MT8196 upstream and a 5.15 Nest tree (https://nest-open-source.googlesource.com/manifest_repos/kernel_device_modules-5.15/). **TODO for the next agent:** find the mt6897 tree.
2. **`IPI_ID_GPUMPU`.** GPUEB runs a GPU memory-protection unit. The GPU may be blocked from reaching memory outside configured ranges. This must be checked on the device before trusting any GPU page mapping.
3. Reading `GPU_ID` before MFG is powered will probably hang or bus-fault. The MT6768 probe order must not be copied.
4. A cheap first experiment: boot HakiOS's loader from Android-booted state, or check whether MFG is still on after LK's handoff, and read `GPU_ID` at `0x13000000`.

---

## 4. Effort: porting the GPU stack from JM to CSF

| Work item | Size / effort (INFERRED) | Notes |
|---|---|---|
| MT6897 MFG power through GPUEB or MFG_RPC + fixed OPP | 2–6 weeks | Depends on finding the vendor gpufreq v2 source and on GPUEB being alive after handoff. High risk (GPUMPU, secure-world registers in `mfg_secure`). |
| XNU CSF kernel core: FW parse and section mapping, MCU VM, MCU boot, global iface, 1 CSG × 1–2 CS ring buffers, doorbells, IRQs (JOB/GPU/MMU), tiler heap, fault/reset, sync objects | about 4–7k lines, **2–4 months** for one experienced person with hardware | Panthor is "GPL-2.0 or MIT" (`panthor_fw.c`/`_sched.c`/`_mmu.c` SPDX headers via https://gitlab.com/linux-kernel/linux/-/raw/master/drivers/gpu/drm/panthor/panthor_fw.c), so its logic can be ported under MIT with attribution. `panfrost_regs.h` is GPL-2.0-only, and HakiOS states it only "read, not copied" register layouts (`NOTICE.md`). |
| IOKit user client speaking **panthor uAPI** (`panthor_drm.h` is MIT) + syncobj/timeline emulation in `hakios_drm.c` | 3–6 weeks | `VM_BIND` (async) and `GROUP_SUBMIT` with sync ops are the hard parts. |
| Mesa upgrade 25.0.7 → 25.2+ plus OSMesa replacement plus rebase of 9 patches | 3–6 weeks | `panfrost-darwin.patch` must switch to the panthor kmod backend. |
| AIR front end, `hakiosmetal.m`, `src/metal` | Mostly unchanged | Recheck the v11 compiler lowering for 16-bit ops (the MT6768 plan notes 16-bit issues). |
| Correctness and sync issues already present on G52 (async path broken) | Carry-over | Separate from CSF. |

**Total: about 4–8 person-months to reach "GLES via Mesa on G615", and Metal on top of that.** This is clearly a phase-2 item; first boot should use software rendering.

---

## 5. Software rendering fallback

| Fact | Source | Tag |
|---|---|---|
| Without GL/GPU, backboardd's CoreAnimation uses **its own software renderer**. HakiOS logs "no accelerated renderer; the software one will draw" / "CoreAnimation keeps its software renderer". | `MTKH/userland/src/inject.c:199,1809-1853`; `docs/metal.md` §3 | CONFIRMED |
| Mesa is built `-Dllvm=disabled`, so there is no llvmpipe. `gl=1` without a GPU falls back to **softpipe**, which is "slow" (`inject.c:1815`) and aborts on 16-bit ops in CA shaders (metal plan, run 223). | `mk-mesa.sh:85-92` | CONFIRMED |
| The kernel composites: a swap copies or scales the layer surfaces into LK's framebuffer, with a timer "vsync" (`MiniIOMobileFramebuffer.cpp:1-11`). Scaling one frame takes about **9 ms on one core** on MT6768 (:776). It is split over `fb_threads` (default 3, :217-221). Bilinear by default (`fb_filter`). Optional `fb_flip` double buffer (:475-532). | Source | CONFIRMED |
| The UI is rendered at the **reference phone size 1125×2436** (iPhone10,3) and scaled to the panel (:123-135). `fbscale=2` renders 750×1624. | Source | CONFIRMED |

**Performance estimate for 2944×1840 (INFERRED):**
- Output is 5.42 Mpx, versus 1.18 Mpx on MT6768 (720×1640): **4.6× the pixels**.
- The A715 at 3.2–3.35 GHz is roughly 2.5–3.5× an MT6768 A75 at LK clocks per core. Without a CPU-DVFS driver the cores stay at whatever LK left; that is another agent's area.
- Estimated scale cost: about 41 ms on one MT6768 core, which is roughly **12–17 ms on one A715**, or about **4–6 ms over 3–4 big cores**.
- The panel is landscape and the iOS UI portrait. The scaler would need a **90° rotation**, which it does not implement today. A transposed write costs maybe 1.5–2× more because of cache misses.
- Memory traffic is about 33 MB per frame (11 MB read + 22 MB write). At 60 fps that is about 2 GB/s, which LPDDR5 handles easily.
- CoreAnimation's software rendering of the 1125×2436 UI is the larger cost.
- **Expected result: usable but sluggish, around 15–30 fps for animations, with static UI fine. Good enough for first boot.**
- An iPad system identity would render at around 2048×2732 or more, which roughly doubles the CA cost. That should be coordinated with the system-image agent.

---

## 6. Display

### 6.1 Panel and pipeline facts (MT6897 tablet)

| Fact | Source | Tag |
|---|---|---|
| Panels: `boe,nt36532,dsi,vdo` / `tianma,nt36532,dsi,vdo` / `tianma,paper,nt36532,dsi,vdo`. Module descriptions "boe wqxga2944 Panel Driver" / "tianma wqxga2944". Modes include 30/60/120/144 (`mode_switch_to_144`). | `LEN` dtbo fragment@18; `panel-nt36532-dsi-vdo-*.ko` strings; `LEN/tb375fc-kernel-modules.mk:176-178` | CONFIRMED |
| **Video mode** ("vdo" in compatible and module name). No TE-triggered frame transfers are needed; the panel scans OVL output continuously, as on the MT6768 (`mtkloader.c:19`). There is still a TE pin (`lcm-dsi-te`, `mode_te_te`). | Same | CONFIRMED (vdo). INFERRED: same behaviour as MT6768. |
| **Dual DSI.** `dsi0@1400d000` is master with panel ports; `dsi1@1420d000` is enabled by DTBO fragment@19 with `mediatek,dual-dsi-slave`. `display-dual-swap` is in the panel driver. | Base DTB (dsi1 `status="disabled"` before the overlay) + DTBO fixups `dsi0`→fragment@18, `dsi1`→fragment@19 | CONFIRMED |
| **DSC.** `disp-dsc-wrap0@1400c000` is enabled in the base DTB. `disp_dsc_wrap1@1420c000` is disabled in the base and **enabled** by DTBO fragment@16 (`status="okay"`). | DTB/DTBO | CONFIRMED that both wrappers are enabled. INFERRED: DSC is active on the link (per-half 1472×1840@144×24bpp ≈ 9.4 Gbit/s is too much for uncompressed D-PHY). DSC is transparent to the framebuffer in memory. |
| Display blocks: `disp-ovl0..3@14402000-14405000` (pipe 0), `disp1-ovl0..3@14602000-14605000` (pipe 1), `mtkfb`, `dispsys_config` with `is-tablet` and `idlemgr-by-wb`. | DTB/DTBO | CONFIRMED |
| Native orientation is **landscape 2944×1840**. TWRP/OrangeFox recovery rotates the UI 270°. | `TB375FC_OrangeFox_device_tree/fox_tb375fc.mk:24-43`; `LEN/rootdir/etc/init.recovery.mt8792.rc:15-30`; `LEN/device.mk:369-374` | CONFIRMED (per the tree authors' notes) |
| The LK→kernel framebuffer handoff uses `/chosen` property **`atag,videolfb`** (fb_base, vram, fps, lcm name). The static DTB has no framebuffer reserved-memory; LK adds it at runtime. | `mediatek-drm.ko` strings ("[DT][videolfb] fb_base = 0x%lx", "atag,videolfb", "atag,boot") | CONFIRMED (the string). INFERRED: LK2 on MT6897 still adds the property. Read `/proc/device-tree/chosen` under rooted Android to confirm. |
| Backlight: `disp_pwm0`, `max-brightness 0xfff`; plus I2C backlight ICs `sgm37604a.ko` + `sgm37604a_second.ko` (two, one per half). LK leaves it on. | DTBO fragment@9; modules list | CONFIRMED (nodes). INFERRED: still on at handoff. |
| SPM base differs from MT6768: `sleep 0x1c001000` | gpufreq reg-names | CONFIRMED |

### 6.2 What HakiOS does on MT6768

| Step | Where | Tag |
|---|---|---|
| The board file `[display]` gives `fb_base`, `fb_size`, `fb_pitch`, `width`, `height` (read from Android's reserved memory / fbdiag) | `MTKH/devices/_template/board.toml:46-51` | CONFIRMED |
| The loader reads OVL0 layer 0 address and pitch (`OVL_L0_ADDR 0xf40`, `OVL_L0_PITCH 0x044`) and checks them against the board values | `mtkloader.c:408-424`, `loader/mtkdbg.h:40-53` | CONFIRMED |
| The loader clears the OVL0 L0 per-pixel alpha (`L0_CON` bit 8) and turns off LK's "Orange State" overlay layer through `OVL_SRC_CON` | `mtkloader.c:426-450` | CONFIRMED |
| `boot_args.video` = {base, pitch, width, height, depth 32} | `mtkloader.c:2393-2400` | CONFIRMED |
| Kernel: `MiniIOMobileFramebuffer` copies or scales into the framebuffer. `fb_flip=1` (feature `display-ovl-flip`) rewrites OVL0 `L0_ADDR` to flip between two pictures inside LK's reserved framebuffer region only | `MiniIOMobileFramebuffer.cpp:475-532` | CONFIRMED |
| No DSI, PLL, panel or backlight register is touched anywhere | grep of `MTKH` | CONFIRMED |

### 6.3 What has to change for the tablet

All INFERRED unless noted.

1. **Pitch check.** `mtkloader.c:419` requires `pitch <= 4096`. 2944×4 = 11776 bytes, or 7360 if LK stores the buffer as 1840-wide portrait. The loader would fall back to the board value. Raise the limit.
2. **Two OVL pipes.**
   - In dual-DSI, MTK splits the frame into left and right halves: `disp_ovl*` feeds DSI0 and `disp1_ovl*` feeds DSI1.
   - Each pipe's L0 reads the same buffer at a different source offset/ROI. Which layer LK uses on MT6897 must be read from the registers (fbdiag).
   - For the copy/scale path nothing changes: write into the scanned buffer.
   - For `fb_flip`, both pipes' `L0_ADDR` must be updated together, ideally under the display mutex or at vblank. Otherwise the halves tear against each other.
   - The alpha/overlay fixes must also be applied to both pipes. LK's orange-state warning layer is likely duplicated too.
3. **OVL register layout.** MT6897 OVL (`mediatek,mt6897-disp-ovl`) probably keeps `L0_ADDR` at 0xf40 (the mediatek-drm convention). Verify against `mediatek-drm.ko`/vendor source or by reading the registers.
4. **IOMMU (M4U/SMMU).** The display larbs probably read through MTK's IOMMU with LK-programmed mappings or bypass. Flipping to addresses *outside* LK's reserved framebuffer could fault. Keep flips inside the `atag,videolfb` region, as `flipStart` already does.
5. **Orientation.** The landscape panel against the portrait iPhone UI needs rotation in the scaler, or a landscape-capable system identity. `drawRows` has no rotation today (`MiniIOMobileFramebuffer.cpp:776-860`).
6. **No command-mode trigger is needed** because the panel is video mode. Two risks: the idle manager (`idlemgr-by-wb`) and ESD logic are kernel-driver features and will not run under XNU, which is fine. But if LK's handoff leaves the display in a low-power "idle" state, check that scanout continues after LK exits. HakiOS already relies on this on MT6768.
7. **Refresh rate.** Keep LK's mode (probably 60 Hz at boot). `fb_hz` only changes the software beat (:214).
8. **DSC needs no software action** as long as LK configured it; the framebuffer stays uncompressed linear. Reprogramming modes would need DSC PPS handling, which is out of scope.

### 6.4 Touch

| Fact | Source | Tag |
|---|---|---|
| Touch is the Novatek **NT36532 TDDI** (same chip as the display driver) on **SPI2**, `novatek,NVT-ts-spi`, 9.6 MHz, reset GPIO 60, IRQ GPIO 9, pen support (`novatek,pen-support`, `stylus-resol-double`). Firmware `novatek_ts_fw_boe.bin` / `novatek_ts_fw_tm.bin` and MP files. | DTBO fragment@43; `LEN/proprietary-files.txt:1154-1157`; `nt36532.ko` | CONFIRMED |
| Raw coordinates are portrait: X max 18400 on the short edge, Y max 29440 on the long edge. | `init.recovery.mt8792.rc:22-27` | CONFIRMED (tree authors' note) |
| HakiOS precedent: `mtk_tcm.c` drives a TDDI TouchComm (TD4160) over bit-banged SPI2. The loader uploads the touch firmware before XNU (`tcm.h`, `mtkspi.h`; `docs/drivers.md`). Events go to `/dev/hakios-touch` (`hakios_input.c`). | `MTKH/docs/drivers.md` | CONFIRMED |

**Approach (INFERRED).** Write an `mtk_nt36532.c` modelled on `mtk_tcm.c`:
- (a) upload the flashless firmware from the loader or the kernel, because Novatek SPI TDDIs normally need a host firmware download after panel init and LK probably does not do it;
- (b) poll or take the GPIO-9 interrupt and read the event buffer over SPI2;
- (c) map the portrait raw coordinates into the rotated UI space.

Pen events are optional.

---

## 7. MT6833 (Dimensity 700, Mali-G57) port: does its GPU work?

**No evidence that it does. It looks fabricated or aspirational.**
- `M33/mtk/mt6833/drivers/gpu/hakios.mt6833_mali.c` (226 lines):
  - Its register offsets do not match the Mali map: JS slot 0 head at `0x1080` (real: `0x1800`), `L2_PWRON_LO 0x40` (real: `0x1a0`), `SHADER_PWRON_LO 0x110` (real: `0x180`).
  - "Power on" is a single OR of bit 0 into SPM+0x300 plus a clear of topckgen+0x80 bit 16.
  - There is no MMU/AS setup, no reset, and no wait.
  - It sets `gpu_is_ready = true` unconditionally (lines ~160-226).
- The only boot log, `M33/devices/light/boot.log`, is QEMU (`platform qemu-virt`, UEFI). It shows `MiniIOMobileFramebuffer: no usable boot framebuffer (0x0, depth 0)` (:407) and panics with "initproc failed to start" (:447).
- `devices/light/plan.md` and `roadmap.md` claim "COMPLETE" for fb_flip and GPU. Nothing supports those claims.
- Mali-G57 is a **JM** GPU (Valhall v9), so even a working version would not help with CSF.

`HXK` (main/common): the Metal component (`components/metal/plugin`) is **Adreno-only**. It generates its own PM4 command streams, with no Mesa (`components/metal/plugin/README.md`). Its branch `origin/mtk` holds the original MT6768 Mali material (`mtkloader/mtkmali.h`, `docs/metal-x6826b-plan.md`). There is no panthor/CSF code in any branch (git grep).

---

## 8. Recommended first-boot plan for display and GPU (INFERRED)

1. **GPU off.** Run with no `mali=1`, no `GL=1` image, no `metal=1`. Use the CoreAnimation software renderer and kernel scaling.
2. **Read the display from rooted Android, then from fbdiag:**
   - `/proc/device-tree/chosen/atag,videolfb*` (fb_base, vram, lcm name);
   - `/proc/iomem` (framebuffer reserved region);
   - `disp_ovl0`/`disp1_ovl0` `L0_ADDR`, `L0_PITCH`, `L0_SRC_SIZE`/offset and `SRC_CON`;
   - the pixel format.
3. **Loader patch.** Lift the 4096 pitch limit, handle the alpha/overlay layers on both pipes, and use landscape width and height in `boot_args`.
4. **Kernel framebuffer.** Add a rotation option to the scaler (portrait UI onto the landscape panel) and a dual-pipe-aware `fb_flip` (later).
5. **Touch.** NT36532 SPI driver plus a firmware upload in the loader.
6. **Later, the GPU:**
   - GPUEB/MFG_RPC power probe in the loader (`-DGPU_PROBE`), reading `GPU_ID`;
   - then an XNU CSF core based on panthor (MIT option);
   - panthor-uAPI user client;
   - Mesa 25.2+ with an OSMesa replacement;
   - finally reconnect the existing AIR/Metal layer.

## 9. Open questions / TODO for the next agents
- Find MediaTek's GPL mt6897 `gpufreq/v2` and `gpueb` sources for the IPI command IDs and the GHPM/MFG_RPC sequence.
- Is MFG left powered at LK handoff? Is GPUEB alive? (GPR `LP_STATE`)
- Does GPUMPU restrict GPU access to DRAM ranges, and who configures it (GPUEB or TF-A)?
- Does LK on MT6897 leave both pipes scanning one 2944×1840 linear BGRA8888 buffer? What is its pitch and stride alignment?
- Exact text of `LICENCE.mali_csffw`.
- Is the vendor r44p1 firmware compatible with panthor? (Try the linux-firmware arch11.8 blob first.)

## 10. Web sources
- Panthor GPU names: https://github.com/torvalds/linux/blob/master/drivers/gpu/drm/panthor/panthor_hw.c
- Panthor FW and boot: https://raw.githubusercontent.com/torvalds/linux/master/drivers/gpu/drm/panthor/panthor_fw.c
- Panthor licence headers: https://gitlab.com/linux-kernel/linux/-/raw/master/drivers/gpu/drm/panthor/panthor_fw.c (also `_sched.c`, `_mmu.c`, `include/uapi/drm/panthor_drm.h`)
- Gx15 panthor series: https://lkml.indiana.edu/hypermail/linux/kernel/2507.3/00783.html , https://lists.freedesktop.org/archives/dri-devel/2025-March/497027.html
- linux-firmware WHENCE: https://gitlab.com/kernel-firmware/linux-firmware/-/raw/main/WHENCE
- Mesa panfrost docs: https://docs.mesa3d.org/drivers/panfrost.html
- Mesa 25.1.0 / 25.2.0 notes: https://docs.mesa3d.org/relnotes/25.1.0.html , https://docs.mesa3d.org/relnotes/25.2.0.html
- MT8196 GPUEB / MFG pmdomain: https://github.com/torvalds/linux/blob/master/drivers/pmdomain/mediatek/mtk-mfg-pmdomain.c , https://lwn.net/Articles/1040831 , https://lwn.net/Articles/1042498
- Phoronix on the panthor firmware in linux-firmware: https://phoronix.com/news/Arm-Mali-Panthor-Firmware-Git
