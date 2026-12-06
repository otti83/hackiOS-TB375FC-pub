# v30 build record (memattr fix as the default, investigating the graphics timeout in one run: menu `g`)

2026-12-01. Device result of v29 (`logs/stage2b-v29-run1`): with memattr index 1 = 0x9f (for a coherent GPU) the CPU saw stale values, and with `hakios-diag memattr=4c4c4c4c9c4c8f4c` (0x8f) the compute and host-pointer tests passed. The following graphics (64x64 RGBA8, MaliMetal's vk_gfx) gave `vkWaitForFences -> 2` (timeout). No fault was displayed.
v30 (1) makes 0x8f the default, (2) prints all CS/CSG state when graphics stalls, and (3) enables the response to tiler OOM (same procedure as panthor) in `g` only, so that **one run tells both "the cause" and "whether the fix works"**. Not touched on the device (no adb, no writes). Not pushed.
**Do not try it on the device until the review (two independent reviewers) is finished.**

## 1. What was investigated (with evidence)

### The memattr rule
- panthor's `mair_to_memattr()` (tb375fc-linux `drivers/gpu/drm/panthor/panthor_mmu.c:2098-2138`) attaches SH_MIDGARD_INNER if non-coherent, or SH_CPU_INNER if coherent, to **every write-back entry** of the io-pgtable MAIR. MAIR is index 0 NC 0x44, 1 WBRWA 0xff, 2 DEVICE 0x04, 3 INC_OCACHE 0xf4, 4 to 7 are 0.
  - The non-coherent result is **`0x4c4c4c4c8c4c8f4c`** (index 1 0x8f, index 3 0x8c). Ken-u/Mali's `0x4c4c4c4c9c4c9f4c` is exactly the coherent-side result.
  - For index 3 too, panthor makes it 0x8c by the same rule. Ken-u/Mali's PTEs use only indexes 0 and 1, so changing index 3 does not change behaviour (only to make them consistent).
- panthor decides "coherent or not" from dma-coherent in the DT (`panthor_gpu.c` `panthor_gpu_coherency_init()`). The TB375FC GPU node (vendor DT `mali@13000000`, `gpu@13000000` in tb375fc-linux `mt6897.dtsi`) has no dma-coherent. So even with panthor it would be the 0x8f side here.
- COHERENCY_ENABLE 0 is ACE-Lite in panthor's definition (`panthor_gpu_regs.h:114-117`). But here it is just the post-reset value, which nobody has chosen.

### Tiler OOM in Ken-u/Mali and MaliMetal
- **Ken-u/Mali does not answer a CS's TILER_OOM**. The note in `heapCreate()` "when they run out the firmware reports an out-of-memory exception that nobody handles yet (needs interrupts)" (Mali.cpp 1295-1297), `docs/notes.zh-CN.md:185` "没有 OOM 处理（还没有中断）" (no OOM handling, no interrupts yet). In the first place it does not use interrupts (everything is polled).
- **But on RK3588 no OOM has come.** MaliMetal `docs/notes.zh-CN.md:533`: the uncommitted "tiler OOM response" experiment was not adopted because "there is not a single tiler OOM request line in any log". The same Ken-u/Mali and PanVK (heap 2 MiB x 5) draw all the way to SpringBoard. It is hard to believe that 10 MiB runs out for one 64x64 frame.
- On the other hand, in the same MediaTek lineage (MT6895, XAGA's change in tb375fc-linux), TILER_OOM does actually come (note by XAGA at `panthor_sched.c:1721-1726`; the observation is that the FW sometimes returns an ack equal to req after resume). MT6897's FW is CSF interface v2.5.0, which differs from RK3588's.
- Conclusion: **OOM is not "the most likely" but cannot be discarded.** So in v30 the panthor procedure is ported and enabled only in `g` (`mali-oom=1`), and a state dump is taken at the same time.

### MT6897-specific points (vendor module and DT)
- `third_party/gpu-ko` has only 4 files, gpueb, mtk-mbox, mtk_gpufreq_mt6897 and mtk_gpufreq_wrapper, and **neither the mali_kbase source nor its .ko**. So we could not compare against kbase itself. Instead we looked at the gpufreq .ko and the DT.
- **The number of shader cores does not match**:
  - `g_core_mask_table` of `mtk_gpufreq_mt6897.ko` (.data+0x2b8) = {6: 0x130013, 5: 0x30013, 4: 0x10013, 3: 0x13, 2: 0x3, 1: 0x1}.
  - `__gpufreq_get_shader_present()` returns **0x130013** (MC6) after init.
  - This register's SHADER_PRESENT is **0x130012** (core 0 is missing). In v26c SHADER_READY was **0x30012** (core 20 does not become ready).
  - MTCMOS has 3 groups `[MFG0-4]`, `[MFG6-10]`, `[MFG11-14]` (strings).
  - -> Some stack power domain may not be on. If the fragment job is stuck waiting for core allocation, the `cs` dump shows **blocked 5 (resource)**, REQ_RESOURCE, STATUS_ENDPOINT_CURRENT, SHADER_READY/PWRTRANS. v30 does **not fix** this (it is not a port from upstream, and the evidence is still a single observation). A candidate for v31.
- DT (`third_party/mt6897/decoded/TB375FC_dtb.dts:8011-8027`): `system-coherency = <0>`, `firmware-idle-hysteresis-time-ms = <5>`, `pending-submission-mode = <1>`, `quirks-ext = <1>`, `gpu-frame-base-optimize = <0>`, no dma-coherent. The meaning of quirks-ext cannot be confirmed because there is no kbase source.
- L2/ASN hash: panthor writes the ASN hash only for MT8196 (`panthor_drv.c:1869-1872`, 0xb/0xe/0). On MT6897 ASN_HASH is 0 and L2_CONFIG 0x130000 (v29 log). There is no evidence it is needed. Do nothing.

### Candidate causes of the graphics stall (most likely first; every one can be told apart in the `cs` dump)
1. **A fragment (or tiler) job stalls waiting for a resource** (MT6897-specific: core 20 does not become ready, the mismatch between MC6 and MC5). -> Shows in blocked 5 / REQ_RESOURCE / ENDPOINT_CURRENT / SHADER_READY.
2. **PanVK's v11 graphics path itself** (Mesa 26.3 treats v11 as "broken" and needs `PAN_I_WANT_A_BROKEN_VULKAN_DRIVER=1`. Compute worked on v11). -> CS_FAULT/CS_FATAL (type and info), or a scoreboard wait (blocked 1) with CMD_PTR not moving.
3. **Nobody answers tiler OOM.** -> "events pending … TILER_OOM". When `mali-oom=1` answers, `mali: tiler OOM [poll]: … -> new chunk` appears and the fence should pass.
4. Just slow (18 MHz). -> CMD_PTR or CS extract advances between 2 dumps.

## 2. Changes in v30 (device repo `7a36ee0`, on top of v29 `913d82f`)

| File | Contents | Source |
|---|---|---|
| `package/Mali/patch_mali_mt6897.py` | **HakiOS patch 2, items 9 to 12**. (9) If COHERENCY_ENABLE is not 1 (ACE), set memattr to `0x4c4c4c4c8c4c8f4c` (all AS, including the MCU's AS0). `mali-memattr` is read as a string with `PE_parse_boot_arg_str` and accepts only exactly 16 hex digits (`hkHex` also requires 16 digits). (10) Add `same` (reprogram with the current value = control) and `boot` (return to the boot-time value) to `hakios-diag memattr=`. If the flush does not finish or GPU_STATUS bit 0 is still set after 50 ms, only display, without writing. (11) `hakios-diag cs` (§3 below). (12) Boot argument `mali-oom=1`: a thread_call every 2 ms looks, inside gLock, for a CS with `(req ^ ack) & TILER_OOM` and answers using the same procedure as panthor (find the heap by HEAP_ADDRESS -> create one chunk of the same size and allocate it the same way as Ken-u's `heapCreate()` -> HEAP_START = HEAP_END = VA \| (size >> 12), 0 if max_chunks -> copy ack into req -> toggle the bit of the CSG's doorbell_req -> slot doorbell). It does not answer, only displays, for values panthor treats as "invalid" (frag_end > vt_end, vt_end >= vt_start) or for unknown heaps. The same processing is also done once after `cs` | panthor `mair_to_memattr()` (`panthor_mmu.c:2098-2138`), `panthor_gpu_coherency_init()`, `panthor_fw.h:36-192`, `group_process_tiler_oom()` (`panthor_sched.c:1572-1661`), `panthor_heap_grow()`/`panthor_alloc_heap_chunk()` (`panthor_heap.c:140-200, 432-498`, upstream form. XAGA's experimental change is not used). Ken-u/Mali's `csgStatusUpdate()`, `jobDump()`, `heapCreate()`, and mali-sample's thread_call. panthor is GPL, so it was only read and no code was copied |
| `scripts/patch_vk_test_v30.py` (new) | **v30 version of gpu-test patch 3** (vk_test.c): v29's D1 to D6 with the reviewer's v29 review applied. (1) If the dispatch does not finish (`r != VK_SUCCESS`), skip the following dispatch steps and send `cs`. (2) D6a = `memattr=same` (reprogram without changing the value: a control to separate the effect of reprogramming and flushing from the value), D6b = `memattr=4c4c4c4c8c4c8f4c`. (3) After D5, always print `leaf=0` and that the 2nd buffer is not freed. (4) is on the kernel side ((10) above). **Patch 4** (vk_gfx.c): if the fence times out, `hakios-diag cs` -> wait 10 more seconds -> a 2nd `cs` if still not done. If it passes, go on to MaliMetal's unchanged pixel check | Own (test diagnostics) |
| `scripts/build-gpu-test.sh` | After the v11 patch, apply the v30 patch instead of v29's (it can be removed with `VKDIAG=0` as before). `patch_vk_test_v29.py` is kept as a record | — |
| `scripts/v30-menu.sh` (new) | Same as v29-menu.sh. Adds ` mali-oom=1` to `g` and the title becomes v30. The args of the other 7 entries are byte-identical to v29 (confirmed by mk-v30.sh) | v29-menu.sh |
| `board.toml` | Pinned value of the owner trust bundle `3019152c…` -> `c1969788…` | — |

Outside the device repo: `/root/stage2/v30-kbuild.sh`, `stage2-out/payload-v30/mk-v30.sh`, `stage2b-out/fd/sources/89-candidate-v30.sh` (Ubuntu-24.04), `docs/DRIVER_PROVENANCE.md` (2 lines), `artifacts/images/MANIFEST.md` (v30 row, review pending). Mali.cpp (Ken-u/Mali `7167b67`), Mesa, ICD, shaders, loader and FD are unchanged. The v29 gpu-test output was moved aside to `/root/stage2/gpu-test-out-v29/`.

## 3. What `hakios-diag cs` prints (inside the driver lock, read-only + CSG_STATUS_UPDATE)

- Line 1: GLB req/ack, doorbell req/ack, halt status, counts of OOM responses so far (events, chunks added, no memory, refused).
- Per CSG (only slots with a group loaded): the CSG_STATUS_UPDATE response, CSG req/ack (and difference), doorbell req/ack, cs irq req/ack, STATUS_STATE (bit 0 = idle), STATUS_ENDPOINT_CURRENT/REQ, RESOURCE_DEP, allow compute/fragment/other, endpoint req, config (AS).
- Per CS: req/ack (state, and pending events TILER_OOM/PROTM_PENDING/FATAL/FAULT), ack irq mask, config, **CMD_PTR, STATUS_WAIT (scoreboard mask, src, cond, progress/protm/sync64/sync), REQ_RESOURCE, WAIT_SYNC_PTR and value, SCOREBOARDS, BLOCKED_REASON (with names)**, CS_FAULT/CS_FATAL (type, data, info), **HEAP_VT_START/VT_END/FRAG_END/HEAP_ADDRESS of the output page, HEAP_START/END of the input page**, the ring (base, size, insert (FW side and driver side), extract (in/out), active), completed/submitted job counts. If there is an unfinished job, Ken-u's `jobDump()` (the ring's instructions and the start of the user's stream).
- The tiler heap of that address space: the 8 words of the heap context, chunk count/maximum, headers (next) of the first 8 chunks.
- Finally `hkRegs()`: present/ready/trans/active of SHADER/STACK/L2/TILER, COHERENCY, L2_CONFIG, GPU status, GPU fault, irq raw, memattr/fault of AS0 to 7.

Offsets: Ken-u/Mali's CsInput/CsOutput/CsgInput/CsgOutput (= panthor's `panthor_fw.h` structures). Beyond fatal_info follows panthor `panthor_fw.h:119-124` (0xc0 heap_vt_start, 0xc4 heap_vt_end, 0xcc heap_frag_end, 0xd0 heap_address. The same as Arm kbase's CS_HEAP_VT_START to CS_HEAP_ADDRESS). Event bits are in `panthor_fw.h:37-48` (TILER_OOM bit 26, PROTM_PENDING 27, FATAL 30, FAULT 31), BLOCKED_REASON in `panthor_fw.h:101-108`.

## 4. Expected log on the run (`g`, once only, after review)

- `mali: Mali-G615 (MT6897, HakiOS patches 1+2 (v30) on Ken-u/Mali 7167b67) bring-up, level 7`
- `mali: coherency after reset: features 0x1, COHERENCY_ENABLE 0 (...)`
- **`mali: address spaces will get memattr 0x4c4c4c4c8c4c8f4c (Panthor mair_to_memattr() for a non-coherent GPU (index 1 0x8f, index 3 0x8c); COHERENCY_ENABLE 0)`**
- `mali: AS0 enabled: transtab … memattr 0x4c4c4c4c8c4c8f4c` and `mali: MCU booted …`, `global interface config + ping ACKNOWLEDGED` <- **the MCU's AS0 can boot the FW with the new value** (0x9f up to v29)
- `mali: m3 PASSED …`, `mali: m3b PASSED …` (AS1 and up also `memattr 0x4c4c4c4c8c4c8f4c`)
- **`mali: mali-oom=1: tiler OOM requests are answered as Panthor does, looked for every 2 ms (HakiOS patch 2, v30)`**
- `gpu-test: ALL OK (...)`
- **`vk-test: compute result: 0 of 1024 words wrong`** -> `vk-test: compute OK` (the D steps do not run). If they did run, `vk-test: diag verdict: … memattr same N, memattr 0x8f/0x8c M … -> going on with: …`. If the kernel side prints `NOT programmed: flush before …, GPU_STATUS 0x1 (bit 0 ACTIVE still set after 50 ms)`, see §6 item 4 below.
- `vk-test: host-pointer import OK`
- Graphics:
  - **(A) OOM was the cause and the fix worked**: `mali: tiler OOM [poll]: group N CSG s CS q heap 0x… : vt start … -> new chunk 0x…, now 6 of 64 chunks` (numbers are examples) -> `vk-gfx: vkWaitForFences -> 0` -> `vk-gfx: N red, N blue, 0 other; 0 of 4032 pixels wrong` -> `vk-test: graphics: OK`, the benchmark lines, `vk-test: ALL OK`.
  - **(B) It stalled**: `vk-gfx: vkWaitForFences -> 2` -> `vk-test: diag: sent 'cs' to the kernel (0)` and `mali: user: hakios-diag cs`, `mali: hakios cs (hakios-diag cs): …` (5 lines per CSG and CS, heap, registers) -> `vk-gfx: diag: 10 s more after the cs dump: vkWaitForFences -> 2` -> the 2nd dump -> `vk-gfx: diag: still not signalled; compare the two cs dumps …` -> `vk-test: graphics: FAILED`.
  - (C) It passed after `cs`: `vk-gfx: diag: the fence signalled after the cs dump; the pixel check follows` (the OOM response took effect only at the time of the dump, or it was just slow).
- After that, idle every 10 seconds. At 600 seconds STOP and PSCI return to Android.

### How to read the dump in (B)
| What is seen | Meaning | Next (v31) |
|---|---|---|
| TILER_OOM in events pending, `tiler OOM … NOT answered` | The heap was not found, or a value panthor treats as invalid | Compare the heap context values with PanVK's heap descriptor |
| FATAL/FAULT in events pending, or fault/fatal is non-zero | The exception type and info reveal the cause (suspect what PanVK v11 emits) | Investigate the Mesa side according to the type |
| blocked 5 (resource), REQ_RESOURCE non-zero, the fragment in ENDPOINT_CURRENT is 0, bit 20 missing in SHADER_READY | Waiting for core allocation (MT6897 cores/MTCMOS) | An experiment narrowing allow_fragment/core_en_mask to 0x30012 where the cores become ready (based on gpufreq's core mask table) |
| blocked 1 (scoreboard) and CMD_PTR the same in both dumps | The tiler/fragment job does not finish | Look at the job stream (jobDump) and the GPU fault |
| blocked 3 (sync wait), WAIT_SYNC_PTR/value | Waiting for synchronisation of another subqueue (PanVK's VT/fragment/compute). The stalled one is a different CS | Look at the CS on the side being waited for |
| CMD_PTR or extract advances between the 2 dumps | Just slow (18 MHz clock) | GPUEB's OPP setting |
| `status update NOT answered in 50 ms` | The FW itself does not respond | MCU state, GLB halt status |

If `mali: hakios-diag: ignored (boot-arg mali-diag=1 is not set)` appears, the boot argument was not passed.

## 5. Artifacts

| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v30.bin`  sha256 **`d9ba916c61f21528d75b416e2403f0ba54f3906e1e3027d0f9133ed44eb46121`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v30.img`  sha256 `2a2fd75bd91bd8b6bdbcab0a6bd1a53ba32f680a05368ebaac2e69bfdf367651` |
| verify_candidate | **ALL PASSED (72 items)** (`stage2b-out/verify_candidate-v30.txt`). Kernel field after unpacking **47,452,368 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v30/payload.img`  sha256 `51b2f2533c768676652d61898f66df72834f2f52c33390497ff76204b5b5bfa0` (kernel inside `de5f8365…`, with the K-entry marker). fsck passed, ADT 0x130000000, trustcache identical to the v30 owner bundle. The args of `g` are 994 characters (limit 1000) |
| Kernel | `stage2-out/kernel-v30/kernel.macho`  sha256 `05941421fe77bb58102cccb1dbeea6e9b36d07785e2796d1992ce9b48ee193ab` (56,348,672 B) |
| owner trust bundle | `/root/stage2/rootfs-out/gpu-owner-trust-v30.bundle`　sha256 **`c1969788518486940ad8ea6174744354f7eb3811034a4332c5b7b37139962831`** |
| gpu-test | sha256 `a455edd8…`, cdhash `99468beacfd51896494966553443c09ff3af6d11` (121,200 B) |
| libtiny/ICD | Same as v28 (cdhash `9f2bf2ec…`/`f5287f1d…`) |
| gpu_files.inc | sha256 `267c705bb4aacbcc2cfab78599d9a2e5fbbffd49154961824dd6e66c4ab4860e` |
| Loader, FD | Unchanged (`a9f7e4cd…`, FD v21 `ebc1608f…`) |
| Device repo | `7a36ee0` (not pushed) |

Logs: `/root/stage2/logs/141b-gpu-test-v30.log`, `141-kernel-v30.log`, `141d-payload-v30.log`, `stage2b-out/logs/89-candidate-v30.log`.

## 6. Risks to look at in the review (reviewer)

1. **The default memattr changes for all entries** (kernel side; `u`/`t`/`o`/`p`/`i2` also boot the FW with mali=2). The MCU's AS0 also becomes 0x8f/0x8c. panthor uses the same memattr for the FW's VM. 0x8f on AS1 and up was confirmed on the real device in v29's D6, but **booting the FW on AS0 is unconfirmed**. The FW sections were written by the CPU with write-combine, and the CPU does not write after boot, so we think it is fine even without snooping. To revert, use `mali-memattr=4c4c4c4c9c4c9f4c`.
2. **The thread_call of mali-oom=1** (`g` only): takes gLock every 2 ms. On OOM it allocates a 2 MiB chunk inside the lock (`boCreate`) and does `ctxMapKernelBo()` -> `ctxFlush()` (LOCK + FLUSH_MEM) on the AS where the GPU is running. panthor also assigns chunks to a running VM. Risk of stalling: `asReady()` gives up after 100 ms.
3. **The OOM response writes the CS input page the FW is using (HEAP_START/END, req) and the CSG's doorbell_req.** Same order as panthor's `group_process_tiler_oom()` (write values -> ack in req -> toggle doorbell_req -> doorbell).
4. **Check of GPU_STATUS bit 0 from reviewer recommendation (4)**: in the v29 log both `hakios-diag regs` showed **GPU status 0x1** (it stays ACTIVE while the FW is running). So `memattr=` becomes "NOT programmed" every time, and D6a/D6b most likely change nothing (in v30 compute should pass from the start, so D is expected not to run). Please decide whether the check should be on bit 0 of AS_STATUS.
5. `hakios-diag cs` does CSG_STATUS_UPDATE (up to 50 ms) per CSG inside the lock and prints about 100 lines. `jobDump()` stays at Ken-u's limit (12 times in total).
6. The condition of the memattr rule: the request was "when COHERENCY_ENABLE is 0". The implementation is "when it is not 1 (ACE)" (0 and 31). Same result for the default (0).

## 7. Deviations from the request

- The condition was made "COHERENCY_ENABLE != 1" (6 above). 0 is the ACE-Lite encoding in panthor's definition, so "0 = non-coherent" cannot be written. The result is the same under panthor's criterion (no dma-coherent in the DT).
- Index 3 changed from 0x9c to 0x8c (because panthor applies the same rule to every entry; Ken-u's PTEs do not use index 3).
- panthor's `target_in_flight` check was not ported (Ken-u/Mali does not save the value; PanVK passes 65535). XAGA's changes in tb375fc-linux (detecting OOM by req alone, growing past max_chunks) were also not included (upstream form only).
- MediaTek's vendor kbase is not in `third_party/gpu-ko` (only the gpueb, mbox and gpufreq .ko). The comparison was made with the gpufreq .ko (core mask table, shader present) and the DT. The core 20 issue is not fixed and will be checked with the dump.
- `patch_vk_test_v29.py` is kept, and the build uses the v30 script.

## 8. Next (depending on the v30 result)

- (A) Passed with the OOM response -> make `mali-oom` the default, or move to responding by interrupts (GIC SPI 584 to 586, the DT's JOB/MMU/GPU).
- (B) Waiting for resource / core 20 missing from SHADER_READY -> an experiment narrowing core_en_mask/allow_fragment to the ready cores (based on gpufreq's core mask table). Check the power of MTCMOS (MFG groups) via GPUEB.
- (B) fault/fatal -> investigate what PanVK v11 emits (tiler descriptor, IDVS) according to the type.
- (B) CMD_PTR advances -> just slow. First fix GPUEB's OPP (still 18 MHz).
