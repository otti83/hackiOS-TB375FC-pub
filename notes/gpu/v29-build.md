# Build record of v29 (diagnosing the wrong GPU compute results: menu `g`)

2026-12-01. Device result of v28 (`logs/stage2b-v28-run1`): PanVK compute got as far as `vkWaitForFences -> 0`, but 1008 of the 1024 words were still the CPU's 0xdeadbeef. Only 16 words = 64 bytes (one cache line) were correct, and d[0..7] were wrong. v29 **distinguishes the candidate causes in a single device run, and if a working setting is found, carries straight on to the remaining tests**. The device was not touched (no adb, no writes). Nothing was pushed.
**Do not try it on the device until the review (two independent reviewers) is finished.**

## 1. Diagnosis (with grounds, in order of likelihood)

### 1st: a mismatch between the GPU-side write-back allocation and the coherency setting (data does not leave the GPU's L2 into memory the CPU reads)
- **PanVK buffers are write-back on the GPU side.** Mesa's `panthor_kmod.c:1291` adds `DRM_PANTHOR_VM_BIND_OP_MAP_UNCACHED` only when the BO has `PAN_KMOD_BO_FLAG_GPU_UNCACHED`. BOs from vkAllocateMemory do not have it. darwin-drm (`drm_darwin.c:893`) passes `op.flags & 7` as is, and Ken-u/Mali's `ctxMapBo()` assigns `kLeafCached` when UNCACHED is absent (AS_MEMATTR index 1 = **0x9f**: WB, **SH_CPU_INNER**, read/write allocate. The PTE is inner shareable).
- **All the tests that passed so far were GPU-side uncached.** The gpu-test (120 jobs) and the m3b data use `MALI_BIND_UNCACHED` (`Mali.cpp` 2706-2772, index 0 = 0x4c, NC). The v28 vk-test was the first time the CPU read back a **cacheable** GPU write. The `259 pages uncached` in the v28 log is the value for the gpu-test connection, not for the PanVK connection.
- **0x9f is panthor's value for a "coherent GPU".** panthor's `mair_to_memattr()` (tb375fc-linux `panthor_mmu.c:2098`) uses SH_MIDGARD_INNER (**0x8f**) for non-coherent and SH_CPU_INNER (0x9f) for coherent, and says "using inner/outer shareable with WB while coherency is disabled is not allowed by the Mali spec".
- **Ken-u/Mali never writes COHERENCY_ENABLE (0x304)** (this was not a problem on RK3588 because its coherency features are 0). The post-reset value of this register is implementation dependent (the description of panthor's "Explicitly set the coherency mode" patch). MT6897 has coherency features 0x1 (ACE-Lite), and the DT has `system-coherency = <0>` (= ACE-Lite. `third_party/mt6897/decoded/TB375FC_dtb.dts:8017`, `mt6897.dts:7593`). That is, MediaTek uses this GPU as IO-coherent. PanVK, on the other hand, runs as non-coherent because of `selected_coherency = NONE` in DEV_QUERY (`drm_darwin.c:846`) and driver 1.4 (memory types 0x1 and 0x7, no HOST_CACHED), and the CPU-side allocation is write-combine. The coherency assumptions of the GPU, the CPU and PanVK do not agree.
- **Exactly one cache line is correct, and it is not the first one**: if the shader had stopped midway, the first warp (d[0..15]) should be the correct one. It fits a picture where just one line that happened to be evicted reached memory.
- Ken-u itself also wrote for RK3588 that "the last 1 to 2 MB of the render target stays in L2 when a job completes", and created the boot argument `mali-postflush` (`groupSubmit()`).

### 2nd: PanVK's end-of-job flush (FLUSH_CACHE2) is not taking effect
- PanVK's `finish_cs()` (`panvk_vX_cmd_buffer.c:105-142`) waits for all scoreboards, then issues an L2 and LSC clean and waits for its completion. Ken-u/Mali's wrapper (`groupSubmit()`) does WAIT(all) after CALL and then SYNC_ADD64. The order is correct, so the fence waits for the shader to finish ((d) below). Even so, because of the attributes in 1st the clean may not reach memory, or the MT6897 FW flush may need a different path. v29's D3 (a host-issued GPU_CMD clean + invalidate) tells them apart.

### 3rd: some of the shader cores are not running
- The GLB `coreEnMask` is SHADER_PRESENT (0x130012), and the CSG allow_compute is the client's mask. The SHADER_READY 0x30012 seen earlier (core 20 and stack 5 never become ready) is unresolved. However, if cores were not running, the job should either not finish (the fence does not advance) or drop out from the first lane. This does not fit the present shape (the start is wrong and one line is correct). If everything is correct with D5 (GPU-side uncached), the shaders are all running.

### (d) The 18 MHz clock
- Not a correctness issue (it runs with the GPUEB OPP unset). As above, the fence's meaning includes the end of the shader. D1's "re-read after 200 ms" also rules out the possibility that it is just slow.

## 2. Changes in v29 (device repo `913d82f`, on top of v28 `827260f`)

| File | Content | Source |
|---|---|---|
| `package/Mali/patch_mali_mt6897.py` | **HakiOS patch 2** (items 5 to 8). (5) Make `kMemAttr` a variable `gMemAttr`, and `asEnable()` writes it (boot arg `mali-memattr=<16 hex digits>`). (6) Put the `mali-leaf` override in a variable `gLeafForce` (same meaning). (7) Before the L2 power-up in `mali_start()`, print COHERENCY_FEATURES / COHERENCY_ENABLE / L2_CONFIG / ASN_HASH. Write COHERENCY_ENABLE only for `mali-coherency=0/1/31` (same position as panthor). Print the registers once after the L2 test (`hkRegs`). (8) With boot arg `mali-diag=1`, run the MALI_LOG line "`hakios-diag regs|flush|leaf=N|memattr=HEX`" inside the driver lock | Own (diagnostics). Offsets are from kbase / panthor. The flush commands have the same values as m2b in Mali.cpp |
| `scripts/patch_vk_test_v29.py` (new) | **gpu-test patch 3**: only when the first compute result is wrong, run D1 to D6 (§3) and print a verdict line. Keep the setting that worked and go on to the rest of the MaliMetal tests (host pointer, graphics, bench). If nothing works, exit 1 as in v28 | Own (test diagnostics). Applied to the copy with the v11 patch applied |
| `scripts/build-gpu-test.sh` | When the ICD exists, apply the v29 patch after the v11 patch (can be removed with `VKDIAG=0`) | — |
| `scripts/v29-menu.sh` (new) | Same as v28-menu.sh. Adds ` mali-diag=1` to `g` and changes the title to v29. The args of the other 7 entries are byte-identical to v28 (confirmed with mk-v29.sh) | v28-menu.sh |
| `board.toml` | Pinned owner trust bundle value `e24bf9ce…` → `3019152c…` | — |

Outside the device repo: `/root/stage2/v29-kbuild.sh`, `stage2-out/payload-v29/mk-v29.sh`, `stage2b-out/fd/sources/88-candidate-v29.sh`, `docs/DRIVER_PROVENANCE.md` (2 lines), `artifacts/images/MANIFEST.md` (the v29 line, review pending). Mali.cpp (Ken-u/Mali `7167b67`), Mesa, the ICD, shaders, loader and FD are unchanged. The v28 gpu-test output was moved to `/root/stage2/gpu-test-out-v28/`.

## 3. What a single run distinguishes (D1 to D6 of vk_test)

| Step | Content | How to read the result |
|---|---|---|
| D1 | A map of the correct lines (16 words = 64 B units, 64 lines). Again after 200 ms. Again after DC CIVAC on the CPU side | Fixed after 200 ms → just slow (a fence problem). Fixed by DC CIVAC → a stale line on the CPU side |
| D2 | `hakios-diag regs` | SHADER/STACK/L2 ready, COHERENCY_ENABLE, L2_CONFIG, AS memattr and faults |
| D3 | Re-read after `hakios-diag flush` (GPU_CMD clean + invalidate of L2 and LSC) | **Fixed → the result was left in the GPU's L2** (1st or 2nd) |
| D4 | Dispatch the same thing again on the same buffer | Whether it reproduces, and whether the correct lines are the same every time |
| D5 | After `hakios-diag leaf=2`, dispatch on a new buffer (GPU-side uncached) | **All correct → the shaders are all running.** 3rd is ruled out. The workaround mali-leaf=2 can be used |
| D6 | Re-dispatch on the original buffer with `hakios-diag memattr=4c4c4c4c9c4c8f4c` (index 1 set to panthor's non-coherent value 0x8f) | **All correct → the real fix is the memattr (and the coherency setting).** It can be used as write-back |

Verdict: if D6 gives 0, keep memattr 0x8f and go on. If D6 fails and D5 gives 0, keep leaf=2 and go on. If both fail, exit 1 (same as v28).

## 4. Expected log when run (`g`, once, after the review)

- At boot: `mali: Mali-G615 (MT6897, HakiOS patches 1+2 on Ken-u/Mali 7167b67) bring-up, level 7`
- `mali: coherency after reset: features 0x1, COHERENCY_ENABLE 0x?? (...), L2_CONFIG 0x..., ASN_HASH ...` ← **the reset value of COHERENCY_ENABLE becomes known here for the first time**
- `mali: address spaces will get memattr 0x4c4c4c4c9c4c9f4c (Ken-u/Mali's)`
- `mali: hakios regs (after the L2 power-up): shader present 0x130012 ready ... | stack present 0x33 ready ...`
- The same gpu-test lines as v28 and `vk-test: compute result: 1008 of 1024 words wrong` (probably)
- `vk-test: diag [D1 right after the fence ...]: N of 1024 words wrong (...); lines all right 0x...` ×3
- `vk-test: diag: sent 'regs' to the kernel (0)` and `mali: user: hakios-diag regs`, `mali: hakios regs (hakios-diag): ...` (including 8 lines for AS0 to 7)
- `mali: hakios-diag: GPU_CMD clean+invalidate of L2 and load/store caches completed`, `vk-test: diag [D3 ...]`
- `vk-test: diag [D4 ...]`, `[D5 new buffer bound GPU-uncached (leaf=2)]`, `mali: hakios-diag: memattr 0x4c4c4c4c9c4c8f4c (flush before: completed): 1 address spaces re-programmed, 0 failed`, `[D6 ...]`
- **`vk-test: diag verdict: v28 dispatch …, after the kernel flush …, again …, GPU-uncached …, memattr 0x8f … -> going on with: …`**
- If a fix is found, `vk-test: compute OK`, followed by the host pointer, graphics and bench lines (still MaliMetal).
- After that, idle every 10 seconds. A 600 s STOP and back to Android via PSCI.

If `mali: hakios-diag: ignored (boot-arg mali-diag=1 is not set)` appears, the boot argument was not passed.

## 5. Artifacts

| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v29.bin` sha256 **`5364a22f8ede737ca28764b46b98f5ed472ac846217e406a812e0e3ce8c6fa6a`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v29.img` sha256 `6b9c8e6947dec7cd75d9437a677224c21364351656604ccf2e6e347fba1ea10b` |
| verify_candidate | **ALL PASSED (72 items)** (`stage2b-out/verify_candidate-v29.txt`). Kernel field after inflation 47,467,200 B (limit 54,231,360) |
| payload | `stage2-out/payload-v29/payload.img` sha256 `d7273ac268d697ac80f98b4767c3ff8de123092ab2005c4e63b5256aa29804a8` (kernel inside `9be83d62…`, with the K-entry marker). fsck passed, ADT 0x130000000, trustcache identical to the v29 owner bundle |
| Kernel | `stage2-out/kernel-v29/kernel.macho` sha256 `0a9bf18ace5189dd8476db017b757839c2f35489d55b29bbd53413e9a5f127d3` (56,344,576 B) |
| owner trust bundle | `/root/stage2/rootfs-out/gpu-owner-trust-v29.bundle` sha256 **`3019152c0664bcdffd4c2cf11c20004cf41b7bb59071e55f8d460f08da07ef17`** |
| gpu-test | sha256 `27e4aded…`, cdhash `6019d13bf113ea53094ae5586b448deea76e4a76` (121,104 B) |
| libtiny / ICD | same as v28 (cdhash `9f2bf2ec…` / `f5287f1d…`) |
| gpu_files.inc | sha256 `2291938ac2b346647d2a28de8fe950d419d2adee925c8acd807d4a64727b1087` |
| Loader / FD | unchanged (`a9f7e4cd…`, FD v21 `ebc1608f…`) |
| Device repo | `913d82f` |

Logs: `/root/stage2/logs/140b-gpu-test-v29.log`, `140-kernel-v29.log`, `140d-payload-v29.log`, `stage2b-out/logs/88-candidate-v29.log`.

## 6. Risks for the review to look at (reviewer)

1. **Kernel side (risk of a hang)**: `hakios-diag memattr=` reconfigures, with `asEnable()` (LOCK, FLUSH_MEM, MEMATTR, UPDATE), an AS whose group is still sitting in a CSG slot (idle). A GPU_CMD flush is done before that. panthor does this only when assigning an AS. `asReady()` gives up after 100 ms, so there is no infinite wait, but if the AS stays stuck, later jobs time out (vk_test gives up after 20 s. The 600 s STOP remains).
2. **Kernel side**: `hakios-diag flush` issues GPU_CMD while the FW is running (the same values as `mali_clean_caches()` and m2b. It gives up after 200 ms).
3. **mali-coherency** is not written by default (and is not in v29's `g` either). If written, only before the L2 power-up.
4. **mali-diag=1 is only in `g`**. In the other entries the hakios-diag lines are only displayed.
5. **Continuing when a fix is found**: vk_test goes on to the rest of the MaliMetal tests (graphics, tiler. Heap OOM is not handled) for the first time. GPU faults and timeouts are expected to end with 20 s waits each. That init does not die (vk_test is a child process) is the same as v28.
6. The second buffer created in D5 is not released (it disappears when the device is destroyed).

## 7. Next (depending on the v29 result)

- D6 fixes it → make Ken-u/Mali's memattr panthor's non-coherent value (0x8f), and write patch 3 that makes `mali-coherency=31` the default (or also consider going the way of using ACE-Lite as in the DT and returning `selected_coherency = ACE_LITE` to PanVK).
- Only D5 fixes it → `mali-leaf=2` for the time being. For performance, work out the coherency setting (looking at the value of COHERENCY_ENABLE).
- Only D3 fixes it → the FW's FLUSH_CACHE2 is not taking effect. Consider a host-issued flush at job completion instead of `mali-postflush`.
- None fixes it → examine the shader cores (SHADER/STACK_READY in D2) and what PanVK v11 issues.

References: [panthor: Explicitly set the coherency mode (the default of COHERENCY_ENABLE is implementation dependent)](https://lkml.rescloud.iu.edu/2410.3/00989.html), [Fix of the GPU_COHERENCY_ACE[_LITE] definitions](https://lists.freedesktop.org/archives/dri-devel/2025-April/499547.html).
