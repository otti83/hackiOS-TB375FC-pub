#!/usr/bin/env bash
# Build the TB375FC boot images from the stock boot_a (mtkclient readback), into ~/hakios/device-images:
#   build-images.sh fbdiag      fbdiag in front of Android's kernel             -> fbdiag-boot_a.img
#   build-images.sh android     the loader, no payload: it only chains Android  -> loader-android-boot_a.img
#   build-images.sh uefi        the loader + the UEFI FD (on request), Android  -> loader-uefi-boot_a.img,
#                               loader-uefi-boot_a-full.bin (whole partition, avbfooter.py)
#   build-images.sh uefi-payload  the loader + the UEFI FD + UniXNU's payload FAT (copied to 0x66f00000 and
#                               handed over in /chosen on request), Android     -> loader-payload-boot_a.img,
#                               loader-payload-boot_a-full.bin (whole partition, avbfooter.py)
#                               env: UEFI_FD, UEFI_PAYLOAD (Apple-derived: the images stay out of git and unpublished)
#   build-images.sh xnu [ARGS]  the loader + XNU + a small RAM-disk root        -> loader-xnu-boot_a.img
#                               ARGS go to the loader's compiler (e.g. -DXNU_CHECKPOINT=10 -DXNU_RETURN_AFTER=\"20\")
# Nothing here talks to the device.
set -euo pipefail
WHAT=${1:?fbdiag | android | uefi | uefi-payload | xnu}; shift || true
REPO=~/hakios/xnu-kernel-mtk-helio
OUT=~/hakios/device-images
STOCK=~/hakios/device-backup/full/boot_a.bin
export HAKIOS_BOARD=tb375fc
mkdir -p "$OUT"
cd "$REPO"
case "$WHAT" in
fbdiag)
	ANDROID_BOOT="$STOCK" bash loader/build_fbdiag.sh
	cp build/loader/fbdiag.img "$OUT/fbdiag-boot_a.img" ;;
android)
	bash loader/build.sh "$@" | tail -1
	python3 loader/chainboot.py "$STOCK" build/loader/mtkloader.bin "$OUT/loader-android-boot_a.img" ;;
uefi)
	# Android by default; the UEFI FD once when Android left "HAKIOS:BOOT-UEFI" in pmsg. Whole-partition
	# image too (avbfooter.py: the stock vbmeta moved after the image, a footer that says so).
	FD=${UEFI_FD:-/mnt/c/Users/<user>/Desktop/HakiOS/stage0-out/SILICIUM_UEFI.fd}
	bash loader/build.sh "$@" | tail -1
	python3 loader/chainboot.py "$STOCK" build/loader/mtkloader.bin "$OUT/loader-uefi-boot_a.img" --uefi "$FD"
	python3 loader/avbfooter.py "$STOCK" "$OUT/loader-uefi-boot_a.img" "$OUT/loader-uefi-boot_a-full.bin" ;;
uefi-payload)
	FD=${UEFI_FD:-/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/SILICIUM_UEFI-2b-alpha.fd}
	PL=${UEFI_PAYLOAD:-/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload/payload.img}
	bash loader/build.sh "$@" | tail -1
	python3 loader/chainboot.py "$STOCK" build/loader/mtkloader.bin "$OUT/loader-payload-boot_a.img" --uefi "$FD" --uefi-trim --uefi-payload "$PL" --uefi-payload-codec lzma
	python3 loader/avbfooter.py "$STOCK" "$OUT/loader-payload-boot_a.img" "$OUT/loader-payload-boot_a-full.bin" ;;
xnu)
	K=~/hakios/xnu-8796-hakios/BUILD/obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837
	[ -f "$K" ] || { echo "no kernel: build it (scripts/wsl/build-xnu.sh)" >&2; exit 1; }
	W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
	# the smallest root: a directory tree; launchd is not needed for the first goal (the init log)
	mkdir -p "$W/root/sbin" "$W/root/dev" "$W/root/private/var"
	python3 tools/apfs/mkapfs.py -o "$W/root.apfs" Root="$W/root" > /dev/null
	bash loader/build.sh "$@" | tail -1
	python3 loader/mkpayload.py -o "$W/payload.bin" kernel="$K" ramdisk="$W/root.apfs"
	python3 loader/chainboot.py "$STOCK" build/loader/mtkloader.bin "$OUT/loader-xnu-boot_a.img" "$W/payload.bin" ;;
*) echo "unknown: $WHAT" >&2; exit 1 ;;
esac
ls -l "$OUT"/*-boot_a.img
sha256sum "$OUT"/*-boot_a.img
