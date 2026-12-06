#!/usr/bin/env bash
# Host check before any flash, entering the program exactly as the TB375FC's LK does (its log: "booting linux
# @ 0x40000000 ... dtb @ 0x47c80000"): QEMU's virt machine has its RAM at 0x40000000 like the MT6897; the
# blob (program + the tablet's own stock GKI Image [+ payload], as chainboot.py packs it) is put at
# 0x40000000 and entered at EL1, MMU and caches off, with x0 = a device tree at 0x47c80000. Nothing below
# 0x40000000 is RAM in virt, so a stack or store under the load address faults here as on the tablet.
#
#   qemu-chain-test.sh fbdiag|loader|xnu
#     fbdiag, loader: success = the stock 6.1.78 kernel prints its banner (the chain to Android works)
#     xnu: the loader with the XNU payload (the built kernel + a tiny RAM-disk root) and the request
#          "HAKIOS:BOOT-XNU" already in ramoops' pmsg zone (as tools/boot-xnu.sh leaves it): XNU starts
#     uefi-android: the loader with the UEFI FD in the image (chainboot.py --uefi) and no request: as loader
#          (the stock kernel's banner: the default path is unchanged)
#     uefi: the same image, one QEMU per pmsg case (qemu-uefi-pmsg.py: a no token, b a valid one, c b's
#          flagged snapshot restored for a second boot with DRAM kept, d an empty ring with a stale token,
#          e a token split by the ring's wrap, f duplicates, g no valid nonce); QEMU's gdbstub, driven by
#          qemu-uefi-check.py, checks the path taken at the stub, the live requests wiped, the nonce record,
#          the console's reason and, for b, the FD byte for byte at 0x40000000 and LK's registers at the branch
#     uefi-payload-postfail: the loader built with the test-only UEFI_TEST_BREAK_COPY (the copy is damaged): a valid
#          request must end in psci_system_reset with the nonce already recorded; the flagged pmsg snapshot is then
#          restored with DRAM kept and "LK" runs again: Android, "nonce already taken"
#     uefi-payload-fault: FAULT=1 or 2 (above): the exception must end in psci_system_reset with the nonce
#          recorded, never in Android; then the flagged snapshot replayed with DRAM kept: Android, "nonce already taken"
#     uefi-payload-android: the image with the FD and the UEFI payload (chainboot.py --uefi-payload), no
#          request: as loader (the stock kernel's banner)
#     uefi-payload: the same image; QEMU's tree gets LK-style 4-byte /chosen linux,initrd-start/end cells over
#          a 1 MiB stand-in for LK's ramdisk at 0x66f00000; one QEMU per case (UEFI_CASES, default all):
#            good       a valid request: the payload at 0x66f00000 byte for byte, the cells patched, the FD at
#                       0x40000000, LK's registers at the branch, the requests wiped, the nonce recorded
#            noflag     no request: Android, the stand-in and the cells untouched
#            noinitrd   a valid request, a tree without the cells: Android, untouched
#            badmagic   a valid request, the UEPL header's magic broken: Android, untouched
#            badcrc     a valid request, one byte of the FAT flipped in the image: Android, untouched
#   env: QEMU_SECONDS (default 90), LOADER_FLAGS (extra -D... for the program), UEFI_FD (default
#        stage0-out/SILICIUM_UEFI.fd), UEFI_PAYLOAD (default stage2-out/payload/payload.img)
#
# The MediaTek blocks of a stand-in "qemuvirt" SoC point at plain RAM (0x7e000000..), the GIC and the UART
# at QEMU's. What this cannot show: anything of LK's, GenieZone's, MT6897's MMIO and caches.
set -euo pipefail
WHAT=${1:-fbdiag}
REPO=~/hakios/xnu-kernel-mtk-helio
STOCK=~/hakios/device-backup/full/boot_a.bin
KERNEL=~/hakios/xnu-8796-hakios/BUILD/obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
mkdir -p "$W/soc" "$W/dev/qemuvirt" "$W/gen"
cat > "$W/soc/qemuvirt.toml" <<'EOF'
name = "qemuvirt"
description = "QEMU virt standing in for MT6897 (MediaTek blocks on plain RAM)"
[platform]
io_base = 0x08000000
io_size = 0x78000000
gic_dist = 0x08000000
gic_redist = 0x080a0000
gic_redist_size = 0x200000
uart0 = UART0_ADDR
cores = 8
core_shift = 0
big_cores = [4, 5, 6, 7]
psci = "hvc"
uart_console = UART_CONSOLE
[blocks]
toprgu = 0x7e000000
disp_ovl0 = 0x7e001000
disp1_ovl0 = 0x7e002000
disp_mutex0 = 0x7e003000
mmsys = 0x7e004000
spm = 0x7e005000
gpio = 0x7e006000
topckgen = 0x7e007000
infracfg_ao = 0x7e008000
spi2 = 0x7e009000
EOF
cat > "$W/dev/qemuvirt/board.toml" <<'EOF'
name = "qemuvirt"
description = "QEMU virt, the TB375FC's memory layout where it fits"
soc = "qemuvirt"
features = []
[loader]
kernel_load = 0x40000000
chain_stub = 0x4a000000
xnu_base = 0x100000000
xnu_size = 0x80000000
marker = 0x4b000000
panic_log = 0x4b100000
panic_log_size = 0x80000
scratch = 0x50000000
test_buffer = 0xa0000000
core_order = [0, 7, 4, 5, 6, 1, 2, 3]
system_partition = "none"
[ramoops]
console = 0x480af000
console_size = 0x40000
pmsg = 0x480f0000
pmsg_size = 0x80000
region = 0x48090000
region_size = 0xe0000
[display]
fb_base = 0x7a000000
fb_size = 0x1600000
fb_pitch = 11776
width = 2944
height = 1840
[fbdiag]
marker = 0x480ef000
probes = [0x4a100000, 0x4b200000]
[boot]
cpus = 1
EOF
# like the tablet by default: uart0 off, at an address with nothing behind it (a fault if touched).
# QEMU_UART=1: the PL011 instead, for reading the kernel's console.
if [ "${QEMU_UART:-0}" = 1 ]; then sed -i 's/UART0_ADDR/0x09000000/; s/UART_CONSOLE/true/' "$W/soc/qemuvirt.toml"
else sed -i 's/UART0_ADDR/0x0b000000/; s/UART_CONSOLE/false/' "$W/soc/qemuvirt.toml"; fi
cd "$REPO"
python3 tools/boards.py --alone --devices "$W/dev" --soc-dir "$W/soc" gen --out "$W/gen" > /dev/null
printf '%s\n' '#include <stdint.h>' '#define TOUCH_FW_SIZE 0u' '#define TOUCH_FW_FLAG 0u' 'static const uint8_t touch_fw[1] = { 0 };' > "$W/gen/touchfw.h"
python3 tools/mkfont8x16_psf.py > "$W/gen/font8x16.h"
F=(--target=aarch64-linux-gnu -ffreestanding -nostdlib -fno-builtin -mgeneral-regs-only -mstrict-align -Os -w
   -fpie -fvisibility=hidden -I"$W/gen/qemuvirt" -I"$W/gen")
# shellcheck disable=SC2206
EXTRA=(${LOADER_FLAGS:-})
# uefi-payload-postfail: the test-only hook that damages the copy (mtkloader.c UEFI_TEST_BREAK_COPY; never in a device build)
[ "$WHAT" = uefi-payload-postfail ] && EXTRA+=(-DUEFI_TEST_BREAK_COPY=1)
# uefi-payload-fault: the test-only exception hooks (mtkloader.c UEFI_TEST_FAULT; never in a device build):
#   FAULT=1 a load the decode's map does not cover, with the MMU and caches on; FAULT=2 an undefined instruction
#   with half of the RAM-disk window written
[ "$WHAT" = uefi-payload-fault ] && EXTRA+=(-DUEFI_TEST_FAULT=${FAULT:-1})
if [ "$WHAT" = fbdiag ]; then SRC_S=loader/fbdiag_start.S; SRC_C=loader/fbdiag.c; else SRC_S=loader/start.S; SRC_C=loader/mtkloader.c; fi
clang "${F[@]}" "${EXTRA[@]}" -c "$SRC_S" -o "$W/s.o"
clang "${F[@]}" "${EXTRA[@]}" -c "$SRC_C" -o "$W/c.o"
ld.lld --defsym=KERNEL_LOAD=0x40000000 -T loader/link.ld -pie --no-dynamic-linker --apply-dynamic-relocs -z notext \
	-z norelro "$W/s.o" "$W/c.o" -o "$W/prog.elf"
llvm-objcopy -O binary "$W/prog.elf" "$W/prog.bin"

PAYLOAD=()
LOADERS=()
if [ "$WHAT" = xnu ]; then
	[ -f "$KERNEL" ] || { echo "no kernel at $KERNEL" >&2; exit 1; }
	mkdir -p "$W/root/sbin" "$W/root/dev"
	python3 tools/apfs/mkapfs.py -o "$W/root.apfs" Root="$W/root" > /dev/null
	python3 loader/mkpayload.py -o "$W/payload.bin" kernel="$KERNEL" ramdisk="$W/root.apfs"
	PAYLOAD=("$W/payload.bin")
	# ramoops' pmsg zone with the request: {sig "DBGC", start, size}, then the text
	python3 -c 'import struct,sys; t=b"HAKIOS:BOOT-XNU\n"; open(sys.argv[1],"wb").write(struct.pack("<III",0x43474244,len(t),len(t))+t)' "$W/pmsg.bin"
	LOADERS=(-device "loader,file=$W/pmsg.bin,addr=0x480f0000,force-raw=on")
fi
UEFI=()
FD=${UEFI_FD:-/mnt/c/Users/<user>/Desktop/HakiOS/stage0-out/SILICIUM_UEFI.fd}
PAYLOAD_IMG=${UEFI_PAYLOAD:-/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload/payload.img}
case "$WHAT" in
uefi|uefi-android) UEFI=(--uefi "$FD"); [ "${UEFI_TRIM:-0}" = 1 ] && UEFI+=(--uefi-trim) ;;
uefi-payload|uefi-payload-android|uefi-payload-postfail|uefi-payload-fault) UEFI=(--uefi "$FD" --uefi-payload "$PAYLOAD_IMG")
	# v3: UEFI_CODEC=lzma (the payload as an LZMA stream, decoded by the loader), UEFI_TRIM=1 (the FD without its fill)
	[ -n "${UEFI_CODEC:-}" ] && UEFI+=(--uefi-payload-codec "$UEFI_CODEC")
	[ "${UEFI_TRIM:-0}" = 1 ] && UEFI+=(--uefi-trim) ;;
esac
python3 loader/chainboot.py "$STOCK" "$W/prog.bin" "$W/boot.img" "${PAYLOAD[@]}" "${UEFI[@]}" > /dev/null
python3 -c 'import gzip,struct,sys; d=open(sys.argv[1],"rb").read(); k=struct.unpack_from("<I",d,8)[0]; open(sys.argv[2],"wb").write(gzip.decompress(d[4096:4096+k]))' "$W/boot.img" "$W/blob"

Q=(qemu-system-aarch64 -M virt,gic-version=3 -cpu cortex-a76 -smp 4 -m 6G -nographic -no-reboot)
ARGS="console=ttyAMA0 earlycon=pl011,0x09000000 panic=-1 loglevel=8"
# QEMU puts its own tree at 0x40000000 when there is no -kernel: a trampoline (run first) copies ours (with
# bootargs) to 0x47c80000 and the blob from 0x60000000 down to 0x40000000, then enters it as LK does.
"${Q[@]}" -machine dumpdtb="$W/virt.dtb" > /dev/null 2>&1
fdtput -t s "$W/virt.dtb" /chosen bootargs "$ARGS"
case "$WHAT" in uefi-payload*)
	# LK's own: its ramdisk at 0x66f00000 (here a 1 MiB stand-in) in two 4-byte /chosen cells
	cp "$W/virt.dtb" "$W/virt-noinitrd.dtb"; truncate -s 1M "$W/virt-noinitrd.dtb"
	fdtput -t x "$W/virt.dtb" /chosen linux,initrd-start 0x66f00000
	fdtput -t x "$W/virt.dtb" /chosen linux,initrd-end 0x67000000
	head -c 1048576 /dev/urandom > "$W/lkrd.bin" ;;
esac
truncate -s 1M "$W/virt.dtb"
BLOB_SIZE=$(( ($(stat -c %s "$W/blob") + 7) & ~7 ))
cat > "$W/tramp.S" <<EOF
	.global _start
_start:	ldr	x1, =0x5f000000		/* our tree, 1 MB, to 0x47c80000 */
	ldr	x2, =0x47c80000
	ldr	x3, =0x100000
1:	ldr	x4, [x1], #8
	str	x4, [x2], #8
	subs	x3, x3, #8
	b.ne	1b
	ldr	x1, =0x60000000		/* the blob to 0x40000000 */
	ldr	x2, =0x40000000
	ldr	x3, =$BLOB_SIZE
2:	ldr	x4, [x1], #8
	str	x4, [x2], #8
	subs	x3, x3, #8
	b.ne	2b
	ic	iallu
	dsb	sy
	isb
	ldr	x0, =0x47c80000
	mov	x1, xzr
	mov	x2, xzr
	mov	x3, xzr
	ldr	x5, =0x40000000
	br	x5
EOF
clang --target=aarch64-linux-gnu -c "$W/tramp.S" -o "$W/tramp.o"
llvm-objcopy -O binary "$W/tramp.o" "$W/tramp.bin"
echo "== $WHAT: $(stat -c %s "$W/prog.bin") bytes + stock GKI Image${PAYLOAD:+ + payload}${UEFI:+ + UEFI FD}, entered at 0x40000000 with x0 = 0x47c80000 (as LK)"
if [ "$WHAT" = uefi ]; then
	# One QEMU per case, each with its own pmsg zone (qemu-uefi-pmsg.py) and fresh DRAM; b also replays its
	# flagged snapshot into the same machine afterwards (case c). UEFI_CASES picks some (default: all).
	HERE_S=$(dirname "$(readlink -f "$0")")
	R=~/hakios/qemu-uefi
	rm -rf "$R"; mkdir -p "$R"
	total=0; failed=()
	for c in ${UEFI_CASES:-a b d e f g}; do
		python3 "$HERE_S/qemu-uefi-pmsg.py" "$c" "$W/pmsg-$c.bin"
		case $c in
		a) CHECK=(--expect android --reason "boot: Android") ;;
		b) CHECK=(--expect uefi --nonce 0123456789abcdef --full --replay "$W/pmsg-b.bin") ;;
		d) CHECK=(--expect android --reason "boot: Android" --stale "HAKIOS:BOOT-UEFI:0123456789abcdef") ;;
		e) CHECK=(--expect uefi --nonce fedcba9876543210) ;;
		f) CHECK=(--expect uefi --nonce 2222222222222222) ;;
		g) CHECK=(--expect android --reason "without a nonce") ;;
		esac
		PORT=$((20000 + RANDOM % 20000))
		"${Q[@]}" -S -gdb tcp:127.0.0.1:$PORT \
			-device "loader,file=$W/blob,addr=0x60000000,force-raw=on" \
			-device "loader,file=$W/virt.dtb,addr=0x5f000000,force-raw=on" \
			-device "loader,file=$W/pmsg-$c.bin,addr=0x480f0000,force-raw=on" \
			-device "loader,file=$W/tramp.bin,addr=0x58000000,force-raw=on" -device loader,addr=0x58000000,cpu-num=0 \
			> "$W/serial-$c.txt" 2>&1 &
		QPID=$!
		rc=0
		echo "== case $c: ${CHECK[*]}"
		timeout "${QEMU_SECONDS:-400}" python3 -u "$HERE_S/qemu-uefi-check.py" $PORT "$FD" --outdir "$R" "${CHECK[@]}" \
			> "$R/case-$c.log" 2>&1 || rc=$?
		kill $QPID 2>/dev/null || true; wait $QPID 2>/dev/null || true
		cp "$W/serial-$c.txt" "$R/serial-$c.txt"; cp "$W/pmsg-$c.bin" "$R/pmsg-$c.bin"
		grep -E '^(PASS|FAIL|====|== ALL|== [0-9]+ FAILED)' "$R/case-$c.log" | sed 's/^/   /'
		total=$((total + 1)); [ $rc = 0 ] || failed+=("$c")
	done
	sha256sum "$R/after-copy.bin" "$FD" 2>/dev/null || true
	if [ ${#failed[@]} = 0 ]; then echo "== RESULT: uefi: all $total cases passed (logs in $R)"; exit 0; fi
	echo "== RESULT: uefi: FAILED cases: ${failed[*]}"; exit 1
fi
if [ "$WHAT" = uefi-payload ] || [ "$WHAT" = uefi-payload-postfail ] || [ "$WHAT" = uefi-payload-fault ]; then
	HERE_S=$(dirname "$(readlink -f "$0")")
	R=~/hakios/qemu-$WHAT
	RESET_AT=0x$(llvm-nm "$W/prog.elf" | awk '$3 == "psci_system_reset" { print $1 }')
	CASES=${UEFI_CASES:-good noflag noinitrd badmagic badcrc$([ "${UEFI_CODEC:-}" = lzma ] && echo ' badlzma')}
	[ "$WHAT" = uefi-payload-postfail ] && CASES=postfail
	[ "$WHAT" = uefi-payload-fault ] && CASES=fault${FAULT:-1}
	rm -rf "$R"; mkdir -p "$R"
	python3 "$HERE_S/qemu-uefi-pmsg.py" a "$W/pmsg-a.bin"
	python3 "$HERE_S/qemu-uefi-pmsg.py" b "$W/pmsg-b.bin"
	# the image variants: the UEPL offset is the program's header word at 0x20
	python3 - "$W/blob" <<'PYEOF'
import struct, sys
b = bytearray(open(sys.argv[1], 'rb').read())
off = struct.unpack_from('<Q', b, 0x20)[0]
assert b[off:off + 4] == b'UEPL', hex(off)
print(f'== UEPL at blob offset {off:#x} (pa {0x40000000 + off:#x}), FAT at pa {0x40000000 + off + 0x1000:#x}, blob {len(b)} bytes')
m = bytearray(b); m[off] ^= 0xff; open(sys.argv[1] + '-badmagic', 'wb').write(m)
c = bytearray(b); c[off + 0x1000 + 0x123457] ^= 0x01; open(sys.argv[1] + '-badcrc', 'wb').write(c)
# an LZMA stream damaged but with its CRC made to match (ccrc32 recomputed): only the decode can tell
flags, csize = struct.unpack_from('<I', b, off + 4)[0], struct.unpack_from('<Q', b, off + 64)[0]
if flags & 2:
    import zlib
    z = bytearray(b); z[off + 0x1000 + 0x100003] ^= 0x5a
    stored = (csize + 15) & ~15
    struct.pack_into('<I', z, off + 72, zlib.crc32(z[off + 0x1000:off + 0x1000 + stored]) & 0xffffffff)
    open(sys.argv[1] + '-badlzma', 'wb').write(z)
    print(f'== LZMA stream of {csize} bytes; -badlzma: one byte of it changed, its CRC-32 recomputed')
PYEOF
	sha256sum "$W/blob" "$PAYLOAD_IMG" "$FD" | sed 's/^/== /'
	total=0; failed=()
	for c in $CASES; do
		BLOB=$W/blob; DTB=$W/virt.dtb; ZONE=$W/pmsg-b.bin
		case $c in
		fault1) CHECK=(--expect reset --reset-at "$RESET_AT" --nonce 0123456789abcdef
		               --reason "during the LZMA decode (MMU and caches on): a reset instead" --replay "$W/pmsg-b.bin") ;;
		fault2) CHECK=(--expect reset --reset-at "$RESET_AT" --nonce 0123456789abcdef
		               --reason "during the RAM-disk window: a reset instead" --replay "$W/pmsg-b.bin") ;;
		postfail) CHECK=(--expect reset --reset-at "$RESET_AT" --nonce 0123456789abcdef --reason "the copy is damaged"
		                 --replay "$W/pmsg-b.bin") ;;
		good) CHECK=(--expect uefi --nonce 0123456789abcdef --count-nonce-writes --full --payload "$PAYLOAD_IMG" --initrd 0x66f00000,0x6af00000
		             --save-dtb "$R/dtb-at-fd-entry.dtb") ;;
		noflag) ZONE=$W/pmsg-a.bin; CHECK=(--expect android --reason "boot: Android" --intact "$W/lkrd.bin") ;;
		noinitrd) DTB=$W/virt-noinitrd.dtb; CHECK=(--expect android --nonce 0123456789abcdef --reason "no linux,initrd-start or linux,initrd-end" --intact "$W/lkrd.bin") ;;
		badmagic) BLOB=$W/blob-badmagic; CHECK=(--expect android --nonce 0123456789abcdef --reason 'payload (UEPL) has no "UEPL" magic' --intact "$W/lkrd.bin") ;;
		badcrc) BLOB=$W/blob-badcrc; CHECK=(--expect android --nonce 0123456789abcdef --reason "(a damaged image): Android" --intact "$W/lkrd.bin") ;;
		badlzma) BLOB=$W/blob-badlzma; CHECK=(--expect android --nonce 0123456789abcdef --reason "the RAM-disk window untouched): Android" --intact "$W/lkrd.bin") ;;
		esac
		PORT=$((20000 + RANDOM % 20000))
		"${Q[@]}" -S -gdb tcp:127.0.0.1:$PORT \
			-device "loader,file=$BLOB,addr=0x60000000,force-raw=on" \
			-device "loader,file=$DTB,addr=0x5f000000,force-raw=on" \
			-device "loader,file=$ZONE,addr=0x480f0000,force-raw=on" \
			-device "loader,file=$W/lkrd.bin,addr=0x66f00000,force-raw=on" \
			-device "loader,file=$W/tramp.bin,addr=0x58000000,force-raw=on" -device loader,addr=0x58000000,cpu-num=0 \
			> "$W/serial-$c.txt" 2>&1 &
		QPID=$!
		rc=0
		echo "== case $c: ${CHECK[*]}"
		timeout "${QEMU_SECONDS:-600}" python3 -u "$HERE_S/qemu-uefi-check.py" $PORT "$FD" --outdir "$R" "${CHECK[@]}" \
			> "$R/case-$c.log" 2>&1 || rc=$?
		kill $QPID 2>/dev/null || true; wait $QPID 2>/dev/null || true
		cp "$W/serial-$c.txt" "$R/serial-$c.txt"
		grep -E '^(PASS|FAIL|====|== ALL|== [0-9]+ FAILED|== payload read)' "$R/case-$c.log" | sed 's/^/   /'
		total=$((total + 1)); [ $rc = 0 ] || failed+=("$c")
	done
	cp "$W/virt.dtb" "$R/virt-lk-style.dtb"
	if [ ${#failed[@]} = 0 ]; then echo "== RESULT: uefi-payload: all $total cases passed (logs in $R)"; exit 0; fi
	echo "== RESULT: uefi-payload: FAILED cases: ${failed[*]}"; exit 1
fi
timeout "${QEMU_SECONDS:-90}" "${Q[@]}" \
	-device "loader,file=$W/blob,addr=0x60000000,force-raw=on" \
	-device "loader,file=$W/virt.dtb,addr=0x5f000000,force-raw=on" \
	"${LOADERS[@]}" \
	-device "loader,file=$W/tramp.bin,addr=0x58000000,force-raw=on" -device loader,addr=0x58000000,cpu-num=0 \
	> "$W/serial.txt" 2>&1 || true
cp "$W/serial.txt" ~/hakios/qemu-$WHAT-serial.txt
echo "== serial: ~/hakios/qemu-$WHAT-serial.txt ($(wc -l < "$W/serial.txt") lines)"
if [ "$WHAT" = xnu ]; then
	grep -a -E "== mtkloader|XNU|boot-args|jump|Darwin Kernel|panic|checkpoint|returned|starting Android|Linux version" "$W/serial.txt" | head -40
	exit 0
fi
grep -a -m3 -E "Booting Linux|Linux version|Machine model" "$W/serial.txt" || { echo "== no Linux banner; serial tail:"; tail -c 2000 "$W/serial.txt"; exit 1; }
grep -a -m2 -E "Kernel panic|VFS: Unable|Run /init" "$W/serial.txt" || true
echo "== RESULT: $WHAT chained the stock kernel in QEMU"
