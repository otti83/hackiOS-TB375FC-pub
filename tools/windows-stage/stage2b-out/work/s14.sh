cd /mnt/c/Users/<user>/Desktop/HakiOS/tools-local
for f in expdb-*.bin; do echo "== $f"; strings -n 6 $f | grep -a -i -E "decompress|zimage|kernel_load|load_addr|gunzip|inflate|ramdisk|booting|jump|kernel (sz|size)|boot_img|bootimg|img_size|load .*boot|partition boot|\bboot_a\b" | grep -v -i "serial" | sort | uniq -c | sort -rn | head -40; done
