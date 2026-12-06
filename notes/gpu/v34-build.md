# v34 build record (`m` takes the GPU out of DVFS_SLEEP and sets OPP 52 (502 MHz) / reduce the plugin's status log)

2026-12-02. The device was not touched. Nothing was pushed. The device repository commits are `91ee565` and `7ede811`, which took reviewer's review (CHANGES REQUIRED) into account (§2.5). On top of v33's `86984c9`. The artifacts (§4) are from `7ede811`. **Do not try this on the device until the re-review of the fixes is finished.**
Premise: run 1 of v33 (`logs/stage2b-v33-run1/RESULT.md`). With `m`, the lock screen and the home screen were composited on the GPU. However the GPU was at 26 MHz, and the pmsg ring lost its first half to the plugin's status log.

## 1. What changed

| File (device repository) | Content | Kind | Does it enter the boot path? |
|---|---|---|---|
| `package/Mt6897GpuPower.cpp` | Extends the processing of `hgpu-mhz` (`set_clock`): (1) **if DVFS_SLEEP, make it active with `CMD_ACTIVE_SLEEP_CONTROL` (7)** (only when the shared status +0xc8 `active_sleep_control` is not 0. Stop it with `hgpu-active=0`), (2) with `CMD_UPDATE_DEBUG_OPP_INFO` (11), make the GPUEB measure the real clock (fmeter), the PLL setting (con1) and the regulator voltage, and show them before and after, (3) after ACTIVE and COMMIT, watch the shared status every 10 ms for up to 300 ms, record all changes, and return to Mali's start once it settles, (4) for the OPP table query, show only the first reply and summarize the table in 1 line (v33 had 65 lines), (5) add power_count, active_count, con1_fgpu, regulator_vgpu (+0x6c) and active_sleep_control to the display, (6) safety conditions after reviewer's review (§2.5: the reply's command number must match, no COMMIT if measurement, ACTIVE or watching fails, checks of 2 % for the PLL and ±10 % for fmeter, no COMMIT for the same OPP) | **kernel (MT6897 glue, own)** | yes (inside `mali_start`, right after Mali's power-on) |
| `scripts/build-metal-plugin.sh` | Build-time patch `STATUS_GATE` (default 1). In the `statusThread` of the copy of `NativeMaliMetalPlugin.mm`, the 5 `status:` lines are printed only when they "differ from what the status line last printed" and "at least 60 s after the last display". The 10 s tick and the rest of the processing are unchanged | own (about 10 lines, build-time patch) | no (the plugin inside backboardd) |
| `board.toml` | The owner trust bundle pin changed to v34's (the plugin's new cdhash) | configuration | — |
| `scripts/v34-menu.sh` (new) | The same as v33-menu.sh; only `m`'s `hgpu-mhz=1` → `502` (the default MHZ) and `m`'s title differ. The `assert re.fullmatch(...)` (the MHZ form) that had been disabled by getting lost in an annotation in v33 was restored | configuration | — |

Outside the device repository: `/root/stage2/v34-kbuild.sh`, `stage2-out/payload-v34/mk-v34.sh`, `stage2b-out/fd/sources/92-candidate-v34.sh`, `docs/DRIVER_PROVENANCE.md` (3 lines), `artifacts/images/MANIFEST.md` (the v34 line, review pending).
**Not changed**: Ken-u/Mali (Mali.cpp and patches 1+2), gpu-test / libtiny / ICD (the cdhash is the same as v32), gpu_files.inc (`2dfc9007…`), Mesa, metal2vulkan, UniXNU itself, hakios-gpu-exec, BootWatchdogPolicy, the display diagnostics, the loader (`a9f7e4cd…`), the FD (v21 `ebc1608f…`). The titles and arguments of the 8 entries other than `m` (`g`, `u`, `t`, `o`, `p`, `i2`, `r`, `w`) are byte-identical to v33 (confirmed in mk-v34.sh).

## 2. GPU clock: what was examined

### 2.1 Why it was 26 MHz (DVFS_SLEEP)
- Reading in v33: `dvfs_state 0x20`. In `enum gpufreq_dvfs_state` of `gpufreq_v2.h`, **0x20 = `DVFS_SLEEP`**.
- `__gpufreq_active_sleep_control()` in `gpufreq_mt6897.c` (mt6897-devs, GPL, read only): when `GPU_PWR_ON` makes active_count 1, **it switches the GPU and STACK MUX to the PLL (`CLOCK_MAIN`) and clears `DVFS_SLEEP`**. When OFF makes it 0, it sets `DVFS_SLEEP` and returns the MUX to `REF_SEL` (`CLOCK_SUB` = the 26 MHz crystal). When on `CLOCK_SUB`, `cur_freq` becomes the value of `clk_sub_parent` (26000 kHz) → matches v33's `cur_fgpu 26000 kHz`.
- `__gpufreq_generic_commit_gpu()` in the same file: with `if (g_dvfs_state & ~key)`, **during DVFS_SLEEP it does nothing and returns success (0)**. That is, even with COMMIT as in v33, it would have shown "COMMIT result 0 (ok)" and the clock would not have changed.
- Table values (v33's 65 queries): OPP 0 = 1,400,000 kHz … OPP 64 = 265,000 kHz. Exactly the same as the source's `g_gpu_default_opp_table`. `cur_oppidx_gpu 64` can be read as "the PLL is set to 265 MHz, but the MUX is on the 26 MHz side".
- `gpufreq_active_sleep_control` (+0x1968) of the tablet's `mtk_gpufreq_wrapper.ko`: if the shared status +0xc8 (`active_sleep_control`) is 0, nothing is sent. If it is not 0 and in gpueb mode (.bss+0x38), it sends `{magic, 7, 0, 0, power, 0, 0, 0}` with `gpufreq_ipi_to_gpueb`, and it succeeds if the reply's +0x10 is not negative (the value is the active count). → v34 sends under the same condition and in the same form. On Android, we estimate the Mali driver (mtk's platform layer) calls this after power-on (the caller could not be confirmed in the source's sparse checkout). Ken-u/Mali's power-on (our `mt6897_gpu_power_on()`) is only POWER_CONTROL, so the GPU stayed asleep.
- The source's `GPUFREQ_ACTIVE_SLEEP_CTRL_ENABLE` is 0, but the tablet's FW sets DVFS_SLEEP, so we think it is enabled in the tablet's FW (the value of +0xc8 is displayed for the first time in v34. If 0, nothing is sent and only logged).

### 2.2 What is needed on the AP side (clock MUX, MFG PLL, regulator, ceiling / floor)
- `__gpufreq_pdrv_probe()`: **in gpueb mode, after `__gpufreq_init_platform_info` (register mapping) and `__gpufreq_init_pmic` (only `regulator_get_optional` to get vgpu / vsram; no enable and no voltage setting), "only init reg/pmic/fp in EB mode" skips the clk initialization, the MTCMOS, the OPP table and the setting of the first OPP**. The MUX, the MFG PLL and the voltage are held by the GPUEB's FW. There is no procedure in which the AP prepares the clocks in advance.
- The tablet wrapper's `gpufreq_commit` (+0x1afc): only checks the target (>2 is EINVAL, 0 becomes 1 since dual-buck=0), and does not check the DVFS state or the ceiling. The ceiling / floor (gpuppm) are also inside the GPUEB in gpueb mode. v33's `ceiling 0 floor 64` means "any of OPP 0 to 64 is fine" (no restriction), and we think COMMIT is accepted even if the AP does not send SET_LIMIT.
- `CMD_UPDATE_DEBUG_OPP_INFO` (11): the wrapper's +0x2608 only sends `{magic, 11, 0…}`. The FW side (the source's `__gpufreq_update_debug_opp_info`) writes `cur_con1_fgpu` (+0x4c, the PLL setting), `cur_fmeter_fgpu` (+0x54, the measurement) and `cur_regulator_vgpu` (+0x6c; corrected in reviewer's review: +0x68 is `cur_vsram_stack`. `__gpufreq_update_debug_opp_info` +0x5594 of the tablet's `mtk_gpufreq_mt6897.ko` writes to +0x6c) if the power is on. It runs every time Android reads `/proc/gpufreqv2/gpufreq_status`, a read-only path. v33's fmeter was 0 because this was not sent.

### 2.3 The OPP chosen: **OPP 52 (502 MHz)**, `hgpu-mhz=502`
- With a medium frequency (about 550 MHz) as the target, we chose the **sign-off point** just below it (52, among the 0, 16, 36, 52 and 64 marked "sign off" in `gpufreq_mt6897.h`). A sign-off point is a point whose voltage was determined by measurement, and the OPPs between them are interpolated. For the first DVFS we want a verified point.
- Not the fastest (1400 MHz, 0.9 V): to avoid the dangers of heat and power (cpus=1, 600 s, no fan), and first confirm only "whether COMMIT works". Even 502 MHz is about 19 times 26 MHz.
- The voltage is decided by the GPUEB FW's table. The source's table (OPP 52 is 57500 = 0.575 V) differs from the FW's table (on the real device in v33, OPP 64's vgpu was 60000 and the source says 50000), so it is not written as an expected value. POSDIV is 4 in the source (8 for OPP 64).
- The way of choosing "the fastest at or below M MHz" is unchanged from v33. If the table is the same as v33's, 502 → OPP 52.

### 2.4 Order of processing (`m`, `hgpu-mhz=502`)
1. POWER_CONTROL(on) and the MFG1 check (the same as v24 to v33).
2. The 2 `opp before` lines.
3. Query the OPP table 65 times (show only the first reply) → `K-gpu: opp table: 65 OPPs, OPP 0 1400000 kHz .. OPP 64 265000 kHz`.
4. `UPDATE_DEBUG_OPP_INFO` → `opp measured before` (if fmeter is 26000, the MUX is on the sub side). **If this fails, the clock is not changed at all.**
5. When dvfs_state has DVFS_SLEEP: if `hgpu-active=0` or +0xc8 is 0, **finish without ACTIVE or COMMIT**. Otherwise, if con1_fgpu (the PLL setting) is more than 2 % higher than the frequency in the table for cur_oppidx, finish (do not put the MUX on a PLL faster than the present voltage. If con1 is 0, only log and continue) → `ACTIVE_SLEEP_CONTROL(on)` (finish if there is no reply / the cmd does not match / negative) → `opp watch active` (until DVFS_SLEEP is gone and stays so for 50 ms, up to 300 ms. **Finish if it does not settle**) → `opp measured active` (finish on failure. Finish if DVFS_SLEEP remains, or fmeter is not within ±10 % of con1_fgpu. Here fmeter should be near 265000).
5b. If the chosen OPP is the same as the current cur_oppidx, do not COMMIT (`MHZ=265` is ACTIVE only).
6. COMMIT (OPP 52) → `opp watch commit` (until cur_oppidx 52, cur_fgpu 502000 and no DVFS_SLEEP stay for 50 ms, up to 300 ms) → `opp after` → `opp measured after` (if fmeter is near 502000, it really went up).
7. Mali's start (`mali: clock probe: … MHz` was 18 MHz in v33. **If it went up, it should be around 350 MHz, about 19 times**. We think the 26:18 ratio remains as is because of the difference in the counter's reference).

Upper bound on busy waiting: table 65 × about 0.13 ms, each IPI's timeout (500 ms / 2 s), watching 2 × 300 ms. If all goes well, about 0.2 s in total.

### 2.5 Fixes after reviewer's review (CHANGES REQUIRED on 91ee565)
1. The offset of regulator_vgpu from +0x68 → **+0x6c** (+0x68 is `cur_vsram_stack`).
2. The result of `watch("active")` was not examined: no COMMIT if it does not settle, DVFS_SLEEP remains, or fmeter is outside ±10 % of con1_fgpu. Before ACTIVE, if con1_fgpu is more than 2 % higher than the frequency of cur_oppidx, do not send ACTIVE (if con1 is 0, only log). With `hgpu-active=0` or +0xc8 = 0, no COMMIT either (before, it COMMITed while still in SLEEP).
3. `send()` requires the reply's word 1 to match the command number sent (in v33's log, cmd 0, 1 and 6 are like this). It rejects the reply of a different command that arrived late (for example, reading cmd 11's word 4 = 0 as ACTIVE's success). If `measured before` fails, the whole clock change is abandoned.
4. (Optional, done) Do not COMMIT if the chosen OPP is the same as the current OPP.
5. Do not write the voltage expectation (0.5 → 0.575 V) (the FW's table differs from the source).
OPP 52 stays as is.

## 3. Log volume: what was examined

- MaliMetal's (`ed4d549`) `statusThread` (`NativeMaliMetalPlugin.mm:368-421`) is a fixed `sleep(10)`, and there is **no** boot argument, environment variable or plist to change the interval or output (confirmed in the `bootArgValue` list and `getenv`). Lines go `mlog` → Ken-u/Mali's MALI_LOG → the kernel's `printf("mali: user: …")` → pmsg.
- The first `status:` line (`native_bridge_metal_status`) has only count counters and the last problem's sentence, with no time. While the screen is stuck it is the same string (in v33, the same c12 block appeared dozens of times).
- **The method adopted**: with a build-time patch to `build-metal-plugin.sh` (the same style as v32's setenv), the 5 `status:` lines are printed only when "the status line differs from what was last displayed and at least 60 s have passed". The first block (about 10 s after device ready) appears as before. Changes appear within 60 s at the latest. The other processing (`printMessageKinds`, telemetry reads, the first 3 ticks' `logFramebufferChoice` / `clearDeepFramebuffer`) is unchanged every tick. With `STATUS_GATE=0` the plugin can be built with the original behavior.
- **The idea of enlarging the pmsg zone is not adopted**: pmsg is the last zone (0x480f0000 to 0x48170000, 0x80000 B) of Android's ramoops area (0xe0000 B from 0x48090000, `docs/PSTORE_ANALYSIS.md`), with no margin behind it. To widen it, the reserved memory (DT / LK) must be changed, and LK's write-back of expdb is also fixed at 0xe0000 B. It enters the boot path, so it is not possible.
- Side effect: the plugin's cdhash changes (`6774a996…` → `452009e3…`), so the owner trust bundle and the add-on are also new. The cdhashes of gpu-test, libtiny and the ICD are the same as v32 (`49ec9d08…`, `9f2bf2ec…`, `f5287f1d…`). gpu_files.inc stays `2dfc9007…`.

## 4. Artifacts

| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v34.bin`  sha256 **`fc7583cb9ed3f2ab614aaba996b164c611e5cfce2b0a87c7c1e9fb00094e8e84`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v34.img`  sha256 `d886eb03e8377b06b3f99cf2cd1c7c3fc1c2c2f38cf7529b9a53889ca82758ea` (31,793,152 B) |
| verify_candidate | **ALL PASSED (72 items)** (`stage2b-out/verify_candidate-v34.txt`). Kernel field after expansion **53,285,152 B** (limit 54,231,360, 946,208 B left) |
| payload | `stage2-out/payload-v34/payload.img`  sha256 `34e325649ac86d64c77cfcd12af9693f80652147cae116e5f4328278db005c89`. Contents 63,292,736 B, **free space 2,754,048 B** (passed UniXNU's 95 % check). Kernel inside `be038f51…` (with the K-entry marker). The add-on and the trust cache match byte for byte, GpuAddon in the ADT, darwinboot-memory-size 0x130000000. `default = "m"`, `m` 876 B, the other 8 entries identical to v33 (`u` 985 B) |
| Kernel | `stage2-out/kernel-v34/kernel.macho`  sha256 `40bca986a8e66add6cbc94a739f1345d4e7ab6238dbb7563f598770920d5d88d` (52,269,056 B, the same size as v33). Confirmed the strings `K-gpu: opp: ACTIVE_SLEEP_CONTROL(on) result`, `K-gpu: opp watch %s: settled`, `K-gpu: opp table: %d OPPs`. gpu_files.inc `2dfc9007…` (unchanged) |
| Plugin | NativeMaliMetal 9,823,264 B (the same size as v32), cdhash **`452009e339f9f314d01cec322162300c15575aaa`** (v32 `6774a996…`), sha256 `e313c75e…`. Bridge `169629ea…` |
| GPU add-on | `/root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon`  sha256 `db6d33153dee36db839a1cb39a4461864a46004acfdfc289b15bcbce5c36b311` (9,898,904 B, 3 files) |
| owner trust bundle | `/root/stage2/rootfs-out/gpu-owner-trust-v34.bundle`  sha256 **`64336358afa90aad89a552e9de4fee6ea4959c17a9b300568b4422f0cc0f4273`** (gpu-test `49ec9d08…`, libtiny `9f2bf2ec…`, ICD `f5287f1d…`, plugin `452009e3…`). Pinned in board.toml |
| Loader / FD | unchanged (`a9f7e4cd…`, FD v21 `ebc1608f…`) |

Logs (UniXNU-Build): `/root/stage2/logs/146a-metal-plugin-v34.log`, `146b-gpu-test-v34.log`, `147-kernel-v34.log`, `147d-payload-v34.log`, `stage2b-out/logs/92-candidate-v34.log`.

## 5. Logs expected in the run (`m`, only once after the review)

1. `UNIXNU: boot: entry 'm' (HakiOS v34 GPU COMPOSITING: …)`
2. `K-gpu: MFG1 up and kept on` → `K-gpu: opp before: … dvfs_state 0x20` and `K-gpu: opp before: power_count 1 active_count 0 con1_fgpu … active_sleep_control N`
3. `K-gpu: cmd 1 reply …` (1 line) → `K-gpu: opp table: 65 OPPs, OPP 0 1400000 kHz .. OPP 64 265000 kHz`
4. `K-gpu: cmd 11 reply …` → `K-gpu: opp measured before: … fmeter 26000 kHz …` (estimate)
5. `K-gpu: cmd 7 reply …` → `K-gpu: opp: ACTIVE_SLEEP_CONTROL(on) result 1 (ok, active count)` → `K-gpu: opp watch active +… us: … dvfs_state 0` → `settled` → `K-gpu: opp measured active: … cur_fgpu 265000 kHz fmeter ≈265000 kHz …`
6. `K-gpu: opp: committing OPP 52 (502000 kHz) for hgpu-mhz=502` → `K-gpu: cmd 8 reply …` → `COMMIT result 0 (ok)` → `opp watch commit … cur_oppidx_gpu 52 cur_fgpu 502000` → `settled` → `opp after` → `opp measured after: … fmeter ≈502000 kHz …` (the voltage value depends on the FW's table)
7. `mali: clock probe: … = X MHz` (v33 was 18)
8. After that it is the same as v33 (`device ready`, `K-disp:`, `K-fb:`). The `mali: user: status:` block appears only the first time, and at most once a minute when there is a change. **The plugin's loading lines and the early thumbnails should remain in pmsg.**

### Verdict

| What is seen | How to read it |
|---|---|
| fmeter goes 26000 → near 265000 at active, near 502000 at commit, and the clock probe rises well above 18 | **The clock went up.** See whether the drawing time (the K lines' GPU time, 11–40 ms in v33) shrinks |
| `active_sleep_control 0` and ACTIVE is not sent | The FW has active/sleep control disabled although it sets DVFS_SLEEP. COMMIT is not sent either (because the GPUEB would skip it). Next is another approach (investigating `FIX_TARGET_OPPIDX` and so on) |
| ACTIVE's reply is negative or absent | No COMMIT (log only). The GPU stays at 26 MHz and behaves like v33 |
| COMMIT result 0 but cur_oppidx stays 64, `watch commit` is NOT settled | The DVFS state (other bits of dvfs_state) or the ceiling is in effect. Record the values |
| fmeter rose but the clock probe does not change | Suspect Mali's way of counting (the counter's reference) |
| GPU faults or jobs hang (a sign of insufficient voltage) | 502 MHz does not suit. Lower `hgpu-mhz`, or revert to v33's behavior with `hgpu-active=0` (a change of the menu arguments only) |

## 6. Risks and what the review (reviewer) should look at

**Kernel / things that may hang**
1. **`CMD_ACTIVE_SLEEP_CONTROL(on)` is a command sent for the first time.** The GPUEB switches the MUX to the PLL (on Android this is a normal path that happens nearly every frame). The PLL should already be set to OPP 64 (265 MHz), but if the FW switches without checking that, it may ride on an unset PLL (we estimate the FW's init has set the OPP: cur_oppidx_gpu 64). It is sent only under the same condition as the wrapper (+0xc8 ≠ 0). IDLE (off) is never sent, so the GPU stays active the whole run (more power).
2. **COMMIT really takes effect for the first time**: voltage and frequency change (the voltage value is decided by the FW's table, which differs from the source's table, so no expected value is written). The voltage is decided by the GPUEB per OPP (the same as Android's DVFS). In v33, COMMIT should have done nothing because of DVFS_SLEEP.
3. **`CMD_UPDATE_DEBUG_OPP_INFO` is also a first**: the FW uses fmeter (the clock meter register). On Android it is a read-only path called repeatedly from procfs.
4. All waits are busy (`IODelay`). Watching is up to 300 ms × 2, and IPI timeouts are 500 ms / 2 s. Since `cpus=1`, other threads hardly run in the meantime (the same place as v33's 65 queries). At worst it returns in about 5 s.
5. The new offsets of the shared status (+0x1c, +0x2c, +0x4c, +0x6c, +0xc8) are values counted from the source's structure. +0x44, +0x54, +0x5c, +0xac, +0xc4, +0xcc and +0xd0 were confirmed with the wrapper's getters and the real-device values of v24 to v33, and the new ones lie between them. +0xc8 also matches the offset read by the wrapper's `gpufreq_active_sleep_control` (+0x199c `ldr w8, [x8, #0xc8]`).
6. Heat: 502 MHz, 600 s. The GPUEB's thermal management is left to the FW (unconfirmed).

**Other than the kernel**
7. The plugin's change is only the display condition of `statusThread` (inside backboardd). The `static` variables are touched only by this thread. The cdhash changed, so the trust bundle and the add-on also change (byte match confirmed in mk-v34.sh).
8. Length of the boot arguments: `m` 876 B (limit 1000).

## 7. What remains
- One run on the device (after the review).
- If the drawing speed is not enough, raise the OPP after the review (a change of `MHZ=` only). DVFS (switching according to load) is not included.
- The problem of white widgets and a black wallpaper (an issue from v33, not started).
