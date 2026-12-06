P=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload/payload.img
python3 -I -c "
import sys
d=open(sys.argv[1],'rb').read(512)
print('sig', d[510:512].hex(), 'fstype', d[82:90], 'bps', int.from_bytes(d[11:13],'little'), 'tot32', int.from_bytes(d[32:36],'little'))
" $P
which mdir fdtget gdb-multiarch qemu-system-aarch64
mdir -i $P ::/ ; mdir -i $P ::/EFI/UniXNU 2>&1 | head; mdir -i $P ::/Payloads 2>&1 | head
D=/root/stage0/out/tb375fc.dtb
for p in linux,initrd-start linux,initrd-end; do printf '%s: ' $p; fdtget -t bx $D /chosen $p | wc -w; done
fdtget -t x $D /chosen linux,initrd-start linux,initrd-end 2>&1
