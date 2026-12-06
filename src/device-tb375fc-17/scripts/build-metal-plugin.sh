#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# HakiOS v31/v32 (plan notes/gpu/metal-stage-plan.md, step A; v32: notes/gpu/v32-build.md): Ken-u/MaliMetal ed4d549's Metal plug-in for the TB375FC, built with the GPU
# pipeline's toolchain. Everything that is built is MaliMetal's, run through MaliMetal's own scripts, unchanged:
#   metal-plugin/m2v-patches/apply.sh  metal2vulkan (steelbrain) 720ef1ce + UniXNU AdrenoMetal d6ca655 bridge/patches 0001-0037 + MaliMetal 0100/0101
#                                      + MaliMetal's 8 MiB pool block
#   metal-plugin/build-bridge.sh       the Rust bridge (NativeMetal + metal2vulkan runtime), cargo +1.98.0, staticlib for aarch64-apple-ios
#   metal-plugin/build-plugin.sh       NativeMaliMetal.bundle = NativeMaliMetalPlugin.mm + NativeBridgeMetalFrontend.mm + bridge + PanVK ICD
#   metal-plugin/make-addon.py         the NGPUADD2 GPU addon (UniXNU scripts/make-gpu-addon.py format)
# Differences, all build glue:
#   - the scripts run from a COPY of MaliMetal's metal-plugin/, env.sh and usertest/cdhash.py ($OUT/src), so MaliMetal's .env and out/ are
#     not used and the clone stays clean; the variables .env would hold are given here;
#   - one source edit in the copy (own, 2 lines): the iPhoneOS 16.5 SDK lacked MTLBindingAccess and MTLLanguageVersion3_1, and the
#     front end defines them (NativeBridgeMetalFrontend.mm:45-46); our SDK (iOS 27.2) has both, so the two lines are wrapped in
#     #ifndef __IPHONE_17_0 (Availability.h of a 17.0+ SDK defines it; 16.5's does not) - unchanged for a 16.5 SDK;
#   - LLVM_BIN_NEW (llvm-as of LLVM 21+ for the AIR fixtures; MaliMetal used AOSP clang-r596125) is a directory of links: llvm-as of the
#     rustup 1.98.0 llvm-tools component (LLVM 22.1.8), clang and llvm-ar of the pipeline's LLVM 20.1.8 (the cc crate's compiler for
#     sha2's asm and the linker of the build scripts);
#   - mali_uapi.h comes from the device repository's package/Mali (Ken-u/Mali 7167b67, the kernel's copy);
#   - size (the boot image: the LK-proven inflated kernel field is 54,231,360 B and v30 used 47,452,368 B; the addon is incompressible
#     zlib): the bridge's release profile gets opt-level = "z" on top of MaliMetal's fat LTO (PROFILE_EXTRA, a knob of build-bridge.sh),
#     and the plug-in is linked with -Wl,-x (no local symbols in its symbol table; one sed on the copy of build-plugin.sh). With MaliMetal's
#     profile unchanged (PROFILE_EXTRA=$'lto = "fat"\ncodegen-units = 1' SIZE_GLUE=0) the v31 addon was 12,540,528 B and did not fit.
# Outputs (outside Git; they contain Apple SDK-derived binaries, never committed or published):
#   $OUT/src/metal-plugin/out/NativeMaliMetal.bundle/{NativeMaliMetal, Info.plist, libvulkan_panfrost.dylib}, .../NativeMaliMetal.addon,
#   $OUT/manifest.txt
#   PROFILE_EXTRA= (empty) builds the bridge without fat LTO (faster, bigger); default is MaliMetal's (upstream) LTO release profile.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEV="$(dirname "$HERE")"
MM=${MM:-/root/stage2/gpu-user/MaliMetal}
M2V_ORIG=${M2V_ORIG:-/root/stage2/gpu-user/metal2vulkan}
ADRENO=${ADRENO:-/root/stage2/UniXNU/drivers/AdrenoMetal}
SDK=${SDK:-/root/stage2/gpu-user/sdk/iPhoneOS.sdk}
LLVM_BIN=${LLVM_BIN:-/root/stage2/gpu-user/mesa-build/prefix/bin}
MESA_BUILD=${MESA_BUILD:-/root/stage2/gpu-user/mesa-build}
RUST_TC=${RUST_TC:-1.98.0}
OUT=${OUT:-/root/stage2/metal-plugin-out}
export PATH="$HOME/.cargo/bin:$PATH"
unset CCC_OVERRIDE_OPTIONS LLVM_CONFIG CLANG_BIN CC CXX

rev=$(git -C "$MM" rev-parse HEAD)
[ "$rev" = ed4d549635fe993e3a24c85a63727399521c3ef6 ] || { echo "error: MaliMetal is at $rev, not the pinned ed4d549" >&2; exit 1; }
git -C "$MM" diff --quiet -- metal-plugin env.sh usertest/cdhash.py || { echo "error: MaliMetal metal-plugin has local changes" >&2; exit 1; }
[ "$(git -C "$ADRENO" rev-parse --short=7 d6ca655)" = d6ca655 ] || { echo "error: AdrenoMetal has no d6ca655" >&2; exit 1; }
RUST_LLVM="$(rustup run "$RUST_TC" rustc --print sysroot)/lib/rustlib/x86_64-unknown-linux-gnu/bin"
[ -x "$RUST_LLVM/llvm-as" ] || { echo "error: no llvm-as in $RUST_LLVM (rustup component add llvm-tools --toolchain $RUST_TC)" >&2; exit 1; }
rustup run "$RUST_TC" rustc --print target-list | grep -qx aarch64-apple-ios
# HakiOS v100: MESA_IOS_OUT picks another Mesa build (build/mesa-ios-a11: PanVK for the G615, arch 11, alone)
ICD="$MESA_BUILD/${MESA_IOS_OUT:-build/mesa-ios}/src/panfrost/vulkan/libvulkan_panfrost.dylib"
[ -f "$ICD" ] || { echo "error: no ICD $ICD" >&2; exit 1; }

rm -rf "$OUT/src" "$OUT/llvm-new"
mkdir -p "$OUT/src/usertest" "$OUT/llvm-new"
cp -a "$MM/metal-plugin" "$OUT/src/metal-plugin"
cp "$MM/env.sh" "$OUT/src/env.sh"
cp "$MM/usertest/cdhash.py" "$OUT/src/usertest/cdhash.py"
rm -rf "$OUT/src/metal-plugin/out"
python3 - "$OUT/src/metal-plugin/frontend/NativeBridgeMetalFrontend.mm" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = ("typedef MTLArgumentAccess MTLBindingAccess;\n"
       "static const MTLLanguageVersion MTLLanguageVersion3_1 = (MTLLanguageVersion)((3 << 16) | 1);\n")
new = ("#ifndef __IPHONE_17_0   /* HakiOS v31: only an SDK older than iOS 17 lacks these two (MaliMetal used 16.5; ours is 27.2) */\n" + old +
       "#endif\n")
assert s.count(old) == 1, 'front end: the two SDK 16.5 definitions are not where expected'
open(p, 'w').write(s.replace(old, new, 1))
print('front end: SDK 16.5 definitions guarded by #ifndef __IPHONE_17_0')
PY
# v32 (own, 4 lines): Mesa 26.3's PanVK refuses arch v11 (Mali-G615) with VK_ERROR_INCOMPATIBLE_DRIVER unless
# PAN_I_WANT_A_BROKEN_VULKAN_DRIVER is set (panvk_physical_device.c:473, read with os_get_option when the physical device is made);
# metal2vulkan turns that into "device: NoDevice" (create.rs:577; v31 run: self-test 0x6501). A constructor of the plug-in sets it,
# without overwriting a value that is already there, when the bundle is loaded: the ICD is opened only later, by the runtime's
# open_loader (metal2vulkan-runtime device/create.rs:483-495) when a device is made (openDevice / nmm_selftest), so every Metal client
# process (gpu-test's self-test, later backboardd) has it before PanVK reads it. Same value as scripts/patch_vk_test_v11.py for vk_test.
python3 - "$OUT/src/metal-plugin/NativeMaliMetalPlugin.mm" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
anchor = '#include "mali_uapi.h"\n'
add = ('#include <stdlib.h>\n'
       '// HakiOS v32: PanVK of Mesa 26.3 builds the v11 (G615) device only with this variable; set before the ICD is ever opened.\n'
       '__attribute__((constructor)) static void hakios_panvk_v11(void) { setenv("PAN_I_WANT_A_BROKEN_VULKAN_DRIVER", "1", 0); }\n')
assert s.count(anchor) == 1, 'plug-in: the mali_uapi.h include is not where expected'
assert 'PAN_I_WANT_A_BROKEN_VULKAN_DRIVER' not in s
open(p, 'w').write(s.replace(anchor, anchor + add, 1))
print('plug-in: constructor hakios_panvk_v11 sets PAN_I_WANT_A_BROKEN_VULKAN_DRIVER=1 (no overwrite)')
PY
# v34 (own, ~10 lines; notes/gpu/v34-build.md): the render server's statusThread (NativeMaliMetalPlugin.mm:368-421) prints its ~25-line
# "status:" block every 10 s even when nothing changed; on the TB375FC every line goes through Ken-u/Mali MALI_LOG to the 512 KiB pmsg ring
# (the Android ramoops zone, fixed size), and in the v33 run the identical blocks of the idle home screen overwrote the first half of the run.
# MaliMetal has no knob for it (no boot-arg or variable around the thread). The thread keeps its 10 s tick and does all it did (message
# kinds, telemetry and counters read, the first three ticks' framebuffer choice and deep-framebuffer clearing); only the "status:" lines are
# printed when the status line (commits, completions, pipelines, problems, passes, draws, ...) differs from the last block printed AND at
# least 60 s have passed since then. The first block is printed as before; a change is shown at the latest 60 s later. STATUS_GATE=0
# builds the upstream behaviour (every 10 s).
if [ "${STATUS_GATE:-1}" = 1 ]; then
python3 - "$OUT/src/metal-plugin/NativeMaliMetalPlugin.mm" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
head = 'void *statusThread(void *) {\n'
a = s.index(head)
b = s.index('\n    return nullptr;\n}\n', a)
body = s[a:b]
old = ('        native_bridge_metal_status(status, sizeof status);\n'
       '        mlog("status: %.180s", status);\n')
new = ('        native_bridge_metal_status(status, sizeof status);\n'
       '        // HakiOS v34: the status block only when the status line changed, at most once a minute (pmsg ring of 512 KiB).\n'
       '        static char hakiosShown[512];\n'
       '        static uint64_t hakiosShownAt;\n'
       '        const uint64_t hakiosNow = clock_gettime_nsec_np(CLOCK_UPTIME_RAW) / 1000000000ull;\n'
       '        const bool hakiosPrint = strcmp(status, hakiosShown) != 0 && (!hakiosShownAt || hakiosNow - hakiosShownAt >= 60);\n'
       '        if (hakiosPrint) {\n'
       '            memcpy(hakiosShown, status, sizeof hakiosShown);\n'
       '            hakiosShownAt = hakiosNow;\n'
       '        }\n'
       '        mlog("status: %.180s", status);\n')
assert s.count(head) == 1 and body.count(old) == 1, 'plug-in: statusThread is not the ed4d549 one'
body = body.replace(old, new, 1)
assert body.count('mlog("status: ') == 5 and body.count('mlog(') == 5, 'plug-in: statusThread prints other lines than the 5 status ones'
body = body.replace('mlog("status: ', 'if (hakiosPrint) mlog("status: ')
s = s[:a] + body + s[b:]
open(p, 'w').write(s)
print('plug-in: statusThread prints its 5 "status:" lines only on a changed status line, at most every 60 s')
PY
fi
# v52 (own, 3 replacements; notes/cpu/v52-build.md): the GPU copy's destination is the scanout BO plus the byte offset the kernel puts in
# NGPSwap.reserved (the first or second LK buffer; 0 = as before). The scanout BO now spans both buffers (NGPMode.bytes). FLIP_DEST=0
# builds the upstream behaviour.
if [ "${FLIP_DEST:-1}" = 1 ]; then
python3 - "$OUT/src/metal-plugin/NativeMaliMetalPlugin.mm" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
a = 'toBuffer:scanout destinationOffset:0 size:swap.stride * swap.height]'
b = 'toBuffer:scanout destinationOffset:y * mode.stride size:rowBytes]'
c = 'if (frame && swap.width == mode.width && swap.height == mode.height && swap.stride >= rowBytes) {'
for x in (a, b, c):
    assert s.count(x) == 1, 'plug-in: presenterThread is not the ed4d549 one: ' + x[:50]
s = s.replace(a, 'toBuffer:scanout destinationOffset:(uint64_t)swap.reserved size:swap.stride * swap.height]')
s = s.replace(b, 'toBuffer:scanout destinationOffset:(uint64_t)swap.reserved + y * mode.stride size:rowBytes]')
s = s.replace(c, 'if (frame && swap.width == mode.width && swap.height == mode.height && swap.stride >= rowBytes && (uint64_t)swap.reserved + (uint64_t)swap.height * mode.stride <= scanBytes) {   // HakiOS v52')
open(p, 'w').write(s)
print('plug-in: GPU copy destination = scanout + NGPSwap.reserved (checked against the BO length)')
PY
fi
# v57 (own; notes/display/v57-findings.md): boot-args mq=1 (one VkQueue) and mpl=1 (a log line per render pass); both off without the boot-arg
if [ "${V57_PATCH:-1}" = 1 ]; then python3 "$HERE/v57-plugin-patches.py" plugin "$OUT/src/metal-plugin"; fi
# v59 (own): the 5 s z5 status line of the render server (log only)
if [ "${V59_PATCH:-1}" = 1 ]; then python3 "$HERE/v59-plugin-patches.py" plugin "$OUT/src/metal-plugin"; fi
# v75 (own): mpl bit mask (pass log window htsyn+10..+15, MetalColorWrites A/B, skip post-processing draws), pass-log limit 500
if [ "${V75_PATCH:-1}" = 1 ]; then python3 "$HERE/v75-plugin-patches.py" plugin "$OUT/src/metal-plugin"; python3 "$HERE/v75-plugin-patches.py" frontend "$OUT/src/metal-plugin"; fi
# v76 (own): image log (mpl bit 8), metal2vulkan opt-ins (bit 16), pass line at endEncoding with draw / blended draw counts
if [ "${V76_PATCH:-1}" = 1 ]; then python3 "$HERE/v76-plugin-patches.py" plugin "$OUT/src/metal-plugin"; python3 "$HERE/v76-plugin-patches.py" frontend "$OUT/src/metal-plugin"; fi
# v77 (own): shadows of the display surfaces (mpl bit 32)
if [ "${V77_PATCH:-1}" = 1 ]; then python3 "$HERE/v77-plugin-patches.py" plugin "$OUT/src/metal-plugin"; python3 "$HERE/v77-plugin-patches.py" frontend "$OUT/src/metal-plugin"; fi
# v78 (own): GPU time of the big passes (mpl bit 64), draw descriptors, shadows without the sRGB twin
if [ "${V78_PATCH:-1}" = 1 ]; then python3 "$HERE/v78-plugin-patches.py" plugin "$OUT/src/metal-plugin"; python3 "$HERE/v78-plugin-patches.py" frontend "$OUT/src/metal-plugin"; fi
# v79 (own): shader diagnostics (mpl bit 128), ablation (bit 256)
if [ "${V79_PATCH:-1}" = 1 ]; then python3 "$HERE/v79-plugin-patches.py" plugin "$OUT/src/metal-plugin"; python3 "$HERE/v79-plugin-patches.py" frontend "$OUT/src/metal-plugin"; fi
# v81 (own): M2V_HALF_NATIVE (mpl bit 512)
if [ "${V81_PATCH:-1}" = 1 ]; then python3 "$HERE/v81-plugin-patches.py" plugin "$OUT/src/metal-plugin"; fi
# v94 (own): os_log hook in WidgetRenderer / SpringBoard (mpl bit 1024)
if [ "${V94_PATCH:-1}" = 1 ]; then python3 "$HERE/v94-plugin-patches.py" plugin "$OUT/src/metal-plugin"; fi
# v117 (own): mesch, the render server's render command buffers scheduled at commit
if [ "${V117_PATCH:-1}" = 1 ]; then python3 "$HERE/v117-plugin-patches.py" plugin "$OUT/src/metal-plugin"; python3 "$HERE/v117-plugin-patches.py" frontend "$OUT/src/metal-plugin"; fi
SIZE_GLUE=${SIZE_GLUE:-1}
if [ "$SIZE_GLUE" = 1 ]; then
	P="$OUT/src/metal-plugin/build-plugin.sh"
	[ "$(grep -c -- '-Wl,-adhoc_codesign -Wl,-dead_strip ' "$P")" = 1 ] || { echo "error: build-plugin.sh link line not found" >&2; exit 1; }
	sed -i 's/-Wl,-adhoc_codesign -Wl,-dead_strip /-Wl,-adhoc_codesign -Wl,-dead_strip -Wl,-x /' "$P"
	# v103: PROFILE_OPT (3, 2, "s", ...) replaces the size-first "z" (the runtime's small functions need inlining; MaliMetal build-bridge.sh)
	SIZE_PROFILE=$'lto = "fat"\ncodegen-units = 1\nopt-level = '"${PROFILE_OPT:-\"z\"}"
	if [ -z "${PROFILE_EXTRA+x}" ]; then PROFILE_EXTRA="$SIZE_PROFILE"; fi
	export PROFILE_EXTRA
	echo "size glue: plug-in linked with -Wl,-x; bridge profile: $(echo "$PROFILE_EXTRA" | tr '\n' ' ')"
fi
ln -s "$RUST_LLVM/llvm-as" "$OUT/llvm-new/llvm-as"
ln -s "$LLVM_BIN/clang-20" "$OUT/llvm-new/clang"
ln -s "$LLVM_BIN/llvm-ar" "$OUT/llvm-new/llvm-ar"

# metal2vulkan: a shared clone at the pin, then MaliMetal's apply.sh (upstream AdrenoMetal patches in upstream order + the board's)
M2V="$OUT/metal2vulkan"
rm -rf "$M2V"
git clone -q --shared "$M2V_ORIG" "$M2V"
if [ "${M2V963:-0}" = 1 ]; then
	# HakiOS v100: upstream 963f0e64 (set 0 pushed / rebound, no shared lock at a kept shape: the per-draw CPU of the replay) with AdrenoMetal
	# 6d7f734's series ported to it (c2847ce), MaliMetal's 8 MiB blocks, and the HakiOS patches ported (v100-m2v-port.py; v79/v81 as they are,
	# v100-m2v-post.py after them). MaliMetal 0100 has no port; 0101's effect is v100c-ycbcr.py (963f0e64 reads YCbCr planes in place with a 4-tap fragment filter).
	git -C "$M2V" checkout -q 963f0e64
	for f in $(git -C "$ADRENO" ls-tree --name-only 6d7f734 bridge/patches/ | sort); do git -C "$ADRENO" show "6d7f734:$f" | git -C "$M2V" apply - ; done
	python3 - "$M2V/crates/metal2vulkan-runtime/src/memory.rs" <<'PY'
import sys
p = sys.argv[1]; s = open(p).read(); old = 'pub(super) const BLOCK_BYTES: u64 = 64 << 20;'
assert s.count(old) == 1
open(p, 'w').write(s.replace(old, 'pub(super) const BLOCK_BYTES: u64 = 8 << 20;   // MaliMetal: 8 MiB blocks (EVB10: poster extensions were killed for 64 MiB ones)'))
PY
	python3 "$HERE/v100-m2v-port.py" "$M2V"
	python3 "$HERE/v79-plugin-patches.py" rust "$M2V"
	python3 "$HERE/v81-plugin-patches.py" rust "$M2V"
	python3 "$HERE/v100-m2v-post.py" "$M2V"
	python3 "$HERE/v100c-ycbcr.py" "$M2V"   # v100c: MaliMetal 0101's effect (M2V_YCBCR_FILTER=device keeps the converted image)
	python3 "$HERE/v100-bridge-port.py" "$OUT/src/metal-plugin"
else
git -C "$M2V" checkout -q 720ef1ce
UP="$ADRENO" REV=d6ca655 bash "$OUT/src/metal-plugin/m2v-patches/apply.sh" "$M2V"
# v57: M2V_MAX_QUEUES in the runtime's queue plan (inert unless the plug-in's boot-arg mq=1 sets it)
python3 "$HERE/v57-plugin-patches.py" rust "$M2V"
if [ "${V75_PATCH:-1}" = 1 ]; then python3 "$HERE/v75-plugin-patches.py" rust "$M2V"; fi
if [ "${V76_PATCH:-1}" = 1 ]; then python3 "$HERE/v76-plugin-patches.py" rust "$M2V"; fi
if [ "${V78_PATCH:-1}" = 1 ]; then python3 "$HERE/v78-plugin-patches.py" rust "$M2V"; fi
if [ "${V79_PATCH:-1}" = 1 ]; then python3 "$HERE/v79-plugin-patches.py" rust "$M2V"; fi
if [ "${V81_PATCH:-1}" = 1 ]; then python3 "$HERE/v81-plugin-patches.py" rust "$M2V"; fi
fi   # HakiOS v100: M2V963

# v103: V103_REFUSE=1, the bridge device refuses rebinds (no call log); the 720ef1ce bridge only
if [ "${V103_REFUSE:-0}" = 1 ] && [ "${M2V963:-0}" != 1 ]; then python3 "$HERE/v103-bridge.py" "$OUT/src/metal-plugin"; fi
echo "== bridge ($(date -u +%T))"
M2V="$M2V" SDK="$SDK" LLVM="$OUT/llvm-new" OUT="$OUT/bridge" bash "$OUT/src/metal-plugin/build-bridge.sh"
echo "== plug-in ($(date -u +%T))"
ICD="$ICD" MALI_DIR="$DEV/package/Mali" SDK="$SDK" LLVM_BIN="$LLVM_BIN" MESA_BUILD="$MESA_BUILD" BRIDGE_OUT="$OUT/bridge" \
	bash "$OUT/src/metal-plugin/build-plugin.sh"
B="$OUT/src/metal-plugin/out/NativeMaliMetal.bundle"
cmp "$B/libvulkan_panfrost.dylib" "$ICD"
{
	echo "MaliMetal $rev, metal2vulkan $(git -C "$M2V" rev-parse HEAD) + AdrenoMetal d6ca655 patches ($(git -C "$M2V" diff --stat | tail -1))"
	echo "rustc: $(rustup run "$RUST_TC" rustc -V); llvm-as: $("$RUST_LLVM/llvm-as" --version | sed -n 2p); clang: $("$LLVM_BIN/clang-20" --version | head -1)"
	echo "SDK: $SDK (version $(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('Version'))" "$SDK/SDKSettings.json" 2>/dev/null || echo unknown))"
	python3 "$OUT/src/usertest/cdhash.py" "$B/NativeMaliMetal" "$B/libvulkan_panfrost.dylib"
	sha256sum "$B/NativeMaliMetal" "$B/Info.plist" "$B/libvulkan_panfrost.dylib" "$OUT/src/metal-plugin/out/NativeMaliMetal.addon" \
		"$OUT/bridge/target/aarch64-apple-ios/release/libnative_metal_bridge.a"
	ls -l "$B" "$OUT/src/metal-plugin/out/NativeMaliMetal.addon"
} > "$OUT/manifest.txt"
cat "$OUT/manifest.txt"
