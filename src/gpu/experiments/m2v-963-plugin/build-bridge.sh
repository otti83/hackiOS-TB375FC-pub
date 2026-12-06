#!/bin/bash
# Run on the build machine. Cross-compiles NativeMetal's Rust bridge (metal2vulkan runtime + NativeMetalBridge.rs) into an aarch64-apple-ios static library.
# Compare UniXNU/scripts/build-native-metal-bridge.py (that one uses xcrun/brew and can only run on macOS): same flow, with the tools swapped for ones available on Linux.
#   - the metal2vulkan source is in $M2V (steelbrain/metal2vulkan @ 720ef1ce, with upstream AdrenoMetal/bridge/patches 0001-0037 applied + this board's 8 MiB pool block: m2v-patches/apply.sh)
#   - llvm-as is AOSP's clang-r596125 (the fixture .ll needs LLVM 21+)
#   - cargo +1.98.0 (rustup is installed in ~/.rustup, with the aarch64-apple-ios std)
#   - sha2's asm feature needs a C compiler (the cc crate): clang + the iPhoneOS16.5 SDK
# Output: $OUT/libnative_metal_bridge.a
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/../env.sh"
M2V="${M2V:?set M2V in .env}"   # pinned 720ef1ce + upstream 0001-0037 + this board's 8 MiB pool block (m2v-patches/apply.sh)
SDK="${SDK:-${IOS_SDK:?set IOS_SDK in .env}}"
LLVM="${LLVM:-${LLVM_BIN_NEW:?set LLVM_BIN_NEW in .env}}"
OUT="${OUT:-${BRIDGE_OUT:?set BRIDGE_OUT in .env}}"
BRIDGE_RS="${BRIDGE_RS:-$HERE/bridge/NativeMetalBridge.rs}"
mkdir -p "$OUT"
unset CCC_OVERRIDE_OPTIONS
"$LLVM/llvm-as" -o "$OUT/runtime_examples.air" "$M2V/crates/metal2vulkan-validation/fixtures/public/examples/runtime_examples.ll"
"$LLVM/llvm-as" -o "$OUT/function_constant.air" "$M2V/crates/metal2vulkan-validation/fixtures/public/kernel_function_constant_gate_fold.ll"
# Half-float conversion kernel for GPU scanout (hand-written AIR; since upstream d6ca655 the bridge library pulls it in with include_bytes!)
"$LLVM/llvm-as" -o "$OUT/scanout_convert.air" "$HERE/bridge/scanout_convert.ll"
# Runtime ID: a hash of the decoder source (the pinned version + the patched contents); the shader cache is keyed by it (upstream does the same)
RUNTIME_ID="$( (git -C "$M2V" rev-parse HEAD; cd "$M2V" && find crates Cargo.toml -type f -not -path '*/target/*' | sort | xargs sha256sum) | sha256sum | cut -c1-32)"
# The release profile is the same as upstream (fat LTO + a single codegen unit: the display thread spends most of its time in small functions of the decoder runtime, inlined across crates); an empty PROFILE_EXTRA= turns it off (fast build)
if [ -z "${PROFILE_EXTRA+x}" ]; then PROFILE_EXTRA=$'lto = "fat"\ncodegen-units = 1'; fi
cat > "$OUT/Cargo.toml" <<TOML
[package]
name = "native-metal-bridge"
version = "0.1.0"
edition = "2024"
rust-version = "1.98"
[workspace]
[lib]
crate-type = ["staticlib"]
path = "$BRIDGE_RS"
[dependencies]
metal2vulkan = { path = "$M2V/crates/metal2vulkan", features = ["ash"] }
metal2vulkan-runtime = { path = "$M2V/crates/metal2vulkan-runtime" }
libc = "0.2"
sha2 = { version = "0.10", features = ["asm"] }
[profile.release]
panic = "unwind"
debug = 1
${PROFILE_EXTRA}
TOML
export NMB_FIXTURE_AIR="$OUT/runtime_examples.air" NMB_FC_AIR="$OUT/function_constant.air" NMB_SCANOUT_AIR="$OUT/scanout_convert.air" NMB_RUNTIME_ID="$RUNTIME_ID"
export IPHONEOS_DEPLOYMENT_TARGET=17.0 SDKROOT="$SDK"
export CC_aarch64_apple_ios="$LLVM/clang" AR_aarch64_apple_ios="$LLVM/llvm-ar"
export CFLAGS_aarch64_apple_ios="-target arm64-apple-ios17.0 -isysroot $SDK"
export CARGO_TARGET_AARCH64_APPLE_IOS_LINKER="$LLVM/clang"
cd "$OUT"
cargo +1.98.0 build --release --manifest-path "$OUT/Cargo.toml" --target aarch64-apple-ios --target-dir "$OUT/target" 2>&1 | tail -40
ls -l "$OUT/target/aarch64-apple-ios/release/libnative_metal_bridge.a"
