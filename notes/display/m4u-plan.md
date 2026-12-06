# Plan for zero-copy scanout using M4U (the display IOMMU) (research and planning only)

2026-12-02. Research and planning only. No code was written. The real device was not touched.
Notation: [Confirmed] is a fact for which I saw the basis (file:line, commit). [Inferred] is reasoning. [Unconfirmed] is something that cannot be known without reading the real device.

## 1. Conclusion (up front)
- The MT6897 display IOMMU is **MediaTek's own M4U (mtk_iommu family, multiple banks)**, not an ARM SMMUv3. The larb (SMI) "per-port MMU bit" lets you enable only the ports you use.
- **There is a precedent on the same device**: buntOS (Linux 7.2) initialized both the disp and mdp IOMMUs on the TB375FC, and the real device responded to maps and TLB invalidation (verified end to end with camera DMA). The register procedure and the pitfalls are mostly written down there. **There is no example of scanout through the IOMMU for display** (buntOS keeps LK's contiguous memory + bypass). That is the new part for us.
- The biggest pitfall is that **the GenieZone hypervisor holds a "shadow" of the IOMMU page tables** (hyp-mmu type 2). Every time the mapping changes it must be notified by SMC, or the hardware will not see it.
- Stage 1 is a read-only diagnostic build. It settles "the larb MMU bits", "the current values of the IOMMU", and "which IOMMU is on the OVL1 side".

## 2. Confirmed facts

### 2.1 IOMMU and masters (vendor DT `third_party/mt6897/decoded/TB375FC_dtb.dts`)
| Item | Value | Basis |
|---|---|---|
| disp IOMMU | `iommu@1e802000`, `mediatek,mt6897-disp-iommu`, SPI 0x1ba (442), table_id 0, power MM_INFRA, clock `bclk` | dts:11019-11031 [Confirmed] |
| disp IOMMU banks | bank1..4 = 0x1e803000/4000/5000/6000 (SPI 0x1bb-0x1be). **The kernel uses only bank0** | dts:10991-11017, buntOS 0216 [Confirmed] |
| mdp IOMMU | `iommu@1e810000`, SPI 0x1bf (447), banks 0x1e811000-0x1e814000 | dts:11039-11072 [Confirmed] |
| SMI common | disp side 0x1e801000, mdp side 0x1e80f000 | buntOS dtsi:2503, 2547 [Confirmed] |
| OVL0 (left half) = `disp-ovl0@14402000` | `iommus = <disp_iommu 0x1>, <disp_iommu 0x0>` (larb0 ports 1 and 0). `mediatek,larb = larb0(0x1), larb1(0x20)` (larb1 port 0 is RDMA1) | dts:8452-8461 [Confirmed] |
| OVL1 (right half) = `disp1-ovl0@14602000` | `iommus = <disp_iommu 0x281>, <disp_iommu 0x280>` (larb20 ports 1 and 0). `mediatek,larb = larb20(0x281), larb21(0x2a0)` | dts:8498-8509 [Confirmed] |
| Port names | larb0 P1 = `M4U_L0_P1_DISP_OVL0_2L_RDMA0` (layer 0 read), P0 = HDR. larb20 P1 = `M4U_L20_P1_DISP1_OVL0_2L_RDMA0`, P0 = HDR | `mt6897-larb-port.h:29-30, 343-344` [Confirmed] |
| larb MMIO | larb0 0x1440c000, larb1 0x1440d000, larb20 0x1460c000, larb21 0x1460d000 (`init-power-on`) | dts:3740-3800 [Confirmed] |
| M4U ID | `MTK_M4U_ID(larb, port) = larb<<5 \| port` | `mtk-smi-larb-port.h` [Confirmed] |
| Interrupts | disp IOMMU is SPI 442. OVL0 is SPI 387 (0x183), OVL1 is SPI 431 | same dts [Confirmed] |

- We use only layer 0 (as of v49 only one layer is enabled). The ports whose MMU must be enabled are **only two: larb0 P1 and larb20 P1**.
- **[Unconfirmed, needs attention] Which IOMMU larb20 attaches to**: OVL1's `iommus` points to disp_iommu, but in the `mediatek,larbs` lists of disp and mdp, larb20 is on the mdp side (phandle 0xb2). buntOS also writes "larb1, 20, 32 belong to mdp; larb0, 21, 33 belong to disp" (video-decode.md 7.1). OVL0's layer 1 (larb1 P0) would also be on the mdp side. -> **Settle this in stage 1 by reading both IOMMUs and the larb values.** With layer 0 only, OVL0 may be on disp and OVL1 on mdp (that is, two IOMMUs may need to be initialized with the same contents).

### 2.2 Current state
- LK **clears** the MMU bits of larb0 and larb1. larb20 and larb21 are "not touched" (buntOS bringup-checklist.md:1669, **a description in a procedure document, not a value that was read**) [Unconfirmed].
- Measured in v49: OVL0 `L0_ADDR` = 0xfc16f000, OVL1 = 0xfc1706d4 (the physical address itself). However, "PA or IOVA" cannot be decided from the read values alone. Reading the larb MMU bits decides it (stage 1).
- Initial values that buntOS read on the real device (mdp IOMMU): `MISC_CTRL`=0x000A000A, `DCM_DIS`=0x007FFFFF, interrupt control=0, PT_BASE and IVRP=0xC0000007 (outside RAM). Initialization rewrites MISC_CTRL to 0 and DCM_DIS to 0 (`DCM_DIS` reads back as 0x000431D8, meaning some bits are not writable). The screen was normal after initialization, but **initializing at boot time (while LK's screen is showing) once corrupted the screen** (video-decode.md 7.4).
- The larb4 (decoder) MMU bit is 1 from power-on. The default value of the display larbs after power-on is unconfirmed.

### 2.3 Hypervisor and SMC (the biggest difference) [Confirmed: buntOS 0213, 0216, video-decode.md 7.1]
- On this device hyp-mmu type 2 is enabled. A value written to PT_BASE (+0x000) reads back as a different value (inside the reserved region `mtksmmu-protpgd`, e.g. 0x7BF00000). The hardware walks the hypervisor's shadow table.
- **Every time a mapping is added or removed**, `SMC 0xbb00ffa7` (x1 = start of range, x2 = end of range; `TLB_ADDR(iova) = (iova & 0xfffff000) | (iova >> 32)`) must be called. If it is not called the hardware does not see the change (buntOS confirmed this on the real device). The query for whether it is enabled is `SMC 0xbb00ffa4` (a return value of 1 means enabled).
- For the protected bank (needed only by VCP): bank initialization via `MTK_SIP_KERNEL_IOMMU_CONTROL = MTK_SIP_SMC_CMD(0x514)`. **Expected to be unnecessary for display only** [Inferred].
- A pitfall where the IOMMU stays "asleep" and keeps translating from the TLB only, with invalidation skipped (buntOS 0250). **We have no mechanism to put it to sleep in the first place**, so we always execute TLB invalidation every time.
- Whether XNU can call SMC: PSCI resume works via SMC or HVC, so a path exists [Inferred]. However, whether MediaTek's own 0xbb00ffa7 succeeds when called from EL1 XNU is **unconfirmed** (buntOS calls it via smc from EL1 Linux and it works [Confirmed]. Same conditions).

### 2.4 Page table format [Confirmed: tb375fc-linux `io-pgtable-arm-v7s.c`, `mtk_iommu.c`]
- ARM 32-bit short format (v7s) with MediaTek extensions. 4 KiB pages. L1 has one entry per 1 MiB; L2 has 256 entries (1 KiB). `IOVA_34_EN` + `PGTABLE_PA_35_EN` (IOVA 34 bits, PA 35 bits).
- PTE: PA[31:12] goes in bits 31:12; PA bit32 -> PTE bit9, bit33 -> bit4, bit34 -> bit5 (MTK_EXT). Type bits 1:0 = 0b10 (4 KiB page), `NO_PERMS`, `NS`.
- **RAM may be above 4 GiB**, so the extension bits are required (the distribution of PAs of the render server's surfaces is unconfirmed. The v49 K-scan prints PAs).
- The table body is written to PT_BASE. The walker is non-coherent, so after writing, an equivalent of `dc cvac` is needed (EVB10 is the same).

### 2.5 Flip precedent (OVL side) [Confirmed: buntOS 0197, 0136]
- OVL layer registers are double: **shadow (writable) and working (loaded at the start of a frame)**. Writing `L0_ADDR` (+0xF40) to the shadow takes effect at the next SOF.
- Deciding whether it has taken effect: if the low 10 bits of `FLOW_CTRL_DBG` (+0x240) are IDLE (bit0) or WAIT_SOF (bit1), the "new value applies at the next frame". Otherwise, set bit20 (READ_WORK_REG) of `EN` (+0x00c), read the working side back, and compare with the value written.
- The two pipes are separate OVLs. **Write both at commit time, and use the interrupt only as a notification that "both are done".** Writing from the interrupt loses the race with SOF, so the old buffer is shown for one more frame and the half being drawn becomes visible (buntOS observed this on the real device and redid it).

## 3. Minimal design

```
physical page list of iosurface ─┐
                                 ├─ v7s page table (2 or 3 surfaces in a window with IOVA < 4 GiB)
LK's 2 surfaces (identity map) ──┘            │ after writing: SMC 0xbb00ffa7 (range) + IOMMU TLB invalidate
                                              ▼
Enable only the MMU bits of larb0 P1 / larb20 P1 -> write the IOVA to L0_ADDR of OVL0 / OVL1
After the GPU fence completes, write to both OVLs -> confirm via FLOW_CTRL_DBG / READ_WORK_REG -> retire
```

1. **Initialize the IOMMU (bank0 only)** (same order as Linux `mtk_iommu_hw_init`): SYNC_INVLDT_EN (bit3) in `CTRL`(+0x110); rewriting `MISC_CTRL`(+0x48) and `DCM_DIS`(+0x50) to defaults (**read the existing values and record them before and after rewriting**); interrupt control (+0x120/+0x124); the protected buffer in `IVRP_PADDR`(+0x114); and finally `PT_BASE`(+0x000). Do not use interrupts; poll `FAULT_ST1`(+0x134) and `INT_STATUS` (same as EVB10).
2. **Three parts of the page table**: L1 (for a range with IOVA < 4 GiB the first 16 KiB is needed), only as many L2 tables as are used, and an **identity map** (LK's 2 surfaces: about 21 MB from `0xfc16f000` and about 21 MB from `0xfd647000`. This is so the existing value of `L0_ADDR` remains readable the moment the MMU is turned on. The same idea as EVB10's "identity tables").
3. **Surface mapping**: one surface is 21,667,840 B = 5,290 pages. Expand the physical segments of the `IOSurface` (4,380 of them) into pages and write them into L2. Surfaces are reused across a few buffers, so **fix an IOVA slot per ID** (EVB10's 16 MiB slots changed to 32 MiB). Do not map every frame (one SMC + TLB invalidation covering 5,000 pages should be on the order of µs to ms [Inferred]).
4. **Enabling the ports**: bit0 (MMU_EN) and the bank select bits (`BANK_SEL`, 0) in `NONSEC_CON(1) = 0x380 + 4*1` of larb0 and the same address of larb20. Write **one port at a time**, after the identity map is in place. The larb power and clocks should have been left on by LK (confirm by reading).
5. **Flip**: `L0_ADDR` (OVL0) = IOVA, `L0_ADDR` (OVL1) = IOVA + 0x16d4 (1461 pixels worth). The pitch stays 11776. Use EVB10's `mali_fence_take` / `done` as is from `Mali.cpp:2955-2985`. **Put the IOVA below 4 GiB so the upper IOVA bits** (L0_ADDR_EXT) are not used (OVL's 34-bit support is unconfirmed).
6. **Restore**: at the end of the run, restore `NONSEC_CON` to its original value and put `L0_ADDR` back to LK's surface before exiting (return to Android as before, via PSCI + WDT).

## 4. What to port and what to write (size estimate)
| Part | Method | Reference (pinned) | License | Size [Inferred] |
|---|---|---|---|---|
| Building v7s page tables (MTK extension) | **Write our own (use the numbers as facts)**. Written like `RkIommu.h` (EVB10): "core logic only, no kernel types, with host tests" | tb375fc-linux `io-pgtable-arm-v7s.c`, `mtk_iommu.c` | GPL-2.0 (**read only**. Code is not copied) | 200-300 lines + host tests |
| IOMMU init, invalidation, fault read-out | Own (EVB10's `LegacyDisplayProbe.cpp:681-815` as the skeleton) | buntOS 0211, 0213, 0216, 0250; tb375fc-linux `mtk_iommu.c` / `mtk_iommu_mt6895.c` (downstream) | GPL-2.0-only (**read only**) | 200-300 lines |
| SMC (hypervisor notification, query) | Own (reuse an SMC wrapper if XNU has one, otherwise a few lines of assembly) | buntOS 0213 | same as above | 30-60 lines |
| larb MMU bits | Own (two registers) | `mtk-smi.c:85-87, 340-356` | same as above | 30 lines |
| OVL `L0_ADDR` rewrite and latch detection, two pipes at once | Own (registers are facts) | buntOS 0197; MT6833 HakiOS `MiniIOMobileFramebuffer.cpp` `fb_flip` (follow APSL / the HakiOS NOTICE) | GPL-2.0 (reference) + HakiOS NOTICE | 100-150 lines |
| GPU fence wait | **Reuse** (already in) | `package/Mali/Mali.cpp:2955-2985` (from EVB10) | BSD-2-Clause-Patent | 0 lines (wiring only) |
| Overall flip framework (slot management, retire) | **Port** (design as is) | UniXNU-evb10 `8ae5c74f`, `LegacyDisplayProbe.cpp:681-815`, `NativeLegacyDisplay.cpp:43-59, 130-226` | BSD-2-Clause-Patent | 150-250 lines |
| Total |  |  |  | **about 800-1,200 lines** (about 30% of which is host tests) |

- There is no implementation that can be ported (the IOMMU core exists only in Linux GPL. UniXNU has no existing DART-equivalent implementation on the XNU side. EVB10's Rockchip IOMMU is a different thing, but its **framework** can be reused entirely).
- Handling of GPL: per DRIVER_POLICY, **reference only**. Register addresses, bit positions, and the PTE shape are facts, so we use them as numbers (same approach as `RkIommu.h`). Source text is not copied. -> **Whether to bring in GPL is the user's decision** (see "What I need you to decide" below).
- When implementation starts, add an "M4U / display scanout" row to DRIVER_PROVENANCE.md (not written now).

### Assets surveyed (in policy order) and records
1. **Same device**: buntOS-TB375FC (`blackmallangcow/buntos-TB375FC`, `cf2313506a231543ac47e3605404d862e78ac4ae`, GPL-2.0-only patch set, `kernel/tb375fc/patches/0210-0216, 0250, 0251, 0197, 0136`, `docs/tb375fc/video-decode.md`). Covers display IOMMU initialization (the screen stayed normal). It does not do display scanout through the IOMMU (it says "picture quality blocks and the IOMMU stay out of the path"). Local: `/root/stage2/wireless/buntos-TB375FC`.
2. **Linux on the same SoC**: `u0n0u/tb375fc-linux` (`a887fcc34190bf976b5247847741667d49402c4a`, derived from Linux 7.2 + MT6895-Mainline). `drivers/iommu/mtk_iommu.c` (2115 lines, `mt6895_data_disp`), `mtk_iommu_mt6895.c` (downstream, 3699 lines, **includes hypervisor / ATF calls**), `mtk-smi.c`, `mtk-smi-downstream.c`. **It does not contain MT6897 data** (there is also no IOMMU `dtsi` node). The MT6897 data is in buntOS's 0211. Local: `third_party/ufs-compare/tb375fc-linux`. GPL-2.0.
3. **Vendor**: mt6897-devs `android_kernel_device_modules_6.1` (`12b6f0bb3beec651866b0f229ce330025a3ce31a`). It contains only DTS and dt-bindings (including `mt6897-larb-port.h`). **There is no driver source** (only `drivers/misc`). Binaries of `mtk_iommu.ko` / `iommu_debug.ko` / `iommu_secure.ko` are in `third_party/lenovo/...prebuilts/modules` (they are no substitute for source).
4. **XNU family**: UniXNU-evb10 `8ae5c74f52aff52adab778561c7e6dac9d31dc78`, UniXNU-rk3588-common `10df4ce8b58a32c80ff08017ea5cca56c83abf90` (both BSD-2-Clause-Patent). They have a VOP direct scanout + Rockchip IOMMU v2 implementation, which is the **model for the framework** (slots, identity tables, fences, WIN_MST read-back, retire). UniXNU itself has no IOMapper / DART implementation (`docs/ARCHITECTURE.md:45`).
5. **Other OSS**: Linux `mtk_iommu_v1.c` (older generation), U-Boot, and EDK II have no MT6897 M4U implementation [Inferred, not searched for].

## 5. Risks
| Risk | Details | Mitigation |
|---|---|---|
| Bus hang / SError | Reading IOMMU or larb registers without power or clock stalls the bus | Before reading, check the MM_INFRA / DISP power (hardware voter EN, `0x10321410` is `0x80000079`). Even if it stalls, the run ends by itself via WDT (`0x2200007D`) |
| Screen goes black / corrupted | If translation fails, OVL reads the wrong place (black or corrupted). There is a precedent of corruption during initialization (buntOS 7.4) | Build the identity map first, and enable the ports one at a time without changing `L0_ADDR`. The run stops at a time limit and returns to Android via PSCI. **Do not create a run where the screen does not come back** (put a restore step at the end of each stage) |
| Secure-world ownership | GenieZone (EL2) and TF-A manage parts of the IOMMU / SMI. The SMC may be rejected from EL1. The protected bank is separate | In stage 1, check only whether the query SMC (0xbb00ffa4) is allowed (optional stage 1b). Display uses only NS bank 0 |
| Shadow table sync | A missed SMC notification means the hardware does not see the change | Always SMC after every map / unmap. In the **stage 3 identity test**, confirm the difference between without and with notification |
| Simultaneous effect on both pipes | Left and right get out of step | Write both at commit time and confirm via `FLOW_CTRL_DBG` / READ_WORK_REG (buntOS 0197) |
| Cache | The walker is non-coherent. Data written by the GPU is in cache | Clean after writing tables. For surfaces, as in EVB10, reuse the L2 check after GPU completion (`evb10-vop-fence-check`) |
| Multiple surfaces | The number of surfaces grows; an IOSurface gets freed | Fixed slots + on free, unmap + SMC + TLB invalidate. Do not unmap a surface the OVL is reading before it is freed (wait for the retire after the flip) |
| Hidden dependency | larb20 may be on the mdp-side IOMMU (2.1) | Settle in stage 1 |
| State that does not return | Returning to Android with the NONSEC_CON MMU bit still set | Always restore the original value before exit. Also, Android should reinitialize the larbs after boot [Inferred] |

**Operating rules (per existing policy)**: every stage's run ends by itself (STOP on a timer) and returns to Android via PSCI. The recovery entry only restores Android (test images are not chained and written). Before touching the device, stages that change boundaries (2 onward) must first pass review by two reviewers.

## 6. Stage plan
| Stage | Contents | What to write | Decision |
|---|---|---|---|
| **1 (read-only, diagnostic build v50)** | Read the list below and print it on K-m4u lines. No writes, no SMC | About 100 lines of reads | This settles all the unconfirmed items in 2.1. Material for the continue / abort decision |
| 1b (optional) | `SMC 0xbb00ffa4` (query only). Expect return value 1 | A few lines | Needs the user's decision (it calls into the secure world) |
| 2 | IOMMU initialization only (no port enabling, no flip). Place the identity + slot table in PT_BASE and see whether the SMC + TLB invalidation goes through and whether `FAULT_ST1` appears. Check with K-fb that the screen does not corrupt | Initialization and tables | After the UI is up, not right after boot (the finding from buntOS 7.4) |
| 3 | **Identity test**: enable MMU_EN on larb0 P1 only -> confirm with K-fb that OVL0's appearance does not change -> restore. Then larb20 P1. Finally both. Always restore within a few seconds | Port enabling | No change = translation is working. If a fault, restore immediately |
| 4 | **Alias test**: also map LK's surface at another IOVA, set `L0_ADDR` to that IOVA for just one frame, then restore (looks the same). Next, map one surface of the render server and show it for only 1-3 seconds (**this requires visual inspection**. K-fb reads LK's surface, so the display from the IOVA side does not appear in it) | Slots, flip | The only stage that needs the user's visual inspection |
| 5 | Real implementation: fence wait -> both pipes -> latch -> retire, surface caching, unmap on free. Confirm with K-dtr that P->C becomes a few ms or less | Framework | Expected to go from a few fps to 60 fps |

### What stage 1 reads (all 32-bit reads, via `ml_io_map` one page at a time)
- Power: hardware voter EN (`0x10321410`). **Unless this is the value with MM_INFRA / DISP on, do not read anything after it.**
- larb0 (0x1440c000), larb1 (0x1440d000), larb20 (0x1460c000), larb21 (0x1460d000): `+0x380 .. +0x39c` (`NONSEC_CON` ports 0-7; bit0 is MMU_EN, bits 8-15 are BANK_SEL).
- disp IOMMU (0x1e802000) and mdp IOMMU (0x1e810000): `+0x000` (PT_BASE), `+0x020`, `+0x02c`, `+0x048` (MISC), `+0x050` (DCM), `+0x054`, `+0x110` (CTRL), `+0x114` (IVRP), `+0x118`, `+0x120`/`+0x124` (interrupts), `+0x134` (FAULT_ST1), `+0x13c`/`+0x140`/`+0x150` (fault VA / PA / ID). `+0x000` and `+0x120` of bank1 (0x1e803000 / 0x1e811000).
- SMI common (0x1e801000, 0x1e80f000): `+0x100`, `+0x220` (bus selection), the first few words around `+0x300`.
- OVL0 / OVL1: in addition to the existing K-scan, `FLOW_CTRL_DBG` (+0x240) and `L0_CON`.
- Additionally, the **maximum PA** of the render server's surfaces (whether it is above 4 GiB).

**Branches that stage 1 will reveal**
- MMU_EN of larb0 P1 / larb20 P1 is already 1 -> it is actually going through an IOVA (identity-mapped). The design changes (a table made by LK already exists).
- 0 (expected) -> the plan above stands.
- Hang on an IOMMU read -> the power assumption is wrong. Revisit the plan.

## 7. Alternative (if M4U is too heavy)
- **Option D: copy with the GPU** (no M4U). Have Mali copy from the surface (scattered physical pages, readable through the GPU's own MMU) to LK's second surface (`0xfd647000`, contiguous), then switch `L0_ADDR`. This replaces the CPU copy (about 34 ms) with GPU bandwidth (expected a few ms). **Neither an IOMMU nor the hypervisor is needed.** However, it needs LK's buffer for 2 surfaces (the vram size is unconfirmed) and a GPU copy job has to be created (reusing Mali.cpp). It is slower than M4U zero-copy (one extra round trip of bandwidth), but the risk is much lower.
- Option A (contiguous memory) was ruled out in v49. Option C (double buffering with LK's 2 surfaces, copy still on the CPU) only removes tearing.

## 8. What I need you to decide
1. **May I build and run stage 1 (the read-only diagnostic build)?** (Review goes first as usual. The real device ends by itself at a time limit.)
2. **Stage 1b: may I include the SMC query (0xbb00ffa4)?** (It calls the secure world, but only a query that does not change state.)
3. **Handling of GPL**: is it fine to keep the default of using Linux / buntOS (GPL-2.0) for reference only, taking only numbers? (If brought in, that driver becomes GPL.)
4. **May I have one visual inspection in stage 4** (a person looking with their eyes to see that the IOVA screen is being shown)? If not, the final confirmation of zero-copy cannot be done (only no faults and consistency of values).
5. Investigate option D (GPU copy) in parallel, or proceed with M4U alone?
