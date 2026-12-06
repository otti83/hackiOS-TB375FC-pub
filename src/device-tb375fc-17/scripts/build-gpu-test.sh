#!/bin/bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# HakiOS v27/v28/v29/v30 (plan notes/gpu/userland-test-port-plan.md S1+S2): Ken-u/MaliMetal ed4d549 usertest (gpu-test + libtiny.dylib [+ the PanVK
# ICD]) for the TB375FC, the kernel's gpu_files.inc and the owner trust bundle. Steps and file set follow MaliMetal usertest/build.sh
# (BSD-2-Clause-Patent); differences, all in the build glue, never in what the programs do:
#   - ICD=none (v27: vk_test's dlopen of the ICD fails, the kernel-API part runs) or ICD=panvk (v28: Mesa 26.3.1 PanVK + MaliMetal's
#     patches rebased + HakiOS 0013, built by MaliMetal mesa-build/build-mesa-ios.sh; or ICD=/path/to/libvulkan_panfrost.dylib), carried
#     as the third file, its cdhash in the owner module as MaliMetal's build.sh does; no Metal plugin, no audio plugin;
#   - gpu_test.c is a patched COPY (scripts/patch_gpu_test_g615.py: GPU_ID 0xb8a31030 accepted, the G610's 0xa8670005 kept); with an ICD,
#     vk_test.c is a patched COPY too (scripts/patch_vk_test_v11.py: PAN_I_WANT_A_BROKEN_VULKAN_DRIVER=1, which Mesa 26.3 needs for v11);
#     v29: plus scripts/patch_vk_test_v29.py (compute-result diagnostics D1-D6 through "hakios-diag" MALI_LOG lines; VKDIAG=0 leaves it out);
#     v30: scripts/patch_vk_test_v30.py instead (the v29 diagnostics with the reviewer review folded in + vk_gfx.c: "hakios-diag cs" on a
#     graphics fence timeout); patch_vk_test_v29.py stays for the v29 record;
#     v31: PLUGIN_EXE=.../NativeMaliMetal.bundle/NativeMaliMetal adds the Metal plug-in's cdhash to the owner module (MaliMetal build.sh
#     does the same); ICD_IN_KERNEL=0 leaves the ICD out of gpu_files.inc (the GPU addon carries it inside the bundle) and points vk_test's
#     ICD_PATH at the bundle (scripts/patch_vk_test_v31.py);
#   - v28: the toolchain of the GPU pipeline (LLVM 20.1.8: clang-20, ld64.lld, glslangValidator 16.4.0 in mesa-build/prefix/bin), as
#     MaliMetal's build.sh. When the SDK's stubs still list arm64e.x1 (an unmodified SDK) or CC_IOS is the host's clang-18 (v27), the link
#     uses a link-only stub copy (scripts/gpu-test-sdk-overlay.py: arm64e.x1 dropped, arm64 added to the stubs' target lists);
#   - the bundle with UniXNU scripts/trust-append-module.py (owner module LAST) + checks (scripts/gpu-test-trust-bundle.py), not
#     uefi-evb10's make-owner-trust-bundle.py (not available); board.toml is NOT edited here (the pin is added by hand, reviewed).
# Outputs (outside Git): $OUT/gpu-test, $OUT/libtiny.dylib, [$OUT/libvulkan_panfrost.dylib,] $OUT/gpu_files.inc (picked up by
# build-tb375fc-legacy-display.py), $OUT/gpu-owner-trust.bundle, $OUT/manifest.txt. Any change of a file means: rerun this, rebuild the
# kernel, rebuild the payload.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEV="$(dirname "$HERE")"
MM=${MM:-/root/stage2/gpu-user/MaliMetal}
SDK=${SDK:-/root/stage2/gpu-user/sdk/iPhoneOS.sdk}
VKINC=${VKINC:-/root/stage2/gpu-user/mesa-src-patched/include}
LLVM_BIN=${LLVM_BIN:-/root/stage2/gpu-user/mesa-build/prefix/bin}
GLSLANG=${GLSLANG:-$LLVM_BIN/glslangValidator}
UNIXNU=${UNIXNU:-/root/stage2/UniXNU}
TRUST_IN=${TRUST_IN:-/root/stage2/rootfs-out/ipsw-trust.bundle}
OUT=${OUT:-/root/stage2/gpu-test-out}
CC=${CC_IOS:-$LLVM_BIN/clang-20}
ICD=${ICD:-none}
case "$ICD" in
none) ICD_LIB= ;;
panvk) ICD_LIB=/root/stage2/gpu-user/mesa-build/${MESA_IOS_OUT:-build/mesa-ios}/src/panfrost/vulkan/libvulkan_panfrost.dylib ;;   # v100b: MESA_IOS_OUT
*) ICD_LIB=$ICD ;;
esac
[ -z "$ICD_LIB" ] || [ -f "$ICD_LIB" ] || { echo "error: no ICD library $ICD_LIB (run MaliMetal mesa-build/build-mesa-ios.sh first)" >&2; exit 1; }
PLUGIN_EXE=${PLUGIN_EXE:-}          # v31: the Metal plug-in executable whose cdhash joins the owner module (empty: none, as v30)
ICD_IN_KERNEL=${ICD_IN_KERNEL:-1}   # v31: 0 = the ICD is not one of the kernel's test files (the GPU addon carries it); vk_test then loads
                                    # it from the plug-in bundle (scripts/patch_vk_test_v31.py). 1 = as v28-v30
[ "$ICD_IN_KERNEL" = 1 ] || { [ -n "$ICD_LIB" ] && [ -n "$PLUGIN_EXE" ]; } || { echo "error: ICD_IN_KERNEL=0 needs an ICD and PLUGIN_EXE" >&2; exit 1; }
unset CCC_OVERRIDE_OPTIONS LLVM_CONFIG CLANG_BIN

rev=$(git -C "$MM" rev-parse HEAD)
[ "$rev" = ed4d549635fe993e3a24c85a63727399521c3ef6 ] || [ "${MM_ANY_REV:-0}" = 1 ] || { echo "error: MaliMetal is at $rev, not the pinned ed4d549" >&2; exit 1; }
git -C "$MM" diff --quiet -- usertest || { echo "error: MaliMetal usertest has local changes" >&2; exit 1; }

rm -rf "$OUT"
mkdir -p "$OUT/src"
cp "$MM"/usertest/*.c "$MM"/usertest/*.h "$OUT/src/"
python3 "$HERE/patch_gpu_test_g615.py" "$MM/usertest/gpu_test.c" "$OUT/src/gpu_test.c"
[ -z "$ICD_LIB" ] || python3 "$HERE/patch_vk_test_v11.py" "$MM/usertest/vk_test.c" "$OUT/src/vk_test.c"
[ -z "$ICD_LIB" ] || [ "${VKDIAG:-1}" = 0 ] || python3 "$HERE/patch_vk_test_v30.py" "$OUT/src/vk_test.c" "$OUT/src/vk_test.c" "$OUT/src/vk_gfx.c" "$OUT/src/vk_gfx.c"   # v30: compute diagnostics (v29 + reviewer review) + graphics "cs" dump (VKDIAG=0: v28 test)
[ -z "$ICD_LIB" ] || [ "${VKBENCH66:-1}" = 0 ] || python3 "$HERE/patch_vk_bench_v66.py" "$OUT/src/vk_bench.c" "$OUT/src/vk_bench.c"   # v66: the sweep and the blend equations
[ -z "$ICD_LIB" ] || [ "${VKBENCH66:-1}" = 0 ] || python3 "$HERE/patch_vk_bench_v67.py" "$OUT/src/vk_bench.c" "$OUT/src/vk_bench.c"   # v67: spin-wait timing
[ -z "$ICD_LIB" ] || [ "${VKBENCH66:-1}" = 0 ] || python3 "$HERE/patch_vk_bench_v68.py" "$OUT/src/vk_bench.c" "$OUT/src/vk_bench.c"   # v68: wake-up latency
[ -z "$ICD_LIB" ] || [ "${VKBENCH66:-1}" = 0 ] || python3 "$HERE/patch_vk_bench_v69.py" "$OUT/src/vk_bench.c" "$OUT/src/vk_bench.c"   # v69: the sampling profiler
# v70: vk_test.c turns DRM_DARWIN_TRACE on, which prints one stderr line per drmIoctl; on the init console every write costs ~5 ms (v69g: the profile of vkQueueSubmit /
# vkWaitForFences sits in __sflush < vfprintf). Off: the bench measures the driver, not the console.
sed -i 's/setenv("DRM_DARWIN_TRACE", "1", 1);/setenv("DRM_DARWIN_TRACE", "0", 1);   \/* v70: no per-ioctl print *\//' "$OUT/src/vk_test.c"
grep -q 'DRM_DARWIN_TRACE", "0"' "$OUT/src/vk_test.c" || { echo 'error: DRM_DARWIN_TRACE is still on' >&2; exit 1; }
[ "$ICD_IN_KERNEL" = 1 ] || python3 "$HERE/patch_vk_test_v31.py" "$OUT/src/vk_test.c" "$OUT/src/vk_test.c"   # v31: ICD from the plug-in bundle
cp "$DEV/package/Mali/mali_uapi.h" "$OUT/src/"

# Compute shader and the graphics/bench shaders -> SPIR-V word lists (MaliMetal build.sh, same flags)
S="$MM/usertest/shaders"
"$GLSLANG" -V -x -o "$OUT/src/vk_shader.inc" "$S/square.comp" > /dev/null
"$GLSLANG" -V -x -o "$OUT/src/vk_tri_vert.inc" "$S/tri.vert" > /dev/null
"$GLSLANG" -V -x -o "$OUT/src/vk_tri_frag.inc" "$S/tri.frag" > /dev/null
"$GLSLANG" -V -x -o "$OUT/src/vk_bench_vert.inc" "$S/bench.vert" > /dev/null
for s in bench1 bench2 benchh1 benchh2 benchb; do
	"$GLSLANG" -V -x -o "$OUT/src/vk_$s.inc" "$S/$s.frag" > /dev/null
done

# The link sysroot: the SDK itself when its stubs no longer list arm64e.x1 (the pipeline's SDK was rewritten for lld), else a stub copy.
if grep -q 'arm64e\.x1' "$SDK/usr/lib/libSystem.tbd" || "$CC" --version | head -1 | grep -q 'version 18\.'; then
	python3 "$HERE/gpu-test-sdk-overlay.py" "$SDK" "$OUT/link-sdk"
	LINK_SDK="$OUT/link-sdk"
else
	LINK_SDK="$SDK"
fi
CFLAGS=(-target arm64-apple-ios17.0 -isysroot "$SDK" -O2 -Wall -Wextra -Werror -I"$OUT/src" -I"$VKINC")
LFLAGS=(-target arm64-apple-ios17.0 -isysroot "$LINK_SDK" -fuse-ld=lld -Wl,-adhoc_codesign)
case "$CC" in */*) LFLAGS+=(-B"$(dirname "$CC")") ;; esac   # ld64.lld next to clang-20 (MaliMetal build.sh: -B"$A")
objs=()
for c in gpu_test vk_test vk_gfx vk_bench cpu_bench; do
	"$CC" "${CFLAGS[@]}" -c "$OUT/src/$c.c" -o "$OUT/src/$c.o"
	objs+=("$OUT/src/$c.o")
done
"$CC" "${LFLAGS[@]}" "${objs[@]}" -framework IOKit -framework CoreFoundation -o "$OUT/gpu-test"
"$CC" "${CFLAGS[@]}" -c "$OUT/src/tiny.c" -o "$OUT/src/tiny.o"
"$CC" "${LFLAGS[@]}" -dynamiclib -install_name /private/var/evb10/libtiny.dylib "$OUT/src/tiny.o" -o "$OUT/libtiny.dylib"

MACHOS=("$OUT/gpu-test" "$OUT/libtiny.dylib")
FILES=("gpu-test:$OUT/gpu-test" "libtiny.dylib:$OUT/libtiny.dylib")
if [ -n "$ICD_LIB" ]; then
	# The ICD as build-mesa-ios.sh left it (ad hoc signed, fix-weak-imports.py applied): byte for byte, so its cdhash is the one signed.
	cp "$ICD_LIB" "$OUT/libvulkan_panfrost.dylib"
	MACHOS+=("$OUT/libvulkan_panfrost.dylib")
	[ "$ICD_IN_KERNEL" = 0 ] || FILES+=("libvulkan_panfrost.dylib:$OUT/libvulkan_panfrost.dylib")
fi
# v31: the Metal plug-in's executable (scripts/build-metal-plugin.sh -> MaliMetal metal-plugin/build-plugin.sh) goes into the owner module
# as MaliMetal usertest/build.sh:63-72 puts it there: its cdhash only (the file travels in the payload's GPU addon), and the ICD in its
# bundle must be these very bytes (one cdhash for both copies).
if [ -n "$PLUGIN_EXE" ]; then
	[ -f "$PLUGIN_EXE" ] || { echo "error: no plug-in executable $PLUGIN_EXE (run scripts/build-metal-plugin.sh first)" >&2; exit 1; }
	[ -n "$ICD_LIB" ] && cmp -s "$(dirname "$PLUGIN_EXE")/libvulkan_panfrost.dylib" "$OUT/libvulkan_panfrost.dylib" \
		|| { echo "error: the plug-in bundle's PanVK is not this ICD (rebuild with scripts/build-metal-plugin.sh)" >&2; exit 1; }
	MACHOS+=("$PLUGIN_EXE")
fi
CD=$(python3 "$MM/usertest/cdhash.py" "${MACHOS[@]}")
echo "$CD"
mapfile -t HASHES < <(echo "$CD" | sed -n 's/^.* cdhash \([0-9a-f]\{40\}\) slot 0 .*page shift 12, hash type 2.*$/\1/p')
[ ${#HASHES[@]} = ${#MACHOS[@]} ] || { echo "error: expected ${#MACHOS[@]} 4 KiB-page SHA-256 cdhashes" >&2; exit 1; }

python3 "$HERE/gpu-test-files-inc.py" "$OUT/gpu_files.inc" "${FILES[@]}"
BUNDLE=$(python3 "$HERE/gpu-test-trust-bundle.py" "$UNIXNU" "$TRUST_IN" "$OUT/gpu-owner-trust.bundle" "${HASHES[@]}")
echo "$BUNDLE"
{
	echo "MaliMetal $rev (ICD=$ICD${ICD_LIB:+: $ICD_LIB}, ICD_IN_KERNEL=$ICD_IN_KERNEL, PLUGIN_EXE=${PLUGIN_EXE:-none}), compiler $("$CC" --version | head -1), link sysroot $LINK_SDK"
	echo "$CD"
	sha256sum "${MACHOS[@]}" "$OUT/gpu_files.inc" "$OUT/gpu-owner-trust.bundle"
	echo "$BUNDLE" | tail -1
} > "$OUT/manifest.txt"
cat "$OUT/manifest.txt"
