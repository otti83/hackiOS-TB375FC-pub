# v33 build record (new default entry `m`: let backboardd / SpringBoard composite on the GPU through the Metal plugin)

2026-12-02. The device was not touched. Nothing was pushed. The device repository commit is `3856b76` (on top of v32's `bce8445`). **Do not try this on the device until the review (two independent reviewers) is finished.**
The plan is `metal-stage-plan.md` §5 (the `u`-type stage). The Metal plugin's self-test passed in v32's `g` (`logs/stage2b-v32-run1/RESULT.md`), so this is the next step.

## 1. What changed

| File (device repository) | Content | Kind | Does it enter the boot path? |
|---|---|---|---|
| `scripts/v33-menu.sh` (new) | New entry `m` (default). From `u`'s arguments, remove ` mali=2` and `sheng-disable-jobs=…` (the 4 wallpaper posters), change `sheng-lite=1` to `sheng-lite=2`, and add ` mali=8 mali-metal=1 sheng-gpu-addon=1 mali-sched-wait=2 mali-oom=1 mali-ycbcr-filter=device hgpu-mhz=700` (875 B, limit 1000). The titles and arguments of `g`, `u`, `t`, `o`, `p`, `i2`, `r` and `w` are byte-identical to v32 (confirmed in mk-v33.sh) | configuration | — |
| `patches/tools/hakios-gpu-exec.c.inc` → `patches/xnu/hakios-gpu-exec.patch` | **backboardd's preferences (port of evb10-gpu-prefs)**. When launchd is init (without `hakios-gpu-exec`) and `sheng-gpu-addon=1` and `mali-metal=1`, and Data is mounted, write `CAEnableDeepFramebuffer` / `CAEnableFramebufferCompression` / `CAEnableIOSurfaceCompression` = false to `Library/Preferences/backboardd.plist` (0600) of mobile (501) and root every time. `.GlobalPreferences.plist` is written, only when it does not contain `CAEnableDeepFramebuffer`, with the same keys + `AppleLanguages en` / `AppleLocale en_US`. Stop it with `hakios-gpu-prefs=0`. One-line output `hakios-gpu: prefs: …` | **kernel (file writes before boot)**. Port of UniXNU-evb10 `8ae5c74` | yes (right before launchd's exec) |
| `package/Mt6897GpuPower.cpp` | **GPU clock**: `hgpu-mhz=M`. Right after the Mali power-on succeeds, ask the GPUEB for the OPP table with `CMD_GET_FREQ_BY_IDX` (1), and set the fastest OPP at or below M MHz with `CMD_COMMIT` (8, TARGET_GPU). The shared status (cur_oppidx_gpu, opp_num_gpu, cur_fgpu, fmeter, vgpu, ceiling / floor, dvfs_state) is shown before and after. A failure only goes to the log, and the GPU keeps running at its original clock | **kernel (MT6897 glue, own)** | yes (inside `mali_start`, the late display probe) |
| `package/BootWatchdogPolicy.c` | `sheng-lite=2` = the lite list + 4 wallpaper posters (so that `m` fits within 1000 bytes, in place of the 200 bytes of `sheng-disable-jobs=`). The contents of `disabled.plist` come out in the same order as `u`'s `sheng-lite=1` + `sheng-disable-jobs=…` | kernel (file writes before boot, existing path) | yes (the `sheng-lite=1` path is unchanged) |
| `package/LegacyDisplayProbe.cpp` | Right after the display's CPU copy, call Ken-u/Mali's `mali_fence_done(nullptr, ~0u)` and only count whether backboardd's GPU queue still had work (pending / idle / unknown) (does not wait) | kernel (display work loop, diagnostics) | yes (once per copy, the lock is try-only) |
| `package/Tb375fcTouchDiag.cpp` | Before each shot of the thumbnails (`K-fb:`), one `K-disp:` line (accepted / rejected swaps, size and format of the rejected surface, transfers, retires, number and time of copies, the GPU counts above) | kernel (diagnostics, the `hfb` thread) | no (a thread from 230 s on) |

Outside the device repository: `/root/stage2/v33-kbuild.sh`, `stage2-out/payload-v33/mk-v33.sh`, `stage2b-out/fd/sources/91-candidate-v33.sh`, `docs/DRIVER_PROVENANCE.md` (3 lines), `artifacts/images/MANIFEST.md` (the v33 line, review pending).
**Not changed**: Ken-u/Mali (Mali.cpp and patches 1+2), the Metal plugin and add-on (v32's `320bc067…` as is), the owner trust bundle (v32's `1fc13cdd…`), gpu_files.inc (`2dfc9007…`), Mesa / ICD, UniXNU itself (including GopFramebuffer), the loader, the FD (v21).

## 2. Findings for each item of the request

### 2.1 Mali level of `m`
Ken-u/Mali's `m1()` (Mali.cpp:2007-2025): with `mali>=6`, m3 (6, 7); `7` runs m3b after m3; `8` does `serviceCreate()` → `serviceRegister()` **without m3 / m3b**. `serviceRegister()` reads `mali-metal` and does `publishAccelerator()` (AGXAccelerator). As in EVB10, `mali=8` was used.

### 2.2 The mmap grant when launchd is init (confirming the v31 design)
`hakios_gpu_exec_prepare()` is called on the first call of `load_init_program_at_path()` **regardless of the arguments** (a hook in kern_exec.c), and with `sheng-gpu-addon=1` it decides `hakios_gpu_addon_ready` (zzy stage ≥ 3, file count > 0, failures 0). It is the same without `hakios-gpu-exec`. `hakios_gpu_init_override()` does nothing since exec_ready is 0, and does not close the add-on's grant (v28's "close" is only for the exec directory). The mmap() hook calls `hakios_gpu_mmap_grant()` only when MAC denied, and allows it if the path is in the bundle. → **It also works for launchd's children (backboardd and so on). No code change was needed.**

### 2.3 List of sandbox grants
Mali.cpp's defaults are enough (no boot argument needed):
- MaliService (default of `mali-grant`): `gpu-test,backboardd,iconservicesagen,Preferences,SpringBoard,PosterBoard,WidgetRenderer_D,AegirPoster,…,UnityPosterExten`
- AGXAccelerator (default of `mali-plugin-grant`): the same list minus gpu-test
- The plugin's `clientProcess()` (MaliMetal `NativeMaliMetalPlugin.mm:1663`): SpringBoard, PosterBoard, WidgetRenderer_D, the poster extensions, iconservicesagent, Preferences. backboardd is treated separately (the server). Names are compared on 16 characters.

### 2.4 backboardd's preferences
UniXNU itself and our kernel have no mechanism to write backboardd.plist (UniXNU-sheng put it in the Data seed with `scripts/add-gpu-plugin-data.py`. Our seed has a fixed sha256, and changing it would affect the Data of every entry). EVB10's `evb10_gpu_prefs_write` (`evb10-userland-mounts.c.inc:1973-2059`) was moved as is on top of `hakios_gpu_ensure_dir` / `hakios_gpu_write_bytes`, which were already ported from the same file in v27 (`evb10_file_has_text` was also ported, with only the name changed). The plugin itself also turns compression off with `CA_DISABLE_FRAMEBUFFER_COMPRESSION=1` and `CFPreferencesSetAppValue`, but the deep framebuffer is read at process start, so the file is needed first (EVB10's note, the plugin's `logFramebufferChoice`).
GopFramebuffer's `validateSwap` accepts only BGRA ('BGRA', '&BGA') and 'RGhA'. The deep 'b3a8' (2 planes) is rejected (evb10 gpu24).

### 2.5 Display synchronization (issue 2)
**The TB375FC path**: backboardd → IOMobileFramebuffer swap → UniXNU GopFramebuffer `NativeLegacyDisplay::validateSwap` → `kickSwapQueue` / `kickOnce` → (`sheng-dpu-scanout=2` direct scanout is only for Qualcomm's DPU and cannot be used by us) → **CPU copy** (`native_legacy_copy_pixels`, read through a cacheable mapping and written to the GOP's 0xfc16f000) → `finishTransfer` → retire.
- UniXNU's GPU fence wait (`gpuWrote()`, the weakly referenced `native_adreno_fences(_detail)`) is **called only in the direct scanout branch**. The CPU copy branch does not wait for fences (the comment also says "the owned GPU instrument completes its work before submission"). So even if we implement the Adreno functions for Mali, nothing happens in our path.
- EVB10's `mali_fence_take` / `mali_fence_done` are used by EVB10's own Evb10Display (VOP) and are not in GopFramebuffer. To make it wait before the CPU copy, UniXNU's NativeLegacyDisplay.cpp must be changed (a form that retries with the work loop's timer, about 40 lines. It changes a shared UniXNU component, so it is not small).
- **The method adopted (reuse without changing the kernel)**: MaliMetal's `mali-sched-wait=2` (`NATIVE_METAL_SCHED_WAIT=2`). The plugin also delays backboardd's own command buffers' "scheduled" until the GPU completes. QuartzCore issues the swap after receiving scheduled, so by the time the swap arrives the GPU has finished drawing. The effect was confirmed in MaliMetal's real-device record on the Orange Pi 5 (d33 / d34 in `docs/notes.zh-CN.md`: all 10 sheets normal, the display fence's "GPU not done at submit" 1045/1060 → 21/810).
- **Diagnostic**: at each copy, count the state of backboardd's queue with `mali_fence_done(nullptr, ~0u)` and print it in `K-disp:`. Even when pending is high, it may be in the middle of drawing the next frame, so read it as "an upper bound on the race".
- Option held back (after the review): insert a wait of the same form as `gpuWrote()` before NativeLegacyDisplay's CPU copy, calling `mali_fence_take/done` instead of `native_adreno_fences_detail` (a UniXNU-side change. If it goes upstream, in UniXNU's style).

### 2.6 GPU clock (issue 3)
v32's record: `K-gpu: shared memory after INIT: +0 babadada …`, `mali: clock probe: … = 18 MHz`.
- The tablet's `mtk_gpufreq_wrapper.ko` was re-read. `gpufreq_commit` (+0x1afc): `target > 2` is EINVAL, and `target == 0` becomes TARGET_GPU (1) because `dual-buck` (the DT's gpufreq-wrapper, `.bss+0x78`) is 0. The message is `{magic, 8, target, 0, oppidx, 0, 0, 0}`; success is IPI 0 and the reply's +0x10 (return_value) 0. `gpufreq_get_freq_by_idx` (+0xf90): `{magic, 1, target, 0, oppidx, …}`, and the reply's +0x10 is kHz.
- Shared status (`struct gpufreq_shared_status` in `gpufreq_v2.h`): +0x00 magic (0xBABADADA = `GPUFREQ_MAGIC_NUMBER`, matching v32's real-device value), +0x04 cur_oppidx_gpu, +0x0c opp_num_gpu, +0x10 opp_num_stack (the value v24 to v32 displayed as "opp_num"; since dual-buck=0, 0 is normal), +0x44 cur_fgpu, +0x54 fmeter, +0x5c vgpu, +0xac/+0xb0 ceiling/floor, +0xcc dvfs_state, +0xc4 power_control, +0xd0 shader_present. Confirmed with the wrapper's getters (`gpufreq_get_opp_num` +0xf48 reads +0xc, `get_cur_freq` +0x9b4 reads +0x44, `get_cur_oppidx` +0xe7c reads +0x4, `get_cur_volt` +0xa80 reads +0x5c, `get_dvfs_state` +0x200 reads +0xcc).
- This is a small extension that only adds 2 commands to our `send()`, so it was **implemented** (`hgpu-mhz`, 700 in `m`). The voltage is decided by the GPUEB per OPP (the same path as Android's DVFS).
- What is unknown: (1) The reason for 18 MHz (is it the GPUEB's default OPP, or is it because something that the AP-side `mtk_gpufreq_mt6897.ko` probe sets up (the MFG max clock etc.) is missing). In the latter case, even if COMMIT succeeds, fmeter and Mali's clock probe will not rise. The log can distinguish (§4). (2) The GPUEB's thermal management. We expect it not to be a problem for a single 600 s run.

## 3. Artifacts

| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v33.bin`  sha256 **`51baeb0df2dbcb8bb6742ac7781a15b27192d95c9dfe7e47175d03de14d3a9a6`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v33.img`  sha256 `ba1420c5aae8e76e80fd10dd86cce5f532e324774a11d78129ac0d44ea9c93ad` (31,784,960 B) |
| verify_candidate | **ALL PASSED (72 items)** (`stage2b-out/verify_candidate-v33.txt`). Kernel field after expansion **53,278,304 B** (limit 54,231,360, 953,056 B left) |
| payload | `stage2-out/payload-v33/payload.img`  sha256 `a7cc86459875ff5d01c788baa67f1ef63662ee51e859ea669cbca14561c821af`. Contents 63,292,824 B, **free space 2,754,048 B** (passed UniXNU's 95 % check). Kernel inside `cb898dc0…` (with the K-entry marker). The add-on (`320bc067…`) and the trust cache (v32's owner bundle) match byte for byte, GpuAddon in the ADT, darwinboot-memory-size 0x130000000. `default = "m"`, `m` 875 B, 8 entries identical to v32 (`u` 985 B) |
| Kernel | `stage2-out/kernel-v33/kernel.macho`  sha256 `333fbc56f2c037577203a80779774f41f881cfa539b5883ad62b4b4eb4a65a95` (52,269,056 B. 16,384 B larger than v31). Confirmed the strings `hakios-gpu: prefs: backboardd.plist`, `K-gpu: opp: committing OPP`, `K-disp: shot` and the contents of `lite_posters` |
| Loader / FD | unchanged (`a9f7e4cd…`, FD v21 `ebc1608f…`) |

Logs (UniXNU-Build): `/root/stage2/logs/145-kernel-v33.log`, `145d-payload-v33.log`, `stage2b-out/logs/91-candidate-v33.log`.

## 4. Logs expected in the run (`m`, only once after the review)

In order:
1. `UNIXNU: boot: entry 'm' (HakiOS v33 GPU COMPOSITING: …)`
2. `K-gpu: … MFG1 up and kept on` → `K-gpu: opp before: cur_oppidx_gpu … opp_num_gpu N cur_fgpu … kHz fmeter … kHz …` → N lines of `K-gpu: cmd 1 reply …` → `K-gpu: opp: committing OPP i (f kHz) for hgpu-mhz=700` → `K-gpu: opp: COMMIT result 0 (ok)` → `K-gpu: opp after: … cur_fgpu f kHz fmeter …`
3. `mali: clock probe: … = X MHz` (**if larger than 18, the clock went up**)
4. `mali: service "MaliService" registered …` → `mali: metal: AGXAccelerator (an IOAcceleratorES) registered …` (no m3 / m3b lines)
5. `hakios-gpu: addon: 3 files (written 0, unchanged 3, failed 0, …) … stage 4 status 2: mmap grant for … open`
6. `hakios-gpu: prefs: backboardd.plist (deep framebuffer and compression off) for mobile and root: 0 failure(s), …`
7. `sheng bring-up watchdogd launch policy: 0`
8. After launchd: `mali: connection opened by backboardd`, `mali: user: metal: bundle loaded in backboardd (pid …)`, `mali: user: metal: plugin in backboardd (pid …), accelerator port …`, `mali: user: qc open: … pref bits …`, `mali: user: metal: +… ms, opening …/libvulkan_panfrost.dylib with cache …`, **`mali: user: metal: device ready, handing it to the discovery (… ms)`**
9. Other processes: `mali: connection opened by SpringBoard` and so on, `mali: user: [SpringBoard] metal: plugin in SpringBoard …`
10. `hakios-gpu: addon: mmap granted for /System/Library/Extensions/NativeMaliMetal.bundle/…` (only when MAC denied)
11. backboardd's status line `mali: user: status: …` (the plugin's statusThread)
12. From 230 s on: `K-disp: shot …` and the `K-fb:` thumbnails, `K-touch5: synthetic swipe` at 240 s and 360 s

## 5. Judging whether it was composited on the GPU

| What is seen | Verdict |
|---|---|
| `device ready` in 8 appears in backboardd, `K-disp:`'s accepted and copies keep growing, rejected is 0 (or does not grow), and the thumbnails show the lock screen → the home screen after the swipe | **Composited on the GPU** |
| Neither backboardd's `bundle loaded` nor `connection opened by backboardd` appears, yet the screen shows | Still software rendering (Metal discovery does not see the AGXAccelerator, or the plugin cannot be loaded). Look at the mmap grant in 5, `dlopen` failures, and the IOGPUFamily lines |
| `no device` | The plugin loaded but metal2vulkan / PanVK cannot create a device (compare with v32's self-test) |
| `K-disp:`'s rejected grows, format `62336138 'b3a8'` planes 2 | backboardd chose the deep framebuffer: the prefs in 6 are not taking effect (look at the global preferences, `qc open`'s pref bits) |
| rejected grows, and the format is a value other than 'RGhA' | A format GopFramebuffer does not accept. Record the value |
| accepted grows but copies does not, or `transfers`' last status is not 0 | A display-side copy failure (the `DISPLAY COPY FAILED` line) |
| Black rectangles or half-drawn content in the thumbnails, `K-disp:`'s pending is close to copies | Possible display race (`mali-sched-wait=2` not effective) → the option held back in §2.5 |
| The thumbnails do not change (stay on the lock screen), copies stops growing | Drawing is too slow / stopped: the MHz of `mali: clock probe`, the `status:` lines; `hakios-diag` is disabled in `m` |
| backboardd crashes (an `exception` line) → panic after 5 seconds | Known behavior from the MaliMetal notes. panic → PSCI returns to Android |

The thumbnail PNGs are made with `tools/fbshot.py` (from the `K-fb:` lines).

## 6. Risks and what the review (reviewer) should look at

**Kernel / boot path / things that may hang**
1. `hgpu-mhz` in `Mt6897GpuPower.cpp`: for the first time, DVFS commands are sent to the GPUEB (voltage and frequency change). Waits are cut off at 500 ms (query) and 2 s (COMMIT). If the GPUEB does not reply and stops accepting the next IPI, the later Mali start should only be delayed and not hang (Mali's power is already on). The shape of the reply (+0x10) comes from the wrapper's disassembly. Entries without `hgpu-mhz` (`u`, `g` and so on) do nothing.
2. The prefs in `hakios-gpu-exec.c.inc`: files are written to Data right before launchd's exec (mkdir, O_TRUNC writes, fsync, reads up to 64 KiB). Failures are only counted. **`.GlobalPreferences.plist` is overwritten if the key is absent, and the language goes back to en / en_US** (the same as EVB10). The files remain on the persistent Data, so a boot of `u` after `m` also makes backboardd not use the deep framebuffer (should have no effect with software rendering).
3. `sheng-lite=2` in `BootWatchdogPolicy.c`: the contents of `disabled.plist` are the same as `u`'s. They fit in `policy[2048]` (the same size works in `u`).
4. `LegacyDisplayProbe.cpp`: `mali_fence_done()` at every copy of the display work loop (only `IOLockTryLock(gLock)`, no waiting, only reads the group table). If there is no gLock, as with `mali=2`, it just returns -1.
5. `m`'s boot arguments: for the first time with launchd running, `mali=8`, `mali-metal=1` (loading IOGPUFamily) and `sheng-gpu-addon=1` (mounting the add-on) are used. `mali-oom=1` (used in `g` for v30 to v32, a 2 ms thread call).
6. This is the first time backboardd draws on the GPU. It will hit unverified paths of PanVK v11 (Mesa treats it as "broken") (IDVS, blending, texture formats, YCbCr). If backboardd crashes from a GPU fault or a hung job, the display backend panics after 5 seconds (EVB10's record in the MaliMetal notes) → panic → PSCI returns to Android.
7. `cpus=1` (the same as `u`): the translation layer's (metal2vulkan) encoding and shader compilation (no cache on the first start) compete for one CPU. The lock screen may take longer to appear than with `u`. It may hit RunningBoard's timeout (about 5 s).
8. The run ends by itself with the 600 s STOP and PSCI (the same as `u`; `hakios-stall=45`).

**Other**
- Length of the boot arguments: `m` 875 B (limit 1000).
- Sizes of the payload and the expanded kernel field: §3.

## 7. What remains
- One run on the device (after the review).
- GPU clock: if COMMIT has no effect, look into what the AP-side `mtk_gpufreq_mt6897.ko` probe sets (the MFG PLL / max, the equivalent of `__gpufreq_init_clk`).
- Display synchronization: the option held back in §2.5 (if needed).
- Known issues in the MaliMetal notes (SplashBoard's old snapshot `mali-snapshots`, the wallpaper HEIC and so on).
